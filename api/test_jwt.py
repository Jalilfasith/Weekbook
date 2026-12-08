from unittest.mock import patch
import app
from test_support import ApiCase


class AuthTest(ApiCase):
    data = dict(full_name="New Visitor", username="visitor", email="v@example.org",
                password="StrongPass123", confirm_password="StrongPass123", is_admin=True, role="admin")

    def test_registration(self):
        before = self.call("/interns")
        self.assertEqual(self.call("/register","POST",self.data)[0],202)
        self.assertEqual(self.call("/interns"),before)
        for change,code in [({"username":"other"},409),({"email":"other@example.org"},409),
                            ({"email":"bad"},400),({"confirm_password":"no"},400),
                            ({"password":"short","confirm_password":"short"},400),({"full_name":""},400)]:
            self.assertEqual(self.call("/register","POST",self.data | change)[0],code)
        self.assertEqual(self.call("/login","POST",dict(user_id="visitor",password=self.data["password"]))[0],401)
        self.as_admin()
        self.assertEqual(self.call("/admin/requests/1/approve","POST")[0],200)
        self.call("/logout","POST")
        for login in ["V@example.org","visitor"]:
            code,result=self.call("/login","POST",dict(user_id=login,password=self.data["password"]))
            self.assertEqual(code,200)
            self.assertFalse(result["user"]["is_admin"])
            self.assertEqual(self.call("/admin/interns")[0],403)
            self.assertEqual(self.call(self.weeks()+"?manage=1")[0],403)
            self.assertEqual(self.save(is_admin=True)[0],403)
            self.assertEqual(self.call("/settings","PUT",{})[0],403)
            self.call("/logout","POST")

    def test_expired_tampered_rotation_and_logout(self):
        with patch.object(app,"ACCESS_TTL",-1):
            self.as_admin()
        self.assertEqual(self.call("/profile")[0],401)
        old=self.cookie
        self.assertEqual(self.call("/refresh","POST",csrf=False)[0],403)
        self.assertEqual(self.call("/refresh","POST")[0],200)
        current=self.cookie
        self.cookie=old
        self.assertEqual(self.call("/refresh","POST")[0],401)
        self.cookie=current[:-6]+"xxxxxx"
        self.assertEqual(self.call("/admin/interns")[0],401)
        self.assertEqual(self.save()[0],401)
        self.cookie=current
        self.assertEqual(self.call("/admin/interns")[0],200)
        self.assertEqual(self.call("/logout","POST")[0],200)
        self.cookie=current
        self.assertEqual(self.call("/refresh","POST")[0],401)
        self.assertEqual(self.call("/profile")[0],401)

    def test_publish_and_revoke(self):
        self.assertEqual(self.call(self.weeks()+"?manage=1")[0],401)
        self.as_admin()
        self.assertEqual(self.save(published=False)[0],200)
        self.assertEqual(self.call(self.weeks())[1],[])
        self.assertEqual(len(self.call(self.weeks()+"?manage=1")[1]),1)
        self.assertEqual(self.save(published=True)[0],200)
        self.assertEqual(len(self.call(self.weeks())[1]),1)
        self.assertEqual(self.save(published=False)[0],200)
        self.assertEqual(self.call(self.weeks())[1],[])
        self.assertEqual(self.call("/settings","PUT",dict(title="Example",introduction="Test"))[0],200)
        with app.connect() as db:
            db.execute("UPDATE accounts SET is_admin=0")
        self.assertEqual(self.save()[0],403)

    def test_direct_requests(self):
        for path,method in [("/admin/interns","POST"),("/admin/interns/1","DELETE"),
                            ("/settings","PUT"),(self.weeks(suffix="/1"),"PATCH"),
                            (self.weeks(suffix="/import"),"POST"),(self.weeks(suffix="/export"),"GET")]:
            self.assertEqual(self.call(path,method,{},csrf=False)[0],401)
        self.as_admin()
        self.assertEqual(self.call("/session")[1]["user"]["is_admin"],True)
        self.assertEqual(self.call("/session")[1]["user"]["is_admin"],True)
        self.assertEqual(self.call("/settings","PUT",{},csrf=False)[0],403)
