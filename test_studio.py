import json
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from editor import Studio, make_server

MOVIE = b"\x00\x00\x00\x18ftypmp42" + bytes(12)


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.saved = []
        self.resume = threading.Event()
        self.resume.set()

        def build(path, mode, progress):
            self.resume.wait(3)
            if path.read_bytes() != MOVIE:
                raise ValueError("文件损坏")

            def save(views, report=None):
                self.saved.append((path.read_bytes(), views))
                return self.root / "result"

            return SimpleNamespace(source=path, info={}, rate=8, anchor=0,
                                   views=[dict(id=1, mode="full")],
                                   prepare=lambda choices: choices, save=save)

        self.studio = Studio(self.root, build)
        server, self.url = make_server(self.studio)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(self.resume.set)
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()

    def call(self, path, data=None, origin=None):
        url = urlsplit(self.url)
        conn = HTTPConnection(url.hostname, url.port, timeout=4)
        headers = {"Origin": origin or "http://" + url.netloc, "Content-Type": "application/octet-stream"}
        if isinstance(data, list):
            data = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        try:
            conn.request("GET" if data is None else "POST", url.path + path, data, headers)
            response = conn.getresponse()
            body = response.read()
            if response.headers.get_content_type() == "application/json":
                body = json.loads(body)
            return response.status, body
        finally:
            conn.close()

    def finish(self):
        end = time.monotonic() + 4
        while time.monotonic() < end:
            job = self.call("status")[1]
            if job["stage"] != "running":
                return job["stage"]
            time.sleep(.01)
        self.fail("Job did not finish")

    def test_invalid_imports(self):
        self.assertEqual(self.call("state")[1], {"job": {"stage": "idle"}})
        for path, body, origin, code in [
            ("import/both", MOVIE, "https://example.org", 403),
            ("import/both", b"file:///etc/passwd", None, 400),
            ("import/../file", MOVIE, None, 400),
            ("import/edit", b"", None, 400),
        ]:
            self.assertEqual(self.call(path, body, origin)[0], code)
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual(self.saved, [])

    def test_repeated_direct_imports_and_busy_guard(self):
        self.resume.clear()
        self.assertEqual(self.call("import/both", MOVIE)[0], 202)
        self.assertEqual(self.call("import/close", MOVIE)[0], 409)
        self.resume.set()
        self.assertEqual(self.finish(), "done")
        self.assertEqual(self.call("import/full", MOVIE)[0], 202)
        self.assertEqual(self.finish(), "done")
        self.assertEqual(len(self.saved), 2)
        self.assertNotIn("views", self.call("state")[1])
        self.assertFalse(list(self.root.iterdir()))

    def test_errors_keep_previous_editor_and_success_invalidates_it(self):
        self.call("import/edit", MOVIE)
        self.assertEqual(self.finish(), "ready")
        data = self.call("state")[1]
        key = data["key"]
        self.assertEqual(self.call("video/" + key), (200, MOVIE))
        self.assertEqual(self.call("plan/" + key, data["views"])[0], 200)
        self.call("import/full", MOVIE + b"broken")
        self.assertEqual(self.finish(), "error")
        self.assertEqual(self.call("export/" + key, data["views"])[0], 200)
        self.call("import/edit", MOVIE)
        self.assertEqual(self.finish(), "ready")
        self.assertEqual(self.call("video/" + key)[0], 404)
        self.assertEqual(self.call("export/" + key, data["views"])[0], 409)
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def test_ai_import_and_selected_async_export(self):
        self.assertEqual(self.call("import/detail-edit", MOVIE)[0], 202)
        self.assertEqual(self.finish(), "ready")
        key, p = self.studio.current
        p.quality = "detail"
        self.assertEqual(self.call("export/" + key, p.views)[0], 202)
        self.assertEqual(self.finish(), "exported")
        self.assertEqual(self.call("state")[1]["quality"], "detail")
        self.assertEqual(len(self.saved), 1)
        self.assertEqual(self.call("import/fast-single", MOVIE)[0], 202)
        self.assertEqual(self.finish(), "done")
        self.assertFalse(list(self.root.iterdir()))
        for mode in ("fast-single/../x", "single", "bad-full", "detail-bad"):
            self.assertEqual(self.call("import/" + mode, MOVIE)[0], 400)
