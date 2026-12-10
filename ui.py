"""Select a camera brand, then run its driver in the shared main window."""

import importlib
import sys

from PySide6.QtWidgets import *
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QImage, QPixmap, QIntValidator

DRIVER_MODULES = {
    "MindVision": "infrared_camera_drive_mindvision",
    "Basler": "infrared_camera_drive_basler",
}


class CameraSelectionDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Select Camera")
        self.setFixedSize(280, 140)
        self.driver_module = None
        self.camera_type_edit = QComboBox(self)
        self.camera_type_edit.addItems(DRIVER_MODULES)
        self.confirm_button = QPushButton("Confirm", self)
        self.confirm_button.setDefault(True)
        self.confirm_button.clicked.connect(self.accept)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Camera type:", self))
        layout.addWidget(self.camera_type_edit)
        layout.addWidget(self.confirm_button)

    def accept(self):
        camera_type = self.camera_type_edit.currentText()
        try:
            # Loading only this module also loads only the selected vendor's SDK.
            self.driver_module = importlib.import_module(DRIVER_MODULES[camera_type])
        except Exception as exc:
            QMessageBox.critical(
                self, "Camera driver unavailable",
                f"Could not load the {camera_type} driver.\n"
                f"Check that its SDK and Python dependencies are installed.\n\n{exc}",
            )
            return
        super().accept()

class CameraWindow(QWidget):
    def __init__(self, camera_type):
        super().__init__()
        self.setWindowTitle(camera_type + "Camera Viewer")

        self.exposure_mode_label = QLabel("Exposure Mode:", self)
        self.exposure_mode_edit = QComboBox(self)
        # self.exposure_mode_edit.addItems(["Timed", "TriggerWidth"])

        self.exposure_time_label = QLabel("Exposure Time (us):", self)
        self.exposure_time_edit = QLineEdit(self)
        self.exposure_time_edit.setValidator(QIntValidator(30, 10000000))

        self.auto_exposure_label = QLabel("Auto Exposure", self)
        self.auto_exposure_edit = QComboBox(self)
        self.auto_exposure_edit.addItems(["Off", "Once", "Continuous"])

        self.auto_gain_label = QLabel("Auto Gain:", self)
        self.auto_gain_edit = QComboBox(self)
        self.auto_gain_edit.addItems(["Off", "Once", "Continuous"])

        self.gain_label = QLabel("Gain:", self)
        self.gain_edit = QLineEdit(self)
        self.gain_edit.setValidator(QIntValidator(0, 23))

        self.set_parameters_button = QPushButton("Set Parameters", self)
        self.open_button = QPushButton("Open Camera", self)
        self.close_button = QPushButton("Close Camera", self)

        self.image_label = QLabel(self)
        self.image_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.image_label.setAlignment(Qt.AlignCenter)

        layout = QVBoxLayout(self)
        for widget in (
            self.exposure_mode_label, self.exposure_mode_edit,
            self.exposure_time_label, self.exposure_time_edit,
            self.auto_exposure_label, self.auto_exposure_edit,
            self.auto_gain_label, self.auto_gain_edit,
            self.gain_label, self.gain_edit,
            self.set_parameters_button, self.open_button, self.close_button,
            self.image_label,
        ):
            layout.addWidget(widget)


class MainWindow(CameraWindow):
    def __init__(self, camera_type, driver_module):
        super().__init__(camera_type)
        self.driver = driver_module.CameraDriver(self)
        self.set_parameters_button.clicked.connect(self.driver.set_camera_parameters)
        self.open_button.clicked.connect(self.start_camera)
        self.close_button.clicked.connect(self.close_camera)

        self.timer = QTimer(self)

    def start_camera(self):
        self.driver.start_camera()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(30)

    def update_frame(self):
        self.driver.update_frame()
        qimg = self.driver.get_qimg()
        pixmap = QPixmap.fromImage(qimg)
        self.image_label.setPixmap(pixmap.scaled(self.image_label.size(), Qt.KeepAspectRatio))

    def close_camera(self):
        self.driver.close_camera()
        self.timer.stop()


def main():
    app = QApplication(sys.argv)
    # Closing the selection dialog must not terminate the application before
    # the main window has been created. Cancel still returns without an event loop.
    app.setQuitOnLastWindowClosed(False)
    selection = CameraSelectionDialog()
    if selection.exec() != QDialog.Accepted:
        return 0
    window = MainWindow(selection.camera_type_edit.currentText(), selection.driver_module)
    window.show()
    app.setQuitOnLastWindowClosed(True)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
