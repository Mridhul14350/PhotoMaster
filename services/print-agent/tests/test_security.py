import hmac
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import patch

from photomaster_print.errors import AgentError
from photomaster_print.models import SessionResponse
from photomaster_print.security import HandoffStore


ORIGIN = "https://photomaster.example"


class HandoffStoreTests(unittest.TestCase):
    def assert_agent_error(self, expected_code, expected_status, operation):
        with self.assertRaises(AgentError) as raised:
            operation()
        self.assertEqual(raised.exception.code, expected_code)
        self.assertEqual(raised.exception.status, expected_status)

    def test_rejects_wrong_origin_without_consuming_ticket(self):
        store = HandoffStore()
        ticket = store.create(now=100)

        self.assert_agent_error(
            "ORIGIN_NOT_ALLOWED",
            403,
            lambda: store.exchange(ticket, "https://attacker.example", now=101),
        )

        response = store.exchange(ticket, ORIGIN, now=101)
        self.assertIsInstance(response, SessionResponse)

    def test_rejects_invalid_ticket(self):
        store = HandoffStore()

        self.assert_agent_error(
            "HANDOFF_INVALID",
            401,
            lambda: store.exchange("not-a-ticket", ORIGIN, now=100),
        )

    def test_rejects_expired_ticket(self):
        store = HandoffStore()
        ticket = store.create(now=100)

        self.assert_agent_error(
            "HANDOFF_EXPIRED",
            401,
            lambda: store.exchange(ticket, ORIGIN, now=160),
        )

    def test_rejects_replayed_ticket(self):
        store = HandoffStore()
        ticket = store.create(now=100)
        store.exchange(ticket, ORIGIN, now=101)

        self.assert_agent_error(
            "HANDOFF_REUSED",
            401,
            lambda: store.exchange(ticket, ORIGIN, now=102),
        )

    def test_concurrent_exchange_creates_exactly_one_session(self):
        store = HandoffStore()
        ticket = store.create(now=100)
        barrier = threading.Barrier(12)

        def exchange():
            barrier.wait()
            try:
                return store.exchange(ticket, ORIGIN, now=101)
            except AgentError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=12) as executor:
            results = list(executor.map(lambda _: exchange(), range(12)))

        responses = [result for result in results if isinstance(result, SessionResponse)]
        failures = [result for result in results if isinstance(result, str)]
        self.assertEqual(len(responses), 1)
        self.assertEqual(failures, ["HANDOFF_REUSED"] * 11)

    def test_ticket_capacity_is_retained_through_replay_window_then_pruned(self):
        store = HandoffStore()
        consumed_ticket = store.create(now=100)
        expired_ticket = store.create(now=100)
        store.exchange(consumed_ticket, ORIGIN, now=100)
        tickets = [store.create(now=100) for _ in range(254)]

        self.assert_agent_error(
            "AGENT_BUSY",
            503,
            lambda: store.create(now=219),
        )
        self.assert_agent_error(
            "HANDOFF_REUSED",
            401,
            lambda: store.exchange(consumed_ticket, ORIGIN, now=219),
        )
        self.assert_agent_error(
            "HANDOFF_EXPIRED",
            401,
            lambda: store.exchange(expired_ticket, ORIGIN, now=219),
        )

        new_ticket = store.create(now=220)
        self.assertTrue(new_ticket)
        self.assert_agent_error(
            "HANDOFF_INVALID",
            401,
            lambda: store.exchange(consumed_ticket, ORIGIN, now=220),
        )
        self.assert_agent_error(
            "HANDOFF_INVALID",
            401,
            lambda: store.exchange(expired_ticket, ORIGIN, now=220),
        )
        self.assertEqual(len(tickets), 254)

    def test_validate_session_prunes_expired_session_records(self):
        store = HandoffStore()
        ticket = store.create(now=100)
        response = store.exchange(ticket, ORIGIN, now=100)

        self.assertFalse(store.validate_session(response.session_token, now=1900))
        self.assertEqual(len(store._sessions), 0)

    def test_invalidate_makes_outstanding_tickets_and_sessions_unusable(self):
        store = HandoffStore()
        ticket = store.create(now=100)
        response = store.exchange(ticket, ORIGIN, now=101)

        store.invalidate()

        self.assertFalse(store.validate_session(response.session_token, now=102))
        self.assert_agent_error(
            "HANDOFF_INVALID",
            401,
            lambda: store.exchange(ticket, ORIGIN, now=102),
        )

    def test_session_capacity_returns_busy_without_consuming_ticket_or_evicting_live_sessions(self):
        store = HandoffStore()
        responses = []
        for index in range(64):
            now = 100 + index * (59 / 63)
            ticket = store.create(now=now)
            responses.append(store.exchange(ticket, ORIGIN, now=now))

        retry_ticket = store.create(now=1899)
        self.assert_agent_error(
            "AGENT_BUSY",
            503,
            lambda: store.exchange(retry_ticket, ORIGIN, now=1899),
        )

        self.assertFalse(store.validate_session(responses[0].session_token, now=1900))
        self.assertEqual(len(store._sessions), 63)
        for response in responses[1:]:
            self.assertTrue(store.validate_session(response.session_token, now=1900))

        retry_response = store.exchange(retry_ticket, ORIGIN, now=1900)
        self.assertTrue(store.validate_session(retry_response.session_token, now=1900))

    def test_exchange_prunes_expired_sessions_before_checking_capacity(self):
        store = HandoffStore()
        responses = []
        for index in range(64):
            now = 100 + index * (59 / 63)
            ticket = store.create(now=now)
            responses.append(store.exchange(ticket, ORIGIN, now=now))
        retry_ticket = store.create(now=1899)
        self.assert_agent_error(
            "AGENT_BUSY",
            503,
            lambda: store.exchange(retry_ticket, ORIGIN, now=1899),
        )

        retry_response = store.exchange(retry_ticket, ORIGIN, now=1900)

        self.assertFalse(store.validate_session(responses[0].session_token, now=1900))
        self.assertTrue(store.validate_session(retry_response.session_token, now=1900))

    def test_tickets_and_session_tokens_are_random_and_distinct(self):
        store = HandoffStore()
        tickets = [store.create(now=100) for _ in range(2)]
        responses = [store.exchange(ticket, ORIGIN, now=101) for ticket in tickets]

        self.assertNotEqual(tickets[0], tickets[1])
        self.assertNotEqual(responses[0].session_token, responses[1].session_token)

    def test_session_expires_after_thirty_minutes_and_serializes_exact_shape(self):
        store = HandoffStore()
        ticket = store.create(now=100)
        response = store.exchange(ticket, ORIGIN, now=101)

        self.assertEqual(
            response.expires_at,
            datetime.fromtimestamp(101 + 30 * 60, tz=timezone.utc),
        )
        self.assertEqual(
            response.to_dict(),
            {
                "sessionToken": response.session_token,
                "expiresAt": response.expires_at.isoformat(),
            },
        )
        self.assertTrue(store.validate_session(response.session_token, now=101))
        self.assertTrue(store.validate_session(response.session_token, now=1900))
        self.assertFalse(store.validate_session(response.session_token, now=1901))

    def test_missing_and_incorrect_session_tokens_are_rejected(self):
        store = HandoffStore()
        ticket = store.create(now=100)
        response = store.exchange(ticket, ORIGIN, now=101)

        self.assertFalse(store.validate_session(None, now=101))
        self.assertFalse(store.validate_session("incorrect", now=101))
        self.assertTrue(store.validate_session(response.session_token, now=101))

    def test_session_validation_uses_constant_time_comparison(self):
        store = HandoffStore()
        first_ticket = store.create(now=100)
        second_ticket = store.create(now=100)
        first = store.exchange(first_ticket, ORIGIN, now=101)
        store.exchange(second_ticket, ORIGIN, now=101)
        original_compare_digest = hmac.compare_digest
        comparisons = []

        def compare_digest(left, right):
            comparisons.append((left, right))
            return original_compare_digest(left, right)

        with patch("photomaster_print.security.hmac.compare_digest", side_effect=compare_digest):
            self.assertFalse(store.validate_session("incorrect", now=101))

        self.assertEqual(len(comparisons), 2)
        self.assertTrue(all(len(left) == len(right) for left, right in comparisons))
        self.assertTrue(store.validate_session(first.session_token, now=101))


if __name__ == "__main__":
    unittest.main()
