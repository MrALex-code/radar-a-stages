"""Collect and send new internship offers to a Discord webhook."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import feedparser
import requests

try:
    from bs4 import BeautifulSoup
except ImportError:  # HTML sources are optional when BeautifulSoup is unavailable.
    BeautifulSoup = None


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SEEN_PATH = ROOT / "data" / "seen_offers.json"
REQUEST_TIMEOUT = 20
DISCORD_EMBEDS_PER_MESSAGE = 10
USER_AGENT = "Radar-a-Stages/1.0 (+https://github.com/MrALex-code/radar-a-stages)"

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
LOGGER = logging.getLogger("radar-a-stages")


@dataclass(frozen=True)
class Offer:
    title: str
    url: str
    description: str
    source: str

    @property
    def key(self) -> str:
        identity = self.url.strip() or f"{self.title.casefold()}|{self.source.casefold()}"
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def load_config(path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"Impossible de lire la configuration {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON invalide dans {path}: {exc}") from exc

    if not isinstance(config, dict):
        raise ValueError("La configuration doit être un objet JSON.")
    sources = config.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("La configuration doit contenir au moins une source dans 'sources'.")
    for index, source in enumerate(sources):
        if (
            not isinstance(source, dict)
            or not isinstance(source.get("url"), str)
            or not source["url"].startswith(("https://", "http://"))
            or source.get("type") not in ("rss", "html", "lever")
        ):
            raise ValueError(
                f"Source #{index + 1} invalide : fournissez une URL HTTP(S) et un type 'rss', 'html' ou 'lever'."
            )
    for field in ("include_keywords", "exclude_keywords"):
        value = config.get(field, [])
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            raise ValueError(f"'{field}' doit être une liste de mots-clés non vides.")
    if not config.get("include_keywords"):
        raise ValueError("'include_keywords' doit contenir au moins un mot-clé.")

    if dry_run:
        return config
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL") or config.get("webhook_url")
    if not isinstance(webhook_url, str) or not webhook_url.startswith(("https://", "http://")):
        raise ValueError(
            "Webhook Discord manquant : définissez DISCORD_WEBHOOK_URL ou renseignez 'webhook_url'."
        )
    config["webhook_url"] = webhook_url
    return config


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = str(value)
    return " ".join(str(value).split())


def fetch_rss(source: dict[str, Any]) -> list[Offer]:
    name = clean_text(source.get("name")) or source["url"]
    response = requests.get(
        source["url"],
        timeout=REQUEST_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    parsed = feedparser.parse(response.content)
    if not parsed.version and not parsed.entries:
        raise ValueError("Format RSS ou Atom non reconnu.")
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"Flux RSS illisible : {parsed.bozo_exception}")

    offers = []
    for entry in parsed.entries:
        title = clean_text(entry.get("title"))
        url = clean_text(entry.get("link"))
        if title and url:
            description = clean_text(entry.get("summary") or entry.get("description"))
            offers.append(Offer(title, url, description, name))
    return offers


def fetch_html(source: dict[str, Any]) -> list[Offer]:
    if BeautifulSoup is None:
        raise RuntimeError("BeautifulSoup4 est requis pour analyser une source de type 'html'.")
    response = requests.get(
        source["url"],
        timeout=REQUEST_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    name = clean_text(source.get("name")) or source["url"]
    offers = []
    for link in soup.find_all("a", href=True):
        title = clean_text(link.get_text(" ", strip=True))
        url = urljoin(response.url, link["href"])
        if title and url.startswith(("http://", "https://")):
            offers.append(Offer(title, url, title, name))
    return offers


def fetch_lever(source: dict[str, Any]) -> list[Offer]:
    response = requests.get(source["url"], timeout=REQUEST_TIMEOUT, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    jobs = response.json()
    if not isinstance(jobs, list):
        raise ValueError("Réponse Lever invalide.")
    country = clean_text(source.get("country")).upper()
    name = clean_text(source.get("name")) or source["url"]
    offers = []
    for job in jobs:
        if country and clean_text(job.get("country")).upper() != country:
            continue
        categories = job.get("categories") or {}
        title = clean_text(job.get("text"))
        link = clean_text(job.get("hostedUrl"))
        if title and link.startswith(("https://", "http://")):
            details = [categories.get("commitment"), categories.get("location")]
            offers.append(Offer(title, link, " · ".join(filter(None, map(clean_text, details))), name))
    return offers


def read_source(source: dict[str, Any]) -> list[Offer] | None:
    try:
        readers = {"rss": fetch_rss, "html": fetch_html, "lever": fetch_lever}
        return readers[source["type"]](source)
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        LOGGER.error("Échec de la source %s (%s): %s", source.get("name", source["url"]), source["url"], exc)
    except Exception:
        LOGGER.exception("Erreur inattendue sur la source %s", source.get("name", source["url"]))
    return None


def fetch_source(source: dict[str, Any]) -> list[Offer]:
    return read_source(source) or []


def matches_keywords(offer: Offer, included: list[str], excluded: list[str]) -> bool:
    text = f"{offer.title}\n{offer.description}".casefold()
    def contains(keyword: str) -> bool:
        term = re.escape(keyword.strip().casefold())
        return re.search(rf"(?<!\w){term}(?!\w)", text) is not None

    return any(map(contains, included)) and not any(map(contains, excluded))


def load_seen(path: Path) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Impossible de lire les offres déjà vues ({path}): {exc}") from exc
    if not isinstance(data, list) or any(not isinstance(item, str) for item in data):
        raise ValueError(f"Le fichier {path} doit contenir une liste JSON de clés.")
    return set(data)


def save_seen(path: Path, seen: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(sorted(seen), ensure_ascii=False, indent=2) + "\n"
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as temporary:
            temporary.write(content)
            temporary_path = Path(temporary.name)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def make_embed(offer: Offer) -> dict[str, Any]:
    embed: dict[str, Any] = {
        "title": truncate(offer.title, 256),
        "url": offer.url,
        "description": truncate(offer.description or "Nouvelle offre détectée.", 4096),
        "color": 0x5865F2,
        "footer": {"text": truncate(f"Source : {offer.source}", 1024)},
    }
    return embed


def send_offers(webhook_url: str, offers: list[Offer]) -> tuple[set[str], bool]:
    sent_keys: set[str] = set()
    failed = False
    batches: list[list[Offer]] = []
    size = 0
    for offer in offers:
        embed = make_embed(offer)
        length = len(embed["title"] + embed["description"] + embed["footer"]["text"])
        if not batches or len(batches[-1]) >= DISCORD_EMBEDS_PER_MESSAGE or size + length > 6000:
            batches.append([])
            size = 0
        batches[-1].append(offer)
        size += length

    for number, batch in enumerate(batches, 1):
        try:
            response = requests.post(
                webhook_url,
                json={"embeds": [make_embed(offer) for offer in batch]},
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            LOGGER.error("Échec d'envoi à Discord (lot %d): %s", number, type(exc).__name__)
            failed = True
            break
        sent_keys.update(offer.key for offer in batch)
        LOGGER.info("%d offre(s) envoyée(s) à Discord.", len(batch))
    return sent_keys, failed


def run(config_path: Path, seen_path: Path = DEFAULT_SEEN_PATH, *, dry_run: bool = False) -> int:
    config = load_config(config_path, dry_run=dry_run)
    seen = load_seen(seen_path)
    candidates: dict[str, Offer] = {}
    available = 0
    for source in config["sources"]:
        offers = read_source(source)
        if offers is None:
            continue
        available += 1
        LOGGER.info("%s : %d offre(s) lue(s).", source.get("name", source["url"]), len(offers))
        for offer in offers:
            if matches_keywords(offer, config["include_keywords"], config.get("exclude_keywords", [])):
                candidates.setdefault(offer.key, offer)

    if not available:
        LOGGER.error("Aucune source disponible.")
        return 1
    new_offers = [offer for key, offer in candidates.items() if key not in seen]
    LOGGER.info("%d nouvelle(s) offre(s) correspondante(s).", len(new_offers))
    if dry_run:
        for offer in new_offers:
            LOGGER.info("[%s] %s — %s", offer.source, offer.title, offer.url)
        return 0
    if not new_offers:
        return 0

    sent_keys, delivery_failed = send_offers(config["webhook_url"], new_offers)
    seen.update(sent_keys)
    save_seen(seen_path, seen)
    return 1 if delivery_failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Surveille les offres et les envoie sur Discord.")
    parser.add_argument("--config", type=Path, default=ROOT / "config.json", help="Chemin du fichier JSON de configuration.")
    parser.add_argument("--seen", type=Path, default=DEFAULT_SEEN_PATH, help="Chemin du fichier des offres déjà vues.")
    parser.add_argument("--dry-run", action="store_true", help="Afficher sans envoyer ni enregistrer.")
    args = parser.parse_args()
    try:
        return run(args.config, args.seen, dry_run=args.dry_run)
    except ValueError as exc:
        LOGGER.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
