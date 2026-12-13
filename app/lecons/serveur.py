"""Serveur de Lecons Magiques (FastAPI).

- Interface (/, /api/local/*, /lecons/*) : UNIQUEMENT depuis le PC lui-meme.
- Appli Android (/api/explication*, /lecons-magiques.apk) : reseau de la maison
  (adresses privees) + code a 6 chiffres. 5 codes faux -> blocage 10 minutes.
"""
import ipaddress
import logging
import secrets
import socket
import tempfile
import time
from datetime import datetime
from pathlib import Path

from lecons import config, generateur, illustrateur, voix
from lecons.config import DONNEES, RACINE, dossier_lecons, reglage

LOG = logging.getLogger("lecons.serveur")
WEB = RACINE / "app" / "web"
APK = RACINE / "android" / "LeconsMagiques.apk"
RECUES = DONNEES / "photos_recues"
_ECHECS = {}
_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def ip_locale():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.1.1", 9))          # aucun paquet n'est envoye
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def _ip(request):
    try:
        return ipaddress.ip_address(request.client.host if request.client else "")
    except ValueError:
        return None


def _local(request):
    ip = _ip(request)
    return bool(ip and ip.is_loopback)


def _maison(request):
    ip = _ip(request)
    return bool(ip and (ip.is_loopback or (ip.is_private and not ip.is_link_local)))


def _code_ok(request):
    hote = request.client.host if request.client else ""
    nb, depuis = _ECHECS.get(hote, (0, 0))
    if nb >= 5 and time.time() - depuis < 600:
        return None
    attendu = str(reglage("appli.code", ""))
    ok = bool(attendu) and secrets.compare_digest(
        request.headers.get("x-jarvis-code", "").strip(), attendu)
    if ok:
        _ECHECS.pop(hote, None)
    else:
        _ECHECS[hote] = (nb + 1 if nb < 5 else 1, depuis if nb else time.time())
    return ok


async def _photos(formulaire, dossier):
    """Photos et PDF recus -> (images des pages, texte extrait des PDF, message d'info)."""
    from lecons import pdf_lecon
    from lecons.ecriture import MAX_PHOTOS
    chemins, textes, infos = [], [], []
    for i, f in enumerate(formulaire.getlist("photos"), 1):
        if not hasattr(f, "read"):
            continue
        nom = getattr(f, "filename", "") or f"fichier {i}"
        type_mime = (getattr(f, "content_type", "") or "").lower()
        donnees = await f.read(pdf_lecon.TAILLE_MAX + 1)
        dossier.mkdir(parents=True, exist_ok=True)
        if pdf_lecon.est_pdf(donnees, nom, type_mime):
            if len(donnees) > pdf_lecon.TAILLE_MAX:
                raise ValueError(f"Le PDF « {nom} » est trop lourd (40 Mo maximum).")
            p = dossier / f"document {i:02d}.pdf"
            p.write_bytes(donnees)
            images, texte, total = pdf_lecon.convertir(
                p, dossier, len(chemins) + 1, MAX_PHOTOS - len(chemins))
            chemins += images
            if texte:
                textes.append(f"[Texte du PDF « {nom} », {total} page(s)]\n{texte}")
            if total > len(images):
                infos.append(f"« {nom} » : {total} pages, les {len(images)} premières sont "
                             "illustrées et tout le texte est lu.")
            continue
        ext = _TYPES.get(type_mime)
        if not ext:
            raise ValueError(f"« {nom} » n'est ni une image (JPG, PNG, WEBP) ni un PDF.")
        if len(donnees) > 15 * 1024 * 1024:
            raise ValueError(f"La photo « {nom} » est trop lourde (15 Mo maximum).")
        if len(chemins) >= MAX_PHOTOS:
            infos.append(f"8 pages maximum : « {nom} » n'a pas été prise en compte.")
            continue
        p = dossier / f"page {len(chemins) + 1:02d}{ext}"
        p.write_bytes(donnees)
        chemins.append(str(p))
    return chemins, "\n\n".join(textes), " ".join(infos)


def _avec_texte(consigne, texte_pdf):
    return f"{consigne}\n\n{texte_pdf}".strip() if texte_pdf else consigne


def creer_app():
    from fastapi import FastAPI, Request
    from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

    app = FastAPI(title="Lecons Magiques", docs_url=None, redoc_url=None, openapi_url=None)

    def refus(msg, statut):
        return JSONResponse({"ok": False, "message": msg}, status_code=statut)

    # ------------------------------------------------------------ interface PC
    @app.get("/")
    def accueil(request: Request):
        if not _local(request):
            return refus("L'interface s'ouvre uniquement sur le PC.", 403)
        return HTMLResponse((WEB / "index.html").read_text(encoding="utf-8"))

    @app.get("/api/local/infos")
    def infos(request: Request):
        if not _local(request):
            return refus("PC uniquement.", 403)
        c = config.charger()
        gpu = None
        try:
            import torch
            if torch.cuda.is_available():
                p = torch.cuda.get_device_properties(0)
                gpu = f"{p.name} ({p.total_memory / 1e9:.0f} Go)"
        except Exception:
            pass
        return {"ok": True, "prenom": c["enfant"]["prenom"], "age": c["enfant"]["age"],
                "gemini": bool(c["gemini"]["cle"]), "claude": bool(c["anthropic"]["cle"]),
                "voix_mode": c["voix"]["mode"], "voix_standard": c["voix"]["standard"],
                "voix_liste": voix.VOIX_LISTE, "voix_clonee": bool(voix.reference_clonee()),
                "style": c["voix"].get("style", "conteur"), "grave": c["voix"].get("grave", 0),
                "illustrations": illustrateur.disponible(), "gpu": gpu,
                "adresse": f"http://{ip_locale()}:{c['serveur']['port']}",
                "code": c["appli"]["code"], "apk": APK.exists(),
                "dossier": str(dossier_lecons()), "etat": generateur.ETAT}

    @app.post("/api/local/reglages")
    async def reglages(request: Request):
        if not _local(request):
            return refus("PC uniquement.", 403)
        d = await request.json()
        modifs = {}
        if "prenom" in d or "age" in d:
            modifs["enfant"] = {k: v for k, v in (("prenom", str(d.get("prenom", "")).strip()[:40]),
                                                  ("age", int(d.get("age") or 7))) if k in d}
        if d.get("gemini_cle"):
            modifs["gemini"] = {"cle": str(d["gemini_cle"]).strip()}
        if "claude_cle" in d:
            modifs["anthropic"] = {"cle": str(d["claude_cle"]).strip()}
        if d.get("voix_mode") in ("standard", "clonee"):
            modifs["voix"] = {"mode": d["voix_mode"]}
        if d.get("voix_standard") in [v["id"] for v in voix.VOIX_LISTE]:
            modifs.setdefault("voix", {})["standard"] = d["voix_standard"]
        if d.get("style") in voix.STYLES:
            modifs.setdefault("voix", {})["style"] = d["style"]
        if "grave" in d:
            modifs.setdefault("voix", {})["grave"] = max(-4.0, min(2.0, float(d["grave"] or 0)))
        if d.get("nouveau_code"):
            modifs["appli"] = {"code": f"{secrets.randbelow(900000) + 100000}"}
        config.enregistrer(modifs)
        return {"ok": True}

    @app.post("/api/local/voix")
    async def enregistrer_voix(request: Request):
        if not _local(request):
            return refus("PC uniquement.", 403)
        f = (await request.form()).get("audio")
        if not f:
            return refus("Aucun enregistrement recu.", 400)
        try:
            duree = voix.preparer_reference(await f.read())
        except ValueError as e:
            return refus(str(e), 400)
        except Exception as e:
            return refus(f"Fichier audio illisible ({type(e).__name__}). Utilise un WAV.", 400)
        config.enregistrer({"voix": {"mode": "clonee", "reference": "ma_voix.wav"}})
        return {"ok": True, "message": f"Voix enregistree ({duree:.0f} s)."}

    @app.post("/api/local/essai_voix")
    async def essai_voix(request: Request):
        if not _local(request):
            return refus("PC uniquement.", 403)
        if generateur.ETAT["en_cours"]:
            return refus("Une lecon est en preparation : reessaie apres.", 409)
        import io
        import wave
        v = voix.Voix()
        try:
            prenom = reglage("enfant.prenom", "") or "toi"
            audio, freq = v.synthetiser_phrase(
                f"Bonjour {prenom} ! Je suis le conteur des leçons magiques. "
                "On va apprendre plein de choses ensemble.")
        except ValueError as e:
            return refus(str(e), 400)
        finally:
            v.liberer()
        tampon = io.BytesIO()
        with wave.open(tampon, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(freq)
            w.writeframes(audio.tobytes())
        return Response(tampon.getvalue(), media_type="audio/wav")

    @app.post("/api/local/creer")
    async def creer(request: Request):
        if not _local(request):
            return refus("PC uniquement.", 403)
        form = await request.form(max_files=8, max_fields=20)
        dossier = RECUES / datetime.now().strftime("%Y-%m-%d %Hh%M%S")
        try:
            photos, texte_pdf, info = await _photos(form, dossier)
            consigne = _avec_texte(str(form.get("consigne") or "").strip()[:4000], texte_pdf)
            msg = generateur.lancer(str(form.get("sujet") or "").strip()[:120], consigne, photos,
                                    str(form.get("prenom") or "").strip()[:40],
                                    int(form.get("age") or 0), source="pc")
        except ValueError as e:
            return refus(str(e), 409)
        return {"ok": True, "message": f"{msg} {info}".strip()}

    @app.get("/api/local/etat")
    def etat(request: Request):
        if not _local(request):
            return refus("PC uniquement.", 403)
        return {"ok": True, **generateur.ETAT}

    @app.get("/api/local/lecons")
    def lecons(request: Request):
        if not _local(request):
            return refus("PC uniquement.", 403)
        return {"ok": True, "lecons": generateur.liste()}

    @app.get("/lecons/{dossier}/{fichier}")
    def fichier_lecon(dossier: str, fichier: str, request: Request):
        if not _local(request):
            return refus("PC uniquement.", 403)
        base = dossier_lecons().resolve()
        p = (base / dossier / fichier).resolve()
        if base not in p.parents or not p.is_file():
            return refus("Introuvable.", 404)
        return FileResponse(str(p))

    # ------------------------------------------------------------ appli Android
    def controle(request, avec_code=True):
        if not _maison(request):
            return refus("Reserve au reseau de la maison.", 403)
        if avec_code:
            ok = _code_ok(request)
            if ok is None:
                return refus("Trop de codes faux : reessaie dans 10 minutes.", 429)
            if not ok:
                return refus("Code d'acces incorrect (il s'affiche dans Reglages sur le PC).", 401)
        return None

    @app.get("/api/explication/ping")
    def ping(request: Request):
        return controle(request) or {"ok": True, "message": "Connecte a Lecons Magiques.",
                                     "prenom": reglage("enfant.prenom", "")}

    @app.get("/api/explication/etat")
    def etat_mobile(request: Request):
        return controle(request) or {"ok": True, **generateur.ETAT}

    @app.post("/api/explication")
    async def recevoir(request: Request):
        erreur = controle(request)
        if erreur:
            return erreur
        form = await request.form(max_files=8, max_fields=20)
        dossier = RECUES / datetime.now().strftime("%Y-%m-%d %Hh%M%S")
        note = str(form.get("note") or "").strip()[:2000]
        try:
            photos, texte_pdf, info = await _photos(form, dossier)
            msg = generateur.lancer(str(form.get("sujet") or "").strip()[:120],
                                    _avec_texte(note, texte_pdf), photos,
                                    str(form.get("prenom") or "").strip()[:40], 0,
                                    source="android")
        except ValueError as e:
            return refus(str(e), 409)
        return {"ok": True, "message": f"{msg} {info}".strip(), "photos": len(photos)}

    @app.get("/lecons-magiques.apk")
    def apk(request: Request):
        if not _maison(request):
            return refus("Reserve au reseau de la maison.", 403)
        if not APK.exists():
            return refus("Appli absente du dossier android.", 404)
        return FileResponse(str(APK), media_type="application/vnd.android.package-archive",
                            filename="LeconsMagiques.apk")

    return app
