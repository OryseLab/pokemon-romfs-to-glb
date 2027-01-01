# Méthode : comment les modèles ont été corrigés et ajustés

**Français** | [English](METHODE.en.md)

*Par Oryse, janvier 2027*

*Ce document explique la démarche. Les formats de fichiers sont détaillés dans [RECETTE_CONVERSION.txt](RECETTE_CONVERSION.txt), les calculs de rendu dans [SHADERS.md](SHADERS.md).*

## Résumé

Les modèles 3D d'un même Pokémon diffèrent d'un jeu à l'autre : l'un a le plus beau maillage, l'autre les animations les plus riches. Nous les avons réunis dans une bibliothèque de **1552 modèles** (1025 espèces et leurs formes), à partir de sept jeux, sans modifier la géométrie. Le mouvement est traduit d'un squelette à l'autre par trois calculs concurrents. Un programme compare chaque résultat au jeu d'origine et garde le meilleur. Sur **1038 transferts mesurés**, l'écart médian passe de **10,9 à 2,0 millièmes** de la taille du Pokémon. Les défauts que cette mesure ne voit pas (yeux, couleurs, flammes) ont été repérés à l'œil, puis corrigés par des règles écrites dans le convertisseur : **151 modèles** ont au moins une règle à leur nom.

## 1. Le problème

Un fichier `.glb` décrit une forme, des os, des textures fixes et des mouvements d'os. Un modèle de jeu contient davantage. Trois difficultés en découlent :

1. **Les squelettes ne correspondent pas.** Os renommés, ajoutés ou déplacés, pose de repos différente.
2. **Les matières sont calculées en direct.** Flammes, gaz, cristal et paupières dépendent du temps ou de la caméra. Une conversion simple les fige ou les perd.
3. **Une erreur peut passer inaperçue.** Un fichier s'ouvre sans message d'erreur et montre pourtant une mâchoire ouverte ou un œil vide.

## 2. Les sources

| Jeu | Maillages retenus | Animations principales |
|---|---:|---:|
| Diamant Étincelant / Perle Scintillante | 621 | 70 |
| Épée / Bouclier | 512 | 151 |
| Légendes Z-A | 172 | 589 |
| Écarlate / Violet | 118 | 651 |
| Ultra-Soleil / Ultra-Lune | 89 | 3 |
| Légendes Arceus | 34 | 82 |
| Saphir Alpha (Pikachu Cosplayeur) | 6 | 6 |
| **Total** | **1552** | **1552** |

Le choix du jeu, Pokémon par Pokémon, est dans un tableau Excel modifiable (`ROMS/biblio-animation/`). La bibliothèque contient environ 109 000 animations.

Écarlate et Violet ont des textures plus réalistes que le reste de la série. Leurs modèles tranchent un peu à côté des autres : nous avons donc préféré d'autres sources quand elles existaient.

## 3. La démarche

```mermaid
flowchart LR
  A[Fichiers du jeu] --> B[Conversion<br>jeu par jeu]
  B --> C[Choix du maillage<br>et des animations]
  C --> D[Relier les os]
  D --> E[3 calculs<br>du mouvement]
  E --> F{Mesure contre<br>le jeu d'origine}
  F --> G[Règles de<br>correction]
  G --> H[Contrôle à l'œil]
  H -- défaut --> I[Chercher la cause<br>dans les fichiers du jeu]
  I --> G
```

### 3.1 Trois principes

- **La géométrie n'est jamais modifiée**, simplifiée ni déplacée.
- **Aucun `.glb` n'est retouché à la main.** Un défaut se corrige dans le convertisseur, puis le modèle est refabriqué. Toute correction est donc reproductible.
- **Les données du jeu d'abord.** On cherche la valeur dans les fichiers avant de régler quoi que ce soit à l'œil. Ce qui reste réglé à l'œil est signalé (partie 7).

### 3.2 Relier les os

Les os sont reliés par leur nom, puis leur **position** est vérifiée. C'est nécessaire : d'un jeu à l'autre, des os gardent le même nom mais changent de place. `FeelerB` de Diamant/Perle se trouve là où Violet place `feeler_e`.

Si au moins 60 % des os de la peau se superposent entre les deux jeux, un os mal placé reçoit l'os source situé au même endroit. En cas d'égalité, on compare dans l'ordre : les os qu'il porte, son numéro, puis la ressemblance des noms. Au moins un os a été relié autrement que par son nom de départ dans 171 modèles.

### 3.3 Traduire le mouvement : trois calculs

**Local.** Chaque os reprend la rotation de l'os source, ramenée à sa propre pose de repos :

$$R_c(t) = R_c^0 \, (R_s^0)^{-1} \, R_s(t)$$

**Peau.** La peau de la cible subit la même déformation que celle de la source. C'est exact quand les deux modèles se superposent au repos :

$$M_c(t) = M_s(t) \, (M_s^0)^{-1} \, M_c^0$$

**Réaligné.** Pour les modèles resculptés (Tortank, Mackogneur), les membres sont d'abord tournés dans la pose de repos de la source, en gardant leurs longueurs.

*c : cible, s : source, 0 : pose de repos, R : rotation dans le repère de l'os, M : matrice de l'os dans le monde.*

### 3.4 Choisir par la mesure

Pour chaque modèle, les trois calculs sont joués sur un maximum de six animations (attente, attente de combat, marche, deux attaques, cri), à trois instants chacune. On mesure la distance moyenne entre la peau obtenue et celle du jeu d'origine :

$$E = \frac{1000}{H} \cdot \operatorname{moyenne}_{p} \; \min_{q} \lVert p - q \rVert$$

*p : points de la cible, q : points de la source, H : plus grande dimension de la cible au repos.*

Le calcul local sert de référence. Il n'est remplacé que si un autre fait **nettement** mieux, afin de ne pas changer un modèle pour un gain insignifiant. Code : `transfert_exact.py`, fonction `choisir`. L'écart de chaque modèle est écrit dans son fichier (`extras.transfert_animations`).

### 3.5 Retrouver les matières

Le convertisseur range dans le `.glb` les textures d'origine et les réglages du jeu. La visionneuse refait ensuite le calcul à chaque image. Nos sources, de la plus sûre à la moins sûre :

1. les réglages et animations contenus dans les fichiers du jeu ;
2. le programme graphique du jeu (shader), lu pour le Dynamax et le Téracristal ;
3. la comparaison avec les images officielles de Pokémon HOME et des vidéos du jeu.

### 3.6 Corriger un défaut

1. **Constater** : quel Pokémon, quelle animation, quel moment.
2. **Comparer** au modèle d'origine et à l'image HOME. Le défaut vient-il du fichier, du transfert ou de l'affichage ?
3. **Trouver la cause** dans les données du jeu.
4. **Écrire la correction au niveau le plus général possible** : convertisseur d'un jeu, transfert, affichage ; sinon, règle pour un Pokémon précis (`regles_correctifs.json`).
5. **Refabriquer** les seuls modèles touchés et contrôler.
6. **Noter** la cause et la correction dans un journal, avec une copie de la version précédente.

## 4. Résultats

![Répartition de l'écart avant et après](ecarts_transfert.svg)

| Écart E (millièmes de la taille) | Calcul local seul | Calcul retenu |
|---|---:|---:|
| Médiane | 10,9 | **2,0** |
| 75 % des modèles sont sous | 28,1 | **5,9** |
| 90 % des modèles sont sous | 47,0 | **9,7** |
| Modèles sous 1 | 122 | **422** |
| Modèles au-dessus de 20 | 344 | **31** |

*1038 transferts. Calcul retenu : peau 629, local 379, réaligné 30. Les 514 autres modèles n'ont pas de mesure : le plus souvent, maillage et animations viennent du même jeu.*

Une partie de cet écart ne vient pas du mouvement : deux modèles sculptés différemment ne se superposent pas, même immobiles. En retirant l'écart au repos, **le mouvement n'ajoute plus que 0,02 millième en médiane, contre 5,5 avec le calcul local seul**.

Sur les 31 modèles restés au-dessus de 20, 27 ont déjà presque tout leur écart au repos : les deux jeux n'ont pas sculpté ou posé le Pokémon de la même façon (Ponyta de Galar, Tadmorv d'Alola). Deux s'écartent nettement pendant le mouvement et restent à examiner : Voltorbe et Qwilfish de Hisui.

## 5. Trois exemples

**Une règle générale peut dégrader un modèle (Dimoclès).** Relier les os par leur position a réparé Mélancolux (44,7 → 0,2) et Gorythmic (32,2 → 2,5), mais a dégradé Dimoclès (18,1 → 31,9). Trois de ses os occupent le même point. Comparer aussi les os que chacun porte l'a ramené à 2,7. Depuis, une règle générale est contrôlée sur les modèles qu'elle change, pas seulement sur celui qui l'a motivée.

**Des dents devant la lèvre (Florizarre).** Sur le maillage de Diamant/Perle, trois os ferment la bouche. Les animations venues d'un autre jeu n'en pilotent qu'un. La règle `bouche_du_maillage` fait suivre les deux autres.

**Un lustre enfoncé dans la tête (Tortank Téracristal).** Le jeu donne la place du lustre pour son propre modèle. Nous la reportions selon la hauteur du corps, ce qui faussait la taille. Les deux têtes sont maintenant superposées. Un premier essai plaçait bien Tortank mais laissait flotter la couronne de Manaphy : la recherche s'arrêtait sur une mauvaise position. Elle part désormais de deux positions de départ.

## 6. Le quatuor de l'apocalypse

Fantominus, Sulfura, Sulfura de Galar et Smogogo. Quatre modèles sur 1552, et certainement ceux qui nous en ont fait le plus baver. Les premières sauvegardes « avant flammes » datent du 11 décembre 2026, « avant Fantominus » du 18 ; les dernières retouches du gaz, du 31. Entre les deux, chaque problème réglé en découvrait un autre.

Leur point commun : **ce que l'on voit dans le jeu n'est dessiné nulle part dans le fichier.** Une flamme ou un gaz y est un calcul entre plusieurs maillages, dont certains sont invisibles, et la pièce manquante est chaque fois rangée à un endroit inattendu.

### Fantominus : la boule

- **Ce qu'on voyait :** une boule lisse. C'était pourtant exactement ce que contenait le fichier.
- **La cause :** le jeu ne dessine jamais le maillage `SmokeMask`. Il s'en sert comme d'un pochoir, et la boule `SmokeCore` n'apparaît qu'à travers lui.
- **Le piège :** les bouffées sont des panneaux d'un centimètre, que le jeu agrandit face à la caméra. Leur taille est cachée dans la *couleur* des sommets. Il a fallu lire le shader d'Épée pour le comprendre.
- **Pour finir :** l'image du gaz se resserrait en un point aux deux bouts de la boule. Elle est maintenant projetée par trois côtés.

### Sulfura : le feu qui cachait l'oiseau

- **Sur 3DS :** la flamme est faite d'un cœur vert olive et d'une enveloppe dessinée seulement là où se trouve le cœur. Sans ce pochoir, l'enveloppe entière recouvrait le corps de grandes ailes blanches.
- **Dans Épée et Diamant/Perle :** deux masques et deux bruits se combinent. Nous n'en lisions qu'un, figé.
- **Le mouvement :** il existait bien, dans les animations, sous forme de décalages de texture. Ses ailes alternent huit silhouettes, case par case. Avant de le trouver, la vitesse était réglée à la main.

### Sulfura de Galar : les mêmes flammes, à l'envers

- **Le sens :** tout ce qui marchait pour Sulfura défilait à l'envers, parce que ses coordonnées de texture sont tournées. Aucun sens commun ne pouvait convenir : il faut lire celui de chaque modèle.
- **La silhouette :** ses ailes utilisent le second jeu de coordonnées, pas le premier.
- **La couleur :** sa version chromatique gardait ses flammes roses. Le jeu range deux couleurs par matière, et notre fusion ne comparait que les images.
- **Les animations :** un seuil de sécurité trop strict l'avait aussi privé de celles de la 9e génération, avec 28 autres modèles.

### Smogogo : tout à la fois

- **Le gaz** de Fantominus, mais sur un corps à deux têtes.
- **Les os :** leurs noms sont décalés entre Diamant/Perle et Violet. La fumée partait de travers et la mâchoire entrait dans la bouche. C'est lui qui a imposé de vérifier la position des os (partie 3.2), ce qui a fait refabriquer environ 150 modèles.
- **Les volutes :** une boucle cachée de 13,3 secondes, jouée par-dessus toutes les autres animations.
- **Le dernier bug :** la fumée des bouches restait entre les deux têtes. La boucle la rallumait pendant que l'animation la cachait.
- **Et sa mesure reste moyenne :** 15,5 millièmes (93,4 au départ), dont 13,5 viennent déjà de la différence entre les deux modèles au repos.

**Ce qu'ils nous ont appris.** Quand un effet manque, il est presque toujours dans les fichiers : un maillage jamais dessiné, une couleur de sommet, un second jeu de coordonnées, une animation de fond. Une bonne partie des effets de [SHADERS.md](SHADERS.md) vient de là.

## 7. Ce qui vient du jeu, ce qui est réglé à l'œil

| Lu dans les fichiers du jeu | Réglé à l'œil |
|---|---|
| Maillages, squelettes, animations, textures | Lumière par défaut de la visionneuse |
| Mouvement des flammes d'Épée et de Diamant/Perle | Vitesse des flammes de Violet, Z-A et Arceus |
| Visibilité des morceaux, cases des yeux et des bouches | Teinte de quelques matières, comparées à HOME |
| Place des lustres pour les Pokémon présents dans Violet | Place des lustres pour les autres Pokémon |
| Nuage Dynamax : os, taille et hauteur | Ajustement du nuage pour quelques Gigamax |
| Lueur et réfraction du Téracristal | Dessin de ses facettes |
| Éclairs de la peau Dynamax | Lueur et contour de cette peau |

## 8. Limites

- **La mesure est partielle.** Elle porte sur 18 instants au plus par modèle et sur la peau seule. Elle ne voit ni les yeux, ni les couleurs, ni un os mal relié dont la peau glisse sur elle-même.
- **Le calcul est choisi et évalué avec la même mesure**, sur les mêmes instants. Les chiffres de la partie 4 sont donc un peu optimistes.
- **Les règles propres à un Pokémon sont appliquées après la mesure.** Leur effet n'est pas compris dans ces chiffres.
- **Le contrôle visuel n'est pas exhaustif** et dépend de la personne qui regarde. Tous les modèles n'ont pas été examinés dans toutes leurs animations.
- **Le résultat dépend des jeux présents.** Il manquera des modèles ou des animations si un jeu est absent.

## 9. Refaire ou vérifier

```
LANCER.bat tout 146          fabriquer un Pokémon
LANCER.bat voir              le regarder
python ROMS/outils/verifier_transfert.py ASSEMBLE.glb SOURCE.glb
```

La dernière commande remesure l'écart, animation par animation. Les deux fichiers à comparer sont nommés dans `extras.chimere`.

## 10. Comment ce travail a été mené

Le développement s'est fait par petits lots numérotés. Chacun est décrit dans un journal (symptôme, cause, fichiers touchés) avec une copie de la version précédente. Ce document est tiré de ce journal, du code et des mesures écrites dans les modèles.

Le choix des modèles, le repérage des défauts et la validation visuelle sont d'Oryse. Le code et la recherche des causes ont été réalisés avec l'aide de Claude, une IA d'Anthropic.
