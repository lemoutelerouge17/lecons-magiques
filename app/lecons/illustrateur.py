"""Illustrations generees EN LOCAL sur la carte graphique (Z-Image-Turbo, Apache 2.0).

Utilise par tools/explication_enfant.py : l'IA de texte decrit chaque image (en anglais),
ce module la dessine. Rien ne sort du PC, aucune limite, aucun cout.

Memoire : le modele (~6 milliards de parametres) est charge en bfloat16 avec
« model CPU offload » : seul le bloc en cours de calcul est sur la carte graphique
(16 Go suffisent), le reste attend en memoire vive. Le modele est libere a la fin
pour laisser la carte a la voix de Jarvis (XTTS).

Config facultative (config.yaml, section explication) :
    illustrations: locales     # locales (defaut) | svg (anciens dessins vectoriels)
    style_images: ''           # style impose a toutes les images (vide = livre jeunesse)
    pas_images: 9              # etapes de calcul (8-9 conseille pour la version Turbo)
"""
import gc
import logging
import threading
from pathlib import Path

from lecons.config import reglage

LOG = logging.getLogger("lecons.illustrateur")
MODELE = "Tongyi-MAI/Z-Image-Turbo"
LARGEUR, HAUTEUR = 1280, 800          # format 16/10 du diaporama (multiples de 16)
STYLE_DEFAUT = (
    "high quality children's picture book illustration, soft watercolor and gouache textures, "
    "warm friendly colors, gentle lighting, cute expressive characters with kind faces, "
    "rich detailed background, clear composition, educational, clean image")
NEGATIF = ("text, letters, words, caption, watermark, signature, logo, scary, gore, blood, "
           "violence, deformed hands, extra fingers, ugly, blurry")
_VERROU = threading.Lock()


def _sans_negation(description):
    """Retire les « no dinosaurs », « without text »... : le dessinateur ne comprend pas
    la negation et dessinerait justement l'objet cite."""
    import re
    d = re.sub(r"(?i)(^|[.;,]\s*)(no|without|not|never)\s+[^.;]*", r"\1", str(description))
    d = re.sub(r"\s*([.;,]\s*){2,}", ". ", d)
    return d.strip(" .;,")


def disponible():
    """Vrai si diffusers est installe ET le modele deja telecharge (pas de telechargement
    surprise de 33 Go au milieu d'une explication)."""
    mode = (reglage("explication.illustrations", "auto") or "auto").lower()
    if mode not in ("auto", "locales"):
        return False
    try:
        import torch
        if not torch.cuda.is_available():
            return False
        # Le dessinateur a besoin d'environ 12 Go de memoire video
        if torch.cuda.get_device_properties(0).total_memory < 11.5e9:
            return False
        import diffusers  # noqa: F401
        from huggingface_hub import snapshot_download
        snapshot_download(MODELE, local_files_only=True,
                          allow_patterns=["model_index.json"])
        return hasattr(diffusers, "ZImagePipeline")
    except Exception:
        return False


def _dossier_modele():
    """Dossier local du modele telecharge. On ouvre directement ce dossier : le modele
    est complet pour dessiner meme sans ses fichiers de presentation (images d'exemple,
    PDF de demo), que l'installeur ne telecharge pas et que huggingface_hub reclamerait."""
    from huggingface_hub import try_to_load_from_cache
    p = try_to_load_from_cache(MODELE, "model_index.json")
    if isinstance(p, str) and Path(p).exists():
        return str(Path(p).parent)
    raise ValueError("Le dessinateur d'illustrations n'est pas telecharge : relance Installer.bat.")


def generer(descriptions, dossier, progression=None, graine=1234):
    """Dessine une image par description. Renvoie la liste des noms de fichiers
    (ou None pour une image ratee). Toujours libere la carte graphique a la fin."""
    import torch
    from diffusers import ZImagePipeline
    dossier = Path(dossier)
    style = (reglage("explication.style_images", "") or "").strip() or STYLE_DEFAUT
    pas = int(reglage("explication.pas_images", 9) or 9)
    resultats = []
    with _VERROU:
        pipe = None
        try:
            LOG.info("chargement de %s ...", MODELE)
            pipe = ZImagePipeline.from_pretrained(_dossier_modele(), torch_dtype=torch.bfloat16,
                                                  local_files_only=True)
            try:
                pipe.vae.enable_tiling()       # decodage par morceaux : moins de memoire
                pipe.set_progress_bar_config(disable=True)
            except Exception:
                pass
            textes = [f"{_sans_negation(d)}. {style}" for d in descriptions]
            # Rapide : on encode TOUTES les descriptions d'un coup avec l'encodeur de
            # texte sur la carte, puis on le renvoie en memoire vive pour laisser la
            # place au dessinateur (sinon ~25 s/image a cause des allers-retours).
            embeddings = None
            try:
                pipe.text_encoder.to("cuda")
                with torch.no_grad():
                    embeddings = [pipe.encode_prompt(t, device="cuda",
                                                     do_classifier_free_guidance=False)[0]
                                  for t in textes]
                # l'encodeur ne sert plus : on le libere completement (sinon la
                # pipeline croit devoir calculer sur le processeur)
                pipe.text_encoder.to("cpu")
                pipe.text_encoder = None
                gc.collect()
                torch.cuda.empty_cache()
                pipe.transformer.to("cuda")
                pipe.vae.to("cuda")
            except Exception as e:
                LOG.warning("mode rapide impossible (%s) : mode economique", e)
                embeddings = None
                pipe.to("cpu")
                torch.cuda.empty_cache()
                pipe.enable_model_cpu_offload()
            for i, texte in enumerate(textes, 1):
                if progression:
                    progression(i, len(descriptions))
                nom = f"image_{i:02d}.jpg"
                try:
                    gen = torch.Generator("cpu").manual_seed(graine + i)
                    commun = dict(height=HAUTEUR, width=LARGEUR, num_inference_steps=pas,
                                  guidance_scale=0.0, generator=gen)
                    entree = ({"prompt_embeds": embeddings[i - 1]} if embeddings is not None
                              else {"prompt": texte})
                    try:
                        image = pipe(**entree, **commun).images[0]
                    except torch.cuda.OutOfMemoryError:
                        # carte graphique trop pleine (Jarvis, un jeu...) : mode economique
                        LOG.warning("memoire video insuffisante : passage en mode economique")
                        gc.collect()
                        torch.cuda.empty_cache()
                        pipe.enable_model_cpu_offload()
                        gen = torch.Generator("cpu").manual_seed(graine + i)
                        commun["generator"] = gen
                        image = pipe(**entree, **commun).images[0]
                    image.convert("RGB").save(dossier / nom, "JPEG", quality=90)
                    resultats.append(nom)
                except Exception as e:
                    LOG.warning("image %d ratee : %s", i, e)
                    resultats.append(None)
        finally:
            del pipe
            gc.collect()
            try:
                torch.cuda.empty_cache()
            except Exception:
                pass
    return resultats
