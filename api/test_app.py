import io
import json
import tempfile
import unittest
from pathlib import Path
import app

class JournalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app.DB = Path(folder.name) / "test.sqlite3"
        app.initialize()

    def call(self, path, method="GET", body=None):
        raw = json.dumps(body).encode()
        env = dict(PATH_INFO=path, REQUEST_METHOD=method, CONTENT_TYPE="application/json",
                   CONTENT_LENGTH=str(len(raw)), **{"wsgi.input": io.BytesIO(raw)})
        status = []
        result = app.application(env, lambda s, headers: status.append(s))
        return int(status[0][:3]), json.loads(result[0])

    def test_save_edit_and_restart(self):
        payload = dict(title="Delivery", topics="CI", labs="Ran tests")
        for title in ("Delivery", "Release"):
            payload["title"] = title
            self.assertEqual(self.call("/api/weeks/4", "PUT", payload)[0], 200)
        app.initialize()
        code, rows = self.call("/api/weeks")
        self.assertEqual((code, len(rows), rows[0]["title"], rows[0]["sample"]), (200, 4, "Release", 0))

    def test_health_and_validation(self):
        self.assertEqual(self.call("/api/health")[0], 200)
        self.assertEqual(self.call("/api/weeks/4", "PUT", {})[0], 400)
        self.assertEqual(self.call("/api/weeks/0", "PUT", {})[0], 404)
