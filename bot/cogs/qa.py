"""ตอบคำถามในห้อง Q&A / เมื่อแท็กบอท / คำสั่ง /ask"""
from __future__ import annotations

import logging
import time
from collections import OrderedDict

import discord
from discord import app_commands
from discord.ext import commands

from ..brain import to_turns
from ..util import NO_PINGS, split_message

log = logging.getLogger("maar.qa")

QUESTION_HINTS = (
    "?", "？", "ไหม", "มั้ย", "มั๊ย", "ป่าว", "เปล่า", "หรอ", "เหรอ", "รึ", "หรือยัง", "ยังไง", "ยังงัย",
    "อย่างไร", "ทำไง", "ทำยังไง", "อะไร", "ที่ไหน", "ตรงไหน", "เมื่อไหร่", "กี่", "ทำไม", "ใคร",
    "ได้ป่ะ", "ได้บ่", "ช่วยด้วย", "ช่วยหน่อย", "สอบถาม", "ขอถาม", "อยากรู้", "how", "what", "where",
    "when", "why", "can i", "is there",
    # ประโยคขอความช่วยเหลือ/บ่นปัญหา (ไม่มีคำถามตรงๆ)
    "ไม่เจอ", "หาไม่", "ไม่ได้", "ไม่ขึ้น", "ไม่ออก", "ทำไม่", "ไม่เป็น", "ไม่เข้าใจ", "งง", "บัค", "บั๊ก",
    "ช่วย", "แนะนำ", "หน่อย", "วิธี", "สอน", "ยังไม่", "ค้าง", "หลุด", "หาย",
)


def looks_like_question(text: str) -> bool:
    t = text.lower()
    return len(t) >= 4 and any(h in t for h in QUESTION_HINTS)


class QA(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._last: dict[int, float] = {}
        # id คำถาม -> (id ห้อง, [id คำตอบของบอท]) ใช้ลบคำตอบตามเมื่อคำถามถูกลบ
        self._answers: OrderedDict[int, tuple[int, list[int]]] = OrderedDict()

    def _cooldown_left(self, user_id: int) -> float:
        cd = float(self.bot.cfg["qa"]["cooldown_seconds"])
        left = cd - (time.monotonic() - self._last.get(user_id, 0))
        return max(0.0, left)

    def _clean(self, msg: discord.Message) -> str:
        text = msg.content
        if self.bot.user:
            text = text.replace(f"<@{self.bot.user.id}>", "").replace(f"<@!{self.bot.user.id}>", "")
        return text.strip()

    async def _reply_chain(self, msg: discord.Message, depth: int = 6) -> list[tuple[str, str]]:
        """ไล่ข้อความที่ reply ต่อกันขึ้นไป เพื่อให้ AI รู้บริบทการคุย"""
        chain: list[tuple[str, str]] = []
        cur = msg
        for _ in range(depth):
            ref = cur.reference
            if not ref or not ref.message_id:
                break
            try:
                prev = ref.resolved if isinstance(ref.resolved, discord.Message) else \
                    await cur.channel.fetch_message(ref.message_id)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                break
            role = "assistant" if prev.author.id == self.bot.user.id else "user"
            chain.append((role, self._clean(prev) if role == "user" else prev.content))
            cur = prev
        chain.reverse()
        return chain

    async def _recent_context(self, msg: discord.Message, limit: int = 8) -> str:
        """ข้อความล่าสุดในห้องก่อนหน้าข้อความนี้ (ให้ AI รู้ว่าคุยอะไรกันอยู่)"""
        lines: list[str] = []
        try:
            async for m in msg.channel.history(limit=limit, before=msg):
                if not m.content:
                    continue
                who = "บอท" if self.bot.user and m.author.id == self.bot.user.id else m.author.display_name
                lines.append(f"{who}: {m.content[:300]}")
        except discord.HTTPException:
            pass
        lines.reverse()
        return "\n".join(lines)

    @commands.Cog.listener()
    async def on_message(self, msg: discord.Message):
        if msg.author.bot or not msg.guild or not self.bot.user:
            return
        if str(msg.channel.id) in self.bot.store.get("tickets", {}):
            return  # ห้อง ticket ให้ cog tickets จัดการ
        qa = self.bot.cfg["qa"]
        ids = lambda key: {int(c) for c in (qa.get(key) or []) if str(c).isdigit()}  # noqa: E731
        in_qa = msg.channel.id in ids("channel_ids")
        in_smart = msg.channel.id in ids("smart_channel_ids")
        mentioned = qa["answer_on_mention"] and self.bot.user in msg.mentions
        replying_to_bot = bool(msg.reference and isinstance(msg.reference.resolved, discord.Message)
                               and msg.reference.resolved.author.id == self.bot.user.id)
        if not (in_qa or in_smart or mentioned):
            return
        question = self._clean(msg)
        if not question:
            return
        # ห้องเฝ้าดู: ตอบเฉพาะคนที่ถาม/มีปัญหา (หรือแท็ก/ตอบกลับบอท)
        smart = in_smart and not in_qa and not mentioned and not replying_to_bot
        context = ""
        if smart:
            if len(question) < 3 or question.startswith(("http://", "https://")):
                return
            if self._cooldown_left(msg.author.id) > 0:
                return
            context = await self._recent_context(msg)
            if qa.get("detect_mode", "ai") == "keywords":
                ok = looks_like_question(question)
            else:
                try:
                    ok = await self.bot.brain.needs_help(context, f"{msg.author.display_name}: {question}")
                except Exception:
                    log.exception("ตัวตรวจคำถามใช้ไม่ได้ ใช้แบบคำสำคัญแทน")
                    ok = looks_like_question(question)
            if not ok:
                log.info("ข้าม (ไม่ใช่คำถาม/ปัญหา) #%s %s: %s", msg.channel, msg.author, question[:60])
                return
        else:
            left = self._cooldown_left(msg.author.id)
            if left > 0:
                try:
                    await msg.add_reaction("⏳")
                except discord.HTTPException:
                    pass
                return
        self._last[msg.author.id] = time.monotonic()

        history = await self._reply_chain(msg)
        if smart:
            history.append(("user", f"บทสนทนาล่าสุดในห้อง:\n{context or '-'}\n\n"
                                    f"ข้อความเป้าหมาย (ตอบอันนี้) จาก {msg.author.display_name}: {question}"))
        else:
            history.append(("user", f"[{msg.author.display_name}]: {question}"))
        try:
            async with msg.channel.typing():
                res = await self.bot.brain.run("qa_smart" if smart else "qa", to_turns(history), public=True,
                                               fast=bool(self.bot.cfg["ai"].get("qa_fast", True)))
            answer = res.text
        except Exception:
            log.exception("AI ตอบไม่ได้")
            if smart:
                return
            answer = "ขอโทษครับ ระบบ AI มีปัญหาชั่วคราว ลองใหม่อีกครั้งนะครับ 🙏"
        if smart and (not answer or "[SKIP]" in answer):
            log.info("ข้าม (AI ดูแล้วไม่ต้องตอบ) #%s %s: %s", msg.channel, msg.author, question[:60])
            return
        sent: list[int] = []
        try:
            for i, chunk in enumerate(split_message(answer)):
                if i == 0:
                    m = await msg.reply(chunk, allowed_mentions=NO_PINGS)
                else:
                    m = await msg.channel.send(chunk, allowed_mentions=NO_PINGS)
                sent.append(m.id)
        except discord.HTTPException:
            pass  # ข้อความต้นทางอาจถูก AutoMod ลบไปแล้ว
        if sent:
            self._answers[msg.id] = (msg.channel.id, sent)
            while len(self._answers) > 3000:
                self._answers.popitem(last=False)
            # ถ้าคำถามถูกลบไประหว่างที่ AI กำลังคิด ให้ลบคำตอบทันที
            try:
                await msg.channel.fetch_message(msg.id)
            except discord.NotFound:
                await self._delete_answers(msg.id)
            except discord.HTTPException:
                pass

    async def _delete_answers(self, question_id: int):
        item = self._answers.pop(question_id, None)
        if not item:
            return
        ch = self.bot.get_channel(item[0])
        if ch is None:
            return
        for mid in item[1]:
            try:
                await ch.get_partial_message(mid).delete()
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        await self._delete_answers(payload.message_id)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent):
        for mid in payload.message_ids:
            await self._delete_answers(mid)

    @app_commands.command(name="ask", description="ถามผู้ช่วย AI เรื่องเซิฟ Maar Island (เห็นคนเดียว)")
    @app_commands.describe(question="คำถามของคุณ")
    async def ask(self, inter: discord.Interaction, question: str):
        left = self._cooldown_left(inter.user.id)
        if left > 0:
            return await inter.response.send_message(f"รออีก {left:.0f} วินาทีนะครับ", ephemeral=True)
        self._last[inter.user.id] = time.monotonic()
        await inter.response.defer(ephemeral=True, thinking=True)
        try:
            res = await self.bot.brain.run("qa", [{"role": "user", "content": question}], public=True,
                                           fast=bool(self.bot.cfg["ai"].get("qa_fast", True)))
            text = res.text
        except Exception:
            log.exception("AI ตอบไม่ได้")
            text = "ขอโทษครับ ระบบ AI มีปัญหาชั่วคราว ลองใหม่อีกครั้งนะครับ 🙏"
        for chunk in split_message(text):
            await inter.followup.send(chunk, ephemeral=True)


async def setup(bot):
    await bot.add_cog(QA(bot))
