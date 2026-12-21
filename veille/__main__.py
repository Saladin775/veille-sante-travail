"""Lancement quotidien : python -m veille

1. récupère les nouveautés de chaque source
2. ajoute les nouvelles à data/items.json (sans doublon)
3. résume les items qui n'ont pas encore de résumé
4. régénère le site (site/index.html)
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import config, sources, summarize, render

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "items.json"
STATE = ROOT / "data" / "state.json"


def load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def main() -> None:
    items: dict[str, dict] = {i["id"]: i for i in load(DATA, [])}
    state = load(STATE, {})
    report = {}

    jobs = [(f[0], (lambda f=f: sources.fetch_rss(*f))) for f in config.RSS_FEEDS]
    jobs += [("pubmed", sources.fetch_pubmed),
             ("jorf", lambda: sources.fetch_jorf(state)),
             ("euosha", sources.fetch_euosha),
             ("inrs", sources.fetch_inrs),
             ("cass", lambda: sources.fetch_cass(state)),
             ("jade", lambda: sources.fetch_jade(state))]

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for name, job in jobs:
        try:
            got = job()
        except Exception as e:  # une source en panne ne bloque pas les autres
            report[name] = f"ERREUR : {e}"[:200]
            print(f"- {name} : {report[name]}")
            continue
        new = 0
        for it in got:
            if it["id"] not in items:
                it["fetched_at"] = now
                items[it["id"]] = it
                new += 1
        report[name] = f"{len(got)} lus, {new} nouveaux"
        print(f"- {name} : {report[name]}")

    # PubMed : les items enregistrés avant le 19/12/2026 portaient la date de collecte au lieu
    # de leur date de mise en ligne. On la corrige une fois pour toutes.
    old = [k.split(":", 1)[1] for k, v in items.items() if k.startswith("pubmed:") and not v.get("date_ok")]
    if old:
        try:
            for pmid, d in sources.pubmed_dates(old).items():
                items[f"pubmed:{pmid}"].update(date=d, date_ok=True)
        except Exception as e:
            print(f"- correction des dates PubMed impossible : {e}")
    # Errata PubMed déjà enregistrés
    items = {k: v for k, v in items.items() if not (k.startswith("pubmed:") and sources._is_erratum(v["title"]))}

    # Conservation limitée dans le temps
    cutoff = (date.today() - timedelta(days=config.KEEP_DAYS)).isoformat()
    items = {k: v for k, v in items.items() if v["date"] >= cutoff}

    ordered = sorted(items.values(), key=lambda i: (i["date"], i.get("fetched_at", "")), reverse=True)
    n = summarize.summarize(ordered)
    print(f"- résumés : {n} nouveaux")
    report["résumés"] = summarize.last_error or f"{n} nouveaux"

    state["last_run"] = now
    state["report"] = report
    pending = sum(1 for i in ordered if not i.get("summary"))
    state["alerts"] = ([f"Résumés en échec : {summarize.last_error} ({pending} items sans résumé)."]
                       if summarize.last_error else [])
    state["alerts"] += [f"Source en erreur : {k}" for k, v in report.items()
                        if v.startswith("ERREUR") and k != "anses"]
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(json.dumps(ordered, ensure_ascii=False, indent=1), encoding="utf-8")
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    render.render(ordered, state, ROOT / "site")


if __name__ == "__main__":
    main()
