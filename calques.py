"""
Calques, masques et projets de Crunch Crab (sans aucune interface graphique).

Un *document*, c'est :
  - une géométrie : la liste des rotations, miroirs et recadrages appliqués à l'image ;
  - une pile de calques, du bas vers le haut. Chaque calque a ses propres réglages
    (un look complet de Crunch Crab), une opacité, un mode de fusion, et un masque
    facultatif qui dit où l'effet s'applique (255 = partout, 0 = nulle part).

`rendre(src, doc)` calcule l'image finale. Les effets de chaque calque sont gardés en
cache : quand on peint un masque, seul le mélange final est recalculé, ce qui est rapide.
"""

import base64
import io
import json

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import moteur

FUSIONS = ["Normal", "Produit", "Écran", "Incrustation", "Lumière douce", "Lumière vive",
           "Différence", "Addition", "Soustraction", "Couleur", "Luminosité"]
SOURCES = ["Image d'origine", "Calques du dessous"]
LUMA = moteur.LUMA


# ---------------------------------------------------------------------------
# Document
# ---------------------------------------------------------------------------

def nouveau_calque(nom="Calque", etat=None, reglages=None):
    return {"nom": nom, "etat": dict(etat or {}), "reglages": dict(reglages or {}),
            "masque": None, "opacite": 100, "fusion": "Normal", "source": SOURCES[0],
            "visible": True, "adoucir": 0}


def nouveau_document(etat=None, reglages=None):
    return {"geometrie": [], "calques": [nouveau_calque("Calque 1", etat, reglages)], "actif": 0,
            "echelle_export": 1}


def copier_document(doc):
    """Copie légère : les masques sont partagés (on ne les modifie jamais sur place)."""
    return {"geometrie": [list(op) for op in doc["geometrie"]],
            "calques": [{**c, "etat": dict(c["etat"]), "reglages": dict(c["reglages"])}
                        for c in doc["calques"]],
            "actif": doc["actif"], "echelle_export": doc.get("echelle_export", 1)}


def memes_documents(a, b):
    if a is None or b is None or len(a["calques"]) != len(b["calques"]):
        return False
    if a["geometrie"] != b["geometrie"]:  # changer de calque actif n'est pas une modification
        return False
    for ca, cb in zip(a["calques"], b["calques"]):
        if ca["masque"] is not cb["masque"]:
            return False
        for cle in ("nom", "etat", "opacite", "fusion", "source", "visible", "adoucir"):
            if ca[cle] != cb[cle]:
                return False
    return True


def est_simple(doc):
    """Un seul calque visible, sans masque ni fusion : on peut appeler le moteur directement."""
    visibles = [c for c in doc["calques"] if c["visible"]]
    return len(visibles) == 1 and visibles[0]["masque"] is None and \
        visibles[0]["opacite"] >= 100 and visibles[0]["fusion"] == "Normal"


# ---------------------------------------------------------------------------
# Géométrie : rotations, miroirs, recadrage
# ---------------------------------------------------------------------------

def transformer(img, op):
    """Applique une opération de géométrie à une image (H×W×3) ou à un masque (H×W)."""
    nom = op[0]
    if nom == "rotation":          # quart de tour dans le sens des aiguilles d'une montre
        return np.rot90(img, -int(op[1]) // 90 % 4)
    if nom == "miroir_h":
        return img[:, ::-1]
    if nom == "miroir_v":
        return img[::-1]
    if nom == "recadrage":
        x, y, w, h = (int(v) for v in op[1:5])
        return img[y:y + h, x:x + w]
    return img


def appliquer_geometrie(img, geometrie):
    for op in geometrie:
        img = transformer(img, op)
    return np.ascontiguousarray(img)


def taille_apres(shape, geometrie):
    h, w = shape[:2]
    for op in geometrie:
        if op[0] == "rotation" and int(op[1]) // 90 % 2:
            h, w = w, h
        elif op[0] == "recadrage":
            w, h = int(op[3]), int(op[4])
    return h, w


def ajouter_geometrie(doc, op):
    """Ajoute une opération et transforme tous les masques avec, pour qu'ils restent en place."""
    doc["geometrie"].append(list(op))
    for c in doc["calques"]:
        if c["masque"] is not None:
            c["masque"] = np.ascontiguousarray(transformer(c["masque"], op))


# ---------------------------------------------------------------------------
# Masques
# ---------------------------------------------------------------------------

def masque_plein(h, w, valeur=255):
    return np.full((h, w), valeur, np.uint8)


def trait(masque, x0, y0, x1, y1, rayon, durete, ajouter=True):
    """Peint (ou efface) un trait de pinceau rond, d'un point à l'autre, directement dans le masque.

    durete : 0 = bord très doux, 1 = bord net."""
    h, w = masque.shape
    rayon = max(0.5, float(rayon))
    xa, xb = int(max(0, min(x0, x1) - rayon - 1)), int(min(w, max(x0, x1) + rayon + 2))
    ya, yb = int(max(0, min(y0, y1) - rayon - 1)), int(min(h, max(y0, y1) + rayon + 2))
    if xa >= xb or ya >= yb:
        return
    yy, xx = np.mgrid[ya:yb, xa:xb].astype(np.float32)
    # Distance de chaque pixel au segment [p0, p1]
    dx, dy = x1 - x0, y1 - y0
    long2 = dx * dx + dy * dy
    if long2 > 0:
        t = np.clip(((xx - x0) * dx + (yy - y0) * dy) / long2, 0, 1)
    else:
        t = 0
    d = np.hypot(xx - (x0 + t * dx), yy - (y0 + t * dy)) / rayon
    plein = min(0.999, max(0.0, float(durete)))
    alpha = np.clip((1 - d) / (1 - plein), 0, 1)
    zone = masque[ya:yb, xa:xb]
    if ajouter:
        np.maximum(zone, (alpha * 255).astype(np.uint8), out=zone)
    else:
        np.minimum(zone, ((1 - alpha) * 255).astype(np.uint8), out=zone)


def forme(masque, genre, x0, y0, x1, y1, ajouter=True):
    """Remplit un rectangle ou une ellipse dans le masque (renvoie un nouveau masque)."""
    im = Image.fromarray(masque)
    d = ImageDraw.Draw(im)
    boite = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    valeur = 255 if ajouter else 0
    if genre == "ellipse":
        d.ellipse(boite, fill=valeur)
    else:
        d.rectangle(boite, fill=valeur)
    return np.asarray(im).copy()


def degrade(h, w, x0, y0, x1, y1):
    """Masque en dégradé : l'effet est complet au point de départ et disparaît à l'arrivée."""
    dx, dy = x1 - x0, y1 - y0
    long2 = max(1e-6, dx * dx + dy * dy)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.clip(((xx - x0) * dx + (yy - y0) * dy) / long2, 0, 1)
    return ((1 - t) * 255 + 0.5).astype(np.uint8)


def baguette(img, x, y, tolerance, contigu=True):
    """Sélectionne les pixels de couleur proche de celui cliqué (baguette magique).

    contigu : seulement la zone d'un seul tenant autour du clic."""
    h, w, _ = img.shape
    x, y = int(min(max(x, 0), w - 1)), int(min(max(y, 0), h - 1))
    ref = img[y, x].astype(np.float32)
    dist = np.sqrt(((img.astype(np.float32) - ref) ** 2).sum(axis=2)) / (np.sqrt(3) * 255)
    proche = dist <= tolerance / 100
    if not contigu:
        return (proche * 255).astype(np.uint8)
    im = Image.fromarray((proche * 255).astype(np.uint8))
    ImageDraw.floodfill(im, (x, y), 128)
    return ((np.asarray(im) == 128) * 255).astype(np.uint8)


def combiner(masque, nouveau, ajouter=True):
    """Ajoute (ou retire) une sélection à un masque existant."""
    if ajouter:
        return np.maximum(masque, nouveau)
    return np.minimum(masque, 255 - nouveau)


def _masque_final(c, h, w, cache):
    m = c["masque"]
    if m.shape != (h, w):  # ne devrait pas arriver ; au pire on étire
        m = np.asarray(Image.fromarray(m).resize((w, h), Image.Resampling.NEAREST))
    if not c["adoucir"]:
        return m.astype(np.float32) / 255
    cle = ("adoucir", id(c["masque"]), c.get("vm", 0), c["adoucir"], h, w)
    if cache is not None and cle in cache:
        return cache[cle][1]
    rayon = c["adoucir"] / 100 * max(h, w) * 0.02
    doux = np.asarray(Image.fromarray(m).filter(ImageFilter.GaussianBlur(rayon)),
                      np.float32) / 255
    if cache is not None:
        cache[cle] = (c["masque"], doux)  # on garde le masque pour que son id reste valable
    return doux


# ---------------------------------------------------------------------------
# Modes de fusion
# ---------------------------------------------------------------------------

def fusionner(a, b, mode):
    """a = ce qu'il y a dessous, b = le calque (flottants entre 0 et 1)."""
    if mode == "Produit":
        r = a * b
    elif mode == "Écran":
        r = 1 - (1 - a) * (1 - b)
    elif mode == "Incrustation":
        r = np.where(a < 0.5, 2 * a * b, 1 - 2 * (1 - a) * (1 - b))
    elif mode == "Lumière douce":
        r = (1 - 2 * b) * a * a + 2 * b * a
    elif mode == "Lumière vive":
        r = np.where(b < 0.5, 1 - (1 - a) / np.maximum(2 * b, 1e-3),
                     a / np.maximum(2 * (1 - b), 1e-3))
    elif mode == "Différence":
        r = np.abs(a - b)
    elif mode == "Addition":
        r = a + b
    elif mode == "Soustraction":
        r = a - b
    elif mode == "Couleur":
        r = b - (b @ LUMA)[..., None] + (a @ LUMA)[..., None]
    elif mode == "Luminosité":
        r = a - (a @ LUMA)[..., None] + (b @ LUMA)[..., None]
    else:
        return b  # déjà entre 0 et 1 : pas besoin de copie
    return np.clip(r, 0, 1)


# ---------------------------------------------------------------------------
# Rendu
# ---------------------------------------------------------------------------

def _ajuster(img, h, w):
    """Ramène une image à h × w : le moteur rogne parfois quelques pixels (taille des pixels)."""
    ih, iw = img.shape[:2]
    if (ih, iw) == (h, w):
        return img
    img = img[:h, :w]
    ih, iw = img.shape[:2]
    if ih < h or iw < w:
        img = np.pad(img, ((0, h - ih), (0, w - iw), (0, 0)), mode="edge")
    return img


class Cache:
    """Garde les derniers effets calculés, pour ne pas recalculer un calque qui n'a pas bougé."""

    def __init__(self, taille=12):
        self.taille = taille
        self.d = {}

    def get(self, cle, src):
        v = self.d.get(cle)
        if v is not None and v[0] is src:
            self.d[cle] = self.d.pop(cle)  # le plus récent à la fin
            return v[1]
        return None

    def mettre(self, cle, src, valeur):
        self.d[cle] = (src, valeur)
        while len(self.d) > self.taille:
            self.d.pop(next(iter(self.d)))

    def __contains__(self, cle):
        return cle in self.d

    def __getitem__(self, cle):
        return self.d[cle]

    def __setitem__(self, cle, v):
        self.d[cle] = v
        while len(self.d) > self.taille:
            self.d.pop(next(iter(self.d)))


def _cle_reglages(r):
    return json.dumps(r, sort_keys=True, ensure_ascii=False, default=str)


def rendre(src, doc, frame=0, avec_echelle=False, parallele=True, cache=None):
    """Calcule l'image finale d'un document (tableau RVB uint8)."""
    base = appliquer_geometrie(src, doc["geometrie"])
    echelle = int(doc.get("echelle_export", 1)) if avec_echelle else 1
    visibles = [c for c in doc["calques"] if c["visible"]]
    if not visibles:
        out = base
    elif est_simple(doc):
        r = {**visibles[0]["reglages"], "echelle_export": echelle}
        return moteur.traiter(base, r, frame, avec_echelle=avec_echelle, parallele=parallele)
    else:
        h, w = base.shape[:2]
        cle_base = ("base", id(src), json.dumps(doc["geometrie"]))
        base_f = cache.get(cle_base, src) if cache is not None else None
        if base_f is None:
            base_f = base.astype(np.float32) / 255
            if cache is not None:
                cache.mettre(cle_base, src, base_f)
        res = base_f
        cle_dessous = "origine"
        for c in visibles:
            chaine = c["source"] == SOURCES[1]
            entree = _en_octets(res) if chaine else base
            r = {**c["reglages"], "echelle_export": 1}
            cle = ("effet", id(src), json.dumps(doc["geometrie"]), frame, _cle_reglages(r),
                   cle_dessous if chaine else "origine")
            effet = cache.get(cle, src) if cache is not None else None
            if effet is None:
                effet = _ajuster(moteur.traiter(entree, r, frame, parallele=parallele), h, w)
                effet = effet.astype(np.float32) / 255
                if cache is not None:
                    cache.mettre(cle, src, effet)
            melange = fusionner(res, effet, c["fusion"])
            alpha = c["opacite"] / 100
            if c["masque"] is not None:
                alpha = _masque_final(c, h, w, cache)[..., None] * alpha
            if melange is effet and np.isscalar(alpha) and alpha >= 1:
                res = effet
            else:
                res = res + (melange - res) * alpha
            cle_dessous = (cle, id(c["masque"]), c.get("vm", 0), c["opacite"], c["fusion"],
                           c["adoucir"])
        out = _en_octets(res)
    if echelle > 1:
        hh, ww = out.shape[:2]
        out = np.asarray(Image.fromarray(out).resize((ww * echelle, hh * echelle),
                                                     Image.Resampling.NEAREST))
    return out


def _en_octets(a):
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


# ---------------------------------------------------------------------------
# Projets (.crunch) : tout le travail dans un seul fichier
# ---------------------------------------------------------------------------

def _png64(arr):
    tampon = io.BytesIO()
    Image.fromarray(arr).save(tampon, "PNG", optimize=True)
    return base64.b64encode(tampon.getvalue()).decode("ascii")


def _depuis_png64(texte):
    return np.asarray(Image.open(io.BytesIO(base64.b64decode(texte)))).copy()


def enregistrer_projet(chemin, doc, src=None, chemin_video=None):
    """L'image est rangée dans le fichier (il reste lisible ailleurs) ; une vidéo est référencée."""
    source = {"type": "video", "chemin": chemin_video} if chemin_video else \
        {"type": "image", "png": _png64(src)}
    donnees = {"format": "crunchcrab", "version": 1, "source": source,
               "geometrie": doc["geometrie"], "actif": doc["actif"],
               "echelle_export": doc.get("echelle_export", 1),
               "calques": [{**{k: c[k] for k in ("nom", "etat", "opacite", "fusion", "source",
                                                 "visible", "adoucir")},
                            "masque": _png64(c["masque"]) if c["masque"] is not None else None}
                           for c in doc["calques"]]}
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False)


def charger_projet(chemin):
    """Renvoie (document, image source ou None, chemin de la vidéo ou None).
    Les réglages de chaque calque sont à recalculer depuis leur « etat » par l'appelant."""
    with open(chemin, encoding="utf-8") as f:
        d = json.load(f)
    if d.get("format") != "crunchcrab":
        raise ValueError("Ce fichier n'est pas un projet Crunch Crab.")
    src = video = None
    if d["source"]["type"] == "image":
        src = _depuis_png64(d["source"]["png"])
        if src.ndim == 2:
            src = np.dstack([src] * 3)
        src = np.ascontiguousarray(src[..., :3])
    else:
        video = d["source"]["chemin"]
    calques = []
    for c in d["calques"]:
        n = nouveau_calque(c["nom"], c["etat"])
        n.update({k: c[k] for k in ("opacite", "fusion", "source", "visible", "adoucir")})
        n["masque"] = _depuis_png64(c["masque"]) if c.get("masque") else None
        calques.append(n)
    doc = {"geometrie": [list(op) for op in d["geometrie"]], "calques": calques,
           "actif": min(d.get("actif", 0), len(calques) - 1),
           "echelle_export": d.get("echelle_export", 1)}
    return doc, src, video


def doc_pour_image(doc, shape):
    """Adapte un document à une autre image (traitement par lots) : on garde les looks,
    les rotations et miroirs, mais un masque ou un recadrage d'une autre taille n'a pas de sens."""
    d = copier_document(doc)
    d["geometrie"] = [op for op in d["geometrie"] if op[0] != "recadrage"]
    h, w = taille_apres(shape, d["geometrie"])
    for c in d["calques"]:
        if c["masque"] is not None and c["masque"].shape != (h, w):
            c["masque"] = None
    if [op for op in doc["geometrie"] if op[0] == "recadrage"]:
        # La géométrie d'origine avait un recadrage : les masques n'ont plus la bonne taille
        for c in d["calques"]:
            c["masque"] = None
    return d
