"""หน้าต่าง "สมุดความรู้" — เว็บในเครื่อง http://localhost:8787 สำหรับสอนบอทและตั้งค่า"""
from __future__ import annotations

import logging
import time
import webbrowser
from pathlib import Path

import discord
from aiohttp import web
from discord.ext import commands

from .. import sources
from ..brain import to_turns
from ..settings import apply_update

log = logging.getLogger("maar.panel")
PAGE = Path(__file__).resolve().parent.parent / "panel.html"
EDITABLE_KINDS = {"note", "manual"}
DELETABLE_KINDS = {"note", "file", "manual"}


class Panel(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        p = bot.cfg.setdefault("panel", {})
        self.host = "127.0.0.1"
        self.port = int(p.get("port", 8787))
        self.open_browser = bool(p.get("open_browser", True))
        self.runner: web.AppRunner | None = None
        self._opened = False

    # ---------- lifecycle ----------
    async def cog_load(self):
        app = web.Application(client_max_size=25 * 1024 * 1024, middlewares=[self._guard])
        r = app.router
        r.add_get("/", self.page)
        r.add_get("/api/state", self.state)
        r.add_get("/api/source", self.source_get)
        r.add_post("/api/source/toggle", self.source_toggle)
        r.add_post("/api/source/delete", self.source_delete)
        r.add_post("/api/note", self.note_save)
        r.add_post("/api/link", self.link_add)
        r.add_post("/api/link/refresh", self.link_refresh)
        r.add_post("/api/link/delete", self.link_delete)
        r.add_post("/api/upload", self.upload)
        r.add_post("/api/settings", self.settings_save)
        r.add_post("/api/sync", self.sync)
        r.add_post("/api/ask", self.ask)
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        try:
            await web.TCPSite(self.runner, self.host, self.port).start()
            log.info("หน้าต่างสมุดความรู้: http://localhost:%d", self.port)
        except OSError as e:
            log.error("เปิดหน้าต่างที่พอร์ต %d ไม่ได้ (%s) — แก้ panel.port ใน config.yaml", self.port, e)

    async def cog_unload(self):
        if self.runner:
            await self.runner.cleanup()

    @commands.Cog.listener()
    async def on_ready(self):
        if self.open_browser and not self._opened:
            self._opened = True
            try:
                webbrowser.open(f"http://localhost:{self.port}")
            except Exception:
                pass

    # ---------- security: เฉพาะเครื่องนี้ + กันเว็บอื่นยิงคำสั่งมา ----------
    @web.middleware
    async def _guard(self, request: web.Request, handler):
        if request.method == "POST":
            origin = request.headers.get("Origin", "")
            if request.headers.get("X-Maar") != "1" or (
                    origin and not origin.startswith(("http://localhost", "http://127.0.0.1"))):
                return web.json_response({"error": "forbidden"}, status=403)
        try:
            return await handler(request)
        except web.HTTPException:
            raise
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        except Exception as e:
            log.exception("panel error")
            return web.json_response({"error": f"เกิดข้อผิดพลาด: {e}"}, status=500)

    # ---------- helpers ----------
    def _guild(self) -> discord.Guild | None:
        return self.bot.get_guild(int(self.bot.cfg["guild_id"]))

    def _channels(self) -> list[dict]:
        g = self._guild()
        if not g:
            return []
        out = []
        for ch in sorted(g.channels, key=lambda c: (c.category.position if c.category else -1, c.position)):
            if isinstance(ch, (discord.TextChannel, discord.ForumChannel)):
                out.append({"id": str(ch.id), "name": ch.name, "category": ch.category.name if ch.category else "",
                            "forum": isinstance(ch, discord.ForumChannel)})
        return out

    @staticmethod
    def _ids(v) -> list[str]:
        return [str(x) for x in (v or []) if str(x).isdigit() and int(x)]

    # ---------- routes ----------
    async def page(self, request):
        return web.Response(text=PAGE.read_text(encoding="utf-8"), content_type="text/html", charset="utf-8")

    async def state(self, request):
        cfg, kb = self.bot.cfg, self.bot.kb
        src = [{"path": d.path, "kind": d.kind, "title": d.title, "chars": len(d.text), "enabled": d.enabled}
               for d in kb.docs]
        return web.json_response({
            "bot": {"name": str(self.bot.user) if self.bot.user else "-", "ready": self.bot.is_ready(),
                    "guild": self._guild().name if self._guild() else "-"},
            "sources": src,
            "links": sources.load_links(),
            "stats": {"chars": len(kb.text), "max_chars": kb.max_chars, "files": len(kb.files)},
            "settings": {
                "persona": cfg["ai"].get("persona", ""),
                "qa_fast": bool(cfg["ai"].get("qa_fast", True)),
                "detect_mode": cfg["qa"].get("detect_mode", "ai"),
                "smart": self._ids(cfg["qa"].get("smart_channel_ids")),
                "answer_all": self._ids(cfg["qa"].get("channel_ids")),
                "learn": self._ids(cfg["knowledge"].get("sync_channel_ids")),
            },
            "channels": self._channels(),
        })

    async def source_get(self, request):
        d = self.bot.kb.get(request.query.get("path", ""))
        if not d:
            raise ValueError("ไม่พบแหล่งนี้")
        body = d.text
        if d.kind == "note" and body.startswith("# "):
            body = body.split("\n", 1)[1].lstrip("\n") if "\n" in body else ""
        return web.json_response({"path": d.path, "kind": d.kind, "title": d.title, "text": body,
                                  "editable": d.kind in EDITABLE_KINDS, "deletable": d.kind in DELETABLE_KINDS})

    async def source_toggle(self, request):
        j = await request.json()
        self.bot.kb.set_enabled(str(j["path"]), bool(j["enabled"]))
        return web.json_response({"ok": True})

    async def source_delete(self, request):
        j = await request.json()
        d = self.bot.kb.get(str(j["path"]))
        if not d or d.kind not in DELETABLE_KINDS:
            raise ValueError("แหล่งนี้ลบไม่ได้ (ปิดสวิตช์แทนได้)")
        self.bot.kb.delete(d.path)
        return web.json_response({"ok": True})

    async def note_save(self, request):
        j = await request.json()
        text = str(j.get("text", "")).strip()
        if not text:
            raise ValueError("ยังไม่ได้เขียนอะไรเลย")
        path = j.get("path") or None
        d = self.bot.kb.get(path) if path else None
        if d and d.kind == "manual":
            (sources.KNOWLEDGE_DIR / d.path).write_text(text, encoding="utf-8")
            rel = d.path
        else:
            rel = sources.save_note(str(j.get("title", "")), text, path)
        self.bot.kb.reload()
        return web.json_response({"ok": True, "path": rel})

    async def link_add(self, request):
        j = await request.json()
        link = await sources.add_link(str(j.get("url", "")), bool(j.get("follow")), int(j.get("max_pages") or 20))
        self.bot.kb.reload()
        return web.json_response({"ok": True, "link": link})

    async def link_refresh(self, request):
        j = await request.json()
        links = sources.load_links()
        for l in links:
            if l["id"] == j.get("id"):
                await sources.refresh_link(l)
        sources.save_links(links)
        self.bot.kb.reload()
        return web.json_response({"ok": True})

    async def link_delete(self, request):
        j = await request.json()
        sources.remove_link(str(j.get("id")))
        self.bot.kb.reload()
        return web.json_response({"ok": True})

    async def upload(self, request):
        reader = await request.multipart()
        results = []
        while True:
            part = await reader.next()
            if part is None:
                break
            if not part.filename:
                continue
            data = await part.read(decode=False)
            try:
                rel, n = sources.save_file(part.filename, bytes(data))
                results.append({"name": part.filename, "ok": True, "chars": n, "path": rel})
            except Exception as e:
                results.append({"name": part.filename, "ok": False, "error": str(e)})
        self.bot.kb.reload()
        return web.json_response({"results": results})

    async def settings_save(self, request):
        j = await request.json()
        upd: dict = {"ai": {}, "qa": {}, "knowledge": {}}
        if "persona" in j:
            upd["ai"]["persona"] = str(j["persona"])
        if "qa_fast" in j:
            upd["ai"]["qa_fast"] = bool(j["qa_fast"])
        if "detect_mode" in j:
            upd["qa"]["detect_mode"] = "keywords" if j["detect_mode"] == "keywords" else "ai"
        if "smart" in j:
            upd["qa"]["smart_channel_ids"] = j["smart"]
        if "answer_all" in j:
            upd["qa"]["channel_ids"] = j["answer_all"]
        learn_changed = "learn" in j and self._ids(j["learn"]) != self._ids(self.bot.cfg["knowledge"].get("sync_channel_ids"))
        if "learn" in j:
            upd["knowledge"]["sync_channel_ids"] = j["learn"]
        apply_update(self.bot.cfg, upd)
        if learn_changed:
            kcog = self.bot.get_cog("Knowledge")
            if kcog:
                await kcog.sync_channels()
            self.bot.kb.reload()
        return web.json_response({"ok": True})

    async def sync(self, request):
        kcog = self.bot.get_cog("Knowledge")
        rooms, web_pages = await kcog.sync_all() if kcog else ([], [])
        return web.json_response({"ok": True, "rooms": rooms, "pages": len(web_pages)})

    async def ask(self, request):
        j = await request.json()
        q = str(j.get("question", "")).strip()
        if not q:
            raise ValueError("พิมพ์คำถามก่อน")
        t0 = time.monotonic()
        brain = self.bot.brain
        fast = bool(self.bot.cfg["ai"].get("qa_fast", True))
        would_reply = await brain.needs_help("", f"ผู้เล่น: {q}")
        turns = to_turns([("user", f"บทสนทนาล่าสุดในห้อง:\n-\n\nข้อความเป้าหมาย (ตอบอันนี้) จาก ผู้เล่น: {q}")])
        res = await brain.run("qa_smart", turns, public=True, fast=fast)
        answer = res.text
        if not answer or "[SKIP]" in answer:
            res = await brain.run("qa", [{"role": "user", "content": q}], public=True, fast=fast)
            answer, would_reply = res.text, False
        return web.json_response({"answer": answer, "would_reply": would_reply,
                                  "ms": int((time.monotonic() - t0) * 1000)})


async def setup(bot):
    await bot.add_cog(Panel(bot))
