# 🎵 Tingla Bot — Musiqa Aniqlovchi Telegram Bot & Shazam Admin Panel

Instagram, YouTube, TikTok havolalari hamda video/audio/voice fayllardan musiqani aniqlovchi (`@Tinglabot_app` uslubidagi) Telegram bot va uning **Web Admin Paneli**.

## ✨ Asosiy imkoniyatlar
- **SSRF-xavfsiz URL tekshiruv va keshlash**: Instagram, YouTube, TikTok havolalaridan tracking parametrlarni (`?igsh=`, `?si=`, `utm_*`) tozalab `url_hash` bo'yicha keshlaydi.
- **Ko'p bosqichli aniqlash (Pipeline)**:
  1. Platforma metadata (`track`, `artist`) tekshiruvi
  2. `ffmpeg` bilan 3 ta 20 soniyalik bo'lak (boshi, o'rtasi, oxiri)
  3. Fingerprint zanjiri: **ACRCloud → AudD → Shazamio**
  4. **ASR + Tekst qidiruv**: OpenAI Whisper API yoki lokal `faster-whisper` → Lokal o'zbek qo'shiqlari bazasi + Genius + Musixmatch
  5. **Metadata boyitish**: iTunes, Deezer, Spotify orqali muqova (`cover_url`), albom, yil va tinglash havolalari
- **Telegram UX**: `⏳ Qidiryapman...`, muqovali natija, `🎧 MP3` (`tg_file_id` keshli), `📝 Tekst`, `🔁 Boshqa variant`, `/history`, `/lang` (`uz`/`ru`/`en`).
- **Shazam Web Admin Panel** (`FastAPI + Tailwind`):
  - Real-time statistika, muvaffaqiyat foizi, provayderlar holati
  - Topilmagan so'rovlarga **1-bosishda trek biriktirish & keshlash**
  - O'zbek qo'shiqlari va tekstlar katalogi (CRUD)
  - URL kesh boshqaruvi, foydalanuvchilar (Premium/Ban/Limit), majburiy obuna kanallari, segmentli Broadcast, va Instagram `cookies.txt` yuklash.

---

## 🚀 Deploy qilish (Docker Compose — Tavsiya etiladi)

### 1. Tayyorgarlik (VPS Ubuntu/Debian)
```bash
sudo apt update && sudo apt install -y docker.io docker-compose-plugin
```

### 2. `.env` faylini tekshirish va sozlash
`.env` fayli yaratilgan. Production'ga chiqarishdan oldin albatta quyidagilarni yangilang:
- `ADMIN_IDS` — o'zingizning Telegram ID raqamingiz (masalan `123456789`)
- `ADMIN_PASSWORD` — kuchli parol qo'ying
- `ADMIN_SECRET_KEY` — tasodifiy uzun kalit
- Ixtiyoriy API kalitlar: `ACRCLOUD_*`, `AUDD_API_TOKEN`, `OPENAI_API_KEY`, `GENIUS_API_TOKEN`, `SPOTIFY_*`

> ⚠️ **Xavfsizlik eslatmasi**: `.env` faylini hech qachon gitga yuklamang. Agar bot tokeningiz ochiq chatda yuborilgan bo'lsa, `@BotFather` orqali `/revoke` qilib yangi token olish tavsiya etiladi.

### 3. Ishga tushirish
```bash
docker compose up -d --build
```

Xizmatlar holatini tekshirish:
```bash
docker compose ps
docker compose logs -f bot worker admin
```

- **Admin Panel**: `http://SERVER_IP:8000` (kirish: `.env` dagi `ADMIN_USERNAME` / `ADMIN_PASSWORD`)
- **Bot**: `BOT_MODE=polling` holatida darhol ishlaydi.

### 4. Production Webhook + HTTPS (Nginx + Certbot)
1. Domen A-yozuvini server IP ga yo'naltiring (`bot.example.com`).
2. `deploy/nginx.conf.example` namunasidan foydalanib Nginx sozlang va `certbot --nginx -d bot.example.com` bajaring.
3. `.env` da `BOT_MODE=webhook`, `WEBHOOK_BASE_URL=https://bot.example.com`, `ADMIN_ROOT_PATH=/admin` deb belgilang va qayta ishga tushiring:
```bash
docker compose up -d --force-recreate bot admin
```

---

## 🧪 Testlarni ishga tushirish (Lokal)
```bash
pip install -r requirements.txt pytest pytest-asyncio aiosqlite
pytest -v
```
# shazamio
