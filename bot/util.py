from __future__ import annotations

import discord

NO_PINGS = discord.AllowedMentions(everyone=False, roles=False, users=False, replied_user=True)


def split_message(text: str, limit: int = 1900) -> list[str]:
    text = text.strip() or "…"
    chunks: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        chunks.append(text)
    return chunks


def is_staff(member: discord.abc.User | None, staff_role_ids: list[int]) -> bool:
    if not isinstance(member, discord.Member):
        return False
    if member.guild_permissions.administrator:
        return True
    ids = {int(r) for r in staff_role_ids}
    return any(r.id in ids for r in member.roles)


def message_text(msg: discord.Message) -> str:
    """เนื้อหาข้อความ + embed + ชื่อไฟล์แนบ"""
    parts = [msg.content or ""]
    for e in msg.embeds:
        if e.title:
            parts.append(f"**{e.title}**")
        if e.description:
            parts.append(e.description)
        for f in e.fields:
            parts.append(f"{f.name}: {f.value}")
    for a in msg.attachments:
        parts.append(f"[ไฟล์แนบ: {a.filename}]")
    return "\n".join(p for p in parts if p).strip()


def static_view(*items: discord.ui.Item) -> discord.ui.View:
    """View ที่ไม่เก็บไว้ในหน่วยความจำ — การกดปุ่มจัดการผ่าน on_interaction ด้วย custom_id
    (ทำให้ปุ่มยังใช้ได้แม้บอทรีสตาร์ท)"""
    v = discord.ui.View(timeout=None)
    for it in items:
        v.add_item(it)
    v.stop()
    return v
