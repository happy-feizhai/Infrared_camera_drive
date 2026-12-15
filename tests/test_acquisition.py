import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from tests._support import CameraTestCase, waiting_readers


class AcquisitionTests(CameraTestCase):
    def test_share_one_capture_and_isolate_preview(self):
        image = np.array([[0, 1], [4000, 4095]], dtype=np.uint16)
        with ThreadPoolExecutor(2) as pool, waiting_readers(self.camera._frames, 2) as ready:
            first = pool.submit(self.camera.get_image)
            second = pool.submit(self.camera.get_image)
            self.assertTrue(ready.wait(1))
            self.frames.put(image)
            first.result()[0, 0] = 0
            np.testing.assert_array_equal(second.result(), image[::-1])
        latest = self.camera.get_latest_image()
        self.assertEqual(latest.dtype, image.dtype)
        latest.fill(0)
        np.testing.assert_array_equal(self.camera.get_latest_image(), image[::-1])
        self.assertEqual(len(self.readers), 1)
        self.assertNotIn(threading.get_ident(), self.readers)

    def test_wait_continues_across_configuration(self):
        with ThreadPoolExecutor(1) as pool, waiting_readers(self.camera._frames, 1) as ready:
            result = pool.submit(self.camera.get_image)
            self.assertTrue(ready.wait(1))
            self.camera.set_gain(10)
            self.frames.put(np.array([[123]], dtype=np.uint16))
            np.testing.assert_array_equal(result.result(), [[123]])

    def test_stop_wakes_all_waiters(self):
        with ThreadPoolExecutor(2) as pool, waiting_readers(self.camera._frames, 2) as ready:
            waiting = [pool.submit(self.camera.get_image, 3) for _ in range(2)]
            self.assertTrue(ready.wait(1))
            self.camera.stop()
            for result in waiting:
                self.assertIsNone(result.result(timeout=0.5))

    def test_capture_error_is_reported(self):
        self.driver.update_frame.side_effect = RuntimeError("device lost")
        with self.assertRaisesRegex(RuntimeError, "device lost"):
            self.camera.get_image()
        self.assertFalse(self.camera.is_streaming())

    def test_batch_runs_once_on_capture_thread_and_reports_rejected_fields(self):
        self.driver.set_gain.side_effect = lambda value: threading.get_ident() in self.readers
        self.driver.set_exposure_time.return_value = False
        with ThreadPoolExecutor(1) as pool, waiting_readers(self.camera._frames, 1) as ready:
            result = pool.submit(self.camera.get_image)
            self.assertTrue(ready.wait(1))
            self.frames.put(np.ones((1, 1)))
            self.assertIsNotNone(result.result())
        rejected = self.camera.configure(exposure_us=-1, gain=5)
        self.assertEqual(rejected, ["exposure_us"])
        self.driver.stop.assert_called_once()
        self.assertIsNone(self.camera.get_latest_image())
