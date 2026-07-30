"""
Script de nettoyage retroactif de l'Observatoire des Talents.

A lancer UNE FOIS pour assainir la base apres la mise a jour des regles de
l'agent d'extraction (exclusion sport/politique, noms generiques, groupes de
personnes, restes de l'ancien systeme). Les nouvelles regles ne s'appliquent
qu'aux NOUVEAUX profils decouverts -- ce script les applique retroactivement
a ce qui est deja en base.

Par defaut, les profils suspects sont DESACTIVES (is_active=False), jamais
supprimes -- tu peux les revoir dans /admin et les reactiver si le script
s'est trompe, ou les supprimer definitivement une fois confirme.

Usage :
    python cleanup_existing_posts.py            # dry-run : affiche ce qui serait desactive
    python cleanup_existing_posts.py --apply     # applique reellement la desactivation
    python cleanup_existing_posts.py --apply --delete   # supprime au lieu de desactiver
"""
import argparse
import re
import sys

from app import app, db, Post
from agents.talent_extractor_llm import (
    _GENERIC_NAME_MARKERS,
    _GENERIC_NAME_PREFIXES,
    _MULTI_PERSON_MARKERS,
)

# Mots-cles qui trahissent un profil sportif ou politique (memes categories
# que le prompt de l'extracteur LLM exclut desormais a la source).
SPORT_KEYWORDS = [
    "football", "soccer", "footballeur", "athlete", "athletisme", "athlète",
    "sportif", "sport", "joueur", "striker", "entraineur", "coach",
    "world cup", "coupe du monde", "national team", "tactics",
]
POLITICS_KEYWORDS = [
    "politique", "maire", "gouvernement", "diplomatie", "parti", "elections",
    "ministre", "depute", "senateur", "president de la republique",
]
# Marqueurs d'entreprise/organisation (pas une personne), pour rattraper des
# cas comme "Wright Corporation" que le filtre de nom seul ne detecte pas.
ORG_MARKERS = [
    "corporation", "corp", "inc", "ltd", "sarl", "sa ", " group", "groupe",
    "company", "compagnie", "association", "fondation", "federation",
]
# Signature litterale de l'ancien systeme regex (valeur par defaut codee en
# dur dans l'ancien extract_profile_from_entry) -- si un profil a exactement
# ces tags, c'est un reste d'avant la mise a jour.
LEGACY_TAG_SIGNATURE = "talent, monitor"


def _is_multi_person_or_generic(title: str) -> str | None:
    """Retourne la raison si le nom est un groupe de personnes ou une description
    generique/anonyme -- ces cas sont surs a auto-desactiver (jamais un vrai profil)."""
    lowered = title.lower().strip()
    if any(marker in lowered for marker in _GENERIC_NAME_MARKERS):
        return "nom generique ou anonyme"
    if lowered.startswith(_GENERIC_NAME_PREFIXES):
        return "description generique, pas un nom propre"
    if any(marker in title for marker in _MULTI_PERSON_MARKERS):
        return "plusieurs personnes citees dans un seul profil"
    return None


def _has_incomplete_name(title: str) -> bool:
    """Un seul 'mot' dans le nom (ex: pseudo GitHub 'Anas', 'Nadia') : pas
    forcement faux, juste incomplet -- a verifier a la main, pas a auto-supprimer."""
    words = re.split(r"[\s\-]+", title.strip())
    significant_words = [w for w in words if len(w) >= 2 and w[0].isupper()]
    return len(significant_words) < 2


def _reason_for_removal(post: Post) -> str | None:
    title_lower = post.title.lower()
    tags_lower = (post.expertise_tags or "").lower()
    desc_lower = (post.description or "").lower()
    haystack = f"{title_lower} {tags_lower} {desc_lower}"

    multi_or_generic = _is_multi_person_or_generic(post.title)
    if multi_or_generic:
        return multi_or_generic

    if any(marker in title_lower for marker in ORG_MARKERS):
        return "ressemble a une entreprise/organisation, pas une personne"

    if tags_lower.strip() == LEGACY_TAG_SIGNATURE:
        return "reste de l'ancien systeme (tags placeholder 'Talent, Monitor')"

    if any(kw in haystack for kw in SPORT_KEYWORDS):
        return "profil sportif (exclu par les regles actuelles)"

    if any(kw in haystack for kw in POLITICS_KEYWORDS):
        return "profil politique (exclu par les regles actuelles)"

    return None


def _needs_manual_review(post: Post) -> bool:
    """
    Profil sans source tracable ET non marque auto_discovered : peut etre soit
    un reste de donnees seed anterieures, soit un ajout manuel legitime fait
    depuis /admin -- impossible a trancher automatiquement sans risque de faux
    positif. Liste separee, jamais desactivee automatiquement par ce script.
    """
    return not post.source_url and not post.source_name and not post.auto_discovered


def _looks_non_moroccan(post: Post) -> bool:
    """
    Signal faible : pays different du Maroc ET aucune mention de nationalite/
    origine marocaine dans les tags/description. Ne suffit PAS a rejeter seul
    (beaucoup de MRE legitimes vivent a l'etranger) -- liste juste pour
    verification humaine, jamais d'action automatique.
    """
    country = (post.country or "").strip().lower()
    if country in ("maroc", "morocco", ""):
        return False
    haystack = f"{(post.expertise_tags or '').lower()} {(post.description or '').lower()}"
    return "maroc" not in haystack and "marocain" not in haystack


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Applique reellement les changements (sinon dry-run)")
    parser.add_argument("--delete", action="store_true", help="Supprime au lieu de desactiver (necessite --apply)")
    args = parser.parse_args()

    with app.app_context():
        posts = Post.query.filter_by(is_active=True).all()
        flagged = []
        review = []
        for post in posts:
            reason = _reason_for_removal(post)
            if reason:
                flagged.append((post, reason))
                continue
            review_reasons = []
            if _needs_manual_review(post):
                review_reasons.append("aucune source tracable")
            if _looks_non_moroccan(post):
                review_reasons.append("pays different du Maroc, nationalite non confirmee dans le texte")
            if _has_incomplete_name(post.title):
                review_reasons.append("nom incomplet (un seul mot detecte, pas de nom de famille)")
            if review_reasons:
                review.append((post, review_reasons))

        if review:
            print(f"{len(review)} profil(s) a VERIFIER TOI-MEME (non touches par ce script) :\n")
            for post, reasons in review:
                print(f"  - [{post.id:>4}] {post.title!r:45} -> {', '.join(reasons)}")
            print()

        if not flagged:
            print("Aucun profil suspect (au sens des regles automatiques) trouve.")
            return

        print(f"{len(flagged)} profil(s) suspect(s) sur {len(posts)} profils actifs :\n")
        for post, reason in flagged:
            print(f"  - [{post.id:>4}] {post.title!r:45} -> {reason}")

        if not args.apply:
            print("\nMode dry-run (rien n'a ete modifie). Relance avec --apply pour agir.")
            return

        action = "supprimes" if args.delete else "desactives"
        confirm = input(f"\nConfirmer : {len(flagged)} profil(s) vont etre {action}. Continuer ? [o/N] ")
        if confirm.strip().lower() not in ("o", "oui", "y", "yes"):
            print("Annule.")
            return

        for post, _ in flagged:
            if args.delete:
                db.session.delete(post)
            else:
                post.is_active = False
        db.session.commit()
        print(f"{len(flagged)} profil(s) {action}.")


if __name__ == "__main__":
    sys.exit(main())