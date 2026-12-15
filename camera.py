"""Shared camera API for PeriScan, processing tasks and the standalone viewer."""

from importlib import import_module
from threading import RLock

import numpy as np

if __package__:
    from .acquisition_worker import AcquisitionWorker
    from .frame_buffer import Frame, FrameBuffer
else:
    from acquisition_worker import AcquisitionWorker
    from frame_buffer import Frame, FrameBuffer


DRIVERS = {"MindVision": "camera_mindvision", "Basler": "camera_basler"}


def _create_driver(camera_type: str):
    module = DRIVERS[camera_type]
    return import_module(f".{module}" if __package__ else module, __package__).CameraDriver()


class Camera:
    """One owner controls the device. Any number of consumers can read frames."""

    def __init__(self, camera_type: str, model_name: str | None = None, *,
                 flip_vertical: bool = False, flip_horizontal: bool = False) -> None:
        self._driver = _create_driver(camera_type)
        self._model = model_name
        self._flips = flip_vertical, flip_horizontal
        self._frames = FrameBuffer()
        self._worker: AcquisitionWorker | None = None
        self._lock = RLock()

    def open(self) -> None:
        with self._lock:
            if self._worker is not None:
                return
            worker = AcquisitionWorker(self._driver, self._frames, *self._flips)
            try:
                worker.call(self._driver.open, self._model)
            except Exception:
                worker.shutdown()
                raise
            self._worker = worker

    def close(self) -> None:
        with self._lock:
            worker = self._worker
            if worker is None:
                return
            self._frames.close()
            try:
                worker.call(worker.close)
            finally:
                worker.shutdown()
                self._worker = None

    def start(self) -> None:
        with self._lock:
            if self._worker is None:
                raise RuntimeError("Open the camera before starting acquisition")
            self._worker.call(self._worker.start)

    def stop(self) -> None:
        with self._lock:
            if self._worker and self._worker.streaming:
                self._worker.call(self._worker.stop)

    def is_open(self) -> bool:
        with self._lock:
            return self._worker is not None

    def is_streaming(self) -> bool:
        with self._lock:
            return self._worker is not None and self._worker.streaming

    def is_connected(self) -> bool:
        with self._lock:
            if self._worker:
                return self._worker.call(self._driver.is_connected, self._model)
            return self._driver.is_connected(self._model)

    @property
    def model_name(self) -> str | None:
        return self._driver.model_name

    @property
    def fps(self) -> float:
        return self._frames.fps

    def get_latest_frame(self, after_id: int = 0) -> Frame | None:
        return self._frames.latest(after_id)

    def get_latest_image(self) -> np.ndarray | None:
        """Return a private copy immediately, even if this frame was read before."""
        frame = self.get_latest_frame()
        return frame.image if frame else None

    def get_image(self, timeout: float = 1.5) -> np.ndarray | None:
        """Wait up to timeout seconds for an image published after this call."""
        return self._frames.wait_for_image(timeout)

    def _read(self, getter):
        with self._lock:
            if not self._worker:
                raise RuntimeError("Camera is closed")
            return self._worker.call(getter)

    def get_capabilities(self) -> dict:
        return self._read(self._driver.get_capabilities)

    def get_image_size(self) -> tuple[int, int]:
        return self._read(self._driver.get_image_size)

    def get_pixel_format(self) -> str:
        return self._read(self._driver.get_pixel_format)

    def get_exposure_auto(self) -> str:
        return self._read(self._driver.get_exposure_auto)

    def get_exposure_range(self) -> tuple[float, float]:
        return self._read(self._driver.get_exposure_range)

    def get_gain_range(self) -> tuple[float, float]:
        return self._read(self._driver.get_gain_range)

    def get_exposure_time(self) -> float | None:
        return self._read(self._driver.get_exposure_time)

    def get_gain(self) -> float | None:
        return self._read(self._driver.get_gain)

    def get_acquisition_frame_rate(self) -> float | None:
        return self._read(self._driver.get_acquisition_frame_rate)

    def configure(self, *, acquisition_mode: str | None = None, pixel_format: str | None = None,
                  fps: float | None = None, exposure_auto: str | None = None,
                  exposure_mode: str | None = None, exposure_us: float | None = None,
                  gain_auto: str | None = None, gain: float | None = None) -> list[str]:
        """Apply supplied settings in order during one pause. Return rejected field names."""
        d = self._driver
        changes = (
            ("acquisition_mode", d.set_acquisition_mode, acquisition_mode),
            ("pixel_format", d.set_pixel_format, pixel_format),
            ("fps", d.set_acquisition_frame_rate, fps),
            ("exposure_auto", d.set_exposure_auto, exposure_auto),
            ("exposure_mode", d.set_exposure_mode, exposure_mode),
            ("exposure_us", d.set_exposure_time, exposure_us),
            ("gain_auto", d.set_gain_auto, gain_auto),
            ("gain", d.set_gain, gain),
        )
        with self._lock:
            if not self._worker:
                raise RuntimeError("Camera is closed")
            return self._worker.call(self._worker.configure, changes)

    def set_acquisition_mode(self, mode: str) -> bool:
        return not self.configure(acquisition_mode=mode)

    def set_acquisition_frame_rate(self, fps: float) -> bool:
        return not self.configure(fps=fps)

    def set_pixel_format(self, pixel_format: str) -> bool:
        return not self.configure(pixel_format=pixel_format)

    def set_exposure_auto(self, auto: str) -> bool:
        return not self.configure(exposure_auto=auto)

    def set_exposure_mode(self, mode: str) -> bool:
        return not self.configure(exposure_mode=mode)

    def set_exposure_time(self, us: float) -> bool:
        return not self.configure(exposure_us=us)

    def set_gain_auto(self, auto: str) -> bool:
        return not self.configure(gain_auto=auto)

    def set_gain(self, gain: float) -> bool:
        return not self.configure(gain=gain)
