# Pokémon 3D: from ROMs to animated .glb files

[Français](README.md) | **English**

Converts the 3D models from **your own games** (3DS and Switch) into `.glb` files: mesh, skeleton, animations, regular and shiny versions, plus everything a `.glb` cannot describe (flames, gas, crystal, eyelids...), played back by the included viewer.

<table>
<tr><td align="center"><img src="docs/images/tortank_teracristal_feu.png" width="250" alt="Blastoise, Fire Tera"><br>Blastoise, Fire Tera</td><td align="center"><img src="docs/images/terapagos_stellaire.png" width="250" alt="Terapagos, Stellar Form"><br>Terapagos, Stellar Form</td><td align="center"><img src="docs/images/sylveroy_dynamax.png" width="250" alt="Calyrex, Dynamax"><br>Calyrex, Dynamax</td></tr>
<tr><td align="center"><img src="docs/images/sulfura_galar.png" width="250" alt="Galarian Moltres"><br>Galarian Moltres</td><td align="center"><img src="docs/images/fantominus.png" width="250" alt="Gastly"><br>Gastly</td></tr>
</table>

*Screenshots from the included viewer. These Pokémon belong to Nintendo, Creatures and GAME FREAK.*

> **No model, texture, sound or game file is provided here, and none may be added.** See [MENTIONS.en.md](MENTIONS.en.md).

The code, menu and commands are in French. The [glossary](#commands) below translates them.

## This project is free, and always will be

It is **volunteer** work, done for **archiving and preservation**. There is nothing to buy, nothing to unlock, and no donations are requested.

> **If you paid for it, you paid for nothing.** The full, original version is here, free of charge. Ask for your money back.

It also comes with **no rights reserved**: take it, change it, share it, no need to ask. That applies to everyone, rights holders included: if Nintendo, Creatures, GAME FREAK or The Pokémon Company find this work useful, they may use it freely.

We ask only one thing, though we cannot enforce it: **please do not sell it.**

## What it does

- **Reads seven games directly**, without Switch Toolbox, SPICA or Blender: Ultra Sun/Ultra Moon, Alpha Sapphire, Sword/Shield, Brilliant Diamond/Shining Pearl, Legends: Arceus, Scarlet/Violet, Legends: Z-A.
- **Builds a "chimera" library**: for each Pokémon, the mesh from one game and the animations from another, chosen to complement each other and translated bone by bone.
- **Terastal**: 19 Tera Jewels, crystal skin, the position of each jewel, Ogerpon's masks, ground light and particles for each type.
- **Dynamax**: the cloud and its size, species by species, and the red skin (blue for Calyrex).
- **A viewer** in a single page, with an explanation of every shader: [docs/SHADERS.en.md](docs/SHADERS.en.md).

## How the models were corrected

Motion from one game is translated onto another game's skeleton by three competing calculations, and a program keeps the one that best matches the original game. Across 1038 measured models, the median deviation drops from 10.9 to 2.0 thousandths of the Pokémon's size. What the measurement cannot see (eyes, colors, flames) is spotted by eye, then fixed by a rule in the converter.

The full approach, results, examples and limitations: **[docs/METHODE.en.md](docs/METHODE.en.md)**.

## Getting started (Windows)

1. Install [Python](https://www.python.org/downloads/) 3.9 or later, ticking "Add python.exe to PATH".
2. Put the contents ("romfs") of your games in `ROMS`. Missing games are skipped.

   | Folder | Game |
   |---|---|
   | `ROMS\romfs-epee\bin\archive\pokemon\` | Sword / Shield |
   | `ROMS\romfs-violet\arc\data.trpfd` and `.trpfs` | Scarlet / Violet |
   | `ROMS\romfs-ZA\arc\data.trpfd` and `.trpfs` | Legends: Z-A |
   | `ROMS\romfs-LPA\bin\archive\pokemon\` | Legends: Arceus |
   | `ROMS\romfs-SP\Data\StreamingAssets\` | Brilliant Diamond / Shining Pearl |
   | `ROMS\romfs-UL\<title ID>\a\0\9\4` | Ultra Sun / Ultra Moon |
   | `ROMS\romfs-SA\<title ID>\a\0\0\8` | Alpha Sapphire (Cosplay Pikachu) |

3. Double-click **`LANCER.bat`** and pick from the menu. Python libraries install themselves.

On Linux: `python3 lancer.py`.

## Commands

```
LANCER.bat verifier            check what is present and what is missing
LANCER.bat tout 146            a single Pokémon (or several numbers), to try it out
LANCER.bat tout                the whole library (several hours, tens of GB)
LANCER.bat chimeres 25 658     the last step only, for these numbers
LANCER.bat tera                Terastal
LANCER.bat dynamax             Dynamax
LANCER.bat voir                the viewer
```

`tout` ("everything") runs: `epee violet za arceus ultra saphir perle chimeres tera dynamax`.
Separate: `photos` (photographs every model and flags suspicious ones).
Running it again only rebuilds what changed. Output: `image\modeles_3d\final\chimere\`.

| French | English |
|---|---|
| `epee` | Sword / Shield |
| `violet` | Scarlet / Violet |
| `za` | Legends: Z-A |
| `arceus` | Legends: Arceus |
| `ultra` | Ultra Sun / Ultra Moon |
| `saphir` | Alpha Sapphire |
| `perle` | Brilliant Diamond / Shining Pearl |
| `chimeres` | assemble the library |
| `voir` | view |
| `verifier` | check |

Model files use French Pokémon names after the National Dex number (`0006_Dracaufeu.glb` is Charizard), so searching by number is easiest.

## The viewer

**Nothing to set up: every shader described in [docs/SHADERS.en.md](docs/SHADERS.en.md) is already built in and active as soon as a model opens**: flames, gas, crystals, eyelids, glows, and the **ambient occlusion from Scarlet and Violet** (also Legends: Z-A and Legends: Arceus). The few game effects still missing are listed under [known limitations](docs/SHADERS.en.md#known-limitations).

`LANCER.bat voir` opens your library as a list, with animations, shiny colors, and Terastal (any type) or Dynamax: turning one on turns the other off, as in the games.
If the library is elsewhere: `LANCER.bat voir C:\path\to\folder` (the one containing `image`).

You can also open `visionneuse\index.html` directly and drop a `.glb` on it. The Terastal and Dynamax effects load by themselves: `LANCER.bat` bundles them in `image\modeles_3d\effets\visionneuse_effets.js`. That file contains game data: do not publish it.

The page opens in French. The **English** button switches it, and your choice is remembered. To link to the English page: `index.html?lang=en`.

To use it elsewhere, `visionneuse\effets.js` is all you need: its functions take a three.js scene and a loaded model.

## Where things are

```
LANCER.bat, lancer.py                  the single entry point
ROMS/outils/convertisseur_switch/      format readers, .glb writers, animation transfer
    glb.py                             read and write a .glb: the common base
    correctifs.py, regles_correctifs.json   one rule per observed defect, Pokémon by Pokémon
ROMS/outils/photo_modeles/             photographs every model and flags suspicious ones
ROMS/biblio-animation/                 the plan (Excel): which game provides what, editable
visionneuse/                           index.html (the page), effets.js (game effects), langue.js (English text)
docs/METHODE.en.md                     the approach, measurements and limitations
docs/RECETTE_CONVERSION.txt            the formats in detail (in French)
docs/SHADERS.en.md                     how each shader is interpreted
```

## Fixing a model

Never edit a `.glb` by hand: the fix would be lost at the next conversion. Add a rule instead: a line in `regles_correctifs.json` and, if needed, a function in `correctifs.py`, then run `LANCER.bat chimeres` with the Pokémon's number. Only models whose rule or source changed are rebuilt.

## A closing word

At first, I only wanted to see Pokémon move. I did not expect the question "why isn't this flame burning?" to take me this far.

Trying to understand how it all holds together has been a fascinating quest: what a shader tells the light, what a texture hides in its colors, how a skeleton brings a mesh to life, and how each game, in its own way, gets all of these talking to one another. Behind a simple cloud of gas lay hours of work, and ideas more elegant than I had imagined.

This project is only a reading of that work, with its mistakes and approximations. The credit belongs first to the artists, animators and developers who imagined these creatures and brought them to life, game after game. Thank you to them.

Thank you as well to those who documented these formats before us and shared what they had understood. And thank you for reading this far. If you find a mistake, or a better way of doing things, it will be welcome: there is still a lot to learn.

*Oryse*

## License

**No rights reserved**: everything we wrote here (code and documents) is dedicated to the public domain under [CC0](LICENSE). No permission needed, no credit required.

This does not cover what is not ours: the games and everything that comes out of them, `.glb` files included, and three.js, which keeps its own license. Details: [MENTIONS.en.md](MENTIONS.en.md).
