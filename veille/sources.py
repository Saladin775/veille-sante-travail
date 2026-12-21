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
import time
import unicodedata
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime

import requests
from bs4 import BeautifulSoup
from lxml import etree

from . import config

UA = "veille-medecine-travail/1.0 (agregateur personnel de sources officielles)"
TIMEOUT = 60


RETRY_STATUS = {403, 429, 500, 502, 503, 504}
RETRY_WAIT = (10, 30)  # secondes entre deux essais


def _get(url: str, **kw) -> requests.Response:
    """GET avec nouvel essai : certains sites (ex. Santé publique France) renvoient
    parfois un refus ou une erreur passagère qui disparaît quelques secondes plus tard."""
    for wait in (*RETRY_WAIT, None):
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT, **kw)
            if r.status_code not in RETRY_STATUS or wait is None:
                r.raise_for_status()
                return r
        except (requests.ConnectionError, requests.Timeout):
            if wait is None:
                raise
        time.sleep(wait)
    raise RuntimeError("inaccessible")  # jamais atteint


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


def _pubmed_date(art) -> str | None:
    """Date de mise en ligne sur PubMed (celle qui sert à la recherche « edat »)."""
    for status in ("entrez", "pubmed"):
        d = art.find(f".//PubmedData/History/PubMedPubDate[@PubStatus='{status}']")
        if d is not None:
            try:
                return date(int(d.findtext("Year")), int(d.findtext("Month")), int(d.findtext("Day"))).isoformat()
            except (TypeError, ValueError):
                continue
    return None


def _is_erratum(title: str) -> bool:
    t = title.lower()
    return bool(re.search(r"\b(erratum|corrigendum|retraction)\b", t)) or t.startswith(("correction to", "correction:"))


def _pubmed_efetch(ids: list[str]):
    params = dict(db="pubmed", id=",".join(ids), retmode="xml")
    if os.environ.get("NCBI_API_KEY"):
        params["api_key"] = os.environ["NCBI_API_KEY"]
    return etree.fromstring(_get(EUTILS + "efetch.fcgi", params=params).content)


def pubmed_dates(pmids: list[str]) -> dict[str, str]:
    """PMID -> date de mise en ligne, pour corriger les items déjà enregistrés."""
    out = {}
    for k in range(0, len(pmids), 200):
        for art in _pubmed_efetch(pmids[k:k + 200]).iter("PubmedArticle"):
            d = _pubmed_date(art)
            if d:
                out[art.findtext(".//PMID")] = d
    return out


def fetch_pubmed() -> list[dict]:
    params = dict(db="pubmed", term=config.PUBMED_QUERY, reldate=config.PUBMED_DAYS,
                  datetype="edat", retmode="json", retmax=200)
    if os.environ.get("NCBI_API_KEY"):
        params["api_key"] = os.environ["NCBI_API_KEY"]
    ids = _get(EUTILS + "esearch.fcgi", params=params).json()["esearchresult"]["idlist"]
    if not ids:
        return []
    items = []
    for art in _pubmed_efetch(ids).iter("PubmedArticle"):
        pmid = art.findtext(".//PMID")
        title = _clean(etree.tostring(art.find(".//ArticleTitle"), encoding="unicode", method="text"))
        if _is_erratum(title):
            continue
        journal = art.findtext(".//ISOAbbreviation") or art.findtext(".//Journal/Title") or ""
        abstract = " ".join(
            ((a.get("Label") + " : ") if a.get("Label") else "") + "".join(a.itertext())
            for a in art.iter("AbstractText"))
        items.append(dict(id=f"pubmed:{pmid}", source=f"PubMed · {journal}", category=config.ETUDES,
                          title=title, url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                          date=_pubmed_date(art) or date.today().isoformat(), date_ok=True,
                          text=abstract[:8000]))
    return items


# ---------------------------------------------------------------- EU-OSHA
# Le flux RSS « publications » d'EU-OSHA répète la même publication 10 fois
# (constaté en décembre 2026) : on lit la page des publications à la place.

def fetch_euosha() -> list[dict]:
    soup = BeautifulSoup(_get(config.EUOSHA_URL).text, "lxml")
    cutoff = (date.today() - timedelta(days=config.RSS_MAX_AGE_DAYS)).isoformat()
    found: dict[str, dict] = {}
    for t in soup.select("time[datetime]"):
        # Remonte jusqu'au bloc qui contient la date et les liens d'une seule publication
        node, links = t, []
        for _ in range(5):
            node = node.parent
            if node is None:
                break
            links = [a for a in node.select('a[href^="/en/publications/"]') if a["href"].count("/") == 3]
            hrefs = {a["href"] for a in links}
            if len(hrefs) > 1:
                links = []
                break
            if hrefs:
                break
        if not links:
            continue
        d = t["datetime"][:10]
        if d < cutoff:
            continue
        ok = lambda c: c and c not in ("Go to home page", "See more") and not c.endswith("…") and not c.startswith("cover of")
        # Titre : texte d'un lien en priorité, sinon texte alternatif de la couverture
        candidates = ([c for c in (a.get_text(" ", strip=True) for a in node.select("a")) if ok(c)]
                      or [c for c in (img.get("alt", "") for img in node.select("img")) if ok(c)])
        url = "https://osha.europa.eu" + links[0]["href"]
        if url in found or not candidates:
            continue
        found[url] = dict(id=url, source="EU-OSHA", category=config.RECOMMANDATIONS,
                          title=max(candidates, key=len), url=url, date=d, text="")
    for it in found.values():  # texte de présentation, pour le résumé
        try:
            page = BeautifulSoup(_get(it["url"]).text, "lxml")
            meta = page.find("meta", attrs={"name": "description"}) or page.find("meta", attrs={"property": "og:description"})
            body = page.select_one(".field--name-body, .publication-body, main")
            it["text"] = ((meta.get("content", "") if meta else "") + " " +
                          (body.get_text(" ", strip=True)[:4000] if body else "")).strip()
        except Exception:
            pass
    return list(found.values())


# ---------------------------------------------------------------- Journal officiel

DILA = "https://echanges.dila.gouv.fr/OPENDATA/"


def _dila_archives(fonds: str, state: dict, key: str, first: int, parse) -> list[dict]:
    """Archives quotidiennes d'un fonds open data DILA pas encore traitées.
    Si le serveur coupe en cours de route, on garde ce qui a été lu et l'état
    n'avance que jusqu'à la dernière archive lue : la suite est reprise au passage suivant."""
    base = DILA + fonds + "/"
    archives = sorted(set(re.findall(rf'href="({fonds}_\d{{8}}-\d{{6}}\.tar\.gz)"', _get(base).text)))
    last = state.get(key)
    todo = archives[-first:] if last is None else [a for a in archives if a > last]
    items = []
    for name in todo:
        try:
            items += parse(_get(base + name).content)
            # une même décision peut revenir dans plusieurs archives (mise à jour) : on garde la dernière
            items = list({i["id"]: i for i in items}.values())
        except Exception as e:
            if not items and name == todo[0]:
                raise
            print(f"- {fonds} : arrêt sur {name} ({e}), reprise au prochain passage")
            break
        state[key] = name
    return items


def fetch_jorf(state: dict) -> list[dict]:
    """Journal officiel : premier lancement = environ un mois d'archives."""
    return _dila_archives("JORF", state, "jorf_last_archive", 30, _parse_jorf_archive)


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


# ---------------------------------------------------------------- Jurisprudence (open data DILA, sans clé)
# CASS : arrêts de la Cour de cassation publiés au Bulletin.
# JADE : Conseil d'État et cours administratives d'appel ; on ne garde que les décisions
#        publiées ou mentionnées au recueil Lebon (les inédites sont ~130 par jour).

def _xml_text(r, tag: str) -> str:
    e = r.find(".//" + tag)
    return _clean(etree.tostring(e, encoding="unicode")) if e is not None else ""


def _parse_juri_archive(blob: bytes, fonds: str) -> list[dict]:
    recent = (date.today() - timedelta(days=config.JURI_MAX_AGE_DAYS)).isoformat()
    items = []
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        for m in tar:
            if not (m.isfile() and m.name.endswith(".xml")):
                continue
            if fonds == "JADE" and "/publie/" not in m.name:
                continue
            r = etree.fromstring(tar.extractfile(m).read())
            d = r.findtext(".//DATE_DEC") or ""
            if d < recent:
                continue
            sommaire = _xml_text(r, "SOMMAIRE")
            body = _xml_text(r, "CONTENU")
            if fonds == "CASS":
                chambre = (r.findtext(".//FORMATION") or "").upper()
                rules = config.CASS_CHAMBRES.get(chambre)
                if rules is None:
                    continue
                kw_sommaire, kw_corps = rules
                if not (matches(sommaire, kw_sommaire) or matches(body, kw_corps)):
                    continue
            else:
                if not matches(sommaire + " " + body, config.JADE_KEYWORDS):
                    continue
            cid = r.findtext(".//ID")
            path = "juri" if fonds == "CASS" else "ceta"
            items.append(dict(id=f"{fonds.lower()}:{cid}", source="Cour de cassation" if fonds == "CASS" else "Juridiction administrative",
                              category=config.JURISPRUDENCE,
                              title=(r.findtext(".//TITRE") or cid).strip(),
                              url=f"https://www.legifrance.gouv.fr/{path}/id/{cid}", date=d,
                              text=(("Sommaire : " + sommaire + "\n") if sommaire else "") + body[:12000]))
    return items


def fetch_cass(state: dict) -> list[dict]:
    return _dila_archives("CASS", state, "cass_last_archive", 15, lambda b: _parse_juri_archive(b, "CASS"))


def fetch_jade(state: dict) -> list[dict]:
    return _dila_archives("JADE", state, "jade_last_archive", 15, lambda b: _parse_juri_archive(b, "JADE"))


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
