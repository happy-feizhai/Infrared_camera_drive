import threading
import unittest
from contextlib import contextmanager
from queue import Empty, Queue
from unittest.mock import Mock, patch

from camera import Camera


@contextmanager
def waiting_readers(buffer, count):
    """Wait until readers have entered Condition.wait before triggering an event."""
    ready = threading.Event()
    original = buffer._condition.wait

    def wait(timeout):
        nonlocal count
        count -= 1
        if count == 0:
            ready.set()
        return original(timeout)

    with patch.object(buffer._condition, "wait", wait):
        yield ready


class CameraTestCase(unittest.TestCase):
    def setUp(self):
        self.frames = Queue()
        self.driver = Mock()
        self.driver.get_pixel_format.return_value = "Mono12"
        self.driver.update_frame.side_effect = self.read
        self.driver.set_gain.return_value = True
        self.readers = set()
        with patch("camera._create_driver", return_value=self.driver):
            self.camera = Camera("Basler", flip_vertical=True)
        self.addCleanup(self.camera.close)
        self.camera.open()
        self.camera.start()

    def read(self):
        self.readers.add(threading.get_ident())
        try:
            return self.frames.get_nowait()
        except Empty:
            return None
