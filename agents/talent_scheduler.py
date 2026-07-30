import logging
import threading
import time

logger = logging.getLogger("mre_ai")


def start_daily_sync(app, sync_callback, interval_seconds=86400):
    """
    Demarre un worker en arriere-plan qui execute la synchronisation toutes
    les `interval_seconds` (24h par defaut).

    IMPORTANT : ne lance PAS de synchronisation immediate au demarrage --
    c'est a l'appelant (app.py) de decider s'il veut lancer un premier cycle
    tout de suite (typiquement au premier lancement, base vide) ou non. Cela
    evite de lancer deux cycles de decouverte en double a chaque redemarrage
    de l'application (un via l'appel explicite dans app.py, un ici), ce qui
    gaspillait inutilement le quota de l'API Groq.
    """
    stop_event = threading.Event()

    def runner():
        while not stop_event.wait(interval_seconds):
            try:
                with app.app_context():
                    sync_callback()
            except Exception:
                logger.exception("Erreur lors de la synchronisation periodique des talents")

    thread = threading.Thread(target=runner, name="talent-sync-thread", daemon=True)
    thread.start()
    return stop_event