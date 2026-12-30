import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from src.main import Offer, fetch_source, load_seen, matches_keywords, save_seen, send_offers


class RadarTests(unittest.TestCase):
    def test_keyword_filter_is_case_insensitive_and_exclusions_take_precedence(self):
        offer = Offer("Stage Python", "https://example.com/1", "Équipe cybersécurité", "Test")

        self.assertTrue(matches_keywords(offer, ["python"], ["CDI"]))
        self.assertFalse(matches_keywords(offer, ["stage"], ["CYBERSÉCURITÉ"]))
        self.assertFalse(matches_keywords(offer, ["Java"], []))

    def test_seen_offers_round_trip_and_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "seen.json"

            self.assertEqual(load_seen(path), set())
            save_seen(path, {"a", "b"})
            self.assertEqual(load_seen(path), {"a", "b"})

    @patch("src.main.requests.get", side_effect=requests.Timeout("timed out"))
    def test_unreachable_source_is_skipped(self, _request):
        self.assertEqual(fetch_source({"name": "Test", "url": "https://example.com", "type": "rss"}), [])

    @patch("src.main.requests.post")
    def test_only_successfully_delivered_batches_are_marked_seen(self, post):
        first_response = Mock()
        first_response.raise_for_status.return_value = None
        second_response = Mock()
        second_response.raise_for_status.side_effect = requests.HTTPError("Discord unavailable")
        post.side_effect = [first_response, second_response]
        offers = [
            Offer(f"Stage {index}", f"https://example.com/{index}", "Python", "Test")
            for index in range(11)
        ]

        sent, failed = send_offers("https://discord.com/api/webhooks/test", offers)

        self.assertTrue(failed)
        self.assertEqual(sent, {offer.key for offer in offers[:10]})
        self.assertEqual(post.call_count, 2)


if __name__ == "__main__":
    unittest.main()
