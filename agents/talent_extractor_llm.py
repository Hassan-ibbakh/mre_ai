"""
Agent LLM d'extraction de profils de talents marocains.

Remplace les heuristiques regex de l'ancien `extract_profile_from_entry` :
on donne un texte brut (titre + description/snippet + contexte de la source)
a un modele Groq, qui repond avec un JSON structure decrivant le profil
(ou indique qu'il ne s'agit pas d'un talent).

Ce module est volontairement independant du reste de `agents/` pour rester
facile a brancher : il n'a besoin que d'une cle Groq.
"""
import json
import logging
import os
import re
from typing import Any, Dict, Optional

from groq import Groq

logger = logging.getLogger("mre_ai")

# Meme taxonomie que OBSERVATORY_DOMAINS dans app.py -- a garder synchronise.
VALID_DOMAINS = [
    "tech", "health", "education", "agriculture", "industry",
    "finance", "creative", "social", "other",
]

EXTRACTION_MODEL = os.environ.get("GROQ_EXTRACTOR_MODEL", "llama-3.3-70b-versatile")

# Longueur max du texte envoye au modele et taille max de la reponse -- reduites
# au strict necessaire pour economiser le quota de tokens/jour (le prompt
# systeme est renvoye a CHAQUE appel, donc chaque token compte ici).
MAX_CONTENT_CHARS = 1200
MAX_COMPLETION_TOKENS = 300

SYSTEM_PROMPT = f"""Analyse cet extrait (article/bio) et determine s'il decrit UN SEUL talent \
marocain individuel (personne precise, marocaine de nationalite/origine : entrepreneur, \
chercheur, ingenieur, expert, laureat...), pas une entreprise/institution/actualite generale.

Reponds UNIQUEMENT en JSON, format exact :
{{"is_talent": bool, "confidence": 0-1, "name": "nom complet ou vide", "sector": un mot parmi {VALID_DOMAINS}, "country": "pays actuel ou Maroc", "expertise_tags": ["3-5 mots-cles fr"], "years_experience": int ou null, "short_bio": "1-2 phrases reformulees, jamais copiees"}}

is_talent=false si :
- pas une personne identifiable (entreprise, ville, evenement, actualite generale)
- personne non explicitement marocaine (mention de "Maroc" dans un contexte sans lien avec la nationalite de la personne ne suffit pas)
- plusieurs personnes citees ("X et Y", liste de noms) -> toujours false, meme si individuellement pertinentes
- nom generique/anonyme (pas de vrai nom propre donne)
- politicien/elu/responsable gouvernemental OU personnalite sportive (athlete, entraineur, joueur...) sauf si presente explicitement comme entrepreneur/expert dans un domaine non-sportif/non-politique. En cas de doute -> false.

N'invente rien (null/vide si absent du texte). confidence>0.6 requis pour publication auto."""


def _get_client() -> Groq:
    api_key = os.environ.get("GROQ_API_KEY_EXTRACTOR") or os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Aucune cle Groq trouvee pour l'extraction de talents. "
            "Definissez GROQ_API_KEY_EXTRACTOR ou GROQ_API_KEY dans .env."
        )
    return Groq(api_key=api_key)


def _strip_json_fences(raw: str) -> str:
    return re.sub(r"^```json|^```|```$", "", raw.strip(), flags=re.MULTILINE).strip()


# Filtres de securite appliques APRES la reponse du LLM (defense en profondeur) :
# meme si le modele se trompe occasionnellement, ces regles simples rattrapent
# les cas les plus evidents sans cout supplementaire.
_GENERIC_NAME_MARKERS = [
    "inconnu", "unknown", "anonyme", "sans nom", "non precise", "non identifie",
]
_GENERIC_NAME_PREFIXES = ("un ", "une ", "le ", "la ", "les ", "des ", "ce ", "cette ")
_MULTI_PERSON_MARKERS = [" et ", " and ", ",", "&"]


def _looks_like_single_real_name(name: str) -> bool:
    lowered = name.lower().strip()
    if not lowered:
        return False
    if any(marker in lowered for marker in _GENERIC_NAME_MARKERS):
        return False
    if lowered.startswith(_GENERIC_NAME_PREFIXES):
        return False
    if any(marker in name for marker in _MULTI_PERSON_MARKERS):
        return False
    # Un vrai nom de personne contient generalement au moins deux "mots"
    # commencant par une majuscule -- on accepte aussi bien "Yassin" que
    # "TALSSIS" (nom de famille tout en capitales, convention frequente
    # dans les documents francophones/administratifs).
    words = re.split(r"[\s\-]+", name.strip())
    significant_words = [w for w in words if len(w) >= 2 and w[0].isupper()]
    if len(significant_words) < 2:
        return False
    return True


def extract_talent_profile(
    title: str,
    text: str,
    source_name: str = "",
    source_url: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Analyse un texte brut et retourne un profil de talent structure, ou None
    si le texte n'a pas ete juge pertinent (is_talent=false, confidence trop basse,
    ou erreur de traitement).
    """
    combined = f"Titre: {title}\n\nContenu: {text}".strip()
    if not combined or len(combined) < 20:
        return None

    client = _get_client()

    try:
        response = client.chat.completions.create(
            model=EXTRACTION_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": combined[:MAX_CONTENT_CHARS]},
            ],
            temperature=0.1,
            max_tokens=MAX_COMPLETION_TOKENS,
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content
    except Exception:
        logger.exception("Erreur lors de l'appel Groq pour l'extraction de talent")
        return None

    try:
        data = json.loads(_strip_json_fences(raw))
    except json.JSONDecodeError:
        logger.warning("Reponse JSON invalide de l'extracteur LLM : %s", raw[:200])
        return None

    if not data.get("is_talent"):
        return None
    if float(data.get("confidence") or 0) < 0.6:
        return None

    name = (data.get("name") or "").strip()
    if not name or len(name) > 120:
        return None
    if not _looks_like_single_real_name(name):
        logger.info("Profil rejete (nom generique ou multi-personnes) : '%s'", name)
        return None

    sector = data.get("sector") if data.get("sector") in VALID_DOMAINS else "other"
    tags = data.get("expertise_tags") or []
    if not isinstance(tags, list):
        tags = []

    return {
        "title": name,
        "sector": sector,
        "country": (data.get("country") or "Maroc").strip() or "Maroc",
        "expertise_tags": ", ".join(str(t).strip() for t in tags if str(t).strip()),
        "years_experience": data.get("years_experience") if isinstance(data.get("years_experience"), int) else None,
        "description": (data.get("short_bio") or "").strip(),
        "source_url": source_url,
        "source_name": source_name or "Source externe",
        "image_url": "",
    }