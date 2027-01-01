# Comment les shaders du jeu sont interprétés

**Français** | [English](SHADERS.en.md)

Un `.glb` décrit une couleur, une rugosité et une lueur fixes. Les jeux calculent bien plus : couches qui glissent, masques, reflets selon l'angle de vue. La méthode a deux temps :

1. le **convertisseur** met dans le `.glb` la meilleure image fixe possible, et range à côté les textures d'origine et les réglages du jeu (`extras`) ;
2. la **visionneuse** (`visionneuse/effets.js`) relit ces consignes et refait le calcul à chaque image, en modifiant les shaders de three.js.

Dans une visionneuse ordinaire, le modèle reste donc correct, mais figé.

**La visionneuse fournie intègre déjà tous les shaders de cette page, actifs par défaut**, occlusion ambiante d'Écarlate et Violet comprise. Il n'y a rien à activer. Ce qui n'est pas repris est dit dans « Limites connues ».

## Où trouver les consignes

| Emplacement | Contenu |
|---|---|
| `materials[].extras.textures_jeu` | textures du jeu : `role`, `nom`, `jeuTexture.index` |
| `materials[].extras.parametres_jeu` | réglages : `val`/`col`/`switch` (Épée, Diamant/Perle), `valeurs`/`couleurs`/`options`/`shaders` (Violet, Z-A, Arceus) |
| `animations[].extras` | pistes au fil du temps : `expressions`, `lumieres`, `opacites`, `melange_calques`, `paupieres`, `ajouts`... |
| `extras` du fichier | boucles permanentes : `textures_animees_permanentes`, `boucle_volutes` |

## Règles communes

- **Tout mélange se calcule en linéaire** ; l'image écrite est en sRGB.
- **Sens des décalages** : le jeu lit la texture à `uv - décalage`. En glTF, V est retourné : un décalage `[u, v]` devient `(-u, +v)`.
- **Deux jeux de coordonnées** : `ColorMapUvIndex` et `Layer1UvIdx` disent lequel sert à chaque texture. Ne jamais supposer que c'est le même.
- **Un canal seul = du gris**, pas du rouge.
- **Reflet selon la vue** (« sphere map ») : on lit l'image à `(n.x * 0,5 + 0,5 ; 0,5 - n.y * 0,5)`, `n` étant la normale vue de la caméra.
- three.js partage un shader entre matériaux de même `customProgramCacheKey` : chaque variante doit avoir sa clé, sinon l'une prend le rendu de l'autre.

## Couleurs par couches

**Violet, Z-A, Arceus** : une base et un masque à 4 canaux.

```
c = blanc
pour k = 1..4 :  w = canal_k(LayerMaskMap) * LayerMaskScale_k
                 c = mélange(c, BaseColorLayer_k, w)
couleur = BaseColorMap * c
```

**Épée, Diamant/Perle** : une base (`Col0Tex`) et une couche (`LyCol0Tex`).

| Réglage | Effet |
|---|---|
| `SwitchPriority = 0` | la couche passe devant la base |
| `SwitchPriority = 1` | la base passe devant, dosée par son propre alpha |
| `Layer1OverLerpValue = 1` | la couche couvre tout, sans regarder son alpha |
| `EmissionMaskUse` | la lumière **remplace** la base là où le masque le dit ; elle ne s'y ajoute pas |
| `L1AddColor0 * L1AddColor0Val` | couleur ajoutée à la couche, souvent animée |
| `BlendMode = 5` | vraie addition |

## Les effets, un par un

| Effet | Exemples | Fonction | Ce qui est calculé |
|---|---|---|---|
| Couches qui glissent | Éthernatos Infinimax | `couchesGlissantes3D` | marbré fixe (1er jeu d'UV), traits blancs qui glissent (2e jeu), un tour en 50 s ; liseré `pow(1 - n·v, RimPower) * RimStrength` |
| Flammes (`FireCore`, `FireMask`) | Dracaufeu, Ponyta, Sulfura | `flammes3D` | `v = (bruit0 + bruit1) * (1 - L) + L`, puis `mélange(BaseColor, LayerColor, v)` ; la silhouette vient de `FireMask`, jamais dessiné |
| Gaz (`SmokeCore`, `SmokeMask`) | Fantominus, Smogogo | `gaz3D` | la coque n'est vue qu'à travers le masque (pochoir) ; les bouffées font face à la caméra |
| Volutes | Smogo, Smogogo | `volutes3D` | boucle de 13 s jouée par-dessus toutes les animations |
| Coques translucides | Zéroïde, Symbios, Spiritomb | `coques3D` | on voit l'intérieur du Pokémon, jamais le décor derrière lui : pochoir, puis une seule épaisseur dessinée |
| Cristaux (`FresnelEffect`) | Méga-Diancie, Méga-Dracolosse | `fresnel3D` | reflet lu selon la vue, dosé de `FresnelAlphaMin` (face) à `FresnelAlphaMax` (bord) par `pow(n·v, 2 * FresnelAngleBias)` |
| Métal et pierres (`SphereMapEnable`) | Melmetal, Magearna | `spheres3D` | reflet lu selon la vue et **ajouté**, teinté par `SphereMapColor` |
| Gemmes | Pikachu Lady | `gemmes3D` | couleur de la pierre + reflet taillé selon la vue |
| Paupières | Pomdorochi, Superdofin, Chongjian | `paupieres3D` | deux planches (haut, bas) qui glissent sur l'œil nu (`UVScaleOffset2` et `4`) ; un décalage d'un tour complet vaut zéro |
| Points de lumière | Pokémon du Futur, lave de Méga-Heatran | `etoiles3D` | deux couches de points à des vitesses différentes, là où le matériau brille |
| Lueur au bord (`EnableFresnelEmission`) | Terapagos | `carapace3D` | la lueur ne sort qu'aux bords |
| Verre des écrans | Têtes-de-Fer | `verreFresnel3D` | transparent de face, opaque au bord |
| Lave qui coule | Primo-Groudon | `coulees3D` | texture qui défile dans les sillons |
| Bords qui défilent | Méga-Rayquaza | `defilements3D` | image de base en défilement continu |
| Brume montante | Méga-Ectoplasma | `brume3D` | bruit qui monte et s'efface |
| Surface qui ondule (`DisplacementMap`) | flammes de Violet et Z-A | `ondulations3D` | une texture qui défile déplace les sommets ; `coutures3D` garde la peau fermée aux coutures (Flâmigator) ; coupé pour Zorua et Zoroark de Hisui |
| **Occlusion ambiante** (`AOMap`, `OcclusionMap`) | maillages de Violet, Z-A et Arceus | `occlusion3D` | ombre douce des creux, peinte par le jeu (voir plus bas) |
| Œil projeté (3DS) | Paras, Aéromite | `oeilProjete3D` | masque lu selon la vue : la pupille suit la caméra |
| Couleurs animées (3DS) | Ultra-Necrozma, Zéblitz | `bascules3D` | passage d'une texture à l'autre, au fil de l'animation |
| Yeux, bouches, lumières | presque tous | `pistesTextures3D`, `textures3D` | planches de cases : on change de case d'un coup, sans glisser |
| Morceaux cachés | flammes, queues, ailes | `visibilite3D` | poids de déformation >= 0,5 = caché |
| Boucles du jeu | Suicune, Lokhlass Gigamax | `mouvement3D`, `bouclesVivantes3D` | `loop01` et `loop02` tournent sous toutes les animations |

## Occlusion ambiante (Écarlate/Violet, Légendes Z-A, Légendes Arceus)

Ces jeux peignent l'ombre douce des creux (sous le menton, entre les doigts, sous une crête) dans une texture à part : `AOMap` pour Violet et Arceus, `OcclusionMap` pour Z-A. Le convertisseur la range dans `textures_jeu`, et `occlusion3D` la pose sur la matière :

```
lumière ambiante = lumière ambiante * (1 + OcclusionStrength * (rouge(AO) - 1))
```

- Seul le canal rouge sert ; il se lit en linéaire, avec les mêmes coordonnées que la couleur de base.
- Elle n'assombrit que la lumière ambiante, pas celle du soleil. L'effet est donc discret.
- Elle concerne les 324 modèles dont le maillage vient de ces trois jeux. La case « Occlusion ambiante » permet de comparer avec et sans.
- Dans Violet et Arceus, aucun réglage de force n'a été trouvé : 1 par défaut.

## Téracristal

- **Lustre** : couronne, cœur et bijou de chaque type (`convertir_lustres_tera.py`). Sa place, son angle et sa taille viennent des fiches du jeu (`world/data/gem`), transposées sur le squelette de chaque modèle (`placer_lustres.py`). Sans fiche, la page mesure la tête. Fonctions : `tera3D`, `ficheLustre3D`, `majLustre3D`.
- **Peau** : `materiauTera3D`, traduite du shader du jeu (`pokemon_effect`, matériaux `jewel_mNN`) : une couche de facettes par-dessus le Pokémon, dont chacune décale l'image de ce qui est derrière, avec une lueur de la couleur du type. Les 19 matériaux ne diffèrent que par cette lueur. Le halo autour du modèle est fait par `renduTera3D`, à appeler à la place de `renderer.render`. 
- **Sol et particules** : lumière et éclats arc-en-ciel au sol (`solTera3D`), bulles, pierres ou étincelles de chaque type, étoiles du lustre (`poseTeraFx`, `majTeraFx`). Réglages du jeu (`effect/battle_ej/ej_NN`), convertis par `convertir_effets_tera.py`.
- **Limite** : la texture de facettes du jeu n'a pas été retrouvée ; `facettes_nrm.png` est fabriquée par le convertisseur.
- **Ogerpon** : ses quatre masques sont des modèles à part (`masqueTeraOgerpon3D`). La couleur de sa cape n'est dans aucun fichier : elle est recalculée.
- **Lustre Stellaire** : il vient d'un autre effet que les 18 autres.

## Dynamax

- **Nuage** : modèle et animation d'Épée (`convertir_nuage_dynamax.py`), accrochés à l'os `EffGcloud01`, sinon à la tête. Fonctions : `cbtNuage`, `cbtAnimeNuage`.
- **Matière** : `bord = pow(1 - n·v, 1,7)`, du rouge sombre au rouge vif ; bleu pour Sylveroy.
- **Taille** : Dynamax, réglages du jeu espèce par espèce (`nuage_dynamax.json`) ; Gigamax, champ 9 de la fiche `gpokemon` : os d'attache, décalage, taille, et un drapeau « taille fixe » (l'anneau ne grandit pas avec le Pokémon). Échelle commune : `CBT_NUAGE_ECHELLE`.
- **Peau** : lueur sur les bords, ombre bleutée au-dessus, trait de contour et éclairs qui courent sur le corps (`cbtAuraDynamax`, `energieDynamax`), d'après le shader d'Épée ; la lueur et le contour sont calés sur des captures. Rouge pour tous, **bleue pour Sylveroy**.

## Limites connues

- Flammes de Violet, Z-A et Arceus : vitesse réglée à l'œil.
- Flammes de la 3DS : figées.
- Une quinzaine de modèles de Z-A ont un 6e calque de couleur encore ignoré.
- La séquence de téracristallisation (orbe, explosion) n'est pas incluse, seulement les effets permanents.

## Lumière par défaut

Ombres douces, calées à l'œil sur une vidéo de Pokémon Violet : le dessous du modèle reste clair.

```js
new THREE.HemisphereLight(0xffffff, 0xb4bcc4, 2.1)   // ciel, sol, force
new THREE.DirectionalLight(0xffffff, 1.5)             // placé en (-2, 4, 3)
```
