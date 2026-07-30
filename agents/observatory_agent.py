import os
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from dotenv import load_dotenv

load_dotenv()


def get_groq_api_key(agent_key: str) -> str:
    env_name = f"GROQ_API_KEY_{agent_key.upper()}"
    key = os.environ.get(env_name) or os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError(
            f"Aucune cle Groq trouvee pour l'agent '{agent_key}'. "
            f"Definissez {env_name} ou GROQ_API_KEY dans .env."
        )
    return key


def get_observatory_agent():
    """Agent de l'Observatoire des Competences : extrait les criteres de recherche."""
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
    return extraction_prompt | llm
