import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import requests
from src import main as radar


class ScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name) / "config.json"
        self.seen = self.config.with_name("seen.json")
        self.sources = [{"type": "rss", "url": "https://example.org/rss"}]
        self.configure()

    def configure(self, **options):
        config = dict(sources=self.sources, include_keywords=["stage"], webhook_url="https://example.org")
        self.config.write_text(json.dumps({**config, **options}))

    @patch("src.main.requests.get", side_effect=requests.Timeout())
    def test_total_outage_fails(self, get):
        self.assertEqual(radar.run(self.config, self.seen), 1)

    @patch("src.main.requests.get")
    def test_valid_empty_feed_succeeds(self, get):
        get.return_value.content = b'<rss version="2.0"><channel/></rss>'
        self.assertEqual(radar.run(self.config, self.seen), 0)

    @patch("src.main.requests.post")
    @patch("src.main.requests.get")
    def test_preview_partial_outage_and_delivery(self, get, post):
        source = dict(type="lever", url="https://example.org/jobs", country="FR")
        self.configure(sources=self.sources + [source])
        job = dict(text="Data", country="FR", categories={"commitment": "Stage"},
                   hostedUrl="https://example.org/1")
        response = Mock()
        response.json.return_value = [job, job, dict(job, country="US", hostedUrl="https://example.org/2")]
        get.side_effect = [requests.Timeout(), response] * 3
        self.assertEqual(radar.run(self.config, self.seen, dry_run=True), 0)
        post.assert_not_called()
        self.assertFalse(self.seen.exists())
        for _ in range(2):
            self.assertEqual(radar.run(self.config, self.seen), 0)
        post.assert_called_once()
        self.assertEqual(len(radar.load_seen(self.seen)), 1)

    def test_keywords_are_whole_words(self):
        offer = radar.Offer("International backstage", "https://example.org", "", "Test")
        self.assertFalse(radar.matches_keywords(offer, ["intern", "stage"], []))

    @patch.dict("os.environ", {}, clear=True)
    def test_preview_without_webhook(self):
        self.configure(webhook_url="")
        radar.load_config(self.config, dry_run=True)
        with self.assertRaises(ValueError):
            radar.load_config(self.config)

    def test_missing_keywords(self):
        self.config.write_text(json.dumps({"sources": self.sources}))
        with self.assertRaises(ValueError):
            radar.load_config(self.config)

    @patch("src.main.requests.post")
    def test_long_embeds(self, post):
        offers = [radar.Offer("Stage", f"https://example.org/{i}", "x"*4100, "Test") for i in range(3)]
        radar.send_offers("https://example.org", offers)
        for call in post.call_args_list:
            self.assertLessEqual(sum(len(e["title"] + e["description"] + e["footer"]["text"])
                                     for e in call.kwargs["json"]["embeds"]), 6000)
        self.assertEqual(post.call_count, 3)
