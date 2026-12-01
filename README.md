<p align="center">
  <img src="icone.png" width="128" alt="Crunch Crab">
</p>

<h1 align="center">Crunch Crab</h1>

<p align="center">
  Tramage, glitch et effets rétro pour tes images, GIF et vidéos, avec calques et masques.<br>
  Gratuit, open source, sur macOS, Windows et Linux.
</p>
<p align="center">
  <p align="center">><bold>Projet d'expérimentation étudiant, réalisé en partie avec l'aide de Claude Code.</bold></p>
</p>

<p align="center">
  <a href="https://github.com/saturnes00/CrunshCrab/releases/latest"><img src="https://img.shields.io/github/v/release/saturnes00/CrunshCrab?label=version&color=ff5b3a" alt="Version"></a>
  <a href="https://github.com/saturnes00/CrunshCrab/actions/workflows/construire.yml"><img src="https://github.com/saturnes00/CrunshCrab/actions/workflows/construire.yml/badge.svg" alt="Construction"></a>
  <img src="https://img.shields.io/badge/macOS%20·%20Windows%20·%20Linux-0b0b0d" alt="Systèmes">
</p>

<p align="center">
  <img src="docs/demo.gif" width="480" alt="Un chat passé dans plusieurs styles">
</p>

---

## Télécharger

| Système | Fichier | |
|---|---|---|
| **macOS** (Apple Silicon) | [CrunchCrab-macOS.zip](https://github.com/saturnes00/CrunshCrab/releases/latest/download/CrunchCrab-macOS.zip) | Dézippe, puis glisse l'app dans *Applications* |
| **Windows** 10 / 11 | [CrunchCrab-Windows.zip](https://github.com/saturnes00/CrunshCrab/releases/latest/download/CrunchCrab-Windows.zip) | Dézippe, puis lance `CrunchCrab.exe` |
| **Linux** (x86-64) | [CrunchCrab-Linux.tar.gz](https://github.com/saturnes00/CrunshCrab/releases/latest/download/CrunchCrab-Linux.tar.gz) | Décompresse, puis lance `./CrunchCrab` |

Rien d'autre à installer : Python, l'interface et ffmpeg sont inclus.

<details>
<summary><b>Premier lancement : « l'app ne s'ouvre pas » ?</b></summary>

L'app n'est pas signée par Apple ni par Microsoft (c'est payant), donc le système se méfie au premier lancement. C'est normal.

- **macOS** : ouvre l'app une fois, puis va dans *Réglages Système → Confidentialité et sécurité* et clique sur **Ouvrir quand même**. Autre solution, dans le Terminal :
  ```bash
  xattr -dr com.apple.quarantine "/Applications/Crunch Crab.app"
  ```
- **Windows** : si SmartScreen affiche « Windows a protégé votre ordinateur », clique sur **Informations complémentaires → Exécuter quand même**.
- **Linux** : lance `./installer.sh` dans le dossier pour ajouter Crunch Crab au menu des applications. Sur une installation minimale, il peut manquer `libxcb-cursor0` (`sudo apt install libxcb-cursor0`).

Le tout premier lancement prend quelques secondes de plus : le moteur se compile pour ta machine, puis c'est gardé en cache.
</details>

## Aperçu

<p align="center">
  <img src="docs/capture.png" alt="L'interface de Crunch Crab : deux calques, un fond en quadrichromie et le visage du chat en néon">
</p>

<p align="center">
  <img src="docs/styles.png" alt="Neuf des styles prêts à l'emploi">
</p>

<p align="center">
  <img src="docs/styles-2.png" alt="Neuf des nouveaux styles de la version 1.2.1 : ASCII, néon, quadrichromie, peinture…">
</p>

## Travailler dans le détail

Depuis la version 1.2.1, Crunch Crab n'applique plus forcément un seul look à toute l'image : tu empiles des **calques**, et chacun a un **masque** qui dit où il s'applique.

<p align="center">
  <img src="docs/calques.png" alt="L'original, le masque peint autour du visage, et le résultat : un fond Game Boy avec le visage en néon">
</p>

- **Calques** : chacun a son propre look complet, une opacité et un mode de fusion (Produit, Écran, Incrustation, Lumière douce, Couleur, Luminosité…). Un calque peut partir de l'image d'origine ou du résultat des calques du dessous, pour enchaîner les effets.
- **Outils de masque**, au-dessus de l'image : pinceau et gomme (taille, dureté), rectangle, ellipse, dégradé, baguette magique (par couleur, avec tolérance). ⌥ Alt inverse l'outil, Maj fait des carrés et des cercles. Le masque peut être adouci, inversé, vidé, et s'affiche en rose sur l'image (M).
- **Précision** : zoom jusqu'à 32×, grille de pixels à partir de 8×, position et couleur du pixel sous la souris.
- **Image** : recadrage, rotations, miroirs. Les masques suivent.
- **Projets `.crunch`** : tout ton travail (calques, masques, recadrage) dans un seul fichier, qui contient aussi l'image.
- **Par lots** : *Fichier → Appliquer à tout un dossier* traite des dizaines d'images d'un coup.
- Tout s'annule (⌘Z), même un coup de pinceau ou un recadrage.

## Ce qu'elle sait faire

- **26 méthodes de tramage** : Floyd-Steinberg, Atkinson, Shiau-Fan, Jarvis, Stucki, Bayer, bruit bleu, trames en points, lignes, croix, vagues, demi-teinte façon journal, **quadrichromie CMJN** (quatre encres, chacune avec son angle, comme une vraie imprimerie)…
- **25 palettes** (Game Boy, PICO-8, Commodore 64, ZX Spectrum, Macintosh II, CGA, néon, risographie, thermique, cyanotype…) + niveaux de gris, palette tirée de ton image, ou ta propre palette
- **Retouche** : niveaux (point noir, point blanc), ombres et hautes lumières, luminosité, contraste, gamma, saturation, vibrance, clarté, teinte, température, réduction du bruit, flou, netteté, encrage des contours
- **Stylisation** : peinture (filtre de Kuwahara), mosaïque hexagonale, **art ASCII**, contours néon
- **Déformations** : miroir et kaléidoscope, ondulation, tri de pixels
- **Glitch** : tranches décalées, blocs corrompus, lignes étirées, échos fantômes, désintégration, figé ou animé
- **Optique** : aberration chromatique, décalage RVB, bavure VHS, lueur, fuite de lumière, flou de mouvement, flou radial
- **Écran** : artefacts JPEG, postérisation, bande VHS, lignes CRT, grille de phosphore, courbure, vignette, grain, entrelacement, vieille pellicule
- **28 styles tout prêts**, présentés en galerie avec des miniatures calculées sur ton image, un bouton *Surprends-moi*, annuler / rétablir, comparaison avant / après
- **Chaque réglage est expliqué** par une petite phrase, et des flèches ‹ › font défiler méthodes et palettes
- **Vidéo** : aperçu en temps réel (calques et masques compris), export **MP4** (avec le son), **GIF** animé, **MOV ProRes** ; et **PNG**, **JPEG** ou **WebP** pour les images

## Raccourcis

| | macOS | Windows / Linux |
|---|---|---|
| Ouvrir / exporter | ⌘O / ⌘E | Ctrl+O / Ctrl+E |
| Enregistrer le projet | ⌘S | Ctrl+S |
| Appliquer à tout un dossier | ⇧⌘E | Ctrl+Maj+E |
| Annuler / rétablir | ⌘Z / ⇧⌘Z | Ctrl+Z / Ctrl+Maj+Z |
| Enregistrer / charger un style | ⌥⌘S / ⌘L | Ctrl+Alt+S / Ctrl+L |
| Nouveau calque / dupliquer | ⇧⌘N / ⌘J | Ctrl+Maj+N / Ctrl+J |
| Main · Pinceau · Gomme | H · B · E | H · B · E |
| Rectangle · Ellipse · Dégradé | U · O · G | U · O · G |
| Baguette magique · Recadrer | W · K | W · K |
| Taille du pinceau | [ ] | [ ] |
| Voir le masque · l'inverser | M · I | M · I |
| Rotation à droite / à gauche | ⌘] / ⌘[ | Ctrl+] / Ctrl+[ |
| Surprends-moi | R | R |
| Comparer avant / après | C | C |
| Lecture / pause | Espace | Espace |
| Zoom | pincer, ⌘0 / ⌘1 / ⌘2 / ⌘8 | Ctrl + molette, Ctrl+0 / 1 / 2 / 8 |

Double-clic sur un réglage : il revient à sa valeur de départ.

## Lancer depuis le code source

Il faut Python 3.12 ou plus récent.

```bash
git clone https://github.com/saturnes00/CrunshCrab.git
cd CrunshCrab
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Pour fabriquer l'app autonome : `pip install pyinstaller && python outils/icones.py && pyinstaller crunchcrab.spec` (le résultat arrive dans `dist/`).
Sur macOS, `./creer_app.sh` crée aussi un raccourci dans *Applications* qui lance directement le code du dossier.

## Comment c'est fait

| Fichier | Rôle |
|---|---|
| `moteur.py` | Le cœur : tramage, palettes et effets. Les boucles pixel par pixel sont compilées avec [Numba](https://numba.pydata.org), c'est ce qui rend l'aperçu instantané. Les calculs indépendants ligne par ligne sont répartis sur tous les cœurs du processeur. |
| `calques.py` | Les calques et les masques : modes de fusion, pinceau, baguette magique, rotations et recadrage, fichiers projet `.crunch`. Les effets de chaque calque sont gardés en cache : quand tu peins un masque, seul le mélange final est recalculé. |
| `video.py` | Lecture et écriture des vidéos et GIF avec ffmpeg. |
| `app.py` | L'interface ([PySide6 / Qt](https://doc.qt.io/qtforpython-6/)) : aperçu, galerie de styles, fenêtre. |
| `theme.py` | La direction artistique : couleurs, dégradé, polices, feuille de style et icônes. |
| `composants.py` | Les éléments du panneau : curseurs en bargraphe, interrupteurs, sections, galerie. |
| `outils/` | `icones.py` dessine l'icône, `demo.py` fabrique les images de cette page. |
| `crunchcrab.spec` | La recette [PyInstaller](https://pyinstaller.org) pour fabriquer l'app. |
| `.github/workflows/` | GitHub construit et teste l'app sur les 3 systèmes à chaque mise à jour, puis publie les versions. |

Envie d'ajouter une palette ? Une ligne dans `PALETTES`, dans `moteur.py`, suffit :
```python
"Ma palette": ["#000000", "#ff0066", "#ffffff"],
```

## À propos du projet

Crunch Crab est un projet d'expérimentation, fait par un étudiant pour apprendre et tester des idées autour de l'image, de la vidéo et des applis de bureau.

Une partie du code a été écrite avec l'aide d'outils d'intelligence artificielle. Je préfère le dire clairement : l'app fonctionne et elle est testée sur les trois systèmes, mais ce n'est pas un logiciel professionnel. Il peut rester des bugs ou des choix techniques pas idéaux.

Les retours, signalements de bugs et suggestions sont les bienvenus dans les [Issues](https://github.com/saturnes00/CrunshCrab/issues) !

## Crédits

- Photos des exemples, tirées des données de [scikit-image](https://scikit-image.org) : le chat *Chelsea* (CC0, Stéfan van der Walt), la tasse de café (CC0, Rachel Michetti), la fusée (domaine public, SpaceX).
- Police des titres : [Silkscreen](https://github.com/googlefonts/silkscreen) de Jason Kottke, sous licence SIL Open Font License 1.1 (fournie dans `polices/`).
- L'app inclut [ffmpeg](https://ffmpeg.org) (via [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg)), distribué sous sa propre licence (GPL).

## Licence

[MIT](LICENSE) : tu peux utiliser, modifier et partager Crunch Crab librement.
