from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from agents import create_agent_chain, get_router_agent

chat = Blueprint('chat', __name__)

# Initialisation des agents (à faire au démarrage)
agents = {}
router = get_router_agent()

@chat.route('/api/chat', methods=['POST'])
@login_required
def chat_endpoint():
    data = request.get_json()
    user_message = data.get('message', '').strip()
    if not user_message:
        return jsonify({'error': 'Message vide'}), 400

    # 1. Router : déterminer le secteur
    sector = router.invoke({"input": user_message}).content.strip().lower()
    if sector not in ['real_estate', 'agriculture', 'industry', 'tourism']:
        sector = 'real_estate'  # fallback

    # 2. Obtenir l'agent approprié (avec lazy loading)
    if sector not in agents:
        agents[sector] = create_agent_chain(sector)
    chain = agents[sector]

    # 3. Personnalisation selon le profil utilisateur (si connecté)
    context_extra = ""
    if current_user.is_authenticated:
        context_extra = f" L'utilisateur réside à {current_user.country} et s'intéresse au secteur {current_user.sector_interest}."
        # On peut injecter ces infos dans le prompt via un paramètre supplémentaire

    # 4. Appel à la chaîne
    try:
        response = chain.invoke({"input": user_message + context_extra})
        answer = response['answer']
        sources = []
        for doc in response.get('context', []):
            if hasattr(doc, 'metadata') and 'source' in doc.metadata:
                sources.append(doc.metadata['source'])
        sources = list(set(sources))
        return jsonify({
            'response': answer,
            'sources': sources,
            'sector': sector
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500