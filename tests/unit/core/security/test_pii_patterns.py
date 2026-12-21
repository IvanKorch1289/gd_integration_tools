"""Unit-тесты ``core.security.pii_patterns`` — coverage ratchet.

pii_patterns.py — Single Source of Truth для regex patterns,
используемых в pii_masker (DSL/audit masking) и pii_filter (structlog masking).
9 statements (6 compiled regex + __all__ + module docstring), 0% coverage
(baseline).

Цель slice: 0% → 100% через smoke-тесты на каждом regex — матч и нон-матч.
"""

from __future__ import annotations

import re
import uuid

import pytest

from src.backend.core.security.pii_patterns import (
    CARD,
    EMAIL,
    INN,
    PHONE,
    RU_PASSPORT,
    SNILS,
)


@pytest.mark.unit
class TestPiiPatternsAll:
    """``__all__`` содержит все 6 patterns."""

    def test_all_exports(self) -> None:
        """6 patterns + fast-path helper экспортируются через __all__."""
        from src.backend.core.security import pii_patterns

        assert set(pii_patterns.__all__) == {
            "CARD",
            "EMAIL",
            "INN",
            "PHONE",
            "RU_PASSPORT",
            "SNILS",
            "sub_email",
        }

    def test_all_are_compiled_regex(self) -> None:
        """Каждый pattern — compiled :class:`re.Pattern`."""
        for pat in (CARD, EMAIL, INN, PHONE, RU_PASSPORT, SNILS):
            assert isinstance(pat, re.Pattern)


@pytest.mark.unit
class TestSnilsPattern:
    """SNILS = ``XXX-XXX-XXX YY``."""

    def test_valid_snils_matches(self) -> None:
        """Стандартный SNILS с пробелом перед YY."""
        assert SNILS.search("SNILS 123-456-789 01") is not None

    def test_valid_snils_without_space_matches(self) -> None:
        """SNILS без пробела перед YY (формат с дефисом)."""
        assert SNILS.search("123-456-78901") is not None

    def test_invalid_snils_does_not_match(self) -> None:
        """Невалидный формат — не матчится."""
        assert SNILS.search("not a snils") is None


@pytest.mark.unit
class TestInnPattern:
    """INN = 10 (юр.лицо) или 12 (физ.лицо) цифр."""

    def test_valid_inn_12_matches(self) -> None:
        """12-цифровой INN (физ.лицо)."""
        assert INN.search("INN: 123456789012") is not None

    def test_valid_inn_10_matches(self) -> None:
        """10-цифровой INN (юр.лицо)."""
        assert INN.search("1234567890") is not None

    def test_invalid_inn_does_not_match(self) -> None:
        """Произвольный текст не матчится."""
        assert INN.search("hello world") is None

    def test_inn_inside_identifier_does_not_match(self) -> None:
        """12 цифр последней группы UUID — не INN (идентификатор остаётся целым)."""
        assert INN.search("6df1ac33-2baa-52e0-b571-131567426354") is None


@pytest.mark.unit
class TestRuPassportPattern:
    """RU_PASSPORT = ``XXXX XXXXXX``."""

    def test_valid_passport_matches(self) -> None:
        """Стандартный паспорт 4 цифры + пробел + 6 цифр."""
        assert RU_PASSPORT.search("passport 1234 567890") is not None

    def test_invalid_passport_does_not_match(self) -> None:
        """Без пробела — не паспорт (по design)."""
        assert RU_PASSPORT.search("1234567890") is None


@pytest.mark.unit
class TestEmailPattern:
    """EMAIL = RFC 5321-совместимое упрощение."""

    def test_valid_email_matches(self) -> None:
        """Стандартный email."""
        assert EMAIL.search("user@example.com") is not None

    def test_email_with_plus_matches(self) -> None:
        """Email с +tag (Gmail-стиль)."""
        assert EMAIL.search("user+tag@example.co.uk") is not None

    def test_invalid_email_does_not_match(self) -> None:
        """Без @ — не email."""
        assert EMAIL.search("not_an_email") is None


@pytest.mark.unit
class TestPhonePattern:
    """PHONE = E.164 или RU-формат."""

    def test_valid_phone_e164_matches(self) -> None:
        """E.164 формат (+7...)."""
        assert PHONE.search("+79991234567") is not None

    def test_phone_with_separators_matches(self) -> None:
        """RU-формат с пробелами/дефисами."""
        assert PHONE.search("8 (999) 123-45-67") is not None

    def test_invalid_phone_does_not_match(self) -> None:
        """Короткий номер не матчится."""
        assert PHONE.search("12345") is None

    def test_iso_date_does_not_match(self) -> None:
        """ISO-8601 дата не телефон — иначе маскируется поле timestamp.

        Регрессия: ``[\\d\\s()\\-]{8,}`` матчил ``2026-09-28``, и
        ``_mask_pii`` рендерил timestamp как ``<phone>T14:39:40Z`` —
        дата терялась в каждой структурированной записи.
        """
        assert PHONE.search("2026-09-28") is None

    def test_iso_datetime_does_not_match(self) -> None:
        """Полный ISO-8601 timestamp (date + ``T`` + время)."""
        assert PHONE.search("2026-09-28T14:39:40.932079Z") is None

    def test_iso_date_inside_text_does_not_match(self) -> None:
        """Дата внутри произвольного текста / идентификатора."""
        assert PHONE.search("user-2026-09-28 created") is None
        assert PHONE.search("timestamp=2026-09-28T14:39:40Z") is None

    def test_phone_after_iso_date_still_masked(self) -> None:
        """Исключение даты не отключает маскирование телефона рядом с ней."""
        assert PHONE.search("2026-09-28 +7 999 123-45-67") is not None

    def test_ten_digits_joined_by_hyphen_still_masked(self) -> None:
        """10 цифр через дефис — не дата, маскируется (fail-closed)."""
        assert PHONE.search("1234-567890") is not None

    def test_digits_continuing_after_date_still_masked(self) -> None:
        """Продолжение числа после даты — не дата, маскируется (fail-closed)."""
        assert PHONE.search("2026-09-2812") is not None
        assert PHONE.search("2026-09-28-1234") is not None

    def test_identifiers_do_not_match(self) -> None:
        """UUID и trace-id — не телефон: серия внутри токена не считается номером.

        Регрессия: оба маскеровщика ответов портили идентификаторы — ``error_id``
        в ответах 401 не проходил проверку схемы OpenAPI примерно в каждом
        пятом случае.
        """
        values = [
            "f3149893-11fe-42e3-99fa-542d28a90390",
            "0170e019-3413-4b24-9bf2-729213508045",
            "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01",
            # Детерминированный набор: uuid5 от фиксированного namespace.
            *(
                str(uuid.uuid5(uuid.NAMESPACE_DNS, f"phone-case-{i}"))
                for i in range(300)
            ),
        ]

        assert [value for value in values if PHONE.search(value)] == []


@pytest.mark.unit
class TestCardPattern:
    """CARD = 13–19 цифр (flexible separators)."""

    def test_valid_card_16_digits_matches(self) -> None:
        """16-цифровая карта (Visa/MC)."""
        assert CARD.search("1234567890123456") is not None

    def test_card_with_separators_matches(self) -> None:
        """Карта с пробелами."""
        assert CARD.search("1234 5678 9012 3456") is not None

    def test_short_number_does_not_match(self) -> None:
        """<13 цифр — не карта."""
        assert CARD.search("123456789012") is None  # 12 цифр — INN, не карта

    def test_card_inside_identifier_does_not_match(self) -> None:
        """Цифры с дефисами через группы UUID — не номер карты."""
        assert CARD.search("30849835-7914-5493-b0ec-05c6a2162426") is None
