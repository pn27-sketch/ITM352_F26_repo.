"""Unit tests for validation.py - the registration rules (core requirement 7).

AI use: drafted with Claude (Anthropic). Prompt summary: "Write pytest unit tests for username and password validation functions."
"""
import validation


def test_good_username_has_no_errors():
    assert validation.validate_username("Sam_1") == []


def test_username_too_short():
    assert validation.validate_username("ab") != []


def test_username_too_long():
    assert validation.validate_username("a" * 21) != []


def test_username_length_limits_are_inclusive():
    assert validation.validate_username("abc") == []
    assert validation.validate_username("a" * 20) == []


def test_username_rejects_symbols_and_spaces():
    for bad in ("sam!", "sam smith", "sam-1", "<b>sam</b>"):
        assert validation.validate_username(bad) != [], bad


def test_username_rejects_non_ascii_letters():
    assert validation.validate_username("Sámmy") != []


def test_good_password_has_no_errors():
    assert validation.validate_password("gridiron22", "gridiron22") == []


def test_password_too_short():
    assert validation.validate_password("abc12", "abc12") != []


def test_password_needs_a_letter_and_a_number():
    assert validation.validate_password("12345678", "12345678") != []
    assert validation.validate_password("abcdefgh", "abcdefgh") != []


def test_password_must_match_confirmation():
    errors = validation.validate_password("gridiron22", "gridiron23")
    assert any("do not match" in message for message in errors)


def test_registration_reports_every_problem_at_once():
    errors = validation.validate_registration("a!", "short", "nope")
    assert len(errors) >= 4
