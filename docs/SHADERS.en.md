# How the game's shaders are interpreted

[Français](SHADERS.md) | **English**

A `.glb` describes a fixed color, roughness and glow. The games compute far more: sliding layers, masks, reflections that depend on the viewing angle. The method has two stages:

1. the **converter** puts the best possible still image in the `.glb`, and stores the original textures and the game's settings next to it (`extras`);
2. the **viewer** (`visionneuse/effets.js`) reads these instructions and redoes the calculation every frame, by modifying three.js shaders.

In an ordinary viewer, the model is therefore still correct, but frozen.

**The included viewer already integrates every shader on this page, active by default**, including the ambient occlusion from Scarlet and Violet. There is nothing to switch on. Anything not reproduced is listed under "Known limitations".

## Where to find the instructions

| Location | Contents |
|---|---|
| `materials[].extras.textures_jeu` | game textures: `role`, `nom` (name), `jeuTexture.index` |
| `materials[].extras.parametres_jeu` | settings: `val`/`col`/`switch` (Sword, Diamond/Pearl), `valeurs`/`couleurs`/`options`/`shaders` (Violet, Z-A, Arceus) |
| `animations[].extras` | tracks over time: `expressions`, `lumieres` (lights), `opacites`, `melange_calques` (layer blending), `paupieres` (eyelids), `ajouts` (additions)... |
| the file's `extras` | permanent loops: `textures_animees_permanentes`, `boucle_volutes` |

## Common rules

- **All blending is done in linear space**; the image written is sRGB.
- **Offset direction**: the game reads the texture at `uv - offset`. In glTF, V is flipped: an offset `[u, v]` becomes `(-u, +v)`.
- **Two sets of coordinates**: `ColorMapUvIndex` and `Layer1UvIdx` say which one each texture uses. Never assume it is the same.
- **A single channel means gray**, not red.
- **View-dependent reflection** ("sphere map"): the image is read at `(n.x * 0.5 + 0.5, 0.5 - n.y * 0.5)`, where `n` is the normal seen from the camera.
- three.js shares a shader between materials with the same `customProgramCacheKey`: each variant needs its own key, otherwise one takes on the other's appearance.

## Layered colors

**Violet, Z-A, Arceus**: a base and a 4-channel mask.

```
c = white
for k = 1..4:  w = channel_k(LayerMaskMap) * LayerMaskScale_k
               c = mix(c, BaseColorLayer_k, w)
color = BaseColorMap * c
```

**Sword, Diamond/Pearl**: a base (`Col0Tex`) and a layer (`LyCol0Tex`).

| Setting | Effect |
|---|---|
| `SwitchPriority = 0` | the layer goes in front of the base |
| `SwitchPriority = 1` | the base goes in front, weighted by its own alpha |
| `Layer1OverLerpValue = 1` | the layer covers everything, ignoring its alpha |
| `EmissionMaskUse` | light **replaces** the base where the mask says so; it is not added to it |
| `L1AddColor0 * L1AddColor0Val` | color added to the layer, often animated |
| `BlendMode = 5` | true addition |

## The effects, one by one

| Effect | Examples | Function | What is computed |
|---|---|---|---|
| Sliding layers | Eternamax Eternatus | `couchesGlissantes3D` | fixed marbling (1st UV set), white streaks sliding over it (2nd set), one turn in 50 s; rim `pow(1 - n·v, RimPower) * RimStrength` |
| Flames (`FireCore`, `FireMask`) | Charizard, Ponyta, Moltres | `flammes3D` | `v = (noise0 + noise1) * (1 - L) + L`, then `mix(BaseColor, LayerColor, v)`; the silhouette comes from `FireMask`, which is never drawn |
| Gas (`SmokeCore`, `SmokeMask`) | Gastly, Weezing | `gaz3D` | the shell is only seen through the mask (stencil); the puffs face the camera |
| Wisps | Koffing, Weezing | `volutes3D` | a 13 s loop played on top of every animation |
| Translucent shells | Nihilego, Reuniclus, Spiritomb | `coques3D` | you see the Pokémon's inside, never the scenery behind it: stencil, then a single thickness drawn |
| Crystals (`FresnelEffect`) | Mega Diancie, Mega Dragonite | `fresnel3D` | view-dependent reflection, weighted from `FresnelAlphaMin` (front) to `FresnelAlphaMax` (edge) by `pow(n·v, 2 * FresnelAngleBias)` |
| Metal and stones (`SphereMapEnable`) | Melmetal, Magearna | `spheres3D` | view-dependent reflection, **added** and tinted by `SphereMapColor` |
| Gems | Cosplay Pikachu (Belle outfit) | `gemmes3D` | the stone's color plus a faceted, view-dependent reflection |
| Eyelids | Fezandipiti, Palafin, Wo-Chien | `paupieres3D` | two sheets (top, bottom) sliding over the bare eye (`UVScaleOffset2` and `4`); an offset of one full turn counts as zero |
| Points of light | future Paradox Pokémon, Mega Heatran's lava | `etoiles3D` | two layers of dots at different speeds, where the material glows |
| Edge glow (`EnableFresnelEmission`) | Terapagos | `carapace3D` | the glow only shows at the edges |
| Screen glass | Iron Crown | `verreFresnel3D` | transparent from the front, opaque at the edge |
| Flowing lava | Primal Groudon | `coulees3D` | a texture scrolling through the grooves |
| Scrolling edges | Mega Rayquaza | `defilements3D` | base image scrolling continuously |
| Rising mist | Mega Gengar | `brume3D` | noise that rises and fades |
| Rippling surface (`DisplacementMap`) | flames in Violet and Z-A | `ondulations3D` | a scrolling texture moves the vertices; `coutures3D` keeps the skin closed at the seams (Skeledirge); disabled for Hisuian Zorua and Zoroark |
| **Ambient occlusion** (`AOMap`, `OcclusionMap`) | Violet, Z-A and Arceus meshes | `occlusion3D` | soft shadow in the hollows, painted by the game (see below) |
| Projected eye (3DS) | Paras, Venomoth | `oeilProjete3D` | view-dependent mask: the pupil follows the camera |
| Animated colors (3DS) | Ultra Necrozma, Zebstrika | `bascules3D` | crossfade from one texture to another during the animation |
| Eyes, mouths, lights | almost all | `pistesTextures3D`, `textures3D` | sheets of cells: switching cells instantly, without sliding |
| Hidden parts | flames, tails, wings | `visibilite3D` | morph weight >= 0.5 = hidden |
| Game loops | Suicune, Gigantamax Lapras | `mouvement3D`, `bouclesVivantes3D` | `loop01` and `loop02` run underneath every animation |

## Ambient occlusion (Scarlet/Violet, Legends: Z-A, Legends: Arceus)

These games paint the soft shadow of hollows (under the chin, between the fingers, beneath a crest) in a separate texture: `AOMap` for Violet and Arceus, `OcclusionMap` for Z-A. The converter stores it in `textures_jeu`, and `occlusion3D` applies it to the material:

```
ambient light = ambient light * (1 + OcclusionStrength * (red(AO) - 1))
```

- Only the red channel is used; it is read as linear, with the same coordinates as the base color.
- It darkens only the ambient light, not the sunlight. The effect is therefore subtle.
- It applies to the 324 models whose mesh comes from these three games. The "Ambient occlusion" checkbox lets you compare with and without.
- No strength setting was found in Violet and Arceus: 1 by default.

## Terastal

- **Jewel**: crown, core and ornament for each type (`convertir_lustres_tera.py`). Its position, angle and size come from the game's data (`world/data/gem`), carried over to each model's skeleton (`placer_lustres.py`). Without an entry, the page measures the head. Functions: `tera3D`, `ficheLustre3D`, `majLustre3D`.
- **Skin**: `materiauTera3D`, translated from the game's shader (`pokemon_effect`, materials `jewel_mNN`): a layer of facets over the Pokémon, each shifting the image of what is behind it, with a glow in the type's color. The 19 materials differ only in that glow. The halo around the model is made by `renduTera3D`, to be called instead of `renderer.render`. 
- **Ground and particles**: light and rainbow shards on the ground (`solTera3D`), each type's bubbles, stones or sparks, the jewel's stars (`poseTeraFx`, `majTeraFx`). The game's settings (`effect/battle_ej/ej_NN`), converted by `convertir_effets_tera.py`.
- **Limitation**: the game's facet texture was not found; `facettes_nrm.png` is made by the converter.
- **Ogerpon**: its four masks are separate models (`masqueTeraOgerpon3D`). Its cape color is not in any file: it is recomputed.
- **Stellar jewel**: it comes from a different effect than the other 18.

## Dynamax

- **Cloud**: model and animation from Sword (`convertir_nuage_dynamax.py`), attached to the `EffGcloud01` bone, otherwise to the head. Functions: `cbtNuage`, `cbtAnimeNuage`.
- **Material**: `edge = pow(1 - n·v, 1.7)`, from dark to bright red; blue for Calyrex.
- **Size**: for Dynamax, the game's settings species by species (`nuage_dynamax.json`); for Gigantamax, field 9 of the `gpokemon` entry: attachment bone, offset, size, and a "fixed size" flag (the ring does not grow with the Pokémon). Common scale: `CBT_NUAGE_ECHELLE`.
- **Skin**: glowing edges, bluish shade on top, outline, and lightning running over the body (`cbtAuraDynamax`, `energieDynamax`), based on Sword's shader; the glow and outline are matched to screenshots. Red for everyone, **blue for Calyrex**.

## Known limitations

- Flames in Violet, Z-A and Arceus: speed tuned by eye.
- 3DS flames: frozen.
- About fifteen Z-A models have a 6th color layer that is still ignored.
- The Terastallization sequence (orb, explosion) is not included, only the permanent effects.

## Default lighting

Soft shadows, matched by eye to a video of Pokémon Violet: the underside of the model stays bright.

```js
new THREE.HemisphereLight(0xffffff, 0xb4bcc4, 2.1)   // sky, ground, intensity
new THREE.DirectionalLight(0xffffff, 1.5)             // placed at (-2, 4, 3)
```
