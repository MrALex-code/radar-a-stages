"""Regression tests for the actual Discord delivery contract and HTML decoding."""
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from src.main import Offer, fetch_source, send_offers


class DeliveryConfirmationTests(unittest.TestCase):
    @patch("src.main.requests.post")
    def test_discord_requests_confirmation_even_with_wait_false_in_config(self, post):
        post.return_value.status_code = 200
        offer = Offer("Stage Python", "https://example.com/job/1", "", "Fixture")
        url = "https://discord.com/api/webhooks/1/test?wait=false&thread_id=123&wait=false"
        self.assertEqual(send_offers(url, [offer]), ({offer.key}, False))
        query = parse_qs(urlsplit(post.call_args.args[0]).query)
        self.assertEqual(query, {"wait": ["true"], "thread_id": ["123"]})

    @patch("src.main.requests.post")
    def test_discord_confirmation_is_added_to_plain_webhook_url(self, post):
        post.return_value.status_code = 200
        offer = Offer("Stage Python", "https://example.com/job/1", "", "Fixture")
        self.assertEqual(send_offers("https://discord.com/api/webhooks/1/test", [offer]),
                         ({offer.key}, False))
        self.assertEqual(parse_qs(urlsplit(post.call_args.args[0]).query), {"wait": ["true"]})

    @patch("src.main.requests.post")
    def test_discord_unconfirmed_204_is_not_marked_as_sent(self, post):
        post.return_value.status_code = 204
        offer = Offer("Stage Python", "https://example.com/job/1", "", "Fixture")
        self.assertEqual(send_offers("https://discord.com/api/webhooks/1/test", [offer]), (set(), True))

    @patch("src.main.requests.get")
    def test_html_uses_document_charset_if_http_only_has_default_encoding(self, get):
        response = get.return_value.__enter__.return_value
        response.url = "https://example.com/careers"
        response.headers = {"Content-Type": "text/html"}
        response.encoding = "ISO-8859-1"  # Requests' fallback without explicit charset.
        response.iter_content.return_value = [
            '<meta charset="utf-8"><a href="/job/1">Stage cybersécurité</a>'.encode("utf-8")
        ]
        offers = fetch_source({"url": response.url, "type": "html", "link_selector": "a"})
        self.assertEqual([offer.title for offer in offers], ["Stage cybersécurité"])


    @patch("src.main.requests.get")
    def test_html_preserves_an_explicit_http_charset(self, get):
        response = get.return_value.__enter__.return_value
        response.url = "https://example.com/careers"
        response.headers = {"Content-Type": "text/html; charset=ISO-8859-1"}
        response.encoding = "ISO-8859-1"
        response.iter_content.return_value = [
            '<a href="/job/1">Stage cybersécurité</a>'.encode("iso-8859-1")
        ]
        offers = fetch_source({"url": response.url, "type": "html", "link_selector": "a"})
        self.assertEqual([offer.title for offer in offers], ["Stage cybersécurité"])


if __name__ == "__main__":
    unittest.main()
