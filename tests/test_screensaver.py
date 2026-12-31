"""Tests for the deck, the index, the photo conversion, the copy pass and the web API.

Run from the repository root:  python -m unittest discover -s tests
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from PIL import Image  # noqa: E402

from screensaver.config import Config  # noqa: E402
from screensaver.images import make_small_copy, parse_exif_date  # noqa: E402
from screensaver.labels import folder_label  # noqa: E402
from screensaver.library import Entry, Library  # noqa: E402


def jpeg_bytes(size=(4000, 3000), color=(200, 30, 30), taken: str | None = None, orientation: int | None = None) -> bytes:
    image = Image.new("RGB", size, color)
    exif = Image.Exif()
    if taken:
        exif.get_ifd(0x8769)[0x9003] = taken
    if orientation:
        exif[0x0112] = orientation
    buf = io.BytesIO()
    image.save(buf, "JPEG", exif=exif.tobytes())
    return buf.getvalue()


def config_for(data_dir: Path, **overrides) -> Config:
    values = dict(smb_host="127.0.0.1", smb_share="photos", smb_user="u", smb_password="p",
                  data_dir=data_dir, workers=2, check_interval=60, port=0)
    values.update(overrides)
    return Config(**values)


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.lib = Library(root / "db.sqlite3", root / "photos")

    def tearDown(self):
        self.lib.close()
        self.tmp.cleanup()

    def _ready(self, n: int) -> None:
        self.lib.reconcile([Entry(f"p{i}.jpg", 1, 1.0) for i in range(n)])
        for pid, _ in self.lib.pending():
            self.lib.mark_ready(pid, None)

    def test_every_photo_once_per_round(self):
        self._ready(25)
        first = [self.lib.next_photo().id for _ in range(25)]
        self.assertEqual(len(set(first)), 25, "a photo repeated within a round")
        second = [self.lib.next_photo().id for _ in range(25)]
        self.assertEqual(set(second), set(first))
        self.assertEqual(self.lib.status()["round"], 2)

    def test_empty_library_deals_nothing(self):
        self.assertIsNone(self.lib.next_photo())
        self.lib.reconcile([Entry("a.jpg", 1, 1.0)])  # pending, not copied yet
        self.assertIsNone(self.lib.next_photo())

    def test_new_photo_joins_current_round(self):
        self._ready(3)
        shown = {self.lib.next_photo().id for _ in range(2)}
        self.lib.reconcile([Entry(f"p{i}.jpg", 1, 1.0) for i in range(3)] + [Entry("new.jpg", 1, 1.0)])
        for pid, _ in self.lib.pending():
            self.lib.mark_ready(pid, None)
        rest = {self.lib.next_photo().id for _ in range(2)}
        self.assertEqual(len(shown | rest), 4)
        self.assertEqual(self.lib.status()["round"], 1)

    def test_reconcile_changes_and_removals(self):
        self._ready(3)
        gone_id = next(pid for pid, path in self.lib._db.execute("SELECT id, path FROM photos") if path == "p2.jpg")
        self.lib.file_for(gone_id).write_bytes(b"x")
        added, changed, removed = self.lib.reconcile([Entry("p0.jpg", 1, 1.0), Entry("p1.jpg", 2, 1.0)])
        self.assertEqual((added, changed, removed), (0, 1, 1))
        self.assertFalse(self.lib.file_for(gone_id).exists())
        self.assertEqual([p for _, p in self.lib.pending()], ["p1.jpg"])

    def test_state_survives_restart(self):
        self._ready(10)
        shown = {self.lib.next_photo().id for _ in range(4)}
        root = Path(self.tmp.name)
        again = Library(root / "db.sqlite3", root / "photos")
        rest = {again.next_photo().id for _ in range(6)}
        again.close()
        self.assertFalse(shown & rest)


class ImagesTest(unittest.TestCase):
    def test_parse_exif_date(self):
        self.assertEqual(parse_exif_date("2019:07:14 16:02:11"), "2019-07-14")
        self.assertEqual(parse_exif_date(b"2019:07:14 16:02:11\x00"), "2019-07-14")
        self.assertIsNone(parse_exif_date("0000:00:00 00:00:00"))
        self.assertIsNone(parse_exif_date("1970:01:01 00:00:00"))
        self.assertIsNone(parse_exif_date(""))

    def test_small_copy_is_resized_rotated_and_dated(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "1.jpg"
            # Orientation 6 = shot in portrait; the copy must come out portrait.
            taken = make_small_copy(jpeg_bytes(taken="2021:12:25 09:30:00", orientation=6), target, 1920, 85)
            self.assertEqual(taken, "2021-12-25")
            with Image.open(target) as out:
                self.assertEqual(out.format, "JPEG")
                self.assertLessEqual(max(out.size), 1920)
                self.assertGreater(out.height, out.width)

    def test_transparent_png_gets_a_background(self):
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.BytesIO()
            Image.new("RGBA", (800, 600), (0, 0, 0, 0)).save(buf, "PNG")
            self.assertIsNone(make_small_copy(buf.getvalue(), Path(tmp) / "2.jpg", 1920, 85))


class LabelsTest(unittest.TestCase):
    CASES = {
        "Trips/43_SummerWedding/fav/IMG_1.jpg": "Summer Wedding",
        "Trips/27-04_April-11_April_2015_Coast Trip/2015-04-06/IMG.jpg": "Coast Trip",
        "Trips/32-Harbour walk-26_Sep_2015/Picasa/IMG.jpg": "Harbour walk",
        "Trips/33-2Oct_3Oct_2015DesertCampingWeekend/IMG.jpg": "Desert Camping Weekend",
        "Hikes/03_2021-June-20_Glacier-Snow-Hike/IMG.jpg": "Glacier Snow Hike",
        "Hikes/21_2023-Feb-10-to16_City-and-Beach/IMG.jpg": "City and Beach",
        "Phone/20210607_farmers-market/IMG.jpg": "farmers market",
        "Phone/Dog_And_Cat2/IMG.jpg": "Dog And Cat",
        "Laptops/Model15_9550/IMG.jpg": "Model15 9550",
        "Places/Riverside/IMG.jpg": "Riverside",
        "Places/May_2012/IMG.jpg": "Places",
        "2022/Apr 17, 2022/IMG.jpg": None,
        "IMG.jpg": None,
    }

    def test_folder_labels(self):
        for path, expected in self.CASES.items():
            with self.subTest(path=path):
                self.assertEqual(folder_label(path), expected)

    def test_extra_folders_to_skip(self):
        self.assertEqual(folder_label("OldLaptop/IMG.jpg"), "Old Laptop")
        self.assertIsNone(folder_label("OldLaptop/IMG.jpg", frozenset({"OldLaptop"})))


def crash_on_marker(data, target, max_size, quality):
    """Stands in for make_small_copy: kills the worker process for one special file."""
    import os
    if data == b"CRASH":
        os._exit(1)
    return make_small_copy(data, target, max_size, quality)


class FakeSource:
    """Stands in for the SMB share."""

    def __init__(self, files: dict[str, bytes], online: bool = True):
        self.files, self.online, self.closed = files, online, 0

    def is_online(self, timeout: float = 3.0) -> bool:
        return self.online

    def list_photos(self):
        return [Entry(path, len(data), 1.0) for path, data in self.files.items()]

    def read(self, path: str) -> bytes:
        return self.files[path]

    def close(self):
        self.closed += 1


class SyncTest(unittest.TestCase):
    def test_pass_copies_new_photos_and_records_failures(self):
        from screensaver.sync import Syncer

        with tempfile.TemporaryDirectory() as tmp:
            config = config_for(Path(tmp))
            lib = Library(config.db_path, config.photos_dir)
            self.addCleanup(lib.close)
            source = FakeSource({
                "2020/a.jpg": jpeg_bytes(taken="2020:05:01 10:00:00"),
                "2020/b.jpg": jpeg_bytes(size=(600, 800)),
                "broken.jpg": b"not a photo",
            })
            self.assertTrue(Syncer(config, lib, source).run_pass())
            status = lib.status()
            self.assertEqual((status["photos_ready"], status["photos_failed"]), (2, 1))

            source.files.pop("2020/b.jpg")
            Syncer(config, lib, source).run_pass()
            self.assertEqual(lib.status()["photos_ready"], 1)

    def test_crashed_worker_fails_only_that_photo(self):
        import screensaver.sync as sync

        with tempfile.TemporaryDirectory() as tmp:
            config = config_for(Path(tmp))
            lib = Library(config.db_path, config.photos_dir)
            self.addCleanup(lib.close)
            files = {f"ok{i}.jpg": jpeg_bytes(size=(400, 300)) for i in range(6)}
            files["huge.jpg"] = b"CRASH"
            original = sync.make_small_copy
            sync.make_small_copy = crash_on_marker
            try:
                finished = sync.Syncer(config, lib, FakeSource(files)).run_pass()
            finally:
                sync.make_small_copy = original
            self.assertTrue(finished)
            status = lib.status()
            self.assertEqual((status["photos_ready"], status["photos_failed"]), (6, 1))
            error = lib._db.execute("SELECT error FROM photos WHERE path = 'huge.jpg'").fetchone()[0]
            self.assertIn("crashed", error)

    def test_empty_listing_never_wipes_the_library(self):
        from screensaver.sync import Syncer

        with tempfile.TemporaryDirectory() as tmp:
            config = config_for(Path(tmp))
            lib = Library(config.db_path, config.photos_dir)
            self.addCleanup(lib.close)
            source = FakeSource({"a.jpg": jpeg_bytes()})
            Syncer(config, lib, source).run_pass()
            source.files.clear()
            with self.assertRaises(RuntimeError):
                Syncer(config, lib, source).run_pass()
            self.assertEqual(lib.status()["photos_ready"], 1)


class WebTest(unittest.TestCase):
    def test_page_next_photo_and_status(self):
        from screensaver.web import make_server

        with tempfile.TemporaryDirectory() as tmp:
            config = config_for(Path(tmp), photo_seconds=30)
            lib = Library(config.db_path, config.photos_dir)
            self.addCleanup(lib.close)
            lib.reconcile([Entry("2022/05_Lake_Trip/a.jpg", 1, 1.0)])
            pid = lib.pending()[0][0]
            make_small_copy(jpeg_bytes(), lib.file_for(pid), 640, 80)
            lib.mark_ready(pid, "2022-03-04")

            server = make_server(config, lib)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                page = urllib.request.urlopen(base + "/").read().decode()
                self.assertIn("const SECONDS = 30;", page)
                nxt = json.load(urllib.request.urlopen(base + "/api/next"))
                self.assertEqual(nxt["taken"], "2022-03-04")
                self.assertEqual(nxt["folder"], "Lake Trip")
                photo = urllib.request.urlopen(base + nxt["url"])
                self.assertEqual(photo.headers["Content-Type"], "image/jpeg")
                status = json.load(urllib.request.urlopen(base + "/api/status"))
                self.assertEqual(status["shown_this_round"], 1)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
