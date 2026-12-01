"""Weekbook's JSON API. Run with Gunicorn in Docker."""
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from excel_import import MAX_UPLOAD, read_weeks

SAVE_WEEK = """INSERT INTO weeks VALUES (?, ?, ?, ?, 0)
    ON CONFLICT(week) DO UPDATE SET title=excluded.title, topics=excluded.topics,
    labs=excluded.labs, sample=0"""

DB = Path(os.environ.get("DB_PATH", "/data/weeks.sqlite3"))
SAMPLES = [
    (1, "Linux & networking", "DNS\nHTTP and ports\nLinux services", "Served a static page with Nginx\nChecked listening ports with ss"),
    (2, "Containers & Compose", "Docker images\nNamed volumes\nService health checks", "Built a Docker image\nConnected a web service to Redis"),
    (3, "Deploying to the cloud", "EC2 security groups\nReverse proxy routing", "Deployed two apps on EC2\nChecked a backend with curl"),
]

def connect():
    db = sqlite3.connect(DB, timeout=5)
    db.row_factory = sqlite3.Row
    return db

def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='weeks'").fetchone()
        db.execute("CREATE TABLE IF NOT EXISTS weeks (week INTEGER PRIMARY KEY, title TEXT, topics TEXT, labs TEXT, sample INTEGER)")
        if not existing:
            db.executemany("INSERT OR IGNORE INTO weeks VALUES (?, ?, ?, ?, 1)", SAMPLES)

def clean(payload):
    if not isinstance(payload, dict):
        raise ValueError("Send a JSON object.")
    values = []
    for key, limit in (("title", 80), ("topics", 4000), ("labs", 4000)):
        value = payload.get(key)
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(f"Check {key} (up to {limit} characters).")
        values.append("\n".join(s.strip() for s in value.splitlines() if s.strip()))
    if not values[0] or not any(values[1:]):
        raise ValueError("Add a title and at least one topic or practical.")
    return values

def route(env):
    path, method = env["PATH_INFO"], env["REQUEST_METHOD"]
    with closing(connect()) as db, db:
        if path == "/api/health" and method == "GET":
            db.execute("SELECT week FROM weeks LIMIT 1").fetchone()
            return "200 OK", {"status": "healthy"}
        if path == "/api/weeks" and method == "GET":
            return "200 OK", [dict(row) for row in db.execute("SELECT * FROM weeks ORDER BY week DESC")]
        if path == "/api/weeks/import" and method == "POST":
            size = int(env.get("CONTENT_LENGTH") or 0)
            if not 0 < size <= MAX_UPLOAD:
                raise ValueError("Choose a workbook up to 1 MiB.")
            entries = read_weeks(env["wsgi.input"].read(size), clean)
            db.executemany(SAVE_WEEK, entries)
            return "200 OK", {"imported": len(entries)}
        match = re.fullmatch(r"/api/weeks/([1-9][0-9]{0,2})", path)
        if match and method == "DELETE":
            removed = db.execute("DELETE FROM weeks WHERE week=?", (int(match[1]),))
            if not removed.rowcount:
                return "404 Not Found", {"error": "Week already removed."}
            return "200 OK", {"deleted": int(match[1])}
        if match and method == "PUT":
            if env.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
                return "415 Unsupported Media Type", {"error": "Use application/json."}
            size = int(env.get("CONTENT_LENGTH") or 0)
            if not 0 < size <= 65536:
                raise ValueError("Send a JSON body under 64 KiB.")
            values = clean(json.loads(env["wsgi.input"].read(size)))
            db.execute(SAVE_WEEK, (int(match[1]), *values))
            return "200 OK", {"saved": int(match[1])}
        return "404 Not Found", {"error": "Unknown API route."}

def application(env, start_response):
    try:
        status, data = route(env)
    except ValueError as exc:
        status, data = "400 Bad Request", {"error": str(exc)}
    except sqlite3.Error as exc:
        print(f"Database error: {exc}", flush=True)
        status, data = "503 Service Unavailable", {"error": "Database unavailable. Check API logs."}
    body = json.dumps(data).encode()
    start_response(status, [("Content-Type", "application/json"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store")])
    return [body]
