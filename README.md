# Pokémon 3D : des ROM aux .glb animés

**Français** | [English](README.en.md)

Convertit les modèles 3D de **tes propres jeux** (3DS et Switch) en fichiers `.glb` : maillage, squelette, animations, version normale et chromatique, et tout ce qu'un `.glb` ne sait pas décrire (flammes, gaz, cristal, paupières...), rejoué par la visionneuse fournie.

<table>
<tr><td align="center"><img src="docs/images/tortank_teracristal_feu.png" width="250" alt="Tortank, Téracristal Feu"><br>Tortank, Téracristal Feu</td><td align="center"><img src="docs/images/terapagos_stellaire.png" width="250" alt="Terapagos, forme Stellaire"><br>Terapagos, forme Stellaire</td><td align="center"><img src="docs/images/sylveroy_dynamax.png" width="250" alt="Sylveroy, Dynamax"><br>Sylveroy, Dynamax</td></tr>
<tr><td align="center"><img src="docs/images/sulfura_galar.png" width="250" alt="Sulfura de Galar"><br>Sulfura de Galar</td><td align="center"><img src="docs/images/fantominus.png" width="250" alt="Fantominus"><br>Fantominus</td></tr>
</table>

*Captures de la visionneuse fournie. Ces Pokémon appartiennent à Nintendo, Creatures et GAME FREAK.*

> **Aucun modèle, texture, son ou fichier de jeu n'est fourni ici, et aucun ne doit être ajouté.** Voir [MENTIONS.md](MENTIONS.md).

## Ce projet est gratuit, et il le restera

C'est un travail **bénévole**, fait pour **l'archive et la préservation**. Il n'y a rien à acheter, rien à débloquer, aucun don demandé.

> **Si tu as payé pour l'avoir, tu as payé pour rien.** La version complète et originale est ici, gratuitement. Demande à être remboursé.

Il est aussi **libre de droit** : prends-le, modifie-le, partage-le, sans rien demander. Cela vaut pour tout le monde, ayants droit compris : si Nintendo, Creatures, GAME FREAK ou The Pokémon Company trouvent ce travail utile, ils peuvent s'en servir librement.

Nous demandons une seule chose, sans pouvoir l'imposer : **n'en faites pas un commerce.**

## Ce que ça fait

- **Sept jeux lus directement**, sans Switch Toolbox, SPICA ni Blender : Ultra-Soleil/Ultra-Lune, Saphir Alpha, Épée/Bouclier, Diamant Étincelant/Perle Scintillante, Légendes Arceus, Écarlate/Violet, Légendes Z-A.
- **Une bibliothèque « chimère »** : pour chaque Pokémon, le maillage d'un jeu et les animations d'un autre, choisis pour se compléter et traduits os par os.
- **Téracristal** : 19 lustres, peau de cristal, place de chaque lustre, masques d'Ogerpon, lumière au sol et particules de chaque type.
- **Dynamax** : le nuage et ses tailles, espèce par espèce, et la peau rouge (bleue pour Sylveroy).
- **Une visionneuse** en une page, et l'explication de chaque shader : [docs/SHADERS.md](docs/SHADERS.md).

## Comment les modèles ont été corrigés

Le mouvement d'un jeu est traduit sur le squelette d'un autre par trois calculs, et un programme garde celui qui colle le mieux au jeu d'origine. Sur 1038 modèles mesurés, l'écart médian passe de 10,9 à 2,0 millièmes de la taille du Pokémon. Ce que la mesure ne voit pas (yeux, couleurs, flammes) est repéré à l'œil, puis corrigé par une règle dans le convertisseur.

La démarche complète, les résultats, les exemples et les limites : **[docs/METHODE.md](docs/METHODE.md)**.

## Démarrer (Windows)

1. Installe [Python](https://www.python.org/downloads/) 3.9 ou plus récent, en cochant « Add python.exe to PATH ».
2. Range le contenu (« romfs ») de tes jeux dans `ROMS`. Un jeu absent est sauté.

   | Dossier | Jeu |
   |---|---|
   | `ROMS\romfs-epee\bin\archive\pokemon\` | Épée / Bouclier |
   | `ROMS\romfs-violet\arc\data.trpfd` et `.trpfs` | Écarlate / Violet |
   | `ROMS\romfs-ZA\arc\data.trpfd` et `.trpfs` | Légendes Z-A |
   | `ROMS\romfs-LPA\bin\archive\pokemon\` | Légendes Arceus |
   | `ROMS\romfs-SP\Data\StreamingAssets\` | Diamant / Perle |
   | `ROMS\romfs-UL\<n° de titre>\a\0\9\4` | Ultra-Soleil / Ultra-Lune |
   | `ROMS\romfs-SA\<n° de titre>\a\0\0\8` | Saphir Alpha (Pikachu Cosplayeur) |

3. Double-clique sur **`LANCER.bat`** et choisis dans le menu. Les bibliothèques Python s'installent seules.

Sous Linux : `python3 lancer.py`.

## Les commandes

```
LANCER.bat verifier            ce qui est présent, ce qui manque
LANCER.bat tout 146            un seul Pokémon (ou plusieurs numéros), pour essayer
LANCER.bat tout                toute la bibliothèque (plusieurs heures, des dizaines de Go)
LANCER.bat chimeres 25 658     la dernière étape seule, pour ces numéros
LANCER.bat tera                Téracristal
LANCER.bat dynamax             Dynamax
LANCER.bat voir                la visionneuse
```

`tout` enchaîne : `epee violet za arceus ultra saphir perle chimeres tera dynamax`.
À part : `photos` (photographie tous les modèles et signale les suspects).
Relancer ne refait que ce qui a changé. Résultat : `image\modeles_3d\final\chimere\`.

## La visionneuse

**Rien à régler : tous les shaders décrits dans [docs/SHADERS.md](docs/SHADERS.md) sont déjà intégrés et actifs dès l'ouverture d'un modèle** : flammes, gaz, cristaux, paupières, lueurs, et l'**occlusion ambiante d'Écarlate et Violet** (ainsi que de Légendes Z-A et Légendes Arceus). Les quelques effets du jeu qui manquent encore sont listés dans ses [limites connues](docs/SHADERS.md#limites-connues).

`LANCER.bat voir` ouvre la liste de ta bibliothèque, avec animations, chromatique, Téracristal (type au choix) ou Dynamax : l'un éteint l'autre, comme dans les jeux.
Si la bibliothèque est ailleurs : `LANCER.bat voir C:\chemin\du\dossier` (celui qui contient `image`).

On peut aussi ouvrir `visionneuse\index.html` directement et y déposer un `.glb`. Les effets du Téracristal et du Dynamax se chargent seuls : `LANCER.bat` les réunit dans `image\modeles_3d\effets\visionneuse_effets.js`. Ce fichier contient des données du jeu : ne pas le publier.

La page s'ouvre en français ; le bouton **English** la passe en anglais et ton choix est gardé (lien direct : `index.html?lang=en`).

Pour l'intégrer ailleurs, il suffit de `visionneuse\effets.js` : ses fonctions prennent une scène three.js et un modèle chargé.

## Où est quoi

```
LANCER.bat, lancer.py                  le point d'entrée unique
ROMS/outils/convertisseur_switch/      lecture des formats, écriture des .glb, transfert d'animations
    glb.py                             lire et écrire un .glb : le socle commun
    correctifs.py, regles_correctifs.json   une règle par défaut constaté, Pokémon par Pokémon
ROMS/outils/photo_modeles/             photographie tous les modèles et signale les suspects
ROMS/biblio-animation/                 le plan (Excel) : quel jeu fournit quoi, modifiable
visionneuse/                           index.html (la page), effets.js (les effets du jeu), langue.js (textes anglais)
docs/METHODE.md                        la démarche, les mesures, les limites
docs/RECETTE_CONVERSION.txt            les formats, en détail
docs/SHADERS.md                        comment chaque shader est interprété
```

## Corriger un modèle

Ne jamais retoucher un `.glb` à la main : la correction serait perdue à la conversion suivante. On ajoute une règle : une ligne dans `regles_correctifs.json` et, si besoin, une fonction dans `correctifs.py`, puis on relance `LANCER.bat chimeres` avec le numéro du Pokémon. Seuls les modèles dont une règle ou une source a changé sont refaits.

## Un mot pour finir

Au départ, je voulais seulement voir des Pokémon bouger. Je ne m'attendais pas à ce que la question « pourquoi cette flamme ne brûle-t-elle pas ? » m'emmène aussi loin.

Essayer de comprendre comment tout cela tient ensemble a été une quête passionnante : ce qu'un shader raconte à la lumière, ce qu'une texture cache dans ses couleurs, comment un squelette donne vie à un maillage, et comment chaque jeu, à sa manière, fait dialoguer tout ce petit monde. Derrière un simple nuage de gaz, il y avait des heures de travail et des idées d'une élégance que je ne soupçonnais pas.

Ce projet n'est qu'une lecture de ce travail-là, avec ses erreurs et ses approximations. Le mérite revient d'abord aux artistes, animateurs et développeurs qui ont imaginé ces créatures et leur ont donné vie, jeu après jeu. Merci à eux.

Merci aussi à celles et ceux qui ont documenté ces formats avant nous et partagé ce qu'ils avaient compris. Et merci à toi, qui as lu jusqu'ici. Si tu trouves une erreur, ou une meilleure façon de faire, elle sera la bienvenue : il reste beaucoup à apprendre.

*Oryse*

## Licence

**Libre de droit** : tout ce que nous avons écrit ici (code et documents) est versé au domaine public, sous [CC0](LICENSE). Aucune permission à demander, aucune citation obligatoire.

Cela ne couvre pas ce qui n'est pas à nous : les jeux et tout ce qui en sort, `.glb` compris, et three.js, qui garde sa licence. Détails : [MENTIONS.md](MENTIONS.md).
