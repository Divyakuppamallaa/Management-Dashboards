"""Run Chromium against the built app and a disposable PostgreSQL database."""

import json
import os
from contextlib import ExitStack, contextmanager
from pathlib import Path
from secrets import token_urlsafe
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread
import time
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from starlette.applications import Starlette
from starlette.routing import Mount
import uvicorn

from backend import contracts, outbound_mail, schema
from backend.auth import new_user
from backend.records import store

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def serve(app, listener):
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started or not thread.is_alive():
                break
            time.sleep(0.1)
        if not server.started:
            raise RuntimeError("The test server did not start")
        yield
    finally:
        server.should_exit = True
        thread.join(timeout=20)


def run(browser_database, web_root, frontend, api, listeners):
    os.environ.update(DATABASE_URL=browser_database, PUBLIC_URL=frontend, CORS_ORIGINS="", HIREFLOW_ENV="development",
                      HIREFLOW_WEB_ROOT=str(web_root) if frontend == api else "",
                      HIREFLOW_S3_BUCKET="", HIREFLOW_EXAM_RECORDINGS_BUCKET="", HIREFLOW_EXAM_RECORDINGS_DIR="",
                      SMTP_HOST="capture.invalid", SMTP_PORT="587", SMTP_USER="",
                      SMTP_PASSWORD="", MAIL_FROM="test@example.com")
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "head")

    from backend.main import HireFlowWeb, app

    secret = token_urlsafe(20)
    with app.state.engine.begin() as connection:
        for key, role, name in (
            ("recruiter", "RECRUITER", "Browser Recruiter"), ("admin", "ADMIN", "Browser Admin"),
            ("super", "SUPER_ADMIN", "Browser Super Admin"), ("manager", "HIRING_MANAGER", "Browser Hiring Manager"),
            ("crm", "CRM_USER", "Browser CRM User"),
        ):
            new_user(connection, name=name, email=f"browser-{key}@example.com", role=role, password=secret)
        store(connection, schema.companies, contracts.Company(name="Browser Careers Company").model_dump(mode="json"))

    with TemporaryDirectory(prefix="hireflow-browser-mail-") as directory:
        mailbox = Path(directory) / "mail.jsonl"
        mailbox.touch()
        lock = Lock()

        class CaptureSMTP:
            def __init__(self, *_args, **_kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def starttls(self, **_kwargs):
                pass

            def login(self, *_args):
                pass

            def send_message(self, message):
                body = message.get_body(preferencelist=("plain",))
                with lock, mailbox.open("a", encoding="utf-8") as output:
                    output.write(json.dumps({"to": str(message["To"]), "subject": str(message["Subject"]),
                                             "body": body.get_content()}) + "\n")

        outbound_mail.SMTP = CaptureSMTP
        with ExitStack() as servers:
            servers.enter_context(serve(app, listeners[-1]))
            if frontend != api:
                web = Starlette(routes=[Mount("/", app=HireFlowWeb(directory=web_root, html=True))])
                servers.enter_context(serve(web, listeners[0]))
            return subprocess.run(["node", str(ROOT / "tests" / "candidate_browser_smoke.cjs")], check=False, env={
                **os.environ, "HIREFLOW_BROWSER_URL": frontend, "HIREFLOW_BROWSER_API_URL": api,
                "HIREFLOW_BROWSER_SECRET": secret, "HIREFLOW_BROWSER_MAILBOX": str(mailbox),
            }).returncode


def main():
    url = make_url(os.environ["HIREFLOW_TEST_DATABASE_URL"])
    if url.get_backend_name() != "postgresql":
        raise SystemExit("Use a disposable PostgreSQL cluster with a role allowed to create test databases.")
    database_name = f"hireflow_browser_{uuid4().hex}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.exec_driver_sql(f'CREATE DATABASE "{database_name}"')
            try:
                web_root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "frontend" / "dist"
                host = os.getenv("HIREFLOW_BROWSER_HOST", "127.0.0.1")
                api_port = os.getenv("HIREFLOW_BROWSER_API_PORT")
                with ExitStack() as stack:
                    web = stack.enter_context(socket.create_server((host, 0)))
                    listeners = [web]
                    frontend = f"http://{host}:{web.getsockname()[1]}"
                    api = frontend
                    if api_port:
                        listeners.append(stack.enter_context(socket.create_server((host, int(api_port)))))
                        api = f"http://{host}:{api_port}"
                    return run(url.set(database=database_name).render_as_string(hide_password=False),
                               web_root, frontend, api, listeners)
            finally:
                connection.exec_driver_sql(f'DROP DATABASE "{database_name}"')
    finally:
        admin.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
