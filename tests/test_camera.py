from tests._support import CameraTestCase


class CameraTests(CameraTestCase):
    def test_lifecycle_and_configuration(self):
        self.camera.open()
        self.camera.start()
        self.driver.open.assert_called_once()
        self.driver.start.assert_called_once()
        self.assertTrue(self.camera.set_gain(5))
        self.driver.set_gain.assert_called_once_with(5)
        self.assertTrue(self.camera.is_streaming())
        self.camera.stop()
        self.assertTrue(self.camera.is_open())
        self.assertFalse(self.camera.is_streaming())
        self.assertIsNone(self.camera.get_latest_image())
        self.camera.start()
        self.assertIsNone(self.camera.get_image(timeout=0.01))
        self.camera.close()
        self.camera.close()
        self.driver.close_camera.assert_called_once()
        self.assertFalse(self.camera.is_open())

    def test_failed_open_can_be_retried(self):
        self.camera.close()
        self.driver.open.side_effect = [RuntimeError("busy"), None]
        with self.assertRaisesRegex(RuntimeError, "busy"):
            self.camera.open()
        self.assertFalse(self.camera.is_open())
        self.camera.open()
        self.camera.start()
        self.assertTrue(self.camera.is_streaming())
