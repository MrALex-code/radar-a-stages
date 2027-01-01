"""Lancer avec python -m streamlit run dashboard.py."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import streamlit as st
from src import v2

st.set_page_config(page_title="Radar à Stages", page_icon="📡", layout="wide")
LOCAL = v2.ROOT / ".radar"
LOCAL.mkdir(exist_ok=True)
PROFILE = LOCAL / "profil.json"
TRACK = LOCAL / "suivi.json"
STEPS = [
    "À étudier",
    "Candidature envoyée",
    "Entretien",
    "Acceptée",
    "Refusée",
    "Archivée",
]


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def words(label, field, help=None):
    value = st.text_input(label, ", ".join(p[field]), help=help)
    return list(dict.fromkeys(x.strip() for x in value.split(",") if x.strip()))


p = {**v2.DEFAULTS, **read(PROFILE if PROFILE.exists() else v2.ROOT / "profil.json")}
tracked = read(TRACK) if TRACK.exists() else {}
st.title("Radar à Stages")
st.caption(
    f"FRANCE   /   {len(v2.CATALOG)} sources   /   Suivi privé sur cet ordinateur"
)
with st.sidebar:
    st.header("Ma recherche")
    p["contracts"] = st.multiselect("Contrats", list(v2.PATTERNS), p["contracts"])
    p["fields"] = words(
        "Domaines ou compétences",
        "fields",
        "Séparez par des virgules. Un seul terme suffit, plusieurs améliorent le score.",
    )
    p["exclude"] = words("Exclure du titre ou contrat", "exclude")
    p["city"] = st.text_input(
        "Commune ou code INSEE", p["city"], placeholder="Toute la France"
    ).strip()
    p["radius"] = st.number_input("Rayon à vol d’oiseau (km)", 0, 2000, p["radius"])
    p["degrees"] = words("Diplômes ou niveaux", "degrees", "Ex. BTS, bac+2, licence")
    duration = st.checkbox("Filtrer par durée", p["months"] != [0, 0])
    p["months"] = (
        list(
            st.slider(
                "Durée en mois",
                1,
                36,
                tuple(p["months"]) if min(p["months"]) else (2, 6),
            )
        )
        if duration
        else [0, 0]
    )
    p["strict"] = st.checkbox(
        "Exiger les informations demandées",
        p["strict"],
        help="Sinon, les mentions absentes sont signalées et le score diminue.",
    )
    p["threshold"] = st.slider("Score minimum", 0, 100, p["threshold"])
    with st.expander("Sources et Discord"):
        p["disabled"] = st.multiselect(
            "Sources à ignorer", sorted(n for k, n, u in v2.CATALOG), p["disabled"]
        )
        p["mode"] = st.selectbox(
            "Envoi depuis GitHub", v2.MODES, index=v2.MODES.index(p["mode"])
        )
        p["limit"] = st.number_input("Alertes maximum par scan", 1, 10, p["limit"])
        st.caption(
            "Le webhook reste dans les secrets GitHub. Le tableau de bord n’envoie rien."
        )
    launch = st.button("Rechercher", type="primary", width="stretch")
    if st.button("Enregistrer mes réglages", width="stretch") or launch:
        if not p["contracts"]:
            st.error("Choisissez au moins un contrat.")
            st.stop()
        save(PROFILE, p)
        st.success("Réglages enregistrés localement.")
    st.download_button(
        "Exporter profil.json",
        json.dumps(p, ensure_ascii=False, indent=2),
        file_name="profil.json",
        mime="application/json",
    )
    st.caption(
        "Pour les scans automatiques, remplacez profil.json sur GitHub par cet export."
    )

if launch:
    bar = st.progress(0, text="Lecture des sources…")
    try:
        jobs, stats = v2.scan(
            p, lambda f: bar.progress(f, text=f"Lecture des sources · {f:.0%}")
        )
    except (ValueError, v2.requests.RequestException) as exc:
        st.error(f"Scan interrompu. {exc}")
        st.stop()
    finally:
        bar.empty()
    st.session_state.results = (jobs, stats, p.copy())
    active = {j["url"] for j in jobs}
    for item in tracked.values():
        if item["url"] in active:
            item["availability"] = "Dans le flux"
        elif item.get("availability") != "Expirée":
            item["availability"] = "À vérifier"
    save(TRACK, tracked)

search, follow = st.tabs(["Offres", f"Mes candidatures · {len(tracked)}"])
with search:
    if "results" not in st.session_state:
        st.info(
            "Choisissez vos critères, puis cliquez sur Rechercher. Comptez une à deux minutes pour le catalogue complet."
        )
    else:
        jobs, stats, previous = st.session_state.results
        if previous != p:
            st.warning(
                "Critères modifiés. Relancez la recherche pour actualiser les résultats."
            )
        for col, label, value in zip(
            st.columns(3),
            ["Postes lus", "Offres retenues", "Sources disponibles"],
            [stats["total"], len(jobs), stats["sources"] - len(stats["failures"])],
        ):
            col.metric(label, value)
        if stats["failures"]:
            st.warning("Sources indisponibles · " + ", ".join(stats["failures"]))
        q = v2.norm(
            st.text_input("Filtrer les résultats par intitulé, entreprise ou lieu")
        )
        filtered = [
            j
            for j in jobs
            if q in v2.norm(" ".join((j["title"], j["company"], j["location"])))
        ]
        if not filtered:
            st.info(
                "Aucune offre. Essayez de retirer un critère ou de réduire le score minimum."
            )
        page = st.selectbox("Page", range(1, max(1, (len(filtered) + 11) // 12) + 1))
        for job in filtered[(page - 1) * 12 : page * 12]:
            with st.container(border=True):
                st.caption(
                    f'{job["score"]}/100   ·   {job["company"]}   ·   {job["location"]}   ·   {job["type"]}   ·   {job.get("published") or "Date inconnue"}'
                )
                st.subheader(job["title"])
                if job["details"]:
                    st.caption(job["details"])
                a, b = st.columns(2)
                a.link_button("Postuler ↗", job["url"])
                k = v2.key(job)
                if b.button(
                    "Déjà suivie" if k in tracked else "Ajouter au suivi",
                    key=k,
                    disabled=k in tracked,
                ):
                    tracked[k] = {
                        **{
                            field: job[field]
                            for field in ("title", "company", "url", "location")
                        },
                        "status": STEPS[0],
                        "date": v2.today(),
                        "notes": "",
                        "availability": "Dans le flux",
                    }
                    save(TRACK, tracked)
                    st.rerun()
with follow:
    if not tracked:
        st.info("Ajoutez une offre depuis les résultats pour suivre vos démarches.")
    else:
        st.download_button(
            "Exporter mon suivi",
            json.dumps(tracked, ensure_ascii=False, indent=2),
            "suivi.json",
        )
        if st.button("Vérifier les liens et détecter les offres expirées"):
            with st.spinner(
                "Vérification des pages de candidature…"
            ), ThreadPoolExecutor(4) as pool:
                for item, status in zip(
                    tracked.values(), pool.map(v2.check_link, tracked.values())
                ):
                    item["availability"] = status
            save(TRACK, tracked)
        choice = st.multiselect("Filtrer les candidatures", STEPS)
        for k, item in tracked.items():
            if choice and item["status"] not in choice:
                continue
            with st.expander(f'{item["company"]} · {item["title"]} — {item["status"]}'):
                st.caption(
                    f'{item["availability"]} · Ajout le {item["date"]} · {item["location"]}'
                )
                st.link_button("Consulter l’annonce", item["url"])
                with st.form("edit" + k):
                    step = st.selectbox(
                        "Étape", STEPS, index=STEPS.index(item["status"])
                    )
                    notes = st.text_area("Notes et prochaine relance", item["notes"])
                    if st.form_submit_button("Enregistrer"):
                        item.update(status=step, notes=notes)
                        save(TRACK, tracked)
                        st.rerun()
