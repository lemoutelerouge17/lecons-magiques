"""Voix de Lecons Magiques : Chatterbox Multilingual (Resemble AI, licence MIT), 100 % local.

- Voix « du conteur » fournie avec le modele, ou la voix de l'utilisateur clonee a partir
  d'un enregistrement de 10 a 30 secondes (page Reglages).
- 3 styles de lecture (calme / conteur / tres vivant) via le reglage « exaggeration ».
- Chaque phrase est verifiee par Whisper et refaite si elle deraille (verification_voix).
Les sons produits portent un filigrane audio invisible (Perth), comme prevu par le modele.
"""
import gc
import logging
import re
import wave
from pathlib import Path

import numpy as np

from lecons import verification_voix
from lecons.config import DONNEES, reglage

LOG = logging.getLogger("lecons.voix")
# voix fournies (origine et droits : app/voix/SOURCE.txt)
DOSSIER_VOIX = Path(__file__).resolve().parents[1] / "voix"
VOIX_FOURNIES = {"defaut": DOSSIER_VOIX / "conteur_maison.wav",
                 "jean": DOSSIER_VOIX / "conteur_fr.wav"}
VOIX_LISTE = [{"id": "defaut", "nom": "Le conteur (voix par défaut)"},
              {"id": "jean", "nom": "Jean (voix d'homme grave)"}]
STYLES = {
    "calme":   {"exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.6},
    "conteur": {"exaggeration": 0.6, "cfg_weight": 0.45, "temperature": 0.65},
    "vivant":  {"exaggeration": 0.8, "cfg_weight": 0.35, "temperature": 0.7},
}


def decouper_phrases(texte):
    """Phrases separees ; les tres courtes (« Bonjour Paul ! ») sont collees a leur
    voisine car les moteurs de voix « deraillent » souvent dessus."""
    phrases = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", texte or "") if p.strip()]
    fusion = []
    for p in phrases:
        if fusion and len(fusion[-1]) < 25:
            fusion[-1] = f"{fusion[-1]} {p}"
        else:
            fusion.append(p)
    if len(fusion) > 1 and len(fusion[-1]) < 25:
        dernier = fusion.pop()
        fusion[-1] = f"{fusion[-1]} {dernier}"
    return fusion


def reference_clonee():
    chemin = reglage("voix.reference", "")
    if chemin:
        p = Path(chemin)
        p = p if p.is_absolute() else DONNEES / p
        if p.exists():
            return p
    return None


class Voix:
    def __init__(self):
        self._modele = None
        self.freq = 24000

    def charger(self):
        if self._modele is None:
            import torch
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS
            appareil = "cuda" if torch.cuda.is_available() else "cpu"
            self._modele = ChatterboxMultilingualTTS.from_pretrained(device=appareil)
            self.freq = int(self._modele.sr)
        return self._modele

    def _reference(self):
        if reglage("voix.mode", "standard") == "clonee" and reference_clonee():
            return reference_clonee()
        choix = VOIX_FOURNIES.get(reglage("voix.standard", "defaut"), VOIX_FOURNIES["defaut"])
        for p in (choix, VOIX_FOURNIES["defaut"], VOIX_FOURNIES["jean"]):
            if p.exists():
                return p
        return None

    def synthetiser_phrase(self, phrase, graine=None):
        import torch
        m = self.charger()
        if graine is not None:
            torch.manual_seed(int(graine))
        style = STYLES.get(reglage("voix.style", "conteur"), STYLES["conteur"])
        ref = self._reference()
        with torch.inference_mode():
            wav = m.generate(phrase, language_id="fr",
                             audio_prompt_path=str(ref) if ref else None, **style)
        audio = wav.squeeze().float().cpu().numpy()
        demi_tons = float(reglage("voix.grave", 0) or 0)   # ex. -1.5 = plus grave
        if demi_tons:
            import librosa
            audio = librosa.effects.pitch_shift(audio, sr=self.freq, n_steps=demi_tons)
        return (np.clip(audio, -1, 1) * 32767).astype(np.int16), self.freq

    def liberer(self):
        self._modele = None
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass


def enregistrer(sequences, chemin_wav, progression=None):
    """Lit les sequences phrase par phrase (verifiees par Whisper).
    Renvoie (instants de debut de chaque sequence en s, duree totale, rapport)."""
    voix = Voix()
    voix.charger()
    verifier = bool(reglage("explication.verif_voix", True))
    morceaux, debuts, total, rapport = [], [], 0, []

    def ajouter(arr):
        nonlocal total
        morceaux.append(arr.astype(np.int16))
        total += len(arr)

    try:
        for n, s in enumerate(sequences, 1):
            if progression:
                progression(n, len(sequences))
            debuts.append(round(total / voix.freq, 2))
            for k, phrase in enumerate(decouper_phrases(s["texte"])):
                if verifier:
                    r = verification_voix.phrase_verifiee(voix, phrase, graine=n * 100 + k)
                    if r is None:
                        continue
                    arr, _, infos = r
                    if not infos["ok"]:
                        rapport.append(f"[{n}] {phrase}\n     entendu : {infos['entendu']}")
                else:
                    arr, _ = voix.synthetiser_phrase(phrase, graine=n * 100 + k)
                    arr = verification_voix.rogner(arr, voix.freq)
                if k:
                    ajouter(np.zeros(int(voix.freq * 0.25), dtype=np.int16))
                ajouter(arr)
            ajouter(np.zeros(int(voix.freq * 0.8), dtype=np.int16))
    finally:
        voix.liberer()
        verification_voix.liberer()
    if total <= len(sequences) * int(voix.freq * 0.8):
        raise ValueError("La voix n'a pas pu etre generee.")
    with wave.open(str(chemin_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(voix.freq)
        w.writeframes(np.concatenate(morceaux).tobytes())
    return debuts, total / voix.freq, rapport


def preparer_reference(donnees_audio):
    """Enregistrement envoye par la page Reglages -> donnees/ma_voix.wav (mono 24 kHz)."""
    import io
    import soundfile as sf
    audio, freq = sf.read(io.BytesIO(donnees_audio), dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    duree = len(audio) / freq
    if duree < 6:
        raise ValueError(f"Enregistrement trop court ({duree:.0f} s) : parle au moins 10 secondes.")
    if np.abs(audio).max() < 0.02:
        raise ValueError("Enregistrement presque muet : verifie le micro.")
    if freq != 24000:
        n = int(len(audio) * 24000 / freq)
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio)
        freq = 24000
    audio = audio[: freq * 30] / max(1e-3, np.abs(audio).max()) * 0.9
    DONNEES.mkdir(parents=True, exist_ok=True)
    sf.write(str(DONNEES / "ma_voix.wav"), audio.astype(np.float32), freq, subtype="PCM_16")
    return duree
