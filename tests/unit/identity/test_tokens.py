import pytest

from motor_rag.identity.domain import throttling
from motor_rag.identity.domain.tokens import (
    email_key,
    hash_secret,
    new_backup_codes,
    new_link_token,
    normalize_backup_code,
)
from motor_rag.identity.domain.user_agent import describe


def test_backup_codes_are_unique_and_readable() -> None:
    codes = new_backup_codes()
    assert len(codes) == len(set(codes)) == 10
    for code in codes:
        assert len(code) == 11
        assert code[5] == "-"
        assert not set(code) & set("01ilo")


@pytest.mark.parametrize("typed", ["abcde-fghjk", "ABCDE FGHJK", " abcdefghjk ", "abcde—fghjk"])
def test_backup_code_input_is_normalized(typed: str) -> None:
    assert normalize_backup_code(typed) == "abcde-fghjk"


def test_incomplete_backup_code_is_rejected() -> None:
    assert normalize_backup_code("abcde") == ""


def test_link_tokens_are_long_and_hashed() -> None:
    token = new_link_token()
    assert len(token) >= 43
    assert hash_secret(token) != token
    assert len(hash_secret(token)) == 64


def test_email_key_ignores_case_and_spaces() -> None:
    assert email_key(" Ana@Empresa.MX ") == email_key("ana@empresa.mx")
    assert "ana" not in email_key("ana@empresa.mx")


@pytest.mark.parametrize(
    ("account", "ip", "blocked"), [(4, 19, False), (5, 0, True), (0, 20, True)]
)
def test_throttling_limits(account: int, ip: int, blocked: bool) -> None:
    assert throttling.is_throttled(account_failures=account, ip_failures=ip) is blocked


@pytest.mark.parametrize(
    ("agent", "expected"),
    [
        (
            "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Chrome en Windows",
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604.1",
            "Safari en iPhone",
        ),
        ("Mozilla/5.0 (Windows NT 10.0) Chrome/131.0 Safari/537.36 Edg/131.0", "Edge en Windows"),
        ("curl/8.0", "Navegador desconocido"),
    ],
)
def test_user_agent_description(agent: str, expected: str) -> None:
    assert describe(agent) == expected
