import unittest
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from frame_buffer import FrameBuffer
from tests._support import waiting_readers


class FrameBufferTests(unittest.TestCase):
    def test_next_frame_and_reopen(self):
        buffer = FrameBuffer()
        buffer.open()
        buffer.publish(np.ones((2, 2), dtype=np.uint8), "Mono8")
        self.assertIsNone(buffer.wait_for_image(timeout=0.01))
        with ThreadPoolExecutor(1) as pool, waiting_readers(buffer, 1) as ready:
            result = pool.submit(buffer.wait_for_image, 3)
            self.assertTrue(ready.wait(1))
            buffer.close()
            buffer.open()
            buffer.publish(np.zeros((2, 2), dtype=np.uint8), "Mono8")
            self.assertIsNone(result.result(timeout=0.5))
