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
    return router_prompt | llm
