"""Basler acquisition and device settings."""

from math import isfinite

import numpy as np
from numpy.typing import NDArray
from pypylon import pylon

MODEL_NAME = "acA2040-90umNIR"


class CameraDriver:
    ExposureMode_Timed = "Timed"
    ExposureMode_TriggerWidth = "TriggerWidth"

    ExposureAuto_Off = "Off"
    ExposureAuto_Once = "Once"
    ExposureAuto_Continuous = "Continuous"

    GainAuto_Off = "Off"
    GainAuto_Once = "Once"
    GainAuto_Continuous = "Continuous"

    PixelFormat_Mono8 = "Mono8"
    PixelFormat_Mono12 = "Mono12"
    PixelFormat_Mono12Packed = "Mono12p"

    TriggerSelector_FrameBurstStart = "FrameBurstStart"
    TriggerSelector_FrameStart = "FrameStart"

    AcquisitionMode_SingleFrame = "SingleFrame"
    AcquisitionMode_Continuous = "Continuous"

    ExposureTimeMin = 28
    ExposureTimeMax = 10000000

    GainMin = 0
    GainMax = 23

    def __init__(self) -> None:
        self.camera: pylon.InstantCamera | None = None
        self.model_name: str | None = None

    def get_devices(self) -> tuple[pylon.DeviceInfo, ...]:
        return pylon.TlFactory.GetInstance().EnumerateDevices()

    def get_model_names(self) -> list[str]:
        devices = self.get_devices()
        return [device.GetModelName() for device in devices]

    def is_connected(self, model_name: str | None = None) -> bool:
        return (model_name or MODEL_NAME) in self.get_model_names()

    def is_open(self) -> bool:
        return self.camera is not None and self.camera.IsOpen()

    def is_streaming(self) -> bool:
        return self.camera is not None and self.camera.IsGrabbing()

    def add_camera(self, model_name: str) -> pylon.InstantCamera:
        tlf = pylon.TlFactory.GetInstance()
        for device in self.get_devices():
            if device.GetModelName() == model_name:
                return pylon.InstantCamera(tlf.CreateDevice(device))
        raise RuntimeError(f"No Basler camera found ({model_name})")

    def open(self, model_name: str | None = None) -> None:
        self.close_camera()
        self.camera = self.add_camera(model_name or MODEL_NAME)
        try:
            self.camera.Open()
            self.model_name = model_name or MODEL_NAME
        except Exception:
            self.close_camera()
            raise

    def start_camera(self, model_name: str = MODEL_NAME) -> None:
        self.open(model_name)
        try:
            self.start()
        except Exception:
            self.close_camera()
            raise

    def close_camera(self) -> None:
        camera = self.camera
        if camera is None:
            return
        try:
            self.stop()
        finally:
            self.camera = None
            self.model_name = None
            camera.Close()

    def get_pixel_formats(self) -> tuple[str, ...]:
        supported = self.camera.PixelFormat.Symbolics
        return tuple(fmt for fmt in ("Mono8", "Mono12", "Mono12p") if fmt in supported)

    def get_pixel_format(self) -> str:
        return self.camera.PixelFormat.Value

    def get_image_size(self) -> tuple[int, int]:
        return self.camera.Width.Value, self.camera.Height.Value

    def get_gain_range(self) -> tuple[float, float]:
        return self.camera.Gain.Min, self.camera.Gain.Max

    def get_exposure_range(self) -> tuple[float, float]:
        return self.camera.ExposureTime.Min, self.camera.ExposureTime.Max

    def get_exposure_auto(self) -> str:
        return self.camera.ExposureAuto.Value

    def get_capabilities(self) -> dict:
        return {
            "acquisition_modes": tuple(self.camera.AcquisitionMode.Symbolics),
            "pixel_formats": self.get_pixel_formats(),
            "exposure_modes": tuple(self.camera.ExposureMode.Symbolics),
            "auto_exposure": tuple(self.camera.ExposureAuto.Symbolics),
            "auto_gain": tuple(self.camera.GainAuto.Symbolics),
            "manual": True,
            "gain_step": None,
            "frame_rate": True,
            "soft_trigger": False,
            "acquisition_mode": self.camera.AcquisitionMode.Value,
            "exposure_mode": self.camera.ExposureMode.Value,
            "gain_auto": self.camera.GainAuto.Value,
        }

    def _set_enum(self, name: str, value: str) -> bool:
        if not self.is_open():
            return False
        node = getattr(self.camera, name)
        if value not in node.Symbolics:
            return False
        node.SetValue(value)
        return True

    def set_acquisition_mode(self, mode: str) -> bool:
        return self._set_enum("AcquisitionMode", mode)

    def set_acquisition_frame_rate(self, framerate: float) -> bool:
        if not self.is_open() or not isfinite(framerate) or framerate < 0:
            return False
        if framerate:
            rate = self.camera.AcquisitionFrameRate
            if not rate.Min <= framerate <= rate.Max:
                return False
        self.camera.AcquisitionFrameRateEnable.Value = bool(framerate)
        if framerate:
            rate.Value = framerate
        return True

    def get_acquisition_frame_rate(self) -> float | None:
        if not self.is_open():
            return None
        return self.camera.AcquisitionFrameRate.Value if self.camera.AcquisitionFrameRateEnable.Value else 0

    def set_pixel_format(self, format: str) -> bool:
        return self._set_enum("PixelFormat", format)

    def set_exposure_auto(self, auto: str) -> bool:
        return self._set_enum("ExposureAuto", auto)

    def set_exposure_mode(self, mode: str) -> bool:
        return self._set_enum("ExposureMode", mode)

    def set_exposure_time(self, us: float) -> bool:
        if not self.is_open() or self.get_exposure_auto() != "Off":
            return False
        low, high = self.get_exposure_range()
        if not low <= us <= high:
            return False
        self.camera.ExposureTime.SetValue(us)
        return True

    def get_exposure_time(self) -> float | None:
        return self.camera.ExposureTime.Value if self.is_open() else None

    def set_gain_auto(self, auto: str) -> bool:
        return self._set_enum("GainAuto", auto)

    def set_gain(self, gain: float) -> bool:
        if not self.is_open() or self.camera.GainAuto.Value != "Off":
            return False
        low, high = self.get_gain_range()
        if not low <= gain <= high:
            return False
        self.camera.Gain.SetValue(gain)
        return True

    def get_gain(self) -> float | None:
        return self.camera.Gain.Value if self.is_open() else None

    def set_trigger_selector(self, trigger: str) -> bool:
        return self._set_enum("TriggerSelector", trigger)

    def start(self) -> None:
        if self.camera is not None and self.camera.IsOpen() and not self.camera.IsGrabbing():
            self.camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)

    def stop(self) -> None:
        if self.camera is not None and self.camera.IsGrabbing():
            self.camera.StopGrabbing()

    def update_frame(self) -> NDArray[np.uint8 | np.uint16] | None:
        if self.camera is None or not self.camera.IsGrabbing():
            return
        # Poll without blocking the UI at low frame rates or while waiting for a trigger.
        result = self.camera.RetrieveResult(0, pylon.TimeoutHandling_Return)
        if not result:
            return
        try:
            if result.GrabSucceeded():
                return result.Array.copy()
        finally:
            result.Release()
