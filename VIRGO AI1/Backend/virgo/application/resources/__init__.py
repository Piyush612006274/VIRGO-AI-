"""One cancellable FIFO lane for memory-intensive local work."""

from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Condition, Event
from time import monotonic
from typing import Any

from virgo.contracts.models import LLMRequest, LLMResponse, LLMStreamChunk


class ResourceManager:
    def __init__(self) -> None:
        self._condition = Condition()
        self._queue: deque[object] = deque()
        self._active: str | None = None
        self._unloaders: dict[str, Callable[[], None]] = {}

    def register(self, name: str, unload: Callable[[], None]) -> None:
        with self._condition:
            self._unloaders[name] = unload

    @property
    def active(self) -> str | None:
        with self._condition:
            return self._active

    @contextmanager
    def acquire(
        self, name: str, cancellation: Event | None = None, timeout: float = 120
    ) -> Iterator[None]:
        token = object()
        deadline = monotonic() + timeout
        with self._condition:
            self._queue.append(token)
            try:
                while self._active is not None or self._queue[0] is not token:
                    self._check(cancellation, deadline)
                    self._condition.wait(0.05)
                self._check(cancellation, deadline)
                self._queue.popleft()
                self._active = name
            except BaseException:
                self._queue.remove(token)
                self._condition.notify_all()
                raise
        try:
            # Never unload while another job owns the lane.
            for other, unload in tuple(self._unloaders.items()):
                if other != name:
                    unload()
            yield
        finally:
            with self._condition:
                self._active = None
                self._condition.notify_all()

    @staticmethod
    def _check(cancellation: Event | None, deadline: float) -> None:
        if cancellation is not None and cancellation.is_set():
            raise InterruptedError("Local task cancelled while queued")
        if monotonic() >= deadline:
            raise TimeoutError("Local resource queue timed out")


class ManagedLLMProvider:
    """Hold the heavy-work lane for the full lifetime of a streamed turn."""

    def __init__(self, provider: Any, resources: ResourceManager) -> None:
        self.provider = provider
        self.resources = resources

    def __getattr__(self, name: str) -> Any:
        return getattr(self.provider, name)

    def generate(self, request: LLMRequest) -> LLMResponse:
        with self.resources.acquire("chat"):
            return self.provider.generate(request)

    def stream(
        self, request: LLMRequest, cancellation: Event | None = None
    ) -> Iterator[LLMStreamChunk]:
        with self.resources.acquire("chat", cancellation):
            yield from self.provider.stream(request, cancellation)
