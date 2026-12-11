"""Host-only control plane for ordinary, clearance-zero shadow reads (issue #72 B1)."""
from dataclasses import dataclass
from pathlib import Path
import secrets
import time

from framework.security import context_shape, integer
from framework.spec import parse
from shadow_runtime import surface


@dataclass(frozen=True)
class Grant:
    """A trusted host's live session snapshot, never reconstructed from a tool call."""
    session_id: str
    tenant: str
    principal: str
    clearance: int
    auth_epoch: int
    policy_generation: int
    expires_at: int

    def context(self):
        if type(self.session_id) is not str or not 1 <= len(self.session_id) <= 128:
            raise ValueError("invalid session")
        return context_shape(dict(tenant=self.tenant, principal=self.principal,
                                  clearance=self.clearance, auth_epoch=self.auth_epoch,
                                  policy_generation=self.policy_generation, expires_at=self.expires_at))


class SessionDenied(Exception):
    """A terminal failure for this connection. Never expose provider errors."""


def _now():
    return int(time.time())


class HostReader:
    """One trusted binding per private, sequential connection. No login or session switching."""

    def __init__(self, root, *, resolve, clock=_now):
        self._resolve = resolve
        self._clock = clock
        self._closed = False
        self._last_time = 0
        self._grant = None
        self._root = Path(root).resolve()
        self._check()
        # Even a second stream for the same account must not inherit cursors.
        self._connection = secrets.token_hex(32)

    def _check(self):
        if self._closed:
            raise SessionDenied
        try:
            grant = self._resolve()
            now = self._clock()
            if type(grant) is not Grant or not integer(now) or now < self._last_time:
                raise SessionDenied
            context = grant.context()
            if now >= grant.expires_at or (self._grant is not None and grant != self._grant):
                raise SessionDenied
            marker = self._root / surface.STORE_MARKER
            if marker.is_symlink() or not marker.is_file():
                raise SessionDenied
            record = parse(marker.read_text(encoding="utf-8"))
            if (type(record) is not dict or type(record.get("format")) is not int
                    or record["format"] != 1 or record.get("tenant") != grant.tenant):
                raise SessionDenied
        except Exception:
            self._closed = True
            raise SessionDenied from None
        self._grant = grant
        self._last_time = now
        # Private reads require step-up. This port has no such verifier.
        context["clearance"] = 0
        return context, now

    def check_live(self):
        self._check()

    def read(self, request, *, match_mode="legacy"):
        if (request.get("kind") not in ("Read.search", "Read.get")
                or request.get("include_provenance") is not False):
            raise SessionDenied
        context, now = self._check()
        store = surface.open_store(self._root, hosted_search=True, match_mode=match_mode)
        result = store.execute(request, context, now, trusted_session_id=self._connection,
                               current_context_provider=lambda: self._check()[0],
                               current_now_provider=lambda: self._check()[1])
        self.check_live()
        return result
