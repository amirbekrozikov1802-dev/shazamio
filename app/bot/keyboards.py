"""Inline keyboards with compact (<64 byte) callback data."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.i18n import t
from app.db.models import Channel, Track


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang:uz"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru"),
                InlineKeyboardButton(text="🇬🇧 English", callback_data="lang:en"),
            ]
        ]
    )


def subscription_keyboard(channels: list[Channel], lang: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for ch in channels:
        rows.append([InlineKeyboardButton(text=f"📢 {ch.title}", url=ch.link)])
    rows.append([InlineKeyboardButton(text=t(lang, "subscribe_check_btn"), callback_data="sub:check")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def track_result_keyboard(
    track: Track,
    lang: str,
    *,
    request_id: int | None = None,
    alt_index: int = 0,
    has_alternatives: bool = False,
    low_confidence: bool = False,
    enable_mp3: bool = True,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if low_confidence and request_id is not None:
        rows.append(
            [
                InlineKeyboardButton(
                    text=t(lang, "btn_confirm_yes"),
                    callback_data=f"conf:{request_id}:y",
                )
            ]
        )

    action_row: list[InlineKeyboardButton] = []
    if enable_mp3:
        action_row.append(
            InlineKeyboardButton(text=t(lang, "btn_mp3"), callback_data=f"mp3:{track.id}")
        )
    if track.lyrics_snippet or track.lyrics_url:
        action_row.append(
            InlineKeyboardButton(text=t(lang, "btn_lyrics"), callback_data=f"lyr:{track.id}")
        )
    if action_row:
        rows.append(action_row)

    links_row: list[InlineKeyboardButton] = []
    if track.spotify_url:
        links_row.append(InlineKeyboardButton(text="🟢 Spotify", url=track.spotify_url))
    if track.youtube_url:
        links_row.append(InlineKeyboardButton(text="▶️ YouTube", url=track.youtube_url))
    if track.apple_url:
        links_row.append(InlineKeyboardButton(text="🍎 Apple", url=track.apple_url))
    if links_row:
        rows.append(links_row)

    if has_alternatives and request_id is not None:
        rows.append(
            [
                InlineKeyboardButton(
                    text=t(lang, "btn_alt"),
                    callback_data=f"alt:{request_id}:{alt_index}",
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def text_search_keyboard(
    tracks: list[Track],
    *,
    page: int = 0,
    total_pages: int = 1,
    req_id: int | None = None,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"🎵 {tr.artist} — {tr.title}"[:60],
                callback_data=f"pick:{tr.id}",
            )
        ]
        for tr in tracks
    ]
    if total_pages > 1 and req_id is not None:
        nav_row: list[InlineKeyboardButton] = []
        if page > 0:
            nav_row.append(InlineKeyboardButton(text="⬅️", callback_data=f"sp:{req_id}:{page - 1}"))
        nav_row.append(InlineKeyboardButton(text=f"{page + 1} / {total_pages}", callback_data="noop"))
        if page + 1 < total_pages:
            nav_row.append(InlineKeyboardButton(text="➡️", callback_data=f"sp:{req_id}:{page + 1}"))
        rows.append(nav_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)
