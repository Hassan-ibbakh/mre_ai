import json
import os
from typing import List, Dict, Any


VALID_SECTORS = {"real_estate", "agriculture", "industry", "tourism"}


def normalize_sector(sector: str | None) -> str | None:
    if not sector:
        return None
    normalized = sector.strip().lower()
    if normalized in VALID_SECTORS:
        return normalized
    aliases = {
        "immobilier": "real_estate",
        "real-estate": "real_estate",
        "agri": "agriculture",
        "agriculture-and-food": "agriculture",
        "industrie": "industry",
        "industrial": "industry",
        "tourisme": "tourism",
    }
    return aliases.get(normalized)


def load_talents_from_source(source: str) -> List[Dict[str, Any]]:
    """Charge des talents depuis un fichier JSON local ou une URL distante si disponible."""
    if not source:
        return []

    if source.startswith("http://") or source.startswith("https://"):
        return []

    if not os.path.exists(source):
        return []

    with open(source, "r", encoding="utf-8") as handle:
        payload = json.load(handle)

    if isinstance(payload, dict):
        payload = payload.get("talents", [])

    talents = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        sector = normalize_sector(item.get("sector"))
        talents.append({
            "title": (item.get("title") or "Talent sans nom").strip(),
            "sector": sector or "real_estate",
            "country": (item.get("country") or "Maroc").strip(),
            "expertise_tags": (item.get("expertise_tags") or "").strip(),
            "years_experience": item.get("years_experience"),
            "description": (item.get("description") or "").strip(),
            "source_url": (item.get("source_url") or "").strip(),
        })
    return talents


def ingest_talents_from_sources(sources: List[str]) -> List[Dict[str, Any]]:
    all_talents = []
    for source in sources:
        all_talents.extend(load_talents_from_source(source))
    return all_talents
