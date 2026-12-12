"""Operational configuration. Business settings and identities live in PostgreSQL."""
from dataclasses import dataclass, field
import os
from pathlib import Path
from urllib.parse import quote, urlparse

ROOT = Path(__file__).resolve().parent.parent

def load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))

load_dotenv()

def flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"true", "1", "yes"}

@dataclass(frozen=True)
class Settings:
    environment: str = field(default_factory=lambda: os.getenv("APP_ENV", "production"))
    testing: bool = field(default_factory=lambda: flag("TESTING"))
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "") or (
        f"postgresql+psycopg://{quote(os.getenv('POSTGRES_USER', 'atlas_app'))}:"
        f"{quote(os.getenv('POSTGRES_PASSWORD', ''))}@{os.getenv('POSTGRES_HOST', 'db')}:"
        f"{os.getenv('POSTGRES_PORT', '5432')}/{os.getenv('POSTGRES_DB', 'talent_atlas')}"))
    secret_key: str = field(default_factory=lambda: os.getenv("SECRET_KEY", ""))
    encryption_key: str = field(default_factory=lambda: os.getenv("ENCRYPTION_KEY", ""))
    base_url: str = field(default_factory=lambda: os.getenv("BASE_URL", "http://localhost:8080").rstrip("/"))
    allowed_hosts: tuple = field(default_factory=lambda: tuple(x.strip() for x in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if x.strip()))
    ollama_url: str = field(default_factory=lambda: os.getenv("OLLAMA_URL", "http://ollama:11434").rstrip("/"))
    root_path: str = field(default_factory=lambda: os.getenv("ROOT_PATH", "").rstrip("/"))
    evaluation: bool = field(default_factory=lambda: flag("EVALUATION_MODE"))
    cookie_name: str = "atlas_session"
    session_hours: int = 12
    idle_minutes: int = 45
    upload_limit: int = 10 * 1024 * 1024
    import_limit: int = 50 * 1024 * 1024
    scan_required: bool = field(default_factory=lambda: flag("MALWARE_SCAN_REQUIRED", True))
    clamav_host: str = field(default_factory=lambda: os.getenv("CLAMAV_HOST", "clamav"))
    clamav_port: int = field(default_factory=lambda: int(os.getenv("CLAMAV_PORT", "3310")))
    metrics_token: str = field(default_factory=lambda: os.getenv("METRICS_TOKEN", ""))
    require_admin_mfa: bool = field(default_factory=lambda: flag("REQUIRE_ADMIN_MFA", True))
    @property
    def production(self) -> bool:
        return self.environment == "production"
    @property
    def secure_cookies(self) -> bool:
        return self.production or self.base_url.startswith("https://")
    def validate(self) -> None:
        if not self.database_url.startswith(("postgresql", "mysql+pymysql")) and not self.testing:
            raise RuntimeError("MySQL or PostgreSQL is required. SQLite is supported only by isolated automated tests.")
        if len(self.secret_key) < 40:
            raise RuntimeError("Set a random SECRET_KEY of at least 40 characters using scripts/configure.py.")
        from cryptography.fernet import Fernet
        Fernet(self.encryption_key.encode())
        if self.production and not self.base_url.startswith("https://"):
            raise RuntimeError("Production requires an HTTPS BASE_URL.")
        if self.production and "*" in self.allowed_hosts:
            raise RuntimeError("Use explicit ALLOWED_HOSTS in production.")
        u = urlparse(self.ollama_url)
        if u.scheme not in {"http", "https"} or u.username or u.password or not u.hostname:
            raise RuntimeError("OLLAMA_URL must be an administrator-configured HTTP(S) endpoint.")

settings = Settings()
