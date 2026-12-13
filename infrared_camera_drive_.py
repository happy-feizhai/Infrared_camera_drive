"""Select a camera brand, then run its driver in the shared main window."""

import importlib
import sys

from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QLabel, QMessageBox, QPushButton, QVBoxLayout,
)

from camera_viewer_ui import CameraWindow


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


class MainWindow(CameraWindow):
    def __init__(self, camera_type, driver_module):
        super().__init__(camera_type)
        self.connect_camera(driver_module.CameraDriver(self))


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
