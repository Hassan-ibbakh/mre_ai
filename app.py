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
from datetime import datetime

# ----- Imports Groq + embeddings locaux -----
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
# ---------------------------------------------

# ----- Imports LangChain -----
from langchain_community.vectorstores import Chroma
from langchain_community.document_loaders import TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain.chains.retrieval import create_retrieval_chain
from langchain_core.prompts import ChatPromptTemplate
# -------------------------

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
    """Un profil / une annonce affiche dans l'Observatoire des Competences."""
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)  # nom du profil ou intitule de l'annonce
    sector = db.Column(db.String(50), nullable=False)
    country = db.Column(db.String(100))
    expertise_tags = db.Column(db.String(200))  # tags separes par des virgules, ex: "Java,Backend"
    years_experience = db.Column(db.Integer)  # annees d'experience du profil
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def sector_label(self):
        return SECTOR_LABELS.get(self.sector, self.sector)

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


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# =============================================
# DATA INGESTION (Multi-secteurs)
# =============================================
VECTOR_STORE_DIR = "./chroma_db"

KNOWLEDGE_FILES = {
    "real_estate": "data/real_estate_knowledge.txt",
    "agriculture": "data/agriculture_knowledge.txt",
    "industry": "data/industry_knowledge.txt",
    "tourism": "data/tourism_knowledge.txt",
}

DEFAULT_DATA = {
    "real_estate": """INVESTISSEMENT IMMOBILIER AU MAROC POUR LES MRE

Les Marocains Residant a l'Etranger (MRE) peuvent acquerir des biens immobiliers au Maroc sans autorisation prealable.

FISCALITE :
- TVA : 20% pour les logements neufs
- Droits d'enregistrement : 4% pour les biens anciens
- Taxe fonciere : taux progressif de 10% a 30%

VILLES PRINCIPALES :
- Casablanca : prix moyen 12 000 MAD/m2, rendement 7.8%
- Marrakech : prix moyen 10 000 MAD/m2, rendement 6.8%
- Tanger : prix moyen 8 500 MAD/m2, rendement 8.0%

Les MRE beneficient d'un regime fiscal avantageux sur les revenus locatifs.
Il est conseille de passer par un notaire marocain pour securiser la transaction.
""",
    "agriculture": """INVESTISSEMENT AGRICOLE AU MAROC POUR LES MRE

Le Maroc offre d'importantes opportunites dans le secteur agricole et agro-industriel.

PROGRAMMES PHARES :
- Plan Maroc Vert : soutien aux projets agricoles durables
- Generation Green 2020-2030 : modernisation du secteur

ZONES PROMETTEUSES :
- Region de Meknes : cereales et oleagineux
- Region d'Agadir : agrumes et maraichage
- Region de Marrakech : huile d'olive et vigne

FISCALITE :
- Exoneration partielle d'impot sur les societes (5 ans)
- TVA reduite (7%) pour les equipements agricoles
- Credit agricole a taux bonifies pour les MRE

Le potentiel de rendement est compris entre 6% et 12% selon le type de culture.
""",
    "industry": """INVESTISSEMENT INDUSTRIEL AU MAROC POUR LES MRE

Le secteur industriel marocain est en pleine expansion, notamment dans les zones franches.

ZONES INDUSTRIELLES :
- Tanger Med : zone franche, logistique et automobile
- Casablanca : aeronautique et pharmaceutique
- Kenitra : automobile et industrie legere

AVANTAGES FISCAUX :
- Exoneration d'impot sur les societes (5 ans en zone franche)
- TVA a 0% sur les equipements importes
- Credit d'impot pour la recherche (30%)

PROJETS D'AVENIR :
- Industrie 4.0 : digitalisation des usines
- Energies renouvelables : solaire et eolien

Investissement minimum recommande : 250 000 MAD.
""",
    "tourism": """INVESTISSEMENT TOURISTIQUE AU MAROC POUR LES MRE

Le secteur touristique est strategique pour le Maroc, avec une croissance soutenue.

DESTINATIONS CLES :
- Marrakech : hotellerie haut de gamme, riads
- Agadir : tourisme balneaire
- Fes : tourisme culturel
- Essaouira : tourisme alternatif

PROJETS PHARES :
- Vision 2030 : developpement du tourisme durable
- Complexes hoteliers 5 etoiles
- Eco-lodges en zones rurales

AVANTAGES :
- Credits d'impot pour les investissements hoteliers (30%)
- Exoneration de TVA sur la construction
- Subventions pour les projets en zones rurales

Investissement minimum recommande : 1 000 000 MAD.
""",
}


def ensure_data_files():
    os.makedirs("data", exist_ok=True)
    for sector, filepath in KNOWLEDGE_FILES.items():
        if not os.path.exists(filepath):
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(DEFAULT_DATA.get(sector, f"Donnees par defaut pour {sector}"))


def load_and_split_documents(file_path):
    loader = TextLoader(file_path, encoding="utf-8")
    documents = loader.load()
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=100)
    return text_splitter.split_documents(documents)


def get_vectorstore(sector):
    persist_dir = os.path.join(VECTOR_STORE_DIR, sector)
    embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")

    if os.path.exists(persist_dir) and os.listdir(persist_dir):
        vectorstore = Chroma(persist_directory=persist_dir, embedding_function=embeddings)
        logger.info("Base vectorielle chargee pour %s", sector)
    else:
        logger.info("Creation de la base vectorielle pour %s...", sector)
        chunks = load_and_split_documents(KNOWLEDGE_FILES[sector])
        vectorstore = Chroma.from_documents(
            documents=chunks,
            embedding=embeddings,
            persist_directory=persist_dir,
        )
        vectorstore.persist()
        logger.info("Base vectorielle sauvegardee pour %s", sector)
    return vectorstore


def create_agent_chain(sector):
    vectorstore = get_vectorstore(sector)
    llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.2, api_key=get_groq_api_key(sector))

    system_prompt = (
        f"Vous etes un assistant expert en investissement dans le secteur "
        f"{SECTOR_LABELS.get(sector, sector).lower()} au Maroc, "
        "specialement concu pour les Marocains Residant a l'Etranger (MRE).\n"
        "Repondez UNIQUEMENT en vous basant sur le contexte fourni ci-dessous.\n"
        "Si le contexte ne contient pas la reponse, dites honnetement : "
        "'Je ne dispose pas de cette information dans ma base de connaissances'.\n"
        "Citez les sources si elles sont mentionnees dans le contexte.\n"
        "Formatez vos reponses avec des listes a puces, des titres, et des chiffres "
        "en gras pour les rendre plus lisibles.\n\n"
        "Contexte :\n{context}"
    )
    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("human", "{input}"),
    ])

    question_answer_chain = create_stuff_documents_chain(llm, prompt)
    retriever = vectorstore.as_retriever(search_kwargs={"k": 5})
    rag_chain = create_retrieval_chain(retriever, question_answer_chain)
    return rag_chain


def get_router_agent():
    llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.0, api_key=get_groq_api_key("router"))
    router_prompt = ChatPromptTemplate.from_messages([
        ("system", """Tu es un routeur. Analyse la question de l'utilisateur et determine le secteur d'investissement le plus pertinent parmi :
        'real_estate', 'agriculture', 'industry', 'tourism'.
        Reponds UNIQUEMENT par le nom du secteur en minuscules, rien d'autre.
        Si la question ne correspond a aucun secteur, reponds 'real_estate' par defaut.
        Exemples :
        - "acheter un appartement" -> real_estate
        - "terrain agricole" -> agriculture
        - "usine" -> industry
        - "hotel" -> tourism"""),
        ("human", "{input}"),
    ])
    chain = router_prompt | llm
    return chain


def get_observatory_agent():
    """Agent de l'Observatoire des Competences : extrait les criteres de recherche
    (competence, secteur, annees d'experience, pays) depuis une demande en langage
    naturel, afin de matcher les profils enregistres en base."""
    llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.0, api_key=get_groq_api_key("observatory"))
    extraction_prompt = ChatPromptTemplate.from_messages([
        ("system", """Tu es un extracteur de criteres de recherche de profils professionnels.
        Analyse la demande de l'utilisateur et renvoie UNIQUEMENT un objet JSON valide
        (rien d'autre, pas de texte autour) avec les champs suivants :
        {{
          "keywords": ["mots-cles de competence, ex: Java, Backend"],
          "min_years_experience": <nombre entier ou null si non precise>,
          "sector": "real_estate|agriculture|industry|tourism|null",
          "country": "pays precise ou null"
        }}
        Exemple : "je veux un developpeur Java avec 5 ans d'experience"
        -> {{"keywords": ["Java", "Developpeur"], "min_years_experience": 5, "sector": null, "country": null}}"""),
        ("human", "{input}"),
    ])
    chain = extraction_prompt | llm
    return chain


# =============================================
# INITIALISATION DES AGENTS
# =============================================
ensure_data_files()
agents = {}


def get_agent(sector):
    if sector not in agents:
        agents[sector] = create_agent_chain(sector)
    return agents[sector]


router = get_router_agent()
observatory_agent = get_observatory_agent()
logger.info("Tous les agents sont prets.")

# =============================================
# CREATION DE L'ADMIN PAR DEFAUT (dev uniquement)
# =============================================
with app.app_context():
    db.create_all()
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
    """Page complete de l'Observatoire des Competences : recherche IA + annuaire filtrable."""
    active_posts = Post.query.filter_by(is_active=True).order_by(Post.created_at.desc()).all()
    countries = sorted({p.country for p in active_posts if p.country})
    return render_template("observatory.html", posts=active_posts, sector_labels=SECTOR_LABELS,
                            sectors=SECTORS, countries=countries)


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

        chain = get_agent(sector)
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
    parmi les profils enregistres en base par l'admin."""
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
    stats = {
        "total_posts": len(posts),
        "active_posts": sum(1 for p in posts if p.is_active),
        "total_users": User.query.count(),
        "sector_counts": sector_counts,
        "max_sector_count": max(sector_counts.values()) if sector_counts else 1,
    }
    recent = posts[:5]
    return render_template("admin.html", user=current_user, posts=posts, stats=stats, recent=recent,
                            sector_labels=SECTOR_LABELS, sectors=SECTORS)


@app.route("/admin/posts/add", methods=["POST"])
@login_required
def add_post():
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
    app.run(debug=DEBUG_MODE, host="0.0.0.0", port=5000)