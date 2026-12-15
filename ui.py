"""Standalone test viewer for the same Camera API used by applications."""

import sys

import cv2
from PySide6.QtCore import QLocale, QTimer, Qt
from PySide6.QtGui import QCloseEvent, QDoubleValidator, QImage, QIntValidator, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

if __package__:
    from .camera import Camera, DRIVERS
    from .frame_buffer import Frame
else:
    from camera import Camera, DRIVERS
    from frame_buffer import Frame


class CameraSelectionDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Select Camera")
        self.camera_type_edit = QComboBox()
        self.camera_type_edit.addItems(DRIVERS)
        self.confirm_button = QPushButton("Confirm")
        self.confirm_button.clicked.connect(self.accept)
        layout = QVBoxLayout(self)
        layout.addWidget(self.camera_type_edit)
        layout.addWidget(self.confirm_button)
        self.resize(280, 100)

    def accept(self) -> None:
        try:
            self.camera = Camera(self.camera_type_edit.currentText())
        except (ImportError, OSError) as exc:
            QMessageBox.critical(self, "Camera driver unavailable", str(exc))
            return
        super().accept()


def to_qimage(frame: Frame) -> QImage:
    image = frame.image
    if frame.pixel_format in ("Mono12", "Mono12p"):
        image = cv2.convertScaleAbs(image, alpha=255 / 4095)
    fmt = {
        "BGR8": QImage.Format.Format_BGR888,
        "RGB8": QImage.Format.Format_RGB888,
        "Mono8": QImage.Format.Format_Grayscale8,
        "Mono12": QImage.Format.Format_Grayscale8,
        "Mono12p": QImage.Format.Format_Grayscale8,
    }[frame.pixel_format]
    height, width = image.shape[:2]
    return QImage(image.data, width, height, image.strides[0], fmt).copy()


class MainWindow(QWidget):
    def __init__(self, camera: Camera) -> None:
        super().__init__()
        self.camera = camera
        self.setWindowTitle("Infrared Camera Viewer")
        self.resize(720, 800)
        self.status = QLabel("Camera closed")
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.acquisition_mode_edit = QComboBox()
        self.acquisition_frame_rate_edit = QLineEdit()
        self.acquisition_frame_rate_edit.setPlaceholderText("0 for free run")
        self.pixel_format_edit = QComboBox()
        self.exposure_mode_edit = QComboBox()
        self.exposure_time_edit = QLineEdit()
        self.auto_exposure_edit = QComboBox()
        self.auto_gain_edit = QComboBox()
        self.gain_edit = QLineEdit()
        self.gain_label = QLabel("Gain")
        self.fps_label = QLabel("Target FPS")
        self.settings = QWidget()
        form = QFormLayout(self.settings)
        form.addRow("Acquisition mode", self.acquisition_mode_edit)
        form.addRow(self.fps_label, self.acquisition_frame_rate_edit)
        form.addRow("Pixel format", self.pixel_format_edit)
        form.addRow("Auto exposure", self.auto_exposure_edit)
        form.addRow("Exposure mode", self.exposure_mode_edit)
        form.addRow("Exposure time (µs)", self.exposure_time_edit)
        form.addRow("Auto gain", self.auto_gain_edit)
        form.addRow(self.gain_label, self.gain_edit)
        self.settings.setEnabled(False)
        self.set_parameters_button = QPushButton("Set Parameters")
        self.set_parameters_button.setEnabled(False)
        self.open_button = QPushButton("Open Camera")
        self.close_button = QPushButton("Close Camera")
        buttons = QHBoxLayout()
        for button in (self.open_button, self.set_parameters_button, self.close_button):
            buttons.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.settings)
        layout.addLayout(buttons)
        self.message = QLabel()
        layout.addWidget(self.message)
        layout.addWidget(self.image_label, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_frame)
        self.open_button.clicked.connect(self.start_camera)
        self.close_button.clicked.connect(self.close_camera)
        self.set_parameters_button.clicked.connect(self.set_camera_parameters)
        for combo in (self.auto_exposure_edit, self.exposure_mode_edit, self.auto_gain_edit):
            combo.currentTextChanged.connect(self._manual_controls)

    def _manual_controls(self) -> None:
        manual = self.auto_exposure_edit.currentText() == "Off"
        self.exposure_mode_edit.setEnabled(manual and self.exposure_mode_edit.count() > 1)
        self.exposure_time_edit.setEnabled(
            self.caps["manual"] and manual and self.exposure_mode_edit.currentText() == "Timed"
        )
        self.gain_edit.setEnabled(
            self.auto_gain_edit.currentText() == "Off" if self.caps["auto_gain"]
            else self.caps["manual"] and manual
        )

    def _load_controls(self) -> None:
        camera = self.camera
        self.caps = caps = camera.get_capabilities()
        for combo, options in (
            (self.acquisition_mode_edit, caps["acquisition_modes"]),
            (self.pixel_format_edit, caps["pixel_formats"]),
            (self.exposure_mode_edit, caps["exposure_modes"]),
            (self.auto_exposure_edit, caps["auto_exposure"]),
            (self.auto_gain_edit, caps["auto_gain"] or ("Linked to exposure",)),
        ):
            combo.clear()
            combo.addItems(options)
            combo.setEnabled(len(options) > 1)
        self.auto_exposure_edit.setCurrentText(camera.get_exposure_auto())
        self.acquisition_mode_edit.setCurrentText(caps["acquisition_mode"])
        self.exposure_mode_edit.setCurrentText(caps["exposure_mode"])
        if caps["auto_gain"]:
            self.auto_gain_edit.setCurrentText(caps["gain_auto"])
        self.pixel_format_edit.setCurrentText(camera.get_pixel_format())
        self.fps_label.setText("Target FPS (software trigger)" if caps["soft_trigger"] else "Target FPS")
        self.acquisition_frame_rate_edit.setEnabled(caps["frame_rate"])
        for field in (self.gain_edit, self.exposure_time_edit, self.acquisition_frame_rate_edit):
            field.clear()
            if field.validator() is None:
                integer = (field is self.gain_edit and caps["gain_step"] is not None
                           or field is self.acquisition_frame_rate_edit and caps["soft_trigger"])
                validator = QIntValidator(field) if integer else QDoubleValidator(field)
                validator.setLocale(QLocale.c())
                validator.setBottom(0)
                field.setValidator(validator)
        if caps["manual"]:
            self.gain_edit.validator().setRange(*camera.get_gain_range())
            self.exposure_time_edit.validator().setRange(*camera.get_exposure_range())
            self._read_back()
        self._manual_controls()

    def _read_back(self) -> None:
        gain = self.camera.get_gain()
        low, high = self.camera.get_gain_range()
        step = self.caps["gain_step"]
        multiplier = f", {gain * step:g}×" if step else ""
        self.gain_label.setText(f"Gain ({low:g}–{high:g}{multiplier})")
        self.gain_edit.setPlaceholderText(f"{gain:g}")
        self.exposure_time_edit.setPlaceholderText(f"{self.camera.get_exposure_time():g}")

    def start_camera(self) -> None:
        self.message.clear()
        try:
            self.camera.open()
            self._load_controls()
            self.camera.start()
        except Exception as exc:
            self.close_camera()
            self.message.setText(f"Open failed: {exc}")
            return
        self.open_button.setEnabled(False)
        self.settings.setEnabled(True)
        self.set_parameters_button.setEnabled(True)
        self.status.setText(f"{self.camera.model_name} · Waiting for frames")
        self.last_id = 0
        self.timer.start(30)

    def set_camera_parameters(self) -> None:
        settings = dict(
            acquisition_mode=self.acquisition_mode_edit.currentText(),
            pixel_format=self.pixel_format_edit.currentText(),
            exposure_auto=self.auto_exposure_edit.currentText(),
        )
        if settings["exposure_auto"] == "Off":
            settings["exposure_mode"] = self.exposure_mode_edit.currentText()
        if self.caps["auto_gain"]:
            settings["gain_auto"] = self.auto_gain_edit.currentText()
        invalid = []
        for name, field in (("fps", self.acquisition_frame_rate_edit),
                            ("exposure_us", self.exposure_time_edit), ("gain", self.gain_edit)):
            if field is self.acquisition_frame_rate_edit and settings["acquisition_mode"] != "Continuous":
                continue
            if field.isEnabled() and field.text().strip():
                value, ok = field.validator().locale().toDouble(field.text())
                if ok and field.hasAcceptableInput():
                    settings[name] = value
                else:
                    invalid.append(name)
        try:
            invalid.extend(self.camera.configure(**settings))
            if self.caps["manual"]:
                self._read_back()
            self.message.setText("Rejected: " + ", ".join(invalid) if invalid else "")
        except Exception as exc:
            self.message.setText(f"Settings failed: {exc}")

    def update_frame(self) -> None:
        try:
            frame = self.camera.get_latest_frame(self.last_id)
        except RuntimeError as exc:
            self.close_camera()
            self.message.setText(str(exc))
            return
        if frame is None:
            return
        self.last_id = frame.frame_id
        image = to_qimage(frame)
        self.status.setText(
            f"{self.camera.model_name} · {image.width()} × {image.height()} · "
            f"{frame.pixel_format} · {self.camera.fps:.1f} FPS"
        )
        pixmap = QPixmap.fromImage(image)
        self.image_label.setPixmap(pixmap.scaled(self.image_label.size(), Qt.KeepAspectRatio))

    def close_camera(self) -> None:
        self.timer.stop()
        self.image_label.clear()
        self.settings.setEnabled(False)
        self.set_parameters_button.setEnabled(False)
        self.open_button.setEnabled(True)
        self.status.setText("Camera closed")
        try:
            self.camera.close()
        except Exception as exc:
            self.message.setText(f"Close failed: {exc}")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.close_camera()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    selection = CameraSelectionDialog()
    if selection.exec() != QDialog.Accepted:
        return 0
    window = MainWindow(selection.camera)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
