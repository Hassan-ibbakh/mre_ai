# MRE AI POC

Application Flask de démonstration pour un assistant IA spécialisé dans l'investissement immobilier et les secteurs MRE au Maroc.

## Présentation

Ce projet utilise :
# MRE AI POC

Petit projet de preuve de concept pour un assistant IA secteuriel (agriculture, immobilier, tourisme, industrie) utilisant une base de vecteurs Chroma et des fichiers de connaissances.

## Prérequis
- Python 3.10+ (ou 3.8+ selon votre environnement)
- Virtualenv recommandé
- Dépendances listées dans `requirements.txt`

## Installation

1. Créez et activez un environnement virtuel:

```powershell
python -m venv venv
.
venv\Scripts\Activate.ps1
```

2. Installez les dépendances:

```bash
pip install -r requirements.txt
```

3. (Optionnel) Réinitialiser la base d'instance et les bases Chroma si nécessaire:

```powershell
Remove-Item instance\\users.db
Remove-Item -Recurse -Force chroma_db
```

## Structure du projet

- `app.py` : point d'entrée Flask
- `routes_auth.py` : routes d'authentification (login/register)
- `routes_chat.py` : routes pour le chat/assistant
- `models.py` : modèles (utilisateurs, etc.)
- `create_admin.py` : script pour créer un administrateur
- `utils.py` : utilitaires divers
- `data/` : fichiers de connaissances (par domaine)
- `chroma_db/` : instances Chroma par domaine (SQLite)
- `templates/` : templates HTML (index, chat, admin, ...)

## Usage

1. Créer un admin (si nécessaire):

```bash
python create_admin.py
```

2. Lancer l'application:

```bash
python app.py
```

3. Ouvrir `http://127.0.0.1:5000` dans le navigateur.

## Ajouter ou mettre à jour les connaissances

Placez les fichiers texte dans `data/` (ex: `real_estate_knowledge.txt`) puis (selon l'implémentation du projet) relancez le script de génération des embeddings / réinitialisez la base Chroma pour reconstruit les index vectoriels.

> Remarque: ce dépôt inclut déjà des dossiers `chroma_db/<domaine>/chroma.sqlite3`. Supprimez-les pour forcer la reconstruction.

## Notes pratiques

- Les routes principales se trouvent dans `routes_auth.py` et `routes_chat.py`.
- Si vous supprimez `chroma_db/`, le projet recréera les bases au prochain import/génération des embeddings (selon le code existant).
- Voir `requirements.txt` pour les versions des bibliothèques.

## Améliorations possibles
- Documenter l'API des endpoints JSON
- Ajouter un script d'import des fichiers `data/` vers Chroma
- Ajouter tests unitaires et d'intégration

---
Si vous voulez, je peux: ajouter des instructions détaillées pour reconstruire Chroma, documenter les endpoints API, ou traduire le README en anglais.
## Prérequis

- Python 3.12 ou 3.13
- Windows
- Un environnement virtuel Python (`venv`)
- Une clé NVIDIA valide pour `NVIDIA_API_KEY`

## Installation

1. Ouvrir PowerShell dans le dossier du projet :

```powershell
cd "C:\Users\ATLAS PRO ELECTRO\Downloads\alami nabil\mre_ai_poc"
```

2. Activer le virtualenv :

```powershell
.\venv\Scripts\Activate.ps1
```

3. Mettre à jour pip (facultatif mais recommandé) :

```powershell
python -m pip install --upgrade pip
```

4. Installer les dépendances :

```powershell
pip install -r requirements.txt
```

## Configuration

Créer un fichier `.env` à la racine du projet si ce n’est pas déjà fait, puis ajouter :

```env
NVIDIA_API_KEY=nvapi-...
```

> Assure-toi que la clé NVIDIA est valide et compatible avec les modèles de NVIDIA AI Endpoints.

## Lancer l’application

Dans le même terminal avec le `venv` activé :

```powershell
python app.py
```

Puis ouvrir le navigateur à :

```
http://127.0.0.1:5000/
```

## Fichier de dépendances recommandé

Pour éviter des conflits de versions, utilise :

```text
flask==3.0.3
flask-cors==4.0.1
flask-sqlalchemy==3.1.1
flask-login==0.6.3
python-dotenv==1.0.1
bcrypt==4.2.0
markdown==3.6
langchain==0.3.21
langchain-core==0.3.21
langchain-community==0.3.21
langchain-nvidia-ai-endpoints==0.3.0
chromadb==0.5.0
pypdf==4.2.0
```

> En particulier, `langchain`, `langchain-core` et `langchain-community` doivent être alignés pour éviter les erreurs de résolution.

## Fonctionnalités

- Chargement des documents depuis `data/real_estate_knowledge.txt`
- Création et persistance d’une base vectorielle Chroma dans `chroma_db`
- Chat IA via `ChatNVIDIA` et `NVIDIAEmbeddings`
- Interface de chat moderne dans `templates/index.html`

## Dépannage

### 1. Problème d’installation des dépendances

- Si `pip install -r requirements.txt` échoue, vérifie que tu as bien activé le `venv` :

```powershell
.\venv\Scripts\Activate.ps1
```

- Si l’erreur indique un conflit entre `langchain` et `langchain-core`, assure-toi que les versions sont alignées comme ci-dessus.

### 2. Problème NVIDIA / 404

- Vérifie que le fichier `.env` contient bien `NVIDIA_API_KEY`.
- Vérifie que la clé est valide pour l’API NVIDIA que tu utilises.
- Si le serveur renvoie une erreur 404, c’est souvent un problème d’accès au modèle ou un compte non autorisé pour ce modèle.

### 3. Si Flask ne démarre pas

- Vérifie que `app.py` s’exécute avec le bon Python :

```powershell
.\venv\Scripts\python.exe app.py
```

- Vérifie les erreurs affichées dans la console pour identifier le package manquant ou l’erreur de configuration.

## Structure clé

- `app.py` : application Flask principale
- `requirements.txt` : dépendances Python
- `templates/index.html` : interface utilisateur
- `data/` : source de connaissances textuelles
- `chroma_db/` : base vectorielle persistante
