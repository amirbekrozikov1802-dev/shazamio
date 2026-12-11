# 🎵 Musiqa aniqlovchi Telegram bot — To'liq reja va Master Prompt

> Namuna: [@Tinglabot_app](https://t.me/Tinglabot_app) (Tingla Bot).
> Vazifa: foydalanuvchi Instagram / YouTube / TikTok havolasini yuboradi → bot videodagi musiqani **ovozidan (melodiya)** yoki **so'zlaridan (tekst)** aniqlab, qo'shiq nomi, ijrochisi va (imkon bo'lsa) MP3 / havolani qaytaradi.

---

## 1. Mahsulot tavsifi

| Narsa | Qiymat |
|---|---|
| Platforma | Telegram bot |
| Til | O'zbekcha (asosiy), ruscha, inglizcha |
| Kirish | IG / YT / TT havolasi, video fayl, audio, voice, video-note |
| Chiqish | Qo'shiq nomi, ijrochi, albom, yil, tinglash havolalari (Spotify / YouTube Music / Apple Music), ixtiyoriy MP3 |
| Aniqlash usuli | 1) Audio fingerprint → 2) Tekst (ASR) bo'yicha qidiruv → 3) Fallback |

### Asosiy imkoniyatlar (MVP)
1. `/start` — salomlashish, tilni tanlash
2. Havola yuborish → natija
3. Video / audio / voice fayl yuborish → natija
4. Natija tugmalari: **🎧 MP3 yuklab olish**, **🔗 Spotify**, **▶️ YouTube**, **📝 Tekst**, **🔁 Boshqa variant**
5. Qo'shiq nomi yozib qidirish (matn bo'yicha)

### Keyingi bosqich
- Tarix (`/history`), sevimlilar
- Guruhlarda ishlash (inline mode)
- Majburiy obuna (kanalga), reklama
- Premium (cheksiz so'rov), referal tizimi
- Admin panel + statistika + broadcast

---

## 2. Ishlash jarayoni (Pipeline)

```
Foydalanuvchi havola yuboradi
        │
        ▼
[1] Havolani tekshirish (SSRF himoyasi: faqat ruxsat etilgan domenlar + URL normalizatsiya, tracking parametrlarni tozalash)
        │
        ▼
[2] Keshni tekshirish (Redis/DB: canonical url_hash → natija) ── topildi ──► natijani qaytarish
        │ topilmadi
        ▼
[3] Metadata pre-check + Audio yuklab olish (yt-dlp: tik/shorts metadata tekshiruvi, max davomiylik cheklovi, faqat kerakli qism)
        │
        ▼
[4] ffmpeg: mono, 44.1 kHz WAV, loudnorm, 3 ta 20s bo'lak (boshi, o'rtasi, oxiri)
        │
        ▼
[5] Fingerprint orqali aniqlash (ACRCloud / AudD / shazamio) — har bir bo'lakda ketma-ket/konsensus
        │ topilmadi yoki ishonch past
        ▼
[6] ASR (OpenAI Whisper API yoki lokal faster-whisper small/base int8) → tekst → qidiruv (Genius / Musixmatch / iTunes)
        │ topilmadi
        ▼
[7] Fallback: "Topilmadi" + foydalanuvchiga maslahat (musiqasi aniqroq joyni yuboring)
        │
        ▼
[8] Natijani formatlash + tugmalar + keshga yozish
```

### Muhim qoidalar
- Audioni **butun** emas, **15–30 soniyalik bir nechta bo'lak** (boshi, o'rtasi, oxiri) qilib tekshiring — aniqlik oshadi.
- Voice (nutq) ustida musiqa bo'lsa: avval fingerprint, keyin ASR.
- Ishonch (confidence) pastligida (`< 0.6`) foydalanuvchiga "Ehtimol shu qo'shiqmi?" deb so'rang.

---

## 3. Texnologiya steki

| Qatlam | Tavsiya |
|---|---|
| Til | **Python 3.11+** |
| Bot kutubxona | **aiogram 3.x** (async) |
| Video/audio yuklash | **yt-dlp** (+ cookies IG uchun) |
| Audio ishlov | **ffmpeg / ffprobe** (async subprocess — Python 3.13+ da `pydub`/`audioop` muammosisiz) |
| Musiqa aniqlash | **ACRCloud** (pullik, eng aniq), **AudD** (arzon API), **shazamio** (norasmiy, bepul — beqaror bo'lishi mumkin) |
| Tekstdan aniqlash | **OpenAI Whisper API** (yengil VPS uchun tavsiya) yoki **faster-whisper** (`small`/`base`, `int8`) |
| Tekst qidiruv | Genius API, Musixmatch API, Google/Brave Search |
| Metadata | Spotify Web API, Deezer API, iTunes Search API |
| MP3 olish | YouTube'dan topib yt-dlp bilan (qarang: huquqiy eslatma) |
| Baza | **PostgreSQL** (SQLAlchemy / asyncpg) |
| Kesh/navbat | **Redis** + **Celery** yoki **arq** / **RQ** |
| Deploy | Docker + docker-compose, VPS (Hetzner / DigitalOcean / Contabo) |
| Monitoring | Sentry, Prometheus/Grafana yoki oddiy log + Telegram alert |
| Webhook | Nginx + Let's Encrypt (production), polling (dev) |

---

## 4. Loyiha tuzilmasi

```
tingla-clone/
├─ app/
│  ├─ bot/
│  │  ├─ main.py
│  │  ├─ handlers/
│  │  │  ├─ start.py
│  │  │  ├─ link.py          # URL qabul qilish
│  │  │  ├─ media.py         # video/audio/voice
│  │  │  ├─ search.py        # nom bo'yicha qidiruv
│  │  │  ├─ callbacks.py     # inline tugmalar
│  │  │  └─ admin.py
│  │  ├─ keyboards.py
│  │  ├─ middlewares/        # throttling, subscription check, i18n
│  │  └─ locales/            # uz.json, ru.json, en.json
│  ├─ services/
│  │  ├─ downloader.py       # yt-dlp
│  │  ├─ audio.py            # ffmpeg ishlovi, bo'laklash
│  │  ├─ recognizer/
│  │  │  ├─ base.py          # Recognizer interfeysi
│  │  │  ├─ acrcloud.py
│  │  │  ├─ audd.py
│  │  │  └─ shazam.py
│  │  ├─ asr.py              # Whisper
│  │  ├─ lyrics_search.py    # tekst bo'yicha qidiruv
│  │  ├─ metadata.py         # Spotify/Deezer/iTunes
│  │  └─ cache.py
│  ├─ db/
│  │  ├─ models.py
│  │  └─ repo.py
│  ├─ workers/               # Celery/arq tasklar
│  └─ config.py
├─ migrations/
├─ tests/
├─ Dockerfile
├─ docker-compose.yml
├─ .env.example
└─ README.md
```

---

## 5. Ma'lumotlar bazasi sxemasi

```sql
users(
  id BIGINT PK,              -- telegram user id
  username TEXT, first_name TEXT,
  lang TEXT DEFAULT 'uz',
  is_premium BOOL DEFAULT false,
  daily_limit INT DEFAULT 10,
  referrer_id BIGINT NULL,
  created_at TIMESTAMPTZ, last_active TIMESTAMPTZ,
  is_banned BOOL DEFAULT false
)

requests(
  id BIGSERIAL PK,
  user_id BIGINT REFERENCES users(id),
  source TEXT,               -- instagram | youtube | tiktok | file | voice | text
  url TEXT, url_hash TEXT,
  status TEXT,               -- pending | done | not_found | error
  method TEXT,               -- metadata | fingerprint | lyrics | manual
  track_id BIGINT NULL REFERENCES tracks(id),
  confidence REAL NULL,
  alternatives_json JSONB NULL, -- "Boshqa variant" tugmasi uchun
  error_message TEXT NULL,
  created_at TIMESTAMPTZ, duration_ms INT
)

tracks(
  id BIGSERIAL PK,
  title TEXT, artist TEXT, album TEXT, year INT,
  isrc TEXT UNIQUE NULL,
  spotify_url TEXT, youtube_url TEXT, apple_url TEXT, deezer_url TEXT,
  cover_url TEXT,
  tg_file_id TEXT NULL,      -- yuborilgan MP3 uchun Telegram file_id (qayta yuklamaslik uchun)
  lyrics_snippet TEXT NULL,
  lyrics_url TEXT NULL
)

url_cache(
  url_hash TEXT PK,
  track_id BIGINT REFERENCES tracks(id),
  confidence REAL,
  created_at TIMESTAMPTAMPTZ
)

channels(id BIGSERIAL PK, chat_id BIGINT UNIQUE, title TEXT, link TEXT, active BOOL DEFAULT true)  -- majburiy obuna
```

---

## 6. Bosqichma-bosqich reja (Roadmap)

### 🟢 1-bosqich — Tayyorgarlik (1 kun)
- [ ] @BotFather orqali bot yaratish, token olish
- [ ] Repo, virtual muhit, Docker, `.env`
- [ ] API kalitlar: ACRCloud / AudD, Spotify, Genius, (ixtiyoriy) OpenAI
- [ ] Serverga ffmpeg va yt-dlp o'rnatish

### 🟢 2-bosqich — MVP yadro (3–4 kun)
- [ ] aiogram bot skeleti, `/start`, til tanlash
- [ ] URL validatsiya va `yt-dlp` bilan audio yuklash (timeout, hajm cheklovi)
- [ ] ffmpeg bilan 20–30 soniyalik bo'laklar
- [ ] Bitta recognizer (masalan AudD yoki shazamio) ulash
- [ ] Natijani chiroyli formatda yuborish

### 🟡 3-bosqich — Aniqlikni oshirish (3–4 kun)
- [ ] Recognizer interfeysi + 2–3 provayder, ketma-ket urinish (fallback zanjiri)
- [ ] Whisper bilan ASR → tekst bo'yicha qidiruv
- [ ] Ishonch balli, "boshqa variant" tugmasi
- [ ] Kesh (Redis + DB), `tg_file_id` bilan MP3 qayta yuborish

### 🟡 4-bosqich — Barqarorlik (3 kun)
- [ ] Navbat (Celery/arq), worker'lar, parallel ishlov
- [ ] Rate-limit (foydalanuvchi boshiga), anti-spam
- [ ] Xatolarni boshqarish: private video, o'chirilgan post, region blok, uzun video
- [ ] Instagram uchun cookies / proxy strategiyasi

### 🔵 5-bosqich — Biznes funksiyalar (1 hafta)
- [ ] Majburiy obuna, referal, kunlik limit
- [ ] Admin panel: statistika, broadcast, ban
- [ ] Tarix, sevimlilar
- [ ] To'lov (Click / Payme / Telegram Stars) — premium uchun

### 🔴 6-bosqich — Production
- [ ] Webhook, Nginx, SSL
- [ ] Docker-compose deploy, avtomatik restart
- [ ] Sentry, log, uptime monitoring
- [ ] Zaxira (DB backup)
- [ ] Yuklama testi (100+ parallel so'rov)

---

## 7. Kod namunalari (boshlang'ich)

### yt-dlp bilan xavfsiz audio yuklash (cheklov + tozalash bilan)
```python
import asyncio, os, shutil, tempfile
import yt_dlp
from yt_dlp.utils import download_range_func

async def download_audio(url: str, max_seconds: int = 90) -> tuple[str, str, dict]:
    tmp = tempfile.mkdtemp(prefix="tingla_")
    opts = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(tmp, "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "socket_timeout": 15,
        "max_filesize": 80 * 1024 * 1024,
        "download_ranges": download_range_func(None, [(0, max_seconds)]),
        "force_keyframes_at_cuts": False,
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
    }
    def _run():
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            wav = next(f for f in os.listdir(tmp) if f.endswith(".wav"))
            return os.path.join(tmp, wav), tmp, info
    try:
        return await asyncio.to_thread(_run)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
```

### Recognizer interfeysi
```python
from dataclasses import dataclass
from abc import ABC, abstractmethod

@dataclass
class TrackResult:
    title: str
    artist: str
    album: str | None = None
    year: int | None = None
    confidence: float = 0.0
    links: dict | None = None
    cover_url: str | None = None

class Recognizer(ABC):
    @abstractmethod
    async def recognize(self, wav_path: str) -> TrackResult | None: ...
```

### Fallback zanjiri
```python
async def identify(wav_path: str) -> TrackResult | None:
    for rec in [acrcloud, audd, shazam]:          # fingerprint
        res = await rec.recognize(wav_path)
        if res and res.confidence >= 0.6:
            return res
    text = await whisper_transcribe(wav_path)      # ASR
    if text and len(text.split()) >= 5:
        return await lyrics_search(text)           # Genius / Musixmatch
    return None
```

---

## 8. Muhim texnik maslahatlar

1. **Instagram** eng murakkab: login/cookies talab qilishi, IP bloklanishi mumkin → proxy (residential) va cookies aylanishi kerak bo'ladi.
2. **TikTok**'da ko'pincha qo'shiq nomi metadata'da bor (`track`, `artist`) — yt-dlp `info` ichidan avval shuni tekshiring, bu eng tez va bepul yo'l.
3. **YouTube**'da ham video tavsifi/`music` bo'limi (`info["track"]`, `info["artist"]`) tekshirilsin.
4. Telegram bot orqali **fayl limiti**: yuklab olish 20 MB, yuborish 50 MB (o'z Bot API server bilan 2 GB gacha).
5. Bir xil havola uchun qayta ishlamang — `url_hash` bo'yicha kesh.
6. Og'ir ishlar (yuklash, ASR) bot handler ichida emas, **worker**da bajarilsin; foydalanuvchiga "⏳ Qidiryapman..." xabari va keyin tahrirlash.
7. Uzbek qo'shiqlari uchun: Shazam/ACRCloud bazasida kam bo'lishi mumkin → o'zbek ASR (`OpenAI Whisper API` yoki lokal `faster-whisper` `small`/`base` modeli `int8` kvantizatsiyada — 4 GB RAM VPS uchun `large-v3` xotirani to'ldirib yuboradi!) va lokal tekst bazasi aniqlikni oshiradi.
8. Qo'shimcha: o'zingizning **fingerprint bazangiz** (Chromaprint / Dejavu / AcoustID) bilan o'zbek qo'shiqlarini qo'shib borish — raqobat ustunligi.
9. **Telegram UI cheklovi**: "⏳ Qidiryapman..." matnli xabarini rasm (`cover_url`) ga to'g'ridan-to'g'ri `edit_message_text` qilib bo'lmaydi. Muqova bilan yuborish uchun status xabarini o'chirib `send_photo` qilish (yoki rasm bo'lmasa `edit_message_text` qilish) kerak.
10. **Callback data limiti**: Telegram `callback_data` maksimal 64 bayt bo'lishi shart — shuning uchun tugmalarda faqat qisqa ID (`mp3:123`, `alt:45:1`) ishlatiladi.

---

## 9. Huquqiy va xavfsizlik eslatmalari

- MP3 yuklab berish mualliflik huquqiga tegishi mumkin. Xavfsiz yo'l: asosiy funksiya sifatida **aniqlash + legal havolalar** (Spotify, YouTube Music, Apple Music) berish; MP3 funksiyasi bo'lsa, huquqiy xavfni o'zingiz baholang.
- Platformalar (Instagram, TikTok, YouTube) shartlari avtomatik yuklashni cheklashi mumkin.
- Token va API kalitlarni faqat `.env`da saqlang, gitga qo'ymang.
- Foydalanuvchi ma'lumotlari (ID, tarix) uchun maxfiylik siyosatini yozing.
- Havolalarni tekshiring (SSRF'dan himoya: faqat ruxsat etilgan domenlar).

---

## 10. Taxminiy xarajatlar (oyiga)

| Xizmat | Narx (taxminiy) |
|---|---|
| VPS (4 GB RAM, 2 vCPU) | $10–20 |
| Whisper GPU yoki API | $0–50 (hajmga qarab) |
| AudD / ACRCloud | $0–100+ (so'rov soniga qarab) |
| Proxy (Instagram uchun) | $10–50 |
| Domen + SSL | ~$1 |

---

## 11. 🤖 MASTER PROMPT (AI kod yordamchisiga — Claude Code / Cursor / ChatGPT uchun)

> Quyidagini to'liq nusxalab yuboring.

```text
Sen senior Python backend dasturchisan. Menga Telegram bot yozib ber.

## MAQSAD
Foydalanuvchi Instagram, YouTube yoki TikTok video havolasini (yoki video/audio/voice faylni) yuboradi.
Bot videodagi musiqani melodiyasi (audio fingerprint) yoki qo'shiq so'zlari (ASR + tekst qidiruv) orqali aniqlab,
qo'shiq nomi, ijrochisi, albomi, yili, muqovasi va tinglash havolalarini (Spotify, YouTube Music, Apple Music) qaytaradi.
Namuna sifatida @Tinglabot_app botidan ilhomlan.

## TEXNIK TALABLAR
- Python 3.11+, aiogram 3.x (async), polling (dev) va webhook (prod) rejimi
- Audio yuklash: yt-dlp (faqat audio, max 60 soniya, max 80 MB), ffmpeg bilan mono WAV 44.1kHz
- Audioni 20–30 soniyalik 3 ta bo'lakka (boshi/o'rtasi/oxiri) bo'l va har birini tekshir
- Musiqa aniqlash: Recognizer abstrakt interfeysi + AudD, ACRCloud va shazamio uchun implementatsiyalar.
  Fallback zanjiri: avval yt-dlp metadata (track/artist), keyin fingerprint, keyin faster-whisper (language avtomatik, o'zbek uchun "uz")
  orqali tekst olib Genius/Musixmatch'dan qidirish.
- Confidence < 0.6 bo'lsa foydalanuvchidan "Shu qo'shiqmi?" deb tasdiq so'ra va "Boshqa variant" tugmasini ber.
- Metadata boyitish: Spotify Web API / Deezer / iTunes Search orqali muqova va havolalar.
- Baza: PostgreSQL (SQLAlchemy 2 async) — users, requests, tracks, url_cache, channels jadvallari.
- Kesh va navbat: Redis + arq (yoki Celery). Og'ir ishlar worker'da bajarilsin.
- URL kesh: url_hash bo'yicha, bir xil havola qayta ishlanmasin.
- Telegram file_id orqali yuborilgan MP3'ni qayta yuklamaslik.
- Throttling middleware (foydalanuvchi boshiga daqiqasiga 5 so'rov), kunlik limit (10), majburiy obuna middleware (ixtiyoriy).
- i18n: uz (default), ru, en — JSON lokalizatsiya fayllari.
- Xatolar: private/o'chirilgan video, region blok, uzun video, timeout, API limit — hammasi uchun
  foydalanuvchiga tushunarli o'zbekcha xabar.
- Admin buyruqlari: /stats, /broadcast, /ban, /unban (faqat ADMIN_IDS).
- Logging (structlog), Sentry integratsiyasi.
- Docker + docker-compose (bot, worker, postgres, redis), .env.example, README.

## LOYIHA TUZILMASI
app/bot/{main.py, handlers/, keyboards.py, middlewares/, locales/}
app/services/{downloader.py, audio.py, recognizer/, asr.py, lyrics_search.py, metadata.py, cache.py}
app/db/{models.py, repo.py}, app/workers/, app/config.py, migrations/ (alembic), tests/

## FOYDALANUVCHI TAJRIBASI (UX)
1. /start → salom + til tanlash tugmalari
2. Havola kelsa → "⏳ Qidiryapman..." xabari, tugagach shu xabarni natija bilan tahrirlash
3. Natija formati:
   🎵 <b>Nomi</b>
   👤 Ijrochi
   💿 Albom • Yil
   Tugmalar: [🎧 MP3] [Spotify] [YouTube] [📝 Tekst] [🔁 Boshqa variant]
4. Topilmasa: "😔 Topa olmadim. Musiqasi aniq eshitiladigan joyini yuboring."

## ISHLASH TARTIBI
1. Avval loyiha tuzilmasi va barcha fayllar ro'yxatini ko'rsat.
2. Keyin bosqichma-bosqich (config → db → services → handlers → workers → docker) to'liq ishlaydigan kod yoz.
3. Har bir servisga unit test (pytest) yoz; tashqi API'lar mock qilinsin.
4. Oxirida ishga tushirish bo'yicha qadam-baqadam yo'riqnoma ber.
5. Kodni tozalik, type hints va docstring bilan yoz. Hech qanday kalit/tokenni kodga yozma — faqat .env.

Avval savollaring bo'lsa, eng ko'pi 5 ta qisqa savol ber, keyin ishni boshla.
```

---

## 12. Tekshiruv ro'yxati (Launch checklist)

- [ ] 3 ta platformadan 20+ test havola bilan sinov (IG, YT, TT)
- [ ] Shovqinli, nutq ustida musiqa bor videolar bilan sinov
- [ ] O'zbek, rus, ingliz qo'shiqlari bilan aniqlik o'lchovi
- [ ] Limit va anti-spam ishlayaptimi
- [ ] Xato holatlarida bot qulamayaptimi
- [ ] Backup va monitoring sozlangan
- [ ] Maxfiylik siyosati va /help matni tayyor

- [ ] Reklama kanali (@yourbot_news) va admin aloqa (@yourbot_admin) ochilgan

---

**Maslahat:** avval 2–3 bosqichgacha MVP chiqarib, 50–100 ta foydalanuvchida sinab ko'ring, keyin biznes funksiyalarni qo'shing.
