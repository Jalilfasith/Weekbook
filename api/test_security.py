import json
import time
import app
from test_support import ApiCase


class SecurityTest(ApiCase):
    def test_public_directory_excludes_private_identifiers_and_contacts(self):
        code, rows = self.call("/interns")
        self.assertEqual(code, 200)
        self.assertEqual({r["full_name"] for r in rows}, {"Alice Intern", "Bob Intern"})
        for r in rows:
            self.assertEqual(
                set(r),
                {"id", "full_name", "picture", "designation", "department", "weeks"},
            )
        self.assertNotIn("alice@example.com", json.dumps(rows))
        self.assertNotIn("private-alice", json.dumps(rows))

    def test_mentor_can_read_published_weeks_but_cannot_write(self):
        self.as_admin()
        self.save()
        self.save(number=2, published=False)
        self.call("/logout", "POST")
        self.assertEqual(len(self.call(self.weeks())[1]), 1)
        self.assertEqual(self.call("/interns")[1][0]["weeks"], 1)
        for suffix, method, data in [
            ("/1", "PUT", {}),
            ("/1", "DELETE", None),
            ("/import", "POST", b"bad"),
            ("/export", "GET", None),
        ]:
            self.assertEqual(self.call(self.weeks(suffix=suffix), method, data)[0], 401)
        self.assertEqual(self.call("/profile")[0], 401)

    def test_intern_cannot_read_drafts_or_modify_another_weekbook(self):
        self.as_admin()
        self.save(self.bob, published=False)
        self.call("/logout", "POST")
        self.login()
        self.assertEqual(self.call(self.weeks(self.bob))[1], [])
        for suffix, method, data in [
            ("/1", "PUT", {}),
            ("/1", "DELETE", None),
            ("/import", "POST", self.workbook((1, "Attack", "x", ""))),
            ("/export", "GET", None),
        ]:
            self.assertEqual(
                self.call(self.weeks(self.bob, suffix), method, data)[0], 403
            )
        # Client-supplied owner IDs never override the authenticated URL scope.
        self.assertEqual(
            self.save(journal_id=self.bob, account_id=2, user_id="bob")[0], 200
        )
        self.call("/logout", "POST")
        self.login("bob")
        self.assertEqual(self.call(self.weeks(self.bob))[1], [])
        self.assertEqual(self.call("/profile")[1]["contact"], "private-bob")

    def test_old_admin_routes_and_account_creation_are_not_exposed(self):
        for authenticated in (False, True):
            if authenticated:
                self.login()
            for path, method in [
                ("/profiles", "GET"),
                ("/profiles", "POST"),
                ("/profiles/1", "DELETE"),
                ("/settings", "PUT"),
                ("/dashboard", "GET"),
                ("/audit", "GET"),
                ("/weeks", "GET"),
                ("/weeks/1", "PUT"),
                ("/feedback", "GET"),
            ]:
                self.assertEqual(self.call(path, method, {})[0], 404 if method=="GET" else (403 if authenticated else 401))

    def test_csrf_rotation_expiry_logout(self):
        self.assertEqual(
            self.call(
                "/login",
                "POST",
                {"user_id": "alice", "password": "long-password-123"},
                csrf=False,
            )[0],
            403,
        )
        old = self.cookie
        self.login()
        self.assertNotEqual(old, self.cookie)
        self.assertEqual(
            self.call(self.weeks(suffix="/1"), "PUT", {}, csrf=False)[0], 403
        )
        active = self.cookie
        self.call("/logout", "POST")
        self.cookie = active
        self.assertEqual(self.call("/profile")[0], 401)
        self.call("/session")
        self.login()
        with app.connect() as db:
            db.execute("UPDATE intern_sessions SET expires=?", (time.time() - 1,))
        self.assertEqual(self.call("/profile")[0], 401)
        self.call("/session")
        for attribute in ["HttpOnly", "SameSite=Strict", "Secure"]:
            self.assertIn(attribute, self.headers["Set-Cookie"])

    def test_deactivated_account_hidden_and_old_session_denied(self):
        self.login()
        with app.connect() as db:
            db.execute("UPDATE accounts SET active=0 WHERE user_id='alice'")
        self.assertEqual(self.call("/profile")[0], 401)
        self.assertEqual(self.call(self.weeks())[0], 404)
        self.assertEqual(
            [p["full_name"] for p in self.call("/interns")[1]], ["Bob Intern"]
        )

    def test_private_feedback_remains_private_for_interns_and_mentors(self):
        data = {
            "name": "Mentor",
            "email": "mentor@example.com",
            "contact": "private",
            "category": "General",
            "message": "<script>alert(1)</script>",
        }
        self.assertEqual(self.call("/feedback","POST",data)[0],401)
        self.as_admin()
        code, result = self.call("/feedback", "POST", data)
        self.assertEqual(code, 201)
        self.assertNotIn("mentor@example.com", str(result))
        self.assertEqual(self.call("/feedback")[0], 404)
        self.login()
        self.assertEqual(self.call("/feedback")[0], 404)
        with app.connect() as db:
            self.assertEqual(
                db.execute("SELECT email FROM feedback").fetchone()[0],
                "mentor@example.com",
            )

    def test_rate_limits_count_failed_attempts(self):
        for _ in range(10):
            self.assertEqual(
                self.call("/login", "POST", {"user_id": "unknown", "password": "bad"})[
                    0
                ],
                401,
            )
        self.assertEqual(
            self.call("/login", "POST", {"user_id": "unknown", "password": "bad"})[0],
            429,
        )
        data = {
            "name": "N",
            "email": "n@example.com",
            "category": "General",
            "message": "hello",
        }
        # Exercise feedback quota independently of the exhausted login quota.
        with app.connect() as db:
            db.execute("DELETE FROM rate_limits WHERE key LIKE 'login:%'")
        self.as_admin()
        for _ in range(5):
            self.assertEqual(self.call("/feedback", "POST", data)[0], 201)
        self.assertEqual(self.call("/feedback", "POST", data)[0], 429)

    def test_provisioning_rejects_duplicate_user_ids_and_weak_passwords(self):
        with app.connect() as db:
            with self.assertRaises(ValueError):
                app.create_intern(db, "new", "New", "short")
            import sqlite3

            with self.assertRaises(sqlite3.IntegrityError):
                app.create_intern(db, "ALICE", "Duplicate", "long-password-123")
        self.login("ALICE")
        self.assertEqual(self.call("/profile")[1]["user_id"], "alice")

    def test_audit_targets_include_weekbook_identity_and_no_contact_data(self):
        self.as_admin()
        self.save()
        self.call(self.weeks(suffix="/1"), "DELETE")
        with app.connect() as db:
            rows = [dict(row) for row in db.execute("SELECT * FROM audit")]
        self.assertTrue(
            any(row["target"] == f"journal:{self.alice}; week:1" for row in rows)
        )
        self.assertNotIn("alice@example.com", str(rows))
        self.assertNotIn("long-password-123", str(rows))

    def test_private_reset_command_revokes_session(self):
        import os
        import subprocess
        import sys

        self.login()
        result = subprocess.run(
            [sys.executable, app.__file__, "reset-password", "--user-id", "alice"],
            env=dict(
                os.environ, DB_PATH=str(app.DB), INTERN_PASSWORD="new-long-password-123"
            ),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("sessions revoked", result.stdout)
        self.assertEqual(self.call("/profile")[0], 401)
        self.call("/session")
        self.assertEqual(
            self.call(
                "/login", "POST", {"user_id": "alice", "password": "long-password-123"}
            )[0],
            401,
        )
        self.assertEqual(
            self.call(
                "/login",
                "POST",
                {"user_id": "alice", "password": "new-long-password-123"},
            )[0],
            200,
        )

    def test_legacy_assignment_refuses_nonempty_destination(self):
        self.as_admin()
        self.save()
        with app.connect() as db:
            legacy = db.execute("INSERT INTO journals(legacy) VALUES (1)").lastrowid
            db.execute(app.SAVE_ENTRY, (legacy, 1, "Preserved", "Topic", "Lab"))
            with self.assertRaises(ValueError):
                app.assign_legacy(db, "alice")
            self.assertIsNone(
                db.execute(
                    "SELECT account_id FROM journals WHERE id=?", (legacy,)
                ).fetchone()[0]
            )
            self.assertEqual(
                db.execute(
                    "SELECT title FROM journal_weeks WHERE journal_id=?", (legacy,)
                ).fetchone()[0],
                "Preserved",
            )
            self.assertEqual(
                db.execute(
                    "SELECT title FROM journal_weeks WHERE journal_id=?", (self.alice,)
                ).fetchone()[0],
                "Learning",
            )
