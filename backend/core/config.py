"""Configuration helpers shared by backend modules."""

from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv


BACKEND_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    database: str
    user: str
    password: str


def load_environment() -> None:
    """Load backend/.env if present, while still allowing real env vars."""
    load_dotenv(BACKEND_ROOT / ".env")
    for parent in BACKEND_ROOT.parents:
        env_path = parent / ".env"
        if env_path.exists():
            load_dotenv(env_path)


def get_database_config() -> DatabaseConfig:
    load_environment()
    return DatabaseConfig(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 3306)),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )


def get_int(name: str, default: int) -> int:
    load_environment()
    return int(os.environ.get(name, default))
