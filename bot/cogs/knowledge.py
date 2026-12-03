"""ซิงก์ความรู้จากห้อง Discord + เว็บ และคำสั่งสอนบอทใน Discord"""
from __future__ import annotations

import logging
import re

import discord
from discord import app_commands
from discord.ext import commands, tasks

from .. import sources
from ..config import KNOWLEDGE_DIR
from ..util import message_text

log = logging.getLogger("maar.kb")
SYNC_DIR = KNOWLEDGE_DIR / "_discord"


def _safe(name: str) -> str:
    return re.sub(r"[^\w\-ก-๙]+", "_", name).strip("_") or "channel"


class TeachModal(discord.ui.Modal, title="สอนบอท 🦖"):
    topic = discord.ui.TextInput(label="หัวข้อ", max_length=80, placeholder="เช่น วิธีดมกลิ่นหาอาหาร")
    body = discord.ui.TextInput(label="สิ่งที่อยากให้บอทรู้ / วิธีตอบ", style=discord.TextStyle.paragraph,
                                max_length=4000)

    def __init__(self, cog: "Knowledge"):
        super().__init__()
        self.cog = cog

    async def on_submit(self, inter: discord.Interaction):
        rel = sources.save_note(self.topic.value, self.body.value)
        self.cog.bot.kb.reload()
        await inter.response.send_message(f"✅ จำแล้ว: **{self.topic.value}** (`{rel}`)", ephemeral=True)


class Knowledge(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        k = bot.cfg["knowledge"]
        sources.ensure_links_from_config(k.get("web_urls") or [], bool(k.get("web_follow_links", True)),
                                         int(k.get("web_max_pages", 30)))
        hours = float(k["sync_every_hours"] or 0)
        if hours > 0:
            self.auto_sync.change_interval(hours=hours)
            self.auto_sync.start()

    def cog_unload(self):
        self.auto_sync.cancel()

    async def sync_channels(self) -> list[str]:
        SYNC_DIR.mkdir(parents=True, exist_ok=True)
        done: list[str] = []
        wanted = {int(c) for c in self.bot.cfg["knowledge"]["sync_channel_ids"] if str(c).isdigit() and int(c)}
        # ลบไฟล์ของห้องที่เอาออกจากรายการแล้ว
        keep_names: set[str] = set()
        for cid in wanted:
            ch = self.bot.get_channel(cid)
            if not isinstance(ch, (discord.TextChannel, discord.Thread, discord.ForumChannel)):
                log.warning("หาห้อง %s ไม่เจอ หรือบอทไม่มีสิทธิ์อ่าน", cid)
                continue
            parts: list[str] = []
            try:
                if isinstance(ch, discord.ForumChannel):
                    for th in ch.threads:
                        parts.append(f"## {th.name}")
                        async for m in th.history(limit=100, oldest_first=True):
                            t = message_text(m)
                            if t:
                                parts.append(t)
                else:
                    async for m in ch.history(limit=300, oldest_first=True):
                        t = message_text(m)
                        if t:
                            parts.append(t)
            except discord.Forbidden:
                log.warning("ไม่มีสิทธิ์อ่านประวัติห้อง #%s", ch.name)
                continue
            fname = f"{_safe(ch.name)}.md"
            keep_names.add(fname)
            (SYNC_DIR / fname).write_text(f"# ข้อมูลจากห้อง Discord #{ch.name}\n\n" + "\n\n".join(parts),
                                          encoding="utf-8")
            done.append("#" + ch.name)
        if self.bot.is_ready():
            for f in SYNC_DIR.glob("*.md"):
                if f.name not in keep_names:
                    f.unlink()
        return done

    async def sync_all(self) -> tuple[list[str], list[str]]:
        rooms = await self.sync_channels()
        try:
            web = await sources.refresh_all_links()
        except Exception:
            log.exception("ดึงเว็บไม่สำเร็จ")
            web = []
        self.bot.kb.reload()
        return rooms, web

    @tasks.loop(hours=6)
    async def auto_sync(self):
        try:
            rooms, web = await self.sync_all()
            log.info("ซิงก์ความรู้อัตโนมัติ: ห้อง %s | เว็บ %d หน้า", ", ".join(rooms) or "-", len(web))
        except Exception:
            log.exception("ซิงก์ความรู้ล้มเหลว")

    @auto_sync.before_loop
    async def _before(self):
        await self.bot.wait_until_ready()

    # ---------- คำสั่ง ----------
    @app_commands.command(name="kb-sync", description="[แอดมิน] ดึงกฎ/FAQ จากห้อง Discord และเว็บ มาอัปเดตความรู้บอท")
    async def kb_sync(self, inter: discord.Interaction):
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("คำสั่งนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        await inter.response.defer(ephemeral=True, thinking=True)
        rooms, web = await self.sync_all()
        web_list = "\n".join(f"• {u}" for u in web[:25]) or "(ไม่มี / โหลดไม่ได้)"
        await inter.followup.send(
            f"✅ ซิงก์แล้ว\n**ห้อง Discord:** {', '.join(rooms) or '-'}\n"
            f"**หน้าเว็บ {len(web)} หน้า:**\n{web_list}\n"
            f"ความรู้ทั้งหมด {len(self.bot.kb.files)} ไฟล์ ({len(self.bot.kb.text):,} ตัวอักษร)", ephemeral=True)

    @app_commands.command(name="kb-reload", description="[แอดมิน] โหลดไฟล์ในโฟลเดอร์ knowledge ใหม่")
    async def kb_reload(self, inter: discord.Interaction):
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("คำสั่งนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        n = self.bot.kb.reload()
        await inter.response.send_message(f"✅ โหลดความรู้ {n} ไฟล์", ephemeral=True)

    @app_commands.command(name="teach", description="[แอดมิน] สอนบอทเรื่องใหม่ (บอทจำไว้ใช้ตอบทันที)")
    async def teach(self, inter: discord.Interaction):
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("คำสั่งนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        await inter.response.send_modal(TeachModal(self))

    @app_commands.command(name="learn-link", description="[แอดมิน] ให้บอทไปอ่านหน้าเว็บนี้แล้วจำไว้")
    @app_commands.describe(url="ลิงก์หน้าเว็บ", whole_site="อ่านทุกหน้าที่ลิงก์ต่อกันในเว็บเดียวกันด้วย")
    async def learn_link(self, inter: discord.Interaction, url: str, whole_site: bool = False):
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("คำสั่งนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        await inter.response.defer(ephemeral=True, thinking=True)
        try:
            link = await sources.add_link(url, follow=whole_site)
        except ValueError as e:
            return await inter.followup.send(f"❌ {e}", ephemeral=True)
        self.bot.kb.reload()
        if link.get("error"):
            return await inter.followup.send(f"⚠️ เพิ่มลิงก์แล้วแต่อ่านไม่ได้: {link['error']}", ephemeral=True)
        await inter.followup.send(f"✅ อ่านแล้ว {len(link['pages'])} หน้า\n" +
                                  "\n".join(f"• {u}" for u in link["pages"][:20]), ephemeral=True)

    @app_commands.command(name="learn-file", description="[แอดมิน] ให้บอทอ่านไฟล์นี้แล้วจำไว้ (txt, md, pdf, docx)")
    async def learn_file(self, inter: discord.Interaction, file: discord.Attachment):
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("คำสั่งนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        await inter.response.defer(ephemeral=True, thinking=True)
        if file.size > 20_000_000:
            return await inter.followup.send("❌ ไฟล์ใหญ่เกิน 20MB", ephemeral=True)
        try:
            rel, n = sources.save_file(file.filename, await file.read())
        except Exception as e:
            return await inter.followup.send(f"❌ {e}", ephemeral=True)
        self.bot.kb.reload()
        await inter.followup.send(f"✅ อ่านไฟล์ **{file.filename}** แล้ว ({n:,} ตัวอักษร)", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Knowledge(bot))
