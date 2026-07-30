"""
Decouverte DYNAMIQUE de talents marocains.

Ce module garde le meme nom de fonction publique (`discover_talents_from_sources`)
et le meme format de retour que l'ancienne version basee sur des regex, pour
rester compatible avec `agents/__init__.py` et `app.py` sans rien casser.

Ce qui change en interne :
  - En plus des flux RSS/Atom configures dans data/talent_sources.json, on
    interroge aussi le web via Tavily (talent_web_search.py) et l'API GitHub
    (talent_github_source.py) : l'agent "cherche lui-meme" les talents, sans
    liste figee ni saisie manuelle.
  - L'extraction d'un profil a partir d'un texte brut ne se fait plus par
    regex/heuristiques mais par un agent LLM (talent_extractor_llm.py), plus
    robuste et capable de comprendre le contexte.
"""
import json
import logging
import os
import re
import time
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, List
from xml.etree import ElementTree as ET

from .talent_extractor_llm import extract_talent_profile
from .talent_web_search import search_talents_web, search_talent_articles
from .talent_github_source import search_talents_github

logger = logging.getLogger("mre_ai")

DEFAULT_SOURCES_PATH = os.path.join("data", "talent_sources.json")

SIMILARITY_THRESHOLD = 0.87  # au-dela, deux noms sont consideres comme la meme personne


def _normalize_name(name: str) -> str:
    """Minuscules, sans accents, sans ponctuation -- pour comparer deux noms malgre les variantes."""
    decomposed = unicodedata.normalize("NFKD", name)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]", "", without_accents.lower()).strip()


def _is_likely_duplicate(name: str, known_normalized_names) -> bool:
    normalized = _normalize_name(name)
    if not normalized:
        return False
    for existing in known_normalized_names:
        if SequenceMatcher(None, normalized, existing).ratio() >= SIMILARITY_THRESHOLD:
            return True
    return False

# Pre-filtre leger avant d'appeler le LLM sur les flux RSS (evite de payer des
# appels Groq sur des articles clairement hors-sujet). Le LLM reste seul
# decideur final sur ce qui est publie.
DEFAULT_KEYWORDS = [
    "talent", "marocain", "marocaine", "maroc", "prix", "lauréat", "laureat",
    "award", "winner", "innovation", "entrepreneur", "chercheur", "start-up", "startup",
]


# =============================================
# Sources RSS/Atom (inchangees par rapport a l'ancienne version)
# =============================================
def load_sources(source_path: str | None = None) -> List[Dict[str, Any]]:
    path = source_path or DEFAULT_SOURCES_PATH
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if isinstance(payload, dict):
        payload = payload.get("sources", [])
    return payload if isinstance(payload, list) else []


def _read_url(url: str) -> str:
    import urllib.request
    if url.startswith("http://") or url.startswith("https://"):
        request = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "application/rss+xml, application/xml, text/xml, */*;q=0.8",
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
        })
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read().decode("utf-8", errors="ignore")
    if os.path.exists(url):
        with open(url, "r", encoding="utf-8") as handle:
            return handle.read()
    raise FileNotFoundError(f"Source introuvable : {url}")


def _find_first_text(element: ET.Element, tags: List[str], ns: Dict[str, str] | None = None, attr: str | None = None) -> str:
    for tag in tags:
        match = element.find(tag, ns) if ns else element.find(tag)
        if match is None:
            continue
        value = match.attrib.get(attr, "") if attr else (match.text or "").strip()
        if value:
            return value
    return ""


def _parse_rss_entries(xml_text: str) -> List[Dict[str, str]]:
    root = ET.fromstring(xml_text)
    entries: List[Dict[str, str]] = []

    if root.tag == "rss":
        for item in root.findall(".//item"):
            title = _find_first_text(item, ["title"])
            link = _find_first_text(item, ["link"])
            description = _find_first_text(item, ["description", "summary"])
            if title or link:
                entries.append({"title": title, "link": link, "description": description})
        return entries

    if root.tag.startswith("{"):
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns):
            title = _find_first_text(entry, ["atom:title"], ns=ns)
            link = _find_first_text(entry, ["atom:link"], ns=ns, attr="href")
            description = _find_first_text(entry, ["atom:summary", "atom:content"], ns=ns)
            if title or link:
                entries.append({"title": title, "link": link, "description": description})
    return entries


def _fetch_rss_raw_entries(source_path: str | None = None, keywords: List[str] | None = None) -> List[Dict[str, Any]]:
    """Retourne des entrees brutes normalisees (title, content, url, source) depuis les flux RSS."""
    keywords = keywords or DEFAULT_KEYWORDS
    entries: List[Dict[str, Any]] = []

    for source in load_sources(source_path):
        name = source.get("name", "Source")
        url = source.get("url")
        if not url:
            continue
        try:
            xml_text = _read_url(url)
        except Exception as exc:
            logger.warning("Flux '%s' inaccessible (%s) -- source ignoree pour ce cycle.", name, exc)
            continue

        try:
            items = _parse_rss_entries(xml_text)
        except ET.ParseError:
            logger.warning("Flux '%s' n'est pas un XML valide (contenu probablement non-RSS) -- ignore.", name)
            continue
        except Exception:
            logger.exception("Erreur inattendue en parsant le flux '%s'", name)
            continue

        for item in items:
            combined = f"{item.get('title', '')} {item.get('description', '')}".lower()
            if not re.search(r"maroc|marocain|marocaine|mre", combined):
                continue
            if not any(kw in combined for kw in keywords):
                continue
            entries.append({
                "title": item.get("title", ""),
                "content": item.get("description", ""),
                "url": item.get("link", ""),
                "source": name,
            })
    return entries


# =============================================
# Orchestration complete : RSS + Tavily + GitHub + extraction LLM
# =============================================
def discover_talents_from_sources(
    source_path: str | None = None,
    keywords: List[str] | None = None,
    existing_urls: set | None = None,
    existing_titles: set | None = None,
) -> List[Dict[str, Any]]:
    """
    Decouvre des talents marocains de facon autonome sur plusieurs sources
    (RSS, recherche web Tavily, API GitHub), puis fait analyser chaque resultat
    par un agent LLM qui decide si c'est un talent pertinent et structure le profil.

    `existing_urls` (optionnel) : ensemble d'URLs deja presentes en base. Les
    entrees dont l'URL y figure sont ignorees avant meme l'appel LLM, pour
    eviter de repayer des appels Groq sur des sources deja traitees a chaque
    redemarrage/cycle de synchronisation.

    `existing_titles` (optionnel) : ensemble des noms deja presents en base.
    Sert a la dedup approximative (variantes d'orthographe type "Ayoub"/"Ayyoub")
    en plus de la dedup exacte deja geree par app.py.

    Retourne une liste de dicts avec les memes cles que l'ancienne version
    (title, description, source, url, sector, country, expertise_tags,
    years_experience, image_url) pour rester compatible avec app.py.
    """
    existing_urls = existing_urls or set()
    known_normalized_names = {_normalize_name(t) for t in (existing_titles or set())}
    raw_entries: List[Dict[str, Any]] = []

    try:
        raw_entries.extend(_fetch_rss_raw_entries(source_path, keywords))
    except Exception:
        logger.exception("Erreur durant la collecte RSS")

    try:
        raw_entries.extend(search_talents_web())
    except Exception:
        logger.exception("Erreur durant la recherche web Tavily")

    try:
        raw_entries.extend(search_talent_articles())
    except Exception:
        logger.exception("Erreur durant la recherche d'articles Tavily News")

    try:
        raw_entries.extend(search_talents_github())
    except Exception:
        logger.exception("Erreur durant la recherche GitHub")

    before_count = len(raw_entries)
    if existing_urls:
        raw_entries = [e for e in raw_entries if not e.get("url") or e.get("url") not in existing_urls]
    skipped = before_count - len(raw_entries)

    logger.info(
        "Decouverte dynamique : %s entrees brutes a analyser par l'agent LLM (%s deja connues, ignorees).",
        len(raw_entries), skipped,
    )

    discovered: List[Dict[str, Any]] = []

    for index, entry in enumerate(raw_entries):
        if index > 0:
            time.sleep(3.5)  # respecte la limite Groq de 12000 tokens/min (~800 tokens/appel)
        try:
            profile = extract_talent_profile(
                title=entry.get("title", ""),
                text=entry.get("content", ""),
                source_name=entry.get("source", "Source externe"),
                source_url=entry.get("url", ""),
            )
        except Exception:
            logger.exception("Erreur lors de l'extraction LLM pour l'entree '%s'", entry.get("title"))
            continue

        if not profile:
            continue

        key = profile["title"].strip().lower()
        if not key:
            continue
        if _is_likely_duplicate(profile["title"], known_normalized_names):
            logger.info("Profil ignore (doublon probable) : '%s'", profile["title"])
            continue
        known_normalized_names.add(_normalize_name(profile["title"]))

        discovered.append({
            "title": profile["title"],
            "description": profile["description"],
            "source": profile["source_name"],
            "url": profile["source_url"],
            "sector": profile["sector"],
            "country": profile["country"],
            "expertise_tags": profile["expertise_tags"],
            "years_experience": profile["years_experience"],
            "image_url": profile.get("image_url", ""),
        })

    logger.info("Decouverte dynamique : %s profils valides par l'agent LLM.", len(discovered))
    return discovered