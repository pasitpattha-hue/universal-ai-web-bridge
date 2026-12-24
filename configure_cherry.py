"""Stdlib-only configurator to register Universal Free AI Web Bridge in Cherry Studio.

Works with any Python 3.9+ installation (zero third-party packages required).

Usage:
    python configure_cherry.py
    python configure_cherry.py --db "C:\\path\\to\\cherrystudio.sqlite" --base-url "http://127.0.0.1:8000/v1"
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROVIDER_ID = "universal-ai-web-bridge"
PROVIDER_NAME = "Universal Free AI Web Bridge"
API_KEY_ID = "uawb-local-key"

GROUP_DISPLAY = {
    "thai_multi": "Thai / Multi-Model",
    "chinese": "Chinese AI",
    "global": "Global AI",
}

BASE62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def default_cherry_db() -> Path:
    appdata = os.getenv("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "CherryStudio" / "Data" / "cherrystudio.sqlite"


def _is_cherry_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        proc = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return "cherry" in (proc.stdout or "").lower()
    except Exception:
        return False


def _order_key_for_index(idx: int) -> str:
    if idx < len(BASE62):
        return f"a{BASE62[idx]}"
    hi, lo = divmod(idx, len(BASE62))
    return f"b{BASE62[hi % len(BASE62)]}{BASE62[lo]}"


def _next_provider_order_key(existing_keys: list[str]) -> str:
    if not existing_keys:
        return "a0"
    highest = max(existing_keys)
    if highest and highest[-1] in BASE62:
        pos = BASE62.index(highest[-1])
        if pos + 1 < len(BASE62):
            return highest[:-1] + BASE62[pos + 1]
    return highest + "0"


def configure_cherry_db(
    db_path: Path,
    providers_path: Path,
    *,
    base_url: str = "http://127.0.0.1:8000/v1",
    api_key: str = "local",
    backup: bool = True,
) -> dict[str, object]:
    if not db_path.is_file():
        raise FileNotFoundError(f"Cherry Studio database not found: {db_path}")

    raw = json.loads(providers_path.read_text(encoding="utf-8"))
    raw_providers: dict[str, dict] = raw.get("providers", {})
    fallback_order: list[str] = list(raw.get("fallback_order", []))

    enabled: list[tuple[str, dict]] = [
        (pid, p) for pid, p in raw_providers.items() if p.get("enabled", True)
    ]
    fallback_ids = [pid for pid in fallback_order if pid in raw_providers and raw_providers[pid].get("enabled", True)]

    backup_path: Path | None = None
    if backup:
        stable_backup = db_path.with_name(f"{db_path.name}.pre-bridge.bak")
        if not stable_backup.exists():
            shutil.copy2(db_path, stable_backup)
            backup_path = stable_backup
        else:
            ts = time.strftime("%Y%m%d-%H%M%S")
            backup_path = db_path.with_name(f"{db_path.name}.{ts}.bak")
            shutil.copy2(db_path, backup_path)

    now_ms = int(time.time() * 1000)
    endpoint_configs = json.dumps(
        {"openai-chat-completions": {"baseUrl": base_url.rstrip("/")}},
        ensure_ascii=False,
    )
    api_keys_json = json.dumps(
        [{"id": API_KEY_ID, "key": api_key or "local", "label": "Local Bridge", "isEnabled": True}],
        ensure_ascii=False,
    )

    models_to_upsert: list[tuple[str, str, str, str]] = [
        (
            "auto",
            f"Auto Fallback ({len(enabled)} Free AI)",
            "Auto",
            f"Auto fallback: {' -> '.join(fallback_ids)}",
        )
    ]
    for pid, p in enabled:
        display = p.get("display_name", pid)
        group = GROUP_DISPLAY.get(p.get("group", "other"), p.get("group", "Other"))
        models_to_upsert.append((pid, display, group, f"{display} ({p.get('url', '')})"))

    con = sqlite3.connect(str(db_path))
    try:
        con.execute("PRAGMA foreign_keys = ON")
        with con:
            existing = con.execute(
                "SELECT order_key FROM user_provider WHERE provider_id = ?",
                (PROVIDER_ID,),
            ).fetchone()
            if existing:
                order_key = existing[0]
                con.execute(
                    """
                    UPDATE user_provider
                    SET preset_provider_id = NULL, name = ?, endpoint_configs = ?,
                        default_chat_endpoint = ?, api_keys = ?, is_enabled = 1, updated_at = ?
                    WHERE provider_id = ?
                    """,
                    (PROVIDER_NAME, endpoint_configs, "openai-chat-completions", api_keys_json, now_ms, PROVIDER_ID),
                )
            else:
                all_keys = [r[0] for r in con.execute("SELECT order_key FROM user_provider").fetchall() if r[0]]
                order_key = _next_provider_order_key(all_keys)
                con.execute(
                    """
                    INSERT INTO user_provider (
                        provider_id, preset_provider_id, name, logo_key,
                        endpoint_configs, default_chat_endpoint, api_keys,
                        auth_config, provider_settings, is_enabled,
                        order_key, created_at, updated_at
                    ) VALUES (?, NULL, ?, NULL, ?, ?, ?, NULL, NULL, 1, ?, ?, ?)
                    """,
                    (PROVIDER_ID, PROVIDER_NAME, endpoint_configs, "openai-chat-completions", api_keys_json, order_key, now_ms, now_ms),
                )

            keep_ids: set[str] = set()
            for idx, (model_id, display_name, group_name, description) in enumerate(models_to_upsert):
                row_id = f"{PROVIDER_ID}::{model_id}"
                keep_ids.add(row_id)
                model_order = _order_key_for_index(idx)
                exists_model = con.execute("SELECT 1 FROM user_model WHERE id = ?", (row_id,)).fetchone()
                if exists_model:
                    con.execute(
                        """
                        UPDATE user_model
                        SET model_id = ?, preset_model_id = NULL, name = ?, description = ?,
                            `group` = ?, capabilities = '[]', input_modalities = '["text"]',
                            output_modalities = '["text"]', endpoint_types = NULL,
                            supports_streaming = 1, is_enabled = 1, is_hidden = 0,
                            is_deprecated = 0, order_key = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (model_id, display_name, description, group_name, model_order, now_ms, row_id),
                    )
                else:
                    con.execute(
                        """
                        INSERT INTO user_model (
                            id, provider_id, model_id, preset_model_id,
                            name, description, `group`, capabilities,
                            input_modalities, output_modalities, endpoint_types,
                            supports_streaming, is_enabled, is_hidden, is_deprecated,
                            order_key, created_at, updated_at
                        ) VALUES (?, ?, ?, NULL, ?, ?, ?, '[]', '["text"]', '["text"]', NULL, 1, 1, 0, 0, ?, ?, ?)
                        """,
                        (row_id, PROVIDER_ID, model_id, display_name, description, group_name, model_order, now_ms, now_ms),
                    )

            for (old_id,) in con.execute("SELECT id FROM user_model WHERE provider_id = ?", (PROVIDER_ID,)).fetchall():
                if old_id not in keep_ids:
                    con.execute("UPDATE user_model SET is_enabled = 0, updated_at = ? WHERE id = ?", (now_ms, old_id))

        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()

    if integrity != "ok":
        raise RuntimeError(f"SQLite integrity check failed: {integrity}")

    return {
        "db_path": str(db_path),
        "backup_path": str(backup_path) if backup_path else None,
        "provider_id": PROVIDER_ID,
        "base_url": base_url.rstrip("/"),
        "model_count": len(models_to_upsert),
        "order_key": order_key,
        "integrity": integrity,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Configure Cherry Studio to use Universal Free AI Web Bridge")
    parser.add_argument("--db", type=Path, default=default_cherry_db(), help="Path to cherrystudio.sqlite")
    parser.add_argument("--base-url", default=None, help="Override bridge base URL")
    parser.add_argument("--api-key", default=None, help="Override API key")
    parser.add_argument("--no-backup", action="store_true", help="Skip SQLite backup creation")
    args = parser.parse_args(argv)

    if _is_cherry_running():
        print("[ERROR] Cherry Studio is currently running. Please close it completely before running this script.", file=sys.stderr)
        return 1

    env_vals = _load_env_file(BASE_DIR / ".env")
    host = env_vals.get("HOST") or "127.0.0.1"
    port = env_vals.get("PORT") or "8000"
    providers_file = Path(env_vals.get("PROVIDERS_FILE") or "providers.json")
    providers_path = providers_file if providers_file.is_absolute() else (BASE_DIR / providers_file)
    base_url = args.base_url or f"http://{host}:{port}/v1"
    api_key = args.api_key or env_vals.get("API_KEY") or "local"

    result = configure_cherry_db(
        args.db,
        providers_path,
        base_url=base_url,
        api_key=api_key,
        backup=not args.no_backup,
    )
    print("Cherry Studio configured successfully!")
    print(f"  Database   : {result['db_path']}")
    print(f"  Backup     : {result['backup_path']}")
    print(f"  Provider   : {PROVIDER_NAME} ({result['provider_id']})")
    print(f"  Base URL   : {result['base_url']}")
    print(f"  Models     : {result['model_count']} enabled")
    print(f"  Integrity  : {result['integrity']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
