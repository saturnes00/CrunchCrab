"""Fabrique les images du README : docs/calques.png, docs/styles-2.png et docs/capture.png.

Les photos viennent des données libres de scikit-image (python3 -m pip install scikit-image).
Lancer depuis la racine du projet : python3 outils/demo.py
"""

import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import calques  # noqa: E402
import moteur  # noqa: E402
from skimage import data  # noqa: E402

FOND = (11, 11, 13)
DOCS = os.path.join(RACINE, "docs")


def police(taille):
    for chemin in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                   "C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(chemin):
            return ImageFont.truetype(chemin, taille)
    return ImageFont.load_default()


def pastille(image, texte, x, y, taille=20):
    """La même étiquette sombre que sur la planche des styles d'origine."""
    d = ImageDraw.Draw(image)
    f = police(taille)
    l, t, r, b = d.textbbox((0, 0), texte, font=f)
    d.rounded_rectangle((x, y, x + r - l + 20, y + b - t + 16), radius=8, fill=(17, 15, 20))
    d.text((x + 10 - l, y + 8 - t), texte, font=f, fill=(244, 238, 232))


def recadrer(img, w, h):
    sh, sw = img.shape[:2]
    if sw / sh > w / h:
        nw = int(sh * w / h)
        img = img[:, (sw - nw) // 2:(sw - nw) // 2 + nw]
    else:
        nh = int(sw * h / w)
        img = img[(sh - nh) // 2:(sh - nh) // 2 + nh]
    return np.asarray(Image.fromarray(np.ascontiguousarray(img)).resize((w, h), Image.Resampling.LANCZOS))


def reglages(style):
    import app
    s = app.STYLES[style]
    return {**moteur.REGLAGES_DEFAUT, **s, "palette": list(moteur.PALETTES[s["palette_nom"]])}


def demo_calques():
    """Avant / masque / après : le chat en Game Boy, son visage en néon."""
    chat = recadrer(data.chelsea(), 400, 300)
    masque = calques.masque_plein(300, 400, 0)
    masque = calques.forme(masque, "ellipse", 110, 40, 310, 250)
    doc = calques.nouveau_document({}, reglages("Game Boy"))
    haut = calques.nouveau_calque("Visage", {}, reglages("Néon nuit"))
    haut.update(masque=masque, adoucir=60)
    doc["calques"].append(haut)
    resultat = calques.rendre(chat, doc)
    vue_masque = np.asarray(Image.fromarray(calques._en_octets(
        calques._masque_final(haut, 300, 400, None))).convert("RGB"))
    planche = Image.new("RGB", (3 * 400 + 4 * 10, 300 + 20), FOND)
    for i, (img, nom) in enumerate(((chat, "1. L'original"), (vue_masque, "2. Le masque peint"),
                                    (resultat, "3. Deux calques"))):
        tuile = Image.fromarray(img)
        pastille(tuile, nom, 12, 300 - 46)
        planche.paste(tuile, (10 + i * 410, 10))
    planche.save(os.path.join(DOCS, "calques.png"), optimize=True)


def nouveaux_styles():
    photos = [recadrer(data.chelsea(), 400, 300), recadrer(data.coffee(), 400, 300),
              recadrer(data.rocket(), 400, 300)]
    noms = ["Terminal ASCII", "Néon nuit", "Quadrichromie", "Peinture", "Caméra thermique",
            "Pellicule 8 mm", "Saturnes Vapor", "Mosaïque", "Fantôme"]
    planche = Image.new("RGB", (3 * 400 + 4 * 10, 3 * 300 + 4 * 10), FOND)
    for i, nom in enumerate(noms):
        r = reglages(nom)
        # Les tuiles font 400 px : on réduit les tailles comme pour une image de 900 px
        k = 400 / 900
        r["taille_pixel"] = max(1, round(r["taille_pixel"] * k + 0.4))
        r["taille_motif"] = max(3, round(r["taille_motif"] * k + 0.4))
        if r["ascii"]:
            r["ascii"] = 8
        if r["mosaique_hex"]:
            r["mosaique_hex"] = 7
        tuile = Image.fromarray(moteur.traiter(photos[i % 3], r))
        pastille(tuile, nom, 12, 300 - 46)
        planche.paste(tuile, (10 + (i % 3) * 410, 10 + (i // 3) * 310))
    planche.save(os.path.join(DOCS, "styles-2.png"), optimize=True)


def capture():
    """L'interface avec deux calques et le masque visible."""
    from PySide6.QtWidgets import QApplication
    import app
    import theme as t
    qa = QApplication.instance() or QApplication([])
    t.charger_polices()
    qa.setStyleSheet(t.feuille_de_style())
    chemin = os.path.join(DOCS, "_chat.png")
    Image.fromarray(np.asarray(Image.fromarray(data.chelsea()).resize((902, 600), Image.Resampling.LANCZOS))).save(chemin)
    f = app.Fenetre()
    f.resize(1440, 880)
    f.show()

    def pomper(n=40):
        for _ in range(n):
            qa.processEvents()
            time.sleep(0.02)

    f.charger(chemin)
    f._appliquer_style("Quadrichromie")
    f.renommer_calque(0, "Fond imprimé")
    f.nouveau_calque()
    f.renommer_calque(1, "Visage néon")
    f._appliquer_style("Néon nuit")
    f._forme("ellipse", 260, 90, 640, 520, True)
    f.cc["adoucir"].definir(45)
    f.b_voir_masque.setChecked(False)
    f._derniere_demande = None
    f.minuteur.start()
    pomper(120)
    f.vue.astuce = ""
    f.vue._message = ""
    image = f.grab().toImage()
    # En mode hors écran, Qt laisse une bande vide en haut (la barre de menus) : on la retire
    haut = 0
    while haut < 40 and image.pixelColor(image.width() // 2, haut).lightness() > 200:
        haut += 1
    image.copy(0, haut, image.width(), image.height() - haut).save(os.path.join(DOCS, "capture.png"))
    os.remove(chemin)
    f.rendu.arreter()
    f.miniatures.arreter()


if __name__ == "__main__":
    os.makedirs(DOCS, exist_ok=True)
    demo_calques()
    nouveaux_styles()
    capture()
    print("Images créées : docs/calques.png, docs/styles-2.png, docs/capture.png")
