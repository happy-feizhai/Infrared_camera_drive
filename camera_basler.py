from __future__ import annotations

from typing import TYPE_CHECKING

import cv2
import numpy as np
from numpy.typing import NDArray
from pypylon import pylon

if TYPE_CHECKING:
    from PySide6.QtGui import QImage
    from ui import CameraWindow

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
        self._frame: NDArray[np.uint8 | np.uint16] | None = None

    def get_devices(self) -> tuple[pylon.DeviceInfo, ...]:
        return pylon.TlFactory.GetInstance().EnumerateDevices()

    def get_model_names(self) -> list[str]:
        devices = self.get_devices()
        return [device.GetModelName() for device in devices]

    def is_connected(self) -> bool:
        return MODEL_NAME in self.get_model_names()

    def add_camera(self, model_name: str) -> pylon.InstantCamera:
        tlf = pylon.TlFactory.GetInstance()
        for device in self.get_devices():
            if device.GetModelName() == model_name:
                return pylon.InstantCamera(tlf.CreateDevice(device))
        raise RuntimeError(f"No Basler camera found ({model_name})")

    def start_camera(self, model_name: str = MODEL_NAME) -> None:
        self.close_camera()
        self.camera = self.add_camera(model_name)
        try:
            self.camera.Open()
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
            self._frame = None
            camera.Close()

    def set_acquisition_mode(self, mode: str) -> None:
        if self.camera is not None and mode in self.camera.AcquisitionMode.Symbolics:
            self.camera.AcquisitionMode.SetValue(mode)

    def set_acquisition_frame_rate(self, framerate: float) -> None:
        if self.camera is not None:
            if framerate:
                self.camera.AcquisitionFrameRateEnable.Value = True
                self.camera.AcquisitionFrameRate.Value = framerate
            else:
                self.camera.AcquisitionFrameRateEnable.Value = False
            # return True

    def set_pixel_format(self, format: str) -> None:
        if self.camera is not None and format in self.camera.PixelFormat.Symbolics:
            self.camera.PixelFormat.SetValue(format)
            # return True

    def set_exposure_auto(self, auto: str) -> None:
        if self.camera is not None and auto in self.camera.ExposureAuto.Symbolics:
            self.camera.ExposureAuto.SetValue(auto)
            # return True

    def set_exposure_mode(self, mode: str) -> None:
        if self.camera is not None and mode in self.camera.ExposureMode.Symbolics:
            self.camera.ExposureMode.SetValue(mode)
            # return True

    def set_exposure_time(self, us: float) -> None:
        if self.camera is not None and self.ExposureTimeMin <= us <= self.ExposureTimeMax:
            self.camera.ExposureTime.SetValue(int(us))

    def get_exposure_time(self) -> float | None:
        if self.camera is not None:
            return self.camera.ExposureTime.GetValue()

    def set_gain_auto(self, auto: str) -> None:
        if self.camera is not None and auto in self.camera.GainAuto.Symbolics:
            self.camera.GainAuto.SetValue(auto)
            # return True

    def set_gain(self, gain: float) -> None:
        if self.camera is not None and self.GainMin <= gain <= self.GainMax:
            self.camera.Gain.SetValue(gain)

    def get_gain(self) -> float | None:
        if self.camera is not None:
            return self.camera.Gain.GetValue()

    def set_trigger_selector(self, trigger: str) -> None:
        if self.camera is not None and trigger in self.camera.TriggerSelector.Symbolics:
            self.camera.TriggerSelector.SetValue(trigger)
            # return True

    def start(self) -> None:
        if self.camera is not None and self.camera.IsOpen() and not self.camera.IsGrabbing():
            self.camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)

    def stop(self) -> None:
        if self.camera is not None and self.camera.IsGrabbing():
            self.camera.StopGrabbing()
        self._frame = None

    def update_frame(self) -> NDArray[np.uint8 | np.uint16] | None:
        if self.camera is None or not self.camera.IsGrabbing():
            return
        # Poll without blocking the UI at low frame rates or while waiting for a trigger.
        result = self.camera.RetrieveResult(0, pylon.TimeoutHandling_Return)
        if not result:
            return
        try:
            if result.GrabSucceeded():
                self._frame = result.Array
                return self._frame
        finally:
            result.Release()


class CameraDriverForUi(CameraDriver):
    preview_poll_ms = 30

    def __init__(self, ui: CameraWindow) -> None:
        super().__init__()
        self.ui = ui
        self.ui.exposure_mode_edit.addItems([self.ExposureMode_Timed, self.ExposureMode_TriggerWidth])
        self.ui.acquisition_frame_rate_edit.setPlaceholderText("Leave blank or enter 0 for no limit")
        self.ui.acquisition_frame_rate_edit.validator().setRange(1, 200)

    def set_camera_parameters(self) -> None:
        if self.camera is None or not self.camera.IsOpen():
            return

        ui = self.ui
        mode = ui.acquisition_mode_edit.currentText()
        exposure_auto = ui.auto_exposure_edit.currentText()
        exposure_mode = ui.exposure_mode_edit.currentText()
        gain_auto = ui.auto_gain_edit.currentText()

        # Acquisition mode and pixel format are locked while grabbing.
        self.stop()
        try:
            self.set_acquisition_mode(mode)
            self.set_pixel_format(ui.pixel_format_edit.currentText())
            if mode == self.AcquisitionMode_Continuous and ui.acquisition_frame_rate_edit.hasAcceptableInput():
                self.set_acquisition_frame_rate(float(ui.acquisition_frame_rate_edit.text()))

            self.set_exposure_auto(exposure_auto)
            if exposure_auto == self.ExposureAuto_Off:
                self.set_exposure_mode(exposure_mode)
                if exposure_mode == self.ExposureMode_Timed and ui.exposure_time_edit.hasAcceptableInput():
                    self.set_exposure_time(float(ui.exposure_time_edit.text()))

            self.set_gain_auto(gain_auto)
            if gain_auto == self.GainAuto_Off and ui.gain_edit.hasAcceptableInput():
                self.set_gain(float(ui.gain_edit.text()))
        finally:
            self.start()

    def get_qimg(self) -> QImage:
        from PySide6.QtGui import QImage

        image = self._frame
        if image is None:
            return QImage()
        if image.dtype.itemsize == 2:
            # pypylon unpacks both Mono12 and Mono12p into 16-bit arrays.
            image = cv2.convertScaleAbs(image, alpha=255 / 4095)
        height, width = image.shape
        return QImage(image.data, width, height, image.strides[0], QImage.Format.Format_Grayscale8)
