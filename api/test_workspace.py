import io
from PIL import Image
from test_support import ApiCase
import app


class WorkspaceTest(ApiCase):
    def test_owner_scope(self):
        self.login()
        self.assertEqual(self.save(published=False)[0],200)
        self.assertEqual(self.call(self.weeks())[1],[])
        self.assertEqual(len(self.call(self.weeks()+"?manage=1")[1]),1)
        self.assertEqual(self.save(status="Completed")[0],200)
        self.assertEqual(self.call(self.weeks(suffix="/import"),"POST",self.workbook((2,"Test","Learn","Lab")))[0],200)
        self.assertEqual(self.call(self.weeks(suffix="/export"))[0],200)
        self.assertEqual(self.call(self.weeks(suffix="/2"),"DELETE")[0],200)
        self.assertEqual(self.save(self.bob)[0],403)
        self.assertEqual(self.call(self.weeks(self.bob)+"?manage=1")[0],403)
        self.assertEqual(self.call("/admin/requests/1/approve","POST")[0],403)

    def test_profile(self):
        self.login()
        self.assertEqual(self.call("/profile","PUT",dict(full_name="Alice",github="https://github.com/alice",is_admin=True))[0],200)
        self.assertFalse(self.call("/profile")[1]["is_admin"])
        self.assertEqual(self.call("/profile/photo","PUT",b"invalid")[0],400)
        buf=io.BytesIO()
        Image.new("RGB",(400,400)).save(buf,"PNG")
        self.assertEqual(self.call("/profile/photo","PUT",buf.getvalue())[0],200)
        self.assertEqual(self.call("/interns")[1][0]["github"],"alice")
        self.assertTrue(self.call("/photos/1")[1].startswith(b"\x89PNG"))
        self.assertEqual(self.call("/profile/photo","DELETE")[0],200)
        self.assertEqual(self.call("/photos/1")[0],404)

    def test_mentor(self):
        data=dict(username="mentor",full_name="Mentor",email="m@example.org",password="long-password-123",confirm_password="long-password-123")
        self.assertEqual(self.call("/register","POST",data)[0],202)
        self.assertEqual(self.call("/resources")[0],401)
        self.as_admin()
        self.assertNotIn("secret",self.call("/admin/requests")[1][0])
        self.assertEqual(self.call("/admin/requests/1/reject","POST")[0],200)
        self.assertEqual(self.call("/register","POST",data)[0],202)
        self.assertEqual(self.call("/admin/requests/2/mentor","POST")[0],200)
        self.assertEqual(self.call("/admin/requests/2/approve","POST")[0],404)
        self.call("/logout","POST")
        self.login("mentor")
        self.assertEqual(self.save()[0],403)
        resource=dict(title="Doc",category="Linux",url="https://example.org")
        self.assertEqual(self.call("/resources","POST",resource|dict(url="javascript:bad"))[0],400)
        self.assertEqual(self.call("/resources","POST",resource)[0],200)
        self.call("/logout","POST")
        self.login()
        self.assertEqual(len(self.call("/resources")[1]),1)
        self.assertEqual(self.call("/resources/1","DELETE")[0],403)
        self.assertEqual(self.call("/resources","POST",resource)[0],403)

    def test_existing_and_wrong_portal(self):
        with app.connect() as db:
            db.execute("DELETE FROM journals WHERE account_id=1")
        self.login()
        self.assertEqual(self.call("/request-access","POST")[0],202)
        self.assertEqual(self.call("/request-access","POST")[0],409)
        self.call("/logout","POST")
        self.as_admin()
        self.assertEqual(self.call("/admin/requests/1/approve","POST")[0],200)
        self.call("/logout","POST")
        self.assertEqual(self.call("/login","POST",dict(user_id="alice",password="long-password-123",portal="admin"))[0],403)
        self.login()
        self.assertIsNotNone(self.call("/profile")[1]["journal_id"])
