import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from src.main import Offer, fetch_source, load_config, load_seen, matches_keywords, run, save_seen, send_offers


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
        self.assertIsNone(fetch_source({"name": "Test", "url": "https://example.com", "type": "rss"}))

    @patch("src.main.requests.get")
    def test_source_errors_do_not_log_private_query_values(self, get):
        url = "https://example.com/feed?token=fake-source-secret"
        get.side_effect = requests.HTTPError(f"Bad Request for url: {url}")
        with self.assertLogs("radar-a-stages", level="ERROR") as logs:
            self.assertIsNone(fetch_source({"url": url, "type": "rss"}))
        self.assertNotIn("fake-source-secret", " ".join(logs.output))

    def test_missing_include_keywords_is_a_configuration_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"sources": [
                {"url": "https://careers.fixture-company.fr/jobs", "type": "rss"}
            ]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "include_keywords"):
                load_config(path)

    def test_untrusted_webhook_destination_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config = {"sources": [{"url": "https://careers.fixture-company.fr/jobs", "type": "rss"}],
                      "include_keywords": ["stage"]}
            for url in ("http://discord.com/api/webhooks/1/test",
                        "https://discord.com.example.com/api/webhooks/1/test",
                        "https://example.com/api/webhooks/1/test",
                        "https://discord.com:444/api/webhooks/1/test",
                        "https://discord.com/other"):
                with self.subTest(url=url), patch.dict("os.environ", {"DISCORD_WEBHOOK_URL": url}):
                    path.write_text(json.dumps(config), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Webhook Discord"):
                        load_config(path)
            webhook = "https://discord.com/api/webhooks/1/test"
            with patch.dict("os.environ", {"DISCORD_WEBHOOK_URL": webhook}):
                self.assertEqual(load_config(path)["webhook_url"], webhook)

    @patch("src.main.requests.get")
    def test_rss_resolves_relative_links_and_rejects_non_web_links(self, get):
        response = get.return_value.__enter__.return_value
        response.url = "https://example.com/feed.xml"
        response.iter_content.return_value = [b"""<rss version="2.0"><channel>
          <title>Jobs</title><link>https://example.com</link><description>Offers</description>
          <item><title>Stage valid</title><link>/jobs/1</link></item>
          <item><title>Stage invalid</title><link>mailto:fake@example.com</link></item>
          <item><title>Stage unsafe</title><link>javascript:void(0)</link></item>
        </channel></rss>"""]
        offers = fetch_source({"url": "https://example.com/feed.xml?token=fake-source-secret", "type": "rss"})
        self.assertEqual([offer.url for offer in offers], ["https://example.com/jobs/1"])
        self.assertEqual([offer.source for offer in offers], ["example.com"])

    @patch("src.main.requests.get")
    def test_html_resolves_links_and_preserves_non_ascii_titles(self, get):
        response = get.return_value.__enter__.return_value
        response.url = "https://example.com/careers"
        response.encoding = "utf-8"
        response.iter_content.return_value = [
            '<a href="/job/1">Stage cybersécurité</a><a href="mailto:test@example.com">Contact</a>'
            .encode("utf-8")
        ]
        offers = fetch_source({"url": "https://example.com/careers", "type": "html", "link_selector": 'a[href^="/job/"]'})
        self.assertEqual([(o.title, o.url) for o in offers],
                         [("Stage cybersécurité", "https://example.com/job/1")])

    @patch("src.main.requests.get")
    def test_oversized_source_is_skipped_before_parsing(self, get):
        response = get.return_value.__enter__.return_value
        response.url = "https://example.com/feed"
        # Exceeds the 10 MiB limit incrementally.
        response.iter_content.return_value = [
            b"""<rss version="2.0"><channel><title>Jobs</title>
            <link>https://example.com</link><description>Offers</description>
            <item><title>Stage valid</title><link>https://example.com/job/1</link></item>
            </channel></rss>""",
            b" " * (6 * 1024 * 1024),
            b" " * (6 * 1024 * 1024),
        ]
        with self.assertLogs("radar-a-stages", level="ERROR") as logs:
            offers = fetch_source({"url": "https://example.com/feed", "type": "rss"})
        self.assertIn("10 Mio", " ".join(logs.output))
        self.assertIsNone(offers)
        self.assertIs(get.call_args.kwargs.get("stream"), True)

    @patch("src.main.requests.post")
    def test_discord_batches_respect_total_embed_length(self, post):
        post.return_value.status_code = 204
        offers = [Offer("S" * 256, f"https://example.com/{i}", "x" * 4096, "T" * 2048)
                  for i in range(3)]
        sent, failed = send_offers("https://discord.com/api/webhooks/1/test", offers)
        self.assertFalse(failed)
        self.assertEqual(sent, {offer.key for offer in offers})
        self.assertEqual(post.call_count, 3)
        for call in post.call_args_list:
            embeds = call.kwargs["json"]["embeds"]
            self.assertLessEqual(sum(len(e["title"]) + len(e["description"]) +
                                     len(e["footer"]["text"]) for e in embeds), 6000)

    @patch("src.main.requests.post")
    def test_discord_failures_do_not_log_the_webhook_secret(self, post):
        webhook = "https://discord.com/api/webhooks/1/fake-secret"
        post.side_effect = requests.HTTPError(f"Bad Request for url: {webhook}")
        with self.assertLogs("radar-a-stages", level="ERROR") as logs:
            sent, failed = send_offers(webhook, [Offer("Stage", "https://example.com/1", "", "Test")])
        self.assertTrue(failed)
        self.assertFalse(sent)
        self.assertNotIn("fake-secret", " ".join(logs.output))

    @patch("src.main.requests.post")
    def test_discord_redirect_is_not_followed_or_counted_as_delivery(self, post):
        post.return_value.status_code = 302
        sent, failed = send_offers("https://discord.com/api/webhooks/1/test",
                                   [Offer("Stage", "https://example.com/1", "", "Test")])
        self.assertTrue(failed)
        self.assertFalse(sent)
        self.assertIs(post.call_args.kwargs.get("allow_redirects"), False)

    @patch("src.main.requests.post")
    @patch("src.main.fetch_source")
    def test_dry_run_needs_no_webhook_and_never_writes_or_posts(self, fetch, post):
        fetch.return_value = [Offer("Stage Python", "https://example.com/1", "", "Fixture")]
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            seen = Path(directory) / "seen.json"
            config.write_text(json.dumps({
                "sources": [{"url": "https://careers.fixture-company.fr/feed", "type": "rss"}],
                "include_keywords": ["stage"],
            }), encoding="utf-8")
            with patch.dict("os.environ", {"DISCORD_WEBHOOK_URL": ""}):
                self.assertEqual(run(config, seen, dry_run=True), 0)
            self.assertFalse(seen.exists())
            post.assert_not_called()

    @patch("src.main.requests.post")
    @patch("src.main.fetch_source")
    def test_run_persists_only_confirmed_batches_and_retries_the_rest(self, fetch, post):
        offers = [Offer(f"Stage {i}", f"https://example.com/{i}", "", "Fixture") for i in range(11)]
        fetch.return_value = offers
        post.side_effect = [Mock(status_code=204), Mock(status_code=503), Mock(status_code=204)]
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            seen = Path(directory) / "seen.json"
            config.write_text(json.dumps({
                "sources": [{"url": "https://careers.fixture-company.fr/feed", "type": "rss"}],
                "include_keywords": ["stage"],
            }), encoding="utf-8")
            with patch.dict("os.environ", {"DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/1/test"}):
                self.assertEqual(run(config, seen), 1)
                self.assertEqual(load_seen(seen), {offer.key for offer in offers[:10]})
                self.assertEqual(run(config, seen), 0)
                self.assertEqual(load_seen(seen), {offer.key for offer in offers})
        self.assertEqual(len(post.call_args.kwargs["json"]["embeds"]), 1)

    @patch("src.main.requests.post")
    def test_only_successfully_delivered_batches_are_marked_seen(self, post):
        first_response = Mock()
        first_response.status_code = 204
        second_response = Mock()
        second_response.status_code = 503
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
