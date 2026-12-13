"""Port of ``web-v2/src/lib/pii.test.ts``.

Redaction has to behave identically on both sides of the boundary, otherwise a
value masked by the client and re-masked by the server drifts, and a transcript
stored by one looks different from the same transcript stored by the other.
"""

from __future__ import annotations

from src.core.engine.domain import mask_phone, redact_text, safe_log_fields


class TestMaskPhone:
    def test_keeps_only_the_first_four_and_last_three_digits(self) -> None:
        assert mask_phone("0901234567") == "0901***567"

    def test_normalizes_formatting_before_masking(self) -> None:
        assert mask_phone("090 123 45 67") == "0901***567"

    def test_does_not_leak_short_values(self) -> None:
        assert mask_phone("123") == "***"
        assert mask_phone("") == ""


class TestRedactText:
    def test_redacts_phone_numbers_embedded_in_free_text(self) -> None:
        assert redact_text("Gọi lại số 0912345678 giúp tôi") == "Gọi lại số 0912***678 giúp tôi"

    def test_redacts_the_plus_84_form(self) -> None:
        assert "912345678" not in redact_text("+84912345678")

    def test_leaves_non_phone_text_untouched(self) -> None:
        assert redact_text("Tôi muốn đi Keangnam") == "Tôi muốn đi Keangnam"

    def test_redacts_free_text_email_address_identity_and_payment_details(self) -> None:
        raw = "Email mai@example.com, địa chỉ: số 10 Trần Hưng Đạo, CCCD 012345678901, thẻ 4111 1111 1111 1111"
        redacted = redact_text(raw)

        secrets = ("mai@example.com", "số 10 Trần Hưng Đạo", "012345678901", "4111 1111 1111 1111")
        for secret in secrets:
            assert secret not in redacted


class TestSafeLogFields:
    def test_drops_pii_shaped_keys_and_redacts_remaining_strings(self) -> None:
        assert safe_log_fields(
            {
                "call_id": "CA-1",
                "customerPhone": "0901234567",
                "pickupAddress": "1 Lê Lợi",
                "note": "khách để lại số 0987654321",
                "latencyMs": 420,
            }
        ) == {
            "call_id": "CA-1",
            "customerPhone": "[redacted]",
            "pickupAddress": "[redacted]",
            "note": "khách để lại số 0987***321",
            "latencyMs": 420,
        }

    def test_redacts_chat_pii_in_a_non_pii_log_field(self) -> None:
        raw = "Email mai@example.com, địa chỉ: số 10 Trần Hưng Đạo"
        logged = safe_log_fields({"event": raw})["event"]
        assert "mai@example.com" not in logged
        assert "số 10 Trần Hưng Đạo" not in logged
