"""Lecons en PDF : chaque page devient une image (comme une photo), et le texte du PDF,
quand il en contient, est aussi transmis a l'IA pour une lecture parfaite."""
import logging
from pathlib import Path

LOG = logging.getLogger("lecons.pdf")
TAILLE_MAX = 40 * 1024 * 1024        # 40 Mo par PDF
TEXTE_MAX = 30000                    # caracteres de texte transmis au plus
COTE_MAX = 2000                      # pixels, comme les photos


def est_pdf(donnees, nom="", type_mime=""):
    return (donnees[:5] == b"%PDF-" or (type_mime or "").lower() == "application/pdf"
            or (nom or "").lower().endswith(".pdf"))


def convertir(chemin_pdf, dossier, debut, places):
    """Rend au plus `places` pages en JPEG dans `dossier` (numerotees a partir de `debut`).
    Renvoie (liste des images, texte du PDF, nombre total de pages)."""
    import pypdfium2 as pdfium
    try:
        doc = pdfium.PdfDocument(str(chemin_pdf))
    except Exception as e:
        raise ValueError(f"Le PDF « {Path(chemin_pdf).name} » est illisible ou protégé par un mot de passe.") from e
    images, textes = [], []
    try:
        total = len(doc)
        if total == 0:
            raise ValueError(f"Le PDF « {Path(chemin_pdf).name} » ne contient aucune page.")
        for i in range(total):
            page = doc[i]
            try:
                if sum(len(t) for t in textes) < TEXTE_MAX:
                    try:
                        tp = page.get_textpage()
                        t = tp.get_text_range().strip()
                        tp.close()
                        if t:
                            textes.append(f"--- page {i + 1} ---\n{t}")
                    except Exception as e:
                        LOG.warning("texte page %s illisible : %s", i + 1, e)
                if len(images) < places:
                    largeur, hauteur = page.get_size()
                    echelle = min(COTE_MAX / max(largeur, hauteur), 200 / 72)
                    img = page.render(scale=echelle).to_pil().convert("RGB")
                    p = Path(dossier) / f"page {debut + len(images):02d}.jpg"
                    img.save(p, "JPEG", quality=88)
                    images.append(str(p))
            finally:
                page.close()
    finally:
        doc.close()
    texte = "\n\n".join(textes)[:TEXTE_MAX]
    LOG.info("PDF %s : %d pages, %d en images, %d caracteres de texte",
             Path(chemin_pdf).name, total, len(images), len(texte))
    return images, texte, total
