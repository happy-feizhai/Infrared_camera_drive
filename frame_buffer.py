"""One latest frame per camera, shared across independent readers."""

from collections import deque
from dataclasses import dataclass, replace
from threading import Condition
from time import perf_counter

import numpy as np


@dataclass(frozen=True)
class Frame:
    image: np.ndarray
    frame_id: int
    generation: int
    timestamp: float  # Host monotonic time, in seconds
    pixel_format: str


class FrameBuffer:
    def __init__(self) -> None:
        self._condition = Condition()
        self._generation = 0
        self._version = 0
        self._open = False
        self._latest: Frame | None = None
        self._error: Exception | None = None
        self._times = deque(maxlen=30)

    def open(self) -> None:
        with self._condition:
            self._generation += 1
            self._open = True
            self._error = None
            self.clear()

    def clear(self) -> None:
        with self._condition:
            self._latest = None
            self._times.clear()
            self._condition.notify_all()

    def close(self, error: Exception | None = None) -> None:
        with self._condition:
            self._open = False
            self._error = error
            self.clear()

    def publish(self, image: np.ndarray, pixel_format: str) -> None:
        """Take ownership of an SDK-detached image. Readers receive private copies."""
        with self._condition:
            if self._open:
                self._version += 1
                now = perf_counter()
                self._latest = Frame(image, self._version, self._generation, now, pixel_format)
                self._times.append(now)
                self._condition.notify_all()

    @property
    def fps(self) -> float:
        with self._condition:
            if len(self._times) < 2:
                return 0.0
            return (len(self._times) - 1) / (self._times[-1] - self._times[0])

    def _read(self) -> Frame | None:
        if self._error:
            raise RuntimeError(f"Camera acquisition failed: {self._error}") from self._error
        return self._latest

    def latest(self, after_id: int = 0) -> Frame | None:
        with self._condition:
            frame = self._read()
        if frame is None or frame.frame_id <= after_id:
            return None
        return replace(frame, image=frame.image.copy())

    def wait_for_image(self, timeout: float = 1.5) -> np.ndarray | None:
        with self._condition:
            version, generation = self._version, self._generation
            ready = self._condition.wait_for(
                lambda: not self._open or self._generation != generation
                or (self._latest is not None and self._version != version),
                timeout,
            )
            if not ready or generation != self._generation:
                return None
            frame = self._read()
        return frame.image.copy() if frame is not None else None
