"""
Decouverte de talents marocains via recherche web (Tavily).

Contrairement au flux RSS (sources fixes), ici on interroge activement le web
avec des requetes ciblees par domaine, ce qui permet a l'observatoire de
"chercher lui-meme" de nouveaux profils sans liste de sources predefinie.
"""
import logging
import os
from typing import Any, Dict, List

logger = logging.getLogger("mre_ai")

try:
    from tavily import TavilyClient
except ImportError:  # pragma: no cover
    TavilyClient = None

# Une requete type par domaine de l'Observatoire (OBSERVATORY_DOMAINS dans app.py)
DOMAIN_QUERIES = {
    "tech": "ingenieur OR developpeur marocain talent innovation technologie 2026",
    "health": "chercheur OR medecin marocain distinction sante innovation",
    "education": "professeur OR chercheur marocain education prix international",
    "agriculture": "expert OR entrepreneur marocain agriculture agritech innovation",
    "industry": "ingenieur OR expert marocain industrie usine lean manufacturing",
    "finance": "expert OR analyste marocain finance investissement fintech",
    "creative": "designer OR artiste marocain talent createur distinction",
    "social": "entrepreneur social marocain impact ONG innovation",
    "other": "talent marocain laureat prix international entrepreneur",
}

MAX_RESULTS_PER_DOMAIN = 2

# Requetes dediees aux ARTICLES D'ACTUALITE parlant de talents marocains
# (distinctions, recompenses, succes entrepreneurial, publications...), par
# opposition aux requetes DOMAIN_QUERIES ci-dessus qui ciblent plutot des
# pages/profils generiques par secteur. Formulees comme des titres d'articles
# pour matcher le style journalistique.
NEWS_ARTICLE_QUERIES = [
    "marocain récompensé à l'étranger 2026",
    "talent marocain distinction internationale",
    "MRE réussite entrepreneuriale Maroc",
    "chercheur marocain découverte publication scientifique",
    "startup fondée par un marocain à l'étranger",
    "marocain classé parmi les meilleurs au monde",
    "diaspora marocaine success story",
    "jeune marocain primé innovation",
]

MAX_RESULTS_PER_NEWS_QUERY = 2
NEWS_RECENCY_DAYS = 60  # ne remonte que les articles publies dans les N derniers jours


def _get_client():
    if TavilyClient is None:
        raise RuntimeError(
            "Le package 'tavily-python' n'est pas installe. Ajoutez-le a requirements.txt "
            "(pip install tavily-python)."
        )
    api_key = os.environ.get("TAVILY_API_KEY")
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY manquante dans l'environnement (.env).")
    return TavilyClient(api_key=api_key)


def search_talents_web(domains: List[str] | None = None) -> List[Dict[str, Any]]:
    """
    Interroge Tavily pour chaque domaine et retourne une liste d'entrees brutes
    (title, content, url, source) pretes a etre passees a l'extracteur LLM.
    """
    domains = domains or list(DOMAIN_QUERIES.keys())
    client = _get_client()
    results: List[Dict[str, Any]] = []

    for domain in domains:
        query = DOMAIN_QUERIES.get(domain)
        if not query:
            continue
        try:
            response = client.search(
                query=query,
                search_depth="basic",
                max_results=MAX_RESULTS_PER_DOMAIN,
                include_answer=False,
            )
        except Exception:
            logger.exception("Erreur Tavily pour le domaine '%s'", domain)
            continue

        for item in response.get("results", []):
            title = (item.get("title") or "").strip()
            content = (item.get("content") or "").strip()
            url = item.get("url") or ""
            if not title and not content:
                continue
            results.append({
                "title": title,
                "content": content,
                "url": url,
                "source": "Recherche web (Tavily)",
                "domain_hint": domain,
            })

    return results


def search_talent_articles() -> List[Dict[str, Any]]:
    """
    Recherche specifiquement des ARTICLES D'ACTUALITE parlant de talents
    marocains (recompenses, succes, publications...), via le mode "news" de
    Tavily -- plus adapte aux vrais articles de presse que la recherche
    generique de search_talents_web(), qui cible plutot des pages/profils.
    """
    client = _get_client()
    results: List[Dict[str, Any]] = []

    for query in NEWS_ARTICLE_QUERIES:
        try:
            response = client.search(
                query=query,
                topic="news",
                search_depth="basic",
                max_results=MAX_RESULTS_PER_NEWS_QUERY,
                days=NEWS_RECENCY_DAYS,
                include_answer=False,
            )
        except Exception:
            logger.exception("Erreur Tavily (recherche d'articles) pour la requete '%s'", query)
            continue

        for item in response.get("results", []):
            title = (item.get("title") or "").strip()
            content = (item.get("content") or "").strip()
            url = item.get("url") or ""
            if not title and not content:
                continue
            results.append({
                "title": title,
                "content": content,
                "url": url,
                "source": "Article de presse (Tavily News)",
                "domain_hint": None,
            })

    return results