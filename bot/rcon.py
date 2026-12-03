"""RCON ของ The Isle Evrima (โปรโตคอลเฉพาะของเกม ไม่ใช่ Source RCON)

ล็อกอิน:  0x01 + password + 0x00   -> เซิฟตอบข้อความที่มีคำว่า "Accepted"
คำสั่ง:   0x02 + <command byte> + payload + 0x00
รหัสคำสั่งตั้งได้ใน config.yaml (rcon.codes) เผื่อเกมอัปเดตแล้วเปลี่ยน
"""
from __future__ import annotations

import asyncio
import logging
import re

log = logging.getLogger("maar.rcon")

STEAM_ID_RE = re.compile(r"\b7656\d{13}\b")


class RconError(Exception):
    pass


class EvrimaRCON:
    def __init__(self, host: str, port: int, password: str, codes: dict, timeout: float = 8.0):
        self.host = host
        self.port = int(port)
        self.password = password
        self.codes = codes
        self.timeout = timeout
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()

    async def _connect(self) -> None:
        await self.close()
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), timeout=self.timeout
            )
        except (OSError, asyncio.TimeoutError) as e:
            raise RconError(f"ต่อ RCON ไม่ได้ ({self.host}:{self.port}): {e}") from e
        self._writer.write(b"\x01" + self.password.encode("utf-8") + b"\x00")
        await self._writer.drain()
        resp = await self._read_all()
        if "accepted" not in resp.lower():
            await self.close()
            raise RconError("รหัส RCON ไม่ถูกต้อง (Login failed)")
        log.info("เชื่อม RCON สำเร็จ")

    async def _read_all(self) -> str:
        assert self._reader is not None
        chunks: list[bytes] = []
        first = await asyncio.wait_for(self._reader.read(65536), timeout=self.timeout)
        if not first:
            raise RconError("เซิฟตัดการเชื่อมต่อ RCON")
        chunks.append(first)
        # คำตอบยาว (เช่นรายชื่อผู้เล่น) อาจมาหลายแพ็กเก็ต — อ่านต่อจนเงียบ
        while True:
            try:
                more = await asyncio.wait_for(self._reader.read(65536), timeout=0.35)
            except asyncio.TimeoutError:
                break
            if not more:
                break
            chunks.append(more)
        return b"".join(chunks).decode("utf-8", errors="replace").replace("\x00", "").strip()

    async def close(self) -> None:
        if self._writer is not None:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
        self._reader = self._writer = None

    async def command(self, name: str, payload: str = "") -> str:
        code = int(self.codes[name])
        packet = b"\x02" + bytes([code]) + payload.encode("utf-8") + b"\x00"
        async with self._lock:
            for attempt in (1, 2):
                try:
                    if self._writer is None:
                        await self._connect()
                    assert self._writer is not None
                    self._writer.write(packet)
                    await self._writer.drain()
                    return await self._read_all()
                except (OSError, asyncio.TimeoutError, RconError) as e:
                    await self.close()
                    if attempt == 2:
                        raise RconError(str(e) or "RCON ไม่ตอบสนอง") from e
            raise RconError("RCON ไม่ตอบสนอง")

    # ---------- คำสั่งที่ใช้บ่อย ----------
    async def announce(self, text: str) -> str:
        return await self.command("announce", text)

    async def server_details(self) -> dict[str, str]:
        raw = await self.command("server_details")
        return parse_details(raw)

    async def player_list(self) -> str:
        return await self.command("player_list")


def parse_details(raw: str) -> dict[str, str]:
    """แปลงคำตอบ ServerDetails เป็น dict แบบ best-effort และตัดข้อมูลลับทิ้ง"""
    raw = raw.replace("ServerDetails", "", 1)
    out: dict[str, str] = {}
    for key, val in re.findall(r"([A-Za-z]+)\s*:\s*([^,\n]*)", raw):
        if "password" in key.lower():
            continue
        out[key.strip()] = val.strip()
    return out


def parse_players(raw: str) -> list[str]:
    """ดึงรายชื่อผู้เล่นแบบ best-effort (ตัด Steam ID ออก)"""
    body = raw.replace("PlayerList", "", 1)
    names: list[str] = []
    for line in body.splitlines():
        for part in line.split(","):
            p = part.strip()
            if not p or STEAM_ID_RE.fullmatch(p) or p.isdigit():
                continue
            names.append(p)
    return names


def strip_steam_ids(text: str) -> str:
    return STEAM_ID_RE.sub("[hidden]", text)
