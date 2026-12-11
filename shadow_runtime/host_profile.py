"""Host-only, in-memory profile state for synthetic identity checks (#72 B3).

All calls run under the owning Authority's lock. No profile data comes from MCP.
"""
from dataclasses import dataclass, replace
import hashlib
import json
import secrets

from framework.security import integer
from shadow_runtime.host_session import SessionDenied


LANGUAGES = ("zh", "en")
MODES = ("interactive", "batch")


@dataclass(frozen=True, repr=False)
class Baseline:
    revision: int = 0
    enabled: bool = False
    declaration: str | None = None
    observation: str | None = None
    review_required: bool = False


class ProfileState:
    """One account and one purpose. Only signed owner decisions publish a baseline."""

    def __init__(self):
        self.baseline = Baseline()
        self._samples = {}
        self._pending = {}

    def _publish(self, state):
        self.baseline = replace(state, revision=self.baseline.revision + 1)
        self.discard_pending()

    def discard_pending(self):
        self._samples.clear()
        self._pending.clear()

    def disconnect(self, grant):
        self._pending.pop(grant.session_id, None)

    def observe(self, grant, now, source, value):
        state = self.baseline
        if not state.enabled or state.review_required or type(source) is not str or type(value) is not str:
            raise SessionDenied
        if source == "owner" and value in LANGUAGES:
            expected = state.declaration
        elif source == "host" and value in MODES:
            expected = state.observation
        else:
            raise SessionDenied
        if expected is not None and expected != value:
            # Never train on a conflicting session, even if the next signal matches.
            self._publish(replace(state, review_required=True))
            return False
        if source == "host" and expected is None:
            self._prune(now)
            sid = grant.session_id
            if sid in self._samples:
                if self._samples[sid][0] != value:
                    # A disputed source cannot keep contributing its first sample.
                    del self._samples[sid]
                raise SessionDenied
            if len(self._samples) >= 32:
                raise SessionDenied
            self._samples[sid] = (value, now + 600)
        return True

    def _prune(self, now):
        self._samples = {sid: row for sid, row in self._samples.items() if row[1] > now}
        self._pending = {sid: row for sid, row in self._pending.items() if row[1] > now}

    def _evidence(self, grant, value):
        # Independent earlier sessions only. Even a disputed sample blocks promotion.
        if (len(self._samples) < 2 or grant.session_id in self._samples
                or any(row[0] != value for row in self._samples.values())):
            raise SessionDenied
        data = json.dumps(sorted(self._samples.items()), separators=(",", ":")).encode("ascii")
        return hashlib.sha256(data).hexdigest()

    def _propose(self, grant, action, value):
        state = self.baseline
        if type(action) is not str or (value is not None and type(value) is not str):
            raise SessionDenied
        if action == "view" and value is None:
            return state, None
        if not state.enabled:
            if action == "enable" and value is None:
                return replace(state, enabled=True), None
            raise SessionDenied
        if action == "withdraw" and value is None:
            return Baseline(), None
        if state.review_required:
            if action == "review" and value is None:
                return replace(state, review_required=False), None
            raise SessionDenied
        if action == "declare" and value in LANGUAGES:
            return replace(state, declaration=value), None
        if action == "confirm_observation" and value in MODES:
            return replace(state, observation=value), self._evidence(grant, value)
        if action == "forget_declaration" and value is None:
            return replace(state, declaration=None), None
        if action == "forget_observation" and value is None:
            return replace(state, observation=None), None
        raise SessionDenied

    def prepare(self, grant, now, *, purpose, revision, action, value=None):
        if (type(purpose) is not str or purpose != "identity_check"
                or not integer(revision) or revision != self.baseline.revision):
            raise SessionDenied
        self._prune(now)
        _, evidence = self._propose(grant, action, value)
        deadline = now + 60
        message = json.dumps(["lingshu.profile.v1", grant.tenant, grant.principal,
                              grant.session_id, grant.auth_epoch, grant.policy_generation,
                              purpose, revision, action, value, evidence, deadline,
                              secrets.token_hex(32)], separators=(",", ":")).encode("ascii")
        self._pending[grant.session_id] = (message, deadline, action, value, evidence)
        return message

    def consume(self, grant, message, signature, verify, clock):
        pending = self._pending.pop(grant.session_id, None)
        if (pending is None or type(message) is not bytes or message != pending[0]
                or verify("public_key", signature, message) is not True):
            raise SessionDenied
        _, deadline, action, value, evidence = pending
        now = clock()
        if now >= min(deadline, grant.expires_at):
            raise SessionDenied
        self._prune(now)
        state, current = self._propose(grant, action, value)
        if current != evidence:
            raise SessionDenied
        if action == "view":
            return replace(state)
        self._publish(state)
        return None
