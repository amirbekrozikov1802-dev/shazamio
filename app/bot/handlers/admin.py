"""Telegram admin panel (/admin, /stats, /ban, /unban, /premium, /addtrack, /broadcast)."""

from html import escape
import math

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from arq.connections import ArqRedis

from app.config import Settings
from app.db.repo import (
    get_dashboard_stats,
    list_all_channels,
    list_requests,
    list_tracks,
    set_user_ban,
    set_user_premium,
    upsert_track,
)
from app.db.session import get_session

router = Router(name="admin")


class IsAdminFilter(BaseFilter):
    async def __call__(self, event: Message | CallbackQuery, settings: Settings) -> bool:
        return bool(event.from_user and event.from_user.id in settings.admin_ids)


def _admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Statistika", callback_data="adm:stats"),
                InlineKeyboardButton(text="🎵 Qo'shiqlar", callback_data="adm:tracks:1"),
            ],
            [
                InlineKeyboardButton(text="😔 Topilmaganlar", callback_data="adm:missed"),
                InlineKeyboardButton(text="📢 Kanallar", callback_data="adm:channels"),
            ],
            [
                InlineKeyboardButton(text="🌐 Web Admin & Buyruqlar", callback_data="adm:help"),
            ],
        ]
    )


async def _render_stats_text() -> str:
    async with get_session() as session:
        stats = await get_dashboard_stats(session)

    methods_txt = ", ".join(f"{k}: {v}" for k, v in stats["methods"].items()) or "—"
    sources_txt = ", ".join(f"{k}: {v}" for k, v in stats["sources"].items()) or "—"
    return (
        "📊 <b>Tingla Bot Statistikasi</b>\n\n"
        f"👥 Jami foydalanuvchilar: <b>{stats['total_users']}</b> (24h faol: {stats['dau']})\n"
        f"⭐ Premium: <b>{stats['premium_users']}</b>\n"
        f"🎵 Bazadagi treklar: <b>{stats['total_tracks']}</b>\n"
        f"⚡ Keshlangan havolalar: <b>{stats['total_cache']}</b>\n\n"
        f"🔎 Jami so'rovlar: <b>{stats['total_requests']}</b>\n"
        f"✅ Topilgan: <b>{stats['done_requests']}</b> ({stats['success_rate']}%)\n"
        f"😔 Topilmagan: <b>{stats['not_found_requests']}</b>\n"
        f"⚠️ Xatolar: <b>{stats['error_requests']}</b>\n"
        f"⏱ O'rtacha vaqt: <b>{stats['avg_duration_ms']} ms</b>\n\n"
        f"🧭 Usullar: {escape(methods_txt)}\n"
        f"📥 Manbalar: {escape(sources_txt)}"
    )


@router.message(Command("admin"), IsAdminFilter())
async def cmd_admin(message: Message) -> None:
    await message.answer(
        "🛠️ <b>Shazam Bot Admin Paneli</b>\nKerakli bo'limni tanlang:",
        reply_markup=_admin_menu_kb(),
        parse_mode="HTML",
    )


@router.message(Command("admin"))
async def cmd_admin_denied(message: Message) -> None:
    await message.answer("⛔ Sizda admin huquqi yo'q.")


@router.callback_query(F.data == "adm:menu", IsAdminFilter())
async def cb_admin_menu(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            "🛠️ <b>Shazam Bot Admin Paneli</b>\nKerakli bo'limni tanlang:",
            reply_markup=_admin_menu_kb(),
            parse_mode="HTML",
        )


@router.callback_query(F.data == "adm:stats", IsAdminFilter())
async def cb_admin_stats(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            await _render_stats_text(),
            reply_markup=_admin_menu_kb(),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("adm:tracks:"), IsAdminFilter())
async def cb_admin_tracks(callback: CallbackQuery) -> None:
    if not callback.data or not callback.message:
        return
    page_str = callback.data.split(":")[-1]
    page = max(1, int(page_str)) if page_str.isdigit() else 1
    limit = 5
    offset = (page - 1) * limit

    async with get_session() as session:
        tracks, total = await list_tracks(session, limit=limit, offset=offset)

    total_pages = max(1, math.ceil(total / limit))
    lines = [f"🎵 <b>Bazadagi qo'shiqlar</b> ({page}/{total_pages}-sahifa, jami {total} ta):\n"]
    for t_item in tracks:
        lines.append(f"• #{t_item.id} <b>{escape(t_item.artist)}</b> — {escape(t_item.title)}")
    if not tracks:
        lines.append("Hozircha treklar yo'q.")

    nav: list[InlineKeyboardButton] = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"adm:tracks:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page}/{total_pages}", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"adm:tracks:{page + 1}"))

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            nav,
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="adm:menu")],
        ]
    )
    await callback.answer()
    await callback.message.edit_text("\n".join(lines), reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "adm:missed", IsAdminFilter())
async def cb_admin_missed(callback: CallbackQuery) -> None:
    if not callback.message:
        return
    async with get_session() as session:
        missed, total = await list_requests(session, status="not_found", limit=8)

    lines = [f"😔 <b>Topilmagan so'rovlar</b> (jami {total} ta):\n"]
    for r in missed:
        lines.append(f"• #{r.id} [{escape(r.source)}] {escape((r.url or 'fayl')[:60])}")
    if not missed:
        lines.append("Hozircha topilmagan so'rovlar yo'q 🎉")

    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Orqaga", callback_data="adm:menu")]]
    )
    await callback.answer()
    await callback.message.edit_text("\n".join(lines), reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "adm:channels", IsAdminFilter())
async def cb_admin_channels(callback: CallbackQuery) -> None:
    if not callback.message:
        return
    async with get_session() as session:
        channels = await list_all_channels(session)

    lines = ["📢 <b>Majburiy obuna kanallari:</b>\n"]
    for ch in channels:
        st = "✅" if ch.active else "⏸️"
        lines.append(f"{st} <b>{escape(ch.title)}</b> (<code>{ch.chat_id}</code>)")
    if not channels:
        lines.append("Kanallar qo'shilmagan. Web Admin Paneldan qo'shishingiz mumkin.")

    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Orqaga", callback_data="adm:menu")]]
    )
    await callback.answer()
    await callback.message.edit_text("\n".join(lines), reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "adm:help", IsAdminFilter())
async def cb_admin_help(callback: CallbackQuery, settings: Settings) -> None:
    if not callback.message:
        return
    text = (
        "🌐 <b>Web Admin Panel va Buyruqlar</b>\n\n"
        f"• Web Panel: <code>http://localhost:{settings.admin_port}</code>\n"
        f"• Ruxsat etilgan Admin ID: <code>{', '.join(str(x) for x in settings.admin_ids)}</code>\n\n"
        "<b>Telegram buyruqlari:</b>\n"
        "/admin — Admin menyu\n"
        "/stats — Statistika\n"
        "/addtrack Ijrochi | Qo'shiq | YouTube URL\n"
        "/ban &lt;user_id&gt; — Bloklash\n"
        "/unban &lt;user_id&gt; — Blokdan chiqarish\n"
        "/premium &lt;user_id&gt; on|off — Premium\n"
        "/broadcast &lt;matn&gt; — Hammaga xabar"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Orqaga", callback_data="adm:menu")]]
    )
    await callback.answer()
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


@router.message(Command("stats"), IsAdminFilter())
async def cmd_stats(message: Message) -> None:
    await message.answer(await _render_stats_text(), parse_mode="HTML")


@router.message(Command("addtrack"), IsAdminFilter())
async def cmd_addtrack(message: Message) -> None:
    raw = (message.text or "").split(maxsplit=1)
    if len(raw) < 2 or "|" not in raw[1]:
        await message.answer("Foydalanish: /addtrack Ijrochi | Qo'shiq nomi | YouTube URL (ixtiyoriy)")
        return
    parts = [p.strip() for p in raw[1].split("|")]
    artist = parts[0]
    title = parts[1] if len(parts) > 1 else ""
    yt_url = parts[2] if len(parts) > 2 and parts[2] else None
    if not artist or not title:
        await message.answer("❌ Ijrochi va qo'shiq nomini kiriting.")
        return
    async with get_session() as session:
        tr = await upsert_track(session, title=title, artist=artist, youtube_url=yt_url)
    await message.answer(f"✅ Trek #{tr.id} qo'shildi: <b>{escape(tr.artist)} — {escape(tr.title)}</b>", parse_mode="HTML")


@router.message(Command("ban"), IsAdminFilter())
async def cmd_ban(message: Message) -> None:
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /ban <user_id>")
        return
    uid = int(parts[1])
    async with get_session() as session:
        user = await set_user_ban(session, uid, True)
    await message.answer(f"⛔ Foydalanuvchi {uid} bloklandi." if user else "❌ Foydalanuvchi topilmadi.")


@router.message(Command("unban"), IsAdminFilter())
async def cmd_unban(message: Message) -> None:
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /unban <user_id>")
        return
    uid = int(parts[1])
    async with get_session() as session:
        user = await set_user_ban(session, uid, False)
    await message.answer(f"✅ Foydalanuvchi {uid} blokdan chiqarildi." if user else "❌ Foydalanuvchi topilmadi.")


@router.message(Command("premium"), IsAdminFilter())
async def cmd_premium(message: Message) -> None:
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /premium <user_id> [on|off]")
        return
    uid = int(parts[1])
    enable = True if len(parts) < 3 else parts[2].lower() in {"on", "1", "true", "yes"}
    async with get_session() as session:
        user = await set_user_premium(session, uid, enable)
    if not user:
        await message.answer("❌ Foydalanuvchi topilmadi.")
        return
    status = "yoqildi ⭐" if enable else "o'chirildi"
    await message.answer(f"Foydalanuvchi {uid} uchun Premium {status}.")


@router.message(Command("broadcast"), IsAdminFilter())
async def cmd_broadcast(message: Message, arq_pool: ArqRedis) -> None:
    text = (message.text or "").split(maxsplit=1)
    if len(text) < 2 or not text[1].strip():
        await message.answer("Foydalanish: /broadcast <xabar matni>")
        return
    job = await arq_pool.enqueue_job(
        "run_broadcast",
        text=text[1].strip(),
        segment="all",
        admin_chat_id=message.chat.id,
    )
    await message.answer(f"📣 Broadcast navbatga qo'yildi (job: {job.job_id if job else 'ok'}).")
