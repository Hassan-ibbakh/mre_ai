import os
from langchain_nvidia_ai_endpoints import ChatNVIDIA, NVIDIAEmbeddings
from langchain_community.vectorstores import Chroma
from langchain_community.document_loaders import TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain.chains.retrieval import create_retrieval_chain
from langchain_core.prompts import ChatPromptTemplate

# Dossier où sont stockées les bases vectorielles
VECTOR_STORE_DIR = "./chroma_db"
KNOWLEDGE_FILES = {
    "real_estate": "data/real_estate_knowledge.txt",
    "agriculture": "data/agriculture_knowledge.txt",
    "industry": "data/industry_knowledge.txt",
    "tourism": "data/tourism_knowledge.txt"
}

def load_and_split_documents(file_path):
    """Charge et découpe un fichier texte."""
    if not os.path.exists(file_path):
        # Créer un fichier par défaut si inexistant
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(f"Contenu par défaut pour le secteur {os.path.basename(file_path)}.")
    loader = TextLoader(file_path, encoding="utf-8")
    documents = loader.load()
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=100)
    return text_splitter.split_documents(documents)

def get_vectorstore(sector):
    """Récupère ou crée la base vectorielle pour un secteur donné."""
    persist_dir = os.path.join(VECTOR_STORE_DIR, sector)
    embeddings = NVIDIAEmbeddings(model="NV-Embed-QA")
    if os.path.exists(persist_dir) and os.listdir(persist_dir):
        vectorstore = Chroma(persist_directory=persist_dir, embedding_function=embeddings)
    else:
        chunks = load_and_split_documents(KNOWLEDGE_FILES[sector])
        vectorstore = Chroma.from_documents(
            documents=chunks,
            embedding=embeddings,
            persist_directory=persist_dir
        )
        vectorstore.persist()
    return vectorstore

def create_agent_chain(sector):
    """Crée une chaîne RAG pour un secteur donné."""
    vectorstore = get_vectorstore(sector)
    llm = ChatNVIDIA(model="meta/llama3-70b-instruct", temperature=0.2)
    
    system_prompt = (
        f"Vous êtes un assistant expert en investissement dans le secteur {sector} au Maroc, "
        "spécialement conçu pour les Marocains Résidant à l'Étranger (MRE).\n"
        "Répondez UNIQUEMENT en vous basant sur le contexte fourni ci-dessous.\n"
        "Si le contexte ne contient pas la réponse, dites honnêtement que vous ne savez pas.\n"
        "Citez les sources si elles sont mentionnées.\n\n"
        "Contexte :\n{context}"
    )
    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("human", "{input}")
    ])
    
    question_answer_chain = create_stuff_documents_chain(llm, prompt)
    retriever = vectorstore.as_retriever(search_kwargs={"k": 4})
    rag_chain = create_retrieval_chain(retriever, question_answer_chain)
    return rag_chain

def get_router_agent():
    """Agent routeur : détermine le secteur à partir de la question."""
    llm = ChatNVIDIA(model="meta/llama3-70b-instruct", temperature=0.0)
    router_prompt = ChatPromptTemplate.from_messages([
        ("system", """Tu es un routeur. Analyse la question de l'utilisateur et détermine le secteur d'investissement le plus pertinent parmi :
        'real_estate', 'agriculture', 'industry', 'tourism'.
        Réponds uniquement par le nom du secteur en minuscules, rien d'autre.
        Si la question ne correspond à aucun secteur, réponds 'real_estate' par défaut."""),
        ("human", "{input}")
    ])
    chain = router_prompt | llm
    return chain