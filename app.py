import os
import json
import logging
import re
from flask import Flask, request, jsonify, render_template, redirect, url_for, flash
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from dotenv import load_dotenv
import bcrypt
import markdown
from datetime import datetime, timezone
from sqlalchemy import inspect, text

from agents import create_agent_chain, get_agent as get_agent_chain, get_router_agent, get_observatory_agent, discover_talents_from_sources, start_daily_sync
from agents.sector_agent import ensure_data_files

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mre_ai")

# =============================================
# CONFIGURATION
# =============================================
DEBUG_MODE = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
SECTORS = ["real_estate", "agriculture", "industry", "tourism"]

SECTOR_LABELS = {
    "real_estate": "Immobilier",
    "agriculture": "Agriculture",
    "industry": "Industrie",
    "tourism": "Tourisme",
}

OBSERVATORY_DOMAINS = [
    "tech",
    "health",
    "education",
    "agriculture",
    "industry",
    "finance",
    "creative",
    "social",
    "other",
]

OBSERVATORY_DOMAIN_LABELS = {
    "tech": "Technologie",
    "health": "Santé",
    "education": "Éducation",
    "agriculture": "Agriculture",
    "industry": "Industrie",
    "finance": "Finance",
    "creative": "Créatif",
    "social": "Social",
    "other": "Autre",
}

# Chaque agent (secteur, router, observatoire) peut avoir sa propre cle Groq,
# ex: GROQ_API_KEY_REAL_ESTATE, GROQ_API_KEY_AGRICULTURE, GROQ_API_KEY_INDUSTRY,
# GROQ_API_KEY_TOURISM, GROQ_API_KEY_ROUTER, GROQ_API_KEY_OBSERVATORY.
# Si une cle specifique n'est pas definie, on retombe sur GROQ_API_KEY (cle par defaut).
def get_groq_api_key(agent_key: str) -> str:
    env_name = f"GROQ_API_KEY_{agent_key.upper()}"
    key = os.environ.get(env_name) or os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError(
            f"Aucune cle Groq trouvee pour l'agent '{agent_key}'. "
            f"Definissez {env_name} ou GROQ_API_KEY dans .env."
        )
    return key

# =============================================
# INIT FLASK
# =============================================
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")
if not app.config["SECRET_KEY"]:
    if DEBUG_MODE:
        app.config["SECRET_KEY"] = "dev_secret_key_change_in_production"
        logger.warning("SECRET_KEY absente : cle de developpement utilisee. "
                        "Definissez SECRET_KEY dans .env avant la mise en production.")
    else:
        raise RuntimeError("SECRET_KEY doit etre definie dans l'environnement en production.")

app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///users.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
CORS(app)

# =============================================
# DATABASE (SQLite par defaut)
# =============================================
db = SQLAlchemy(app)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    country = db.Column(db.String(100))
    sector_interest = db.Column(db.String(50))
    budget_min = db.Column(db.Integer)
    budget_max = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def get_id(self):
        return str(self.id)


class Post(db.Model):
    """Un profil / une annonce affiche dans l'Observatoire des Talents Marocains."""
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    sector = db.Column(db.String(50), nullable=False)
    country = db.Column(db.String(100))
    expertise_tags = db.Column(db.String(200))
    years_experience = db.Column(db.Integer)
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    source_url = db.Column(db.String(500))
    source_name = db.Column(db.String(150))
    image_url = db.Column(db.String(500))
    auto_discovered = db.Column(db.Boolean, default=False)

    def sector_label(self):
        return OBSERVATORY_DOMAIN_LABELS.get(self.sector, SECTOR_LABELS.get(self.sector, self.sector))

    def tags_list(self):
        if not self.expertise_tags:
            return []
        return [t.strip() for t in self.expertise_tags.split(",") if t.strip()]

    def initials(self):
        parts = self.title.split()
        letters = "".join(p[0] for p in parts[:2] if p)
        return letters.upper() or "?"


# =============================================
# LOGIN MANAGER
# =============================================
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)


def ensure_post_columns():
    inspector = inspect(db.engine)
    columns = {column["name"] for column in inspector.get_columns("post")}
    with db.engine.begin() as connection:
        if "source_url" not in columns:
            connection.execute(text("ALTER TABLE post ADD COLUMN source_url VARCHAR(500)"))
        if "source_name" not in columns:
            connection.execute(text("ALTER TABLE post ADD COLUMN source_name VARCHAR(150)"))
        if "image_url" not in columns:
            connection.execute(text("ALTER TABLE post ADD COLUMN image_url VARCHAR(500)"))
        if "auto_discovered" not in columns:
            connection.execute(text("ALTER TABLE post ADD COLUMN auto_discovered BOOLEAN DEFAULT 0"))


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# =============================================
# INITIALISATION DES AGENTS
# =============================================
ensure_data_files()
router = get_router_agent()
observatory_agent = get_observatory_agent()
logger.info("Tous les agents sont prets.")

# =============================================
# SYNCHRONISATION AUTOMATIQUE DE L'OBSERVATOIRE
# =============================================

# Le pipeline de decouverte consomme un quota Groq limite (tokens/jour). En
# dev, relancer `python app.py` frequemment ne doit pas re-declencher un
# cycle complet a chaque fois -- on ne relance au demarrage que si la
# derniere synchro remonte a plus de SYNC_MIN_INTERVAL_HOURS.
SYNC_MIN_INTERVAL_HOURS = float(os.environ.get("SYNC_MIN_INTERVAL_HOURS", "6"))
_LAST_SYNC_MARKER = os.path.join("data", ".last_sync_at")


def _hours_since_last_sync() -> float:
    if not os.path.exists(_LAST_SYNC_MARKER):
        return float("inf")
    try:
        with open(_LAST_SYNC_MARKER, "r", encoding="utf-8") as handle:
            last_ts = float(handle.read().strip())
        return (datetime.now(timezone.utc).timestamp() - last_ts) / 3600
    except (ValueError, OSError):
        return float("inf")


def _mark_sync_now():
    try:
        os.makedirs(os.path.dirname(_LAST_SYNC_MARKER), exist_ok=True)
        with open(_LAST_SYNC_MARKER, "w", encoding="utf-8") as handle:
            handle.write(str(datetime.now(timezone.utc).timestamp()))
    except OSError:
        logger.warning("Impossible d'ecrire le marqueur de derniere synchro.")


def sync_talents_dynamic():
    """
    Lance la decouverte AUTONOME de talents (RSS + recherche web Tavily + GitHub
    via agents/talent_monitor.py), et insere en base les nouveaux profils juges
    pertinents par l'agent LLM d'extraction. Aucune saisie manuelle requise.

    Les profils sont publies automatiquement (is_active=True) ; l'admin garde
    la possibilite de desactiver un profil incorrect depuis /admin.
    """
    all_posts = Post.query.all()
    existing_urls = {p.source_url for p in all_posts if p.source_url}
    existing_titles = {p.title.lower() for p in all_posts}
    discovered = discover_talents_from_sources(
        os.path.join("data", "talent_sources.json"),
        existing_urls=existing_urls,
        existing_titles=existing_titles,
    )

    created = 0
    for item in discovered:
        title = item["title"].strip()
        if not title or title.lower() in existing_titles:
            continue
        post = Post(
            title=title,
            sector=item["sector"] or "other",
            country=item["country"] or "Maroc",
            expertise_tags=item.get("expertise_tags", "Talent, Monitor"),
            description=item.get("description", ""),
            years_experience=item.get("years_experience"),
            is_active=True,
            source_url=item.get("url", ""),
            source_name=item.get("source", "Source externe"),
            image_url=item.get("image_url", ""),
            auto_discovered=True,
        )
        db.session.add(post)
        existing_titles.add(title.lower())
        created += 1
    if created:
        db.session.commit()
    _mark_sync_now()
    return created


with app.app_context():
    db.create_all()
    ensure_post_columns()
    admin = User.query.filter_by(email="admin@mre.ai").first()
    if not admin and DEBUG_MODE:
        default_password = os.environ.get("DEFAULT_ADMIN_PASSWORD", "admin123")
        hashed = bcrypt.hashpw(default_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        admin = User(
            email="admin@mre.ai",
            password=hashed,
            country="Maroc",
            sector_interest="real_estate",
        )
        db.session.add(admin)
        db.session.commit()
        logger.warning("Compte admin cree pour le developpement : admin@mre.ai / %s "
                        "-- a changer avant toute mise en production.", default_password)


def _run_startup_sync_and_scheduler():
    """
    Lance le premier cycle de synchro (si le throttle le permet) et demarre le
    scheduler quotidien. Isole volontairement du bloc d'initialisation ci-dessus :
    ce code consomme du quota Groq et ne doit tourner QUE quand on demarre
    vraiment le serveur (`python app.py`), jamais quand `app.py` est simplement
    importe comme module par un autre script (cleanup_existing_posts.py,
    create_admin.py, etc.) -- sinon ces scripts declenchent par erreur un cycle
    de decouverte complet a chaque execution.
    """
    with app.app_context():
        hours_elapsed = _hours_since_last_sync()
        if hours_elapsed >= SYNC_MIN_INTERVAL_HOURS:
            synced_count = sync_talents_dynamic()
            if synced_count:
                logger.info("%s profils de talents decouverts automatiquement dans l'observatoire.", synced_count)
        else:
            logger.info(
                "Synchronisation ignoree au demarrage (derniere synchro il y a %.1fh, seuil %sh). "
                "Utilise le bouton 'Lancer la sync' dans /admin pour forcer un cycle immediat.",
                hours_elapsed, SYNC_MIN_INTERVAL_HOURS,
            )
        start_daily_sync(app, sync_talents_dynamic)

# =============================================
# ROUTES PUBLIQUES (MRE - sans login)
# =============================================
@app.route("/")
def home():
    active_posts = Post.query.filter_by(is_active=True).order_by(Post.created_at.desc()).limit(8).all()
    return render_template("index.html", posts=active_posts, sector_labels=SECTOR_LABELS)


@app.route("/chat")
def chat_page():
    """Page complete de l'assistant IA (chat sectoriel)."""
    return render_template("chat.html")


@app.route("/observatory")
def observatory():
    """Page de l'observatoire des talents marocains, par domaine et par pays."""
    active_posts = Post.query.filter_by(is_active=True).order_by(Post.created_at.desc()).all()
    countries = sorted({p.country for p in active_posts if p.country})
    return render_template(
        "observatory.html",
        posts=active_posts,
        sector_labels=OBSERVATORY_DOMAIN_LABELS,
        sectors=OBSERVATORY_DOMAINS,
        countries=countries,
    )


@app.route("/api/chat", methods=["POST"])
def chat():
    """Endpoint public pour le chat sectoriel - accessible sans authentification."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Requete invalide"}), 400

    user_message = data.get("message", "").strip()

    if not user_message:
        return jsonify({"error": "Message vide"}), 400

    if len(user_message) > 1000:
        return jsonify({"error": "Message trop long (1000 caracteres maximum)"}), 400

    try:
        requested_sector = data.get("sector")
        if requested_sector in SECTORS:
            sector = requested_sector
        else:
            sector = router.invoke({"input": user_message}).content.strip().lower()
            if sector not in SECTORS:
                sector = "real_estate"

        chain = get_agent_chain(sector)
        context_extra = " L'utilisateur est un MRE interesse par l'investissement au Maroc."
        full_prompt = user_message + context_extra

        response = chain.invoke({"input": full_prompt})
        answer = response["answer"]

        answer_html = markdown.markdown(answer, extensions=["extra", "nl2br"])
        answer_html = re.sub(r"<script.*?>.*?</script>", "", answer_html, flags=re.DOTALL)

        sources = []
        for doc in response.get("context", []):
            if hasattr(doc, "metadata") and "source" in doc.metadata:
                sources.append(os.path.basename(doc.metadata["source"]))
        sources = list(set(sources))

        return jsonify({
            "response": answer_html,
            "raw_response": answer,
            "sources": sources,
            "sector": sector,
            "sector_label": SECTOR_LABELS.get(sector, sector),
        })
    except Exception:
        logger.exception("Erreur lors du traitement de la question")
        return jsonify({"error": "Une erreur est survenue. Veuillez reessayer."}), 500


@app.route("/api/observatory-chat", methods=["POST"])
def observatory_chat():
    """Agent conversationnel de l'Observatoire des Competences : l'utilisateur decrit
    un besoin en langage naturel et l'agent recommande les profils correspondants
    parmi les profils enregistres en base (alimentee automatiquement)."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Requete invalide"}), 400

    user_message = data.get("message", "").strip()
    if not user_message:
        return jsonify({"error": "Message vide"}), 400
    if len(user_message) > 500:
        return jsonify({"error": "Message trop long (500 caracteres maximum)"}), 400

    try:
        # 1. Extraction des criteres via l'agent
        raw = observatory_agent.invoke({"input": user_message}).content.strip()
        raw = re.sub(r"^```json|```$", "", raw.strip(), flags=re.MULTILINE).strip()
        try:
            criteria = json.loads(raw)
        except json.JSONDecodeError:
            criteria = {"keywords": [], "min_years_experience": None, "sector": None, "country": None}

        keywords = [k.lower() for k in criteria.get("keywords") or []]
        min_years = criteria.get("min_years_experience")
        sector = criteria.get("sector") if criteria.get("sector") in SECTORS else None
        country = criteria.get("country")

        # 2. Matching sur les profils actifs
        query = Post.query.filter_by(is_active=True)
        if sector:
            query = query.filter_by(sector=sector)
        candidates = query.all()

        scored = []
        for post in candidates:
            tags = [t.lower() for t in post.tags_list()]
            title_lower = post.title.lower()
            desc_lower = (post.description or "").lower()

            keyword_hits = sum(
                1 for kw in keywords
                if any(kw in t for t in tags) or kw in title_lower or kw in desc_lower
            )
            score = 0
            if keywords:
                score += (keyword_hits / len(keywords)) * 70
            else:
                score += 40  # pas de mot-cle precis : score de base

            if min_years is not None and post.years_experience is not None:
                if post.years_experience >= min_years:
                    score += 20
                else:
                    score -= 15
            elif min_years is None:
                score += 10

            if country and post.country and country.lower() in post.country.lower():
                score += 10

            score = max(0, min(100, round(score)))
            if score > 0 and (keywords == [] or keyword_hits > 0 or sector):
                scored.append((score, post))

        scored.sort(key=lambda x: x[0], reverse=True)
        top_matches = scored[:5]

        matches_json = [{
            "title": post.title,
            "sector_label": post.sector_label(),
            "country": post.country,
            "years_experience": post.years_experience,
            "tags": post.tags_list(),
            "match_score": score,
        } for score, post in top_matches]

        if matches_json:
            response_text = (
                f"J'ai trouve {len(matches_json)} profil(s) correspondant a votre demande, "
                f"classes par pertinence."
            )
        else:
            response_text = (
                "Je n'ai trouve aucun profil correspondant precisement a votre demande dans "
                "l'Observatoire pour le moment. Essayez une formulation plus generale, ou "
                "revenez plus tard : de nouveaux profils sont ajoutes regulierement."
            )

        return jsonify({
            "response": response_text,
            "criteria": criteria,
            "matches": matches_json,
        })
    except Exception:
        logger.exception("Erreur lors du traitement de la recherche Observatoire")
        return jsonify({"error": "Une erreur est survenue. Veuillez reessayer."}), 500


# =============================================
# ROUTES ADMIN (protegees par login)
# =============================================
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user and bcrypt.checkpw(password.encode("utf-8"), user.password.encode("utf-8")):
            login_user(user)
            flash("Connexion reussie.", "success")
            return redirect(url_for("admin_dashboard"))
        flash("Email ou mot de passe incorrect.", "error")
    return render_template("login.html")


@app.route("/admin")
@login_required
def admin_dashboard():
    posts = Post.query.order_by(Post.created_at.desc()).all()
    sector_counts = {s: sum(1 for p in posts if p.sector == s) for s in SECTORS}
    domain_counts = {d: sum(1 for p in posts if p.sector == d) for d in OBSERVATORY_DOMAINS}
    stats = {
        "total_posts": len(posts),
        "active_posts": sum(1 for p in posts if p.is_active),
        "inactive_posts": sum(1 for p in posts if not p.is_active),
        "auto_discovered_posts": sum(1 for p in posts if p.auto_discovered),
        "total_users": User.query.count(),
        "sector_counts": sector_counts,
        "domain_counts": domain_counts,
        "max_sector_count": max(sector_counts.values()) if sector_counts else 1,
        "max_domain_count": max(domain_counts.values()) if domain_counts else 1,
        "countries": len({p.country for p in posts if p.country}),
        "with_experience": sum(1 for p in posts if p.years_experience is not None),
    }
    recent = posts[:5]
    return render_template(
        "admin.html",
        user=current_user,
        posts=posts,
        stats=stats,
        recent=recent,
        sector_labels=SECTOR_LABELS,
        sectors=SECTORS,
        domain_labels=OBSERVATORY_DOMAIN_LABELS,
        domains=OBSERVATORY_DOMAINS,
    )


@app.route("/admin/posts/add", methods=["POST"])
@login_required
def add_post():
    """Ajout manuel conserve comme exception (correction, profil VIP...) : ce
    n'est plus le mode d'alimentation principal de l'Observatoire."""
    title = request.form.get("title", "").strip()
    sector = request.form.get("sector", "")
    country = request.form.get("country", "").strip()
    expertise_tags = request.form.get("expertise_tags", "").strip()
    years_experience = request.form.get("years_experience", "").strip()
    description = request.form.get("description", "").strip()

    if not title or sector not in SECTORS:
        flash("Nom et secteur sont obligatoires.", "error")
        return redirect(url_for("admin_dashboard"))

    post = Post(
        title=title, sector=sector, country=country,
        expertise_tags=expertise_tags, description=description,
        years_experience=int(years_experience) if years_experience.isdigit() else None,
        auto_discovered=False,
    )
    db.session.add(post)
    db.session.commit()
    flash("Annonce publiee.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/posts/<int:post_id>/toggle", methods=["POST"])
@login_required
def toggle_post(post_id):
    post = Post.query.get_or_404(post_id)
    post.is_active = not post.is_active
    db.session.commit()
    flash("Statut de l'annonce mis a jour.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/posts/<int:post_id>/delete", methods=["POST"])
@login_required
def delete_post(post_id):
    post = Post.query.get_or_404(post_id)
    db.session.delete(post)
    db.session.commit()
    flash("Annonce supprimee.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/talents/sync", methods=["POST"])
@login_required
def sync_talents_admin():
    count = sync_talents_dynamic()
    flash(f"Synchronisation terminee. {count} nouveau(x) profil(s) decouvert(s) automatiquement.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Deconnecte avec succes.", "success")
    return redirect(url_for("home"))


# =============================================
# LANCEMENT
# =============================================
if __name__ == "__main__":
    _run_startup_sync_and_scheduler()
    app.run(debug=DEBUG_MODE, host="0.0.0.0", port=5000)