import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.exness.errors import MESSAGES, RETRYABLE, ExnessCode, explain, lookup, retryable  # noqa: E402


class ExplainTests(unittest.TestCase):
    def test_known_numeric_code_returns_its_message(self):
        self.assertEqual(explain(code=5006), MESSAGES[ExnessCode.TRADING_RULE_INSUFFICIENT_MARGIN])
        self.assertEqual(explain(code=ExnessCode.AUTH_INVALID_API_KEY), MESSAGES[ExnessCode.AUTH_INVALID_API_KEY])

    def test_numeric_string_code_is_accepted(self):
        self.assertEqual(explain(code="6000"), MESSAGES[ExnessCode.EXECUTION_REQUOTE])

    def test_category_reason_name_is_found_by_name(self):
        self.assertIs(lookup(message="TRADING_RULE_INSUFFICIENT_MARGIN"), ExnessCode.TRADING_RULE_INSUFFICIENT_MARGIN)
        self.assertEqual(
            explain(message="TRADING_RULE_INSUFFICIENT_MARGIN"),
            MESSAGES[ExnessCode.TRADING_RULE_INSUFFICIENT_MARGIN],
        )

    def test_name_inside_longer_text_is_found(self):
        self.assertIs(lookup(message="error: MARKET_SESSION_CLOSED (EURUSD)"), ExnessCode.MARKET_SESSION_CLOSED)

    def test_code_takes_priority_over_message(self):
        self.assertEqual(explain(code=6001, message="MARKET_NO_QUOTES"), MESSAGES[ExnessCode.EXECUTION_REJECTED])

    def test_unknown_code_falls_back_to_the_raw_message(self):
        self.assertIsNone(lookup(code=999999))
        self.assertEqual(explain(code=999999, message="something odd"), "something odd")
        self.assertEqual(explain(message="something odd"), "something odd")

    def test_unknown_code_without_a_message_uses_the_generic_text(self):
        self.assertEqual(explain(code=999999), "Exness error")
        self.assertEqual(explain(), "Exness error")

    def test_non_numeric_code_is_ignored(self):
        self.assertIsNone(lookup(code="not-a-number"))

    def test_every_code_has_a_message(self):
        self.assertEqual(set(ExnessCode), set(MESSAGES))


class RetryableTests(unittest.TestCase):
    def test_only_the_listed_codes_are_retryable(self):
        for code in ExnessCode:
            with self.subTest(code=code.name):
                self.assertEqual(retryable(code=int(code)), code in RETRYABLE)

    def test_retryable_by_name(self):
        self.assertTrue(retryable(message="SYSTEM_TEMPORARY_UNAVAILABLE"))
        self.assertFalse(retryable(message="TRADING_RULE_INSUFFICIENT_MARGIN"))

    def test_unknown_code_is_not_retryable(self):
        self.assertFalse(retryable(code=999999))
        self.assertFalse(retryable())


if __name__ == "__main__":
    unittest.main()
