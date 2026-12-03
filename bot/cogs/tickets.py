"""ระบบ Ticket: ปุ่มเปิด -> ฟอร์ม -> ห้องส่วนตัว -> AI ช่วยด่านแรก -> ส่งต่อแอดมิน -> ปิด + บันทึก"""
from __future__ import annotations

import asyncio
import io
import logging
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands

from ..brain import to_turns
from ..util import NO_PINGS, message_text, split_message, static_view

log = logging.getLogger("maar.tickets")

DEFAULT_TYPES = [
    {"key": "help", "label": "สอบถาม / ช่วยเหลือ", "emoji": "❓"},
    {"key": "bug", "label": "บัค / ไดโนหาย", "emoji": "🦖"},
    {"key": "report", "label": "รีพอร์ตผู้เล่น", "emoji": "🚨"},
    {"key": "appeal", "label": "อุทธรณ์แบน", "emoji": "⚖️"},
]
PRIORITY_EMOJI = {"low": "🟢", "normal": "🟡", "high": "🔴"}


class TicketModal(discord.ui.Modal):
    def __init__(self, cog: "Tickets", ttype: dict):
        super().__init__(title=f"เปิด Ticket: {ttype['label']}"[:45])
        self.cog = cog
        self.ttype = ttype
        self.ign = discord.ui.TextInput(label="ชื่อในเกม", max_length=64)
        self.steam = discord.ui.TextInput(label="Steam ID (ถ้ามี)", required=False, max_length=32,
                                          placeholder="7656119xxxxxxxxxx")
        self.detail = discord.ui.TextInput(label="รายละเอียด", style=discord.TextStyle.paragraph,
                                           max_length=1500, placeholder="เกิดอะไรขึ้น เมื่อไหร่ ที่ไหน")
        for it in (self.ign, self.steam, self.detail):
            self.add_item(it)

    async def on_submit(self, inter: discord.Interaction):
        await self.cog.create_ticket(inter, self.ttype, {
            "ชื่อในเกม": self.ign.value, "Steam ID": self.steam.value or "-", "รายละเอียด": self.detail.value,
        })


class Tickets(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.tcfg = bot.cfg["tickets"]
        self.types = self.tcfg.get("types") or DEFAULT_TYPES
        self._last_msg: dict[int, float] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    # ---------- state ----------
    @property
    def tickets(self) -> dict:
        return self.bot.store.data.setdefault("tickets", {})

    def _save(self):
        self.bot.store.save()

    def _type(self, key: str) -> dict:
        return next((t for t in self.types if t["key"] == key), {"key": key, "label": key, "emoji": "🎫"})

    def _staff_roles(self, guild: discord.Guild) -> list[discord.Role]:
        return [r for r in (guild.get_role(int(i)) for i in self.bot.cfg["staff_role_ids"]) if r]

    def _staff_ping(self, guild: discord.Guild) -> str:
        return " ".join(r.mention for r in self._staff_roles(guild))

    # ---------- panel ----------
    @app_commands.command(name="ticket-panel", description="[แอดมิน] โพสต์ปุ่มเปิด ticket ในห้องนี้")
    async def ticket_panel(self, inter: discord.Interaction):
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("คำสั่งนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        embed = discord.Embed(
            title="🎫 ติดต่อทีมงาน Maar Island",
            description=("กดปุ่มด้านล่างตามหัวข้อที่ต้องการ แล้วกรอกฟอร์มสั้นๆ\n"
                         "ผู้ช่วย AI จะช่วยตอบก่อนทันที และส่งต่อให้แอดมินถ้าต้องให้คนจัดการ 🦖"),
            color=0x2ecc71)
        buttons = [discord.ui.Button(label=t["label"], emoji=t.get("emoji"), style=discord.ButtonStyle.primary,
                                     custom_id=f"tkt|open|{t['key']}") for t in self.types]
        await inter.channel.send(embed=embed, view=static_view(*buttons))
        await inter.response.send_message("✅ โพสต์ปุ่มแล้ว", ephemeral=True)

    # ---------- interactions ----------
    @commands.Cog.listener()
    async def on_interaction(self, inter: discord.Interaction):
        if inter.type != discord.InteractionType.component:
            return
        cid = (inter.data or {}).get("custom_id", "")
        if not cid.startswith("tkt|"):
            return
        parts = cid.split("|")
        action = parts[1]
        try:
            if action == "open":
                await self._on_open(inter, parts[2])
            elif action == "claim":
                await self._on_claim(inter)
            elif action == "close":
                await self._on_close_ask(inter)
            elif action == "closeyes":
                await self._on_close(inter)
        except Exception:
            log.exception("ticket interaction error")
            if not inter.response.is_done():
                await inter.response.send_message("เกิดข้อผิดพลาด ลองใหม่อีกครั้ง", ephemeral=True)

    async def _on_open(self, inter: discord.Interaction, key: str):
        limit = int(self.tcfg["max_open_per_user"])
        mine = [cid for cid, t in self.tickets.items() if t["user_id"] == inter.user.id]
        if limit and len(mine) >= limit:
            return await inter.response.send_message(
                f"คุณมี ticket เปิดอยู่แล้ว: <#{mine[0]}>", ephemeral=True)
        await inter.response.send_modal(TicketModal(self, self._type(key)))

    async def create_ticket(self, inter: discord.Interaction, ttype: dict, form: dict):
        guild = inter.guild
        assert guild is not None
        await inter.response.defer(ephemeral=True, thinking=True)
        category = guild.get_channel(int(self.tcfg["category_id"] or 0))
        if not isinstance(category, discord.CategoryChannel):
            category = None
        num = int(self.bot.store.get("ticket_counter", 0)) + 1
        self.bot.store.data["ticket_counter"] = num

        overwrites: dict = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            inter.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, attach_files=True,
                                                    read_message_history=True, embed_links=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True,
                                                  read_message_history=True, attach_files=True, embed_links=True),
        }
        for r in self._staff_roles(guild):
            overwrites[r] = discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                        read_message_history=True, attach_files=True)
        name = f"{ttype['key']}-{num:04d}-{inter.user.name}"[:90]
        ch = await guild.create_text_channel(name, category=category, overwrites=overwrites,
                                             topic=f"Ticket #{num} • {ttype['label']} • {inter.user} ({inter.user.id})")
        self.tickets[str(ch.id)] = {
            "number": num, "user_id": inter.user.id, "type": ttype["key"], "state": "open",
            "claimed_by": None, "form": form, "created": time.time(),
        }
        self._save()

        embed = discord.Embed(title=f"{ttype.get('emoji', '🎫')} Ticket #{num} — {ttype['label']}",
                              color=0x3498db, timestamp=datetime.now(timezone.utc))
        embed.set_author(name=str(inter.user), icon_url=inter.user.display_avatar.url)
        for k, v in form.items():
            embed.add_field(name=k, value=(v or "-")[:1024], inline=(k != "รายละเอียด"))
        embed.set_footer(text="ผู้ช่วย AI จะตอบก่อน • แอดมินกด 'รับเรื่อง' เพื่อดูแลต่อ")
        buttons = static_view(
            discord.ui.Button(label="รับเรื่อง (แอดมิน)", emoji="🙋", style=discord.ButtonStyle.success,
                              custom_id="tkt|claim"),
            discord.ui.Button(label="ปิด Ticket", emoji="🔒", style=discord.ButtonStyle.danger,
                              custom_id="tkt|close"),
        )
        await ch.send(content=inter.user.mention, embed=embed, view=buttons)
        await inter.followup.send(f"✅ เปิด ticket แล้ว: {ch.mention}", ephemeral=True)
        await self._ai_reply(ch)

    async def _on_claim(self, inter: discord.Interaction):
        t = self.tickets.get(str(inter.channel_id))
        if not t:
            return await inter.response.send_message("ห้องนี้ไม่ใช่ ticket ที่บอทรู้จัก", ephemeral=True)
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("ปุ่มนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        t["state"], t["claimed_by"] = "claimed", inter.user.id
        self._save()
        await inter.response.send_message(f"🙋 {inter.user.mention} รับเรื่องแล้ว — AI หยุดตอบในห้องนี้",
                                          allowed_mentions=NO_PINGS)

    async def _on_close_ask(self, inter: discord.Interaction):
        t = self.tickets.get(str(inter.channel_id))
        if not t:
            return await inter.response.send_message("ห้องนี้ไม่ใช่ ticket ที่บอทรู้จัก", ephemeral=True)
        if inter.user.id != t["user_id"] and not self.bot.staff(inter.user):
            return await inter.response.send_message("ปิดได้เฉพาะเจ้าของ ticket หรือแอดมิน", ephemeral=True)
        view = static_view(discord.ui.Button(label="ยืนยันปิด", style=discord.ButtonStyle.danger,
                                             custom_id="tkt|closeyes"))
        await inter.response.send_message("ยืนยันปิด ticket นี้ไหม? ห้องจะถูกลบและเก็บบันทึกไว้", view=view,
                                          ephemeral=True)

    async def _on_close(self, inter: discord.Interaction):
        ch = inter.channel
        t = self.tickets.get(str(inter.channel_id))
        if not t or not isinstance(ch, discord.TextChannel):
            return await inter.response.send_message("ไม่พบ ticket", ephemeral=True)
        if inter.user.id != t["user_id"] and not self.bot.staff(inter.user):
            return await inter.response.send_message("ปิดได้เฉพาะเจ้าของ ticket หรือแอดมิน", ephemeral=True)
        await inter.response.send_message("🔒 กำลังปิด ticket และบันทึกประวัติ…")
        t["state"] = "closing"

        lines: list[str] = []
        async for m in ch.history(limit=500, oldest_first=True):
            ts = m.created_at.strftime("%Y-%m-%d %H:%M")
            lines.append(f"[{ts}] {m.author} : {message_text(m)}")
            for a in m.attachments:
                lines.append(f"    ไฟล์: {a.url}")
        transcript = "\n".join(lines)

        summary = ""
        try:
            summary = await self.bot.brain.simple(
                "สรุป ticket ซัพพอร์ตเกมเป็นภาษาไทย 2-4 บรรทัด: ปัญหา, สิ่งที่ทำไป, ผลลัพธ์",
                transcript[-12000:], max_tokens=300)
        except Exception:
            log.exception("สรุป ticket ไม่สำเร็จ")

        log_ch = self.bot.get_channel(int(self.tcfg["transcript_channel_id"] or 0))
        if isinstance(log_ch, discord.TextChannel):
            ttype = self._type(t["type"])
            embed = discord.Embed(title=f"📁 Ticket #{t['number']} ปิดแล้ว — {ttype['label']}",
                                  description=summary[:3500] or "-", color=0x95a5a6,
                                  timestamp=datetime.now(timezone.utc))
            embed.add_field(name="ผู้เปิด", value=f"<@{t['user_id']}>")
            embed.add_field(name="ผู้รับเรื่อง", value=f"<@{t['claimed_by']}>" if t.get("claimed_by") else "-")
            embed.add_field(name="ปิดโดย", value=inter.user.mention)
            f = discord.File(io.BytesIO(transcript.encode("utf-8")), filename=f"ticket-{t['number']:04d}.txt")
            await log_ch.send(embed=embed, file=f, allowed_mentions=NO_PINGS)

        self.tickets.pop(str(ch.id), None)
        self._save()
        await asyncio.sleep(4)
        try:
            await ch.delete(reason=f"Ticket ปิดโดย {inter.user}")
        except discord.HTTPException:
            log.exception("ลบห้อง ticket ไม่ได้")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        if self.tickets.pop(str(channel.id), None) is not None:
            self._save()

    # ---------- AI in ticket ----------
    @commands.Cog.listener()
    async def on_message(self, msg: discord.Message):
        if msg.author.bot or not msg.guild:
            return
        t = self.tickets.get(str(msg.channel.id))
        if not t or t["state"] != "open":
            return
        if self.bot.staff(msg.author) and msg.author.id != t["user_id"]:
            # แอดมินพิมพ์ในห้อง = รับเรื่องอัตโนมัติ AI หยุดตอบ
            t["state"], t["claimed_by"] = "claimed", msg.author.id
            self._save()
            await msg.channel.send(f"🙋 {msg.author.display_name} เข้ามาดูแลแล้ว — AI หยุดตอบในห้องนี้")
            return
        if msg.author.id != t["user_id"]:
            return
        # รอให้ผู้ใช้พิมพ์จบก่อน (หลายข้อความติดกัน) แล้วค่อยตอบครั้งเดียว
        now = time.monotonic()
        self._last_msg[msg.channel.id] = now
        await asyncio.sleep(float(self.tcfg["debounce_seconds"]))
        if self._last_msg.get(msg.channel.id) != now:
            return
        await self._ai_reply(msg.channel)

    async def _ai_reply(self, ch: discord.TextChannel):
        lock = self._locks.setdefault(ch.id, asyncio.Lock())
        async with lock:
            t = self.tickets.get(str(ch.id))
            if not t or t["state"] != "open":
                return
            ttype = self._type(t["type"])
            items: list[tuple[str, str]] = [("user", "ข้อมูลจากฟอร์มเปิด ticket:\n" +
                                             "\n".join(f"{k}: {v}" for k, v in t["form"].items()))]
            async for m in ch.history(limit=40, oldest_first=False):
                if m.author.id == self.bot.user.id:
                    if m.content and not m.embeds:
                        items.append(("assistant", m.content))
                else:
                    tag = "แอดมิน" if self.bot.staff(m.author) and m.author.id != t["user_id"] else "ผู้เปิด ticket"
                    items.append(("user", f"[{m.author.display_name} ({tag})]: {message_text(m)}"))
            items = [items[0]] + list(reversed(items[1:]))
            turns = to_turns(items)
            if not turns:
                return
            async with ch.typing():
                try:
                    res = await self.bot.brain.run("ticket", turns, public=False, ticket_type=ttype["label"])
                except Exception:
                    log.exception("AI ตอบ ticket ไม่ได้")
                    await ch.send(f"ระบบ AI ขัดข้อง กำลังเรียกแอดมินให้นะครับ {self._staff_ping(ch.guild)}")
                    t["state"] = "escalated"
                    self._save()
                    return
            for chunk in split_message(res.text or "รับทราบครับ"):
                await ch.send(chunk, allowed_mentions=NO_PINGS)
            if res.escalation:
                await self._escalate(ch, t, res.escalation)

    async def _escalate(self, ch: discord.TextChannel, t: dict, esc: dict):
        t["state"] = "escalated"
        self._save()
        pr = esc.get("priority", "normal")
        embed = discord.Embed(title=f"{PRIORITY_EMOJI.get(pr, '🟡')} ส่งต่อแอดมิน — ความสำคัญ: {pr}",
                              description=esc.get("summary", "-"), color=0xe67e22)
        embed.set_footer(text="AI หยุดตอบแล้ว รอแอดมินกด 'รับเรื่อง'")
        await ch.send(content=self._staff_ping(ch.guild) or None, embed=embed,
                      allowed_mentions=discord.AllowedMentions(roles=True))


async def setup(bot):
    await bot.add_cog(Tickets(bot))
