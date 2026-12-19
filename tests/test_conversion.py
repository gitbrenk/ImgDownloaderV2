import os
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

import app


class ConversionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        for index in range(5):
            Image.new("RGB", (50, 50)).save(os.path.join(self.folder, f"{index}.jpg"))
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.app = app.ImageDownloaderApp(self.root)
        self.app.folder_var.set(self.folder)
        prompt = patch.object(app.messagebox, "askyesno", return_value=False)
        self.askyesno = prompt.start()
        self.addCleanup(prompt.stop)

    def run_until(self, done):
        deadline = time.monotonic() + 10
        while not done():
            self.assertLess(time.monotonic(), deadline, "timed out")
            self.root.update()
            time.sleep(0.01)

    def png_count(self):
        return sum(name.endswith(".png") for name in os.listdir(self.folder))

    def test_refreshes_once_and_loads_thumbnails_incrementally(self):
        with patch.object(
            self.app, "refresh_thumbnails", wraps=self.app.refresh_thumbnails
        ) as refresh:
            self.app.start_conversion()
            self.run_until(lambda: not self.app.worker_active)
        refresh.assert_called_once()
        self.assertLess(len(self.app.thumbnail_paths), 10)
        self.run_until(lambda: len(self.app.thumbnail_paths) == 10)
        self.assertEqual(self.png_count(), 5)

    def test_stop_ends_conversion_after_current_image(self):
        save = Image.Image.save

        def slow_save(*args, **kwargs):
            time.sleep(0.3)
            save(*args, **kwargs)

        with patch.object(Image.Image, "save", slow_save):
            self.app.start_conversion()
            self.assertEqual(str(self.app.stop_button["state"]), "normal")
            self.app.stop_button.invoke()
            self.run_until(lambda: not self.app.worker_active)
        self.assertLessEqual(self.png_count(), 1)
        self.assertIn("stopped", self.app.status_var.get())
        self.assertEqual(str(self.app.convert_button["state"]), "normal")

    def add_oversized_image(self):
        # Pillow raises DecompressionBombError above twice MAX_IMAGE_PIXELS.
        limit = patch.object(Image, "MAX_IMAGE_PIXELS", 2600)
        limit.start()
        self.addCleanup(limit.stop)
        path = os.path.join(self.folder, "0-oversized.jpg")
        Image.new("RGB", (100, 100)).save(path)
        return path

    def test_conversion_continues_past_oversized_image(self):
        self.add_oversized_image()
        self.app.start_conversion()
        self.run_until(lambda: not self.app.worker_active)
        self.assertEqual(self.png_count(), 5)
        self.assertIn("failed: 1", self.app.status_var.get())

    def test_thumbnails_continue_past_oversized_image(self):
        self.add_oversized_image()
        self.app.refresh_thumbnails()
        self.run_until(lambda: len(self.app.thumbnail_paths) == 5)

    def test_oversized_download_is_reported_as_failed(self):
        with open(self.add_oversized_image(), "rb") as image_file:
            data = image_file.read()
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, headers={"content-type": "image/jpeg"}, content=data)
        )
        with httpx.Client(transport=transport) as client:
            outcome = self.app.download_one_image(
                client, "https://example.com/big.jpg", self.folder, 1, 1
            )
        self.assertEqual(outcome, "failed")


if __name__ == "__main__":
    unittest.main()
