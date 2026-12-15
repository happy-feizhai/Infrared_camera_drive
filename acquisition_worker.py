"""Serialize camera commands and frame polling on one SDK thread."""

from concurrent.futures import Future
from queue import Empty, Queue
from threading import Thread
from typing import Callable, TypeVar

import numpy as np

T = TypeVar("T")


class AcquisitionWorker:
    def __init__(self, driver, frames, flip_vertical: bool, flip_horizontal: bool) -> None:
        self.driver = driver
        self.frames = frames
        self._axes = tuple(i for i, flip in enumerate((flip_vertical, flip_horizontal)) if flip)
        self._commands = Queue()
        self.streaming = False
        self._thread = Thread(target=self._run, name="camera-acquisition", daemon=True)
        self._thread.start()

    def call(self, operation: Callable[..., T], *args) -> T:
        result = Future()
        self._commands.put((operation, args, result))
        return result.result()

    def shutdown(self) -> None:
        self._commands.put(None)
        self._thread.join()

    def start(self) -> None:
        if not self.streaming:
            self._start_stream()
            self.frames.open()

    def _start_stream(self) -> None:
        self._format = self.driver.get_pixel_format()
        self.driver.start()
        self.streaming = True

    def stop(self) -> None:
        self.streaming = False
        self.frames.close()
        self.driver.stop()

    def configure(self, changes) -> list[str]:
        if self.streaming:
            self.driver.stop()
            self.frames.clear()
        try:
            return [name for name, setter, value in changes if value is not None and not setter(value)]
        finally:
            if self.streaming:
                try:
                    self._start_stream()
                except Exception as error:
                    self.streaming = False
                    self.frames.close(error)
                    raise

    def close(self) -> None:
        self.streaming = False
        self.driver.close_camera()

    def _poll(self) -> None:
        image = self.driver.update_frame()
        if image is not None:
            if self._axes:
                image = np.flip(image, self._axes)
            self.frames.publish(image, self._format)

    def _run(self) -> None:
        while True:
            try:
                command = self._commands.get(timeout=0.002 if self.streaming else None)
            except Empty:
                try:
                    self._poll()
                except Exception as error:
                    self.streaming = False
                    self.frames.close(error)
                continue

            if command is None:
                return
            operation, args, result = command
            try:
                result.set_result(operation(*args))
            except Exception as error:
                result.set_exception(error)
