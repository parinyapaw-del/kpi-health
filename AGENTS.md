# AGENTS.md — กติกาสำหรับ AI ที่ทำงานใน repo นี้ (Claude Code / Codex / อื่น ๆ)

ภาพรวมระบบ คำสั่ง และโครงสร้าง repo อยู่ใน [README.md](README.md) — ไฟล์นี้เก็บเฉพาะ **วิธีทำงาน** และ **บทเรียนที่ไม่เห็นจากโค้ด**

## 1. ทำงานบน cloud เท่านั้น (ตั้งแต่ 2026-12-16)

- ไม่มี checkout ของ repo นี้บนเครื่องของ Save แล้ว · งานโค้ดทำใน cloud session (Claude Code on the web / Codex cloud) ที่ clone จาก GitHub
- เริ่มทุกงานจาก `origin/main` ล่าสุด (bot commit ข้อมูลทุกเสาร์ — ฐานเก่าจะชนกัน) · แตก branch → เปิด PR → Save merge · **ห้าม push ตรง `main`** (มีแค่ workflow `update-data` ที่ commit ข้อมูลเข้า `main` เอง)
- ชื่อ branch อะไรก็ได้ (เช่น `claude/...` ที่ cloud session ตั้งให้เอง) · ถ้า `gh pr create` ใช้ไม่ได้ใน session ให้เปิด PR ด้วย `gh api repos/parinyapaw-del/kpi-health/pulls -f head=<branch> -f base=main -f title=... -f body=...`
- อ้างไฟล์ด้วย path ใน repo เสมอ ไม่ใช้ path บนเครื่องใคร
- ก่อนขอ merge ต้องผ่าน check ใน PR:
  - `test` ([.github/workflows/test.yml](.github/workflows/test.yml)) = `python3 -m unittest discover -s tests` + `python3 scripts/kpi.py verify --site angthong` (offline, ไม่ยิง API) — รันเองใน session ได้ด้วยคำสั่งเดียวกัน · ผ่าน = `0 hard error(s)` + exit 0 · บรรทัด `WARN` จำนวนมาก (API ≠ Excel HDC เพราะ Excel snapshot เก่ากว่าข้อมูล API) **เป็นเรื่องปกติ อย่าพยายามแก้ให้หาย**
  - `Cloudflare Pages` = preview ของ branch นั้น ใช้ดูหน้าเว็บแทนการเปิด server ในเครื่อง · **ใช้ลิงก์จาก check ใน PR เป็นหลัก** (รูปแบบ `https://<branch>.kpi-health.pages.dev` โดย `/` ในชื่อ branch กลายเป็น `-` และชื่อยาวอาจถูกตัด เช่น `cloud/ready` → `cloud-ready.kpi-health.pages.dev`)
- ดูหน้าเว็บก่อน push (ใน session): `python3 -m http.server 8787 --directory site` (= config `site` ใน `.claude/launch.json`) แล้วเปิดด้วย Playwright/Chromium ที่มีใน cloud session · หน้าเว็บโหลด Chart.js จาก `cdnjs.cloudflare.com` → network ของ environment ต้องอนุญาต host นี้ (ไม่งั้นขึ้น "โหลด Chart.js ไม่สำเร็จ") · `/api/*` (Pages Functions ใน `functions/`: admin, config, สถิติ) ใช้ไม่ได้ใน server นี้ (404/501 เป็นปกติ) → ทดสอบส่วนนั้นบน preview ของ PR เท่านั้น
- ทดสอบ pipeline จริง (ยิง API) ทำผ่าน GitHub → Actions → **update-data** → Run workflow เท่านั้น และไม่บ่อย (ดู §3)
- ไฟล์ Excel จาก HDC: Save อัปโหลดผ่านหน้า GitHub (Add file → Upload) ลง `data/excel_reference/<dspm|coverage>/<ปี>/<YYYY-MM-DD>/` ใน branch แล้วเปิด PR (กติกาโฟลเดอร์: README §1)

## 2. Notion

- หน้า project: **Web: kpi-health** — https://app.notion.com/p/40dbea6dc3ac81e99c5edd692c06a8ab (เป้าหมาย การตัดสินใจ สถานะ งานถัดไปอยู่ที่นั่น; repo + commit = หลักฐาน implement)
- ก่อนเขียน Notion ให้อ่าน AI working agreement: https://www.notion.so/415bea6dc3ac8120a959fcf65de60e09 · log รูปแบบ `YYYY-MM-DD (Claude Code|Codex): …`
- session ที่ไม่มี Notion connector: ไม่ต้องเขียน Notion — ใส่บรรทัด log ที่ควรลงไว้ท้ายคำอธิบาย PR แล้วบอก Save ให้ลงต่อ (หรือสั่ง AI ที่มี connector)

## 3. บทเรียนที่ต้องรู้ก่อนแก้

**Repo นี้เป็น public** — ห้ามใส่อีเมลผู้ดูแล, ข้อมูลส่วนบุคคล, token หรือ secret ลงไฟล์/commit ใด ๆ · รายชื่อผู้ดูแลอยู่ใน Cloudflare (KV `admins` / env `ADMIN_EMAILS`) เท่านั้น

**MOPH Open Data API** (`scripts/loaders/moph_api.py`)
- HTTP 429 = โควตา **ที่แชร์กับคนทั้งประเทศ** (`x-ratelimit-limit: 10`/60 วิ) ไม่ใช่จำนวน request ของเรา → รอ ≥ `x-ratelimit-reset` + 1 วิ (`THROTTLE_BACKOFF`) · ห้ามยิงขนาน · เลี่ยงนาที 00:00 UTC (cron จึงเป็น 00:17)
- repo `primary-care-health` ใช้ API เดียวกัน — อย่าสั่งรอบ national ซ้อนกับ workflow ของ repo นั้น
- API บางจังหวัดส่งจำนวนแถว ≠ `total` ซ้ำ ๆ (ปัญหาฝั่ง API) → pipeline ดึงซ้ำแล้วคงข้อมูลชุดก่อน (stale, ไม่เกิน 10 จังหวัด/ปี) · ห้ามรับข้อมูลที่ขาดว่าครบ และห้ามลดความเข้มของการตรวจเพื่อให้ผ่าน
- run ล้ม: อ่าน log ของ step ที่ล้มก่อน · exit 1 หลัง `[units]` = ทะเบียน GIS · exit 2 = ดึง API ล้ม (522/404/429) → ส่วนใหญ่แค่สั่ง run ใหม่ภายหลัง · ทะเบียน GIS มัก timeout จาก GitHub runner (หน่วยนั้นใช้ fallback แล้วลองใหม่รอบหน้าเอง)

**ตัวเลขเทียบ HDC**
- DSPM ระดับประเทศ/เขต จาก API ต่างจาก Excel HDC 0.1–3% (สองทิศทาง แม้ปีที่ปิดแล้ว) — **Save ตัดสินใจ 2026-09-30 ให้ใช้ API ทุกระดับ** · verify ถือเป็น warning · อย่าเสนอกลับไปใช้ Excel ถ้าไม่ได้ถูกถาม
- ระดับอำเภอ/ตำบล HDC จัดกลุ่มตาม **ที่ตั้งของหน่วยบริการในตารางของ HDC เอง**: `data/lookup/units.json` = `overrides` (ยืนยันจาก Excel ตำบล, ชนะ) > ทะเบียน GIS > fallback (นับเป็น INFERRED) · ห้ามกลับไปจัดตาม areacode · หลักฐานใหม่ให้เพิ่มเป็น `overrides` ห้ามแก้ตัวเลข · 3 หน่วยนนทบุรี (41609, 41804, 41833) HDC ไม่นับที่ไหนเลย ยังไม่ได้ข้อสรุป (Excel อยู่ใน `data/excel_reference/_unresolved/`, รายละเอียด `docs/UNIT_LOCATION_HDC_2569.md`)

**Cloudflare**
- D1 ฟรี (เขียน 100k แถว/วัน) **แชร์ทั้ง account กับเว็บอื่นของ Save** · `kpi-health-hits` ใช้น้อยมาก · ห้ามเพิ่มการเขียน D1 ต่อ request แบบลบ-แล้ว-เขียนใหม่ · ห้ามอัปเกรดเป็น paid โดยไม่ถาม Save

**ไฟล์ที่ repo อื่นสำเนาไป** — `primary-care-health` ซิงก์ `scripts/loaders/moph_api.py`, `data/lookup/areas.json`, `data/lookup/units.json` จาก repo นี้ (และ `scripts/build_lookup.py` เป็น fork ที่ port ด้วยมือ) → แก้ไฟล์เหล่านี้แล้วให้บอก Save ว่าต้องซิงก์ฝั่งโน้นด้วย (README §5)

**Phase 3** (ตัวชี้วัดเชื่อม DSPM×Coverage) รอ HDC ออกตาราง — เมื่อ Save ให้ชื่อตาราง เริ่มที่ `web_spec_phase3.md` §8 step 0 (เติม §3 U1–U10 ก่อนเขียนโค้ด) ไม่ต้อง grilling ใหม่
