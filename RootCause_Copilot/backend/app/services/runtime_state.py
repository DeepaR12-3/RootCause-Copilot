"""Process-wide flags. There is one backend process, so plain thread-safe memory is enough."""
import threading


class RuntimeState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._analyses = 0
        self.last_poll: dict = {}

    def analysis_started(self) -> None:
        with self._lock:
            self._analyses += 1

    def analysis_finished(self) -> None:
        with self._lock:
            self._analyses = max(0, self._analyses - 1)

    @property
    def analysis_active(self) -> bool:
        with self._lock:
            return self._analyses > 0


state = RuntimeState()
