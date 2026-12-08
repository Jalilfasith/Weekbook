"""Exercise the real Nginx/API boundary against an isolated CI instance."""

import http.cookiejar
import io
import json
import os
import urllib.error
import urllib.request
from openpyxl import Workbook

base = os.environ.get("WEEKBOOK_URL", "http://127.0.0.1:8181")
client = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
csrf = ""


def request(path, method="GET", data=None, expected=200):
    global csrf
    content = (
        data
        if isinstance(data, bytes)
        else json.dumps(data).encode()
        if data is not None
        else None
    )
    headers = {"Content-Type": "application/json", "X-CSRF-Token": csrf}
    req = urllib.request.Request(
        base + path, data=content, headers=headers, method=method
    )
    try:
        response = client.open(req, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    assert response.status == expected, (path, response.status)
    raw = response.read()
    if "application/json" not in response.headers.get("Content-Type", ""):
        return raw
    payload = json.loads(raw)
    if isinstance(payload, dict) and "csrf" in payload:
        csrf = payload["csrf"]
    return payload


assert b"Weekbook" in request("/")
request("/api/session")
directory = request("/api/interns")
assert directory and all("email" not in p and "user_id" not in p for p in directory)
request(
    f"/api/interns/{directory[0]['id']}/weeks/999",
    "PUT",
    {"title": "Unauthorized", "topics": "x", "labs": ""},
    401,
)
request("/api/feedback", expected=404)


def login(user_id):
    return request(
        "/api/login",
        "POST",
        {"user_id": user_id, "password": os.environ["INTERN_PASSWORD"]},
    )["user"]["journal_id"]


other = login(os.environ["SECOND_INTERN_USER_ID"])
request("/api/logout", "POST")
owner = login(os.environ["INTERN_USER_ID"])
assert other != owner
endpoint = f"/api/interns/{owner}/weeks"
request(f"/api/interns/{other}/weeks" + "/999", "PUT", {}, 403)
request(f"/api/interns/{other}/weeks" + "/export", expected=403)
request("/api/logout","POST")
login("ci-admin")
book = Workbook()
book.active.append(["Week", "Title", "Topics", "Practicals"])
book.active.append([999, "CI smoke test", "Compose", "Checked proxy"])
out = io.BytesIO()
book.save(out)
request(endpoint + "/import", "POST", out.getvalue())
assert any(w["week"] == 999 for w in request(endpoint))
assert request(endpoint + "/export")[:2] == b"PK"
assert not any(w["week"] == 999 for w in request(f"/api/interns/{other}/weeks"))
request(endpoint + "/999", "DELETE")
request("/api/logout", "POST")
request("/api/profile", expected=401)
print(
    "Nginx mentor access, admin-only writes, authentication, Excel, deletion, and logout checks passed."
)
