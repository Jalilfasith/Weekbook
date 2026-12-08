"""Weekbook WSGI API. SQLite migrations preserve legacy journal rows."""

import bcrypt
from PIL import Image
import jwt
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from openpyxl import Workbook
from excel_import import MAX_UPLOAD, read_weeks, read_extended

DB = Path(os.environ.get("DB_PATH", "/data/weeks.sqlite3"))
SESSION_TTL = 8 * 3600
EXTRA = {
    "theory": "",
    "tools": "",
    "repositories": "",
    "attachments": "",
    "status": "In progress",
    "published": 1,
}


class HTTPError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def password_hash(password):
    return bcrypt.hashpw(hashlib.sha256(password.encode()).hexdigest().encode(),
                         bcrypt.gensalt(rounds=12)).decode()


def password_ok(password, saved):
    if saved.startswith("$2"):
        return bcrypt.checkpw(hashlib.sha256(password.encode()).hexdigest().encode(), saved.encode())
    # Legacy scrypt records are upgraded after a successful login.
    salt, digest = saved.split(":")
    return hmac.compare_digest(
        hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt),
            n=32768,
            r=8,
            p=1,
            maxmem=64 * 1024 * 1024,
        ).hex(),
        digest,
    )


def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS weeks (week INTEGER PRIMARY KEY,title TEXT,topics TEXT,labs TEXT,sample INTEGER)"
        )
        columns = {r["name"] for r in db.execute("PRAGMA table_info(weeks)")}
        for key, default in EXTRA.items():
            if key not in columns:
                kind = "INTEGER" if key == "published" else "TEXT"
                literal = (
                    str(default) if isinstance(default, int) else "'" + default + "'"
                )
                db.execute(
                    f"ALTER TABLE weeks ADD COLUMN {key} {kind} NOT NULL DEFAULT {literal}"
                )
        statements = [
            """CREATE TABLE IF NOT EXISTS profiles (id INTEGER PRIMARY KEY,full_name TEXT NOT NULL,employee_id TEXT UNIQUE NOT NULL,picture TEXT NOT NULL DEFAULT '',designation TEXT NOT NULL DEFAULT '',department TEXT NOT NULL DEFAULT '',email TEXT UNIQUE NOT NULL,contact TEXT NOT NULL DEFAULT '',active INTEGER NOT NULL DEFAULT 1,role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('admin','user')),password_hash TEXT NOT NULL)""",
            "CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY,csrf TEXT NOT NULL,user_id INTEGER REFERENCES profiles(id) ON DELETE CASCADE,expires INTEGER NOT NULL)",
            "CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY,name TEXT,email TEXT,contact TEXT,category TEXT,message TEXT,created INTEGER,status TEXT NOT NULL DEFAULT 'Unread')",
            "CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY,actor INTEGER,action TEXT,target TEXT,created INTEGER)",
            "CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1),title TEXT,introduction TEXT,public_name TEXT,employee_id TEXT,designation TEXT)",
            "CREATE TABLE IF NOT EXISTS rate_limits (key TEXT PRIMARY KEY,count INTEGER,expires INTEGER)",
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY,applied INTEGER)",
        ]
        for statement in statements:
            db.execute(statement)
        db.execute(
            "INSERT OR IGNORE INTO settings VALUES (1,'Weekbook','Your weekly record of what you studied and what you built.','Jalil Fasith','0092','DevOps')"
        )
        db.execute(
            "INSERT OR IGNORE INTO schema_migrations VALUES (1,?)", (int(time.time()),)
        )
        migrate_intern_workbooks(db)
        account_columns = {r["name"] for r in db.execute("PRAGMA table_info(accounts)")}
        if "is_admin" not in account_columns:
            db.execute(
                "ALTER TABLE accounts ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0"
            )
        db.execute(
            "INSERT OR IGNORE INTO schema_migrations VALUES (3,?)", (int(time.time()),)
        )
        if not db.execute("SELECT 1 FROM schema_migrations WHERE version=4").fetchone():
            db.execute("DELETE FROM intern_sessions")
            db.execute("ALTER TABLE intern_sessions ADD COLUMN signing_key BLOB")
            db.execute("INSERT INTO schema_migrations VALUES (4,?)", (int(time.time()),))
        if not db.execute("SELECT 1 FROM schema_migrations WHERE version=5").fetchone():
            db.execute("ALTER TABLE accounts ADD COLUMN github TEXT NOT NULL DEFAULT ''")
            db.execute("ALTER TABLE accounts ADD COLUMN mentor INTEGER NOT NULL DEFAULT 0")
            db.execute("CREATE TABLE photos(uid INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, png BLOB NOT NULL)")
            db.execute("""CREATE TABLE requests(id INTEGER PRIMARY KEY AUTOINCREMENT,
                login TEXT UNIQUE COLLATE NOCASE, name TEXT, email TEXT UNIQUE COLLATE NOCASE,
                secret TEXT, requested TEXT NOT NULL DEFAULT 'intern', existing INTEGER UNIQUE REFERENCES accounts(id) ON DELETE CASCADE, created INTEGER)""")
            db.execute("""CREATE TABLE resources(id INTEGER PRIMARY KEY AUTOINCREMENT,
                author INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
                title TEXT, url TEXT, category TEXT, notes TEXT, created INTEGER)""")
            db.execute("INSERT INTO schema_migrations VALUES (5,?)",(int(time.time()),))
    os.chmod(DB, 0o600)


def migrate_intern_workbooks(db):
    """Copy legacy data once; retain original tables as a migration snapshot."""
    db.execute(
        "CREATE TABLE IF NOT EXISTS accounts (id INTEGER PRIMARY KEY, user_id TEXT UNIQUE NOT NULL COLLATE NOCASE,full_name TEXT NOT NULL,picture TEXT NOT NULL DEFAULT '',designation TEXT NOT NULL DEFAULT '',department TEXT NOT NULL DEFAULT '',email TEXT NOT NULL DEFAULT '',contact TEXT NOT NULL DEFAULT '',active INTEGER NOT NULL DEFAULT 1,password_hash TEXT NOT NULL)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS journals (id INTEGER PRIMARY KEY,account_id INTEGER UNIQUE REFERENCES accounts(id),legacy INTEGER NOT NULL DEFAULT 0)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS journal_weeks (journal_id INTEGER NOT NULL REFERENCES journals(id),week INTEGER NOT NULL,title TEXT,topics TEXT,labs TEXT,sample INTEGER,theory TEXT NOT NULL DEFAULT '',tools TEXT NOT NULL DEFAULT '',repositories TEXT NOT NULL DEFAULT '',attachments TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'In progress',published INTEGER NOT NULL DEFAULT 1,PRIMARY KEY(journal_id,week))"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS intern_sessions (token TEXT PRIMARY KEY,csrf TEXT NOT NULL,user_id INTEGER REFERENCES accounts(id),expires INTEGER NOT NULL)"
    )
    if db.execute("SELECT 1 FROM schema_migrations WHERE version=2").fetchone():
        return
    db.execute(
        "INSERT INTO accounts(id,user_id,full_name,picture,designation,department,email,contact,active,password_hash) SELECT id,employee_id,full_name,picture,designation,department,email,contact,active,password_hash FROM profiles"
    )
    if db.execute("SELECT 1 FROM weeks LIMIT 1").fetchone():
        jid = db.execute("INSERT INTO journals(legacy) VALUES (1)").lastrowid
        db.execute(
            "INSERT INTO journal_weeks SELECT ?,week,title,topics,labs,sample,theory,tools,repositories,attachments,status,published FROM weeks",
            (jid,),
        )
    db.execute("INSERT INTO journals(account_id) SELECT id FROM accounts")
    db.execute("INSERT INTO schema_migrations VALUES (2,?)", (int(time.time()),))


def clean(payload):
    if not isinstance(payload, dict):
        raise ValueError("Send a JSON object.")
    values = [
        field(payload, key, limit)
        for key, limit in [("title", 80), ("topics", 4000), ("labs", 4000)]
    ]
    if not values[0] or not any(values[1:]):
        raise ValueError("Add a title and at least one topic or practical.")
    return values


def field(data, key, limit=4000, required=False):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        raise ValueError(f"Check {key} (up to {limit} characters).")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{key} is required.")
    return value


def email(data):
    value = field(data, "email", 254, True).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValueError("Enter a valid email address.")
    return value


def links(value):
    for line in value.splitlines():
        parsed = urlsplit(line)
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Links must be complete HTTPS URLs without credentials.")
    return value


def body(env, raw=False):
    size = int(env.get("CONTENT_LENGTH") or 0)
    if not 0 < size <= (MAX_UPLOAD if raw else 65536):
        raise ValueError("Request is empty or exceeds the upload limit.")
    content = env["wsgi.input"].read(size)
    if raw:
        return content
    if env.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
        raise HTTPError(415, "Use application/json.")
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("Send a JSON object.")
    return data


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def session(db, env):
    cookie = SimpleCookie()
    try:
        cookie.load(env.get("HTTP_COOKIE", ""))
        token = cookie["weekbook_session"].value if "weekbook_session" in cookie else ""
    except Exception:
        token = ""
    row = db.execute(
        "SELECT * FROM intern_sessions WHERE token=? AND expires>?",
        (digest(token), time.time()),
    ).fetchone()
    user = (
        db.execute(
            "SELECT * FROM accounts WHERE id=? AND active=1", (row["user_id"],)
        ).fetchone()
        if row and row["user_id"]
        else None
    )
    if row and row["user_id"] and not user:
        row = None
    if user:
        try:
            claims = jwt.decode(cookie["wb_access"].value, row["signing_key"],
                                algorithms=["HS256"], issuer="weekbook", audience="weekbook-api",
                                options={"require": ["sub", "iat", "exp", "sid"]})
            if claims["sub"] != str(user["id"]) or claims["sid"] != row["token"]:
                user = None
        except (KeyError, jwt.InvalidTokenError, TypeError, ValueError):
            user = None
    return row, user


ACCESS_TTL = 600


def new_session(db, env, user_id=None, expires=None, csrf=None):
    token = secrets.token_urlsafe(32)
    csrf = csrf or secrets.token_urlsafe(32)
    now = int(time.time())
    expires = expires or now + SESSION_TTL
    key = secrets.token_bytes(32) if user_id else None
    db.execute("DELETE FROM intern_sessions WHERE expires<=?", (now,))
    db.execute("INSERT INTO intern_sessions VALUES (?,?,?,?,?)",
               (digest(token), csrf, user_id, expires, key))
    secure = "" if os.getenv("COOKIE_SECURE", "true").lower() == "false" else "; Secure"
    flags = "; Path=/; HttpOnly; SameSite=Strict" + secure
    ttl = min(ACCESS_TTL, expires - now) if user_id else 0
    access = jwt.encode({"iss":"weekbook", "aud":"weekbook-api", "sub":str(user_id),
                         "sid":digest(token), "iat":now, "exp":now+ttl},
                        key, algorithm="HS256") if user_id else ""
    env["_cookies"] = [f"weekbook_session={token}; Max-Age={expires-now}{flags}",
                       f"wb_access={access}; Max-Age={ttl}{flags}"]
    return csrf


def register(db, data):
    name = field(data, "full_name", 120, True)
    login = field(data, "username", 80, True)
    address = email(data)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,79}", login):
        raise ValueError("Use 3–80 username characters, starting with a letter or number.")
    password = field(data, "password", 128, True)
    if password != data["password"] or password != field(data, "confirm_password", 128, True) or password != data["confirm_password"]:
        raise ValueError("Passwords must match and have no surrounding spaces.")
    if len(password) < 12 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise ValueError("Use at least 12 characters including letters and numbers.")
    if db.execute("SELECT 1 FROM accounts WHERE user_id=?", (login,)).fetchone():
        raise HTTPError(409, "Username already exists.")
    if db.execute("SELECT 1 FROM accounts WHERE email=? COLLATE NOCASE", (address,)).fetchone():
        raise HTTPError(409, "Email already registered.")
    if db.execute("SELECT 1 FROM requests WHERE login=? OR email=?", (login,address)).fetchone():
        raise HTTPError(409,"A request already exists for that username or email.")
    db.execute("INSERT INTO requests(login,name,email,secret,requested,created) VALUES (?,?,?,?,?,?)",
               (login,name,address,password_hash(password),"mentor" if data.get("requested")=="mentor" else "intern",int(time.time())))
    return 202, {"message":"Request submitted. Sign in after administrator approval."}


def review(db, user, path, method):
    if path == "/api/admin/requests" and method == "GET":
        return 200, [dict(r) for r in db.execute("SELECT id,login,name,email,requested,created FROM requests ORDER BY id")]
    match = re.fullmatch(r"/api/admin/requests/(\d+)/(approve|reject|mentor)", path)
    if not match or method != "POST":
        raise HTTPError(404,"Unknown request.")
    req = db.execute("SELECT * FROM requests WHERE id=?", (match[1],)).fetchone()
    if not req:
        raise HTTPError(404,"Request already reviewed.")
    if match[2] != "reject":
        uid = req["existing"]
        if uid is None:
            if db.execute("SELECT 1 FROM accounts WHERE user_id=? OR email=? COLLATE NOCASE",(req["login"],req["email"])).fetchone():
                raise HTTPError(409,"Account exists. Review the request before rejecting it.")
            uid = db.execute("INSERT INTO accounts(user_id,full_name,email,password_hash) VALUES (?,?,?,?)",
                             (req["login"],req["name"],req["email"],req["secret"])).lastrowid
        if match[2] == "mentor":
            db.execute("UPDATE accounts SET mentor=1 WHERE id=?", (uid,))
        else:
            db.execute("INSERT INTO journals(account_id) VALUES (?)",(uid,))
        db.execute("DELETE FROM intern_sessions WHERE user_id=?", (uid,))
    db.execute("DELETE FROM requests WHERE id=?", (req["id"],))
    audit(db,user,"request "+match[2],req["id"])
    return 200, {"message":"Request reviewed."}


def workspace(db,user,path,method,env):
    if not user:
        raise HTTPError(401,"Please sign in.")
    uid = user["id"]
    journal = db.execute("SELECT id FROM journals WHERE account_id=?", (uid,)).fetchone()
    if path == "/api/request-access" and method=="POST" and not (journal or user["mentor"] or user["is_admin"]):
        if db.execute("SELECT 1 FROM requests WHERE existing=?", (uid,)).fetchone():
            raise HTTPError(409,"Your request is awaiting review.")
        db.execute("INSERT INTO requests(login,name,email,existing,created) VALUES (?,?,?,?,?)",
                   (user["user_id"],user["full_name"],user["email"],uid,int(time.time())))
        return 202, {"message":"Request submitted for approval."}
    if path == "/api/profile" and method=="PUT" and journal:
        data = body(env)
        gh = field(data,"github",100).removeprefix("https://github.com/").rstrip("/")
        if gh and not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?",gh):
            raise ValueError("Enter a GitHub username or profile URL.")
        db.execute("UPDATE accounts SET full_name=?,department=?,designation=?,contact=?,github=? WHERE id=?",
                   (field(data,"full_name",120,True),field(data,"department",120),field(data,"designation",120),
                    field(data,"contact",40),gh,uid))
    elif path == "/api/profile/photo" and method in ("PUT","DELETE") and journal:
        if method=="DELETE":
            db.execute("DELETE FROM photos WHERE uid=?", (uid,))
            db.execute("UPDATE accounts SET picture='' WHERE id=?", (uid,))
        else:
            content=body(env,True)
            try:
                with Image.open(io.BytesIO(content), formats=["PNG"]) as img:
                    if max(img.size)>2048 or img.is_animated:
                        raise ValueError("Use a static PNG up to 2048 pixels per side.")
                    img.thumbnail((384,384))
                    clean_image=img.convert("RGBA")
                    clean_image.info.clear()
                    out=io.BytesIO()
                    clean_image.save(out,"PNG")
            except (OSError,Image.DecompressionBombError,SyntaxError,OverflowError) as exc:
                raise ValueError("Choose a valid PNG under 1 MiB.") from exc
            db.execute("INSERT OR REPLACE INTO photos VALUES (?,?)",(uid,out.getvalue()))
    elif path.startswith("/api/resources") and (journal or user["mentor"] or user["is_admin"]):
        if path=="/api/resources" and method=="GET":
            return 200,[dict(r) for r in db.execute("""SELECT r.id,r.title,r.url,r.notes,r.category,a.full_name,r.author=? AS mine
                FROM resources r LEFT JOIN accounts a ON a.id=r.author ORDER BY r.id DESC""",(uid,))]
        if not (user["mentor"] or user["is_admin"]):
            raise HTTPError(403,"Only approved mentors and admins can share resources.")
        if path=="/api/resources" and method=="POST":
            data=body(env)
            url=field(data,"url",1500,True)
            if not re.fullmatch(r"https://[^\s\\]+",url):
                raise ValueError("Enter one HTTPS link.")
            db.execute("INSERT INTO resources(author,title,url,category,notes,created) VALUES (?,?,?,?,?,?)",
                       (uid,field(data,"title",120,True),links(url),field(data,"category",60,True),
                        field(data,"notes",800),int(time.time())))
        elif method=="DELETE" and re.fullmatch(r"/api/resources/\d+",path):
            if not db.execute("DELETE FROM resources WHERE id=? AND (author=? OR ?)",(path.split("/")[-1],uid,user["is_admin"])).rowcount:
                raise HTTPError(403,"You can only remove your own links.")
        else:
            raise HTTPError(404,"Unknown resource.")
    else:
        raise HTTPError(403,"Approved access required.")
    audit(db,user,method+" "+path,uid)
    return 200, {"message":"Saved."}


def rate(env, category, limit):
    # Separate committed transaction: rejected requests must still consume quota.
    key = category + ":" + env.get("REMOTE_ADDR", "unknown")
    now = int(time.time())
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM rate_limits WHERE expires<=?", (now,))
        row = db.execute("SELECT count FROM rate_limits WHERE key=?", (key,)).fetchone()
        if row and row[0] >= limit:
            raise HTTPError(429, "Too many attempts. Try again in 15 minutes.")
        db.execute(
            "INSERT INTO rate_limits VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1",
            (key, now + 900),
        )


def audit(db, user, action, target):
    db.execute(
        "INSERT INTO audit(actor,action,target,created) VALUES (?,?,?,?)",
        (user["id"], action, str(target), int(time.time())),
    )


def private_profile(db, row):
    result = {
        k: row[k]
        for k in (
            "id",
            "user_id",
            "full_name",
            "picture",
            "designation",
            "department",
            "email",
            "contact",
            "active",
        )
    }
    journal = db.execute(
        "SELECT id FROM journals WHERE account_id=?", (row["id"],)
    ).fetchone()
    result["journal_id"] = journal[0] if journal else None
    result["mentor"] = bool(row["mentor"])
    result["github"] = row["github"]
    if journal and db.execute("SELECT 1 FROM photos WHERE uid=?",(row["id"],)).fetchone():
        result["picture"] = "/api/photos/"+str(journal[0])
    result["is_admin"] = bool(row["is_admin"])
    return result


def directory(db):
    result = []
    settings = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    for row in db.execute(
        "SELECT j.id,j.legacy,j.account_id,a.github,a.full_name,a.picture,a.designation,a.department FROM journals j LEFT JOIN accounts a ON a.id=j.account_id WHERE a.active=1 OR (j.legacy=1 AND j.account_id IS NULL) ORDER BY a.full_name,j.id"
    ):
        item = {
            k: row[k]
            for k in ("id", "full_name", "picture", "designation", "department")
        }
        if row["account_id"] is None:
            item.update(
                full_name=settings["public_name"],
                picture="",
                designation=settings["designation"],
                department="",
            )
        if row["github"]:
            item["github"]=row["github"]
        if db.execute("SELECT 1 FROM photos WHERE uid=?",(row["account_id"],)).fetchone():
            item["picture"]="/api/photos/"+str(row["id"])
        item["weeks"] = db.execute(
            "SELECT count(*) FROM journal_weeks WHERE journal_id=? AND published=1",
            (row["id"],),
        ).fetchone()[0]
        result.append(item)
    return result


def get_journal(db, jid, user, write=False):
    journal = db.execute(
        "SELECT j.*,a.active FROM journals j LEFT JOIN accounts a ON a.id=j.account_id WHERE j.id=?",
        (jid,),
    ).fetchone()
    if not journal or (journal["account_id"] is not None and not journal["active"]):
        raise HTTPError(404, "Weekbook not found.")
    owner = bool(user and (user["is_admin"] or journal["account_id"] == user["id"]))
    if write and not owner:
        raise HTTPError(
            403 if user else 401, "Administrator access required."
        )
    return journal, owner


def metadata(data):
    extra = {k: field(data, k) for k in EXTRA if k not in ("status", "published")}
    for key in ("repositories", "attachments"):
        links(extra[key])
    extra["status"] = data.get("status", "In progress")
    extra["published"] = data.get("published", True)
    if (
        extra["status"] not in ("Planned", "In progress", "Completed")
        or type(extra["published"]) not in (bool, int)
        or extra["published"] not in (0, 1)
    ):
        raise ValueError("Choose a valid status and publication setting.")
    return extra


SAVE_ENTRY = """INSERT INTO journal_weeks(journal_id,week,title,topics,labs,sample) VALUES (?,?,?,?,?,0)
ON CONFLICT(journal_id,week) DO UPDATE SET title=excluded.title,topics=excluded.topics,labs=excluded.labs,sample=0"""


def update_week_metadata(db, jid, number, extra):
    saved = dict(
        db.execute(
            "SELECT * FROM journal_weeks WHERE journal_id=? AND week=?", (jid, number)
        ).fetchone()
    )
    saved.update(extra)
    db.execute(
        "UPDATE journal_weeks SET theory=?,tools=?,repositories=?,attachments=?,status=?,published=? WHERE journal_id=? AND week=?",
        (
            saved["theory"],
            saved["tools"],
            saved["repositories"],
            saved["attachments"],
            saved["status"],
            saved["published"],
            jid,
            number,
        ),
    )


def route(env):
    path, method = env["PATH_INFO"], env["REQUEST_METHOD"]
    if path == "/api/login" and method == "POST":
        rate(env, "login", 10)
    if path == "/api/register" and method == "POST":
        rate(env, "register", 10)
    if path == "/api/feedback" and method == "POST":
        rate(env, "feedback", 5)
    with closing(connect()) as db, db:
        if method != "GET":
            db.execute("BEGIN IMMEDIATE")
        sess, user = session(db, env)
        if method != "GET" and path not in ("/api/login","/api/register","/api/logout","/api/refresh"):
            scoped = re.fullmatch(r"/api/(?:interns/[1-9][0-9]*/weeks/(?:import|[1-9][0-9]{0,2})|profile(?:/photo)?|request-access|resources(?:/[0-9]+)?)",path)
            if not user or not (user["is_admin"] or scoped):
                raise HTTPError(403 if user else 401, "Administrator access required.")
        if path in ("/api/logout", "/api/refresh") and (not sess or not sess["user_id"]):
            raise HTTPError(401, "Sign in again.")
        if method not in ("GET", "HEAD"):
            if not sess or not env.get("HTTP_X_CSRF_TOKEN", "").isascii() or not hmac.compare_digest(
                env.get("HTTP_X_CSRF_TOKEN", ""), sess["csrf"]
            ):
                raise HTTPError(
                    403, "Reload the page and try again (CSRF token required)."
                )
        photo=re.fullmatch(r"/api/photos/([1-9][0-9]{0,17})",path)
        if photo and method=="GET":
            row=db.execute("SELECT p.png FROM photos p JOIN accounts a ON a.id=p.uid JOIN journals j ON j.account_id=a.id WHERE a.active=1 AND j.id=?",(photo[1],)).fetchone()
            if not row:
                raise HTTPError(404,"Photo unavailable.")
            env["_png"]=True
            return 200,row[0]
        if path in ("/api/request-access","/api/profile/photo") or path.startswith("/api/resources") or (path=="/api/profile" and method=="PUT"):
            return workspace(db,user,path,method,env)
        if path == "/api/session" and method == "GET":
            return 200, {
                "refreshable": bool(sess and sess["user_id"] and not user),
                "csrf": sess["csrf"] if sess else new_session(db, env),
                "user": private_profile(db, user) if user else None,
            }
        if path == "/api/refresh" and method == "POST":
            account = db.execute("SELECT * FROM accounts WHERE id=? AND active=1", (sess["user_id"],)).fetchone()
            if not account or not db.execute("DELETE FROM intern_sessions WHERE token=? AND expires>?", (sess["token"],time.time())).rowcount:
                raise HTTPError(401, "Sign in again.")
            csrf = new_session(db, env, account["id"], sess["expires"], sess["csrf"])
            return 200, {"csrf":csrf, "user":private_profile(db, account)}
        if path == "/api/register" and method == "POST":
            return register(db, body(env))
        if path == "/api/login" and method == "POST":
            data = body(env)
            login = field(data, "user_id", 254, True)
            matches = db.execute("SELECT * FROM accounts WHERE user_id=? OR email=? COLLATE NOCASE LIMIT 2",
                                 (login, login)).fetchall()
            account = matches[0] if len(matches) == 1 else None
            password = field(data, "password", 128, True)
            valid = password_ok(
                password,
                account["password_hash"] if account else "00" * 16 + ":" + "00" * 64,
            )
            if not account or not valid or not account["active"]:
                raise HTTPError(
                    401, "User ID or password is incorrect, or the account is inactive."
                )
            portal=data.get("portal")
            if portal and portal != ("admin" if account["is_admin"] else "mentor" if account["mentor"] else "intern"):
                raise HTTPError(403,"Choose the login for your account type.")
            db.execute("DELETE FROM intern_sessions WHERE token=?", (sess["token"],))
            if not account["password_hash"].startswith("$2"):
                db.execute("UPDATE accounts SET password_hash=? WHERE id=?", (password_hash(password),account["id"]))
            csrf = new_session(db, env, account["id"])
            audit(db, account, "login", account["id"])
            return 200, {"csrf": csrf, "user": private_profile(db, account)}
        if path == "/api/logout" and method == "POST":
            if user:
                audit(db, user, "logout", user["id"])
            db.execute("DELETE FROM intern_sessions WHERE token=?", (sess["token"],))
            return 200, {"csrf": new_session(db, env), "user": None}
        if path == "/api/health" and method == "GET":
            db.execute("SELECT week FROM journal_weeks LIMIT 1")
            return 200, {"status": "healthy"}
        if path == "/api/settings" and method == "PUT":
            data = body(env)
            title = field(data, "title", 80, True)
            intro = field(data, "introduction", 500, True)
            db.execute("UPDATE settings SET title=?,introduction=? WHERE id=1", (title,intro))
            audit(db, user, "update settings", 1)
            return 200, {"title":title, "introduction":intro}
        if path == "/api/settings" and method == "GET":
            return 200, dict(db.execute("SELECT title,introduction FROM settings WHERE id=1").fetchone())
        if path == "/api/interns" and method == "GET":
            return 200, directory(db)
        if path == "/api/profile" and method == "GET":
            if not user:
                raise HTTPError(401, "Sign in to view your private profile.")
            return 200, private_profile(db, user)
        if path == "/api/feedback" and method == "POST":
            data = body(env)
            db.execute(
                "INSERT INTO feedback(name,email,contact,category,message,created) VALUES (?,?,?,?,?,?)",
                (
                    field(data, "name", 120, True),
                    email(data),
                    field(data, "contact", 40),
                    field(data, "category", 80, True),
                    field(data, "message", 4000, True),
                    int(time.time()),
                ),
            )
            return 201, {
                "message": "Thank you. Your feedback was sent privately to the Weekbook operator."
            }
        if path.startswith("/api/admin/"):
            if not user or not user["is_admin"]:
                raise HTTPError(403 if user else 401, "Administrator access required.")
            if path.startswith("/api/admin/requests"):
                return review(db,user,path,method)
            return admin_route(db, user, path, method, env)
        match = re.fullmatch(
            r"/api/interns/([1-9][0-9]*)/weeks(?:/(import|export|[1-9][0-9]{0,2}))?",
            path,
        )
        if not match:
            raise HTTPError(404, "Unknown API route.")
        jid = int(match[1])
        action = match[2]
        journal, owner = get_journal(
            db, jid, user, write=method != "GET" or action == "export" or env.get("QUERY_STRING") == "manage=1"
        )
        if action is None and method == "GET":
            return 200, [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM journal_weeks WHERE journal_id=? AND (published=1 OR ?) ORDER BY week DESC",
                    (jid, owner and env.get("QUERY_STRING") == "manage=1"),
                )
            ]
        if action == "import" and method == "POST":
            content = body(env, True)
            entries = read_weeks(content, clean)
            extended = read_extended(content)
            for values in extended.values():
                # Validate all optional columns before writing anything.
                checked = metadata(values)
                for key in values:
                    values[key] = checked[key]
            db.executemany(SAVE_ENTRY, [(jid, *entry) for entry in entries])
            for number, values in extended.items():
                if values:
                    update_week_metadata(db, jid, number, values)
            audit(db, user, "import weeks", f"journal:{jid}; count:{len(entries)}")
            return 200, {"imported": len(entries)}
        if action == "export" and method == "GET":
            book = Workbook()
            sheet = book.active
            sheet.append(
                [
                    "Week",
                    "Title",
                    "Topics",
                    "Practicals",
                    "Theory",
                    "Tools",
                    "Repositories",
                    "Attachments",
                    "Status",
                    "Published",
                ]
            )
            for row in db.execute(
                "SELECT * FROM journal_weeks WHERE journal_id=? ORDER BY week", (jid,)
            ):
                sheet.append(
                    [row[k] for k in ("week", "title", "topics", "labs", *EXTRA)]
                )
                for cell in sheet[sheet.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
            output = io.BytesIO()
            book.save(output)
            audit(db, user, "export weeks", f"journal:{jid}")
            return 200, output.getvalue()
        if action and action.isdecimal() and method in ("PUT", "DELETE"):
            number = int(action)
            if method == "DELETE":
                if not db.execute(
                    "DELETE FROM journal_weeks WHERE journal_id=? AND week=?",
                    (jid, number),
                ).rowcount:
                    raise HTTPError(404, "Week already removed.")
            else:
                data = body(env)
                values = clean(data)
                extra = metadata(data)
                db.execute(SAVE_ENTRY, (jid, number, *values))
                update_week_metadata(db, jid, number, extra)
            audit(db, user, method + " week", f"journal:{jid}; week:{number}")
            return 200, {"saved" if method == "PUT" else "deleted": number}
        raise HTTPError(404, "Unknown API route.")


def admin_intern(row):
    return {
        key: row[key]
        for key in (
            "id",
            "user_id",
            "full_name",
            "picture",
            "designation",
            "department",
            "email",
            "contact",
            "active",
            "journal_id",
            "weeks",
        )
    }


def admin_route(db, user, path, method, env):
    if path == "/api/admin/legacy" and method == "GET":
        row = db.execute(
            "SELECT id FROM journals WHERE legacy=1 AND account_id IS NULL"
        ).fetchone()
        if not row:
            return 200, None
        settings = db.execute("SELECT public_name FROM settings WHERE id=1").fetchone()
        return 200, {
            "journal_id": row["id"],
            "full_name": settings["public_name"],
            "weeks": db.execute(
                "SELECT count(*) FROM journal_weeks WHERE journal_id=?", (row["id"],)
            ).fetchone()[0],
        }
    claim = re.fullmatch(r"/api/admin/interns/([1-9][0-9]*)/assign-legacy", path)
    if claim and method == "POST":
        target = db.execute(
            "SELECT id,user_id FROM accounts WHERE id=? AND is_admin=0",
            (int(claim[1]),),
        ).fetchone()
        if not target:
            raise HTTPError(404, "Intern account not found.")
        if body(env).get("confirm_user_id") != target["user_id"]:
            raise ValueError("Confirm the exact intern user ID.")
        assign_legacy(db, target["user_id"])
        audit(db, user, "link preserved Weekbook", target["id"])
        return 200, {
            "message": "Existing records linked without replacing any progress."
        }
    if path == "/api/admin/interns" and method == "GET":
        return 200, [
            admin_intern(row)
            for row in db.execute(
                "SELECT a.*,j.id AS journal_id,(SELECT count(*) FROM journal_weeks w WHERE w.journal_id=j.id) AS weeks FROM accounts a JOIN journals j ON j.account_id=a.id WHERE a.is_admin=0 ORDER BY a.full_name"
            )
        ]
    if path == "/api/admin/interns" and method == "POST":
        data = body(env)
        jid = create_intern(
            db,
            field(data, "user_id", 80, True),
            field(data, "full_name", 120, True),
            field(data, "password", 128, True),
            field(data, "email", 254),
            field(data, "designation", 120),
            field(data, "department", 120),
            field(data, "picture", 2000),
            field(data, "contact", 40),
        )
        uid = db.execute(
            "SELECT account_id FROM journals WHERE id=?", (jid,)
        ).fetchone()[0]
        audit(db, user, "create intern", uid)
        return 201, {"id": uid, "journal_id": jid, "message": "Intern account created."}
    match = re.fullmatch(r"/api/admin/interns/([1-9][0-9]*)", path)
    if match and method in ("PUT", "DELETE"):
        uid = int(match[1])
        account = db.execute(
            "SELECT * FROM accounts WHERE id=? AND is_admin=0 AND EXISTS (SELECT 1 FROM journals WHERE account_id=accounts.id)", (uid,)
        ).fetchone()
        if not account:
            raise HTTPError(
                404,
                "Intern account not found. Administrator accounts cannot be changed here.",
            )
        data = body(env)
        if method == "DELETE":
            if data.get("confirm_user_id") != account["user_id"]:
                raise ValueError(
                    "Type the exact intern user ID to confirm permanent deletion."
                )
            journal = db.execute(
                "SELECT id FROM journals WHERE account_id=?", (uid,)
            ).fetchone()
            if journal:
                db.execute(
                    "DELETE FROM journal_weeks WHERE journal_id=?", (journal["id"],)
                )
                db.execute("DELETE FROM journals WHERE id=?", (journal["id"],))
            db.execute("DELETE FROM intern_sessions WHERE user_id=?", (uid,))
            db.execute("DELETE FROM accounts WHERE id=?", (uid,))
            audit(db, user, "delete intern and weeks", uid)
            return 200, {"deleted": uid}
        login_id = field(data, "user_id", 80, True)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", login_id):
            raise ValueError(
                "User ID must be 1–80 letters, numbers, dots, underscores or hyphens."
            )
        values = {
            key: field(data, key, limit, key == "full_name")
            for key, limit in [
                ("full_name", 120),
                ("picture", 2000),
                ("designation", 120),
                ("department", 120),
                ("email", 254),
                ("contact", 40),
            ]
        }
        if values["email"]:
            values["email"] = email(values)
            if db.execute("SELECT 1 FROM accounts WHERE email=? COLLATE NOCASE AND id<>?", (values["email"],uid)).fetchone():
                raise HTTPError(409, "Email already registered.")
        links(values["picture"])
        active = data.get("active", True)
        if type(active) not in (bool, int) or active not in (0, 1):
            raise ValueError("Choose a valid account status.")
        password = field(data, "password", 128)
        if password and len(password) < 12:
            raise ValueError("Use a password of at least 12 characters.")
        saved_hash = password_hash(password) if password else account["password_hash"]
        db.execute(
            "UPDATE accounts SET user_id=?,full_name=?,picture=?,designation=?,department=?,email=?,contact=?,active=?,password_hash=? WHERE id=?",
            (
                login_id,
                values["full_name"],
                values["picture"],
                values["designation"],
                values["department"],
                values["email"],
                values["contact"],
                active,
                saved_hash,
                uid,
            ),
        )
        db.execute("DELETE FROM intern_sessions WHERE user_id=?", (uid,))
        audit(
            db,
            user,
            "update intern and reset password" if password else "update intern",
            uid,
        )
        return 200, {
            "updated": uid,
            "message": "Intern updated. Previous sessions have been ended.",
        }
    raise HTTPError(404, "Unknown administration route.")


def provision_admin(db, user_id, name, password):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", user_id):
        raise ValueError("Invalid admin user ID.")
    if not 12 <= len(password) <= 128:
        raise ValueError("Admin password must be 12–128 characters.")
    account = db.execute(
        "SELECT id FROM accounts WHERE user_id=?", (user_id,)
    ).fetchone()
    if account:
        raise ValueError("This user ID already exists. No account was changed.")
    uid = db.execute(
        "INSERT INTO accounts(user_id,full_name,password_hash,is_admin) VALUES (?,?,?,1)",
        (user_id, field({"name": name}, "name", 120, True), password_hash(password)),
    ).lastrowid
    db.execute(
        "INSERT INTO audit(actor,action,target,created) VALUES (NULL,'provision administrator',?,?)",
        (str(uid), int(time.time())),
    )
    return uid


def application(env, start_response):
    try:
        code, data = route(env)
    except HTTPError as exc:
        code, data = exc.code, {"error": exc.message}
    except (ValueError, UnicodeError) as exc:
        code, data = 400, {"error": str(exc)}
    except sqlite3.IntegrityError:
        code, data = (
            409,
            {
                "error": "User ID already exists, or the record conflicts with existing data."
            },
        )
    except sqlite3.Error:
        code, data = (
            503,
            {"error": "Database unavailable. Contact the Weekbook operator."},
        )
    binary = isinstance(data, bytes)
    content = data if binary else json.dumps(data).encode()
    headers = [
        (
            "Content-Type",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            if binary
            else "application/json",
        ),
        ("Content-Length", str(len(content))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "same-origin"),
    ]
    if binary and env.get("_png"):
        headers[0]=("Content-Type","image/png")
    elif binary:
        headers.append(
            ("Content-Disposition", 'attachment; filename="weekbook-export.xlsx"')
        )
    for value in env.get("_cookies", []) if code < 400 else []:
        headers.append(("Set-Cookie", value))
    from http import HTTPStatus

    start_response(f"{code} {HTTPStatus(code).phrase}", headers)
    return [content]


def create_intern(
    db,
    user_id,
    name,
    password,
    email_address="",
    designation="",
    department="",
    picture="",
    contact="",
):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", user_id):
        raise ValueError(
            "User ID must be 1–80 letters, numbers, dots, underscores or hyphens."
        )
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must be 12–128 characters.")
    name = field({"name": name}, "name", 120, True)
    if email_address:
        email_address = email({"email": email_address})
        if db.execute("SELECT 1 FROM accounts WHERE email=? COLLATE NOCASE", (email_address,)).fetchone():
            raise HTTPError(409, "Email already registered.")
    picture = links(field({"picture": picture}, "picture", 2000))
    designation = field({"designation": designation}, "designation", 120)
    department = field({"department": department}, "department", 120)
    contact = field({"contact": contact}, "contact", 40)
    uid = db.execute(
        "INSERT INTO accounts(user_id,full_name,password_hash,email,designation,department,picture,contact) VALUES (?,?,?,?,?,?,?,?)",
        (
            user_id,
            name,
            password_hash(password),
            email_address,
            designation,
            department,
            picture,
            contact,
        ),
    ).lastrowid
    jid = db.execute("INSERT INTO journals(account_id) VALUES (?)", (uid,)).lastrowid
    db.execute(
        "INSERT INTO audit(actor,action,target,created) VALUES (NULL,'provision intern',?,?)",
        (str(uid), int(time.time())),
    )
    return jid


def assign_legacy(db, user_id):
    account = db.execute(
        "SELECT id FROM accounts WHERE user_id=?", (user_id,)
    ).fetchone()
    if not account:
        raise ValueError("Intern account not found.")
    legacy = db.execute(
        "SELECT id FROM journals WHERE legacy=1 AND account_id IS NULL"
    ).fetchone()
    if not legacy:
        raise ValueError("No unassigned legacy Weekbook exists.")
    current = db.execute(
        "SELECT id FROM journals WHERE account_id=?", (account["id"],)
    ).fetchone()
    if db.execute(
        "SELECT 1 FROM journal_weeks WHERE journal_id=? LIMIT 1", (current["id"],)
    ).fetchone():
        raise ValueError(
            "The destination intern already has weeks. No data was changed."
        )
    db.execute("DELETE FROM journals WHERE id=?", (current["id"],))
    db.execute(
        "UPDATE journals SET account_id=? WHERE id=?", (account["id"], legacy["id"])
    )
    db.execute("DELETE FROM intern_sessions WHERE user_id=?", (account["id"],))
    db.execute(
        "INSERT INTO audit(actor,action,target,created) VALUES (NULL,'assign legacy Weekbook',?,?)",
        (str(account["id"]), int(time.time())),
    )


def operator_cli():
    import argparse
    import getpass

    parser = argparse.ArgumentParser(
        description="Private Weekbook administrator and intern setup. Registration requires approval."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin")
    admin.add_argument("--user-id", required=True)
    admin.add_argument("--name", default="Administrator")
    create = sub.add_parser("create-intern")
    create.add_argument("--user-id")
    create.add_argument("--name")
    create.add_argument("--email", default="")
    create.add_argument("--designation", default="Intern")
    create.add_argument("--department", default="")
    create.add_argument("--picture", default="")
    create.add_argument("--contact", default="")
    for command in ("reset-password", "activate", "deactivate", "assign-legacy"):
        sub.add_parser(command).add_argument("--user-id", required=True)
    sub.add_parser("list-interns")
    sub.add_parser("read-feedback")
    sub.add_parser("read-audit")
    args = parser.parse_args()
    initialize()
    with closing(connect()) as db, db:
        if args.command == "create-admin":
            password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass(
                "Administrator password: "
            )
            provision_admin(db, args.user_id, args.name, password)
            print(
                "Administrator created. No existing intern or progress records were changed."
            )
        elif args.command == "create-intern":
            user_id = args.user_id or input("Intern user ID: ")
            name = args.name or input("Intern full name: ")
            password = os.environ.get("INTERN_PASSWORD") or getpass.getpass(
                "Initial password (12+ characters): "
            )
            jid = create_intern(
                db,
                user_id,
                name,
                password,
                args.email,
                args.designation,
                args.department,
                args.picture,
                args.contact,
            )
            print(
                f"Intern created. Weekbook ID: {jid}. Share the user ID and password privately."
            )
        elif args.command == "assign-legacy":
            assign_legacy(db, args.user_id)
            print("Existing Weekbook assigned without replacing any progress.")
        elif args.command == "list-interns":
            for row in db.execute(
                "SELECT user_id,full_name,active FROM accounts ORDER BY full_name"
            ):
                print(json.dumps(dict(row)))
        elif args.command in ("read-feedback", "read-audit"):
            rows = db.execute(
                "SELECT * FROM feedback ORDER BY id DESC"
                if args.command == "read-feedback"
                else "SELECT * FROM audit ORDER BY id DESC"
            )
            for row in rows:
                print(json.dumps(dict(row)))
        else:
            account = db.execute(
                "SELECT id FROM accounts WHERE user_id=?", (args.user_id,)
            ).fetchone()
            if not account:
                raise ValueError("Intern account not found.")
            if args.command == "reset-password":
                password = os.environ.get("INTERN_PASSWORD") or getpass.getpass(
                    "New password (12+ characters): "
                )
                if not 12 <= len(password) <= 128:
                    raise ValueError("Password must be 12–128 characters.")
                db.execute(
                    "UPDATE accounts SET password_hash=? WHERE id=?",
                    (password_hash(password), account["id"]),
                )
            else:
                db.execute(
                    "UPDATE accounts SET active=? WHERE id=?",
                    (args.command == "activate", account["id"]),
                )
            db.execute("DELETE FROM intern_sessions WHERE user_id=?", (account["id"],))
            db.execute(
                "INSERT INTO audit(actor,action,target,created) VALUES (NULL,?,?,?)",
                (args.command, str(account["id"]), int(time.time())),
            )
            print("Account updated; existing sessions revoked.")


if __name__ == "__main__":
    try:
        operator_cli()
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise SystemExit("Setup failed: " + str(exc)) from exc
