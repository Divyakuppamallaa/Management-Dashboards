import os
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from sqlalchemy.engine import URL, make_url


def http_origin(value: str, variable: str, *, production: bool) -> str:
    value = value.strip()
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
        if (parts.scheme not in {"http", "https"} or not host or parts.username is not None
                or parts.path not in {"", "/"} or any(char in value for char in "?#\\*%")
                or any(char.isspace() or not char.isprintable() for char in value)):
            raise ValueError
        if ":" in host:
            host = f"[{ip_address(host).compressed}]"
        else:
            host = host.encode("idna").decode("ascii")
    except ValueError as exc:
        raise ValueError(f"{variable} must contain HTTP origins with no credentials or path") from exc
    if production and parts.scheme != "https":
        raise ValueError(f"{variable} must use HTTPS in production")
    default_port = 443 if parts.scheme == "https" else 80
    authority = host if port is None or port == default_port else f"{host}:{port}"
    return f"{parts.scheme}://{authority}"


def is_loopback(origin: str) -> bool:
    host = urlsplit(origin).hostname.rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        address = ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


@dataclass(frozen=True)
class Settings:
    database_url: str | URL | None = None
    origins: tuple[str, ...] = ("http://localhost:5174", "http://127.0.0.1:5174")
    public_url: str = "http://localhost:5174"
    production: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    mail_from: str | None = None
    web_root: Path | None = None
    resume_max_bytes: int = 5 * 1024 * 1024
    candidate_mail_worker: bool = False
    automation_worker: bool = True
    s3_bucket: str | None = None
    aws_region: str = "ap-southeast-2"
    exam_recordings_bucket: str | None = None
    exam_recordings_dir: Path | None = None
    exam_recordings_max_bytes: int = 2 * 1024**3
    candidate_match_weights: tuple[int, int, int, int] = (60, 20, 15, 5)

    @classmethod
    def from_env(cls):
        load_dotenv(Path(__file__).with_name(".env"))
        url = os.getenv("DATABASE_URL")
        if not url and all(os.getenv(f"DB_{key}") for key in ("NAME", "USER", "PASSWORD")):
            url = URL.create(
                "postgresql+psycopg",
                username=os.environ["DB_USER"],
                password=os.environ["DB_PASSWORD"],
                host=os.getenv("DB_HOST", "localhost"),
                port=int(os.getenv("DB_PORT", "5432")),
                database=os.environ["DB_NAME"],
            )
        if isinstance(url, str):
            url = make_url(url)
            if url.drivername in {"postgres", "postgresql"}:
                url = url.set(drivername="postgresql+psycopg")
        production = os.getenv("HIREFLOW_ENV") == "production"
        public_url = http_origin(os.getenv("PUBLIC_URL", "" if production else cls.public_url),
                                 "PUBLIC_URL", production=production)
        if production and is_loopback(public_url):
            raise ValueError("PUBLIC_URL must be reachable by users in production")
        local_origins = cls.origins if public_url in cls.origins and not production else ()
        extra_origins = os.getenv("CORS_ORIGINS", ",".join(local_origins))
        origins = tuple(dict.fromkeys((public_url, *(
            http_origin(item, "CORS_ORIGINS", production=production)
            for item in extra_origins.split(",") if item.strip()
        ))))
        if production and (not url or url.get_backend_name() != "postgresql"):
            raise ValueError("Production requires a PostgreSQL DATABASE_URL")
        resume_max_bytes = int(os.getenv("HIREFLOW_RESUME_MAX_BYTES", str(cls.resume_max_bytes)))
        if not 1 <= resume_max_bytes <= 25 * 1024 * 1024:
            raise ValueError("HIREFLOW_RESUME_MAX_BYTES must be between 1 byte and 25 MiB")
        recordings_dir = os.getenv("HIREFLOW_EXAM_RECORDINGS_DIR")
        recordings_bucket = os.getenv("HIREFLOW_EXAM_RECORDINGS_BUCKET")
        web_root = Path(os.environ["HIREFLOW_WEB_ROOT"]).resolve() if os.getenv("HIREFLOW_WEB_ROOT") else None
        recordings_root = Path(recordings_dir).resolve() if recordings_dir else None
        if recordings_root and recordings_bucket:
            raise ValueError("Configure one exam recording storage location")
        if recordings_root and web_root and recordings_root.is_relative_to(web_root):
            raise ValueError("Exam recordings must be outside the public web directory")
        recordings_limit = int(os.getenv("HIREFLOW_EXAM_RECORDINGS_MAX_BYTES", str(cls.exam_recordings_max_bytes)))
        if recordings_limit <= 0:
            raise ValueError("HIREFLOW_EXAM_RECORDINGS_MAX_BYTES must be positive")
        weights = tuple(int(value) for value in os.getenv("HIREFLOW_CANDIDATE_MATCH_WEIGHTS", "60,20,15,5").split(","))
        if len(weights) != 4 or any(weight <= 0 for weight in weights) or sum(weights) != 100:
            raise ValueError("HIREFLOW_CANDIDATE_MATCH_WEIGHTS requires four positive integers totaling 100")
        return cls(
            database_url=url,
            origins=origins,
            public_url=public_url,
            production=production,
            smtp_host=os.getenv("SMTP_HOST"),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER"),
            smtp_password=os.getenv("SMTP_PASSWORD"),
            mail_from=os.getenv("MAIL_FROM"),
            web_root=web_root,
            resume_max_bytes=resume_max_bytes,
            s3_bucket=os.getenv("HIREFLOW_S3_BUCKET"),
            aws_region=os.getenv("AWS_REGION", "ap-southeast-2"),
            exam_recordings_bucket=recordings_bucket or None,
            exam_recordings_dir=recordings_root,
            exam_recordings_max_bytes=recordings_limit,
            candidate_match_weights=weights,
            candidate_mail_worker=os.getenv("HIREFLOW_CANDIDATE_MAIL_WORKER", "true").lower() == "true",
            automation_worker=os.getenv("HIREFLOW_AUTOMATION_WORKER", "true").lower() == "true",
        )
