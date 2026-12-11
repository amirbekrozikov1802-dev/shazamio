"""Tests for bot i18n, HTML escaping, and Telegram 64-byte callback limits."""

from app.bot.formatter import format_track_caption
from app.bot.i18n import t
from app.bot.keyboards import text_search_keyboard, track_result_keyboard
from app.db.models import Track


def test_locales_and_html_escaping():
    assert "Tingla Bot" in t("uz", "welcome", name="Ali")
    assert "Tingla Bot" in t("ru", "welcome", name="Али")
    assert "Tingla Bot" in t("en", "welcome", name="Ali")

    track = Track(
        id=42,
        title="Song <script>alert(1)</script>",
        artist="Artist & Co",
        album="Album #1",
        year=2025,
    )
    caption = format_track_caption(track, "uz", confidence=0.5, low_confidence=True)
    assert "<script>" not in caption
    assert "&lt;script&gt;" in caption
    assert "Artist &amp; Co" in caption
    assert "50%" in caption


def test_callback_data_under_64_bytes():
    track = Track(
        id=999999999,
        title="Very Long Song Name",
        artist="Very Long Artist Name",
        spotify_url="https://open.spotify.com/track/123",
        youtube_url="https://youtube.com/watch?v=123",
        lyrics_snippet="la la la",
    )
    kb = track_result_keyboard(
        track,
        "uz",
        request_id=888888888,
        alt_index=2,
        has_alternatives=True,
        low_confidence=True,
    )
    for row in kb.inline_keyboard:
        for btn in row:
            if btn.callback_data:
                assert len(btn.callback_data.encode("utf-8")) <= 64


def test_text_search_pagination_keyboard():
    tracks_p1 = [Track(id=i, title=f"Song {i}", artist=f"Artist {i}") for i in range(1, 6)]
    kb_p1 = text_search_keyboard(tracks_p1, page=0, total_pages=3, req_id=501)
    # 5 song rows + 1 navigation row
    assert len(kb_p1.inline_keyboard) == 6
    nav_p1 = kb_p1.inline_keyboard[-1]
    assert [btn.callback_data for btn in nav_p1] == ["noop", "sp:501:1"]

    tracks_p2 = [Track(id=i, title=f"Song {i}", artist=f"Artist {i}") for i in range(6, 11)]
    kb_p2 = text_search_keyboard(tracks_p2, page=1, total_pages=3, req_id=501)
    nav_p2 = kb_p2.inline_keyboard[-1]
    assert [btn.callback_data for btn in nav_p2] == ["sp:501:0", "noop", "sp:501:2"]
