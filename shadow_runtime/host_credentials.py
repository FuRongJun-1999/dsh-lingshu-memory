"""Optional, single-process host for synthetic credential tests (issue #72 B2).

Only a trusted launcher may enroll an account or hold an Attempt or resolver.
No tool, serialization, file storage, or fallback to an operator identity.
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from framework.security import integer
from shadow_runtime.host_profile import ProfileState
from shadow_runtime.host_session import Grant, SessionDenied


def _derive(password, salt):
    if type(password) is not bytes or not 15 <= len(password) <= 1024:
        raise SessionDenied
    return hashlib.scrypt(password, salt=salt, n=2**17, r=8, p=1,
                          maxmem=256 * 1024 * 1024, dklen=32)


@dataclass(frozen=True, eq=False, repr=False)
class Attempt:
    """Private connection handle. Only the challenge bytes go to the signer."""
    challenge: bytes


class Session:
    """Host-owned live resolver for exactly one successful login."""

    def __init__(self, authority):
        self._authority = authority

    def __call__(self):
        return self._authority._lookup(self)

    def close(self):
        self._authority._revoke(self)

    def _deliver(self, sink, frame):
        self._authority._deliver(self, sink, frame)


def _unix_seconds():
    return int(time.time())


class Authority:
    """One preselected account, one lock and one live registry per host process."""

    def __init__(self, tenant, principal, clock):
        self._pid = os.getpid()
        self._clock = clock
        self._last = 0
        self._lock = threading.Lock()
        self._tenant = tenant
        self._principal = principal
        self._epoch = 0
        self._issuer = secrets.token_hex(32)
        self._profile = ProfileState()
        self._pending = {}
        self._live = {}
        self._blocked_until = 0
        self._failures = 0

    @classmethod
    def enroll(cls, tenant, principal, *, password, public_key, clock=_unix_seconds):
        """Provision out of band. The host supplies a vetted, registered Ed25519 key."""
        Grant("enroll", tenant, principal, 0, 1, 1, 1).context()
        host = cls(tenant, principal, clock)
        recovery = host._install(password, public_key)
        return host, recovery

    def _install(self, password, public_key):
        if not isinstance(public_key, Ed25519PublicKey):
            raise SessionDenied
        if self._epoch and (self._key.public_bytes_raw() == public_key.public_bytes_raw()
                            or hmac.compare_digest(_derive(password, self._salt), self._verifier)):
            raise SessionDenied
        salt = secrets.token_bytes(16)
        verifier = _derive(password, salt)
        recovery = secrets.token_bytes(32)
        self._recovery_hash = hashlib.sha256(recovery).digest()
        self._salt, self._verifier, self._key = salt, verifier, public_key
        self._epoch += 1
        self._profile = ProfileState()
        self._pending.clear()
        self._live.clear()
        self._blocked_until = self._failures = 0
        return recovery

    def _now(self):
        try:
            now = self._clock()
            if os.getpid() != self._pid or not integer(now) or now < self._last:
                raise SessionDenied
        except Exception:
            self._pending.clear()
            self._live.clear()
            self._profile.discard_pending()
            raise SessionDenied from None
        self._last = now
        return now

    def begin(self):
        with self._lock:
            now = self._now()
            self._pending = {a: item for a, item in self._pending.items() if item[1] > now}
            self._live = {s: g for s, g in self._live.items() if g.expires_at > now}
            if (not self._epoch or now < self._blocked_until or
                    len(self._pending) + len(self._live) >= 64):
                raise SessionDenied
            deadline = now + 60
            message = json.dumps(["lingshu.host.login.v1", self._issuer, self._tenant,
                                  self._principal, self._epoch, "ordinary_read", deadline,
                                  secrets.token_hex(32)], separators=(",", ":")).encode("ascii")
            attempt = Attempt(message)
            self._pending[attempt] = (message, deadline)
            return attempt

    def login_password(self, attempt, password):
        return self._finish(attempt, "password", password)

    def login_key(self, attempt, signature):
        return self._finish(attempt, "public_key", signature)

    def _verify(self, method, proof, message):
        if method == "password":
            return hmac.compare_digest(_derive(proof, self._salt), self._verifier)
        if method != "public_key" or type(proof) is not bytes or len(proof) != 64:
            return False
        try:
            self._key.verify(proof, message)
        except InvalidSignature:
            return False
        return True

    def _finish(self, attempt, method, proof):
        # Consume before verification, even on failure. Logout and recovery
        # serialize with both proof verification and publication of the grant.
        with self._lock:
            now = self._now()
            if type(attempt) is not Attempt:
                raise SessionDenied
            pending = self._pending.pop(attempt, None)
            if pending is None or now < self._blocked_until or now >= pending[1]:
                raise SessionDenied
            try:
                accepted = self._verify(method, proof, pending[0])
            except Exception:
                accepted = False
            now = self._now()
            if accepted is not True:
                self._failures += 1
                if self._failures >= 5:
                    self._blocked_until = now + 60
                    self._failures = 0
                raise SessionDenied
            if now >= pending[1]:
                raise SessionDenied
            self._failures = 0
            session = Session(self)
            self._live[session] = Grant(secrets.token_hex(32), self._tenant, self._principal,
                                        0, self._epoch, 1, now + 300)
            return session

    def _current(self, session, now):
        if type(session) is not Session:
            raise SessionDenied
        grant = self._live.get(session)
        if grant is None or now >= grant.expires_at:
            self._live.pop(session, None)
            raise SessionDenied
        return grant

    def _read_grant(self, session):
        grant = self._current(session, self._now())
        if self._profile.baseline.review_required:
            raise SessionDenied
        return grant

    def _lookup(self, session):
        with self._lock:
            return self._read_grant(session)

    def _deliver(self, session, sink, frame):
        # Keep logout, recovery and profile changes out of the final handoff.
        with self._lock:
            self._read_grant(session)
            try:
                if sink(frame) is not True:
                    raise SessionDenied
            except Exception:
                raise SessionDenied from None

    def profile_revision(self, session):
        with self._lock:
            self._current(session, self._now())
            return self._profile.baseline.revision

    def prepare_profile(self, session, *, purpose, revision, action, value=None):
        """Return a one-use message for the owner's separate confirmation UI."""
        with self._lock:
            now = self._now()
            grant = self._current(session, now)
            return self._profile.prepare(grant, now, purpose=purpose, revision=revision,
                                         action=action, value=value)

    def confirm_profile(self, session, message, signature):
        with self._lock:
            grant = self._current(session, self._now())
            view = self._profile.consume(grant, message, signature, self._verify, self._now)
            if view is None:
                # Do not let an existing reader resume across an owner edit.
                self._live.clear()
                self._pending.clear()
            return view

    def check_profile(self, session, *, source, value):
        """Host evidence only. A conflict freezes all reads until signed review."""
        with self._lock:
            now = self._now()
            grant = self._current(session, now)
            try:
                matches = self._profile.observe(grant, now, source, value)
            except SessionDenied:
                self._live.pop(session, None)
                self._profile.disconnect(grant)
                raise
            if not matches:
                self._live.clear()
                self._pending.clear()
                raise SessionDenied

    def _revoke(self, session):
        with self._lock:
            grant = self._live.pop(session, None)
            if grant is not None:
                self._profile.disconnect(grant)

    def recover(self, recovery, *, password, public_key):
        """Isolated recovery channel only. Rotate both credentials and the recovery code."""
        with self._lock:
            self._now()
            if (type(recovery) is not bytes or len(recovery) != 32
                    or not hmac.compare_digest(hashlib.sha256(recovery).digest(), self._recovery_hash)):
                raise SessionDenied
            return self._install(password, public_key)
