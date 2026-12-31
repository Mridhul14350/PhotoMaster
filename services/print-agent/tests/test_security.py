import hmac
import unittest
from unittest.mock import patch

import photomaster_print.security as security


class ConnectionTokenTests(unittest.TestCase):
    def connection_token_type(self):
        token_type = getattr(security, "ConnectionToken", None)
        self.assertTrue(callable(token_type), "ConnectionToken must authorize the local API")
        return token_type

    def test_rejects_missing_or_short_configured_tokens(self):
        token_type = self.connection_token_type()

        for value in (None, "", "a" * 31):
            with self.subTest(value=value):
                with self.assertRaises((TypeError, ValueError)):
                    token_type(value)

    def test_rejects_non_ascii_or_whitespace_configured_tokens(self):
        token_type = self.connection_token_type()

        for value in ("a" * 31 + " ", "a" * 32 + "\n", "é" + ("a" * 31)):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    token_type(value)

    def test_accepts_matching_token_without_time_based_expiry(self):
        token_type = self.connection_token_type()
        configured = "a" * 43
        token = token_type(configured)

        self.assertTrue(token.validate(configured))
        self.assertFalse(token.validate(configured + "x"))
        self.assertFalse(token.validate(None))
        self.assertTrue(token.validate(configured))

    def test_validation_uses_constant_time_comparison_of_fixed_size_digests(self):
        token_type = self.connection_token_type()
        token = token_type("b" * 43)
        original_compare_digest = hmac.compare_digest
        comparisons = []

        def compare_digest(left, right):
            comparisons.append((left, right))
            return original_compare_digest(left, right)

        with patch("photomaster_print.security.hmac.compare_digest", side_effect=compare_digest):
            self.assertFalse(token.validate("incorrect-token"))

        self.assertEqual(len(comparisons), 1)
        self.assertEqual(len(comparisons[0][0]), 32)
        self.assertEqual(len(comparisons[0][1]), 32)
