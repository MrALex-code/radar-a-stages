"""Recherche France et notifications. Aucun secret dans le profil exporté."""

import argparse
import hashlib
import html
import json
import logging
import math
import os
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from src.main import read_source, load_seen, save_seen, truncate

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "sources.json").read_text())
DEFAULTS = dict(
    contracts=["Stage", "Alternance"],
    fields=[],
    exclude=["senior", "CDI"],
    degrees=[],
    months=[0, 0],
    city="",
    radius=30,
    strict=False,
    threshold=0,
    mode="Résumé",
    limit=5,
    disabled=[],
    extra=[],
)
MODES = ["Résumé", "Alertes", "Les deux", "Désactivé"]
PATTERNS = {
    "Stage": r"stages?|stagiaires?|interns?|internships?|trainee|praktikum",
    "Alternance": r"alternances?|alternant(?:e|s|es)?|apprenti(?:e|s|es|ssage)?|apprentices?(?:hip)?|work.study",
}
LOG = logging.getLogger("radar")
FR = r"\b(france|paris|lyon|bordeaux|toulouse|nantes|marseille|lille|grenoble|nice|rennes|montpellier|strasbourg|sophia antipolis)\b"


def today():
    return datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()


def norm(text):
    text = unicodedata.normalize("NFKD", str(text or "").casefold())
    return re.sub(
        r"\s+", " ", "".join(c for c in text if not unicodedata.combining(c))
    ).strip()


def town(text):
    return norm(text).replace("-", " ").replace("’", "'")


def geography():
    resp = requests.get(
        "https://geo.api.gouv.fr/communes?fields=nom,centre&format=json", timeout=35
    )
    resp.raise_for_status()
    cities = {}
    for item in resp.json():
        if not item.get("centre"):
            continue
        coords = item["centre"]["coordinates"][:2]
        name = town(item["nom"])
        cities[item["code"]] = coords
        cities[name] = None if name in cities else coords
    return cities


def distance(a, b):
    x, y, u, v = map(math.radians, [*a, *b])
    h = (
        math.sin((y - v) / 2) ** 2
        + math.cos(y) * math.cos(v) * math.sin((x - u) / 2) ** 2
    )
    return 12742 * math.asin(min(1, math.sqrt(h)))


def parse(kind, name, data):
    rows = data if kind == "lever" else data["content" if kind == "smart" else "jobs"]
    if not isinstance(rows, list):
        raise ValueError("Format de flux inattendu")
    results = []
    for row in rows:
        loc = row.get("location") or {}
        company, text, contract = name, "", ""
        if kind == "smart":
            if loc.get("country", "").lower() != "fr":
                continue
            company = row["company"].get("name") or name
            url = f'https://jobs.smartrecruiters.com/{row["company"]["identifier"]}/{row["id"]}'
            title, city = row["name"], loc.get("city", "")
            contract = (row.get("typeOfEmployment") or {}).get("label", "")
        elif kind == "lever":
            if row.get("country") != "FR":
                continue
            title, url = row["text"], row["hostedUrl"]
            cat = row.get("categories") or {}
            city, contract = cat.get("location"), cat.get("commitment")
            text = row.get("descriptionPlain") or ""
        else:
            green = kind == "greenhouse"
            city = (loc.get("name") if green else loc) or ""
            if not re.search(FR, norm(city)) or re.search(
                r"texas|canada|ontario|, tx", norm(city)
            ):
                continue
            title = row["title"]
            url = row["absolute_url" if green else "jobUrl"]
            contract = row.get("employmentType")
            text = re.sub(
                "<[^>]+>",
                " ",
                html.unescape(row.get("content") or row.get("descriptionPlain") or ""),
            )
        if url.startswith(("https://", "http://")):
            published = (
                row.get("releasedDate")
                or row.get("publishedAt")
                or row.get("first_published")
                or ""
            )
            if kind == "lever" and isinstance(row.get("createdAt"), int):
                published = (
                    datetime.fromtimestamp(
                        row["createdAt"] / 1000, ZoneInfo("Europe/Paris")
                    )
                    .date()
                    .isoformat()
                )
            results.append(
                dict(
                    title=title,
                    published=published[:10],
                    company=company,
                    location=city or "",
                    contract=contract or "",
                    text=text,
                    url=url,
                    expires=str(row.get("validThrough") or "")[:10],
                )
            )
    return results


def fetch(source):
    if isinstance(source, dict):
        offers = read_source(source)
        if offers is None:
            raise ValueError("Source personnalisée indisponible")
        return [
            dict(
                title=o.title,
                url=o.url,
                company=o.source,
                location="",
                text=o.description,
                contract="",
            )
            for o in offers
        ]
    kind, name, url = source
    resp = requests.get(url, timeout=16)
    resp.raise_for_status()
    return parse(kind, name, resp.json())


def contains(words, text):
    return [
        word
        for word in words
        if re.search(r"(?<!\w)" + re.escape(norm(word)) + r"(?!\w)", text)
    ]


def rank(job, p, geo):
    if job.get("expires") and job["expires"] < today():
        return None
    title = norm(job["title"] + " " + job["contract"])
    text = title + " " + norm(job["text"])
    types = [k for k in PATTERNS if re.search(r"\b(?:" + PATTERNS[k] + r")\b", title)]
    if not set(types).intersection(p["contracts"]) or contains(p["exclude"], title):
        return None
    score, notes = 40, []
    hits = contains(p["fields"], text)
    if p["fields"] and not hits:
        return None
    score += 25 if not p["fields"] else round(25 * len(hits) / len(p["fields"]))
    checks = []
    if p["city"]:
        city = re.split(r"[,/(;|]", job["location"])[0].strip()
        city = re.sub(r"\s+(area|france|\d+(e|eme|er)?)$", "", town(city))
        target = geo[town(p["city"])]
        point = geo.get(city)
        km = distance(target, point) if point else None
        if km is not None:
            notes.append(f"{km:.1f} km")
        checks.append(("distance", None if km is None else km <= p["radius"], 15))
    if p["degrees"]:
        compact = re.sub(r"\s*\+\s*", "+", text)
        known = re.search(
            r"\bbac\+?[1-8]|\b(bac|master|licence|bts|but|bachelor|ingenieur|doctorat)\b",
            compact,
        )
        checks.append(
            (
                "diplôme",
                True if contains(p["degrees"], compact) else False if known else None,
                10,
            )
        )
    if p["months"] != [0, 0]:
        lo, hi = p["months"]
        spans = re.findall(
            r"\b(\d{1,2})(?:\s*(?:a|to|ou|[-–/])\s*(\d{1,2}))?[ -]*(?:mois|months?)\b",
            text,
        )
        valid = any(int(a) <= hi and int(b or a) >= lo for a, b in spans)
        checks.append(("durée", valid if spans else None, 10))
    score += 35
    for label, valid, weight in checks:
        if valid is False or (valid is None and p["strict"]):
            return None
        if valid is None:
            score -= weight
            notes.append(label + " à vérifier")
    if score < p["threshold"]:
        return None
    return dict(
        job, score=score, type=" / ".join(types), details=" · ".join(hits + notes)
    )


def scan(p, progress=None):
    if not p["contracts"] or p["mode"] not in MODES or not 1 <= p["limit"] <= 10:
        raise ValueError("Vérifiez les contrats et les réglages Discord.")
    geo = geography() if p["city"] else {}
    if p["city"] and not geo.get(town(p["city"])):
        raise ValueError("Commune inconnue ou ambiguë. Utilisez son code INSEE.")
    sources = [s for s in CATALOG if s[1] not in p["disabled"]] + p["extra"]
    failures, jobs = [], {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        tasks = {pool.submit(fetch, s): s for s in sources}
        for i, future in enumerate(as_completed(tasks), 1):
            source = tasks[future]
            name = (
                source.get("name", "RSS/HTML")
                if isinstance(source, dict)
                else source[1]
            )
            try:
                rows = future.result()
            except Exception as exc:
                LOG.warning("%s : %s", name, type(exc).__name__)
                failures.append(name)
            else:
                for job in rows:
                    jobs[job["url"]] = job
            if progress:
                progress(i / len(tasks))
    if len(failures) == len(sources):
        raise ValueError("Aucune source disponible ou sélectionnée.")
    results = [r for job in jobs.values() if (r := rank(job, p, geo))]
    results.sort(key=lambda j: (j["score"], j.get("published", "")), reverse=True)
    return results, dict(total=len(jobs), sources=len(sources), failures=failures)


def check_link(job):
    try:
        response = requests.get(job["url"], timeout=10)
        if response.status_code in (404, 410):
            return "Expirée"
        if response.status_code != 200:
            return "À vérifier"
        page = response.text
        expiry = re.search(r'"validThrough"\s*:\s*"(\d{4}-\d{2}-\d{2})', page)
        if expiry and expiry[1] < today():
            return "Expirée"
        if re.search(
            r"this job is no longer available|cette offre n.est plus disponible",
            page,
            re.I,
        ):
            return "Expirée"
        return (
            "Page accessible"
            if response.url.rstrip("/") == job["url"].rstrip("/")
            else "À vérifier"
        )
    except requests.RequestException:
        return "À vérifier"


def publish(webhook, jobs, heading):
    lines, buttons = [], []
    for n, job in enumerate(jobs, 1):
        lines.append(
            truncate(
                f'{n}. **{job["score"]}/100 · {job["company"]}** — {job["title"]} · {job["location"]} · {job.get("details","")}',
                330,
            )
        )
        buttons.append(
            {"type": 2, "style": 5, "label": f"Postuler · {n}", "url": job["url"]}
        )
    payload = dict(
        embeds=[dict(title=heading, description="\n\n".join(lines), color=0x187564)],
        components=[dict(type=1, components=buttons)],
        allowed_mentions={"parse": []},
    )
    if not jobs:
        payload = {"content": heading}
    try:
        response = requests.post(
            webhook,
            params={"with_components": "true", "wait": "true"},
            json=payload,
            timeout=20,
        )
        response.raise_for_status()
        return True
    except requests.RequestException as exc:
        LOG.error("Discord : %s", type(exc).__name__)
        return False


def key(job):
    return hashlib.sha256(job["url"].strip().encode()).hexdigest()


def notify(jobs, p, state, webhook):
    day = today()
    mode = p["mode"]
    if mode == "Désactivé":
        return True
    seen = set(state.get("seen", []))
    if mode in ["Résumé", "Les deux"] and state.get("digest") != day:
        if not publish(
            webhook,
            jobs[:5],
            (
                f"Radar · {day} · {len(jobs)} résultats · Top 5"
                if jobs
                else f"Radar · {day} · Aucun résultat"
            ),
        ):
            return False
        state["digest"] = day
        seen.update(map(key, jobs[:5]))
        state["seen"] = sorted(seen)
    if mode in ["Alertes", "Les deux"]:
        fresh = [j for j in jobs if key(j) not in seen][: p["limit"]]
        for i in range(0, len(fresh), 5):
            batch = fresh[i : i + 5]
            if not publish(webhook, batch, "Nouvelles offres"):
                return False
            seen.update(map(key, batch))
            state["seen"] = sorted(seen)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", type=Path, default=ROOT / "profil.json")
    parser.add_argument("--send", action="store_true")
    args = parser.parse_args()
    p = {**DEFAULTS, **json.loads(args.profile.read_text(encoding="utf-8"))}
    jobs, stats = scan(p)
    print(stats, len(jobs), "résultats")
    for job in jobs[:10]:
        print(job["score"], job["title"], job["url"])
    if not args.send or p["mode"] == "Désactivé":
        return 0
    webhook = os.getenv("DISCORD_WEBHOOK_URL")
    if not webhook:
        raise ValueError("DISCORD_WEBHOOK_URL manquant")
    path = ROOT / "data/seen_offers.json"
    old = load_seen(path)
    state = {
        "seen": [s for s in old if not s.startswith("digest:")],
        "digest": max((s[7:] for s in old if s.startswith("digest:")), default=""),
    }
    success = notify(jobs, p, state, webhook)
    records = set(state["seen"])
    if state["digest"]:
        records.add("digest:" + state["digest"])
    save_seen(path, records)
    return int(not success)


if __name__ == "__main__":
    raise SystemExit(main())
