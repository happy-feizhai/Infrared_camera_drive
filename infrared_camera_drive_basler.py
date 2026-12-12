import sys
from PySide6 import QtCore
from PySide6.QtWidgets import *
from PySide6.QtGui import QImage, QPixmap, QIntValidator
from PySide6.QtCore import QTimer, Qt
from pyparsing.tools.cvt_pyparsing_pep8_names import camel_to_snake
from pypylon import pylon
import cv2

import os
import sys

from ui import CameraWindow

# 确定平台插件的路径
if hasattr(sys, '_MEIPASS'):
    # 如果是 PyInstaller 打包后的应用，这部分通常不需要改变
    plugin_path = os.path.join(sys._MEIPASS, 'PySide6', 'plugins', 'platforms')
else:
    # 2. 在普通 Python 环境中，路径结构有所不同
    # 通常 PySide6 的插件位于其包目录下的 'plugins/platforms'
    plugin_path = os.path.join(os.path.dirname(QtCore.__file__), "plugins", "platforms")

# 设置环境变量
os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = plugin_path

MODEL_NAME = "acA2040-90umNIR"

# class CameraViewer(QWidget):
class CameraDriver(object):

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

    def __init__(self, ui: CameraWindow = None):
        if isinstance(ui, QWidget):
            self.ui = ui




        # super().__init__()
        # self.setWindowTitle("Basler Infrared Camera Viewer")
        #
        # self.exposure_mode_label = QLabel("Exposure Mode:", self)
        # self.exposure_mode_edit = QComboBox(self)
        self.ui.exposure_mode_edit.addItems(["Timed", "TriggerWidth"])
        #
        # self.exposure_time_label = QLabel("Exposure Time (us):", self)
        # self.exposure_time_edit = QLineEdit(self)
        # self.exposure_time_edit.setValidator(QIntValidator(30, 10000000))
        #
        # self.auto_exposure_label = QLabel("Auto Exposure", self)
        # self.auto_exposure_edit = QComboBox(self)
        # self.auto_exposure_edit.addItems(["Off", "Once", "Continuous"])
        #
        # self.auto_gain_label = QLabel("Auto Gain:", self)
        # self.auto_gain_edit = QComboBox(self)
        # self.auto_gain_edit.addItems(["Off", "Once", "Continuous"])
        #
        # self.gain_label = QLabel("Gain:", self)
        # self.gain_edit = QLineEdit(self)
        # self.gain_edit.setValidator(QIntValidator(0, 23))
        #
        # self.set_parameters_button = QPushButton("Set Parameters", self)
        # self.set_parameters_button.clicked.connect(self.set_camera_parameters)
        #
        # self.open_button = QPushButton("Open Camera", self)
        # self.open_button.clicked.connect(self.start_camera)
        #
        # self.close_button = QPushButton("Close Camera", self)
        # self.close_button.clicked.connect(self.close_camera)
        #
        # self.image_label = QLabel(self)
        # self.image_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # self.image_label.setAlignment(Qt.AlignCenter)

        self.ui.acquisition_frame_rate_edit.setPlaceholderText("Leave blank or enter 0 for no limit")
        self.ui.acquisition_frame_rate_edit.validator().setRange(1, 200)

        # self.layout = QVBoxLayout()
        # self.layout.addWidget(self.exposure_mode_label)
        # self.layout.addWidget(self.exposure_mode_edit)
        # self.layout.addWidget(self.exposure_time_label)
        # self.layout.addWidget(self.exposure_time_edit)
        # self.layout.addWidget(self.auto_exposure_label)
        # self.layout.addWidget(self.auto_exposure_edit)
        # self.layout.addWidget(self.auto_gain_label)
        # self.layout.addWidget(self.auto_gain_edit)
        # self.layout.addWidget(self.gain_label)
        # self.layout.addWidget(self.gain_edit)
        # self.layout.addWidget(self.set_parameters_button)
        # self.layout.addWidget(self.open_button)
        # self.layout.addWidget(self.close_button)
        # self.layout.addWidget(self.image_label)
        # self.setLayout(self.layout)

        self.camera = None
        # self.timer = QTimer(self)

    def get_devices(self) -> tuple[pylon.DeviceInfo, ...]:
        return pylon.TlFactory.GetInstance().EnumerateDevices()

    def get_model_names(self) -> list[str]:
        devices = self.get_devices()
        return [device.GetModelName() for device in devices]

    def is_connected(self):
        return MODEL_NAME in self.get_model_names()

    def add_camera(self, model_name: str):
        tlf = pylon.TlFactory.GetInstance()
        devices = self.get_devices()
        models = self.get_model_names()
        device = devices[models.index(model_name)]
        camera = pylon.InstantCamera(tlf.CreateDevice(device))
        return camera

    def set_acquisition_mode(self, mode: str):
        if self.camera is not None and mode in self.camera.AcquisitionMode.Symbolics:
            self.camera.AcquisitionMode.SetValue(mode)

    def set_acquisition_frame_rate(self, framerate: float):
        if self.camera is not None:
            if framerate:
                self.camera.AcquisitionFrameRateEnable.Value = True
                self.camera.AcquisitionFrameRate.Value = framerate
            else:
                self.camera.AcquisitionFrameRateEnable.Value = False
            # return True

    def set_pixel_format(self, format: str):
        if self.camera is not None and format in self.camera.PixelFormat.Symbolics:
            self.camera.PixelFormat.SetValue(format)
            # return True

    def set_exposure_auto(self, auto: str):
        if self.camera is not None and auto in self.camera.ExposureAuto.Symbolics:
            self.camera.ExposureAuto.SetValue(auto)
            # return True

    def set_exposure_mode(self, mode: str):
        if self.camera is not None and mode in self.camera.ExposureMode.Symbolics:
            self.camera.ExposureMode.SetValue(mode)
            # return True

    def set_exposure_time(self, us: float):
        if self.camera is not None and self.ExposureTimeMin <= us <= self.ExposureTimeMax:
            self.camera.ExposureTime.SetValue(int(us))

    def get_exposure_time(self) -> float | None:
        if self.camera is not None:
            return self.camera.ExposureTime.GetValue()

    def set_gain_auto(self, auto: str):
        if self.camera is not None and auto in self.camera.GainAuto.Symbolics:
            self.camera.GainAuto.SetValue(auto)
            # return True

    def set_gain(self, gain: str):
        if self.camera is not None and self.GainMin <= gain <= self.GainMax:
            self.camera.Gain.SetValue(gain)

    def get_gain(self) -> float | None:
        if self.camera is not None:
            return self.camera.Gain.GetValue()

    def set_trigger_selector(self, trigger: str):
        if self.camera is not None and trigger in self.camera.TriggerSelector.Symbolics:
            self.camera.TriggerSelector.SetValue(trigger)
            # return True

    def start(self):
        self.camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)

    def stop(self):
        self.camera.StopGrabbing()

    def start_camera(self):
        if self.camera is not None:
            self.camera.StopGrabbing()
            self.camera.Close()

        if self.is_connected():
            self.camera = self.add_camera(MODEL_NAME)

        self.camera.Open()
        self.camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)

        # self.timer.timeout.connect(self.update_frame)
        # self.timer.start(30)

    def close_camera(self):
        if self.camera is not None:
            # self.timer.stop()
            self.camera.StopGrabbing()
            self.camera.Close()

    def set_camera_parameters(self):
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

    def update_frame(self):
        if self.camera is None or not self.camera.IsGrabbing():
            return
        # Poll without blocking the UI at low frame rates or while waiting for a trigger.
        result = self.camera.RetrieveResult(0, pylon.TimeoutHandling_Return)
        if not result:
            return
        try:
            if result.GrabSucceeded():
                self.raw_img = result.Array
                return self.raw_img
        finally:
            result.Release()

    def get_qimg(self) -> QImage:
        image = self.raw_img
        if image.dtype.itemsize == 2:
            # pypylon unpacks both Mono12 and Mono12p into 16-bit arrays.
            image = cv2.convertScaleAbs(image, alpha=255 / 4095)
        height, width = image.shape
        return QImage(image.data, width, height, image.strides[0], QImage.Format.Format_Grayscale8)


if __name__ == "__main__":
    pass
    # app = QApplication(sys.argv)
    # viewer = CameraViewer()
    # viewer.show()
    # sys.exit(app.exec())