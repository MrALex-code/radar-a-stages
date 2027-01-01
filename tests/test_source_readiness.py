import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from src.main import Offer, fetch_source, load_config, run

# All network operations in this suite are mocked.
SOURCE = {"name": "Fixture", "url": "https://careers.fixture-company.fr/jobs", "type": "rss"}
HTML = {**SOURCE, "type": "html", "link_selector": "a.job"}


class SourceReadinessTests(unittest.TestCase):
    def config(self, directory, sources):
        path = Path(directory) / "config.json"
        path.write_text(json.dumps({"sources": sources, "include_keywords": ["stage"]}), encoding="utf-8")
        return path

    def test_reserved_template_is_rejected_before_fetch(self):
        for domain in ("example.com", "jobs.example.net", "example.org", "offers.invalid"):
            with self.subTest(domain=domain), tempfile.TemporaryDirectory() as d:
                config = self.config(d, [{**SOURCE, "url": "https://" + domain + "/jobs"}])
                with patch("src.main.requests.get") as get:
                    with self.assertRaisesRegex(ValueError, "exemple"):
                        run(config, Path(d) / "seen.json", dry_run=True)
                    get.assert_not_called()

    def test_html_requires_explicit_job_selector(self):
        with tempfile.TemporaryDirectory() as d:
            config = self.config(d, [{**SOURCE, "type": "html"}])
            with self.assertRaisesRegex(ValueError, "link_selector"):
                load_config(config, dry_run=True)

    @patch("src.main.requests.get")
    def test_valid_empty_feed_differs_from_html_error_page(self, get):
        response = get.return_value.__enter__.return_value
        response.url = SOURCE["url"]
        response.iter_content.return_value = [b'<rss version="2.0"><channel><title>Jobs</title><link>https://careers.fixture-company.fr</link><description>Empty</description></channel></rss>']
        self.assertEqual(fetch_source(SOURCE), [])
        response.iter_content.return_value = [b"<html><title>Sorry, access denied</title></html>"]
        self.assertIsNone(fetch_source(SOURCE))

    @patch("src.main.requests.get")
    def test_html_selector_excludes_navigation_and_only_real_empty_is_success(self, get):
        response = get.return_value.__enter__.return_value
        response.url = SOURCE["url"]
        response.encoding = "utf-8"
        response.iter_content.return_value = [b'<a href="/category">Stage</a><a class="job" href="/offer/1">Stage Python</a>']
        self.assertEqual([x.url for x in fetch_source(HTML)], ["https://careers.fixture-company.fr/offer/1"])
        response.iter_content.return_value = [b'<a href="/category">Stage</a>']
        self.assertIsNone(fetch_source(HTML))
        response.iter_content.return_value = [b'<div class="empty">No vacancies</div>']
        self.assertEqual(fetch_source({**HTML, "empty_selector": ".empty"}), [])

    @patch("src.main.requests.post")
    @patch("src.main.fetch_source", return_value=None)
    def test_all_failed_run_nonzero_even_in_dry_run(self, fetch, post):
        with tempfile.TemporaryDirectory() as d:
            config = self.config(d, [SOURCE])
            seen = Path(d) / "seen.json"
            self.assertEqual(run(config, seen, dry_run=True), 1)
            self.assertFalse(seen.exists())
            post.assert_not_called()

    @patch("src.main.requests.post")
    @patch("src.main.fetch_source")
    def test_partial_source_failure_still_sends_and_persists_successful_offers(self, fetch, post):
        offer = Offer("Stage Python", "https://careers.fixture-company.fr/offer/1", "", "Fixture")
        fetch.side_effect = [None, [offer]]
        post.return_value = Mock(status_code=200)
        with tempfile.TemporaryDirectory() as d:
            config = self.config(d, [SOURCE, {**SOURCE, "name": "Other"}])
            seen = Path(d) / "seen.json"
            with patch.dict("os.environ", {"DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/1/test"}):
                self.assertEqual(run(config, seen), 1)
            self.assertEqual(json.loads(seen.read_text()), [offer.key])
            post.assert_called_once()

    @patch("src.main.requests.post")
    @patch("src.main.fetch_source", return_value=[])
    def test_healthy_no_listings_is_success(self, fetch, post):
        with tempfile.TemporaryDirectory() as d:
            config = self.config(d, [SOURCE])
            seen = Path(d) / "seen.json"
            self.assertEqual(run(config, seen, dry_run=True), 0)
            self.assertFalse(seen.exists())
            post.assert_not_called()
