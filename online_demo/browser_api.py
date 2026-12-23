"""Run the existing request handler without listening on a network socket."""

from collections import deque
from email.message import Message
from http.cookies import SimpleCookie
from io import BytesIO
from pathlib import Path
from threading import Lock

from app import Handler, ServiceServer, initialize

DEMO_DB = Path("/demo-data/eldercare.sqlite3")


class DemoSession:
    limit_password_resets = ServiceServer.limit_password_resets

    def __init__(self):
        self.db_path = DEMO_DB
        self.sessions = {}
        self.session_lock = Lock()
        self.reset_attempts = deque()
        self.cookie = ""


initialize(DEMO_DB)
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
    return DemoRequest(method, path, body).response
