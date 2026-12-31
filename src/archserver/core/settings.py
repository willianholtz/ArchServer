from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


APP_NAME = "archserver"
DEFAULT_EXPORT_DIR = str(Path.home() / "Documents")


@dataclass
class AppSettings:
    start_maximized: bool = False
    theme: str = "system"  # system|light|dark
    confirm_admin_actions: bool = True
    export_dir: str = DEFAULT_EXPORT_DIR
    language: str = "pt-BR"


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".config" / APP_NAME


def config_path() -> Path:
    return config_dir() / "config.json"


def defaults() -> AppSettings:
    return AppSettings()


def _sanitize(data: dict) -> dict:
    d = asdict(defaults())
    if not isinstance(data, dict):
        return d
    if isinstance(data.get("start_maximized"), bool):
        d["start_maximized"] = data["start_maximized"]
    if data.get("theme") in {"system", "light", "dark"}:
        d["theme"] = data["theme"]
    if isinstance(data.get("confirm_admin_actions"), bool):
        d["confirm_admin_actions"] = data["confirm_admin_actions"]
    if isinstance(data.get("export_dir"), str) and data["export_dir"].strip():
        d["export_dir"] = data["export_dir"].strip()
    if isinstance(data.get("language"), str) and data["language"].strip():
        d["language"] = data["language"].strip()
    return d


def load_settings(path: Path | None = None) -> AppSettings:
    p = path or config_path()
    try:
        if not p.exists():
            return defaults()
        raw = json.loads(p.read_text(encoding="utf-8"))
        data = _sanitize(raw)
        return AppSettings(**data)
    except Exception:
        # Invalid config must not prevent startup
        return defaults()


def save_settings(settings: AppSettings, path: Path | None = None) -> Path:
    p = path or config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return p
