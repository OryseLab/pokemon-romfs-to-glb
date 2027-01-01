# Method: how the models were corrected and adjusted

[Français](METHODE.md) | **English**

*By Oryse, January 2027*

*This document explains the approach. File formats are detailed in [RECETTE_CONVERSION.txt](RECETTE_CONVERSION.txt) (in French), and rendering calculations in [SHADERS.en.md](SHADERS.en.md).*

## Abstract

The 3D models of a given Pokémon differ from game to game: one has the finest mesh, another the richest animations. We combined them into a library of **1552 models** (1025 species and their forms), drawn from seven games, without altering the geometry. Motion is translated from one skeleton to another by three competing calculations. A program compares each result with the original game and keeps the best. Across **1038 measured transfers**, the median deviation drops from **10.9 to 2.0 thousandths** of the Pokémon's size. Defects this measurement cannot see (eyes, colors, flames) were spotted by eye, then fixed by rules written into the converter: **151 models** have at least one rule of their own.

## 1. The problem

A `.glb` file describes a shape, bones, fixed textures and bone motion. A game model contains more. Three difficulties follow:

1. **The skeletons do not match.** Bones are renamed, added or moved, and the rest pose differs.
2. **Materials are computed live.** Flames, gas, crystal and eyelids depend on time or on the camera. A simple conversion freezes or loses them.
3. **An error can go unnoticed.** A file opens without any error message and still shows an open jaw or an empty eye.

## 2. Sources

| Game | Meshes used | Main animations |
|---|---:|---:|
| Brilliant Diamond / Shining Pearl | 621 | 70 |
| Sword / Shield | 512 | 151 |
| Legends: Z-A | 172 | 589 |
| Scarlet / Violet | 118 | 651 |
| Ultra Sun / Ultra Moon | 89 | 3 |
| Legends: Arceus | 34 | 82 |
| Alpha Sapphire (Cosplay Pikachu) | 6 | 6 |
| **Total** | **1552** | **1552** |

The choice of game for each Pokémon is in an editable Excel sheet (`ROMS/biblio-animation/`). The library contains about 109,000 animations.

Scarlet and Violet use more realistic textures than the rest of the series. Their models stand out a little next to the others, so we preferred other sources when they existed.

## 3. The approach

```mermaid
flowchart LR
  A[Game files] --> B[Conversion,<br>game by game]
  B --> C[Choice of mesh<br>and animations]
  C --> D[Matching bones]
  D --> E[3 motion<br>calculations]
  E --> F{Measured against<br>the original game}
  F --> G[Correction<br>rules]
  G --> H[Visual check]
  H -- defect --> I[Find the cause<br>in the game files]
  I --> G
```

### 3.1 Three principles

- **The geometry is never altered**, simplified or moved.
- **No `.glb` is edited by hand.** A defect is fixed in the converter, then the model is rebuilt. Every correction is therefore reproducible.
- **Game data first.** We look for the value in the files before tuning anything by eye. Whatever is still tuned by eye is listed as such (section 7).

### 3.2 Matching the bones

Bones are matched by name, then their **position** is checked. This is necessary: from one game to the next, some bones keep the same name but change place. `FeelerB` in Diamond/Pearl sits where Violet puts `feeler_e`.

If at least 60% of the skin's bones overlap between the two games, a misplaced bone is given the source bone located at the same spot. Ties are broken by comparing, in order: the bones it carries, its number, then how similar the names are. At least one bone was matched to something other than its original name in 171 models.

### 3.3 Translating motion: three calculations

**Local.** Each bone takes the source bone's rotation, brought back to its own rest pose:

$$R_c(t) = R_c^0 \, (R_s^0)^{-1} \, R_s(t)$$

**Skin.** The target's skin undergoes the same deformation as the source's. This is exact when the two models overlap at rest:

$$M_c(t) = M_s(t) \, (M_s^0)^{-1} \, M_c^0$$

**Realigned.** For resculpted models (Blastoise, Machamp), the limbs are first rotated into the source's rest pose, keeping their own lengths.

*c: target, s: source, 0: rest pose, R: rotation in the bone's own frame, M: the bone's world matrix.*

### 3.4 Choosing by measurement

For each model, the three calculations are played on up to six animations (idle, battle idle, walk, two attacks, cry), at three moments each. We measure the average distance between the resulting skin and the original game's:

$$E = \frac{1000}{H} \cdot \operatorname{mean}_{p} \; \min_{q} \lVert p - q \rVert$$

*p: points of the target, q: points of the source, H: the target's largest dimension at rest.*

The local calculation is the baseline. It is replaced only if another does **clearly** better, so that no model changes for an insignificant gain. Code: `transfert_exact.py`, function `choisir`. Each model's deviation is written in its file (`extras.transfert_animations`).

### 3.5 Recovering the materials

The converter stores the original textures and the game's settings in the `.glb`. The viewer then redoes the calculation every frame. Our sources, from most to least reliable:

1. the settings and animations contained in the game files;
2. the game's graphics program (shader), read for Dynamax and Terastal;
3. comparison with official Pokémon HOME images and videos of the game.

### 3.6 Fixing a defect

1. **Observe**: which Pokémon, which animation, which moment.
2. **Compare** with the original model and the HOME image. Does the defect come from the file, the transfer or the display?
3. **Find the cause** in the game data.
4. **Write the fix at the most general level possible**: a game's converter, the transfer, the display; failing that, a rule for one specific Pokémon (`regles_correctifs.json`).
5. **Rebuild** only the affected models and check them.
6. **Record** the cause and the fix in a log, with a copy of the previous version.

## 4. Results

![Distribution of deviations before and after](ecarts_transfert.en.svg)

| Deviation E (thousandths of the size) | Local calculation only | Selected calculation |
|---|---:|---:|
| Median | 10.9 | **2.0** |
| 75% of models are below | 28.1 | **5.9** |
| 90% of models are below | 47.0 | **9.7** |
| Models below 1 | 122 | **422** |
| Models above 20 | 344 | **31** |

*1038 transfers. Selected calculation: skin 629, local 379, realigned 30. The other 514 models have no measurement: in most cases, their mesh and animations come from the same game.*

Part of this deviation does not come from motion: two models sculpted differently never overlap, even when still. Once the rest-pose deviation is subtracted, **motion adds only 0.02 thousandths at the median, against 5.5 with the local calculation alone**.

Of the 31 models still above 20, 27 already have nearly all their deviation at rest: the two games did not sculpt or pose the Pokémon the same way (Galarian Ponyta, Alolan Grimer). Two deviate clearly during motion and still need examining: Hisuian Voltorb and Hisuian Qwilfish.

## 5. Three examples

**A general rule can make a model worse (Doublade).** Matching bones by position fixed Chandelure (44.7 → 0.2) and Gothitelle (32.2 → 2.5), but degraded Doublade (18.1 → 31.9). Three of its bones occupy the same point. Also comparing the bones each one carries brought it down to 2.7. Since then, a general rule is checked on the models it changes, not only on the one that prompted it.

**Teeth in front of the lip (Venusaur).** On the Diamond/Pearl mesh, three bones close the mouth. Animations from another game drive only one of them. The `bouche_du_maillage` rule makes the other two follow.

**A jewel sunk into the head (Terastallized Blastoise).** The game gives the jewel's position for its own model. We carried it over according to body height, which distorted its size. The two heads are now superimposed. A first attempt placed Blastoise's correctly but left Manaphy's crown floating: the search settled on a wrong position. It now starts from two initial positions.

## 6. The apocalypse quartet

Gastly, Moltres, Galarian Moltres and Weezing. Four models out of 1552, and certainly the ones that gave us the most grief. The first "before flames" backups date from December 11, 2026, the "before Gastly" ones from the 18th; the last touch-ups to the gas, from the 31st. In between, every problem solved uncovered another.

What they have in common: **what you see in the game is not drawn anywhere in the file.** A flame or a gas is a calculation between several meshes, some of them invisible, and each time the missing piece is stored somewhere unexpected.

### Gastly: the ball

- **What we saw:** a smooth ball. Yet that was exactly what the file contained.
- **The cause:** the game never draws the `SmokeMask` mesh. It uses it as a stencil, and the `SmokeCore` ball only shows through it.
- **The trap:** the puffs are one-centimeter panels that the game enlarges facing the camera. Their size is hidden in the *color* of the vertices. We had to read Sword's shader to understand it.
- **To finish:** the gas image pinched into a point at both ends of the ball. It is now projected from three sides.

### Moltres: the fire that hid the bird

- **On 3DS:** the flame is made of an olive-green core and a shell drawn only where the core is. Without that stencil, the whole shell covered the body with big white wings.
- **In Sword and Diamond/Pearl:** two masks and two noise textures are combined. We were reading only one mask, frozen.
- **The motion:** it did exist, in the animations, as texture offsets. Its wings cycle through eight silhouettes, cell by cell. Before we found it, the speed was tuned by hand.

### Galarian Moltres: the same flames, backwards

- **Direction:** everything that worked for Moltres scrolled backwards, because its texture coordinates are rotated. No common direction could work: each model's own must be read.
- **Silhouette:** its wings use the second set of coordinates, not the first.
- **Color:** its shiny version kept its pink flames. The game stores two colors per material, and our merge only compared images.
- **Animations:** an overly strict safety threshold had also deprived it of the Generation 9 ones, along with 28 other models.

### Weezing: everything at once

- **Gas** like Gastly's, but on a two-headed body.
- **Bones:** their names are shifted between Diamond/Pearl and Violet. The smoke went sideways and the jaw sank into the mouth. This is the one that forced us to check bone positions (section 3.2), which led to rebuilding about 150 models.
- **Wisps:** a hidden 13.3-second loop, played on top of every other animation.
- **The last bug:** the smoke from the mouths lingered between the two heads. The loop switched it back on while the animation was hiding it.
- **And its score is still average:** 15.5 thousandths (93.4 at the start), of which 13.5 already come from the difference between the two models at rest.

**What they taught us.** When an effect is missing, it is almost always in the files: a mesh that is never drawn, a vertex color, a second set of coordinates, a background animation. A good share of the effects in [SHADERS.en.md](SHADERS.en.md) comes from there.

## 7. What comes from the game, what is tuned by eye

| Read from the game files | Tuned by eye |
|---|---|
| Meshes, skeletons, animations, textures | The viewer's default lighting |
| Flame motion in Sword and Diamond/Pearl | Flame speed in Violet, Z-A and Arceus |
| Visibility of parts, eye and mouth cells | Tint of a few materials, compared with HOME |
| Jewel position for Pokémon present in Violet | Jewel position for the other Pokémon |
| Dynamax cloud: bone, size and height | Cloud adjustment for a few Gigantamax forms |
| Terastal glow and refraction | The pattern of its facets |
| Lightning on the Dynamax skin | That skin's glow and outline |

## 8. Limitations

- **The measurement is partial.** It covers at most 18 moments per model, and only the skin. It sees neither eyes nor colors, nor a mismatched bone whose skin slides along itself.
- **The calculation is chosen and evaluated with the same measurement**, at the same moments. The figures in section 4 are therefore slightly optimistic.
- **Pokémon-specific rules are applied after the measurement.** Their effect is not included in these figures.
- **Visual checking is not exhaustive** and depends on who is looking. Not every model was examined in every animation.
- **The result depends on the games available.** Models or animations will be missing if a game is.

## 9. Reproducing or verifying

```
LANCER.bat tout 146          build one Pokémon
LANCER.bat voir              look at it
python ROMS/outils/verifier_transfert.py ASSEMBLED.glb SOURCE.glb
```

The last command measures the deviation again, animation by animation. The two files to compare are named in `extras.chimere`.

## 10. How this work was carried out

Development proceeded in small numbered batches. Each is described in a log (symptom, cause, files affected) with a copy of the previous version. This document is drawn from that log, the code, and the measurements written in the models.

Choosing the models, spotting the defects and validating the visuals are the work of Oryse. The code and the search for causes were carried out with the help of Claude, an AI by Anthropic.
