"""Récupération des nouveautés, source par source.

Chaque fonction renvoie une liste d'items (dict) :
  id, source, category, title, url, date (AAAA-MM-JJ), text (contenu brut pour le résumé)
Une source en panne est signalée et ignorée : elle ne bloque pas les autres.
"""
from __future__ import annotations

import io
import json
import os
import re
import tarfile
import unicodedata
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime

import requests
from bs4 import BeautifulSoup
from lxml import etree

from . import config

UA = "veille-medecine-travail/1.0 (agregateur personnel de sources officielles)"
TIMEOUT = 60


def _get(url: str, **kw) -> requests.Response:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT, **kw)
    r.raise_for_status()
    return r


def _clean(html_or_text: str | None) -> str:
    if not html_or_text:
        return ""
    txt = BeautifulSoup(html_or_text, "lxml").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", txt).strip()


def _norm(s: str) -> str:
    """Minuscules sans accents ni apostrophes typographiques, pour comparer les mots-clés."""
    s = s.lower().replace("’", "'")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def matches(text: str, keywords: list[str]) -> bool:
    t = _norm(text)
    return any(re.search(r"\b" + re.escape(_norm(k)) + r"\b", t) for k in keywords)


# ---------------------------------------------------------------- RSS

def _parse_date(raw: str | None) -> str | None:
    """Date RSS (RFC 822, ISO ou JJ/MM/AAAA) -> AAAA-MM-JJ, ou None si absente/illisible."""
    if not raw or not raw.strip():
        return None
    raw = raw.strip()
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except Exception:
        pass
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(raw[:len(raw)], fmt).date().isoformat()
        except ValueError:
            continue
    m = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
    return m.group(1) if m else None


def fetch_rss(feed_id, name, category, url, use_filter) -> list[dict]:
    root = etree.fromstring(_get(url).content, etree.XMLParser(recover=True))
    if root is None:
        raise ValueError("flux illisible (page anti-robot ou XML invalide)")
    if root.tag != "rss" and not root.tag.endswith("RDF"):
        raise ValueError("réponse non RSS (probablement une page anti-robot)")
    cutoff = (date.today() - timedelta(days=config.RSS_MAX_AGE_DAYS)).isoformat()
    items = []
    for it in root.iter("item"):
        t = it.find("title")
        title = _clean("".join(t.itertext())) if t is not None else ""
        link = (it.findtext("link") or "").strip().replace("/index.php/", "/")
        desc = _clean(it.findtext("description"))
        if not title or not link:
            continue
        if use_filter and not matches(title + " " + desc, config.JORF_KEYWORDS + ["travail", "professionnel"]):
            continue
        # Sans date de publication, on ignore l'item : ce sont surtout des pages de rubrique
        # ou d'anciens contenus remis en ligne, pas de l'actualité.
        d = it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")
        d = _parse_date(d)
        if d is None:
            continue
        if d < cutoff:
            continue
        items.append(dict(id=link, source=name, category=category,
                          title=title, url=link, date=d, text=desc[:6000]))
    return items


# ---------------------------------------------------------------- PubMed

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"


def fetch_pubmed() -> list[dict]:
    params = dict(db="pubmed", term=config.PUBMED_QUERY, reldate=config.PUBMED_DAYS,
                  datetype="edat", retmode="json", retmax=200)
    if os.environ.get("NCBI_API_KEY"):
        params["api_key"] = os.environ["NCBI_API_KEY"]
    ids = _get(EUTILS + "esearch.fcgi", params=params).json()["esearchresult"]["idlist"]
    if not ids:
        return []
    xml = _get(EUTILS + "efetch.fcgi", params=dict(db="pubmed", id=",".join(ids), retmode="xml")).content
    root = etree.fromstring(xml)
    items = []
    for art in root.iter("PubmedArticle"):
        pmid = art.findtext(".//PMID")
        title = _clean(etree.tostring(art.find(".//ArticleTitle"), encoding="unicode", method="text"))
        journal = art.findtext(".//ISOAbbreviation") or art.findtext(".//Journal/Title") or ""
        abstract = " ".join(
            ((a.get("Label") + " : ") if a.get("Label") else "") + "".join(a.itertext())
            for a in art.iter("AbstractText"))
        items.append(dict(id=f"pubmed:{pmid}", source=f"PubMed · {journal}", category=config.ETUDES,
                          title=title, url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                          date=date.today().isoformat(), text=abstract[:8000]))
    return items


# ---------------------------------------------------------------- Journal officiel

DILA_JORF = "https://echanges.dila.gouv.fr/OPENDATA/JORF/"


def fetch_jorf(state: dict) -> list[dict]:
    """Télécharge les archives quotidiennes du JO pas encore traitées et filtre les textes."""
    listing = _get(DILA_JORF).text
    archives = sorted(set(re.findall(r'href="(JORF_\d{8}-\d{6}\.tar\.gz)"', listing)))
    last = state.get("jorf_last_archive")
    if last is None:  # premier lancement : environ un mois d'archives
        todo = archives[-30:]
    else:
        todo = [a for a in archives if a > last]
    items = []
    for name in todo:
        items += _parse_jorf_archive(_get(DILA_JORF + name).content)
        state["jorf_last_archive"] = name
    return items


def _parse_jorf_archive(blob: bytes) -> list[dict]:
    texts, articles = {}, {}
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        for m in tar:
            if not (m.isfile() and m.name.endswith(".xml")):
                continue
            if "/texte/version/" in m.name:
                r = etree.fromstring(tar.extractfile(m).read())
                cid = r.findtext(".//CID") or r.findtext(".//ID")
                texts[cid] = dict(
                    nature=(r.findtext(".//NATURE") or "").upper(),
                    title=(r.findtext(".//TITREFULL") or r.findtext(".//TITRE") or "").strip(),
                    ministere=(r.findtext(".//MINISTERE") or "").strip(),
                    date=r.findtext(".//DATE_PUBLI") or date.today().isoformat(),
                    notice=_clean(etree.tostring(r.find(".//NOTICE"), encoding="unicode")) if r.find(".//NOTICE") is not None else "",
                )
            elif "/article/" in m.name:
                r = etree.fromstring(tar.extractfile(m).read())
                t = r.find(".//CONTEXTE/TEXTE")
                if t is None:
                    continue
                num = r.findtext(".//META_ARTICLE/NUM") or ""
                body = _clean(etree.tostring(r.find(".//BLOC_TEXTUEL"), encoding="unicode")) if r.find(".//BLOC_TEXTUEL") is not None else ""
                articles.setdefault(t.get("cid"), []).append((num, body))
    recent = (date.today() - timedelta(days=10)).isoformat()  # ignore les republications d'anciens textes
    items = []
    for cid, t in texts.items():
        if t["nature"] not in config.JORF_NATURES or t["date"] < recent:
            continue
        if matches(t["title"], config.JORF_EXCLUDE):
            continue
        body = "\n".join(f"Article {n} : {b}" for n, b in articles.get(cid, []))
        if not (matches(t["title"], config.JORF_KEYWORDS)
                or matches(t["notice"] + " " + body, config.JORF_BODY_KEYWORDS)):
            continue
        items.append(dict(id=f"jorf:{cid}", source="Journal officiel", category=config.REGLEMENTATION,
                          title=t["title"], url=f"https://www.legifrance.gouv.fr/jorf/id/{cid}",
                          date=t["date"], text=(t["notice"] + "\n" + body)[:12000],
                          extra=t["ministere"]))
    return items


# ---------------------------------------------------------------- INRS (pas de RSS)

def fetch_inrs() -> list[dict]:
    soup = BeautifulSoup(_get(config.INRS_URL).text, "lxml")
    items, seen = [], set()
    for a in soup.select('a[href*="/actualites/"]'):
        href = a.get("href", "")
        txt = a.get_text(" ", strip=True)
        m = re.match(r"(\d{2})/(\d{2})/(\d{4})\s+(.*)", txt)
        if not m or href in seen:
            continue
        seen.add(href)
        url = href if href.startswith("http") else "https://www.inrs.fr" + href
        d = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        rest = m.group(4)
        # Le lien contient « titre + chapô » : le titre est la balise de titre si elle existe
        h = a.find(["h2", "h3", "h4", "strong", "span"])
        title = h.get_text(" ", strip=True) if h and len(h.get_text(strip=True)) > 10 else rest[:160]
        items.append(dict(id=f"inrs:{url}", source="INRS", category=config.RECOMMANDATIONS,
                          title=title, url=url, date=d, text=rest[:3000]))
    return items


# ---------------------------------------------------------------- Cour de cassation (Judilibre)

JUDILIBRE = "https://api.piste.gouv.fr/cassation/judilibre/v1.0/"


def fetch_judilibre(days: int = 10) -> list[dict]:
    key = os.environ.get("JUDILIBRE_KEY_ID")
    if not key:
        raise RuntimeError("clé PISTE absente (JUDILIBRE_KEY_ID) : source désactivée")
    start = (date.today() - timedelta(days=days)).isoformat()
    items = []
    for chamber in config.JUDILIBRE_CHAMBERS:
        params = dict(jurisdiction="cc", chamber=chamber, date_start=start,
                      publication=config.JUDILIBRE_PUBLICATION, batch_size=50, resolve_references="true")
        r = requests.get(JUDILIBRE + "export", params=params, timeout=TIMEOUT,
                         headers={"KeyId": key, "User-Agent": UA})
        r.raise_for_status()
        data = r.json()
        for d in data.get("results", []):
            text = d.get("text") or ""
            summary = d.get("summary") or ""
            if chamber == "civ2" and not matches(summary + " " + text[:4000], config.JUDILIBRE_CIV2_KEYWORDS):
                continue
            titre = f"Cass. {'soc.' if chamber == 'soc' else '2e civ.'}, {d.get('decision_date')}, n° {d.get('number')}"
            items.append(dict(id=f"judilibre:{d['id']}", source="Cour de cassation", category=config.JURISPRUDENCE,
                              title=titre + (" · " + " / ".join(d.get("themes", [])[:2]) if d.get("themes") else ""),
                              url=f"https://www.courdecassation.fr/decision/{d['id']}",
                              date=d.get("decision_date") or date.today().isoformat(),
                              text=(summary + "\n" + text)[:12000]))
    return items
