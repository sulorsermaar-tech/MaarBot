"""เพิ่มความรู้: โน้ต, ไฟล์อัปโหลด, ลิงก์เว็บ"""
from __future__ import annotations

import io
import json
import logging
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from .config import DATA_DIR, KNOWLEDGE_DIR
from .web import _Extractor, fetch_site

log = logging.getLogger("maar.sources")

NOTES_DIR = KNOWLEDGE_DIR / "_notes"
FILES_DIR = KNOWLEDGE_DIR / "_files"
WEB_DIR = KNOWLEDGE_DIR / "_web"
LINKS_PATH = DATA_DIR / "links.json"

TEXT_EXT = {".txt", ".md", ".csv", ".json", ".log", ".yaml", ".yml", ".ini"}
SUPPORTED_EXT = TEXT_EXT | {".pdf", ".docx", ".html", ".htm"}


def slug(text: str, maxlen: int = 60) -> str:
    s = re.sub(r"[^\w\-ก-๙]+", "_", text).strip("_")
    return (s or "item")[:maxlen]


def _unique(folder: Path, base: str, ext: str = ".md") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{base}{ext}"
    i = 2
    while p.exists():
        p = folder / f"{base}_{i}{ext}"
        i += 1
    return p


# ---------- โน้ต ----------
def save_note(title: str, text: str, rel: str | None = None) -> str:
    title = (title or "").strip() or text.strip().splitlines()[0][:50]
    body = f"# {title}\n\n{text.strip()}\n"
    if rel and rel.startswith("_notes/"):
        path = KNOWLEDGE_DIR / rel
        if KNOWLEDGE_DIR.resolve() not in path.resolve().parents:
            raise ValueError("path ไม่ถูกต้อง")
    else:
        path = _unique(NOTES_DIR, slug(title))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path.relative_to(KNOWLEDGE_DIR).as_posix()


# ---------- ไฟล์ ----------
def file_to_text(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext in TEXT_EXT:
        for enc in ("utf-8-sig", "utf-16", "cp874", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
    if ext in (".html", ".htm"):
        ex = _Extractor()
        ex.feed(data.decode("utf-8", errors="ignore"))
        return ex.text()
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == ".docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts)
    raise ValueError(f"ยังไม่รองรับไฟล์ {ext} (รองรับ: {', '.join(sorted(SUPPORTED_EXT))})")


def save_file(filename: str, data: bytes) -> tuple[str, int]:
    text = file_to_text(filename, data).strip()
    if not text:
        raise ValueError("อ่านข้อความในไฟล์ไม่ได้ (ไฟล์อาจเป็นรูปภาพหรือ PDF ที่สแกนมา)")
    path = _unique(FILES_DIR, slug(Path(filename).stem))
    path.write_text(f"# {filename}\nแหล่งที่มา: ไฟล์ {filename}\n\n{text}\n", encoding="utf-8")
    return path.relative_to(KNOWLEDGE_DIR).as_posix(), len(text)


# ---------- ลิงก์ ----------
def load_links() -> list[dict]:
    if not LINKS_PATH.exists():
        return []
    try:
        return json.loads(LINKS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_links(links: list[dict]) -> None:
    LINKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    LINKS_PATH.write_text(json.dumps(links, ensure_ascii=False, indent=2), encoding="utf-8")


def _page_slug(url: str) -> str:
    return slug(re.sub(r"^https?://", "", url).rstrip("/"), 80)


def _write_pages(link_id: str, pages: list[dict]) -> list[str]:
    folder = WEB_DIR / link_id
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.md"):
        old.unlink()
    out = []
    for p in pages:
        f = folder / f"{_page_slug(p['url'])}.md"
        f.write_text(f"# {p['title']}\nแหล่งที่มา: {p['url']}\n\n{p['text']}", encoding="utf-8")
        out.append(p["url"])
    return out


def ensure_links_from_config(urls: list[str], follow: bool, max_pages: int) -> None:
    """ครั้งแรก: ย้ายลิงก์จาก config.yaml (web_urls) มาเป็นรายการลิงก์"""
    links = load_links()
    if links or not urls:
        return
    # ล้างไฟล์เว็บแบบเก่า (เวอร์ชันก่อนเก็บไว้ที่ _web/ ตรงๆ)
    if WEB_DIR.is_dir():
        for f in WEB_DIR.glob("*.md"):
            f.unlink()
    links.append({"id": "site", "url": urls[0], "extra_urls": urls[1:], "follow": follow,
                  "max_pages": max_pages, "pages": [], "last_sync": 0, "error": ""})
    save_links(links)


async def refresh_link(link: dict) -> dict:
    urls = [link["url"]] + list(link.get("extra_urls") or [])
    try:
        pages = await fetch_site(urls, bool(link.get("follow")), int(link.get("max_pages") or 1))
    except Exception as e:
        pages, link["error"] = [], str(e)
    if pages:
        link["pages"] = _write_pages(link["id"], pages)
        link["error"] = ""
    elif not link.get("error"):
        link["error"] = "โหลดหน้าเว็บไม่ได้ (เว็บล่ม / ลิงก์ผิด / ต้องล็อกอิน)"
    link["last_sync"] = int(time.time())
    return link


async def add_link(url: str, follow: bool = False, max_pages: int = 20) -> dict:
    url = url.strip()
    if not urlparse(url).scheme:
        url = "https://" + url
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ValueError("ลิงก์ไม่ถูกต้อง")
    links = load_links()
    if any(l["url"].rstrip("/") == url.rstrip("/") for l in links):
        raise ValueError("มีลิงก์นี้อยู่แล้ว กดรีเฟรชแทนได้")
    link = {"id": f"l{int(time.time() * 1000) % 10**10}", "url": url, "extra_urls": [], "follow": follow,
            "max_pages": max_pages if follow else 1, "pages": [], "last_sync": 0, "error": ""}
    await refresh_link(link)
    links.append(link)
    save_links(links)
    return link


async def refresh_all_links() -> list[str]:
    links = load_links()
    pages: list[str] = []
    for l in links:
        await refresh_link(l)
        pages += l.get("pages", [])
    save_links(links)
    return pages


def remove_link(link_id: str) -> bool:
    links = load_links()
    keep = [l for l in links if l["id"] != link_id]
    if len(keep) == len(links):
        return False
    save_links(keep)
    folder = WEB_DIR / link_id
    if folder.is_dir():
        for f in folder.glob("*"):
            f.unlink()
        folder.rmdir()
    return True
