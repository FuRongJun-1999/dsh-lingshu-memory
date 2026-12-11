"""Explicit handover for one shared, synthetic host display (#72 B4.1)."""
from pathlib import Path
import threading

from shadow_runtime.host_credentials import Session
from shadow_runtime.host_session import HostReader, SessionDenied


class SharedHost:
    """One active private stream. All callbacks belong to the trusted host."""

    def __init__(self, root, *, purge):
        self._root = Path(root).resolve()
        self._purge = purge
        self._lock = threading.Lock()
        self._active = None
        self._ticket = None

    def _retire(self):
        # Invalidate first. A failing cleanup must never resurrect the old login.
        self._ticket = None
        previous, self._active = self._active, None
        if previous is not None:
            previous._session.close()
        try:
            if self._purge() is not True:
                raise SessionDenied
        except Exception:
            raise SessionDenied from None

    def sign_out(self):
        with self._lock:
            self._retire()

    def switch(self, *, authenticate, deliver):
        """Retire before prompting. A later switch or sign-out cancels a slow login."""
        with self._lock:
            self._retire()
            ticket = self._ticket = object()
        session = None
        try:
            session = authenticate()
            if type(session) is not Session or not callable(deliver):
                raise SessionDenied
            reader = HostReader(self._root, resolve=session)
            with self._lock:
                if ticket is not self._ticket:
                    raise SessionDenied
                reader.check_live()
                self._active = Connection(self, session, reader, deliver)
                return self._active
        except Exception:
            if type(session) is Session:
                session.close()
            raise SessionDenied from None


class Connection:
    """Single-use connection owned by SharedHost. Never attach a second stream."""

    def __init__(self, host, session, reader, deliver):
        self._host = host
        self._session = session
        self._reader = reader
        self._deliver = deliver
        self._started = False

    def start(self):
        with self._host._lock:
            if self._host._active is not self or self._started:
                raise SessionDenied
            self._started = True
            return self._reader

    def send(self, frame):
        # Lock order is always display, then authority. The host sink must only
        # enqueue into this connection's private bounded queue, never re-enter.
        with self._host._lock:
            if self._host._active is not self or not self._started:
                raise SessionDenied
            self._reader.check_live()
            self._session._deliver(self._deliver, frame)

    def close(self):
        with self._host._lock:
            if self._host._active is self:
                self._host._retire()
