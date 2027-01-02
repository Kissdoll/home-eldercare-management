"""Run the existing request handler without listening on a network socket."""

from collections import deque
from email.message import Message
from http.cookies import SimpleCookie
from io import BytesIO
import json
from pathlib import Path
import secrets
from threading import Lock
import time

from backend.app import Handler, ServiceServer, TOKEN_LIFETIME, database, initialize
from scripts.seed_complaint_examples import import_examples

DEMO_DB = Path("/demo-data/eldercare.sqlite3")
DEMO_USERS = {"elder": ("elder",), "family": ("family", "resident"), "admin": ("admin",), "worker": ("worker",)}


class DemoSession:
    limit_password_resets = ServiceServer.limit_password_resets
    limit_visit_verification = ServiceServer.limit_visit_verification

    def __init__(self):
        self.db_path = DEMO_DB
        self.sessions = {}
        self.session_lock = Lock()
        self.reset_attempts = deque()
        self.verify_attempts = deque()
        self.cookie = ""

    def save_login(self):
        token = self.cookie.removeprefix("elder_session=")
        current = self.sessions.get(token)
        if not current:
            return ""
        user_id, deadline, salt = current
        # Monotonic clocks start over when the worker restarts.
        expires = time.time() + deadline - time.monotonic()
        return json.dumps([user_id, expires, salt])

    def activate(self, user_id, salt, remaining):
        self.sessions.clear()
        self.cookie = ""
        if remaining > 0:
            token = secrets.token_urlsafe(32)
            self.sessions[token] = (user_id, time.monotonic() + remaining, salt)
            self.cookie = f"elder_session={token}"

    def restore_login(self, saved):
        if saved:
            user_id, expires, salt = json.loads(saved)
            self.activate(user_id, salt, min(TOKEN_LIFETIME, expires - time.time()))

    def select_role(self, role):
        if role not in DEMO_USERS:
            raise ValueError("Unknown demo role")
        with database(self.db_path) as db:
            row = next((r for name in DEMO_USERS[role] if (r := db.execute("SELECT id, salt FROM users WHERE username=? AND role=?", (name, role)).fetchone())), None)
        if row is None:
            with database(self.db_path) as db:
                row = db.execute("SELECT id,salt FROM users WHERE role=? ORDER BY id LIMIT 1", (role,)).fetchone()
        if row is None:
            raise ValueError("Demo account unavailable")
        self.activate(row["id"], row["salt"], TOKEN_LIFETIME)


def initialize_demo(path):
    # Only seed newly created browser demos; never overwrite a saved tab snapshot.
    new = not path.exists()
    initialize(path)
    if new:
        with database(path) as db:
            import_examples(db, apply=True)
            db.execute("""INSERT OR IGNORE INTO service_feedback(order_id,rating,comment,created_at)
                VALUES(4,5,'上门前先来电确认，检查后讲解得很清楚。','2026-12-10T06:00:00Z')""")
            example = db.execute("""INSERT INTO elders(name,address,zone)
                VALUES('林阿姨','示例小区 3 栋','长青片区')""").lastrowid
            db.execute("""INSERT INTO elder_profiles(elder_id,full_name,phone)
                VALUES(?,'林春华','000-0000-0000')""",(example,))
            db.execute("""INSERT INTO care_preferences(elder_id,living_alone,enrolled)
                VALUES(?,1,date('now','-60 days'))""",(example,))


initialize_demo(DEMO_DB)
session = DemoSession()


class DemoRequest(Handler):
    def __init__(self, method, path, body):
        self.server = session
        self.path = path
        self.headers = Message()
        self.headers["Cookie"] = session.cookie
        self.headers["Content-Type"] = "application/json"
        body_bytes = body.encode("utf-8")
        self.headers["Content-Length"] = str(len(body_bytes))
        self.rfile = BytesIO(body_bytes)
        self.response = None
        self.route(method)

    def send_payload(self, status, payload, content_type, cookie=None):
        if cookie is not None:
            parsed = SimpleCookie(cookie)
            session.cookie = f"elder_session={parsed['elder_session'].value}"
        self.response = (status, content_type, payload)


def request(method, path, body):
    global session
    if method == "POST" and path in ("/api/demo/role", "/api/demo/reset"):
        role = json.loads(body).get("role")
        if path == "/api/demo/reset":
            fresh = DEMO_DB.with_suffix(".new")
            fresh.unlink(missing_ok=True)
            initialize_demo(fresh)
            fresh.replace(DEMO_DB)
            session = DemoSession()
        if role is not None:
            session.select_role(role)
        return (*DemoRequest("GET", "/api/session", "").response, False)
    req = DemoRequest(method, path, body)
    return (*req.response, getattr(req, "expired_visits", False))
