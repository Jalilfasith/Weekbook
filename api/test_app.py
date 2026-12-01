import io
import json
import tempfile
import unittest
from pathlib import Path
from openpyxl import Workbook
import app

class JournalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app.DB = Path(folder.name) / "test.sqlite3"
        app.initialize()

    def call(self, path, method="GET", body=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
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

    def workbook(self, *rows):
        book = Workbook()
        book.active.append(["Week", "Title", "Topics", "Practicals"])
        for row in rows:
            book.active.append(row)
        data = io.BytesIO()
        book.save(data)
        return data.getvalue()

    def test_deleted_sample_stays_deleted_after_restart(self):
        self.assertEqual(self.call("/api/weeks/1", "DELETE")[0], 200)
        app.initialize()
        self.assertEqual(self.call("/api/weeks/1", "DELETE")[0], 404)

    def test_excel_add_update_and_retry(self):
        body = self.workbook((2, "Changed", "CI", None), ("Week 4", "Docker", None, "Built images"))
        for _ in range(2):
            self.assertEqual(self.call("/api/weeks/import", "POST", body), (200, {"imported": 2}))
        rows = self.call("/api/weeks")[1]
        self.assertEqual([r["week"] for r in rows], [4, 3, 2, 1])
        self.assertEqual((rows[2]["title"], rows[2]["sample"]), ("Changed", 0))

    def test_bad_import_keeps_database_intact(self):
        original = self.call("/api/weeks")
        for bad in [(0, "Invalid", "x", ""), (4, "Duplicate", "x", "")]:
            body = self.workbook((4, "Valid", "x", ""), bad)
            self.assertEqual(self.call("/api/weeks/import", "POST", body)[0], 400)
        self.assertEqual(self.call("/api/weeks/import", "POST", b"broken")[0], 400)
        self.assertEqual(self.call("/api/weeks"), original)
