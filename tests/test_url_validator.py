"""Tests for SSRF-safe URL validation and canonicalization."""

from app.services.url_validator import extract_first_url, validate_and_normalize_url


def test_valid_youtube_variants_canonicalize_to_same_hash():
    u1 = validate_and_normalize_url("https://youtu.be/dQw4w9WgXcQ?si=tracking123")
    u2 = validate_and_normalize_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&feature=share")
    u3 = validate_and_normalize_url("https://m.youtube.com/shorts/dQw4w9WgXcQ?utm_source=ig")

    assert u1 is not None and u2 is not None and u3 is not None
    assert u1.source == "youtube"
    assert u1.canonical_url == "https://youtube.com/watch?v=dQw4w9WgXcQ"
    assert u1.url_hash == u2.url_hash == u3.url_hash


def test_valid_instagram_and_tiktok_strip_tracking_params():
    ig = validate_and_normalize_url("https://www.instagram.com/reel/Cx12345/?igsh=MzRlODBiNWFlZA==")
    tt = validate_and_normalize_url("https://vm.tiktok.com/ZM6abc123/?_t=8abc&_r=1")

    assert ig is not None and ig.source == "instagram"
    assert ig.canonical_url == "https://instagram.com/reel/Cx12345"
    assert tt is not None and tt.source == "tiktok"
    assert tt.canonical_url == "https://vm.tiktok.com/ZM6abc123"


def test_ssrf_and_domain_spoofing_blocked():
    blocked = [
        "http://127.0.0.1:8000/admin",
        "http://169.254.169.254/latest/meta-data/",
        "https://youtube.com.evil.com/watch?v=123",
        "https://evil.com/?next=https://instagram.com/reel/abc",
        "ftp://youtube.com/watch?v=123",
        "https://user:pass@youtube.com/watch?v=123",
        "file:///etc/passwd",
    ]
    for url in blocked:
        assert validate_and_normalize_url(url) is None, f"Should block {url}"


def test_extract_first_url():
    msg = "Mana shu videodagi qo'shiq kerak: https://www.instagram.com/reel/ABC123/?igsh=xyz rahmat!"
    assert extract_first_url(msg) == "https://www.instagram.com/reel/ABC123/?igsh=xyz"
