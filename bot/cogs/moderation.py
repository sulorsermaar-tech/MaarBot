"""ดูแล Discord: กันสแปม/ลิงก์เชิญ/แท็กรัว อัตโนมัติ + AI ตรวจข้อความผิดกฎแล้วให้แอดมินกดตัดสิน"""
from __future__ import annotations

import logging
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands

from ..brain import parse_json_block
from ..util import NO_PINGS, static_view

log = logging.getLogger("maar.mod")

INVITE_RE = re.compile(r"(discord\.gg|discord(?:app)?\.com/invite)/\S+", re.I)
URL_RE = re.compile(r"https?://([^/\s]+)", re.I)

AI_CHECK_PROMPT = """\
คุณคือระบบตรวจข้อความใน Discord ของเซิฟเกม The Isle Evrima "Maar Island"
ตัดสินจากกฎเซิฟใน <server_knowledge> และมาตรฐานชุมชนทั่วไป (ด่าหยาบรุนแรง, เหยียด, คุกคาม, โกง/ขายของผิดกฎ, ชักชวนไปเซิฟอื่น, ข้อมูลส่วนตัวคนอื่น)
การแซวกันขำๆ คำหยาบเบาๆ ระหว่างเพื่อน หรือการบ่นเกม ไม่ถือว่าผิด
ตอบเป็น JSON เท่านั้น: {"violation": true/false, "severity": "low|medium|high", "rule": "กฎที่ผิด", "reason": "เหตุผลสั้นๆ"}
"""

ACTIONS = {
    "del": ("ลบข้อความ", "🗑️", discord.ButtonStyle.secondary),
    "to10": ("Timeout 10 นาที", "⏱️", discord.ButtonStyle.primary),
    "to60": ("Timeout 1 ชม.", "⏳", discord.ButtonStyle.primary),
    "kick": ("เตะ", "👢", discord.ButtonStyle.danger),
    "ban": ("แบน", "🔨", discord.ButtonStyle.danger),
    "ok": ("ไม่ผิด", "✅", discord.ButtonStyle.success),
}


class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.mcfg = bot.cfg["moderation"]
        self._recent: dict[int, deque] = defaultdict(deque)

    def _log_channel(self) -> discord.TextChannel | None:
        ch = self.bot.get_channel(int(self.mcfg["log_channel_id"] or 0))
        return ch if isinstance(ch, discord.TextChannel) else None

    async def _log(self, **kw):
        ch = self._log_channel()
        if ch:
            await ch.send(allowed_mentions=NO_PINGS, **kw)

    async def _auto(self, msg: discord.Message, why: str, timeout_min: int = 0):
        try:
            await msg.delete()
        except discord.HTTPException:
            pass
        if timeout_min and isinstance(msg.author, discord.Member):
            try:
                await msg.author.timeout(timedelta(minutes=timeout_min), reason=f"AutoMod: {why}")
            except discord.HTTPException:
                log.warning("timeout %s ไม่ได้ (สิทธิ์บอทต่ำกว่า?)", msg.author)
        try:
            await msg.channel.send(f"⚠️ {msg.author.mention} {why}", delete_after=8,
                                   allowed_mentions=discord.AllowedMentions(users=True))
        except discord.HTTPException:
            pass
        embed = discord.Embed(title="🤖 AutoMod", color=0xe74c3c, timestamp=datetime.now(timezone.utc),
                              description=f"**ผู้ใช้:** {msg.author.mention} ({msg.author.id})\n"
                                          f"**ห้อง:** {msg.channel.mention}\n**เหตุผล:** {why}"
                                          + (f"\n**Timeout:** {timeout_min} นาที" if timeout_min else ""))
        embed.add_field(name="ข้อความ", value=(msg.content or "-")[:1000])
        await self._log(embed=embed)

    @commands.Cog.listener()
    async def on_message(self, msg: discord.Message):
        if not self.mcfg["enabled"] or msg.author.bot or not msg.guild:
            return
        if self.bot.staff(msg.author):
            return
        if msg.channel.id in {int(c) for c in self.mcfg["exempt_channel_ids"]}:
            return
        if str(msg.channel.id) in self.bot.store.get("tickets", {}):
            return

        # 1) แท็กรัว
        n_mentions = len(msg.mentions) + len(msg.role_mentions) + (5 if msg.mention_everyone else 0)
        if int(self.mcfg["max_mentions"]) and n_mentions >= int(self.mcfg["max_mentions"]):
            return await self._auto(msg, "ห้ามแท็กรัวนะครับ", timeout_min=int(self.mcfg["spam"]["timeout_minutes"]))
        # 2) ลิงก์เชิญเซิฟอื่น
        if self.mcfg["block_invites"] and INVITE_RE.search(msg.content):
            return await self._auto(msg, "ห้ามส่งลิงก์เชิญ Discord อื่นครับ")
        # 3) โดเมนต้องห้าม
        blocked = [d.lower() for d in self.mcfg["blocked_domains"]]
        for host in URL_RE.findall(msg.content):
            host = host.lower()
            if any(host == d or host.endswith("." + d) for d in blocked):
                return await self._auto(msg, "ลิงก์นี้ไม่อนุญาตในเซิฟครับ")
        # 4) สแปม
        sp = self.mcfg["spam"]
        q = self._recent[msg.author.id]
        now = time.monotonic()
        q.append(now)
        while q and now - q[0] > float(sp["per_seconds"]):
            q.popleft()
        if len(q) >= int(sp["max_messages"]):
            q.clear()
            return await self._auto(msg, "ส่งข้อความถี่เกินไป (สแปม)", timeout_min=int(sp["timeout_minutes"]))
        # 5) AI ตรวจ
        await self._ai_check(msg)

    async def _ai_check(self, msg: discord.Message):
        ac = self.mcfg["ai_check"]
        if not ac["enabled"] or len(msg.content) < int(ac["min_length"]):
            return
        only = {int(c) for c in ac.get("channel_ids") or []}
        if only and msg.channel.id not in only:
            return
        try:
            out = await self.bot.brain.simple(AI_CHECK_PROMPT, f"ข้อความจาก {msg.author.display_name}:\n{msg.content[:1500]}",
                                              max_tokens=200, with_knowledge=True)
        except Exception:
            log.exception("AI ตรวจข้อความไม่ได้")
            return
        data = parse_json_block(out)
        if not data or not data.get("violation"):
            return
        sev = str(data.get("severity", "low"))
        color = {"high": 0xc0392b, "medium": 0xe67e22}.get(sev, 0xf1c40f)
        embed = discord.Embed(title=f"🧠 AI สงสัยว่าผิดกฎ ({sev})", color=color, url=msg.jump_url,
                              timestamp=datetime.now(timezone.utc),
                              description=f"**ผู้ใช้:** {msg.author.mention} ({msg.author.id})\n"
                                          f"**ห้อง:** {msg.channel.mention} • [ไปที่ข้อความ]({msg.jump_url})\n"
                                          f"**กฎ:** {data.get('rule', '-')}\n**เหตุผล AI:** {data.get('reason', '-')}")
        embed.add_field(name="ข้อความ", value=msg.content[:1000])
        embed.set_footer(text="AI แค่แจ้งเตือน — แอดมินเป็นคนตัดสิน")
        base = f"{msg.channel.id}|{msg.id}|{msg.author.id}"
        buttons = [discord.ui.Button(label=l, emoji=e, style=s, custom_id=f"mod|{k}|{base}")
                   for k, (l, e, s) in ACTIONS.items()]
        await self._log(embed=embed, view=static_view(*buttons))

    # ---------- ปุ่มของแอดมินใน log ----------
    @commands.Cog.listener()
    async def on_interaction(self, inter: discord.Interaction):
        if inter.type != discord.InteractionType.component:
            return
        cid = (inter.data or {}).get("custom_id", "")
        if not cid.startswith("mod|"):
            return
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("เฉพาะแอดมิน", ephemeral=True)
        _, action, ch_id, msg_id, user_id = cid.split("|")
        guild = inter.guild
        result = ""
        try:
            if action in ("del", "to10", "to60", "kick", "ban"):
                ch = guild.get_channel(int(ch_id)) if guild else None
                if ch is not None:
                    try:
                        await ch.get_partial_message(int(msg_id)).delete()
                    except discord.HTTPException:
                        pass
            member = guild.get_member(int(user_id)) if guild else None
            reason = f"โดย {inter.user} (จากการแจ้งเตือน AI)"
            if action == "del":
                result = "🗑️ ลบข้อความแล้ว"
            elif action in ("to10", "to60"):
                mins = 10 if action == "to10" else 60
                if member:
                    await member.timeout(timedelta(minutes=mins), reason=reason)
                result = f"⏱️ Timeout {mins} นาที + ลบข้อความ"
            elif action == "kick":
                if member:
                    await member.kick(reason=reason)
                result = "👢 เตะออกแล้ว"
            elif action == "ban":
                await guild.ban(discord.Object(id=int(user_id)), reason=reason, delete_message_seconds=3600)
                result = "🔨 แบนแล้ว"
            elif action == "ok":
                result = "✅ ไม่ผิด (ปิดเคส)"
        except discord.Forbidden:
            return await inter.response.send_message("บอทไม่มีสิทธิ์ทำแบบนั้น (ยศบอทต้องสูงกว่าคนนั้น)", ephemeral=True)
        embed = inter.message.embeds[0] if inter.message and inter.message.embeds else discord.Embed()
        embed.add_field(name="ผลการตัดสิน", value=f"{result} — {inter.user.mention}", inline=False)
        await inter.response.edit_message(embed=embed, view=None)


async def setup(bot):
    await bot.add_cog(Moderation(bot))
