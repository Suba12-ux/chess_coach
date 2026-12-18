"""Download an official Stockfish Windows build into tools/stockfish/stockfish.exe."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DEST = ROOT / "tools" / "stockfish"
RELEASE_API = "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"


def _pick_asset(assets: list[dict]) -> dict:
    machine = (os.environ.get("PROCESSOR_ARCHITECTURE") or os.environ.get("PROCESSOR_ARCHITEW6432") or "").lower()
    if machine == "arm64":
        preferred = ["windows-arm64"]
    else:
        preferred = ["windows-x86-64-universal", "windows-x86-64"]
    for key in preferred:
        for asset in assets:
            name = asset.get("name", "").lower()
            if key in name and name.endswith(".zip"):
                return asset
    for asset in assets:
        if "windows" in asset.get("name", "").lower() and asset["name"].lower().endswith(".zip"):
            return asset
    raise RuntimeError("В последнем релизе Stockfish не найден архив для Windows")


def _download(url: str, target: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "chess-trainer-installer"})
    with urllib.request.urlopen(req, timeout=60) as response, target.open("wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total:
                print(f"  {done / 1048576:.1f} / {total / 1048576:.1f} MB", end="\r")
    print()


def _test_binary(path: Path) -> bool:
    try:
        import chess.engine
    except ImportError:
        return True
    engine = None
    try:
        engine = chess.engine.SimpleEngine.popen_uci(str(path), timeout=8.0)
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        if engine is not None:
            try:
                engine.quit()
            except Exception:  # noqa: BLE001
                pass


def install(dest: Path = DEFAULT_DEST, force: bool = False) -> Path:
    target = dest / "stockfish.exe"
    if target.exists() and not force:
        print(f"Stockfish уже установлен: {target}")
        return target
    dest.mkdir(parents=True, exist_ok=True)
    print("Получение информации о последнем релизе Stockfish...")
    req = urllib.request.Request(RELEASE_API, headers={"User-Agent": "chess-trainer-installer"})
    with urllib.request.urlopen(req, timeout=30) as response:
        release = json.load(response)
    asset = _pick_asset(release.get("assets", []))
    print(f"Релиз {release.get('tag_name')}: {asset['name']} ({asset['size'] / 1048576:.1f} MB)")
    with tempfile.TemporaryDirectory(prefix="stockfish-install-") as tmp:
        tmp_path = Path(tmp)
        archive = tmp_path / "stockfish.zip"
        _download(asset["browser_download_url"], archive)
        extract_dir = tmp_path / "extracted"
        with zipfile.ZipFile(archive) as zf:
            for member in zf.infolist():
                name = member.filename
                if member.is_dir():
                    continue
                if ".." in Path(name).parts:
                    continue
                zf.extract(member, extract_dir)
        candidates = sorted(extract_dir.rglob("*.exe"))
        if not candidates:
            raise RuntimeError("В архиве Stockfish не найдено .exe")

        def priority(path: Path) -> int:
            name = path.name.lower()
            order = ["x86-64.exe", "sse41-popcnt", "avx2", "bmi2"]
            for index, key in enumerate(order):
                if key in name:
                    return index
            if "avx512" in name:
                return 10
            return 5
        candidates.sort(key=priority)
        chosen = None
        for candidate in candidates:
            print(f"Проверка {candidate.name}...")
            if _test_binary(candidate):
                chosen = candidate
                break
        if chosen is None:
            chosen = candidates[0]
        shutil.copy2(chosen, target)
        print(f"Установлено: {target} ({chosen.name})")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        install(args.dest, args.force)
    except Exception as exc:  # noqa: BLE001
        print(f"Не удалось установить Stockfish: {exc}", file=sys.stderr)
        print(
            "Скачайте архив вручную с https://github.com/official-stockfish/Stockfish/releases и положите "
            "stockfish.exe в tools/stockfish/, либо укажите путь в настройках/STOCKFISH_PATH."
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
