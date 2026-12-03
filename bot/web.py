"""ดึงเนื้อหาจากเว็บ (เช่น maar-island.com) มาเป็นความรู้ของบอท"""
from __future__ import annotations

import logging
import re
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse

import aiohttp

log = logging.getLogger("maar.web")

SKIP_TAGS = {"script", "style", "noscript", "svg", "head", "template", "iframe"}
BLOCK_TAGS = {"p", "div", "section", "article", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6",
              "header", "footer", "table", "ul", "ol", "summary", "details", "td", "th"}
PAGE_EXT = ("", ".html", ".htm", ".php")


class _Extractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.links: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)
        if tag in BLOCK_TAGS:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.parts.append("## " if tag != "h1" else "# ")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in BLOCK_TAGS:
            self.parts.append("\n")
        elif tag in ("a", "span", "button", "img"):
            self.parts.append(" ")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._skip:
            return
        self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in raw.splitlines()]
        out: list[str] = []
        for ln in lines:
            if ln or (out and out[-1]):
                out.append(ln)
        return "\n".join(out).strip()


def _key(url: str) -> str:
    u = urldefrag(url)[0]
    u = re.sub(r"/index\.html?$", "/", u)
    return u.rstrip("/")


def _is_page(url: str, host: str) -> bool:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or p.netloc != host:
        return False
    path = p.path.lower()
    return any(path.endswith(e) for e in PAGE_EXT[1:]) or "." not in path.rsplit("/", 1)[-1]


async def fetch_site(start_urls: list[str], follow_links: bool = True, max_pages: int = 30) -> list[dict]:
    """คืน [{url, title, text}] — ถ้า follow_links จะไล่ลิงก์ภายในโดเมนเดียวกันด้วย"""
    queue = [urldefrag(u)[0] for u in start_urls]
    seen: set[str] = set()
    pages: list[dict] = []
    timeout = aiohttp.ClientTimeout(total=20)
    headers = {"User-Agent": "MaarAIAdmin/1.0 (+discord bot knowledge sync)"}
    async with aiohttp.ClientSession(timeout=timeout, headers=headers, trust_env=True) as s:
        while queue and len(pages) < max_pages:
            url = queue.pop(0)
            key = _key(url)
            if key in seen:
                continue
            seen.add(key)
            try:
                async with s.get(url) as r:
                    if r.status != 200 or "html" not in r.headers.get("Content-Type", "html"):
                        log.warning("ข้ามหน้า %s (HTTP %s)", url, r.status)
                        continue
                    html = await r.text(errors="ignore")
                    final = str(r.url)
            except Exception as e:
                log.warning("โหลดหน้า %s ไม่ได้: %s", url, e)
                continue
            ex = _Extractor()
            ex.feed(html)
            text = ex.text()
            seen.add(_key(final))
            if text:
                pages.append({"url": final, "title": ex.title.strip() or final, "text": text})
            if follow_links:
                host = urlparse(final).netloc
                for href in ex.links:
                    nxt = urldefrag(urljoin(final, href))[0]
                    if _is_page(nxt, host) and _key(nxt) not in seen:
                        queue.append(nxt)
    return pages
