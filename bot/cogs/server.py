"""เชื่อมเซิฟเกมผ่าน RCON: /status /players /announce + ห้องสถานะเซิฟอัปเดตอัตโนมัติ"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ..rcon import RconError, parse_players, strip_steam_ids

log = logging.getLogger("maar.server")

SHOW_KEYS = {
    "ServerName": "ชื่อเซิฟ", "ServerMap": "แมพ", "ServerCurrentPlayers": "ผู้เล่นออนไลน์",
    "ServerMaxPlayers": "รับได้สูงสุด", "ServerDayLengthMinutes": "ความยาววัน (นาที)",
}


class Server(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.rcfg = bot.cfg["rcon"]
        if bot.rcon and int(self.rcfg["status_channel_id"] or 0):
            self.status_loop.change_interval(seconds=max(30, int(self.rcfg["update_seconds"])))
            self.status_loop.start()

    def cog_unload(self):
        self.status_loop.cancel()

    async def _status_embed(self) -> discord.Embed:
        now = datetime.now(timezone.utc)
        try:
            d = await self.bot.rcon.server_details()
        except RconError as e:
            log.info("เช็คสถานะไม่ได้: %s", e)
            return discord.Embed(title="🔴 Maar Island — ออฟไลน์ / รีสตาร์ท", color=0xc0392b, timestamp=now,
                                 description="ติดต่อเซิฟไม่ได้ตอนนี้")
        embed = discord.Embed(title="🟢 Maar Island — ออนไลน์", color=0x2ecc71, timestamp=now)
        for k, label in SHOW_KEYS.items():
            if d.get(k):
                embed.add_field(name=label, value=d[k])
        if not embed.fields:
            embed.description = "เซิฟตอบกลับแล้ว"
        embed.set_footer(text="อัปเดตอัตโนมัติ")
        return embed

    @tasks.loop(seconds=60)
    async def status_loop(self):
        ch = self.bot.get_channel(int(self.rcfg["status_channel_id"]))
        if not isinstance(ch, discord.TextChannel):
            return
        embed = await self._status_embed()
        mid = self.bot.store.get("status_message_id")
        try:
            if mid:
                await ch.get_partial_message(int(mid)).edit(embed=embed)
                return
        except discord.NotFound:
            pass
        except discord.HTTPException:
            log.exception("แก้ข้อความสถานะไม่ได้")
            return
        m = await ch.send(embed=embed)
        self.bot.store.set("status_message_id", m.id)

    @status_loop.before_loop
    async def _before(self):
        await self.bot.wait_until_ready()

    async def _need_rcon(self, inter: discord.Interaction) -> bool:
        if self.bot.rcon is None:
            await inter.response.send_message("ยังไม่ได้เปิดระบบเชื่อมเซิฟ (rcon.enabled ใน config)", ephemeral=True)
            return False
        return True

    @app_commands.command(name="status", description="ดูสถานะเซิฟเกม Maar Island")
    async def status(self, inter: discord.Interaction):
        if not await self._need_rcon(inter):
            return
        await inter.response.defer(thinking=True)
        await inter.followup.send(embed=await self._status_embed())

    @app_commands.command(name="players", description="[แอดมิน] ดูรายชื่อผู้เล่นออนไลน์")
    async def players(self, inter: discord.Interaction):
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("คำสั่งนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        if not await self._need_rcon(inter):
            return
        await inter.response.defer(ephemeral=True, thinking=True)
        try:
            raw = await self.bot.rcon.player_list()
        except RconError as e:
            return await inter.followup.send(f"❌ {e}", ephemeral=True)
        names = parse_players(raw)
        text = f"**ออนไลน์ {len(names)} คน**\n```\n{raw[:1800]}\n```"
        await inter.followup.send(text, ephemeral=True)

    @app_commands.command(name="announce", description="[แอดมิน] ประกาศข้อความเข้าในเกม")
    @app_commands.describe(message="ข้อความที่จะประกาศในเกม")
    async def announce(self, inter: discord.Interaction, message: str):
        if not self.bot.staff(inter.user):
            return await inter.response.send_message("คำสั่งนี้สำหรับแอดมินเท่านั้น", ephemeral=True)
        if not await self._need_rcon(inter):
            return
        await inter.response.defer(ephemeral=True, thinking=True)
        try:
            resp = await self.bot.rcon.announce(message)
        except RconError as e:
            return await inter.followup.send(f"❌ {e}", ephemeral=True)
        log.info("%s ประกาศในเกม: %s", inter.user, message)
        await inter.followup.send(f"📢 ประกาศแล้ว: {message}\n-# ตอบกลับจากเซิฟ: {strip_steam_ids(resp)[:200] or '-'}",
                                  ephemeral=True)


async def setup(bot):
    await bot.add_cog(Server(bot))
