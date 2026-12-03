"""ค่าที่แก้จากหน้าต่างสมุดความรู้ (data/settings.json) — ทับค่าใน config.yaml"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config import DATA_DIR

SETTINGS_PATH = DATA_DIR / "settings.json"

# คีย์ที่หน้าต่างแก้ได้
EDITABLE = {
    "ai": ["persona", "bot_name", "qa_fast"],
    "qa": ["channel_ids", "smart_channel_ids", "answer_on_mention", "cooldown_seconds", "detect_mode"],
    "knowledge": ["sync_channel_ids", "web_urls", "web_follow_links", "web_max_pages"],
}


def merge_into(target: dict, override: dict) -> None:
    """รวมแบบแก้ dict เดิม (ไม่สร้างใหม่) เพื่อให้ทุก cog เห็นค่าใหม่ทันที"""
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(target.get(k), dict):
            merge_into(target[k], v)
        else:
            target[k] = v


def load_overrides(path: Path = SETTINGS_PATH) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_overrides(data: dict, path: Path = SETTINGS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def apply_update(cfg: dict, update: dict) -> dict:
    """รับค่าจากหน้าต่าง กรองเฉพาะคีย์ที่อนุญาต บันทึกไฟล์ แล้วอัปเดต cfg ทันที"""
    clean: dict = {}
    for sect, keys in EDITABLE.items():
        for k in keys:
            if sect in update and k in update[sect]:
                v = update[sect][k]
                if k.endswith("channel_ids"):
                    v = [str(x).strip() for x in (v or []) if str(x).strip().isdigit()]
                clean.setdefault(sect, {})[k] = v
    current = load_overrides()
    merge_into(current, clean)
    save_overrides(current)
    merge_into(cfg, clean)
    return clean
