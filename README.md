# MRE AI POC

Observatoire intelligent des talents marocains avec chat IA et dashboard administrateur.

## Présentation

Cette application Flask expose :
- un observatoire public de profils talents marocains,
- un assistant IA sectoriel pour l’investissement et les domaines MRE,
- un dashboard admin pour gérer les profils et lancer la synchronisation,
- un moteur de collecte automatique de talents depuis un fichier de seed et des flux RSS.

## Fonctionnalités clés

- Page d’accueil avec fiches de talents actifs
- Observatoire public de profils par secteur, pays et compétences
- Recherche conversationnelle dans l’observatoire via `/api/observatory-chat`
- Chat IA sectoriel via `/api/chat`
- Dashboard admin sécurisé par login
- Ajout manuel, activation/désactivation et suppression de profils
- Synchronisation automatique quotidienne des nouveaux profils
- Collecte de talents depuis `data/talent_sources.json`
- Import initial depuis `data/talents_seed.json`

## Stack technique

- Python 3.10+
- Flask
- Flask-SQLAlchemy
- Flask-Login
- bcrypt
- python-dotenv
- markdown
- LangChain / Groq
- Chroma
- chromadb
- sentence-transformers

## Installation

1. Ouvrir PowerShell dans le dossier du projet :

```powershell
cd "C:\Users\ATLAS PRO ELECTRO\Downloads\alami nabil\mre_ai_poc"
```

2. Créer et activer un environnement virtuel :

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

3. Installer les dépendances :

```powershell
pip install -r requirements.txt
```

## Configuration

Créer un fichier `.env` à la racine du projet avec au moins :

```env
SECRET_KEY=changeme
GROQ_API_KEY=your_key_here
```

Options utiles :

```env
DEFAULT_ADMIN_PASSWORD=admin123
DATABASE_URL=sqlite:///users.db
```

> Remarque : si `SECRET_KEY` n’est pas défini en production, l’application refusera de démarrer.

## Lancement

```powershell
.\venv\Scripts\python.exe app.py
```

Ouvrir ensuite :

```text
http://127.0.0.1:5000/
```

## Accès admin

- Page admin : `/admin`
- Connexion : `/login`

Par défaut en développement, un admin est créé automatiquement si nécessaire :

```text
Email : admin@mre.ai
Mot de passe : admin123
```

Sinon utilisez le script :

```powershell
.\venv\Scripts\python.exe create_admin.py
```

## Structure du projet

- `app.py` : application Flask principale et routes publiques/admin
- `agents/` : agents de routage, observatoire, collecte de talents, planification
- `templates/` : pages HTML pour l’interface publique et l’administration
- `data/` : profils seed et sources RSS pour ingestion automatique
- `requirements.txt` : dépendances Python
- `chroma_db/` : bases Chroma pour l’assistant IA
- `create_admin.py` : script de création d’administrateur

## Données d’observatoire

- `data/talents_seed.json` : profils de talents chargés au démarrage
- `data/talent_sources.json` : flux RSS utilisés pour la découverte automatique

## Endpoints importants

- `/` : page d’accueil publique
- `/chat` : interface de chat IA sectoriel
- `/observatory` : liste publique des talents
- `/api/chat` : API de chat sectoriel
- `/api/observatory-chat` : API de recherche de talents
- `/login`, `/logout` : authentification admin
- `/admin` : dashboard admin
- `/admin/talents/sync` : relance manuelle de la synchronisation

## Tests

Si des tests sont présents, exécutez :

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Notes pratiques

- L’observatoire n’affiche que les profils dont `is_active=True`.
- Les profils découverts automatiquement sont marqués `auto_discovered=True`.
- Le dashboard admin permet de désactiver ou supprimer les profils non pertinents.
- Pour repartir de zéro, supprimez la base SQLite et relancez l’application.
