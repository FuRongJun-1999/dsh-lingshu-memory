"""ADR-0006 synthetic policy. No credentials, login endpoint or memory access.

The host supplies all three ports and the current binding out of band.
CONTINUE only permits proceeding to the ordinary authorization checks.
"""
from dataclasses import dataclass
import re

from framework.security import integer


@dataclass(frozen=True)
class Binding:
    tenant: str
    principal: str
    session: str
    auth_epoch: int
    policy_generation: int
    operation: str
    request_sha: str


@dataclass(frozen=True)
class VerifiedSession:
    binding: Binding
    method: str
    expires_at: int


@dataclass(frozen=True)
class Signals:
    """Scoped host evidence only. None means no comparable observation."""
    binding: Binding
    expires_at: int
    declaration: tuple[str, str] | None
    observation: tuple[str, str] | None


def _valid(binding):
    return (type(binding) is Binding
            and all(type(v) is str and 1 <= len(v) <= 128
                    for v in (binding.tenant, binding.principal, binding.session))
            and integer(binding.auth_epoch) and integer(binding.policy_generation)
            and type(binding.operation) is str
            and binding.operation in ("ordinary_read", "private_read", "profile_change", "export")
            and type(binding.request_sha) is str
            and re.fullmatch("[0-9a-f]{64}", binding.request_sha) is not None)


def _current(evidence, binding, now):
    return (_valid(evidence.binding) and evidence.binding == binding
            and integer(evidence.expires_at) and now < evidence.expires_at)


def _comparison(pair):
    if pair is None:
        return "unknown"
    if (type(pair) is not tuple or len(pair) != 2
            or any(type(v) is not str or not 1 <= len(v) <= 64 for v in pair)):
        raise ValueError("invalid comparison")
    return "match" if pair[0] == pair[1] else "conflict"


def assess(binding, now, *, verify_session, load_signals, consume_step_up):
    """Compare approved synthetic labels, never infer a principal from them."""
    if not integer(now) or not _valid(binding):
        return "DENY"
    try:
        session = verify_session(binding, now)
        if (type(session) is not VerifiedSession or not _current(session, binding, now)
                or type(session.method) is not str or session.method not in ("password", "public_key")):
            return "DENY"

        # Ask only about this authenticated subject, after the host's profile ACL.
        signals = load_signals(binding, now)
        if type(signals) is not Signals or not _current(signals, binding, now):
            return "DENY"
        results = (_comparison(signals.declaration), _comparison(signals.observation))
        if binding.operation != "ordinary_read" or "conflict" in results:
            if consume_step_up(binding, now) is not True:
                return "STEP_UP"
        return "CONTINUE"
    except Exception:
        # A failing host port cannot stand in for a deliberate no-data result.
        return "DENY"
