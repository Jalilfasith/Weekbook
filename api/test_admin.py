import app
from test_support import ApiCase


class AdminPanelTest(ApiCase):
    def setUp(self):
        super().setUp()
        with app.connect() as db:
            self.admin_id = app.provision_admin(
                db, "operator", "Administrator", "long-password-123"
            )

    def test_admin_endpoints_deny_visitors_and_interns(self):
        for expected in (401, 403):
            for path, method, data in [
                ("/admin/interns", "GET", None),
                ("/admin/interns", "POST", {"is_admin": True}),
                ("/admin/interns/1", "PUT", {}),
                ("/admin/interns/1", "DELETE", {"confirm_user_id": "alice"}),
            ]:
                self.assertEqual(self.call(path, method, data)[0], expected)
            if expected == 401:
                self.login()

    def test_admin_identity_has_no_public_weekbook(self):
        self.login("operator")
        profile = self.call("/profile")[1]
        self.assertTrue(profile["is_admin"])
        self.assertIsNone(profile["journal_id"])
        names = {p["full_name"] for p in self.call("/interns")[1]}
        self.assertNotIn("Administrator", names)
        self.assertEqual(len(self.call("/admin/interns")[1]), 2)

    def test_create_generates_private_account_without_exposing_hash(self):
        self.login("operator")
        payload = {
            "user_id": "new-intern",
            "full_name": "New Intern",
            "password": "initial-password-123",
            "email": "new@example.com",
            "is_admin": True,
        }
        code, result = self.call("/admin/interns", "POST", payload)
        self.assertEqual(code, 201)
        self.assertNotIn("password", str(result))
        rows = self.call("/admin/interns")[1]
        self.assertFalse(any("password_hash" in row for row in rows))
        self.assertEqual(self.call("/admin/interns", "POST", payload)[0], 409)
        self.call("/logout", "POST")
        self.assertEqual(
            self.call(
                "/login",
                "POST",
                {"user_id": "new-intern", "password": "initial-password-123"},
            )[0],
            200,
        )
        self.assertFalse(self.call("/profile")[1]["is_admin"])
        self.assertEqual(self.call("/admin/interns")[0], 403)
        self.assertEqual(self.call(self.weeks(result["journal_id"]))[1], [])

    def test_update_reset_and_deactivate_preserve_weeks_and_revoke_sessions(self):
        self.login("operator")
        self.save()
        self.call("/logout","POST")
        self.login()
        old_cookie = self.cookie
        self.cookie = ""
        self.csrf = ""
        self.call("/session")
        self.login("operator")
        account = next(
            p for p in self.call("/admin/interns")[1] if p["user_id"] == "alice"
        )
        account.update(
            full_name="Alice Updated", active=False, password="replacement-password-123"
        )
        self.assertEqual(
            self.call("/admin/interns/" + str(account["id"]), "PUT", account)[0], 200
        )
        admin_cookie = self.cookie
        self.cookie = old_cookie
        self.assertEqual(self.call("/profile")[0], 401)
        self.cookie = admin_cookie
        account["active"] = True
        account["password"] = ""
        self.assertEqual(
            self.call("/admin/interns/" + str(account["id"]), "PUT", account)[0], 200
        )
        self.call("/logout", "POST")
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
                {"user_id": "alice", "password": "replacement-password-123"},
            )[0],
            200,
        )
        self.assertEqual(len(self.call(self.weeks())[1]), 1)
        self.assertEqual(self.call("/profile")[1]["full_name"], "Alice Updated")

    def test_delete_requires_exact_confirmation_and_preserves_other_intern(self):
        self.login("operator")
        self.save()
        self.call("/logout", "POST")
        self.login("operator")
        self.save(self.bob)
        self.call("/logout", "POST")
        self.login("operator")
        account = next(
            p for p in self.call("/admin/interns")[1] if p["user_id"] == "alice"
        )
        path = "/admin/interns/" + str(account["id"])
        self.assertEqual(
            self.call(path, "DELETE", {"confirm_user_id": "wrong"})[0], 400
        )
        self.assertEqual(
            self.call(path, "DELETE", {"confirm_user_id": "alice"})[0], 200
        )
        self.assertEqual(self.call(self.weeks())[0], 404)
        self.assertEqual(len(self.call(self.weeks(self.bob))[1]), 1)
        self.assertEqual(len(self.call("/admin/interns")[1]), 1)

    def test_admin_accounts_are_not_editable_or_deletable_via_intern_routes(self):
        self.login("operator")
        path = "/admin/interns/" + str(self.admin_id)
        self.assertEqual(
            self.call(path, "DELETE", {"confirm_user_id": "operator"})[0], 404
        )
        self.assertEqual(
            self.call(path, "PUT", {"is_admin": False, "active": False})[0], 404
        )
        self.assertEqual(
            self.call(
                "/admin/interns",
                "POST",
                {"user_id": "new", "full_name": "New", "password": "short"},
            )[0],
            400,
        )
        self.assertEqual(self.call("/admin/interns", "POST", {}, csrf=False)[0], 403)

    def test_admin_can_edit_another_intern_progress(self):
        self.login("operator")
        self.assertEqual(self.save()[0], 200)
        self.assertEqual(self.call(self.weeks(suffix="/export"))[0], 200)

    def test_migration_is_idempotent_and_keeps_credentials(self):
        self.login("operator")
        self.save()
        with app.connect() as db:
            before = db.execute(
                "SELECT password_hash FROM accounts WHERE user_id=?", ("alice",)
            ).fetchone()[0]
        app.initialize()
        app.initialize()
        with app.connect() as db:
            self.assertEqual(
                db.execute(
                    "SELECT password_hash FROM accounts WHERE user_id=?", ("alice",)
                ).fetchone()[0],
                before,
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM journal_weeks").fetchone()[0], 1
            )
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM schema_migrations WHERE version=3"
                ).fetchone()[0],
                1,
            )

    def test_admin_links_legacy_only_to_an_empty_confirmed_intern(self):
        with app.connect() as db:
            legacy = db.execute("INSERT INTO journals(legacy) VALUES (1)").lastrowid
            db.execute(app.SAVE_ENTRY, (legacy, 9, "Preserved history", "Topic", "Lab"))
        self.assertEqual(self.call("/admin/legacy")[0], 401)
        self.login("operator")
        self.assertEqual(self.call("/admin/legacy")[1]["weeks"], 1)
        alice = next(
            row for row in self.call("/admin/interns")[1] if row["user_id"] == "alice"
        )
        endpoint = "/admin/interns/" + str(alice["id"]) + "/assign-legacy"
        self.assertEqual(
            self.call(endpoint, "POST", {"confirm_user_id": "wrong"})[0], 400
        )
        self.assertEqual(
            self.call(endpoint, "POST", {"confirm_user_id": "alice"})[0], 200
        )
        self.assertIsNone(self.call("/admin/legacy")[1])
        self.call("/logout", "POST")
        self.login()
        self.assertEqual(self.call("/profile")[1]["journal_id"], legacy)
        self.assertEqual(
            self.call(self.weeks(legacy))[1][0]["title"], "Preserved history"
        )
