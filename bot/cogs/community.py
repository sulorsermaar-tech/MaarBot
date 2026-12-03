"""ต้อนรับสมาชิกใหม่"""
from __future__ import annotations

import discord
from discord.ext import commands


class Community(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        w = self.bot.cfg["welcome"]
        ch = self.bot.get_channel(int(w["channel_id"] or 0))
        if not isinstance(ch, discord.TextChannel) or not w.get("message"):
            return
        text = w["message"].replace("{user}", member.mention).replace("{server}", member.guild.name) \
                           .replace("{count}", str(member.guild.member_count))
        embed = discord.Embed(description=text, color=0x2ecc71)
        embed.set_thumbnail(url=member.display_avatar.url)
        await ch.send(content=member.mention, embed=embed,
                      allowed_mentions=discord.AllowedMentions(users=True))


async def setup(bot):
    await bot.add_cog(Community(bot))
