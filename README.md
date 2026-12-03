# 🦖 Maar AI Admin — บอทแอดมิน AI สำหรับเซิฟ Maar Island

บอท Discord ที่ใช้ Claude เป็นสมอง ทำได้ครบในตัวเดียว:

| ระบบ | ทำอะไร |
|---|---|
| 🧠 คลังความรู้ | อ่านกฎ/FAQ จากห้อง Discord + ไฟล์ในโฟลเดอร์ `knowledge/` แล้วตอบจากข้อมูลนี้เท่านั้น |
| 💬 ตอบคำถาม | ตอบทุกข้อความในห้องถามตอบ, ตอบเมื่อแท็กบอท, คำสั่ง `/ask` |
| 🎫 Ticket | ปุ่มเปิด → ฟอร์ม → ห้องส่วนตัว → AI ช่วยด่านแรก → สรุปเคสส่งแอดมิน → ปิดแล้วเก็บบันทึก |
| 🛡️ ดูแล Discord | กันสแปม / ลิงก์เชิญ / แท็กรัวอัตโนมัติ + AI แจ้งเตือนข้อความที่น่าจะผิดกฎ ให้แอดมินกดตัดสิน |
| 🎮 เชื่อมเซิฟเกม | RCON: `/status`, `/players`, `/announce`, ห้องสถานะเซิฟอัปเดตเอง, AI เช็คเซิฟได้เวลาคนถาม |
| 👋 ต้อนรับ | ข้อความต้อนรับสมาชิกใหม่ |

> **AI ไม่เคยลงโทษเอง** — การ timeout/เตะ/แบนจากการตรวจของ AI ต้องให้แอดมินกดปุ่มยืนยันทุกครั้ง
> (ยกเว้น AutoMod พื้นฐาน เช่น สแปมรัว ที่ลบ + timeout สั้นๆ ตามที่ตั้งไว้)

---

## ขั้นตอนติดตั้ง (Windows เครื่องเดียวกับเซิฟ)

### 1) ติดตั้ง Python
ดาวน์โหลด Python 3.11 ขึ้นไปจาก python.org ตอนติดตั้ง **ติ๊ก "Add Python to PATH"**

### 2) สร้างบอท Discord
1. เข้า https://discord.com/developers/applications → **New Application** ตั้งชื่อ เช่น `Maar AI`
2. เมนู **Bot** → กด **Reset Token** → ก๊อป token เก็บไว้ (ใส่ในขั้นที่ 5)
3. หน้าเดียวกัน เลื่อนลงไป **Privileged Gateway Intents** เปิด 2 อัน:
   - ✅ **Server Members Intent**
   - ✅ **Message Content Intent**
4. เมนู **OAuth2 → URL Generator**
   - Scopes: `bot`, `applications.commands`
   - Bot Permissions: View Channels, Send Messages, Embed Links, Attach Files, Read Message History,
     Add Reactions, Manage Channels, Manage Messages, Moderate Members, Kick Members, Ban Members
   - ก๊อปลิงก์ด้านล่างไปเปิด แล้วเชิญเข้าเซิฟ
5. ในตั้งค่าเซิฟ Discord → **Roles** ลากยศของบอท **ให้อยู่สูงกว่ายศผู้เล่นทั่วไป** (ไม่งั้น timeout/เตะไม่ได้)

### 3) เอา API key ของ Claude
เข้า https://console.anthropic.com → **API Keys** → Create Key → เติมเครดิตในหน้า Billing

### 4) เปิด RCON ในเซิฟ The Isle
ในไฟล์ `Game.ini` ของเซิฟ (หมวด `[/Script/TheIsle.TIGameSession]`) ตรวจว่ามี:
```ini
bRconEnabled=true
RconPassword=รหัสที่ตั้งเอง
RconPort=8888
```
แล้วรีสตาร์ทเซิฟเกม (ไม่ใช้ RCON ก็ได้ ตั้ง `rcon.enabled: false`)

### 5) ติดตั้งบอท
1. แตกไฟล์โฟลเดอร์นี้ไว้ที่ไหนก็ได้ เช่น `C:\MaarAI`
2. ดับเบิลคลิก **`install.bat`** (รอจนขึ้น DONE)
3. เปิดไฟล์ **`.env`** ด้วย Notepad ใส่ `DISCORD_TOKEN`, `ANTHROPIC_API_KEY`, `RCON_PASSWORD`
4. เปิดไฟล์ **`config.yaml`** ใส่ ID ต่างๆ (มีคำอธิบายทุกบรรทัด)
   - เปิดโหมดนักพัฒนาใน Discord: ตั้งค่าผู้ใช้ → ขั้นสูง → **โหมดนักพัฒนา**
   - คลิกขวาที่เซิฟ/ห้อง/ยศ → **คัดลอก ID**

### 6) เตรียมห้องใน Discord (แนะนำ)
| ห้อง | ใส่ใน config |
|---|---|
| #กฎ, #faq, #ข้อมูลเซิฟ (ที่มีอยู่แล้ว) | `knowledge.sync_channel_ids` |
| #ถามตอบ-ai (บอทตอบทุกข้อความ) | `qa.channel_ids` |
| #พูดคุยก่อนเข้าเกาะ (บอทตอบเฉพาะคำถาม) | `qa.smart_channel_ids` |
| #เปิด-ticket | `tickets.panel_channel_id` |
| หมวดหมู่ "TICKETS" | `tickets.category_id` |
| #ticket-log (แอดมินเห็นเท่านั้น) | `tickets.transcript_channel_id` |
| #mod-log (แอดมินเห็นเท่านั้น) | `moderation.log_channel_id` |
| #สถานะเซิฟ (ห้ามคนพิมพ์) | `rcon.status_channel_id` |
| #ยินดีต้อนรับ | `welcome.channel_id` |

### 7) รันบอท
ดับเบิลคลิก **`run.bat`** — ถ้าบอทล่มจะเริ่มใหม่เองใน 10 วินาที

จากนั้นใน Discord:
1. พิมพ์ `/kb-sync` → บอทดึงกฎจากห้องมาเรียนรู้
2. ไปห้อง #เปิด-ticket พิมพ์ `/ticket-panel` → ได้ปุ่มเปิด ticket
3. ลองถามในห้องถามตอบ เช่น "เซิฟรีสตาร์ทกี่โมง" หรือ "ตอนนี้มีคนออนไลน์กี่คน"

**ให้บอทเปิดเองตอนเปิดเครื่อง:** กด Win+R พิมพ์ `shell:startup` แล้วสร้าง shortcut ของ `run.bat` ไว้ในโฟลเดอร์นั้น

---

## คำสั่งทั้งหมด

| คำสั่ง | ใครใช้ | ทำอะไร |
|---|---|---|
| `/ask` | ทุกคน | ถาม AI แบบเห็นคนเดียว |
| `/status` | ทุกคน | สถานะเซิฟเกม |
| `/players` | แอดมิน | รายชื่อผู้เล่นออนไลน์ (เห็นคนเดียว) |
| `/announce` | แอดมิน | ประกาศข้อความเข้าในเกม |
| `/ticket-panel` | แอดมิน | โพสต์ปุ่มเปิด ticket |
| `/kb-sync` | แอดมิน | ดึงกฎ/FAQ จากห้อง Discord ใหม่ |
| `/kb-reload` | แอดมิน | โหลดไฟล์ในโฟลเดอร์ `knowledge/` ใหม่ |

## ระบบ Ticket ทำงานยังไง
1. ผู้เล่นกดปุ่มหัวข้อ → กรอกชื่อในเกม, Steam ID, รายละเอียด
2. บอทสร้างห้องส่วนตัว (ผู้เล่น + แอดมินเห็น) แล้ว AI ตอบทันที
3. ถ้าแก้ได้ AI ตอบเลย / ถ้าต้องให้คนจัดการ AI จะถามข้อมูลที่ขาด แล้ว **สรุปเคส + แท็กยศแอดมิน** และหยุดตอบ
4. แอดมินกด **รับเรื่อง** หรือแค่พิมพ์ในห้อง → AI หยุดตอบทันที
5. กด **ปิด Ticket** → บอทส่งบันทึกแชท (.txt) + สรุปโดย AI เข้า #ticket-log แล้วลบห้อง

## 📒 หน้าต่างสมุดความรู้ (สอนบอทเอง)
พอรัน `run.bat` แล้วบอทออนไลน์ เบราว์เซอร์จะเปิด **http://localhost:8787** ให้เอง (เปิดได้เฉพาะเครื่องที่รันบอท)
- **สิ่งที่บอทรู้** — ดู/ค้นหา/ปิดชั่วคราว/ลบ แหล่งความรู้ทั้งหมด
- **สอนบอทเพิ่ม** — เขียนโน้ตเอง, วางลิงก์เว็บ, ลากไฟล์ (.txt .md .pdf .docx .html .csv)
- **บอทดูแลห้องไหน** — ติ๊กเลือกห้อง: เรียนรู้ / เฝ้าดู (ช่วยคนที่มีปัญหา) / ตอบทุกข้อความ — ไม่ต้องแก้ config.yaml
- **บุคลิก** — เขียนว่าอยากให้บอทพูดแบบไหน
- **ลองคุยกับบอท** — ทดสอบก่อน ถ้าตอบผิดกด ✏️ สอนคำตอบที่ถูก

ใน Discord แอดมินใช้ `/teach`, `/learn-link`, `/learn-file` สอนบอทได้เหมือนกัน

## สอนบอทเพิ่ม (แบบไฟล์)
- แก้กฎในห้อง Discord → `/kb-sync` (หรือรอซิงก์อัตโนมัติทุก 6 ชม.)
- เพิ่ม/แก้ไฟล์ `.md` ในโฟลเดอร์ `knowledge/` (เช่น `server_info.md`, `faq.md`) → `/kb-reload`
- ถ้าบอทตอบผิด ให้เพิ่มคำถามนั้นพร้อมคำตอบที่ถูกลงใน `faq.md`

## ค่าใช้จ่าย API (คร่าวๆ)
- จ่ายตามการใช้งานที่ console.anthropic.com ตั้ง **วงเงินสูงสุดต่อเดือน** ได้ในหน้า Billing → Limits
- ตัวที่กินเครดิตมากสุดคือ `moderation.ai_check` (ส่งทุกข้อความให้ AI ตรวจ) ถ้าเซิฟคนเยอะ:
  เพิ่ม `min_length`, จำกัด `channel_ids` เฉพาะห้องแชทหลัก หรือปิดไว้
- บอทใช้ prompt caching กับคลังความรู้ ทำให้ถามซ้ำๆ ถูกลงมาก

## แก้ปัญหา
| อาการ | วิธีแก้ |
|---|---|
| บอทออนไลน์แต่ไม่ตอบ | ยังไม่เปิด **Message Content Intent** (ขั้นที่ 2.3) หรือ ID ห้องใน config ผิด |
| ไม่มี slash command | เชิญบอทใหม่โดยติ๊ก `applications.commands` / เช็ค `guild_id` |
| timeout/เตะไม่ได้ | ยศบอทต้องอยู่สูงกว่ายศคนนั้น |
| เช็คเซิฟไม่ได้ | เช็ค RconPort/รหัสใน Game.ini ตรงกับ .env/config และเซิฟเปิดอยู่ |
| ดู error | เปิดไฟล์ `logs/bot.log` |

## หมายเหตุเรื่อง RCON
RCON ของ Evrima เป็นโปรโตคอลเฉพาะของเกม รหัสคำสั่งตั้งค่าไว้ใน `rcon.codes`
ถ้าเกมอัปเดตแล้ว `/status` หรือ `/announce` เพี้ยน ให้ตรวจรหัสคำสั่งล่าสุดจากชุมชนผู้ทำเซิฟแล้วแก้ใน config ได้เลย ไม่ต้องแก้โค้ด

## โครงสร้างไฟล์
```
bot/main.py            ตัวบอทหลัก
bot/brain.py           สมอง AI (Claude + เครื่องมือ)
bot/rcon.py            เชื่อมเซิฟ The Isle Evrima
bot/cogs/qa.py         ตอบคำถาม
bot/cogs/tickets.py    ระบบ ticket
bot/cogs/moderation.py ดูแล Discord
bot/cogs/server.py     สถานะเซิฟ / ประกาศ
bot/cogs/knowledge.py  ซิงก์ความรู้
bot/cogs/community.py  ต้อนรับสมาชิก
knowledge/             ไฟล์ความรู้ของเซิฟ
data/state.json        สถานะ ticket (สร้างเอง)
```

## Running on a Maar box (TEST)

The clone lives at `C:\MaarBot`. Copy `.env` and `config.yaml` into it by hand (never commit them), then:

```
powershell -NoProfile -ExecutionPolicy Bypass -File deploy\install-task.ps1            # first install
git pull; powershell -NoProfile -ExecutionPolicy Bypass -File deploy\install-task.ps1 -Restart   # update
```

It runs as the SYSTEM task `MaarBot` (at boot, and again within a minute if it stops). Set
`panel.open_browser: false` in the box's `config.yaml`. Log: `logs\bot.log` (2 MB x 3).
