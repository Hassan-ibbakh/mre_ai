"""
Decouverte de profils tech marocains via l'API publique GitHub.

On cherche des utilisateurs dont la localisation mentionne le Maroc et qui ont
une bio non vide -- ensuite l'agent LLM d'extraction (talent_extractor_llm)
decide si le profil merite d'etre publie et comment le classer.

Fonctionne sans token (rate limit bas, ~10 req/min) mais on peut fournir
GITHUB_TOKEN pour un rate limit plus confortable (~30 req/min en recherche).
"""
import logging
import os
from typing import Any, Dict, List

import requests

logger = logging.getLogger("mre_ai")

GITHUB_SEARCH_URL = "https://api.github.com/search/users"
LOCATION_QUERIES = ["location:Morocco", "location:Maroc", "location:Casablanca", "location:Rabat"]
MAX_USERS_PER_QUERY = 10


def _headers() -> Dict[str, str]:
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _fetch_user_detail(username: str) -> Dict[str, Any] | None:
    try:
        resp = requests.get(f"https://api.github.com/users/{username}", headers=_headers(), timeout=15)
        if resp.status_code != 200:
            return None
        return resp.json()
    except requests.RequestException:
        logger.exception("Erreur lors de la recuperation du profil GitHub '%s'", username)
        return None


def search_talents_github() -> List[Dict[str, Any]]:
    """
    Retourne une liste d'entrees brutes (title, content, url, source) construites
    a partir des bios GitHub, pretes a etre passees a l'extracteur LLM.
    """
    entries: List[Dict[str, Any]] = []
    seen_usernames = set()

    for location_query in LOCATION_QUERIES:
        try:
            resp = requests.get(
                GITHUB_SEARCH_URL,
                headers=_headers(),
                params={"q": f"{location_query} followers:>20", "per_page": MAX_USERS_PER_QUERY},
                timeout=15,
            )
        except requests.RequestException as exc:
            logger.warning("Recherche GitHub '%s' inaccessible (%s) -- ignoree pour ce cycle.", location_query, exc)
            continue

        if resp.status_code != 200:
            logger.warning("GitHub search a repondu %s pour '%s'", resp.status_code, location_query)
            continue

        for item in resp.json().get("items", []):
            username = item.get("login")
            if not username or username in seen_usernames:
                continue
            seen_usernames.add(username)

            detail = _fetch_user_detail(username)
            if not detail or not detail.get("bio"):
                continue

            name = detail.get("name") or username
            bio = detail.get("bio") or ""
            company = detail.get("company") or ""
            content = f"{bio}. Entreprise/organisation : {company}." if company else bio

            entries.append({
                "title": name,
                "content": content,
                "url": detail.get("html_url", f"https://github.com/{username}"),
                "source": "GitHub",
                "domain_hint": "tech",
            })

    return entries