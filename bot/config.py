"""โหลด config.yaml + .env แล้วเติมค่า default ให้ครบ"""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
KNOWLEDGE_DIR = ROOT / "knowledge"
LOG_DIR = ROOT / "logs"

DEFAULTS: dict = {
    "guild_id": 0,
    "staff_role_ids": [],
    "ai": {
        "model": "claude-sonnet-5-5",
        "fast_model": "claude-haiku-5-5",
        "max_tokens": 900,
        "qa_fast": True,
        "bot_name": "Maar AI",
        "persona": "",
    },
    "qa": {
        "channel_ids": [],
        "smart_channel_ids": [],
        "detect_mode": "ai",
        "answer_on_mention": True,
        "cooldown_seconds": 8,
    },
    "knowledge": {
        "sync_channel_ids": [],
        "sync_every_hours": 6,
        "max_chars": 150000,
        "web_urls": [
            "https://maar-island.com/",
            "https://maar-island.com/rules-1.html",
            "https://maar-island.com/rules.html",
        ],
        "web_follow_links": True,
        "web_max_pages": 30,
    },
    "tickets": {
        "category_id": 0,
        "panel_channel_id": 0,
        "transcript_channel_id": 0,
        "max_open_per_user": 1,
        "debounce_seconds": 4,
        "types": [],
    },
    "moderation": {
        "enabled": True,
        "log_channel_id": 0,
        "exempt_channel_ids": [],
        "max_mentions": 5,
        "block_invites": True,
        "blocked_domains": [],
        "spam": {"max_messages": 6, "per_seconds": 8, "timeout_minutes": 5},
        "ai_check": {"enabled": True, "min_length": 12, "channel_ids": []},
    },
    "welcome": {"channel_id": 0, "message": ""},
    "panel": {"port": 8787, "open_browser": True},
    "rcon": {
        "enabled": False,
        "host": "127.0.0.1",
        "port": 8888,
        "status_channel_id": 0,
        "update_seconds": 60,
        "codes": {"announce": 0x10, "server_details": 0x12, "player_list": 0x40},
    },
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    load_dotenv(ROOT / ".env")
    path = ROOT / "config.yaml"
    if not path.exists():
        raise SystemExit("ไม่พบ config.yaml — ก๊อป config.example.yaml เป็น config.yaml แล้วแก้ค่าก่อน")
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    cfg = _merge(DEFAULTS, raw)

    cfg["secrets"] = {
        "discord_token": os.getenv("DISCORD_TOKEN", "").strip(),
        "anthropic_key": os.getenv("ANTHROPIC_API_KEY", "").strip(),
        "rcon_password": os.getenv("RCON_PASSWORD", "").strip(),
    }
    if not cfg["secrets"]["discord_token"]:
        raise SystemExit("ยังไม่ได้ใส่ DISCORD_TOKEN ในไฟล์ .env")
    if not cfg["secrets"]["anthropic_key"]:
        raise SystemExit("ยังไม่ได้ใส่ ANTHROPIC_API_KEY ในไฟล์ .env")
    if not cfg["guild_id"]:
        raise SystemExit("ยังไม่ได้ใส่ guild_id (ID เซิฟ Discord) ใน config.yaml")

    for d in (DATA_DIR, KNOWLEDGE_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)
    return cfg
