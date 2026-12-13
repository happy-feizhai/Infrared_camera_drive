import os
import sys
from ctypes import c_ubyte

import cv2
import mvsdk
import numpy as np
from PySide6 import QtCore
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QImage, QIntValidator, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


# 确定平台插件的路径
if hasattr(sys, "_MEIPASS"):
    plugin_path = os.path.join(sys._MEIPASS, "PySide6", "plugins", "platforms")
else:
    plugin_path = os.path.join(os.path.dirname(QtCore.__file__), "plugins", "platforms")

os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = plugin_path


class CameraDriver(QWidget):
    """MindVision version of the original Basler viewer.

    保持原有界面与函数名基本一致，仅将底层相机实现替换为 MindVision SDK。
    """

    def __init__(self, ui = None):
        if isinstance(ui, QWidget):
            self.ui = ui

        # self.setWindowTitle("MindVision Infrared Camera Viewer")

        # self.exposure_mode_label = QLabel("Exposure Mode:", self)
        # self.exposure_mode_edit = QComboBox(self)
        # MindVision 实际只支持常规曝光控制，TriggerWidth 不做映射。
        self.ui.exposure_mode_edit.addItems(["Timed"])

        # self.exposure_time_label = QLabel("Exposure Time (us):", self)
        # self.exposure_time_edit = QLineEdit(self)
        # self.exposure_time_edit.setValidator(QIntValidator(1, 10000000))
        # self.exposure_time_edit.setText("30000")
        #
        # self.auto_exposure_label = QLabel("Auto Exposure:", self)
        # self.auto_exposure_edit = QComboBox(self)
        # self.auto_exposure_edit.addItems(["Off", "Once", "Continuous"])
        #
        # self.auto_gain_label = QLabel("Auto Gain:", self)
        # self.auto_gain_edit = QComboBox(self)
        # self.auto_gain_edit.addItems(["Off", "Once", "Continuous"])
        self.ui.auto_gain_edit.setEnabled(False)

        # self.gain_label = QLabel("Gain:", self)
        # self.gain_edit = QLineEdit(self)
        # self.gain_edit.setValidator(QIntValidator(0, 255))
        # self.gain_edit.setText("0")

        # self.set_parameters_button = QPushButton("Set Parameters", self)
        # self.set_parameters_button.clicked.connect(self.set_camera_parameters)

        # self.open_button = QPushButton("Open Camera", self)
        # self.open_button.clicked.connect(self.start_camera)

        # self.close_button = QPushButton("Close Camera", self)
        # self.close_button.clicked.connect(self.close_camera)

        # self.image_label = QLabel(self)
        # self.image_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # self.image_label.setAlignment(Qt.AlignCenter)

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
        self.camera_cap = None
        self.frame_buffer = None
        self.frame_buffer_size = 0
        self.is_mono = False
        # self.timer = QTimer(self)
        # self.timer.timeout.connect(self.update_frame)

        self._sdk_initialized = False

    def _init_sdk_once(self):
        if not self._sdk_initialized:
            mvsdk.CameraSdkInit(1)
            self._sdk_initialized = True

    def _apply_output_format(self):
        if self.camera is None:
            return
        if self.is_mono:
            mvsdk.CameraSetIspOutFormat(self.camera, mvsdk.CAMERA_MEDIA_TYPE_MONO8)
        else:
            mvsdk.CameraSetIspOutFormat(self.camera, mvsdk.CAMERA_MEDIA_TYPE_BGR8)

    def _allocate_frame_buffer(self):
        if self.camera_cap is None:
            return

        channels = 1 if self.is_mono else 3
        width_max = self.camera_cap.sResolutionRange.iWidthMax
        height_max = self.camera_cap.sResolutionRange.iHeightMax
        self.frame_buffer_size = width_max * height_max * channels

        if self.frame_buffer is not None:
            mvsdk.CameraAlignFree(self.frame_buffer)
            self.frame_buffer = None

        self.frame_buffer = mvsdk.CameraAlignMalloc(self.frame_buffer_size, 16)
        if not self.frame_buffer:
            raise RuntimeError("Failed to allocate frame buffer.")

    def start_camera(self):
        self.close_camera()
        self._init_sdk_once()

        dev_list = mvsdk.CameraEnumerateDevice()
        if not dev_list:
            self.ui.image_label.setText("No MindVision camera found")
            return

        dev_info = dev_list[0]

        try:
            self.camera = mvsdk.CameraInit(dev_info, -1, -1)
            self.camera_cap = mvsdk.CameraGetCapability(self.camera)
            self.is_mono = bool(self.camera_cap.sIspCapacity.bMonoSensor)

            self._apply_output_format()

            # 连续采集模式
            mvsdk.CameraSetTriggerMode(self.camera, 0)
            mvsdk.CameraPlay(self.camera)

            self._allocate_frame_buffer()
            self.set_camera_parameters()
            # self.timer.start(30)
            self.ui.image_label.setText("")
        except Exception as exc:
            self.ui.image_label.setText(f"Open camera failed: {exc}")
            self.close_camera()

    def close_camera(self):
        # self.timer.stop()

        if self.camera is not None:
            try:
                mvsdk.CameraStop(self.camera)
            except Exception:
                pass
            try:
                mvsdk.CameraUnInit(self.camera)
            except Exception:
                pass
            self.camera = None

        if self.frame_buffer is not None:
            try:
                mvsdk.CameraAlignFree(self.frame_buffer)
            except Exception:
                pass
            self.frame_buffer = None

        self.camera_cap = None
        self.is_mono = False

    def _set_manual_exposure_and_gain(self):
        exposure_text = self.ui.exposure_time_edit.text().strip()
        gain_text = self.ui.gain_edit.text().strip()

        if exposure_text:
            mvsdk.CameraSetExposureTime(self.camera, float(exposure_text))

        if gain_text:
            # MindVision 的 gain 是模拟增益；手册说明仅在手动曝光模式时手动调节有效。
            mvsdk.CameraSetAnalogGain(self.camera, int(gain_text))

    def _set_auto_exposure_mode(self, mode_text):
        if mode_text == "Off":
            mvsdk.CameraSetAeState(self.camera, 0)
            return

        # MindVision SDK 的 Python 接口中是开/关自动曝光。
        # 为了尽量保持 Basler 原程序的 UI 语义：
        # - Continuous: 直接开启自动曝光
        # - Once: 开启自动曝光，短暂稳定后自动关闭
        mvsdk.CameraSetAeState(self.camera, 1)
        if mode_text == "Once":
            QTimer.singleShot(800, self._disable_auto_exposure_if_camera_alive)

    def _set_auto_gain_mode(self, mode_text):
        # MindVision 手册里没有独立的 GainAuto=Off/Once/Continuous 三态接口；
        # 亮度自动调节由自动曝光统一管理。因此这里尽量兼容原 UI：
        # 只要用户选择了 Auto Gain 的 Once/Continuous，就开启 AE。
        if mode_text == "Off":
            return

        mvsdk.CameraSetAeState(self.camera, 1)
        if mode_text == "Once":
            QTimer.singleShot(800, self._disable_auto_exposure_if_camera_alive)

    def _disable_auto_exposure_if_camera_alive(self):
        if self.camera is None:
            return
        try:
            mvsdk.CameraSetAeState(self.camera, 0)
        except Exception:
            pass

    def set_camera_parameters(self):
        if self.camera is None:
            return

        try:
            # 先设置为连续采集。
            mvsdk.CameraSetTriggerMode(self.camera, 0)

            exposure_mode = self.ui.exposure_mode_edit.currentText()
            auto_exposure = self.ui.auto_exposure_edit.currentText()
            auto_gain = self.ui.auto_gain_edit.currentText()

            # TriggerWidth 在 MindVision 这套接口里没有与 Basler 完全一致的直接映射。
            # 为了保持函数功能可用，这里退化为普通手动/自动曝光控制。
            if exposure_mode == "TriggerWidth":
                self.ui.image_label.setText(
                    "MindVision SDK does not provide Basler-style TriggerWidth exposure in this demo; using Timed mode."
                )

            if auto_exposure == "Off" and auto_gain == "Off":
                mvsdk.CameraSetAeState(self.camera, 0)
                self._set_manual_exposure_and_gain()
            else:
                self._set_auto_exposure_mode(auto_exposure)
                self._set_auto_gain_mode(auto_gain)
                if auto_exposure == "Off" and auto_gain != "Off":
                    # 尽力兼容原 UI：MindVision 中没有独立自动增益，因此仍通过 AE 实现。
                    self.ui.image_label.setText(
                        "MindVision SDK has no separate GainAuto mode; Auto Gain is approximated with Auto Exposure."
                    )
        except Exception as exc:
            self.ui.image_label.setText(f"Set parameters failed: {exc}")

    def update_frame(self):
        if self.camera is None or self.frame_buffer is None:
            return

        try:
            raw_data, frame_head = mvsdk.CameraGetImageBuffer(self.camera, 200)
            try:
                mvsdk.CameraImageProcess(self.camera, raw_data, self.frame_buffer, frame_head)
            finally:
                mvsdk.CameraReleaseImageBuffer(self.camera, raw_data)

            channels = 1 if frame_head.uiMediaType == mvsdk.CAMERA_MEDIA_TYPE_MONO8 else 3
            frame_data = (c_ubyte * frame_head.uBytes).from_address(self.frame_buffer)
            frame = np.frombuffer(frame_data, dtype=np.uint8)
            frame = frame.reshape((frame_head.iHeight, frame_head.iWidth, channels))
            if channels == 1:
                frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2RGB)
            else:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            h, w = frame.shape[:2]
            bytes_per_line = frame.strides[0]
            self.q_img = QImage(frame.data, w, h, bytes_per_line, QImage.Format_RGB888)
            # pixmap = QPixmap.fromImage(q_img)
            # self.image_label.setPixmap(
            #     pixmap.scaled(self.image_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            # )
        except mvsdk.CameraException as exc:
            if exc.error_code != mvsdk.CAMERA_STATUS_TIME_OUT:
                self.ui.image_label.setText(f"Grab frame failed: {exc}")
        except Exception as exc:
            self.ui.image_label.setText(f"Update frame failed: {exc}")

    def get_qimg(self):
        return self.q_img

    def closeEvent(self, event):
        self.close_camera()
        super().closeEvent(event)


if __name__ == "__main__":
    pass
    # app = QApplication(sys.argv)
    # viewer = CameraViewer()
    # viewer.show()
    # sys.exit(app.exec())
