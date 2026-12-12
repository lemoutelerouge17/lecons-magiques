"""Controle qualite de la voix clonee (XTTS) : chaque phrase est reecoutee par Whisper.

XTTS tire ses sons avec une part de hasard et « deraille » parfois (mot repete, son
bizarre, murmure qui traine en fin de phrase). Ici, pour les explications enregistrees
(pas pour la conversation en direct, ou ce serait trop lent) :
  1. on synthetise la phrase ;
  2. on coupe le silence et les bruits parasites en debut et en fin ;
  3. Whisper la retranscrit et on compare avec le texte attendu (mots) + on verifie
     que la duree est plausible (ni bafouillage interminable, ni mot avale) ;
  4. si ce n'est pas bon, on la refait avec un autre tirage (3 essais au maximum)
     et on garde le meilleur.

Reglages facultatifs (config.yaml, section explication) :
    verif_voix: true      # false = pas de verification (plus rapide)
    verif_seuil: 0.8      # ressemblance minimale texte attendu / entendu (0 a 1)
    verif_essais: 3
"""
import difflib
import gc
import logging
import re
import unicodedata

import numpy as np

from lecons.config import reglage

LOG = logging.getLogger("lecons.verification_voix")
_WHISPER = {"modele": None}


def active():
    return bool(reglage("explication.verif_voix", True))


def _whisper():
    if _WHISPER["modele"] is None:
        try:
            import torch  # noqa: F401  (charge les DLL CUDA/cuBLAS utilisees par Whisper)
        except Exception:
            pass
        from faster_whisper import WhisperModel
        nom = reglage("whisper.modele", "medium") or "medium"
        try:
            _WHISPER["modele"] = WhisperModel(nom, device="cuda", compute_type="float16")
        except Exception as e:
            LOG.warning("Whisper sur la carte graphique impossible (%s) : processeur", e)
            _WHISPER["modele"] = WhisperModel(nom, device="cpu", compute_type="int8")
    return _WHISPER["modele"]


def liberer():
    _WHISPER["modele"] = None
    gc.collect()
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def _normaliser(texte):
    """minuscules, sans accents ni ponctuation, chiffres ecrits en lettres."""
    def en_lettres(m):
        try:
            from num2words import num2words
            return " " + num2words(int(m.group().replace(" ", "")), lang="fr") + " "
        except Exception:
            return m.group()
    t = re.sub(r"\d[\d ]*\d|\d", en_lettres, str(texte))
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z]+", " ", t)
    return t.split()


def _sons(mots):
    """Approximation « a l'oreille » : en francais beaucoup de finales ne s'entendent pas
    (ils bougeaient / il bougeait, maisons / maison) et les lettres doublees non plus."""
    sortie = []
    for m in mots:
        if len(m) > 3:
            m = re.sub(r"(aient|ait|ais|ent|es|s|x|t|d|e)$", "", m)
        m = re.sub(r"(.)\1+", r"\1", m)
        sortie.append(m)
    return " ".join(sortie)


def ressemblance(attendu, entendu):
    """0 a 1. Le meilleur de deux comparaisons : mot a mot, et « au son »."""
    a, b = _normaliser(attendu), _normaliser(entendu)
    if not a or not b:
        return 0.0
    mots = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    sons = difflib.SequenceMatcher(None, _sons(a), _sons(b), autojunk=False).ratio()
    return max(mots, sons)


def rogner(audio, freq, marge_debut=0.05, marge_fin=0.18):
    """Coupe silence et bruits faibles avant le premier son et apres le dernier."""
    x = audio.astype(np.float32) / 32768.0
    trame = max(1, int(freq * 0.02))
    n = len(x) // trame
    if n < 3:
        return audio
    rms = np.sqrt((x[: n * trame].reshape(n, trame) ** 2).mean(axis=1))
    seuil = max(0.012, rms.max() * 0.06)
    actives = np.nonzero(rms > seuil)[0]
    if len(actives) == 0:
        return audio
    debut = max(0, actives[0] * trame - int(freq * marge_debut))
    fin = min(len(audio), (actives[-1] + 1) * trame + int(freq * marge_fin))
    sortie = audio[debut:fin].copy()
    fondu = min(len(sortie), int(freq * 0.03))        # fondu de 30 ms : pas de clic
    if fondu > 1:
        sortie[-fondu:] = (sortie[-fondu:] * np.linspace(1, 0, fondu)).astype(np.int16)
    return sortie


def transcrire(audio, freq):
    x = audio.astype(np.float32) / 32768.0
    if freq != 16000:
        n = int(len(x) * 16000 / freq)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    segments, _ = _whisper().transcribe(x, language="fr", beam_size=1, vad_filter=False,
                                        condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments)


def duree_plausible(phrase, audio, freq):
    """~14 caracteres par seconde a l'oral : on tolere de 0,55x a 1,8x."""
    lettres = len("".join(_normaliser(phrase)))
    if lettres < 8:
        return True
    rapport = (len(audio) / freq) / (lettres / 14.0)
    return 0.55 <= rapport <= 1.8


def phrase_verifiee(fournisseur, phrase, graine=0):
    """Renvoie (audio, freq, infos). infos : score, essais, entendu, ok."""
    seuil = float(reglage("explication.verif_seuil", 0.8) or 0.8)
    essais = int(reglage("explication.verif_essais", 3) or 3)
    meilleur = None
    for k in range(essais):
        r = fournisseur.synthetiser_phrase(phrase, graine=graine + k * 7919)
        if r is None:
            continue
        audio, freq = r
        audio = rogner(audio, freq)
        try:
            entendu = transcrire(audio, freq)
        except Exception as e:                    # Whisper en panne : on garde tel quel
            LOG.warning("verification impossible (%s) : phrase gardee sans controle", e)
            return audio, freq, {"score": None, "essais": k + 1, "entendu": "", "ok": True}
        score = ressemblance(phrase, entendu)
        duree_ok = duree_plausible(phrase, audio, freq)
        note = score - (0 if duree_ok else 0.3)
        ok = score >= seuil and duree_ok
        if meilleur is None or note > meilleur[0]:
            meilleur = (note, audio, freq, {"score": round(score, 2), "essais": k + 1,
                                            "entendu": entendu, "ok": ok})
        if ok:
            break
        LOG.info("phrase refaite (essai %d, ressemblance %.2f%s) : %s", k + 1, score,
                 "" if duree_ok else ", duree anormale", phrase[:60])
    if meilleur is None:
        return None
    meilleur[3]["essais"] = k + 1
    return meilleur[1], meilleur[2], meilleur[3]
