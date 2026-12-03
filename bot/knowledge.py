"""คลังความรู้ของเซิฟ: อ่านไฟล์ .md/.txt ทุกไฟล์ในโฟลเดอร์ knowledge/

โครงสร้าง:
  knowledge/*.md          ไฟล์ที่เขียนเอง
  knowledge/_notes/       โน้ตที่สอนผ่านหน้าต่าง / /teach
  knowledge/_files/       ไฟล์ที่อัปโหลด (แปลงเป็นข้อความแล้ว)
  knowledge/_web/         หน้าเว็บที่ดึงมา
  knowledge/_discord/     ข้อความจากห้อง Discord
ไฟล์ไหนถูกปิดไว้ จะเก็บใน data/kb_disabled.json
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("maar.kb")

KIND_BY_DIR = {"_notes": "note", "_files": "file", "_web": "web", "_discord": "discord"}


@dataclass
class Doc:
    path: str        # path ภายใน knowledge/ เช่น _notes/vip.md
    kind: str        # note | file | web | discord | manual
    title: str
    text: str
    enabled: bool

    @property
    def block(self) -> str:
        return f"<document source=\"{self.path}\">\n{self.text}\n</document>"


def _ngrams(text: str, n: int = 3) -> set[str]:
    t = re.sub(r"\s+", "", text.lower())
    return {t[i:i + n] for i in range(max(0, len(t) - n + 1))}


class KnowledgeBase:
    def __init__(self, folder: Path, max_chars: int = 150000, disabled_path: Path | None = None):
        self.folder = folder
        self.max_chars = max_chars
        self.disabled_path = disabled_path
        self.docs: list[Doc] = []
        self.text = ""

    # ---------- เปิด/ปิดแหล่งความรู้ ----------
    def _disabled(self) -> set[str]:
        if not self.disabled_path or not self.disabled_path.exists():
            return set()
        try:
            return set(json.loads(self.disabled_path.read_text(encoding="utf-8")))
        except Exception:
            return set()

    def set_enabled(self, rel: str, enabled: bool) -> None:
        if not self.disabled_path:
            return
        d = self._disabled()
        (d.discard if enabled else d.add)(rel)
        self.disabled_path.write_text(json.dumps(sorted(d), ensure_ascii=False), encoding="utf-8")
        self.reload()

    @property
    def files(self) -> list[str]:
        return [d.path for d in self.docs if d.enabled]

    # ---------- โหลด ----------
    def reload(self) -> int:
        disabled = self._disabled()
        docs: list[Doc] = []
        for path in sorted(self.folder.rglob("*")):
            if path.suffix.lower() not in (".md", ".txt") or not path.is_file():
                continue
            if path.name.lower().startswith("readme"):
                continue
            try:
                content = path.read_text(encoding="utf-8-sig").strip()
            except UnicodeDecodeError:
                content = path.read_text(encoding="utf-8", errors="ignore").strip()
            if not content:
                continue
            rel = path.relative_to(self.folder).as_posix()
            top = rel.split("/", 1)[0] if "/" in rel else ""
            kind = KIND_BY_DIR.get(top, "manual")
            first = content.splitlines()[0].lstrip("# ").strip()
            docs.append(Doc(rel, kind, first[:120] or path.stem, content, rel not in disabled))
        # โน้ตที่สอนเองสำคัญสุด ให้อยู่บนสุด
        order = {"note": 0, "manual": 1, "discord": 2, "web": 3, "file": 4}
        docs.sort(key=lambda d: (order.get(d.kind, 9), d.path))
        self.docs = docs
        self.text = self._join([d for d in docs if d.enabled]) or "(ยังไม่มีข้อมูลเซิฟ)"
        if len(self.text) > self.max_chars:
            log.warning("ความรู้รวม %d ตัวอักษร เกิน %d — บอทจะเลือกเฉพาะส่วนที่เกี่ยวกับคำถาม",
                        len(self.text), self.max_chars)
        log.info("โหลดความรู้ %d ไฟล์ (%d ตัวอักษร)", len(self.files), len(self.text))
        return len(self.files)

    @staticmethod
    def _join(docs: list[Doc]) -> str:
        return "\n\n".join(d.block for d in docs)

    def text_for(self, query: str = "") -> str:
        """ถ้าความรู้ไม่เกินขนาด ส่งทั้งหมด (ใช้ cache ได้) ถ้าเกิน เลือกเอกสารที่เกี่ยวกับคำถามที่สุด"""
        if len(self.text) <= self.max_chars or not query:
            return self.text[: self.max_chars]
        enabled = [d for d in self.docs if d.enabled]
        q = _ngrams(query)
        picked: list[Doc] = [d for d in enabled if d.kind == "note"]  # โน้ตส่งเสมอ
        rest = [d for d in enabled if d.kind != "note"]
        rest.sort(key=lambda d: len(q & _ngrams(d.text[:20000])) / (1 + len(d.text) ** 0.3), reverse=True)
        total = sum(len(d.block) for d in picked)
        for d in rest:
            if total + len(d.block) > self.max_chars:
                continue
            picked.append(d)
            total += len(d.block)
        return self._join(picked)

    def get(self, rel: str) -> Doc | None:
        return next((d for d in self.docs if d.path == rel), None)

    def delete(self, rel: str) -> bool:
        path = (self.folder / rel).resolve()
        if self.folder.resolve() not in path.parents or not path.is_file():
            return False
        path.unlink()
        self.set_enabled(rel, True)  # ล้างสถานะปิด
        return True
