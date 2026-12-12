"""Point d'entree de Lecons Magiques : demarre le serveur et ouvre l'interface."""
import logging
import os
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TQDM_DISABLE", "1")

from lecons.config import DONNEES, charger  # noqa: E402

DONNEES.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
    handlers=[RotatingFileHandler(DONNEES / "journal.log", maxBytes=2_000_000, backupCount=2,
                                  encoding="utf-8"), logging.StreamHandler(sys.stdout)])
for bruyant in ("httpx", "urllib3", "diffusers", "transformers", "faster_whisper"):
    logging.getLogger(bruyant).setLevel(logging.WARNING)


def main():
    import uvicorn
    from lecons.serveur import creer_app, ip_locale
    conf = charger()
    port = int(conf["serveur"]["port"])
    adresse = f"http://localhost:{port}"
    print("=" * 60)
    print("  LECONS MAGIQUES")
    print(f"  Interface : {adresse}")
    print(f"  Appli mobile : http://{ip_locale()}:{port}   code {conf['appli']['code']}")
    print("  Laisse cette fenetre ouverte pendant l'utilisation.")
    print("=" * 60)
    if "--sans-navigateur" not in sys.argv:
        threading.Thread(target=lambda: (time.sleep(2), webbrowser.open(adresse)),
                         daemon=True).start()
    uvicorn.run(creer_app(), host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    main()
