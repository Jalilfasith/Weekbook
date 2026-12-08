import io
import sqlite3
from pathlib import Path
from openpyxl import load_workbook
import app
from test_support import ApiCase


class JournalTest(ApiCase):
    def test_new_interns_start_with_separate_empty_weekbooks(self):
        self.assertEqual(self.call(self.weeks())[1], [])
        self.assertEqual(self.call(self.weeks(self.bob))[1], [])
        self.as_admin()
        self.assertEqual(self.save()[0], 200)
        self.call("/logout", "POST")
        self.as_admin()
        self.assertEqual(self.save(self.bob)[0], 200)
        self.assertEqual(len(self.call(self.weeks())[1]), 1)
        self.assertEqual(len(self.call(self.weeks(self.bob))[1]), 1)
        self.assertNotEqual(self.alice, self.bob)

    def test_edit_delete_and_restart(self):
        self.as_admin()
        self.save()
        self.save(status="Completed")
        app.initialize()
        row = self.call(self.weeks())[1][0]
        self.assertEqual(row["status"], "Completed")
        self.assertEqual(self.call(self.weeks(suffix="/1"), "DELETE")[0], 200)
        app.initialize()
        self.assertEqual(self.call(self.weeks())[1], [])

    def test_excel_add_update_retry_and_legacy_metadata(self):
        self.as_admin()
        self.save(status="Completed", published=False, tools="Docker")
        content = self.workbook(
            (1, "Changed", "CI", None), (2, "Containers", None, "Built images")
        )
        for _ in range(2):
            self.assertEqual(
                self.call(self.weeks(suffix="/import"), "POST", content),
                (200, {"imported": 2}),
            )
        row = self.call(self.weeks()+"?manage=1")[1][1]
        self.assertEqual(
            (row["title"], row["status"], row["published"], row["tools"]),
            ("Changed", "Completed", 0, "Docker"),
        )

    def test_bad_import_rolls_back_and_preserves_both_interns(self):
        self.as_admin()
        self.save()
        original = self.call(self.weeks())
        for invalid in [(0, "Invalid", "x", ""), (2, "Duplicate", "x", "")]:
            content = self.workbook((2, "Valid", "x", ""), invalid)
            self.assertEqual(
                self.call(self.weeks(suffix="/import"), "POST", content)[0], 400
            )
        self.assertEqual(
            self.call(self.weeks(suffix="/import"), "POST", b"bad")[0], 400
        )
        self.assertEqual(self.call(self.weeks()), original)
        self.assertEqual(self.call(self.weeks(self.bob))[1], [])

    def test_excel_extended_roundtrip_and_formula_safety(self):
        self.as_admin()
        data = {
            "title": '=HYPERLINK("bad")',
            "topics": "CI",
            "labs": "Tests",
            "tools": "Docker",
            "theory": "Theory",
            "repositories": "https://github.com/example/project",
            "attachments": "https://example.com/file.pdf",
            "status": "Completed",
            "published": False,
        }
        self.assertEqual(self.call(self.weeks(suffix="/1"), "PUT", data)[0], 200)
        code, content = self.call(self.weeks(suffix="/export"))
        self.assertEqual(code, 200)
        book = load_workbook(io.BytesIO(content))
        self.assertEqual(book.active["B2"].data_type, "s")
        self.assertEqual(
            self.call(self.weeks(suffix="/import"), "POST", content)[0], 200
        )
        row = self.call(self.weeks()+"?manage=1")[1][0]
        for key, value in data.items():
            self.assertEqual(row[key], value)
        book.active["J2"] = "invalid"
        out = io.BytesIO()
        book.save(out)
        self.assertEqual(
            self.call(self.weeks(suffix="/import"), "POST", out.getvalue())[0], 400
        )

    def test_validation_and_health(self):
        self.assertEqual(self.call("/health")[0], 200)
        self.as_admin()
        for data in [
            [],
            None,
            {"title": 22},
            {"title": "x", "topics": "x", "labs": "", "published": "false"},
            {
                "title": "x",
                "topics": "x",
                "labs": "",
                "attachments": "javascript:alert(1)",
            },
        ]:
            self.assertEqual(self.call(self.weeks(suffix="/1"), "PUT", data)[0], 400)
        self.assertEqual(self.call(self.weeks(suffix="/1"), "PUT", b"\xff")[0], 400)

    def test_original_schema_migration_and_explicit_ownership(self):
        app.DB = Path(self.folder.name) / "legacy.sqlite3"
        with sqlite3.connect(app.DB) as db:
            db.execute(
                "CREATE TABLE weeks (week INTEGER PRIMARY KEY,title TEXT,topics TEXT,labs TEXT,sample INTEGER)"
            )
            db.execute(
                "INSERT INTO weeks VALUES (17,'Existing learning','Existing topic','Existing lab',0)"
            )
        app.initialize()
        app.initialize()
        with app.connect() as db:
            original = db.execute("SELECT * FROM weeks").fetchone()
            self.assertEqual(
                tuple(original)[:5],
                (17, "Existing learning", "Existing topic", "Existing lab", 0),
            )
            legacy = db.execute("SELECT id FROM journals WHERE legacy=1").fetchone()[0]
            app.create_intern(db, "jalil", "Jalil Fasith", "long-password-123")
            app.assign_legacy(db, "jalil")
            self.assertEqual(
                db.execute("SELECT count(*) FROM journal_weeks").fetchone()[0], 1
            )
        self.cookie = ""
        self.csrf = ""
        self.call("/session")
        self.login("jalil")
        self.assertEqual(self.call("/profile")[1]["journal_id"], legacy)
        self.as_admin()
        self.assertEqual(self.call(self.weeks(legacy, suffix="/17"), "DELETE")[0], 200)
        app.initialize()
        self.assertEqual(self.call(self.weeks(legacy))[1], [])
        with app.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM weeks").fetchone()[0], 1)

    def test_preceding_admin_schema_migrates_without_admin_privileges(self):
        # Emulate a database from the immediately preceding version before migration 2.
        with app.connect() as db:
            db.execute("DELETE FROM schema_migrations WHERE version=2")
            db.execute("DELETE FROM intern_sessions")
            db.execute("DELETE FROM journals")
            db.execute("DELETE FROM accounts")
            db.execute(
                "INSERT INTO profiles(full_name,employee_id,email,role,password_hash) VALUES ('Previous Admin','old-admin','old@example.com','admin',?)",
                (app.password_hash("long-password-123"),),
            )
            db.execute(
                "INSERT INTO weeks(week,title,topics,labs,sample,published) VALUES (1,'Existing draft','x','',0,0)"
            )
        app.initialize()
        app.initialize()
        self.cookie = ""
        self.csrf = ""
        self.call("/session")
        self.login("old-admin")
        self.assertEqual(self.call("/profiles")[0], 404)
        self.assertEqual(self.call("/dashboard")[0], 404)
        with app.connect() as db:
            legacy = db.execute("SELECT id FROM journals WHERE legacy=1").fetchone()[0]
        self.assertEqual(self.call(self.weeks(legacy))[1], [])
        self.assertEqual(self.call(self.weeks(legacy, suffix="/1"), "DELETE")[0], 403)
