import pytest

from pddikti import crypto
from pddikti.endpoints import build_path, validate_id, validate_keyword, validate_semester
from pddikti.exceptions import ValidationError
from pddikti.session import ManualCookieSession, Session


def test_build_path_quotes_segments():
    assert build_path("pencarian/mhs", "budi santoso") == "pencarian/mhs/budi%20santoso"
    assert build_path("pt/prodi", "abc", "20241") == "pt/prodi/abc/20241"
    assert build_path("pt/count") == "pt/count"


def test_validate_keyword():
    assert validate_keyword("budi") == "budi"
    with pytest.raises(ValidationError):
        validate_keyword("   ")
    with pytest.raises(ValidationError):
        validate_keyword("x" * 101)


def test_validate_semester():
    assert validate_semester(20241) == "20241"
    assert validate_semester("20242") == "20242"
    for bad in ["2024", "20243", "18001", "abcd1", "202411"]:
        with pytest.raises(ValidationError):
            validate_semester(bad)


def test_validate_id():
    assert validate_id("abcdef123456", "ID") == "abcdef123456"
    with pytest.raises(ValidationError):
        validate_id("", "ID")


def test_crypto_roundtrip():
    payload = "hello-pddikti-123"
    token = crypto.encrypt(payload)
    assert crypto.decrypt(token) == payload


def test_crypto_roundtrip_id():
    token = crypto.encrypt_id("mhs-001")
    assert crypto.decrypt_id(token) == "mhs-001"


def test_session_expiry_and_quota():
    session = Session(cookie_value="x", user_agent="ua", expires_at=1, max_requests=600)
    assert session.is_expired()
    session = Session(cookie_value="x", user_agent="ua", expires_at=None, max_requests=600)
    assert not session.is_expired()
    session.requests_used = 595
    assert session.quota_low()


def test_manual_cookie_parsing():
    provider = ManualCookieSession("__Host-pddikti_vs=abc.def")
    session = provider.get()
    assert session.cookie_name == "__Host-pddikti_vs"
    assert session.cookie_value == "abc.def"
    assert session.cookie_header() == "__Host-pddikti_vs=abc.def"


def test_manual_cookie_value_only():
    provider = ManualCookieSession("just-a-value")
    assert provider.get().cookie_value == "just-a-value"
