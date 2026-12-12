"""Chaine complete : texte -> illustrations -> voix -> diaporama, en tache de fond."""
import json
import logging
import os
import re
import shutil
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

from lecons import ecriture, illustrateur, voix
from lecons.config import RACINE, dossier_lecons, reglage

LOG = logging.getLogger("lecons.generateur")
_MODELE_HTML = RACINE / "app" / "web" / "diaporama.html"
_VERROU = threading.Lock()
ETAT = {"en_cours": False, "sujet": None, "etape": None, "depuis": None, "dernier": None}


def nom_fichier(texte, maxi=50):
    t = unicodedata.normalize("NFKD", str(texte or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^A-Za-z0-9 _-]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:maxi].strip() or "Lecon"


def creer(sujet, consigne="", photos=(), prenom="", age=0, ouvrir=True):
    """Bloquant. Renvoie le chemin du diaporama."""
    prenom = (prenom or reglage("enfant.prenom", "") or "").strip()
    age = int(age or reglage("enfant.age", 7) or 7)
    images = illustrateur.disponible()
    ETAT["etape"] = "Ecriture de l'explication"
    titre, seqs = ecriture.ecrire(sujet, consigne, photos, prenom, age, images)
    dossier = dossier_lecons() / f"{nom_fichier(titre)} - {datetime.now():%Y-%m-%d %Hh%M}"
    dossier.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(photos, 1):                      # garde la lecon d'origine
        try:
            shutil.copy(p, dossier / f"photo_lecon_{i:02d}{Path(p).suffix.lower()}")
        except OSError:
            pass
    (dossier / "texte.txt").write_text(
        "\n\n".join(f"{s['titre']}\n{s['texte']}" for s in seqs), encoding="utf-8")
    if images and any(s.get("image") for s in seqs):
        desc = [s.get("image") or f"a friendly illustration about {s['titre']}" for s in seqs]
        (dossier / "descriptions_images.txt").write_text(
            "\n\n".join(f"{i:02d}. {s['titre']}\n{d}" for i, (s, d) in enumerate(zip(seqs, desc), 1)),
            encoding="utf-8")
        noms = illustrateur.generer(desc, dossier, progression=lambda i, n: ETAT.update(
            etape=f"Dessin des illustrations ({i}/{n})"))
        for s, nom in zip(seqs, noms):
            if nom:
                s["img"] = nom
    debuts, duree, rapport = voix.enregistrer(
        seqs, dossier / "voix_diaporama.wav",
        progression=lambda i, n: ETAT.update(etape=f"Enregistrement de la voix ({i}/{n})"))
    if rapport:
        (dossier / "phrases_douteuses.txt").write_text(
            "Phrases dont la voix reste douteuse :\n\n" + "\n\n".join(rapport), encoding="utf-8")
    (dossier / "illustrations.js").write_text("const DIAPOS = " + json.dumps(
        [{"titre": s["titre"], "svg": s["svg"], **({"img": s["img"]} if s.get("img") else {})}
         for s in seqs], ensure_ascii=False) + ";\n", encoding="utf-8")
    (dossier / "timings.js").write_text(
        "window.DEBUTS = " + json.dumps(debuts) + ";\nwindow.TEXTES = "
        + json.dumps([s["texte"] for s in seqs], ensure_ascii=False) + ";\n", encoding="utf-8")
    ech = lambda t: str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    html = (_MODELE_HTML.read_text(encoding="utf-8")
            .replace("__TITRE__", ech(f"{titre}" + (f" expliqué à {prenom}" if prenom else "")))
            .replace("Bravo __PRENOM__ !", ech(f"Bravo {prenom} !" if prenom else "Bravo !")))
    chemin = dossier / "Diaporama.html"
    chemin.write_text(html, encoding="utf-8")
    LOG.info("diaporama pret : %s (%d sequences, %.0f s)", chemin, len(seqs), duree)
    if ouvrir:
        try:
            os.startfile(str(chemin))
        except Exception:
            pass
    return chemin


def lancer(sujet, consigne="", photos=(), prenom="", age=0, source="pc"):
    """Lance creer() en tache de fond. Leve ValueError si une lecon est deja en cours."""
    if not (sujet or consigne or photos):
        raise ValueError("Indique un sujet, une consigne ou des photos de la lecon.")
    if not _VERROU.acquire(blocking=False):
        raise ValueError(f"Une lecon est deja en preparation ({ETAT['sujet']}).")
    nom = sujet or "la lecon en photo"
    ETAT.update(en_cours=True, sujet=nom, etape="Demarrage",
                depuis=datetime.now().isoformat(timespec="seconds"))

    def travail():
        res = {"ok": False, "sujet": nom, "source": source}
        try:
            chemin = creer(sujet, consigne, photos, prenom, age)
            res.update(ok=True, dossier=chemin.parent.name,
                       message="C'est pret ! La lecon s'est ouverte sur le PC.")
        except Exception as e:
            LOG.exception("lecon en echec")
            msg = str(e) if isinstance(e, (ValueError, PermissionError)) else type(e).__name__
            res["message"] = "Echec : " + msg[:200]
        finally:
            res["fin"] = datetime.now().isoformat(timespec="seconds")
            ETAT.update(en_cours=False, sujet=None, etape=None, depuis=None, dernier=res)
            _VERROU.release()

    threading.Thread(target=travail, daemon=True, name="lecon").start()
    return f"Lecon « {nom} » en preparation : comptez 3 a 6 minutes."


def liste():
    base = dossier_lecons()
    if not base.exists():
        return []
    dossiers = sorted((d for d in base.iterdir() if (d / "Diaporama.html").exists()),
                      key=lambda d: d.stat().st_mtime, reverse=True)
    sortie = []
    for d in dossiers[:200]:
        vignette = next(iter(sorted(d.glob("image_*.jpg"))), None)
        sortie.append({"dossier": d.name, "titre": d.name.rsplit(" - ", 1)[0],
                       "date": d.name.rsplit(" - ", 1)[-1],
                       "vignette": vignette.name if vignette else None})
    return sortie
