"""MindVision camera controls and their adapter to the shared viewer."""

from __future__ import annotations

from ctypes import c_ubyte
from typing import TYPE_CHECKING

import mvsdk
import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QCoreApplication, QLocale, QTimer
from PySide6.QtGui import QDoubleValidator, QImage, QIntValidator

if TYPE_CHECKING:
    from ui import CameraWindow


def _check_status(status: int) -> None:
    if status != mvsdk.CAMERA_STATUS_SUCCESS:
        raise mvsdk.CameraException(status)


class CameraDriver:
    AcquisitionMode_Continuous = "Continuous"
    ExposureMode_Timed = "Timed"
    ExposureAuto_Off = "Off"
    ExposureAuto_Once = "Once"
    ExposureAuto_Continuous = "Continuous"
    GainAuto_Off = "Off"
    PixelFormat_Mono8 = "Mono8"
    PixelFormat_BGR8 = "BGR8"
    PixelFormat_RGB8 = "RGB8"

    _OUTPUT_FORMATS = {
        PixelFormat_Mono8: mvsdk.CAMERA_MEDIA_TYPE_MONO8,
        PixelFormat_BGR8: mvsdk.CAMERA_MEDIA_TYPE_BGR8,
        PixelFormat_RGB8: mvsdk.CAMERA_MEDIA_TYPE_RGB8,
    }
    _FRAME_FORMATS = {
        mvsdk.CAMERA_MEDIA_TYPE_MONO8: (1, QImage.Format.Format_Grayscale8),
        mvsdk.CAMERA_MEDIA_TYPE_BGR8: (3, QImage.Format.Format_BGR888),
        mvsdk.CAMERA_MEDIA_TYPE_RGB8: (3, QImage.Format.Format_RGB888),
    }
    _MAX_FRAME_RATE = 2**31 - 1

    def __init__(self, ui: CameraWindow | None = None) -> None:
        self.ui = ui
        self.camera: int | None = None
        self.camera_cap: mvsdk.tSdkCameraCapbility | None = None
        self._frame_buffer: int | None = None
        self._frame_buffer_size = 0
        self._frame: NDArray[np.uint8] | None = None
        self._frame_format = QImage.Format.Format_Invalid
        self._streaming = False
        self._frame_rate_supported = False
        self._sdk_initialized = False
        self._auto_exposure_timer = QTimer()
        self._auto_exposure_timer.setSingleShot(True)
        self._auto_exposure_timer.timeout.connect(self._finish_auto_exposure)

        if ui is not None:
            ui.acquisition_mode_edit.clear()
            ui.acquisition_mode_edit.addItem(self.AcquisitionMode_Continuous)
            ui.exposure_mode_edit.clear()
            ui.exposure_mode_edit.addItem(self.ExposureMode_Timed)
            ui.auto_gain_edit.setEnabled(False)
            ui.acquisition_frame_rate_edit.setValidator(
                QIntValidator(0, self._MAX_FRAME_RATE, ui.acquisition_frame_rate_edit)
            )
            ui.acquisition_frame_rate_edit.setPlaceholderText("Enter 0 for maximum")
            validator = QDoubleValidator(ui.exposure_time_edit)
            validator.setLocale(QLocale.c())
            validator.setNotation(QDoubleValidator.Notation.StandardNotation)
            validator.setBottom(0)
            ui.exposure_time_edit.setValidator(validator)
            self._update_ui_capabilities()

    def get_devices(self) -> list[mvsdk.tSdkCameraDevInfo]:
        if not self._sdk_initialized:
            _check_status(mvsdk.CameraSdkInit(1))
            self._sdk_initialized = True
        devices = mvsdk.CameraEnumerateDevice()
        status = mvsdk.GetLastError()
        if status == mvsdk.CAMERA_STATUS_NO_DEVICE_FOUND:
            return []
        _check_status(status)
        return devices

    def get_model_names(self) -> list[str]:
        return [device.GetProductName() for device in self.get_devices()]

    def is_connected(self, model_name: str | None = None) -> bool:
        models = self.get_model_names()
        return bool(models) if model_name is None else model_name in models

    def add_camera(self, model_name: str | None = None) -> int | None:
        """Open the first available camera, optionally matching its product name."""
        for device in self.get_devices():
            if model_name is None or device.GetProductName() == model_name:
                return mvsdk.CameraInit(device, -1, -1)
        return None

    def set_acquisition_mode(self, mode: str) -> bool:
        if self.camera is None or mode != self.AcquisitionMode_Continuous:
            return False
        _check_status(mvsdk.CameraSetTriggerMode(self.camera, 0))
        return True

    def set_acquisition_frame_rate(self, framerate: float) -> bool:
        """Set integer frames per second, with zero selecting the maximum."""
        if self.camera is None or not self._frame_rate_supported:
            return False
        if not 0 <= framerate <= self._MAX_FRAME_RATE or framerate != int(framerate):
            return False

        status = mvsdk.CameraSetFrameRate(self.camera, int(framerate))
        if status == mvsdk.CAMERA_STATUS_NOT_SUPPORTED:
            self._frame_rate_supported = False
            if self.ui is not None:
                self.ui.acquisition_frame_rate_edit.setEnabled(False)
            return False
        if status in (
            mvsdk.CAMERA_STATUS_PARAMETER_INVALID,
            mvsdk.CAMERA_STATUS_PARAMETER_OUT_OF_BOUND,
            mvsdk.CAMERA_STATUS_OUT_OF_RANGE,
        ):
            return False
        _check_status(status)
        return True

    def _pixel_formats(self) -> tuple[str, ...]:
        if self.camera_cap is None:
            return ()
        if self.camera_cap.sIspCapacity.bMonoSensor:
            return (self.PixelFormat_Mono8,)
        return (self.PixelFormat_BGR8, self.PixelFormat_RGB8)

    def set_pixel_format(self, pixel_format: str) -> bool:
        if self.camera is None or pixel_format not in self._pixel_formats():
            return False
        _check_status(mvsdk.CameraSetIspOutFormat(self.camera, self._OUTPUT_FORMATS[pixel_format]))
        return True

    def set_exposure_auto(self, auto: str) -> bool:
        if self.camera is None or self.camera_cap is None:
            return False
        if auto not in (self.ExposureAuto_Off, self.ExposureAuto_Once, self.ExposureAuto_Continuous):
            return False
        if not self.camera_cap.sIspCapacity.bAutoExposure:
            return auto == self.ExposureAuto_Off
        if auto == self.ExposureAuto_Once and QCoreApplication.instance() is None:
            return False

        _check_status(mvsdk.CameraSetAeState(self.camera, auto != self.ExposureAuto_Off))
        self._auto_exposure_timer.stop()
        if auto == self.ExposureAuto_Once:
            # The SDK exposes an on/off switch. Give AE time to settle before locking it.
            self._auto_exposure_timer.start(800)
        return True

    def _finish_auto_exposure(self) -> None:
        try:
            self.set_exposure_auto(self.ExposureAuto_Off)
        except mvsdk.CameraException as exc:
            if self.ui is not None:
                self.ui.image_label.setText(f"Could not finish auto exposure: {exc}")

    def set_exposure_mode(self, mode: str) -> bool:
        return self.camera is not None and mode == self.ExposureMode_Timed

    def _manual_exposure_active(self) -> bool:
        if self.camera is None or self.camera_cap is None:
            return False
        capacity = self.camera_cap.sIspCapacity
        if not capacity.bManualExposure:
            return False
        if not capacity.bAutoExposure:
            return True
        active = mvsdk.CameraGetAeState(self.camera)
        _check_status(mvsdk.GetLastError())
        return not active

    def set_exposure_time(self, us: float) -> bool:
        if self.camera is None or not self._manual_exposure_active():
            return False
        minimum, maximum, _ = mvsdk.CameraGetExposureTimeRange(self.camera)
        _check_status(mvsdk.GetLastError())
        if not (0 < us and minimum <= us <= maximum):
            return False
        _check_status(mvsdk.CameraSetExposureTime(self.camera, us))
        return True

    def get_exposure_time(self) -> float | None:
        if self.camera is None:
            return None
        exposure = mvsdk.CameraGetExposureTime(self.camera)
        _check_status(mvsdk.GetLastError())
        return exposure

    def set_gain_auto(self, auto: str) -> bool:
        # Automatic gain is managed by AE. The SDK has no separate GainAuto control.
        return self.camera is not None and auto == self.GainAuto_Off

    def set_gain(self, gain: float) -> bool:
        """Set the SDK's integer analog gain value."""
        if self.camera is None or self.camera_cap is None or not self._manual_exposure_active():
            return False
        limits = self.camera_cap.sExposeDesc
        if not limits.uiAnalogGainMin <= gain <= limits.uiAnalogGainMax or gain != int(gain):
            return False
        _check_status(mvsdk.CameraSetAnalogGain(self.camera, int(gain)))
        return True

    def get_gain(self) -> int | None:
        if self.camera is None:
            return None
        gain = mvsdk.CameraGetAnalogGain(self.camera)
        _check_status(mvsdk.GetLastError())
        return gain

    def set_trigger_selector(self, trigger: str) -> bool:
        """MindVision has no Basler-style TriggerSelector setting."""
        return False

    def start(self) -> None:
        if self.camera is not None and not self._streaming:
            _check_status(mvsdk.CameraPlay(self.camera))
            self._streaming = True

    def stop(self) -> None:
        if self.camera is not None and self._streaming:
            # CameraStop is for teardown. Pause still permits parameter writes.
            _check_status(mvsdk.CameraPause(self.camera))
            self._streaming = False
            self._frame = None

    def start_camera(self, model_name: str | None = None) -> None:
        self.close_camera()
        self.camera = self.add_camera(model_name)
        if self.camera is None:
            detail = f" ({model_name})" if model_name is not None else ""
            raise RuntimeError(f"No MindVision camera found{detail}")

        try:
            self.camera_cap = mvsdk.CameraGetCapability(self.camera)
            _check_status(mvsdk.GetLastError())
            formats = self._pixel_formats()
            self.set_acquisition_mode(self.AcquisitionMode_Continuous)
            self.set_pixel_format(formats[0])

            resolution = self.camera_cap.sResolutionRange
            channels = 1 if formats[0] == self.PixelFormat_Mono8 else 3
            self._frame_buffer_size = resolution.iWidthMax * resolution.iHeightMax * channels
            if self._frame_buffer_size <= 0:
                raise RuntimeError("The camera reported an invalid frame size.")
            self._frame_buffer = mvsdk.CameraAlignMalloc(self._frame_buffer_size, 16)
            if not self._frame_buffer:
                raise RuntimeError("Could not allocate the MindVision frame buffer.")

            try:
                mvsdk.CameraGetFrameRate(self.camera)
            except mvsdk.CameraException:
                # The numeric FPS API is available only on some camera models.
                self._frame_rate_supported = False
            else:
                self._frame_rate_supported = True

            self._update_ui_capabilities()
            self.start()
        except Exception:
            self.close_camera()
            raise

    def close_camera(self) -> None:
        self._auto_exposure_timer.stop()
        camera, self.camera = self.camera, None
        buffer, self._frame_buffer = self._frame_buffer, None
        self.camera_cap = None
        self._streaming = False
        self._frame = None
        self._frame_buffer_size = 0
        self._frame_rate_supported = False
        try:
            if camera is not None:
                try:
                    mvsdk.CameraStop(camera)
                finally:
                    _check_status(mvsdk.CameraUnInit(camera))
        finally:
            if buffer:
                mvsdk.CameraAlignFree(buffer)
            self._update_ui_capabilities()

    def _update_ui_capabilities(self) -> None:
        if self.ui is None:
            return
        ui = self.ui
        formats = self._pixel_formats()
        ui.pixel_format_edit.clear()
        ui.pixel_format_edit.addItems(formats)
        ui.pixel_format_edit.setEnabled(bool(formats))
        ui.acquisition_frame_rate_edit.setEnabled(self._frame_rate_supported)
        capacity = self.camera_cap.sIspCapacity if self.camera_cap is not None else None
        manual = capacity is not None and bool(capacity.bManualExposure)
        auto = capacity is not None and bool(capacity.bAutoExposure)
        ui.exposure_time_edit.setEnabled(manual)
        ui.gain_edit.setEnabled(manual)
        ui.auto_exposure_edit.setEnabled(auto)
        if not auto:
            ui.auto_exposure_edit.setCurrentText(self.ExposureAuto_Off)
        if self.camera_cap is not None:
            gain_limits = self.camera_cap.sExposeDesc
            ui.gain_edit.validator().setRange(gain_limits.uiAnalogGainMin, gain_limits.uiAnalogGainMax)
            if auto:
                state = mvsdk.CameraGetAeState(self.camera)
                _check_status(mvsdk.GetLastError())
                ui.auto_exposure_edit.setCurrentText(
                    self.ExposureAuto_Continuous if state else self.ExposureAuto_Off
                )

    def set_camera_parameters(self) -> None:
        if self.camera is None or self.ui is None:
            return
        ui = self.ui
        was_streaming = self._streaming
        self.stop()
        try:
            self.set_acquisition_mode(ui.acquisition_mode_edit.currentText())
            self.set_pixel_format(ui.pixel_format_edit.currentText())
            fps = ui.acquisition_frame_rate_edit
            if fps.isEnabled() and fps.hasAcceptableInput():
                value, ok = fps.validator().locale().toInt(fps.text())
                if ok:
                    self.set_acquisition_frame_rate(value)

            exposure_auto = ui.auto_exposure_edit.currentText()
            self.set_exposure_auto(exposure_auto)
            self.set_gain_auto(ui.auto_gain_edit.currentText())
            if exposure_auto == self.ExposureAuto_Off:
                if self.set_exposure_mode(ui.exposure_mode_edit.currentText()):
                    exposure = ui.exposure_time_edit
                    if exposure.isEnabled() and exposure.hasAcceptableInput():
                        value, ok = exposure.validator().locale().toDouble(exposure.text())
                        if ok:
                            self.set_exposure_time(value)
                gain = ui.gain_edit
                if gain.isEnabled() and gain.hasAcceptableInput():
                    value, ok = gain.validator().locale().toInt(gain.text())
                    if ok:
                        self.set_gain(value)
        finally:
            if was_streaming:
                self.start()

    def update_frame(self) -> NDArray[np.uint8] | None:
        if self.camera is None or not self._frame_buffer or not self._streaming:
            return None
        try:
            raw_data, header = mvsdk.CameraGetImageBuffer(self.camera, 1)
        except mvsdk.CameraException as exc:
            if exc.error_code == mvsdk.CAMERA_STATUS_TIME_OUT:
                return None
            raise

        try:
            status = mvsdk.CameraImageProcess(self.camera, raw_data, self._frame_buffer, header)
        finally:
            release_status = mvsdk.CameraReleaseImageBuffer(self.camera, raw_data)
        _check_status(status)
        _check_status(release_status)

        frame_format = self._FRAME_FORMATS.get(header.uiMediaType)
        if frame_format is None:
            raise RuntimeError("The SDK returned an unsupported image format.")
        channels, image_format = frame_format
        height, width = header.iHeight, header.iWidth
        size = height * width * channels
        if height <= 0 or width <= 0 or size != header.uBytes or size > self._frame_buffer_size:
            raise RuntimeError("The SDK returned an invalid image size.")
        buffer = (c_ubyte * size).from_address(self._frame_buffer)
        shape = (height, width) if channels == 1 else (height, width, channels)
        self._frame = np.frombuffer(buffer, dtype=np.uint8).reshape(shape).copy()
        self._frame_format = image_format
        return self._frame

    def get_qimg(self) -> QImage:
        frame = self._frame
        if frame is None:
            return QImage()
        height, width = frame.shape[:2]
        return QImage(frame.data, width, height, frame.strides[0], self._frame_format).copy()
