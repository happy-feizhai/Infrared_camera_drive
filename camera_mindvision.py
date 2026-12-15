"""MindVision acquisition and device settings."""

from ctypes import c_ubyte
from time import perf_counter

import numpy as np
from numpy.typing import NDArray

if __package__:
    from . import mvsdk
else:
    import mvsdk

MODEL_NAME = 'MV-GEF401GM'


class CameraDriver:
    AcquisitionMode_Continuous = "Continuous"
    ExposureMode_Timed = "Timed"
    ExposureAuto_Off = "Off"
    ExposureAuto_Continuous = "Continuous"
    PixelFormat_Mono8 = "Mono8"
    PixelFormat_BGR8 = "BGR8"
    PixelFormat_RGB8 = "RGB8"

    _EXPOSURE_AUTO_MODES = (ExposureAuto_Off, ExposureAuto_Continuous)
    _OUTPUT_FORMATS = {
        PixelFormat_Mono8: mvsdk.CAMERA_MEDIA_TYPE_MONO8,
        PixelFormat_BGR8: mvsdk.CAMERA_MEDIA_TYPE_BGR8,
        PixelFormat_RGB8: mvsdk.CAMERA_MEDIA_TYPE_RGB8,
    }
    _CHANNELS = {
        mvsdk.CAMERA_MEDIA_TYPE_MONO8: 1,
        mvsdk.CAMERA_MEDIA_TYPE_BGR8: 3,
        mvsdk.CAMERA_MEDIA_TYPE_RGB8: 3,
    }
    _MAX_FRAME_RATE = 2**31 - 1

    def __init__(self) -> None:
        self.camera: int | None = None
        self.camera_cap: mvsdk.tSdkCameraCapbility | None = None
        self._frame_buffer: int | None = None
        self._frame_buffer_size = 0
        self.model_name: str | None = None
        self._pixel_format: str | None = None
        self._streaming = False
        self._frame_rate_supported = False
        self._use_soft_trigger = False
        self._target_fps = 0
        self._next_trigger = 0.0
        self._original_trigger_count: int | None = None
        self._sdk_initialized = False

    @staticmethod
    def _check_status(status: int) -> None:
        """Check the status code returned by an SDK call.

        Return None on success or raise CameraException with the error code.
        """
        if status != mvsdk.CAMERA_STATUS_SUCCESS:
            raise mvsdk.CameraException(status)

    def get_devices(self) -> list[mvsdk.tSdkCameraDevInfo]:
        """Scan for MindVision cameras, initializing the SDK on the first call.

        Return a list of SDK device records, or an empty list if no cameras are found.
        """
        if not self._sdk_initialized:
            self._check_status(mvsdk.CameraSdkInit(1))
            self._sdk_initialized = True
        devices = mvsdk.CameraEnumerateDevice()
        status = mvsdk.GetLastError()
        if status == mvsdk.CAMERA_STATUS_NO_DEVICE_FOUND:
            return []
        self._check_status(status)
        return devices

    def get_model_names(self) -> list[str]:
        """Return the product names of detected cameras in discovery order.

        Pass a name from this list to start_camera() to select a model.
        """
        return [device.GetProductName() for device in self.get_devices()]

    def is_connected(self, model_name: str | None = None) -> bool:
        """Check whether a camera is visible to the SDK.

        Omit model_name to return True for any detected camera. If supplied,
        the name must match a detected camera's product name exactly.
        """
        models = self.get_model_names()
        return bool(models) if model_name is None else model_name in models

    def add_camera(self, model_name: str | None = None) -> int | None:
        """Open the first camera whose product name matches model_name.

        Omit model_name to open the first detected camera. Return its SDK handle
        or None if no device matches. Use start_camera() to also start streaming.
        """
        for device in self.get_devices():
            if model_name is None or device.GetProductName() == model_name:
                handle = mvsdk.CameraInit(device, -1, -1)
                self.model_name = device.GetProductName()
                self._use_soft_trigger = self.model_name == MODEL_NAME
                return handle
        return None

    def is_open(self) -> bool:
        return self.camera is not None

    def is_streaming(self) -> bool:
        return self._streaming

    def get_pixel_format(self) -> str | None:
        return self._pixel_format

    def get_image_size(self) -> tuple[int, int]:
        size = mvsdk.CameraGetImageResolution(self.camera)
        self._check_status(mvsdk.GetLastError())
        return size.iWidth, size.iHeight

    def get_gain_range(self) -> tuple[int, int]:
        limits = self.camera_cap.sExposeDesc
        return limits.uiAnalogGainMin, limits.uiAnalogGainMax

    def get_exposure_range(self) -> tuple[float, float]:
        low, high, _ = mvsdk.CameraGetExposureTimeRange(self.camera)
        self._check_status(mvsdk.GetLastError())
        return low, high

    def get_exposure_auto(self) -> str:
        if not self.camera_cap.sIspCapacity.bAutoExposure:
            return self.ExposureAuto_Off
        enabled = mvsdk.CameraGetAeState(self.camera)
        self._check_status(mvsdk.GetLastError())
        return self.ExposureAuto_Continuous if enabled else self.ExposureAuto_Off

    def get_capabilities(self) -> dict:
        isp = self.camera_cap.sIspCapacity
        return {
            "acquisition_modes": (self.AcquisitionMode_Continuous,),
            "pixel_formats": self.get_pixel_formats(),
            "exposure_modes": (self.ExposureMode_Timed,),
            "auto_exposure": self._EXPOSURE_AUTO_MODES if isp.bAutoExposure else ("Off",),
            "auto_gain": (),
            "manual": bool(isp.bManualExposure),
            "gain_step": self.camera_cap.sExposeDesc.fAnalogGainStep,
            "frame_rate": self._frame_rate_supported,
            "soft_trigger": self._use_soft_trigger,
            "acquisition_mode": self.AcquisitionMode_Continuous,
            "exposure_mode": self.ExposureMode_Timed,
            "gain_auto": None,
        }

    def set_acquisition_mode(self, mode: str) -> bool:
        """Set mode to "Continuous" to acquire frames without a trigger.

        Return True on success or False if the camera is closed or the mode is unsupported.
        """
        if self.camera is None or mode != self.AcquisitionMode_Continuous:
            return False
        trigger_mode = 1 if self._target_fps else 0
        self._check_status(mvsdk.CameraSetTriggerMode(self.camera, trigger_mode))
        return True

    def set_acquisition_frame_rate(self, framerate: float) -> bool:
        """Set framerate in whole frames per second, or pass 0 for the maximum.

        On MV-GEF401GM, poll update_frame frequently to drive software triggers.
        Exposure, transmission and polling speed can limit the delivered rate.
        """
        if self.camera is None or not self._frame_rate_supported:
            return False
        if not 0 <= framerate <= self._MAX_FRAME_RATE or framerate != int(framerate):
            return False

        rate = int(framerate)
        if self._use_soft_trigger:
            return self._set_trigger_rate(rate)
        status = mvsdk.CameraSetFrameRate(self.camera, rate)
        if status == mvsdk.CAMERA_STATUS_NOT_SUPPORTED:
            self._frame_rate_supported = False
            return False
        if status in (
            mvsdk.CAMERA_STATUS_PARAMETER_INVALID,
            mvsdk.CAMERA_STATUS_PARAMETER_OUT_OF_BOUND,
            mvsdk.CAMERA_STATUS_OUT_OF_RANGE,
        ):
            return False
        self._check_status(status)
        return mvsdk.CameraGetFrameRate(self.camera) == rate

    def get_acquisition_frame_rate(self) -> int | None:
        """Return the requested FPS limit, not measured throughput."""
        if self.camera is None or not self._frame_rate_supported:
            return None
        return self._target_fps if self._use_soft_trigger else mvsdk.CameraGetFrameRate(self.camera)

    def _set_trigger_rate(self, rate: int) -> bool:
        # MV-GEF401GM echoes CameraSetFrameRate even when acquisition stays free-running.
        was_streaming = self._streaming
        self.stop()
        try:
            if rate and self._original_trigger_count is None:
                count = mvsdk.CameraGetTriggerCount(self.camera)
                self._check_status(mvsdk.GetLastError())
                self._check_status(mvsdk.CameraSetTriggerCount(self.camera, 1))
                self._original_trigger_count = count
            self._check_status(mvsdk.CameraSetTriggerMode(self.camera, int(rate > 0)))
            self._target_fps = rate
            if not rate and self._original_trigger_count is not None:
                self._check_status(mvsdk.CameraSetTriggerCount(self.camera, self._original_trigger_count))
                self._original_trigger_count = None
            self._check_status(mvsdk.CameraClearBuffer(self.camera))
            return True
        finally:
            if was_streaming:
                self.start()

    def get_pixel_formats(self) -> tuple[str, ...]:
        """Return the output formats available to set_pixel_format().

        The tuple contains "Mono8" for monochrome sensors or "BGR8" and "RGB8"
        for color sensors. It is empty until camera capabilities are available.
        """
        if self.camera_cap is None:
            return ()
        if self.camera_cap.sIspCapacity.bMonoSensor:
            return (self.PixelFormat_Mono8,)
        return (self.PixelFormat_BGR8, self.PixelFormat_RGB8)

    def set_pixel_format(self, pixel_format: str) -> bool:
        """Choose the pixel layout for subsequent frames.

        Pass a pixel_format from get_pixel_formats(). Return True on success or
        False if the camera is closed or the format is unsupported.
        """
        if self.camera is None or pixel_format not in self.get_pixel_formats():
            return False
        self._check_status(mvsdk.CameraSetIspOutFormat(self.camera, self._OUTPUT_FORMATS[pixel_format]))
        self._pixel_format = pixel_format
        return True

    def set_exposure_auto(self, auto: str) -> bool:
        """Set auto to "Off" for manual exposure or "Continuous" for automatic exposure.

        Return True if the mode is accepted or False if it is unavailable or invalid.
        """
        if self.camera is None or self.camera_cap is None:
            return False
        if auto not in self._EXPOSURE_AUTO_MODES:
            return False
        if not self.camera_cap.sIspCapacity.bAutoExposure:
            return auto == self.ExposureAuto_Off

        self._check_status(mvsdk.CameraSetAeState(self.camera, auto == self.ExposureAuto_Continuous))
        return True

    def set_exposure_mode(self, mode: str) -> bool:
        """Check the requested exposure mode before setting a manual exposure time.

        Return True only when the camera is open and mode is "Timed".
        This check leaves the camera settings unchanged.
        """
        return self.camera is not None and mode == self.ExposureMode_Timed

    def _is_manual_exposure_active(self) -> bool:
        """Check whether manual exposure time and gain can be set.

        Return True only if the open camera supports manual exposure and
        automatic exposure is off or unsupported.
        """
        if self.camera is None or self.camera_cap is None:
            return False
        capacity = self.camera_cap.sIspCapacity
        if not capacity.bManualExposure:
            return False
        if not capacity.bAutoExposure:
            return True
        return self.get_exposure_auto() == self.ExposureAuto_Off

    def set_exposure_time(self, us: float) -> bool:
        """Set the manual exposure duration in microseconds.

        Pass the duration as us after disabling automatic exposure. Return True
        on success or False if manual control is unavailable or the duration
        is nonpositive or outside the camera's range.
        """
        if self.camera is None or not self._is_manual_exposure_active():
            return False
        minimum, maximum = self.get_exposure_range()
        if not (0 < us and minimum <= us <= maximum):
            return False
        self._check_status(mvsdk.CameraSetExposureTime(self.camera, us))
        return True

    def get_exposure_time(self) -> float | None:
        """Read the current exposure duration in microseconds.

        Call after setting exposure to read back the actual duration.
        Return None if the camera is closed.
        """
        if self.camera is None:
            return None
        exposure = mvsdk.CameraGetExposureTime(self.camera)
        self._check_status(mvsdk.GetLastError())
        return exposure

    def set_gain_auto(self, auto: str) -> bool:
        """Check whether the requested automatic gain mode is supported.

        Separate auto gain control is not supported by MindVision cameras.
        Auto gain control is determined by auto exposure control.
        """
        return False

    def set_gain(self, gain: float) -> bool:
        """Set the manual analog gain in the SDK's integer units.

        With automatic exposure off, pass a whole number within the camera's
        gain range. Return True on success or False if manual gain is unavailable
        or the value is invalid.
        """
        if self.camera is None or self.camera_cap is None or not self._is_manual_exposure_active():
            return False
        limits = self.camera_cap.sExposeDesc
        if not limits.uiAnalogGainMin <= gain <= limits.uiAnalogGainMax or gain != int(gain):
            return False
        self._check_status(mvsdk.CameraSetAnalogGain(self.camera, int(gain)))
        return self.get_gain() == gain

    def get_gain(self) -> int | None:
        """Read the current analog gain in the same integer units used by set_gain().

        Return the gain value, or None if the camera is closed.
        """
        if self.camera is None:
            return None
        gain = mvsdk.CameraGetAnalogGain(self.camera)
        self._check_status(mvsdk.GetLastError())
        return gain

    def set_trigger_selector(self, trigger: str) -> bool:
        """Handle trigger selection calls from the shared camera interface.

        The driver ignores the trigger name and always returns False because
        MindVision does not support a separate trigger selector.
        """
        return False

    def start_camera(self, model_name: str | None = None) -> None:
        """Close any current camera, open a matching device, and start streaming.

        Pass an exact product name as model_name or omit it to use the first camera.
        Return None on success. If no device matches, raise RuntimeError.
        """
        self.open(model_name)
        try:
            self.start()
        except Exception:
            self.close_camera()
            raise

    def open(self, model_name: str | None = None) -> None:
        """Prepare the camera and its ISP buffer before acquisition starts."""
        self.close_camera()
        self.camera = self.add_camera(model_name)
        if self.camera is None:
            detail = f" ({model_name})" if model_name is not None else ""
            raise RuntimeError(f"No MindVision camera found{detail}")

        try:
            self.camera_cap = mvsdk.CameraGetCapability(self.camera)
            self._check_status(mvsdk.GetLastError())
            formats = self.get_pixel_formats()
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

            if self._use_soft_trigger:
                self._frame_rate_supported = True
                return
            try:
                mvsdk.CameraGetFrameRate(self.camera)
            except mvsdk.CameraException:
                # The numeric FPS API is available only on some camera models.
                self._frame_rate_supported = False
            else:
                self._frame_rate_supported = True
        except Exception:
            self.close_camera()
            raise

    def close_camera(self) -> None:
        """Stop acquisition, close the camera, and release the frame buffer.

        Call this when finished or before switching cameras. It returns None
        and is safe to call again after the camera has closed.
        """
        camera, self.camera = self.camera, None
        count, self._original_trigger_count = self._original_trigger_count, None
        self._target_fps = 0
        self._use_soft_trigger = False
        buffer, self._frame_buffer = self._frame_buffer, None
        self.camera_cap = None
        self._streaming = False
        self.model_name = None
        self._pixel_format = None
        self._frame_buffer_size = 0
        self._frame_rate_supported = False
        try:
            if camera is not None:
                try:
                    if count is not None:
                        mvsdk.CameraSetTriggerMode(camera, 0)
                        mvsdk.CameraSetTriggerCount(camera, count)
                    mvsdk.CameraStop(camera)
                finally:
                    self._check_status(mvsdk.CameraUnInit(camera))
        finally:
            if buffer:
                mvsdk.CameraAlignFree(buffer)

    def start(self) -> None:
        """Start or resume acquisition on an open camera after setup or stop().

        This returns None and does nothing if the camera is closed or already streaming.
        """
        if self.camera is not None and not self._streaming:
            self._check_status(mvsdk.CameraPlay(self.camera))
            self._next_trigger = 0.0
            self._streaming = True

    def stop(self) -> None:
        """Pause acquisition if streaming.

        Use this before changing settings, then call start() to resume.
        The camera stays open and the method returns None.
        """
        if self.camera is not None and self._streaming:
            # CameraStop is for teardown. Pause still permits parameter writes.
            self._check_status(mvsdk.CameraPause(self.camera))
            self._streaming = False

    def update_frame(self) -> NDArray[np.uint8] | None:
        """Poll the stream for one frame with a 1 ms timeout.

        Return a uint8 array shaped (height, width) for Mono8 or (height, width, 3)
        for BGR8 or RGB8. Return None if the stream is inactive or the poll times out.
        """
        if self.camera is None or not self._frame_buffer or not self._streaming:
            return None
        if self._target_fps:
            now = perf_counter()
            if now >= self._next_trigger:
                status = mvsdk.CameraSoftTrigger(self.camera)
                # A busy camera can still have a completed frame waiting.
                if status not in (mvsdk.CAMERA_AIA_BUSY, mvsdk.CAMERA_STATUS_BUSY):
                    self._check_status(status)
                period = 1.0 / self._target_fps
                # Keep the cadence across small timer delays, skipping missed periods.
                self._next_trigger += period
                if self._next_trigger <= now:
                    self._next_trigger = now + period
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
        self._check_status(status)
        self._check_status(release_status)

        channels = self._CHANNELS.get(header.uiMediaType)
        if channels is None:
            raise RuntimeError("The SDK returned an unsupported image format.")
        height, width = header.iHeight, header.iWidth
        size = height * width * channels
        if height <= 0 or width <= 0 or size != header.uBytes or size > self._frame_buffer_size:
            raise RuntimeError("The SDK returned an invalid image size.")
        buffer = (c_ubyte * size).from_address(self._frame_buffer)
        shape = (height, width) if channels == 1 else (height, width, channels)
        return np.frombuffer(buffer, dtype=np.uint8).reshape(shape).copy()
