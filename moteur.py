"""
Moteur de Crunch Crab.

Tout le traitement d'image se passe ici, sans aucune interface graphique.
La fonction principale est `traiter(image, reglages, frame)` : elle prend une
image (tableau numpy RVB uint8) et renvoie l'image « croquée ».

Le pipeline, dans l'ordre :
  1. Réduction (taille des pixels)
  2. Retouche      : lumière, couleurs, flou, netteté, encrage
  3. Déformations  : miroir, ondulation, tri de pixels
  4. Tramage       : la palette et la façon de poser les points
  5. Glitch        : tranches, blocs, lignes étirées
  6. Optique       : aberration chromatique, décalage RVB, bavure VHS, lueur, fuite de lumière
  7. Écran         : artefacts JPEG, postérisation, bande VHS, lignes CRT, grille, courbure,
                     vignette, grain

Les boucles pixel par pixel sont compilées par Numba (@njit) : c'est ce qui
rend le programme presque aussi rapide que du C.
"""

import io
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

if getattr(sys, "frozen", False):
    # Dans l'app empaquetée, le cache de compilation va dans le dossier utilisateur
    # (à régler avant d'importer numba)
    os.environ.setdefault("NUMBA_CACHE_DIR", os.path.join(os.path.expanduser("~"), ".cache",
                                                          "crunchcrab"))

import numpy as np  # noqa: E402
from numba import njit  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402


def compiler(fn):
    """Compile une fonction en code machine, avec un cache sur disque quand c'est possible."""
    try:
        return njit(cache=True, nogil=True)(fn)
    except Exception:  # pas de cache disponible (app empaquetée sans sources) : tant pis
        return njit(nogil=True)(fn)


LUMA = np.array([0.299, 0.587, 0.114], np.float32)

# ---------------------------------------------------------------------------
# Calcul sur plusieurs cœurs
# ---------------------------------------------------------------------------
# Les fonctions compilées relâchent le GIL (nogil=True) : on peut donc découper
# l'image en bandes horizontales et les calculer en même temps sur tous les cœurs.
# L'export vidéo traite déjà plusieurs images à la fois : il désactive ce découpage.

COEURS = max(1, os.cpu_count() or 1)
_pool = None
_local = threading.local()


def _bandes(noyau, h, *args):
    """Appelle noyau(*args, y0, y1) sur des bandes de lignes, en parallèle si ça vaut le coup."""
    n = COEURS if getattr(_local, "parallele", True) and h >= 64 else 1
    if n == 1:
        noyau(*args, 0, h)
        return
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(COEURS, thread_name_prefix="bande")
    pas = -(-h // n)
    taches = [_pool.submit(noyau, *args, y0, min(h, y0 + pas)) for y0 in range(0, h, pas)]
    for t in taches:
        t.result()

# ---------------------------------------------------------------------------
# Palettes
# ---------------------------------------------------------------------------

PALETTES = {
    "Noir & blanc": ["#000000", "#ffffff"],
    "Encre & papier": ["#1b1a17", "#efe7d6"],
    "Game Boy": ["#0f380f", "#306230", "#8bac0f", "#9bbc0f"],
    "CGA": ["#000000", "#55ffff", "#ff55ff", "#ffffff"],
    "PICO-8": ["#000000", "#1d2b53", "#7e2553", "#008751", "#ab5236", "#5f574f",
               "#c2c3c7", "#fff1e8", "#ff004d", "#ffa300", "#ffec27", "#00e436",
               "#29adff", "#83769c", "#ff77a8", "#ffccaa"],
    "Commodore 64": ["#000000", "#ffffff", "#880000", "#aaffee", "#cc44cc", "#00cc55",
                     "#0000aa", "#eeee77", "#dd8855", "#664400", "#ff7777", "#333333",
                     "#777777", "#aaff66", "#0088ff", "#bbbbbb"],
    "Télétexte": ["#000000", "#ff0000", "#00ff00", "#ffff00", "#0000ff", "#ff00ff",
                  "#00ffff", "#ffffff"],
    "Crabe": ["#120808", "#5c1a14", "#d9432b", "#ff8a5c", "#ffe2c8"],
    "Abysses": ["#03070d", "#0b2a3d", "#11667a", "#3fb8af", "#d7f5e9"],
    "Sépia": ["#2b1d0e", "#6b4a2b", "#b08a5a", "#f1e3c6"],
    "Écran ambre": ["#140a00", "#7a4100", "#ffb000"],
    "Phosphore vert": ["#001400", "#00701a", "#33ff66"],
    "Néon": ["#0b0221", "#3d0a6b", "#ff2a6d", "#05d9e8", "#d1f7ff"],
    "Vaporwave": ["#2e2157", "#ff71ce", "#01cdfe", "#05ffa1", "#b967ff", "#fffb96"],
    "Risographie": ["#1a1a1a", "#0078bf", "#ff48b0", "#f7f1e3"],
    "Coucher de soleil": ["#1a0f2e", "#5b1f4f", "#c2365a", "#f57b42", "#ffd27a"],
    "Bichromie bleue": ["#0a1033", "#e9edf7"],
    "Game Boy Pocket": ["#000000", "#555555", "#aaaaaa", "#ffffff"],
    "ZX Spectrum": ["#000000", "#0000d7", "#d70000", "#d700d7", "#00d700", "#00d7d7",
                    "#d7d700", "#d7d7d7", "#0000ff", "#ff0000", "#ff00ff", "#00ff00",
                    "#00ffff", "#ffff00", "#ffffff"],
    "Macintosh II": ["#ffffff", "#fbf305", "#ff6403", "#dd0907", "#f20884", "#4700a5",
                     "#0000d3", "#02abea", "#1fb714", "#006412", "#562c05", "#90713a",
                     "#c0c0c0", "#808080", "#404040", "#000000"],
    "Fraise lait": ["#2d1b2e", "#b0305c", "#eb564b", "#ffb0a3", "#fff4e0"],
    "Saturnes Vapor": ["#07040f", "#9d5cff", "#ff3db1", "#2ee6ff", "#ece4ff"],
    "Néon nuit": ["#07040f", "#2ee6ff", "#d45cff"],
    "Thermique": ["#000000", "#2a0a5e", "#8a1c7c", "#e2401e", "#ffb000", "#ffffff"],
    "Cyanotype": ["#0b1f3a", "#1d4e89", "#5b8fc7", "#e8eef5"],
}


def hex_vers_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_vers_hex(rgb):
    return "#%02x%02x%02x" % tuple(int(c) for c in rgb)


def palette_niveaux_de_gris(n):
    n = max(2, n)
    return [rgb_vers_hex((round(255 * i / (n - 1)),) * 3) for i in range(n)]


def palette_depuis_image(img, n):
    """Extrait les n couleurs dominantes d'une image (algorithme median cut)."""
    petite = Image.fromarray(img)
    petite.thumbnail((256, 256))
    q = petite.quantize(colors=max(2, n), method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[: 3 * max(2, n)]
    couleurs = [rgb_vers_hex(pal[i:i + 3]) for i in range(0, len(pal), 3)]
    couleurs.sort(key=lambda c: sum(hex_vers_rgb(c)))  # du plus sombre au plus clair
    return couleurs


# ---------------------------------------------------------------------------
# Algorithmes de tramage
# ---------------------------------------------------------------------------

# Diffusion d'erreur : (décalage x, décalage y, poids) et diviseur
NOYAUX = {
    "Floyd-Steinberg": ([(1, 0, 7), (-1, 1, 3), (0, 1, 5), (1, 1, 1)], 16),
    "Atkinson (Mac classique)": ([(1, 0, 1), (2, 0, 1), (-1, 1, 1), (0, 1, 1), (1, 1, 1),
                                  (0, 2, 1)], 8),
    "Jarvis-Judice-Ninke": ([(1, 0, 7), (2, 0, 5), (-2, 1, 3), (-1, 1, 5), (0, 1, 7),
                             (1, 1, 5), (2, 1, 3), (-2, 2, 1), (-1, 2, 3), (0, 2, 5),
                             (1, 2, 3), (2, 2, 1)], 48),
    "Stucki": ([(1, 0, 8), (2, 0, 4), (-2, 1, 2), (-1, 1, 4), (0, 1, 8), (1, 1, 4),
                (2, 1, 2), (-2, 2, 1), (-1, 2, 2), (0, 2, 4), (1, 2, 2), (2, 2, 1)], 42),
    "Burkes": ([(1, 0, 8), (2, 0, 4), (-2, 1, 2), (-1, 1, 4), (0, 1, 8), (1, 1, 4),
                (2, 1, 2)], 32),
    "Sierra": ([(1, 0, 5), (2, 0, 3), (-2, 1, 2), (-1, 1, 4), (0, 1, 5), (1, 1, 4),
                (2, 1, 2), (-1, 2, 2), (0, 2, 3), (1, 2, 2)], 32),
    "Sierra 2 lignes": ([(1, 0, 4), (2, 0, 3), (-2, 1, 1), (-1, 1, 2), (0, 1, 3),
                         (1, 1, 2), (2, 1, 1)], 16),
    "Sierra Lite": ([(1, 0, 2), (-1, 1, 1), (0, 1, 1)], 4),
    "Shiau-Fan": ([(1, 0, 4), (-3, 1, 1), (-2, 1, 1), (-1, 1, 2), (0, 1, 8)], 16),
    "Fan": ([(1, 0, 7), (-2, 1, 1), (-1, 1, 3), (0, 1, 5)], 16),
    "Diffusion horizontale": ([(1, 0, 1)], 1),
    "Diffusion verticale": ([(0, 1, 1)], 1),
}

ORDONNES = ["Bayer 2×2", "Bayer 4×4", "Bayer 8×8", "Bayer 16×16", "Bruit bleu",
            "Trame en points", "Trame en lignes", "Trame diagonale", "Trame en croix",
            "Trame en vagues"]

AUTRES = ["Aucun (seuil)", "Bruit aléatoire", "Demi-teinte (points ronds)",
          "Quadrichromie (CMJN)"]

ALGORITHMES = list(NOYAUX) + ORDONNES + AUTRES

AVEC_MOTIF = {"Trame en points", "Trame en lignes", "Trame diagonale", "Trame en croix",
              "Trame en vagues", "Demi-teinte (points ronds)", "Quadrichromie (CMJN)"}

MIROIRS = ["Aucun", "Gauche → droite", "Droite → gauche", "Haut → bas", "Kaléidoscope"]
DIRECTIONS = ["Horizontal", "Vertical"]


@compiler
def _plus_proche(r, g, b, pal, wr, wg, wb):
    meilleur = 0
    dmin = 1e18
    for i in range(pal.shape[0]):
        dr = r - pal[i, 0]
        dg = g - pal[i, 1]
        db = b - pal[i, 2]
        d = wr * dr * dr + wg * dg * dg + wb * db * db
        if d < dmin:
            dmin = d
            meilleur = i
    return meilleur


@compiler
def _carte_plus_proche(img, pal, poids, out, y0, y1):
    w = img.shape[1]
    for y in range(y0, y1):
        for x in range(w):
            out[y, x] = _plus_proche(img[y, x, 0], img[y, x, 1], img[y, x, 2],
                                     pal, poids[0], poids[1], poids[2])


@compiler
def _ordonne(img, pal, carte, ecart, poids, out, y0, y1):
    """Tramage ordonné : on décale chaque pixel selon la carte de seuils, puis couleur la plus proche."""
    w = img.shape[1]
    th, tw = carte.shape
    for y in range(y0, y1):
        for x in range(w):
            d = (carte[y % th, x % tw] - 0.5) * ecart
            out[y, x] = _plus_proche(img[y, x, 0] + d, img[y, x, 1] + d, img[y, x, 2] + d,
                                     pal, poids[0], poids[1], poids[2])


@compiler
def _bruit_ordonne(img, pal, carte, ecart, poids, out, y0, y1):
    """Comme _ordonne, mais avec une carte de seuils de la taille de l'image (bruit aléatoire)."""
    w = img.shape[1]
    for y in range(y0, y1):
        for x in range(w):
            d = (carte[y, x] - 0.5) * ecart
            out[y, x] = _plus_proche(img[y, x, 0] + d, img[y, x, 1] + d, img[y, x, 2] + d,
                                     pal, poids[0], poids[1], poids[2])


@compiler
def _indices_vers_rgb(idx, pal8, out, y0, y1):
    """Remplace chaque indice de palette par sa couleur (uint8)."""
    w = idx.shape[1]
    for y in range(y0, y1):
        for x in range(w):
            k = idx[y, x]
            out[y, x, 0] = pal8[k, 0]
            out[y, x, 1] = pal8[k, 1]
            out[y, x, 2] = pal8[k, 2]


@compiler
def _remap(img, yy, xx, dehors, out, y0, y1):
    """Déplace les pixels selon une carte de coordonnées (courbure d'écran)."""
    w = yy.shape[1]
    for y in range(y0, y1):
        for x in range(w):
            if dehors[y, x]:
                out[y, x, 0] = 0
                out[y, x, 1] = 0
                out[y, x, 2] = 0
            else:
                out[y, x, 0] = img[yy[y, x], xx[y, x], 0]
                out[y, x, 1] = img[yy[y, x], xx[y, x], 1]
                out[y, x, 2] = img[yy[y, x], xx[y, x], 2]


@compiler
def _remap_canal(img, canal, yy, xx, out):
    h, w = yy.shape
    for y in range(h):
        for x in range(w):
            out[y, x, canal] = img[yy[y, x], xx[y, x], canal]


@compiler
def _flou_lignes(a, rayon):
    """Flou boîte le long des lignes, en une seule passe (somme glissante)."""
    h, w, c = a.shape
    out = np.empty_like(a)
    n = 2 * rayon + 1
    for y in range(h):
        for k in range(c):
            s = 0.0
            for i in range(-rayon, rayon + 1):
                s += a[y, min(max(i, 0), w - 1), k]
            for x in range(w):
                out[y, x, k] = s / n
                s += a[y, min(x + rayon + 1, w - 1), k] - a[y, max(x - rayon, 0), k]
    return out


@compiler
def _superposer(out, halo, force, r, g, b, y0, y1):
    """Mode « écran » : éclaire l'image avec un halo (lueur, fuite de lumière), sur place."""
    w = out.shape[1]
    teinte = (r, g, b)
    plein = halo.ndim == 3
    for y in range(y0, y1):
        for x in range(w):
            for c in range(3):
                v = (halo[y, x, c] if plein else halo[y, x, 0]) * force * teinte[c]
                v = min(max(v, 0.0), 1.0)
                out[y, x, c] = 1 - (1 - out[y, x, c]) * (1 - v)


@compiler
def _en_octets_rapide(a, out, y0, y1):
    w, c = a.shape[1], a.shape[2]
    for y in range(y0, y1):
        for x in range(w):
            for k in range(c):
                v = a[y, x, k] * 255 + 0.5
                out[y, x, k] = 0 if v < 0 else (255 if v > 255 else np.uint8(v))


@compiler
def _diffusion_erreur(img, pal, kx, ky, kw, force, zigzag, poids):
    h, w, _ = img.shape
    # Tampon avec une marge de 3 pixels autour : plus besoin de tester les bords
    # à chaque voisin, la boucle intérieure va nettement plus vite.
    m = 3
    buf = np.zeros((h + m, w + 2 * m, 3), np.float32)
    buf[:h, m:m + w] = img
    out = np.empty((h, w), np.int32)
    n = kx.shape[0]
    wr, wg, wb = poids[0], poids[1], poids[2]
    for y in range(h):
        inverse = zigzag and (y & 1) == 1
        for i in range(w):
            x = w - 1 - i if inverse else i
            bx = x + m
            r = min(max(buf[y, bx, 0], -0.5), 1.5)
            g = min(max(buf[y, bx, 1], -0.5), 1.5)
            b = min(max(buf[y, bx, 2], -0.5), 1.5)
            k = _plus_proche(r, g, b, pal, wr, wg, wb)
            out[y, x] = k
            er = (r - pal[k, 0]) * force
            eg = (g - pal[k, 1]) * force
            eb = (b - pal[k, 2]) * force
            for j in range(n):
                nx = bx - kx[j] if inverse else bx + kx[j]
                ny = y + ky[j]
                p = kw[j]
                buf[ny, nx, 0] += er * p
                buf[ny, nx, 1] += eg * p
                buf[ny, nx, 2] += eb * p
    return out


@compiler
def _tri_lignes(img, lum, seuil, inverse):
    """Tri de pixels : dans chaque ligne, les zones plus claires que le seuil sont triées."""
    h, w, _ = img.shape
    out = img.copy()
    for y in range(h):
        x = 0
        while x < w:
            if lum[y, x] >= seuil:
                debut = x
                while x < w and lum[y, x] >= seuil:
                    x += 1
                if x - debut > 1:
                    ordre = np.argsort(lum[y, debut:x])
                    n = x - debut
                    for i in range(n):
                        j = ordre[n - 1 - i] if inverse else ordre[i]
                        out[y, debut + i, 0] = img[y, debut + j, 0]
                        out[y, debut + i, 1] = img[y, debut + j, 1]
                        out[y, debut + i, 2] = img[y, debut + j, 2]
            else:
                x += 1
    return out


def _bayer(n):
    m = np.array([[0, 2], [3, 1]], dtype=np.float32)
    while m.shape[0] < n:
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
    return (m + 0.5) / m.size


def _rang_uniforme(v):
    """Transforme n'importe quelle carte en seuils uniformément répartis dans ]0,1[."""
    ordre = np.argsort(v.ravel(), kind="stable")
    rangs = np.empty(v.size, np.float32)
    rangs[ordre] = (np.arange(v.size) + 0.5) / v.size
    return rangs.reshape(v.shape)


@lru_cache(maxsize=1)
def _bruit_bleu():
    # Approximation du bruit bleu : bruit blanc filtré passe-haut puis classé.
    rng = np.random.default_rng(7)
    n = 64
    v = rng.random((n, n))
    f = np.fft.fftfreq(n)
    r = np.sqrt(f[:, None] ** 2 + f[None, :] ** 2)
    for _ in range(4):
        spectre = np.fft.fft2(v) * (1 - np.exp(-(r / 0.18) ** 2))
        v = _rang_uniforme(np.real(np.fft.ifft2(spectre)))
    return v.astype(np.float32)


@lru_cache(maxsize=32)
def _carte_seuils(algo, taille):
    if algo.startswith("Bayer"):
        return _bayer(int(algo.split()[1].split("×")[0]))
    if algo == "Bruit bleu":
        return _bruit_bleu()
    s = max(2, taille)
    y, x = np.mgrid[0:s, 0:s].astype(np.float32)
    u, v = (x + 0.5) / s, (y + 0.5) / s
    if algo == "Trame en points":
        carte = -(np.cos(2 * np.pi * u) + np.cos(2 * np.pi * v))
    elif algo == "Trame en lignes":
        carte = -np.cos(2 * np.pi * v) + 1e-3 * u
    elif algo == "Trame en croix":
        carte = np.minimum(np.abs(u - 0.5), np.abs(v - 0.5)) + 1e-3 * (u + v)
    elif algo == "Trame en vagues":
        s2 = s * 2  # motif plus large pour laisser la vague se dessiner
        y, x = np.mgrid[0:s2, 0:s2].astype(np.float32)
        u, v = (x + 0.5) / s2, (y + 0.5) / s2
        carte = -np.cos(2 * np.pi * (2 * v + 0.25 * np.sin(2 * np.pi * u))) + 1e-3 * u
    else:  # diagonale
        carte = -np.cos(2 * np.pi * (u + v)) + 1e-3 * u
    return _rang_uniforme(carte)


@compiler
def _points_ronds(flou, cell, ca, sa, fonce, clair, out, y0, y1):
    """Pour chaque pixel : est-il dans le point de sa cellule (tournée de l'angle de trame) ?"""
    h, w = flou.shape
    for y in range(y0, y1):
        for x in range(w):
            u = np.float32(x) * ca + np.float32(y) * sa
            v = -np.float32(x) * sa + np.float32(y) * ca
            cu = (np.floor(u / cell) + 0.5) * cell
            cv = (np.floor(v / cell) + 0.5) * cell
            dist = np.sqrt((u - cu) ** 2 + (v - cv) ** 2)
            cx = min(max(cu * ca - cv * sa, 0.0), w - 1.0)
            cy = min(max(cu * sa + cv * ca, 0.0), h - 1.0)
            sombre = 1 - min(max(flou[int(cy), int(cx)], 0.0), 1.0)
            rayon = cell * np.sqrt(sombre / np.pi)
            out[y, x] = fonce if dist < rayon else clair


def _demi_teinte(img, pal, taille, angle_deg):
    """Trame d'imprimerie : des points ronds dont la taille suit la luminosité."""
    h, w, _ = img.shape
    lum = img @ LUMA
    cell = float(max(2, taille))
    flou = Image.fromarray(np.clip(lum * 255, 0, 255).astype(np.uint8))
    flou = np.asarray(flou.filter(ImageFilter.BoxBlur(cell / 2)), np.float32) / 255
    a = np.deg2rad(angle_deg)
    luma_pal = pal @ LUMA
    fonce, clair = int(np.argmin(luma_pal)), int(np.argmax(luma_pal))
    out = np.empty((h, w), np.int32)
    _bandes(_points_ronds, h, np.ascontiguousarray(flou), np.float32(cell),
            np.float32(np.cos(a)), np.float32(np.sin(a)), fonce, clair, out)
    return out


def _quadrichromie(img, pal, taille):
    """Trame d'imprimerie en quatre encres (cyan, magenta, jaune, noir), chacune avec son
    angle de trame, posées sur la couleur la plus claire de la palette (le papier)."""
    h, w, _ = img.shape
    papier = pal[np.argmax(pal @ LUMA)]
    rgb = np.clip(img, 0, 1)
    k = 1 - rgb.max(axis=2)
    reste = np.maximum(1 - k, 1e-4)
    cmy = (1 - rgb - k[..., None]) / reste[..., None]
    encres = [(cmy[..., 0], 15, (0.0, 0.68, 0.94)), (cmy[..., 1], 75, (0.93, 0.0, 0.55)),
              (cmy[..., 2], 0, (1.0, 0.95, 0.0)), (k, 45, (0.14, 0.12, 0.13))]
    cell = float(max(3, taille))
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    out = np.broadcast_to(papier, (h, w, 3)).astype(np.float32).copy()
    for couverture, angle, couleur in encres:
        a = np.deg2rad(angle)
        u = (x * np.cos(a) + y * np.sin(a)) / cell
        v = (-x * np.sin(a) + y * np.cos(a)) / cell
        # 0 au centre de chaque cellule, 1 dans les coins : le point grossit avec l'encre
        seuil = 0.5 - 0.25 * (np.cos(2 * np.pi * u) + np.cos(2 * np.pi * v))
        encre = (np.clip(couverture, 0, 1) * 0.98 > seuil).astype(np.float32)
        out *= 1 - encre[..., None] * (1 - np.array(couleur, np.float32))
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


# ---------------------------------------------------------------------------
# Stylisation : peinture, mosaïque, ASCII, contours néon
# ---------------------------------------------------------------------------

@compiler
def _kuwahara(img, integ, integ2, r, out, y0, y1):
    """Filtre de Kuwahara : chaque pixel prend la moyenne du plus calme de ses quatre
    quartiers. Les bords restent nets et les aplats s'adoucissent : un rendu de peinture.
    Les sommes viennent de tables cumulées, donc le rayon ne coûte rien."""
    h, w, _ = img.shape
    for y in range(y0, y1):
        for x in range(w):
            meilleure = 1e18
            mr = mg = mb = 0.0
            for q in range(4):
                ya = y - r if q < 2 else y
                xa = x - r if q % 2 == 0 else x
                ya = max(ya, 0)
                xa = max(xa, 0)
                yb = min(ya + r + 1, h)
                xb = min(xa + r + 1, w)
                n = (yb - ya) * (xb - xa)
                sr = integ[yb, xb, 0] - integ[ya, xb, 0] - integ[yb, xa, 0] + integ[ya, xa, 0]
                sg = integ[yb, xb, 1] - integ[ya, xb, 1] - integ[yb, xa, 1] + integ[ya, xa, 1]
                sb = integ[yb, xb, 2] - integ[ya, xb, 2] - integ[yb, xa, 2] + integ[ya, xa, 2]
                sl = integ[yb, xb, 3] - integ[ya, xb, 3] - integ[yb, xa, 3] + integ[ya, xa, 3]
                s2 = integ2[yb, xb] - integ2[ya, xb] - integ2[yb, xa] + integ2[ya, xa]
                moy = sl / n
                variance = s2 / n - moy * moy
                if variance < meilleure:
                    meilleure = variance
                    mr, mg, mb = sr / n, sg / n, sb / n
            out[y, x, 0] = mr
            out[y, x, 1] = mg
            out[y, x, 2] = mb


def _peinture(img, force):
    r = 1 + int(force / 100 * 6)
    lum = img @ LUMA
    pile = np.dstack([img, lum[..., None]]).astype(np.float64)
    h, w, _ = img.shape
    integ = np.zeros((h + 1, w + 1, 4), np.float64)
    integ[1:, 1:] = pile.cumsum(0).cumsum(1)
    integ2 = np.zeros((h + 1, w + 1), np.float64)
    integ2[1:, 1:] = (lum.astype(np.float64) ** 2).cumsum(0).cumsum(1)
    out = np.empty_like(img)
    _bandes(_kuwahara, h, np.ascontiguousarray(img), integ, integ2, r, out)
    return out


def _mosaique_hex(img, taille):
    """Pixelisation en hexagones : chaque alvéole prend la couleur moyenne de ce qu'elle couvre."""
    h, w, _ = img.shape
    t = max(2.0, float(taille))
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    # Coordonnées axiales d'une grille d'hexagones « pointe en haut », puis arrondi cubique
    q = (np.sqrt(3) / 3 * x - y / 3) / t
    rr = (2 / 3 * y) / t
    cx, cz = q, rr
    cy = -cx - cz
    rx, ry, rz = np.round(cx), np.round(cy), np.round(cz)
    dx, dy, dz = np.abs(rx - cx), np.abs(ry - cy), np.abs(rz - cz)
    a = (dx > dy) & (dx > dz)
    b = ~a & (dy > dz)
    rx = np.where(a, -ry - rz, rx)
    rz = np.where(~a & ~b, -rx - ry, rz)
    ids = (rx.astype(np.int64) + 100000) * 200003 + (rz.astype(np.int64) + 100000)
    _, inverse = np.unique(ids.ravel(), return_inverse=True)
    n = inverse.max() + 1
    plat = img.reshape(-1, 3)
    compte = np.bincount(inverse, minlength=n).astype(np.float32)
    moy = np.stack([np.bincount(inverse, plat[:, c], n) for c in range(3)], 1) / compte[:, None]
    return moy[inverse].reshape(h, w, 3).astype(np.float32)


_RAMPE_ASCII = " .,:;-=+*x%#@"


def _police_pixel():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "polices", "Silkscreen-Regular.ttf")


@lru_cache(maxsize=8)
def _atlas_ascii(cell):
    """Les caractères de la rampe, dessinés une fois pour toutes en noir et blanc net."""
    from PIL import ImageDraw, ImageFont
    try:
        police = ImageFont.truetype(_police_pixel(), max(6, int(cell * 0.95)))
    except Exception:
        police = ImageFont.load_default()
    atlas = np.zeros((len(_RAMPE_ASCII), cell, cell), np.float32)
    for i, ch in enumerate(_RAMPE_ASCII):
        im = Image.new("L", (cell, cell), 0)
        d = ImageDraw.Draw(im)
        l, t, r, b = d.textbbox((0, 0), ch, font=police)
        d.text(((cell - (r - l)) / 2 - l, (cell - (b - t)) / 2 - t), ch, font=police, fill=255)
        atlas[i] = (np.asarray(im) > 110).astype(np.float32)
    return atlas


def _ascii(out, r, pal, facteur):
    """Remplace l'image par des caractères : plus la case est claire, plus le caractère est dense."""
    h, w, _ = out.shape
    cell = max(4, int(round(r["ascii"] * facteur)))
    hc, wc = h // cell, w // cell
    if hc < 1 or wc < 1:
        return out
    cases = out[:hc * cell, :wc * cell].reshape(hc, cell, wc, cell, 3).mean(axis=(1, 3))
    lum = cases @ LUMA
    lo, hi = np.percentile(lum, 2), np.percentile(lum, 98)
    niveau = np.clip((lum - lo) / max(hi - lo, 1e-3), 0, 1)
    idx = np.minimum((niveau * len(_RAMPE_ASCII)).astype(np.int32), len(_RAMPE_ASCII) - 1)
    glyphes = _atlas_ascii(cell)[idx]                       # hc × wc × cell × cell
    masque = glyphes.transpose(0, 2, 1, 3).reshape(hc * cell, wc * cell)
    fond = pal[np.argmin(pal @ LUMA)]
    if r["ascii_couleur"]:
        # Chaque caractère prend la couleur de la palette la plus proche de sa case,
        # en évitant le fond (sinon le caractère serait invisible)
        autres = pal[np.argsort(pal @ LUMA)[1:]] if len(pal) > 1 else pal
        d = ((cases.reshape(-1, 1, 3) - autres[None]) ** 2).sum(axis=2)
        couleurs = autres[np.argmin(d, axis=1)].reshape(hc, wc, 3)
        encre = np.repeat(np.repeat(couleurs, cell, 0), cell, 1)
    else:
        encre = np.broadcast_to(pal[np.argmax(pal @ LUMA)], (hc * cell, wc * cell, 3))
    res = np.broadcast_to(fond, (h, w, 3)).astype(np.float32).copy()
    zone = res[:hc * cell, :wc * cell]
    zone += (encre - fond) * masque[..., None]
    return res


def _flou_rapide(a, rayon):
    """Flou gaussien d'une image flottante (passage par Pillow en quart de résolution)."""
    h, w = a.shape[:2]
    petite = Image.fromarray(_en_octets(a)).resize((max(1, w // 4), max(1, h // 4)),
                                                   Image.Resampling.BOX)
    petite = petite.filter(ImageFilter.GaussianBlur(max(0.5, rayon / 4)))
    return np.asarray(petite.resize((w, h), Image.Resampling.BILINEAR), np.float32) / 255


def _contours_neon(out, force):
    """Les contours s'allument comme des tubes de néon, le reste s'éteint."""
    k = force / 100
    lum = out @ LUMA
    gx = np.zeros_like(lum)
    gy = np.zeros_like(lum)
    gx[:, 1:-1] = lum[:, 2:] - lum[:, :-2]
    gy[1:-1] = lum[2:] - lum[:-2]
    bords = np.clip((np.hypot(gx, gy) - 0.05) * 5, 0, 1)[..., None]
    teinte = out / np.maximum(out.max(axis=2, keepdims=True), 0.2)  # couleur pure, pleine lumière
    neon = bords * teinte
    halo = _flou_rapide(neon, max(2, min(out.shape[:2]) / 90))
    return out * (1 - 0.8 * k) + (neon * 1.3 + halo * 1.6) * k


# ---------------------------------------------------------------------------
# Effets supplémentaires (glitch, optique, écran)
# ---------------------------------------------------------------------------

def _echos(out, force):
    """Des copies fantômes de l'image, décalées et teintées, comme une image qui traîne."""
    k = force / 100
    h, w, _ = out.shape
    res = out.copy()
    teintes = (np.array([1.0, 0.3, 0.6], np.float32), np.array([0.3, 0.8, 1.0], np.float32),
               np.array([1.0, 0.8, 0.3], np.float32))
    for i, teinte in enumerate(teintes):
        dx = int(round(w * 0.025 * k * (i + 1)))
        if dx == 0:
            continue
        fantome = np.roll(out, dx, axis=1) * teinte * (0.8 * k / (i + 1))
        res = 1 - (1 - res) * (1 - np.clip(fantome, 0, 1))
    return res


def _dispersion(out, force, rng):
    """Désintégration : des pixels se détachent et s'envolent vers la droite."""
    k = force / 100
    h, w, _ = out.shape
    rampe = (np.arange(w, dtype=np.float32) / max(1, w - 1)) ** 1.5
    choisis = rng.random((h, w), np.float32) < rampe[None, :] * k * 0.6
    ys, xs = np.nonzero(choisis)
    if not len(ys):
        return out
    res = out.copy()
    res[ys, xs] *= 0.15
    dx = (rng.random(len(xs)) * w * 0.18 * k).astype(np.int64)
    dy = rng.normal(0, h * 0.01 * k + 0.5, len(ys)).astype(np.int64)
    res[np.clip(ys + dy, 0, h - 1), np.clip(xs + dx, 0, w - 1)] = out[ys, xs]
    return res


def _flou_mouvement(out, force, angle_deg):
    k = force / 100
    h, w, _ = out.shape
    longueur = max(2, int(min(h, w) * 0.08 * k))
    n = min(24, longueur)
    a = np.deg2rad(angle_deg)
    marge = longueur
    grand = np.pad(out, ((marge, marge), (marge, marge), (0, 0)), mode="edge")
    acc = np.zeros_like(out)
    for i in range(n):
        d = (i / max(1, n - 1) - 0.5) * longueur
        ox, oy = int(round(np.cos(a) * d)), int(round(np.sin(a) * d))
        acc += grand[marge + oy:marge + oy + h, marge + ox:marge + ox + w]
    return acc / n


def _flou_zoom(out, force):
    """Flou radial : l'image file vers le centre, comme un zoom pendant la pose."""
    k = force / 100
    h, w, _ = out.shape
    src = Image.fromarray(_en_octets(out))
    acc = out.copy()
    n = 10
    for i in range(1, n):
        s = 1 + 0.25 * k * i / n
        cw, ch = w / s, h / s
        x0, y0 = (w - cw) / 2, (h - ch) / 2
        couche = src.resize((w, h), Image.Resampling.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
        acc += np.asarray(couche, np.float32) / 255
    return acc / n


def _entrelacement(out, force, frame):
    k = force / 100
    h, w, _ = out.shape
    res = out.copy()
    dx = max(1, int(w * 0.012 * k)) * (1 if frame % 2 == 0 else -1)
    res[1::2] = np.roll(out[1::2], dx, axis=1) * (1 - 0.35 * k)
    return res


def _pellicule(out, force, rng):
    """Une vieille pellicule : poussières, rayures verticales, et la lumière qui papillote."""
    k = force / 100
    h, w, _ = out.shape
    res = out * (1 + (rng.random() - 0.5) * 0.16 * k)
    for _ in range(int(k * 40)):
        y, x = int(rng.integers(0, h)), int(rng.integers(0, w))
        rayon = int(rng.integers(1, max(2, int(min(h, w) * 0.004) + 2)))
        valeur = 0.05 if rng.random() < 0.7 else 0.95
        res[max(0, y - rayon):y + rayon, max(0, x - rayon):x + rayon] = valeur
    for _ in range(int(1 + k * 3)):
        x = int(rng.integers(0, w))
        largeur = max(1, w // 700)
        y0 = int(rng.integers(0, h // 2))
        y1 = int(rng.integers(h // 2, h))
        res[y0:y1, x:x + largeur] = np.clip(res[y0:y1, x:x + largeur] + 0.35 * k, 0, 1)
    return res


# ---------------------------------------------------------------------------
# Réglages par défaut
# ---------------------------------------------------------------------------

REGLAGES_DEFAUT = {
    # Tramage
    "algorithme": "Floyd-Steinberg",
    "taille_pixel": 2,
    "force": 100,          # %
    "taille_motif": 6,
    "angle": 45,
    "zigzag": True,
    "bruit_avant": 0,
    # Couleurs
    "palette": PALETTES["Noir & blanc"],
    "perceptuel": True,
    "lineaire": False,     # trame en lumière linéaire : demi-tons plus fidèles
    "carte_degrade": False,  # répartit la luminosité sur toute la palette
    # Retouche
    "luminosite": 0,
    "contraste": 0,
    "gamma": 100,
    "saturation": 100,
    "teinte": 0,           # degrés
    "temperature": 0,
    "flou": 0,
    "nettete": 0,
    "encrage": 0,          # contours façon BD
    "inverser": False,
    "noir": 0,             # niveaux : point noir
    "blanc": 0,            # niveaux : point blanc
    "ombres": 0,
    "hautes_lumieres": 0,
    "vibrance": 0,
    "clarte": 0,           # contraste local
    "debruitage": 0,
    # Stylisation
    "peinture": 0,         # filtre de Kuwahara
    "mosaique_hex": 0,     # taille des alvéoles (0 = désactivé)
    "ascii": 0,            # taille des caractères (0 = désactivé)
    "ascii_couleur": True,
    "contours_neon": 0,
    # Déformations
    "miroir": "Aucun",
    "ondulation": 0,
    "frequence_onde": 6,
    "tri_pixels": 0,
    "tri_direction": "Horizontal",
    "tri_inverse": False,
    # Glitch
    "glitch": 0,           # tranches décalées
    "blocs": 0,            # blocs corrompus
    "etirement": 0,        # lignes étirées
    "echos": 0,
    "dispersion": 0,
    "graine": 1,
    "glitch_anime": True,
    # Optique
    "aberration": 0,       # aberration chromatique radiale
    "decalage_rvb": 0,
    "angle_rvb": 0,
    "bavure": 0,           # bavure des couleurs façon VHS
    "lueur": 0,
    "fuite_lumiere": 0,
    "flou_mouvement": 0,
    "angle_flou": 0,
    "flou_zoom": 0,
    # Écran & texture
    "jpeg": 0,
    "posterisation": 0,
    "bande_vhs": 0,
    "scanlines": 0,
    "grille": 0,
    "courbure": 0,
    "vignette": 0,
    "grain": 0,
    "entrelacement": 0,
    "pellicule": 0,
    # Export
    "echelle_export": 1,
}

# ---------------------------------------------------------------------------
# Étapes du pipeline
# ---------------------------------------------------------------------------


def _retouche(img, r, rng):
    if r["noir"] or r["blanc"]:
        n = r["noir"] / 200
        b = 1 - r["blanc"] / 200
        img -= n
        img /= max(b - n, 0.02)
    if r["ombres"] or r["hautes_lumieres"]:
        lum = np.clip(img @ LUMA, 0, 1)[..., None]
        img += (r["ombres"] / 100 * 0.4) * (1 - lum) ** 2
        img += (r["hautes_lumieres"] / 100 * 0.4) * lum ** 2
    if r["clarte"]:
        lum = np.clip(img @ LUMA, 0, 1)
        h, w = lum.shape
        flou = Image.fromarray((lum * 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(max(2, min(h, w) / 40)))
        detail = lum - np.asarray(flou, np.float32) / 255
        img += (detail * (r["clarte"] / 100 * 1.5))[..., None]
    if r["vibrance"]:
        # Pousse surtout les couleurs ternes, sans brûler celles qui sont déjà vives
        sat = img.max(axis=2, keepdims=True) - img.min(axis=2, keepdims=True)
        lum = (img @ LUMA)[..., None]
        f = 1 + (r["vibrance"] / 100) * (1 - np.clip(sat, 0, 1)) * 1.5
        img[:] = lum + (img - lum) * f
    if r["luminosite"]:
        img += r["luminosite"] / 200
    c = r["contraste"]
    if c:
        f = 1 + c / 100 if c < 0 else 1 + c / 50
        img -= 0.5
        img *= f
        img += 0.5
    if r["temperature"]:
        t = r["temperature"] / 100 * 0.12
        img[..., 0] += t
        img[..., 2] -= t
    if r["teinte"]:
        # Rotation de la teinte dans l'espace YIQ (rapide et sans conversion HSV)
        a = np.deg2rad(r["teinte"])
        vers = np.array([[0.299, 0.587, 0.114], [0.596, -0.274, -0.322],
                         [0.211, -0.523, 0.312]], np.float32)
        rot = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]],
                       np.float32)
        m = np.linalg.inv(vers) @ rot @ vers
        img[:] = img @ m.T.astype(np.float32)
    if r["saturation"] != 100:
        lum = (img @ LUMA)[..., None]
        img[:] = lum + (img - lum) * (r["saturation"] / 100)
    np.clip(img, 0, 1, out=img)
    if r["gamma"] != 100:
        np.power(img, 100 / r["gamma"], out=img)
    if r["encrage"]:
        lum = img @ LUMA
        gx = np.zeros_like(lum)
        gy = np.zeros_like(lum)
        gx[:, 1:-1] = lum[:, 2:] - lum[:, :-2]
        gy[1:-1] = lum[2:] - lum[:-2]
        bords = np.clip(np.hypot(gx, gy) * 4, 0, 1) * (r["encrage"] / 100)
        img *= (1 - bords)[..., None]
    if r["inverser"]:
        img[:] = 1 - img
    if r["bruit_avant"]:
        img += (rng.random(img.shape[:2], np.float32)[..., None] - 0.5) * (r["bruit_avant"] / 100)
    return img


def _deformations(img, r, frame):
    h, w, _ = img.shape
    m = r["miroir"]
    if m == "Gauche → droite" or m == "Kaléidoscope":
        img[:, w - w // 2:] = img[:, :w // 2][:, ::-1]
    elif m == "Droite → gauche":
        img[:, :w // 2] = img[:, w - w // 2:][:, ::-1]
    if m == "Haut → bas" or m == "Kaléidoscope":
        img[h - h // 2:] = img[:h // 2][::-1]

    if r["ondulation"]:
        amp = r["ondulation"] / 100 * w * 0.06
        periode = h / max(1, r["frequence_onde"])
        phase = frame * 0.2 if r["glitch_anime"] else 0
        dx = (amp * np.sin(2 * np.pi * np.arange(h) / periode + phase)).astype(np.int32)
        cols = np.clip(np.arange(w)[None, :] - dx[:, None], 0, w - 1)
        img = np.take_along_axis(img, cols[..., None].repeat(3, axis=2), axis=1)

    if r["tri_pixels"]:
        vertical = r["tri_direction"] == "Vertical"
        src = np.ascontiguousarray(img.transpose(1, 0, 2) if vertical else img)
        lum = np.ascontiguousarray(src @ LUMA)
        seuil = np.float32(1 - r["tri_pixels"] / 100)
        src = _tri_lignes(src, lum, seuil, bool(r["tri_inverse"]))
        img = np.ascontiguousarray(src.transpose(1, 0, 2) if vertical else src)
    return img


def _carte_degrade(img, pal):
    """Remplace chaque pixel par la couleur du dégradé de la palette correspondant à sa luminosité."""
    ordre = np.argsort(pal @ LUMA)
    rampe = pal[ordre]
    t = np.clip(img @ LUMA, 0, 1) * (len(rampe) - 1)
    i = np.minimum(t.astype(np.int32), len(rampe) - 2)
    f = (t - i)[..., None]
    return rampe[i] * (1 - f) + rampe[i + 1] * f


def _tramer(img, r, rng):
    pal = np.array([hex_vers_rgb(c) for c in r["palette"]], np.float32) / 255
    if len(pal) < 2:
        pal = np.array([[0, 0, 0], [1, 1, 1]], np.float32)
    if r["carte_degrade"]:
        img = np.ascontiguousarray(_carte_degrade(img, pal), np.float32)
    poids = LUMA * 3 if r["perceptuel"] else np.ones(3, np.float32)
    algo = r["algorithme"]
    force = r["force"] / 100
    h, w, _ = img.shape
    pal8 = (pal * 255 + 0.5).astype(np.uint8)

    # En lumière linéaire, la moyenne des points tramés correspond vraiment à la
    # luminosité d'origine (l'œil voit en gamma, l'écran mélange en linéaire).
    pal_c = pal
    if r["lineaire"] and algo != "Demi-teinte (points ronds)":
        img = np.power(np.clip(img, 0, 1), np.float32(2.2), dtype=np.float32)
        pal_c = np.power(pal, np.float32(2.2), dtype=np.float32)

    if algo == "Quadrichromie (CMJN)":
        return _quadrichromie(img, pal, r["taille_motif"])
    if algo in NOYAUX:
        noyau, div = NOYAUX[algo]
        k = np.array(noyau, np.int32)
        idx = _diffusion_erreur(img, pal_c, k[:, 0].copy(), k[:, 1].copy(),
                                (k[:, 2] / div).astype(np.float32), np.float32(force),
                                bool(r["zigzag"]), poids)
    elif algo == "Demi-teinte (points ronds)":
        idx = _demi_teinte(img, pal, r["taille_motif"], r["angle"])
    else:
        idx = np.empty((h, w), np.int32)
        if algo == "Aucun (seuil)":
            _bandes(_carte_plus_proche, h, img, pal_c, poids, idx)
        else:
            # L'écart entre deux couleurs voisines diminue quand la palette grandit
            ecart = np.float32(force * 1.26 / len(pal) ** (1 / 3))
            if algo == "Bruit aléatoire":
                carte = rng.random((h, w), np.float32)
                _bandes(_bruit_ordonne, h, img, pal_c, carte, ecart, poids, idx)
            else:
                carte = _carte_seuils(algo, int(r["taille_motif"]))
                _bandes(_ordonne, h, img, pal_c, carte, ecart, poids, idx)

    out = np.empty((h, w, 3), np.uint8)
    _bandes(_indices_vers_rgb, h, idx, pal8, out)
    return out


@lru_cache(maxsize=8)
def _carte_radiale(h, w, k):
    """Coordonnées source pour une déformation radiale (aberration, courbure)."""
    y = np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
    f = 1 + k * (x * x + y * y)
    sx = (x * f + 1) / 2 * (w - 1)
    sy = (y * f + 1) / 2 * (h - 1)
    dehors = (sx < 0) | (sx > w - 1) | (sy < 0) | (sy > h - 1)
    return (np.clip(sy, 0, h - 1).astype(np.int32), np.clip(sx, 0, w - 1).astype(np.int32),
            dehors)


@lru_cache(maxsize=4)
def _carte_vignette(h, w):
    y = np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
    return np.clip((x * x + y * y) / 2, 0, 1)


def _agrandir(a, w, h):
    """Agrandit une petite carte lisse (float) à la taille voulue."""
    return np.asarray(Image.fromarray(a.astype(np.float32), "F")
                      .resize((w, h), Image.Resampling.BILINEAR))


def _en_octets(a):
    a = np.ascontiguousarray(a, np.float32)
    out = np.empty(a.shape, np.uint8)
    _bandes(_en_octets_rapide, a.shape[0], a, out)
    return out


def _glitch(out, r, rng, frame):
    h, w, _ = out.shape
    if r["glitch"]:
        g = r["glitch"] / 100
        for _ in range(int(1 + g * 14)):
            y0 = int(rng.integers(0, h))
            hh = int(rng.integers(2, max(3, int(h * 0.08 * g) + 3)))
            dx = int(rng.normal(0, w * 0.06 * g))
            out[y0:y0 + hh] = np.roll(out[y0:y0 + hh], dx, axis=1)
            if rng.random() < g * 0.5:  # bande aux canaux inversés
                out[y0:y0 + hh] = out[y0:y0 + hh][..., ::-1]

    if r["blocs"]:
        b = r["blocs"] / 100
        for _ in range(int(2 + b * 30)):
            bw = int(rng.integers(max(2, w // 50), max(3, int(w * 0.25 * b) + 4)))
            bh = int(rng.integers(max(2, h // 80), max(3, int(h * 0.1 * b) + 4)))
            x0, y0 = int(rng.integers(0, max(1, w - bw))), int(rng.integers(0, max(1, h - bh)))
            bloc = out[y0:y0 + bh, x0:x0 + bw]
            choix = rng.random()
            if choix < 0.35:  # bloc copié d'ailleurs
                sx = int(rng.integers(0, max(1, w - bw)))
                sy = int(rng.integers(0, max(1, h - bh)))
                bloc[:] = out[sy:sy + bh, sx:sx + bw]
            elif choix < 0.6:  # canaux mélangés
                bloc[:] = bloc[..., rng.permutation(3)]
            elif choix < 0.8:  # première colonne étalée
                bloc[:] = bloc[:, :1]
            else:  # couleur saturée
                bloc[:] = np.clip(bloc * np.array(rng.choice([[1.6, 0.3, 0.3], [0.3, 1.6, 1.2],
                                                              [1.4, 0.2, 1.6]]), np.float32), 0, 1)

    if r["echos"]:
        out = _echos(out, r["echos"])
    if r["dispersion"]:
        out = _dispersion(out, r["dispersion"], rng)
    if r["etirement"]:
        e = r["etirement"] / 100
        for _ in range(int(1 + e * 6)):
            y0 = int(rng.integers(0, h))
            hh = int(rng.integers(4, max(5, int(h * 0.15 * e) + 5)))
            out[y0:y0 + hh] = out[y0:y0 + 1]
    return out


def _optique(out, r, rng):
    h, w, _ = out.shape
    if r["flou_mouvement"]:
        out = _flou_mouvement(out, r["flou_mouvement"], r["angle_flou"])
    if r["flou_zoom"]:
        out = _flou_zoom(out, r["flou_zoom"])
    if r["aberration"]:
        k = r["aberration"] / 100 * 0.03
        yr, xr, _ = _carte_radiale(h, w, round(-k, 5))
        yb, xb, _ = _carte_radiale(h, w, round(k, 5))
        src = out.copy()
        _remap_canal(src, 0, yr, xr, out)
        _remap_canal(src, 2, yb, xb, out)

    if r["decalage_rvb"]:
        a = np.deg2rad(r["angle_rvb"])
        d = r["decalage_rvb"]
        dx, dy = int(round(np.cos(a) * d)), int(round(np.sin(a) * d))
        out[..., 0] = np.roll(out[..., 0], (dy, dx), axis=(0, 1))
        out[..., 2] = np.roll(out[..., 2], (-dy, -dx), axis=(0, 1))

    if r["bavure"]:
        # Comme une vieille cassette : la couleur bave vers la droite, la luminosité reste nette
        lum = (out @ LUMA)[..., None]
        chroma = out - lum
        rayon = int(1 + r["bavure"] / 100 * w * 0.012)
        chroma = np.roll(_flou_lignes(np.ascontiguousarray(chroma), rayon), rayon // 2, axis=1)
        out = lum + chroma * (1 + r["bavure"] / 200)

    if r["lueur"]:
        # Le halo est flou de toute façon : on le calcule en quart de résolution
        petite = Image.fromarray(_en_octets(out)).resize((max(1, w // 4), max(1, h // 4)),
                                                          Image.Resampling.BOX)
        petite = petite.filter(ImageFilter.GaussianBlur(max(1, min(h, w) / 240)))
        b = np.asarray(petite.resize((w, h), Image.Resampling.BILINEAR))
        out = np.ascontiguousarray(out)
        _bandes(_superposer, h, out, b, np.float32(r["lueur"] / 100 * 1.5 / 255),
                1.0, 1.0, 1.0)

    if r["fuite_lumiere"]:
        cx, cy = rng.uniform(-0.2, 1.2), rng.uniform(-0.2, 1.2)
        couleur = np.array(rng.choice([[1.0, 0.45, 0.2], [1.0, 0.25, 0.45], [1.0, 0.75, 0.3]]),
                           np.float32)
        ph, pw = max(2, h // 8), max(2, w // 8)
        y = np.linspace(0, 1, ph, dtype=np.float32)[:, None]
        x = np.linspace(0, 1, pw, dtype=np.float32)[None, :]
        masque = _agrandir(np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / 0.12), w, h)
        out = np.ascontiguousarray(out)
        _bandes(_superposer, h, out, np.ascontiguousarray(masque[..., None]),
                np.float32(r["fuite_lumiere"] / 100), *[float(c) for c in couleur])
    return out


def _ecran(out, r, rng, frame, taille_pixel):
    h, w, _ = out.shape
    if r["jpeg"]:
        qualite = max(1, int(60 - r["jpeg"] * 0.59))
        tampon = io.BytesIO()
        Image.fromarray(_en_octets(out)).save(
            tampon, "JPEG", quality=qualite, subsampling=2)
        out = np.asarray(Image.open(tampon), np.float32) / 255

    if r["posterisation"]:
        niveaux = max(2, int(round(32 - r["posterisation"] / 100 * 30)))
        out = np.round(np.clip(out, 0, 1) * (niveaux - 1)) / (niveaux - 1)

    if r["bande_vhs"]:
        v = r["bande_vhs"] / 100
        hb = max(4, int(h * (0.03 + 0.08 * v)))
        y0 = int((frame * h * 0.013 + rng.integers(0, h)) % h)
        lignes = np.arange(y0, min(h, y0 + hb))
        if len(lignes):
            for y in lignes:
                out[y] = np.roll(out[y], int(rng.normal(0, w * 0.01 * v)), axis=0)
            out[lignes] += rng.normal(0, 0.25 * v, (len(lignes), w, 1)).astype(np.float32)
            out[lignes] *= 1 + 0.25 * v
        # quelques parasites blancs
        n = int(v * 40)
        ys, xs = rng.integers(0, h, n), rng.integers(0, w, n)
        for y, x in zip(ys, xs):
            out[y, x:x + int(rng.integers(3, 20))] = 1

    if r["scanlines"]:
        periode = max(2, taille_pixel)
        lignes = (np.arange(h) % periode) == periode - 1
        out[lignes] *= 1 - r["scanlines"] / 100 * 0.85

    if r["grille"]:
        m = 1 - r["grille"] / 100 * 0.65
        motif = np.array([[1, m, m], [m, 1, m], [m, m, 1]], np.float32)
        out *= motif[np.arange(w) % 3][None, :, :]

    if r["courbure"]:
        yy, xx, dehors = _carte_radiale(h, w, round(r["courbure"] / 100 * 0.3, 4))
        src = np.ascontiguousarray(out)
        out = np.empty_like(src)
        _bandes(_remap, h, src, yy, xx, dehors, out)

    if r["vignette"]:
        out *= (1 - (r["vignette"] / 100 * 0.85) * _carte_vignette(h, w))[..., None]

    if r["entrelacement"]:
        out = _entrelacement(out, r["entrelacement"], frame)
    if r["pellicule"]:
        out = _pellicule(out, r["pellicule"], rng)
    if r["grain"]:
        bruit = rng.standard_normal((h, w), dtype=np.float32)
        bruit *= r["grain"] / 100 * 0.15
        out += bruit[..., None]
    return out


STYLE_APRES = ("ascii",)
GLITCH = ("glitch", "blocs", "etirement", "echos", "dispersion")
OPTIQUE = ("aberration", "decalage_rvb", "bavure", "lueur", "fuite_lumiere", "flou_mouvement",
           "flou_zoom")
ECRAN = ("jpeg", "posterisation", "bande_vhs", "scanlines", "grille", "courbure",
         "vignette", "grain", "entrelacement", "pellicule")


def traiter(src, reglages, frame=0, avec_echelle=False, parallele=True):
    """Applique tout le pipeline à une image RVB uint8 (H×W×3).

    parallele=False : un seul cœur (quand l'appelant traite déjà plusieurs images à la fois).
    """
    _local.parallele = parallele
    r = {**REGLAGES_DEFAUT, **reglages}
    rng = np.random.default_rng(frame)  # même frame => même grain
    # Le glitch suit sa propre graine : figé, ou différent à chaque image
    graine = int(r["graine"]) * 100003 + (frame if r["glitch_anime"] else 0)
    rng_glitch = np.random.default_rng(graine)

    h, w, _ = src.shape
    p = max(1, int(r["taille_pixel"]))
    pw, ph = max(1, w // p), max(1, h // p)

    petite = Image.fromarray(src)
    if p > 1:
        petite = petite.resize((pw, ph), Image.Resampling.BOX)
    if r["debruitage"]:
        petite = petite.filter(ImageFilter.MedianFilter(3 if r["debruitage"] < 50 else 5))
    if r["flou"]:
        petite = petite.filter(ImageFilter.GaussianBlur(r["flou"] / 100 * 6))
    if r["nettete"]:
        petite = petite.filter(ImageFilter.UnsharpMask(radius=1.5, percent=int(r["nettete"]),
                                                       threshold=0))
    img = np.array(petite, np.float32) / 255
    img = _retouche(img, r, rng)
    if r["peinture"]:
        img = _peinture(np.clip(img, 0, 1).astype(np.float32), r["peinture"])
    if r["mosaique_hex"]:
        img = _mosaique_hex(img, r["mosaique_hex"])
    if r["contours_neon"]:
        img = _contours_neon(np.clip(img, 0, 1).astype(np.float32), r["contours_neon"])
    img = _deformations(np.ascontiguousarray(img), r, frame)
    continu = img  # gardé pour l'ASCII, qui préfère les tons continus aux points tramés
    tramee = _tramer(np.ascontiguousarray(img, np.float32), r, rng)

    # Retour à la taille d'origine en gardant des pixels bien nets
    echelle = p * (int(r["echelle_export"]) if avec_echelle else 1)
    if echelle > 1:
        th, tw, _ = tramee.shape
        tramee = np.asarray(Image.fromarray(tramee).resize((tw * echelle, th * echelle),
                                                           Image.Resampling.NEAREST))

    if not any(r[k] for k in STYLE_APRES + GLITCH + OPTIQUE + ECRAN):
        return tramee
    out = tramee.astype(np.float32) / 255
    if r["ascii"]:
        pal = np.array([hex_vers_rgb(c) for c in r["palette"]], np.float32) / 255
        th, tw = out.shape[:2]
        grand = Image.fromarray(_en_octets(np.clip(continu, 0, 1))).resize(
            (tw, th), Image.Resampling.NEAREST)
        out = _ascii(np.asarray(grand, np.float32) / 255, r, pal, echelle / p if p else 1)
    out = _glitch(out, r, rng_glitch, frame)
    out = _optique(out, r, rng_glitch)
    out = _ecran(out, r, rng, frame, echelle)
    return _en_octets(out)


def prechauffer():
    """Compile les fonctions Numba une première fois (quelques secondes au 1er lancement)."""
    img = (np.random.default_rng(0).random((16, 16, 3)) * 255).astype(np.uint8)
    for algo in ("Floyd-Steinberg", "Bayer 4×4", "Aucun (seuil)", "Bruit aléatoire",
                 "Demi-teinte (points ronds)"):
        traiter(img, {"algorithme": algo, "taille_pixel": 1, "tri_pixels": 50,
                      "aberration": 20, "courbure": 20, "bavure": 20, "lueur": 20,
                      "fuite_lumiere": 20, "peinture": 30})
