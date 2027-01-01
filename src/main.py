"""Collect and send new internship offers to a Discord webhook."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import tempfile
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

import feedparser
import requests
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SEEN_PATH = ROOT / "data" / "seen_offers.json"
REQUEST_TIMEOUT = 20
MAX_SOURCE_BYTES = 10 * 1024 * 1024
DISCORD_EMBEDS_PER_MESSAGE = 10
DISCORD_EMBED_TEXT_LIMIT = 6000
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

    validate_search_config(config)

    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL") or config.get("webhook_url")
    if not dry_run and not valid_webhook(webhook_url):
        raise ValueError(
            "Webhook Discord manquant ou invalide : fournissez une URL HTTPS Discord via DISCORD_WEBHOOK_URL ou 'webhook_url'."
        )
    config["webhook_url"] = webhook_url
    return config


def validate_search_config(config: Any) -> None:
    if not isinstance(config, dict):
        raise ValueError("La configuration doit être un objet JSON.")
    sources = config.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("La configuration doit contenir au moins une source dans 'sources'.")
    for index, source in enumerate(sources):
        if (
            not isinstance(source, dict)
            or not isinstance(source.get("url"), str)
            or not offer_url("", source["url"])
            or source.get("type") not in ("rss", "html")
        ):
            raise ValueError(
                f"Source #{index + 1} invalide : fournissez une URL HTTP(S) et un type 'rss' ou 'html'."
            )
    for field in ("include_keywords", "exclude_keywords"):
        value = config.get(field, [])
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            raise ValueError(f"'{field}' doit être une liste de mots-clés non vides.")
    if not config.get("include_keywords"):
        raise ValueError("'include_keywords' doit contenir au moins un mot-clé.")

    # The checked-in configuration is only a template; do not report a
    # successful scan of reserved example domains.
    for index, source in enumerate(sources, start=1):
        host = urlsplit(source["url"]).hostname.rstrip(".").lower()
        if any(host == domain or host.endswith("." + domain)
               for domain in ("example.com", "example.net", "example.org", "example", "invalid", "test")):
            raise ValueError(f"Source #{index} : URL d'exemple, remplacez-la par une vraie source autorisée.")
        if source["type"] == "html":
            for field in ("link_selector", "empty_selector"):
                if field == "empty_selector" and field not in source:
                    continue
                value = source.get(field)
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"Source #{index} : '{field}' doit être un sélecteur CSS non vide.")


def valid_webhook(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        return (
            parts.scheme == "https"
            and parts.hostname in {"discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com"}
            and parts.port in (None, 443)
            and parts.username is None
            and parts.password is None
            and parts.path.startswith("/api/webhooks/")
        )
    except ValueError:
        return False


def offer_url(base: str, link: str) -> str:
    if not link:
        return ""
    try:
        url = urljoin(base, link)
        parts = urlsplit(url)
        if (
            parts.scheme in ("http", "https")
            and parts.hostname
            and parts.username is None
            and parts.port != 0
        ):
            return url
    except ValueError:
        pass
    return ""


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = str(value)
    return " ".join(str(value).split())


def source_name(source: dict[str, Any]) -> str:
    name = clean_text(source.get("name"))
    if name:
        return name
    try:
        return urlsplit(source["url"]).hostname or "source sans nom"
    except ValueError:
        return "source sans nom"


def read_source(url: str) -> tuple[bytes, str, str | None]:
    with requests.get(
        url, timeout=REQUEST_TIMEOUT, headers={"User-Agent": USER_AGENT}, stream=True
    ) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            if len(content) + len(chunk) > MAX_SOURCE_BYTES:
                LOGGER.error("Source trop volumineuse (limite : 10 Mio).")
                raise ValueError("Source trop volumineuse.")
            content.extend(chunk)
        # Requests defaults to ISO-8859-1 for text/html without an explicit
        # charset; let BeautifulSoup detect the document's declared encoding.
        encoding = response.encoding
        if encoding and encoding.lower() == "iso-8859-1":
            content_type = Message()
            content_type["Content-Type"] = response.headers.get("Content-Type", "")
            if content_type.get_param("charset") is None:
                encoding = None
        return bytes(content), response.url, encoding


def fetch_rss(source: dict[str, Any], *, reader=None) -> list[Offer]:
    name = source_name(source)
    content, base, _ = (reader or read_source)(source["url"])
    parsed = feedparser.parse(content)
    if not parsed.version or (parsed.bozo and not parsed.entries):
        raise ValueError("Flux RSS/Atom illisible.")

    offers = []
    for entry in parsed.entries:
        title = clean_text(entry.get("title"))
        url = offer_url(base, clean_text(entry.get("link")))
        if title and url:
            description = clean_text(entry.get("summary") or entry.get("description"))
            offers.append(Offer(title, url, description, name))
    if parsed.entries and not offers:
        raise ValueError("Le flux contient des entrées mais aucune offre avec un lien valide.")
    return offers


def fetch_html(source: dict[str, Any], *, reader=None) -> list[Offer]:
    content, base, encoding = (reader or read_source)(source["url"])
    soup = BeautifulSoup(content, "html.parser", from_encoding=encoding)
    name = source_name(source)
    offers = []
    for link in soup.select(source["link_selector"]):
        if link.name != "a" or not link.get("href"):
            continue
        title = clean_text(link.get_text(" ", strip=True))
        url = offer_url(base, link["href"])
        if title and url:
            offers.append(Offer(title, url, title, name))
    if not offers and not (source.get("empty_selector") and soup.select_one(source["empty_selector"])):
        raise ValueError("Aucune offre ni indicateur explicite de liste vide.")
    return offers


def fetch_source(source: dict[str, Any], *, reader=None) -> list[Offer] | None:
    try:
        if source["type"] == "rss":
            return fetch_rss(source, reader=reader)
        return fetch_html(source, reader=reader)
    except Exception as exc:
        # Source URLs and exception messages may contain private query values.
        LOGGER.error("Échec de la source %s : %s", source_name(source), type(exc).__name__)
    return None


def matches_keywords(offer: Offer, included: list[str], excluded: list[str]) -> bool:
    text = f"{offer.title}\n{offer.description}".casefold()
    return any(keyword.casefold() in text for keyword in included) and not any(
        keyword.casefold() in text for keyword in excluded
    )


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
    title = truncate(offer.title, 256)
    description = truncate(offer.description or "Nouvelle offre détectée.", 4096)
    footer_limit = min(2048, DISCORD_EMBED_TEXT_LIMIT - len(title) - len(description))
    embed: dict[str, Any] = {
        "title": title,
        "url": offer.url,
        "description": description,
        "color": 0x5865F2,
        "footer": {"text": truncate(f"Source : {offer.source}", footer_limit)},
    }
    return embed


def embed_batches(offers: list[Offer]) -> Iterator[list[tuple[Offer, dict[str, Any]]]]:
    batch: list[tuple[Offer, dict[str, Any]]] = []
    total = 0
    for offer in offers:
        embed = make_embed(offer)
        size = len(embed["title"]) + len(embed["description"]) + len(embed["footer"]["text"])
        if batch and (len(batch) == DISCORD_EMBEDS_PER_MESSAGE or total + size > DISCORD_EMBED_TEXT_LIMIT):
            yield batch
            batch, total = [], 0
        batch.append((offer, embed))
        total += size
    if batch:
        yield batch


def send_offers(webhook_url: str, offers: list[Offer]) -> tuple[set[str], bool]:
    sent_keys: set[str] = set()
    # Discord's default wait=false can return success without saving a message.
    parts = urlsplit(webhook_url)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key != "wait"]
    webhook_url = parts._replace(query=urlencode([*query, ("wait", "true")])).geturl()
    for number, batch in enumerate(embed_batches(offers), start=1):
        try:
            response = requests.post(
                webhook_url,
                json={"embeds": [embed for _, embed in batch], "allowed_mentions": {"parse": []}},
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            # Request exceptions can include the secret webhook URL.
            LOGGER.error("Échec d'envoi à Discord (lot %d): %s", number, type(exc).__name__)
            return sent_keys, True
        if response.status_code != 200:
            LOGGER.error("Échec d'envoi à Discord (lot %d): HTTP %d", number, response.status_code)
            return sent_keys, True
        sent_keys.update(offer.key for offer, _ in batch)
        LOGGER.info("%d offre(s) envoyée(s) à Discord.", len(batch))
    return sent_keys, False


def run(config_path: Path, seen_path: Path = DEFAULT_SEEN_PATH, *, dry_run: bool = False) -> int:
    config = load_config(config_path, dry_run=dry_run)
    seen = load_seen(seen_path)
    candidates: dict[str, Offer] = {}
    failures = 0
    for source in config["sources"]:
        offers = fetch_source(source)
        if offers is None:
            failures += 1
            continue
        LOGGER.info("Source %s : %d offre(s) analysée(s).", source_name(source), len(offers))
        for offer in offers:
            if matches_keywords(offer, config["include_keywords"], config.get("exclude_keywords", [])):
                candidates.setdefault(offer.key, offer)

    new_offers = [offer for key, offer in candidates.items() if key not in seen]
    LOGGER.info("%d/%d source(s) analysée(s) avec succès.", len(config["sources"]) - failures, len(config["sources"]))
    LOGGER.info("%d nouvelle(s) offre(s) correspondante(s).", len(new_offers))
    if dry_run:
        LOGGER.info("Simulation : aucun envoi ni changement du fichier des offres déjà vues.")
        return int(failures > 0)
    if not new_offers:
        return int(failures > 0)

    sent_keys, delivery_failed = send_offers(config["webhook_url"], new_offers)
    seen.update(sent_keys)
    save_seen(seen_path, seen)
    return int(delivery_failed or failures > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Surveille les offres et les envoie sur Discord.")
    parser.add_argument("--config", type=Path, default=ROOT / "config.json", help="Chemin du fichier JSON de configuration.")
    parser.add_argument("--seen", type=Path, default=DEFAULT_SEEN_PATH, help="Chemin du fichier des offres déjà vues.")
    parser.add_argument("--dry-run", action="store_true", help="Recherche sans webhook, envoi ni modification des offres déjà vues.")
    args = parser.parse_args()
    try:
        return run(args.config, args.seen, dry_run=args.dry_run)
    except ValueError as exc:
        LOGGER.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
