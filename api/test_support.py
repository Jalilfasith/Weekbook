import io
import json
import tempfile
import unittest
from pathlib import Path
from openpyxl import Workbook
import app


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        app.DB = Path(self.folder.name) / "journal.sqlite3"
        app.initialize()
        with app.connect() as db:
            self.alice = app.create_intern(
                db,
                "alice",
                "Alice Intern",
                "long-password-123",
                "alice@example.com",
                contact="private-alice",
            )
            self.bob = app.create_intern(
                db,
                "bob",
                "Bob Intern",
                "long-password-123",
                "bob@example.com",
                contact="private-bob",
            )
        self.cookie = ""
        self.csrf = ""
        self.call("/session")

    def call(self, path, method="GET", data=None, csrf=True):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        route, _, query = path.partition("?")
        env = {
            "PATH_INFO": "/api" + route,
            "QUERY_STRING": query,
            "REQUEST_METHOD": method,
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": io.BytesIO(raw),
            "HTTP_COOKIE": self.cookie,
            "REMOTE_ADDR": "127.0.0.1",
        }
        if csrf:
            env["HTTP_X_CSRF_TOKEN"] = self.csrf
        result = {}

        def start(status, headers):
            result["code"] = int(status[:3])
            result["headers"] = dict(headers)
            result["cookies"] = "; ".join(v.split(";")[0] for k,v in headers if k=="Set-Cookie")

        content = b"".join(app.application(env, start))
        self.headers = result["headers"]
        if "Set-Cookie" in self.headers:
            self.cookie = result["cookies"]
        payload = (
            content
            if self.headers["Content-Type"] != "application/json"
            else json.loads(content)
        )
        if isinstance(payload, dict) and "csrf" in payload:
            self.csrf = payload["csrf"]
        return result["code"], payload

    def as_admin(self):
        with app.connect() as db:
            if not db.execute("SELECT 1 FROM accounts WHERE user_id='testadmin'").fetchone():
                app.provision_admin(db,"testadmin","Admin","long-password-123")
        self.login("testadmin")

    def login(self, name="alice"):
        self.assertEqual(
            self.call(
                "/login", "POST", {"user_id": name, "password": "long-password-123"}
            )[0],
            200,
        )

    def weeks(self, jid=None, suffix=""):
        return f"/interns/{jid or self.alice}/weeks" + suffix

    def save(self, jid=None, number=1, **extra):
        return self.call(
            self.weeks(jid, "/" + str(number)),
            "PUT",
            dict(title="Learning", topics="CI", labs="Tests", **extra),
        )

    def workbook(self, *rows):
        book = Workbook()
        book.active.append(["Week", "Title", "Topics", "Practicals"])
        for row in rows:
            book.active.append(row)
        out = io.BytesIO()
        book.save(out)
        return out.getvalue()
