"""Runtime configuration. Every secret comes from environment variables (.env in Docker)."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]


def _bool(v: str | None, default: bool = False) -> bool:
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    ENV: str = os.getenv("AQUASMART_ENV", "development")
    DATABASE_URL: str = os.getenv("AQUASMART_DATABASE_URL", f"sqlite:///{BASE_DIR / 'aquasmart.db'}")
    JWT_SECRET: str = os.getenv("AQUASMART_JWT_SECRET") or ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_MINUTES: int = int(os.getenv("AQUASMART_TOKEN_MINUTES", "720"))
    STORAGE_DIR: Path = Path(os.getenv("AQUASMART_STORAGE_DIR", str(BASE_DIR / "storage")))
    CORS_ORIGINS: list[str] = [o for o in os.getenv("AQUASMART_CORS_ORIGINS", "http://localhost:5173").split(",") if o]
    MAX_UPLOAD_MB: int = int(os.getenv("AQUASMART_MAX_UPLOAD_MB", "500"))
    MAX_VIDEO_MB: int = int(os.getenv("AQUASMART_MAX_VIDEO_MB", "1000"))
    MAX_VIDEO_SECONDS: int = int(os.getenv("AQUASMART_MAX_VIDEO_SECONDS", "3600"))
    MAX_FRAMES_PER_VIDEO: int = int(os.getenv("AQUASMART_MAX_FRAMES_PER_VIDEO", "1800"))
    RATE_LIMIT_AUTH_PER_MIN: int = int(os.getenv("AQUASMART_RATE_LIMIT_AUTH_PER_MIN", "30"))
    MAX_IMAGE_MB: int = int(os.getenv("AQUASMART_MAX_IMAGE_MB", "10"))
    MAX_ZIP_UNCOMPRESSED_MB: int = int(os.getenv("AQUASMART_MAX_ZIP_UNCOMPRESSED_MB", "4000"))
    MAX_ZIP_ENTRIES: int = int(os.getenv("AQUASMART_MAX_ZIP_ENTRIES", "200000"))
    # Demo mode: simulated sensor data for tanks flagged is_demo. Always labelled SIMULATED in API + UI.
    DEMO_MODE: bool = _bool(os.getenv("AQUASMART_DEMO_MODE"), True)
    SIM_TICK_SECONDS: int = int(os.getenv("AQUASMART_SIM_TICK_SECONDS", "20"))
    STALE_AFTER_SECONDS: int = int(os.getenv("AQUASMART_STALE_AFTER_SECONDS", "180"))
    DEVICE_OFFLINE_AFTER_SECONDS: int = int(os.getenv("AQUASMART_DEVICE_OFFLINE_AFTER_SECONDS", "300"))
    BACKGROUND_WORKERS: bool = _bool(os.getenv("AQUASMART_BACKGROUND_WORKERS"), True)
    # MQTT
    MQTT_ENABLED: bool = _bool(os.getenv("AQUASMART_MQTT_ENABLED"), False)
    MQTT_HOST: str = os.getenv("AQUASMART_MQTT_HOST", "localhost")
    MQTT_PORT: int = int(os.getenv("AQUASMART_MQTT_PORT", "1883"))
    MQTT_USERNAME: str = os.getenv("AQUASMART_MQTT_USERNAME", "")
    MQTT_PASSWORD: str = os.getenv("AQUASMART_MQTT_PASSWORD", "")
    # Email (optional). Without SMTP the message is written to the log and the in-app notification still works.
    SMTP_HOST: str = os.getenv("AQUASMART_SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("AQUASMART_SMTP_PORT", "587"))
    SMTP_USER: str = os.getenv("AQUASMART_SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("AQUASMART_SMTP_PASSWORD", "")
    SMTP_FROM: str = os.getenv("AQUASMART_SMTP_FROM", "alerts@aquasmart.local")
    FRONTEND_URL: str = os.getenv("AQUASMART_FRONTEND_URL", "http://localhost:5173")
    DATASET_PACKAGE_DIR: Path = Path(os.getenv("AQUASMART_DATASET_PACKAGE", str(BASE_DIR.parent / "data/dataset_package/data")))

    def __init__(self):
        if not self.JWT_SECRET:
            if self.ENV == "production":
                raise RuntimeError("AQUASMART_JWT_SECRET must be set in production")
            # Development: random per process (tokens invalidate on restart). Set it in .env to persist.
            self.JWT_SECRET = secrets.token_urlsafe(48)
        self.STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    @property
    def DATASET_STORAGE_DIR(self) -> Path:
        return self.STORAGE_DIR / "datasets"


settings = Settings()
