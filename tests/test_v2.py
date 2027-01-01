import unittest
from unittest.mock import patch, Mock
from datetime import date
from src import v2


class V2Tests(unittest.TestCase):
    def setUp(self):
        self.p = dict(
            v2.DEFAULTS,
            fields=["reseaux"],
            degrees=["bac+3"],
            months=[4, 6],
            city="Paris",
            radius=25,
            strict=True,
        )
        self.job = dict(
            title="Stage réseaux Bac + 3 - 6 mois",
            location="Courbevoie",
            url="https://example.org/1",
            company="A",
            text="",
            contract="",
        )
        self.geo = {
            "paris": (2.35, 48.86),
            "courbevoie": (2.25, 48.89),
            "lille": (3, 50.63),
        }

    def test_search(self):
        self.assertEqual(v2.rank(self.job, self.p, self.geo)["score"], 100)
        for changes in [
            dict(location="Lille"),
            dict(title="Stage réseaux 3 mois Bac+3"),
            dict(title="CDI réseaux 5 mois Bac+3"),
            dict(expires="2020-01-01"),
            dict(title="Stage réseaux 6 mois Bac+5"),
            dict(location="Nantes"),
        ]:
            self.assertIsNone(v2.rank({**self.job, **changes}, self.p, self.geo))

    def test_unknown_and_contract(self):
        job = dict(self.job, title="Stage réseaux", location="Ville inconnue")
        self.assertIsNone(v2.rank(job, self.p, self.geo))
        self.assertLess(
            v2.rank(job, dict(self.p, strict=False), self.geo)["score"], 100
        )
        self.assertIsNone(
            v2.rank(job, dict(self.p, contracts=["Alternance"]), self.geo)
        )

    def test_smart_and_lever(self):
        a = v2.parse(
            "smart",
            "Test",
            {
                "content": [
                    dict(
                        id="1",
                        name="Stage",
                        company={"identifier": "Test"},
                        location={"country": "fr", "city": "Paris"},
                    )
                ]
            },
        )
        self.assertEqual(a[0]["url"], "https://jobs.smartrecruiters.com/Test/1")
        self.assertEqual(v2.parse("lever", "Test", [dict(country="US")]), [])

    @patch("src.v2.requests.post")
    def test_digest_once_per_day(self, post):
        state = {}
        job = dict(self.job, score=100)
        p = dict(self.p, mode="Résumé")
        v2.notify([job], p, state, "https://example.org")
        v2.notify([job], p, state, "https://example.org")
        post.assert_called_once()
        self.assertEqual(
            post.call_args.kwargs["json"]["components"][0]["components"][0]["style"], 5
        )

    @patch("src.v2.requests.post", side_effect=v2.requests.Timeout)
    def test_failed_delivery(self, post):
        state = {}
        self.assertFalse(
            v2.notify(
                [dict(self.job, score=100)],
                dict(self.p, mode="Résumé"),
                state,
                "https://example.org",
            )
        )
        self.assertNotIn("digest", state)

    @patch("src.v2.requests.get")
    def test_expired_vs_unavailable(self, get):
        get.return_value.status_code = 410
        self.assertEqual(v2.check_link(self.job), "Expirée")
        get.return_value.status_code = 403
        self.assertEqual(v2.check_link(self.job), "À vérifier")

    @patch("src.v2.requests.post")
    def test_empty_digest(self, post):
        v2.notify([], dict(self.p, mode="Résumé"), {}, "https://example.org")
        self.assertIn("content", post.call_args.kwargs["json"])

    @patch("src.v2.requests.post")
    def test_alerts_distinct_from_daily_top(self, post):
        jobs = [
            dict(self.job, url=f"https://example.org/{i}", score=90) for i in range(7)
        ]
        state = {}
        for _ in range(2):
            v2.notify(jobs, dict(self.p, mode="Les deux"), state, "https://example.org")
        self.assertEqual(len(state["seen"]), 7)
        self.assertEqual(post.call_count, 2)
