"""Ecriture de l'explication par une IA : Gemini (gratuit) ou Claude (payant, optionnel).

L'IA renvoie un JSON : un titre et 10 a 16 sequences (titre, texte lu a voix haute, et
soit la description d'une image a dessiner, soit un dessin SVG si la carte graphique ne
peut pas dessiner).
"""
import base64
import io
import json
import logging
import re
from pathlib import Path

from lecons.config import reglage

LOG = logging.getLogger("lecons.ecriture")
MAX_PHOTOS = 8

_SYSTEME = """Tu es un conteur et un illustrateur pour enfants. Tu prepares un diaporama
explicatif qui sera LU A VOIX HAUTE par une synthese vocale francaise, avec une illustration
par sequence. Tu reponds UNIQUEMENT par un objet JSON valide, sans texte autour, de la forme :
__FORME__

REGLES POUR LE TEXTE
- Entre 10 et 16 sequences. Chaque "texte" fait 2 a 5 phrases courtes.
- Langage adapte a l'age indique : mots simples, phrases courtes, exemples du quotidien.
- Chaque mot difficile est explique juste apres : « Un nomade, c'est quelqu'un qui... ».
- Premiere sequence : salue l'enfant par son prenom et annonce le sujet.
- Derniere sequence : « Pour bien retenir : ... » puis felicite l'enfant par son prenom.
- Ecris les nombres et les dates EN TOUTES LETTRES (« sept mille ans », jamais « 7000 »),
  pas d'abreviations, pas de sigles, pas d'emojis, pas de listes : c'est lu a voix haute.
- Si une lecon est fournie (texte ou photos), suis FIDELEMENT son contenu et son ordre,
  sans rien ajouter de faux. Sinon, utilise des connaissances sures, du niveau de l'ecole.
- "titre" de chaque sequence : 1 a 5 mots (le mot ou l'idee cle), affiche en gros.
"""

_FORME_IMAGE = '{"titre": "...", "sequences": [{"titre": "...", "texte": "...", "image": "..."}]}'
_FORME_SVG = '{"titre": "...", "sequences": [{"titre": "...", "texte": "...", "svg": "<svg ...>...</svg>"}]}'

_REGLES_IMAGE = """
REGLES POUR CHAQUE "image" (description pour un generateur d'images, EN ANGLAIS)
- 40 a 90 mots, une seule scene precise qui montre l'idee de la sequence : qui, fait quoi,
  ou, a quelle epoque, cadrage (wide shot, close-up...), lumiere et ambiance.
- Exactitude historique et scientifique (vetements, outils, habitats, animaux, paysages).
- Personnages sympathiques, visages doux, jamais effrayants ; garde les memes personnages
  decrits de la meme facon d'une image a l'autre.
- CHAQUE description est lue SEULE par le dessinateur : repete l'epoque et le lieu.
- ZERO anachronisme (jamais de dinosaures avec des humains). Aucune mascotte hors sujet.
- Le dessinateur NE COMPREND PAS LA NEGATION : n'ecris jamais ce qui ne doit pas apparaitre
  ("no ...", "without ...") ; decris seulement ce qui est visible, avec des mots precis
  (ex. "Ice Age animals such as mammoths and reindeer" plutot que "prehistoric animals").
- Jamais de texte, lettres ou chiffres dans l'image ; pas de personnages ou marques connus
  et proteges ; pas de violence. Ne decris pas le style graphique, seulement la scene."""

_REGLES_SVG = """
REGLES POUR CHAQUE SVG
- <svg viewBox='0 0 800 500' xmlns='http://www.w3.org/2000/svg'> ... </svg>, sur une ligne.
- Dessin anime riche et soigne (2000 a 4000 caracteres) : decor complet, aplats de couleurs
  naturelles, personnages sympathiques (tete ronde, yeux en points, sourire).
- Au plus 2 etiquettes courtes en font-family='Comic Sans MS, sans-serif', taille 24 a 30.
- Interdit : <script>, <foreignObject>, images externes, liens, attributs on..., violence.
- Valeurs d'attributs TOUJOURS entre apostrophes simples (jamais de guillemets doubles)."""


def systeme(images):
    if images:
        return _SYSTEME.replace("__FORME__", _FORME_IMAGE) + _REGLES_IMAGE
    return _SYSTEME.replace("__FORME__", _FORME_SVG) + _REGLES_SVG


def _schema(images):
    champ = "image" if images else "svg"
    return {"type": "OBJECT", "properties": {
        "titre": {"type": "STRING"},
        "sequences": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {"titre": {"type": "STRING"}, "texte": {"type": "STRING"},
                           champ: {"type": "STRING"}},
            "required": ["titre", "texte", champ],
            "propertyOrdering": ["titre", "texte", champ]}}},
        "required": ["titre", "sequences"], "propertyOrdering": ["titre", "sequences"]}


def lire_photo(chemin):
    """(type MIME, base64) ; les grosses photos sont reduites a 2000 px."""
    p = Path(chemin)
    donnees = p.read_bytes()
    try:
        from PIL import Image, ImageOps
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(donnees))).convert("RGB")
        img.thumbnail((2000, 2000))
        tampon = io.BytesIO()
        img.save(tampon, "JPEG", quality=85)
        donnees = tampon.getvalue()
    except Exception as e:
        LOG.warning("photo %s non reduite : %s", p.name, e)
    return "image/jpeg", base64.b64encode(donnees).decode("ascii")


def _demande(sujet, consigne, photos, prenom, age):
    d = f"Sujet : {sujet or 'la lecon en photo'}\nEnfant : {prenom or 'mon enfant'}, {age} ans.\n"
    if consigne:
        d += f"\nTEXTE OU CONSIGNE DE L'UTILISATEUR :\n{consigne[:36000]}\n"
    if "[Texte du PDF" in (consigne or ""):
        d += ("\nLa lecon vient d'un PDF : son texte est donne ci-dessus (il fait foi pour "
              "l'orthographe et les chiffres) et ses premieres pages sont jointes en images "
              "(schemas, cartes, illustrations). Si le PDF est long, garde l'essentiel du "
              "programme de l'enfant.\n")
    if len(photos) == 1:
        d += "\nLa photo jointe est la lecon a expliquer (lis-la attentivement).\n"
    elif photos:
        d += (f"\nLes {len(photos)} photos jointes sont les pages de la lecon, dans l'ordre : "
              "lis-les toutes et suis cet ordre.\n")
    return d + "\nPrepare le diaporama en JSON."


def _json(texte):
    debut, fin = texte.find("{"), texte.rfind("}")
    if debut < 0 or fin <= debut:
        raise ValueError("L'IA n'a pas renvoye de JSON.")
    return json.loads(texte[debut:fin + 1])


def _nettoyer_svg(svg, titre):
    s = str(svg or "").strip()
    s = re.sub(r"(?is)<script.*?</script\s*>|<script[^>]*/>", "", s)
    s = re.sub(r"(?is)<foreignObject.*?</foreignObject\s*>", "", s)
    s = re.sub(r"(?is)<(iframe|object|embed|image|use)\b[^>]*>(.*?</\1\s*>)?", "", s)
    s = re.sub(r"""(?i)\son[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", "", s)
    s = re.sub(r"""(?i)\s(xlink:)?href\s*=\s*("(?!#)[^"]*"|'(?!#)[^']*')""", "", s)
    s = re.sub(r"(?i)javascript:", "", s)
    if re.match(r"(?is)^<svg\b.*</svg>$", s):
        return s
    t = (titre or "").replace("&", "et").replace("<", "").replace(">", "")
    return ('<svg viewBox="0 0 800 500" xmlns="http://www.w3.org/2000/svg">'
            '<rect width="800" height="500" fill="#aee0ff"/>'
            '<rect y="360" width="800" height="140" fill="#8bc34a"/>'
            '<circle cx="700" cy="80" r="45" fill="#ffd54f"/>'
            f'<text x="400" y="250" font-size="48" font-weight="bold" text-anchor="middle" '
            f'font-family="Comic Sans MS, sans-serif" fill="#3e2723">{t}</text></svg>')


def _preparer(data, sujet):
    seqs = [s for s in (data.get("sequences") or [])
            if isinstance(s, dict) and str(s.get("texte", "")).strip()]
    if len(seqs) < 3:
        raise ValueError("L'IA n'a pas renvoye assez de sequences.")
    for s in seqs:
        s["titre"] = str(s.get("titre", "")).strip()[:60]
        s["texte"] = re.sub(r"\s+", " ", str(s["texte"])).strip()
        s["image"] = re.sub(r"\s+", " ", str(s.get("image") or "")).strip()[:1200]
        s["svg"] = _nettoyer_svg(s.get("svg"), s["titre"])
    return str(data.get("titre") or sujet or "La lecon").strip()[:80], seqs


def _gemini(images, demande, photos):
    import requests
    cle = reglage("gemini.cle", "")
    if not cle:
        raise ValueError("Il manque la cle Gemini (page Reglages).")
    parts = [{"inline_data": {"mime_type": m, "data": d}} for m, d in (lire_photo(p) for p in photos)]
    parts.append({"text": demande})
    corps = {"system_instruction": {"parts": [{"text": systeme(images)}]},
             "contents": [{"role": "user", "parts": parts}],
             "generationConfig": {"maxOutputTokens": 60000, "temperature": 0.7,
                                  "responseMimeType": "application/json",
                                  "responseSchema": _schema(images)}}
    derniere = None
    for modele in dict.fromkeys(m for m in (reglage("gemini.modele", ""), "gemini-3.5-flash",
                                            "gemini-3-flash-preview", "gemini-2.5-flash") if m):
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
            headers={"x-goog-api-key": cle}, json=corps, timeout=600)
        try:
            erreur = (r.json().get("error") or {}).get("message", "")
        except ValueError:
            erreur = r.text[:200]
        if r.status_code == 404:
            derniere = f"{modele} introuvable"
            continue
        if r.status_code == 429:
            raise ValueError("Quota gratuit Gemini atteint pour le moment : reessaie plus tard.")
        if r.status_code in (401, 403) or "api key" in erreur.lower():
            raise ValueError("Google refuse la cle Gemini : verifie-la dans Reglages.")
        if r.status_code >= 400:
            derniere = f"{modele} : {erreur[:150]}"
            continue
        cand = (r.json().get("candidates") or [{}])[0]
        texte = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", [])
                        if not p.get("thought"))
        try:
            return _json(texte), modele
        except ValueError:
            derniere = f"{modele} : reponse mal formee"
    raise ValueError(f"Gemini n'a pas donne d'explication utilisable ({derniere}).")


def _claude(images, demande, photos):
    import anthropic
    cle = reglage("anthropic.cle", "")
    client = anthropic.Anthropic(api_key=cle, timeout=900)
    contenu = [{"type": "image", "source": {"type": "base64", "media_type": m, "data": d}}
               for m, d in (lire_photo(p) for p in photos)]
    contenu.append({"type": "text", "text": demande})
    modele = reglage("anthropic.modele", "") or "claude-sonnet-5-5"
    with client.messages.stream(model=modele, max_tokens=32000, system=systeme(images),
                                messages=[{"role": "user", "content": contenu}]) as flux:
        msg = flux.get_final_message()
    texte = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    return _json(texte), modele


def ecrire(sujet, consigne, photos, prenom, age, images):
    """Renvoie (titre, sequences). Claude d'abord s'il est configure, sinon Gemini."""
    photos = list(photos or [])[:MAX_PHOTOS]
    demande = _demande(sujet, consigne, photos, prenom, age)
    if reglage("anthropic.cle", ""):
        try:
            data, modele = _claude(images, demande, photos)
            LOG.info("explication ecrite par %s", modele)
            return _preparer(data, sujet)
        except Exception as e:
            LOG.warning("Claude indisponible (%s) : Gemini", e)
    data, modele = _gemini(images, demande, photos)
    LOG.info("explication ecrite par %s", modele)
    return _preparer(data, sujet)
