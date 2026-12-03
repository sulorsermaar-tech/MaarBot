from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

import discord
from discord.ext import commands

from .brain import Brain
from .config import DATA_DIR, KNOWLEDGE_DIR, LOG_DIR, load_config
from .knowledge import KnowledgeBase
from .rcon import EvrimaRCON
from .settings import load_overrides, merge_into
from .storage import JsonStore
from .util import is_staff

EXTENSIONS = [
    "bot.cogs.knowledge",
    "bot.cogs.qa",
    "bot.cogs.tickets",
    "bot.cogs.moderation",
    "bot.cogs.server",
    "bot.cogs.community",
    "bot.cogs.panel",
]


def setup_logging() -> None:
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    fh = RotatingFileHandler(LOG_DIR / "bot.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(sh)
    root.addHandler(fh)
    logging.getLogger("discord.http").setLevel(logging.WARNING)


class MaarBot(commands.Bot):
    def __init__(self, cfg: dict):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None)
        merge_into(cfg, load_overrides())  # ค่าที่แก้จากหน้าต่างสมุดความรู้
        self.cfg = cfg
        self.store = JsonStore(DATA_DIR / "state.json")
        self.kb = KnowledgeBase(KNOWLEDGE_DIR, int(cfg["knowledge"]["max_chars"]), DATA_DIR / "kb_disabled.json")
        self.kb.reload()
        r = cfg["rcon"]
        self.rcon: EvrimaRCON | None = None
        if r.get("enabled"):
            if not cfg["secrets"]["rcon_password"]:
                logging.warning("เปิด rcon แต่ยังไม่ใส่ RCON_PASSWORD ใน .env — ปิด RCON ไว้ก่อน")
            else:
                self.rcon = EvrimaRCON(r["host"], r["port"], cfg["secrets"]["rcon_password"], r["codes"])
        self.brain = Brain(self)

    def staff(self, member) -> bool:
        return is_staff(member, self.cfg["staff_role_ids"])

    async def setup_hook(self) -> None:
        for ext in EXTENSIONS:
            await self.load_extension(ext)
        guild = discord.Object(id=int(self.cfg["guild_id"]))
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)
        logging.info("ลงทะเบียน slash command %d คำสั่ง", len(synced))

    async def on_ready(self) -> None:
        logging.info("บอทออนไลน์แล้ว: %s (id %s)", self.user, self.user.id if self.user else "?")
        await self.change_presence(activity=discord.Game(name="ดูแล Maar Island 🦖"))

    async def close(self) -> None:
        if self.rcon:
            await self.rcon.close()
        await super().close()


def run() -> None:
    cfg = load_config()
    setup_logging()
    bot = MaarBot(cfg)
    bot.run(cfg["secrets"]["discord_token"], log_handler=None)
