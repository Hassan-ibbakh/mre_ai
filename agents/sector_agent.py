import os
import logging
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma
from langchain_community.document_loaders import TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain.chains.retrieval import create_retrieval_chain
from langchain_core.prompts import ChatPromptTemplate
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("mre_ai")

VECTOR_STORE_DIR = "./chroma_db"
SECTORS = ["real_estate", "agriculture", "industry", "tourism"]
SECTOR_LABELS = {
    "real_estate": "Immobilier",
    "agriculture": "Agriculture",
    "industry": "Industrie",
    "tourism": "Tourisme",
}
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


def get_groq_api_key(agent_key: str) -> str:
    env_name = f"GROQ_API_KEY_{agent_key.upper()}"
    key = os.environ.get(env_name) or os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError(
            f"Aucune cle Groq trouvee pour l'agent '{agent_key}'. "
            f"Definissez {env_name} ou GROQ_API_KEY dans .env."
        )
    return key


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


ensure_data_files()
agents = {}


def get_agent(sector):
    if sector not in agents:
        agents[sector] = create_agent_chain(sector)
    return agents[sector]
