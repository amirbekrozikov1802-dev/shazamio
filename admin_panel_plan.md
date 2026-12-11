# 🛠️ Tingla Bot — Admin Panel (Web + Telegram) To'liq Reja

> Maqsad: Musiqa aniqlovchi (Shazam-klon) Telegram botni boshqarish, aniqlash sifatini (ayniqsa o'zbek qo'shiqlari bo'yicha) oshirish, kesh va xatoliklarni nazorat qilish, foydalanuvchilar, obunalar va broadcast'larni boshqarish uchun yagona **Web Admin Panel** + **Telegram Admin buyruqlari**.

---

## 1. Nima uchun oddiy CRUD emas, "Shazam-yo'naltirilgan" Admin Panel?

Oddiy bot admin panellari faqat foydalanuvchi soni va broadcast bilan cheklanadi. Musiqa aniqlovchi botda esa asosiy og'riqli nuqtalar quyidagilar:
1. **Topilmagan qo'shiqlar (`not_found`)** — ayniqsa o'zbekcha treklar Shazam/ACRCloud bazasida yo'q bo'ladi. Admin bitta tugma bilan shu `url_hash` ga to'g'ri trekni bog'lab qo'ysa, keyingi barcha foydalanuvchilar keshdan darhol natija oladi.
2. **Lokal o'zbekcha qo'shiqlar va tekstlar bazasi** — Admin Panel orqali qo'shilgan treklar va `lyrics_snippet` lar botning `lyrics_search` zanjirida **lokal qidiruv manbai** sifatida ishlaydi.
3. **Instagram cookies / yuklash xatolari** — Instagram tez-tez cookies yangilashni talab qiladi; SSH qilmasdan turib Admin Paneldan `cookies.txt` yuklash va servislar sog'lig'ini ko'rish vaqtni tejaydi.
4. **Noto'g'ri kesh (`url_cache`)** — noto'g'ri aniqlangan havola keshini tozalash yoki almashtirish imkoniyati.

---

## 2. Arxitektura va Texnologiya steki

| Qatlam | Tanlov | Sababi |
|---|---|---|
| Backend | **FastAPI** (async) | Tez, Pydantic config va SQLAlchemy async bilan bir xil kod bazasini ulashadi |
| Frontend | **Jinja2 + Tailwind CSS + HTMX** | Node.js build talab qilmaydi, Docker imiji yengil, tezkor SSR UI |
| Autentifikatsiya | Signed Cookie Session (`itsdangerous`) + CSRF himoya | Login rate-limit, `HttpOnly`, `SameSite=Lax`, xavfsiz parol tekshiruvi |
| Baza & Kesh | **PostgreSQL (asyncpg)** + **Redis** | Bot va Worker bilan umumiy baza |
| Fon vazifalari | **arq** worker | Broadcast xabarlarini Telegram limitini buzmasdan (~25 msg/s) tarqatish |
| Reverse Proxy | **Nginx** + SSL | Bot webhook (`/webhook`) va Admin Panel (`/admin` yoki alohida domen) bitta serverda |

---

## 3. Funksional Modullar

### 3.1. Dashboard (`/`)
- **KPI kartochkalar**: Jami foydalanuvchilar, bugungi faol (DAU), jami so'rovlar, aniqlash muvaffaqiyat foizi (`done / total`), o'rtacha ishlov vaqti (`duration_ms`).
- **Usullar statistikasi**: `metadata`, `fingerprint`, `lyrics`, `manual` kesimida taqsimot.
- **Tizim holati (Health)**: PostgreSQL, Redis, Arq navbat uzunligi, faol recognizer provayderlari, Instagram `cookies.txt` mavjudligi.
- **So'nggi topilmagan / xato so'rovlar**: Tezkor "Trek biriktirish" tugmasi bilan.

### 3.2. So'rovlar va Diagnostika (`/requests`)
- Status (`pending`, `done`, `not_found`, `error`), manba (`instagram`, `youtube`, `tiktok`, `file`, `voice`, `text`) va usul bo'yicha filtr.
- Xatolik sababini (`error_message`) ko'rish.
- **1-bosishda tuzatish ("Bind Track")**: Topilmagan yoki xato aniqlangan `url_hash` uchun trek tanlash/yaratish va `url_cache` ga yozish.

### 3.3. Treklar va O'zbek Qo'shiqlari Bazasi (`/tracks`)
- Qo'shiqlarni qo'shish, tahrirlash, o'chirish, qidirish (nomi, ijrochi, ISRC).
- Maydonlar: `title`, `artist`, `album`, `year`, `isrc`, `spotify_url`, `youtube_url`, `apple_url`, `deezer_url`, `cover_url`, `lyrics_snippet`, `lyrics_url`, `tg_file_id`.
- `tg_file_id` ni tozalash (agar eski MP3 fayl buzilgan bo'lsa).
- **Lokal qidiruv integratsiyasi**: `lyrics_snippet` maydonidagi matn Whisper/matn qidiruvi orqali avtomatik qidiriladi.

### 3.4. URL Kesh Boshqaruvi (`/cache`)
- Keshlangan havolalarni (`url_hash`, trek, confidence, sana) ko'rish.
- Noto'g'ri kesh yozuvini bitta tugmada o'chirish.

### 3.5. Foydalanuvchilar (`/users`)
- Telegram ID, username yoki ism bo'yicha qidirish.
- Premium statusini yoqish/o'chirish, kunlik limitni (`daily_limit`) o'zgartirish, ban/unban qilish.

### 3.6. Majburiy Obuna Kanallari (`/channels`)
- Kanal qo'shish (`chat_id`, `title`, `link`), faollashtirish/o'chirish, o'chirib tashlash.
- Bot middleware avtomatik ravishda faol kanallarga obunani tekshiradi.

### 3.7. Broadcast — Xabar Tarqatish (`/broadcast`)
- Segment tanlash: Barcha faol foydalanuvchilar, faqat oddiy (free), yoki faqat Premium.
- HTML formatlash + ixtiyoriy inline havola tugmasi.
- `arq` worker orqali asinxron yuborish (Telegram `RetryAfter` va bloklagan foydalanuvchilarni xavfsiz o'tkazib yuborish).

### 3.8. Sozlamalar va Cookies (`/settings`)
- Faol API provayderlar statusi (kalitlar yashirin holda).
- Instagram `yt-dlp` uchun `cookies.txt` faylini veb interfeysdan yuklash/yangilash.

---

## 4. Xavfsizlik Talablari

1. Parol ochiq holda saqlanmaydi; `.env` dagi `ADMIN_PASSWORD` bilan doimiy vaqtli taqqoslash (`hmac.compare_digest`) + imzolangan session cookie (`SECRET_KEY`).
2. Login sahifasida brute-force himoyasi (Redis orqali IP boshiga daqiqasiga max 5 urinish).
3. Barcha POST formalarda CSRF token tekshiruvi.
4. Production'da `ADMIN_USERNAME` va kuchli `ADMIN_PASSWORD` majburiy, Nginx orqali HTTPS + IP cheklovi (tavsiya).
5. Telegram bot ichida ham tezkor buyruqlar saqlanadi: `/stats`, `/ban`, `/unban`, `/premium`, `/broadcast`.
