import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

import os
import shutil
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from factory import agents, flash, state
from factory.web.app import create_app

BOARD = [{"port": "COM9", "name": "USB JTAG/serial debug unit (COM9)"}]


class FakeProc:
    def __init__(self, lines, rc):
        self.stdout, self.rc, self.pid = iter(lines), rc, 0

    def wait(self):
        return self.rc

    def poll(self):
        return self.rc


class FakeSerial:
    """A board that prints its lines, then goes quiet; the job is stopped once they are read."""

    def __init__(self, job, data):
        self.job, self.data, self.closed = job, data, False

    def read(self, n):
        out, self.data = self.data, b""
        if not out:
            self.job.stop.set()
        return out

    def close(self):
        self.closed = True


class FlashTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-flash-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        flash._jobs.clear()
        self.proj = Path(self.home) / "projects" / "internal" / "blinky"
        self.proj.mkdir(parents=True)
        (self.proj / "platformio.ini").write_text("[env:esp32s3]\nmonitor_speed = 74880\n", encoding="utf-8")
        with closing(state.open_db()) as conn:
            bid = state.start_build(conn, "internal/blinky", "Blink an LED", customer="internal", project="blinky",
                                    dir=str(Path(self.home) / "worktrees" / "gone"), status="pass")
            self.build = state.get_build(conn, bid)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def run_job(self, action, upload_rc=0, serial=b"\x1b[0;32mI (312) main: boot ok\x1b[0m\r\nhalf a li"):
        opened = []

        def open_port(port, speed, stop, tries=20):
            opened.append((port, speed))
            return FakeSerial(flash.job(self.build["id"]), serial)

        with mock.patch.object(flash, "ports", return_value=BOARD), \
                mock.patch.object(flash.shutil, "which", return_value="pio"), \
                mock.patch.object(flash, "_spawn", return_value=FakeProc(["Compiling\n", "Writing at 0x10000\n"], upload_rc)), \
                mock.patch.object(flash, "_open_port", side_effect=open_port), \
                mock.patch.dict("sys.modules", {"serial": mock.MagicMock()}):
            j = flash.start(self.build, action)
            j.thread.join(timeout=10)
        self.assertTrue(j.done)
        return flash.log_path(self.build["id"]).read_text(encoding="utf-8"), opened

    def test_flash_uploads_from_the_merged_project_then_watches_the_board(self):
        self.assertEqual(flash.folder(self.build), self.proj)  # the worktree is gone
        log, opened = self.run_job("flash")
        self.assertIn("$ pio run -t upload --upload-port COM9", log)
        self.assertIn("Writing at 0x10000", log)
        self.assertIn("✓ flashed to COM9", log)
        self.assertEqual(opened, [("COM9", 74880)])  # the project's own monitor_speed
        self.assertIn("I (312) main: boot ok\n", log)  # colour codes stripped
        self.assertNotIn("half a li", log)  # an unfinished line is not a line yet
        self.assertIsNone(flash.job(self.build["id"]))
        with closing(state.open_db()) as conn:
            self.assertIn("flashed to the board on COM9", state.events(conn, limit=5)[0]["message"])

    def test_a_failed_upload_says_so_and_does_not_open_the_port(self):
        log, opened = self.run_job("flash", upload_rc=1)
        self.assertIn("✗ upload failed (exit 1)", log)
        self.assertEqual(opened, [])

    def test_start_refuses_without_a_board_and_for_other_kinds_of_build(self):
        with mock.patch.object(flash, "ports", return_value=[]):
            with self.assertRaisesRegex(flash.FlashError, "No board on USB"):
                flash.start(self.build, "flash")
        with mock.patch.object(flash, "ports", return_value=BOARD):
            with self.assertRaisesRegex(flash.FlashError, "COM3 is not connected"):
                flash.start(self.build, "monitor", "COM3")
            with self.assertRaisesRegex(flash.FlashError, "still on the line"):
                flash.start({**self.build, "status": "running"}, "flash")
        (self.proj / "platformio.ini").unlink()
        self.assertIsNone(flash.view(self.build))

    def test_build_page_offers_the_board_only_for_firmware(self):
        agents.seed()
        client = TestClient(create_app())
        url = f"/builds/{self.build['id']}"
        with mock.patch.object(flash, "ports", return_value=BOARD):
            html = client.get(url).text
            self.assertIn(f'hx-post="{url}/board/flash"', html)
            self.assertIn("USB JTAG/serial debug unit (COM9)", html)
            r = client.post(f"{url}/board/monitor", data={"port": "COM3"})
            self.assertEqual(r.status_code, 200)
            self.assertIn('class="flash err"', r.text)
            self.assertIn("COM3 is not connected", r.text)
        with mock.patch.object(flash, "ports", return_value=[]):
            self.assertIn("No board on USB", client.get(url).text)
            r = client.post(f"{url}/board/flash", data={"port": ""})  # unplugged since the page loaded
            self.assertEqual(r.text.count("No board on USB"), 1)
        (self.proj / "platformio.ini").unlink()
        self.assertNotIn("<h2>Board</h2>", client.get(url).text)


if __name__ == "__main__":
    unittest.main()
