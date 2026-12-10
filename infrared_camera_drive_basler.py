import sys
from PySide6 import QtCore
from PySide6.QtWidgets import *
from PySide6.QtGui import QImage, QPixmap, QIntValidator
from PySide6.QtCore import QTimer, Qt
from pypylon import pylon
import cv2

import os
import sys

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

# class CameraViewer(QWidget):
class CameraDriver(object):
    def __init__(self, ui = None):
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
        #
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

    def start_camera(self):
        if self.camera is not None:
            self.camera.StopGrabbing()
            self.camera.Close()

        self.camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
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
        if self.camera is None:
            return

        self.camera.ExposureAuto.SetValue(self.ui.auto_exposure_edit.currentText())
        if self.camera.ExposureAuto.GetValue() == "Off":
            self.camera.ExposureMode.SetValue(self.ui.exposure_mode_edit.currentText())
            if self.camera.ExposureMode.GetValue() == "Timed":
                self.camera.ExposureTime.SetValue(int(self.ui.exposure_time_edit.text()))
        self.camera.GainAuto.SetValue(self.ui.auto_gain_edit.currentText())
        if self.camera.GainAuto.GetValue() == "Off":
            self.camera.Gain.SetValue(float(self.ui.gain_edit.text()))


    def update_frame(self):
        grabResult = self.camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
        if grabResult is not None and grabResult.GrabSucceeded():
            self.raw_img = grabResult.Array
            # img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            # h, w, ch = img.shape
            # bytesPerLine = ch * w
            # qImg = QImage(img.data, w, h, bytesPerLine, QImage.Format_RGB888)
            # pixmap = QPixmap.fromImage(qImg)
            # self.image_label.setPixmap(pixmap.scaled(self.image_label.size(), Qt.KeepAspectRatio))
            grabResult.Release()
            return self.raw_img

    def get_qimg(self):
        return QImage(self.raw_img.data, 2048, 2048, QImage.Format.Format_Grayscale8)


if __name__ == "__main__":
    pass
    # app = QApplication(sys.argv)
    # viewer = CameraViewer()
    # viewer.show()
    # sys.exit(app.exec())