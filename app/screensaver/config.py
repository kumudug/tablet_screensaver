"""Settings, read once from environment variables. See .env.example for every option."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError as exc:
        raise SystemExit(f"{name} must be a whole number") from exc


def _bool(name: str, default: bool) -> bool:
    return (_env(name, str(default)) or "").strip().lower() in ("1", "true", "yes", "on")


def _list(name: str, default: str = "") -> tuple[str, ...]:
    raw = _env(name, default) or ""
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def _secret(name: str) -> str | None:
    """A value from NAME, or from the file named by NAME_FILE (Docker secrets)."""
    path = _env(f"{name}_FILE")
    if path:
        return Path(path).read_text(encoding="utf-8").strip()
    return _env(name)


@dataclass(frozen=True)
class Config:
    smb_host: str
    smb_share: str
    smb_user: str
    smb_password: str
    smb_port: int = 445
    smb_path: str = ""
    exclude_dirs: tuple[str, ...] = ()
    extensions: tuple[str, ...] = ("jpg", "jpeg", "png", "heic", "heif", "webp")

    check_interval: int = 600
    rescan_interval: int = 86400
    pass_time_limit: int = 5400
    workers: int = 4
    max_size: int = 1920
    jpeg_quality: int = 85

    photo_seconds: int = 30
    show_date: bool = True
    show_folder: bool = True
    folder_skip: tuple[str, ...] = ()

    port: int = 8080
    data_dir: Path = field(default_factory=lambda: Path("/data"))

    @property
    def photos_dir(self) -> Path:
        return self.data_dir / "photos"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "library.sqlite3"


def load() -> Config:
    missing = [n for n in ("SMB_HOST", "SMB_SHARE", "SMB_USER") if not _env(n)]
    password = _secret("SMB_PASSWORD")
    if not password:
        missing.append("SMB_PASSWORD (or SMB_PASSWORD_FILE)")
    if missing:
        raise SystemExit("Missing settings: " + ", ".join(missing))

    return Config(
        smb_host=_env("SMB_HOST"),
        smb_share=_env("SMB_SHARE"),
        smb_user=_env("SMB_USER"),
        smb_password=password,
        smb_port=_int("SMB_PORT", 445),
        smb_path=(_env("SMB_PATH", "") or "").strip("/\\"),
        exclude_dirs=tuple(d.strip("/\\").lower() for d in _list("EXCLUDE_DIRS")),
        extensions=tuple(e.lower().lstrip(".") for e in _list("EXTENSIONS", "jpg,jpeg,png,heic,heif,webp")),
        check_interval=max(60, _int("CHECK_INTERVAL", 600)),
        rescan_interval=max(3600, _int("RESCAN_INTERVAL", 86400)),
        pass_time_limit=max(0, _int("PASS_TIME_LIMIT", 5400)),
        workers=max(1, _int("WORKERS", 4)),
        max_size=max(320, _int("MAX_SIZE", 1920)),
        jpeg_quality=min(95, max(50, _int("JPEG_QUALITY", 85))),
        photo_seconds=max(5, _int("PHOTO_SECONDS", 30)),
        show_date=_bool("SHOW_DATE", True),
        show_folder=_bool("SHOW_FOLDER", True),
        folder_skip=_list("FOLDER_SKIP"),
        port=_int("PORT", 8080),
        data_dir=Path(_env("DATA_DIR", "/data")),
    )
