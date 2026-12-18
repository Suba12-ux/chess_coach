"""Application configuration and runtime path discovery."""

import os
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = Path(__file__).resolve().parent
APP_DATA_DIR = APP_DIR / "data"
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
TOOLS_DIR = BASE_DIR / "tools" / "stockfish"

try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except Exception:  # noqa: BLE001 - dotenv is optional at import time
    pass


def get_data_dir() -> Path:
    return Path(os.getenv("CHESS_DATA_DIR", str(BASE_DIR / "data")))


def get_db_path() -> Path:
    configured = os.getenv("CHESS_DB_PATH")
    if configured:
        return Path(configured)
    return get_data_dir() / "chess.db"


def find_stockfish(extra_path: str | None = None) -> str | None:
    """Find a Stockfish binary in explicit paths, env or PATH."""
    candidates: list[Path] = []
    for value in (extra_path, os.getenv("STOCKFISH_PATH")):
        if value:
            candidates.append(Path(value))
    names = ["stockfish.exe", "stockfish"] if os.name == "nt" else ["stockfish"]
    candidates.extend(TOOLS_DIR / name for name in names)
    for name in names:
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file():
                return str(candidate.resolve())
        except OSError:
            continue
    return None


def ensure_data_dir() -> None:
    get_data_dir().mkdir(parents=True, exist_ok=True)
