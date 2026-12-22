"""Provision and migrate only a loopback development PostgreSQL database."""

from argparse import ArgumentParser
from datetime import UTC, datetime
import os
from pathlib import Path
from secrets import token_urlsafe
import socket
import subprocess

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
import psycopg
from psycopg import sql

from .config import Settings, http_origin
from .db import build_engine

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".hireflow-local"
ENV = ROOT / "backend" / ".env"


def run_postgres(bin_dir, program, *args, env=None):
    binary = bin_dir / f"{program}.exe"
    if not binary.is_file():
        raise SystemExit(f"PostgreSQL utility {program} was not found. Pass -PostgresBin to the launcher.")
    subprocess.run([str(binary), *map(str, args)], check=True, env=env)


def initialize(bin_dir, port, public_url=Settings.public_url):
    data = RUNTIME / "postgres"
    owner_file = ROOT / "credentials" / "postgres-owner.txt"
    database_env = ("DATABASE_URL", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    if ENV.exists() or data.exists() or owner_file.exists() or any(os.getenv(key) for key in database_env):
        raise SystemExit("A database configuration or local data already exists. Start without -Initialize.")

    public_url = http_origin(public_url, "PUBLIC_URL", production=False)
    for program in ("initdb.exe", "pg_ctl.exe"):
        if not (bin_dir / program).is_file():
            raise SystemExit(f"PostgreSQL utility {program} was not found. Pass -PostgresBin to the launcher.")

    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", port))
        except OSError:
            raise SystemExit(
                f"Cannot use local PostgreSQL port {port}. Pass a free -DatabasePort to the launcher."
            ) from None

    RUNTIME.mkdir(exist_ok=True)
    owner_file.parent.mkdir(exist_ok=True)
    owner_secret, app_secret = token_urlsafe(32), token_urlsafe(32)
    with owner_file.open("x", encoding="utf-8") as target:
        target.write(owner_secret + "\n")

    run_postgres(
        bin_dir,
        "initdb",
        "-D",
        data,
        "--username=hireflow_owner",
        "--auth=scram-sha-256",
        "--encoding=UTF8",
        "--locale=C",
        "--pwfile",
        owner_file,
    )

    with (data / "postgresql.conf").open("a", encoding="utf-8") as config:
        config.write(f"\nlisten_addresses = '127.0.0.1'\nport = {port}\n")

    run_postgres(bin_dir, "pg_ctl", "start", "-D", data, "-l", RUNTIME / "postgresql.log", "-w")

    with psycopg.connect(
        host="127.0.0.1",
        port=port,
        dbname="postgres",
        user="hireflow_owner",
        password=owner_secret,
        autocommit=True,
        connect_timeout=5,
    ) as db:
        db.execute(sql.SQL("CREATE ROLE hireflow_app LOGIN PASSWORD {}").format(sql.Literal(app_secret)))
        db.execute("CREATE DATABASE hireflow OWNER hireflow_app")

    example = (ENV.parent / ".env.example").read_text(encoding="utf-8")
    example = example.replace("DB_PORT=5432", f"DB_PORT={port}").replace(
        "DB_PASSWORD=\n", f"DB_PASSWORD={app_secret}\n"
    )
    example = example.replace(f"PUBLIC_URL={Settings.public_url}", f"PUBLIC_URL={public_url}")
    with ENV.open("x", encoding="utf-8") as target:
        target.write(example)


def migrate(bin_dir):
    settings = Settings.from_env()
    url = settings.database_url
    if url is None:
        raise SystemExit("Configure backend/.env from backend/.env.example or run Start-HireFlow.ps1 -Initialize.")

    config = Config(str(ROOT / "database" / "alembic.ini"))
    expected = set(ScriptDirectory.from_config(config).get_heads())
    engine = build_engine(url)
    try:
        with engine.connect() as db:
            current = set(
                MigrationContext.configure(db, opts={"version_table": "hf_schema_version"}).get_current_heads()
            )
    finally:
        engine.dispose()

    if current != expected:
        if settings.production or url.get_backend_name() != "postgresql" or url.host not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            raise SystemExit(
                "The configured database needs migrations. Back it up and run alembic upgrade head explicitly."
            )

        RUNTIME.mkdir(exist_ok=True)
        tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        backup = RUNTIME / f"before-{tag}.dump"
        run_postgres(
            bin_dir,
            "pg_dump",
            "--host",
            url.host,
            "--port",
            url.port or 5432,
            "--username",
            url.username,
            "--dbname",
            url.database,
            "--format=custom",
            "--no-password",
            "--file",
            backup,
            env={**os.environ, "PGPASSWORD": url.password or ""},
        )
        print(f"Database backup saved to {backup}", flush=True)
        command.upgrade(config, "head")

    command.current(config, check_heads=True)
    print(f"Configured browser and invitation URL: {settings.public_url}", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("operation", choices=("initialize", "migrate"))
    parser.add_argument("--postgres-bin", type=Path, required=True)
    parser.add_argument("--database-port", type=int, default=55432)
    parser.add_argument("--public-url", default=Settings.public_url)
    args = parser.parse_args()

    if args.operation == "initialize":
        initialize(args.postgres_bin, args.database_port, args.public_url)
    else:
        migrate(args.postgres_bin)