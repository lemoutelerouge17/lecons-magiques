"""Telecharge les modeles d'IA (une seule fois) : voix, verification, illustrations."""
import os
import sys
import time

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
from huggingface_hub import snapshot_download  # noqa: E402

AVEC_IMAGES = "--images" in sys.argv


def etape(nom, fonction):
    print(f"\n>>> {nom}", flush=True)
    t = time.time()
    for essai in range(1, 4):
        try:
            fonction()
            print(f"    OK ({time.time() - t:.0f} s)", flush=True)
            return True
        except Exception as e:
            print(f"    Probleme ({type(e).__name__}: {e}) - nouvel essai {essai}/3", flush=True)
            time.sleep(5)
    print("    ECHEC : relance Installer.bat plus tard (le telechargement reprendra).", flush=True)
    return False


def voix():
    # la bibliotheque telecharge exactement les fichiers dont elle a besoin
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    ChatterboxMultilingualTTS.from_pretrained(device="cpu")


ok = True
ok &= etape("Voix du conteur (Chatterbox Multilingual, ~3 Go)", voix)
ok &= etape("Verification de la voix (Whisper medium, ~1,5 Go)",
            lambda: snapshot_download("Systran/faster-whisper-medium"))
if AVEC_IMAGES:
    ok &= etape("Dessinateur d'illustrations (Z-Image-Turbo, ~33 Go : patience !)",
                lambda: snapshot_download("Tongyi-MAI/Z-Image-Turbo",
                                          ignore_patterns=["assets/*", "*.pdf"]))
sys.exit(0 if ok else 1)
