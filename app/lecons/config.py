"""Reglages de Lecons Magiques : un simple fichier donnees/config.json.

reglage("gemini.cle") lit config["gemini"]["cle"] (meme syntaxe que dans Jarvis, ce qui
permet de reprendre les modules illustrateur / verification_voix sans les modifier).
"""
import json
import secrets
import threading
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]          # dossier « Lecons Magiques »
DONNEES = RACINE / "donnees"
FICHIER = DONNEES / "config.json"
_VERROU = threading.Lock()

DEFAUT = {
    "enfant": {"prenom": "", "age": 7},
    "gemini": {"cle": "", "modele": ""},
    "anthropic": {"cle": "", "modele": ""},
    "voix": {"mode": "standard", "standard": "defaut", "style": "calme", "grave": 0,
             "reference": ""},
    "explication": {"illustrations": "auto", "verif_voix": True, "verif_seuil": 0.85,
                    "dossier": ""},
    "whisper": {"modele": "medium"},
    "serveur": {"port": 8791},
    "appli": {"code": ""},
}


def _fusion(base, ajout):
    for k, v in ajout.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _fusion(base[k], v)
        else:
            base[k] = v
    return base


def charger():
    with _VERROU:
        conf = json.loads(json.dumps(DEFAUT))
        if FICHIER.exists():
            try:
                _fusion(conf, json.loads(FICHIER.read_text(encoding="utf-8")))
            except ValueError:
                pass
        if not conf["appli"]["code"]:
            conf["appli"]["code"] = f"{secrets.randbelow(900000) + 100000}"
            _ecrire(conf)
        return conf


def _ecrire(conf):
    DONNEES.mkdir(parents=True, exist_ok=True)
    tmp = FICHIER.with_suffix(".tmp")
    tmp.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(FICHIER)


def enregistrer(modifs):
    conf = charger()
    with _VERROU:
        _fusion(conf, modifs)
        _ecrire(conf)
    return conf


def reglage(chemin, defaut=None):
    v = charger()
    for morceau in chemin.split("."):
        if not isinstance(v, dict) or morceau not in v:
            return defaut
        v = v[morceau]
    return defaut if v in (None, "") else v


def dossier_lecons():
    d = reglage("explication.dossier", "")
    return Path(d).expanduser() if d else Path.home() / "Documents" / "Lecons Magiques"
