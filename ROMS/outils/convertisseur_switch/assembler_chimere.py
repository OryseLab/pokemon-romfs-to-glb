# -*- coding: utf-8 -*-
# Bibliothèque « chimère », version 1 : un .glb par Pokémon (forme de base),
# assemblé selon plan_bibliotheque_chimere.xlsx (dans ROMS\biblio-animation\,
# ou à défaut à la racine du projet, son ancien emplacement).
#
# Pour chaque Pokémon, le plan dit dans quel jeu prendre :
#   - les polygones et les textures (avec le shiny, fusionné dans le même .glb) ;
#   - le squelette et les animations, transférés par transfert_animations.py
#     (os retrouvés par leur nom, ou à défaut par leur position).
# Toutes les animations sont gardées (aussi les doublons d'un jeu à l'autre)
# et renommées « JEU_nomenclature » : SV_nage_defaultwait01_loop,
# SV_terre_attack01, ZA_10400_attack01, USUM_combat_00, SWSH_ba10_waitA01.
# Le plan peut être modifié à la main dans Excel : ce script relit les colonnes
# « Polygones (maillage) » et « Animations » à chaque lancement.
#
# Règles ajoutées en v1.2 :
#   - Animations : celles du jeu du plan si c'est Z-A, Violet ou Légendes
#     Arceus ; sinon Z-A, puis Violet, puis Légendes Arceus (ex. Castorno,
#     absent de Z-A et de Violet) ; sinon celles du modèle lui-même.
#
# Version 1, limites connues :
#   - Perle Étincelante n'a pas encore de convertisseur. Quand le plan le
#     demande, on prend le même modèle dans Épée (identique pour les 322
#     Pokémon communs), sinon le modèle 7G. Le fichier le note dans l'index.
#   - Formes de base seulement (forme 0) ; les autres formes viendront ensuite.
#   - Pas encore de nuage Dynamax (on garde les repères EffGcloud01 des
#     modèles 8G qui les ont).
#
# Sortie : image\modeles_3d\final\chimere\NNNN_Nom.glb + index.json +
#          journal_chimere.txt. Les sources ne sont jamais modifiées ;
#          relancer ne refait que ce qui a changé (plan ou modèles sources).
import numpy as np
import hashlib
import json
import tempfile
import shutil
import os
import re
import sys
import traceback
import unicodedata
from memoire import tout_faire  # reprend un par un les modèles qui ont manqué de mémoire

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import fusion_shiny  # noqa: E402
import transfert_animations  # noqa: E402
import greffe  # noqa: E402
import correctifs  # noqa: E402  règles par Pokémon (regles_correctifs.json)
import regards
import compense  # os étirés entre deux clés
import glb  # noqa: E402

VERSION = 'chimere-v1.37'  # à augmenter pour tout refaire
JEUX = {'Perle Étincelante': 'bdsp', 'Épée/Bouclier': 'epee', 'Légendes Z-A': 'za',
        'Violet': 'violet', 'Ultra-Soleil/Lune': 'ul', 'Légendes Arceus': 'lpa'}
# abréviation du jeu, en tête du nom de chaque animation
ABREGE = {'za': 'ZA', 'violet': 'SV', 'epee': 'SWSH', 'ul': 'USUM', 'bdsp': 'BDSP',
          'lpa': 'LPA', 'rosa': 'ORAS'}  # rosa : Saphir Alpha (Pikachu Cosplayeur)
# Exceptions décidées à la main : n° du Pokédex -> jeu du maillage.
# Lugia et Ho-Oh : resculptés dans Violet. Sur l'ancien maillage, les ailes de Ho-Oh ne se courbaient
# plus, sa queue s'emmêlait et les doigts des ailes de Lugia restaient serrés.
EXCEPTIONS_MAILLAGE = {249: 'violet', 250: 'violet'}
# Flammes spectrales qui ondulent sans arrêt : boucle du jeu (animation, os des flammes)
FLAMMES_VIVANTES = {(157, 1): (r'loop01_loop$', r'hair|feeler')}
# Repli quand le maillage prévu est Perle Étincelante (pas encore convertie)
REPLI_BDSP = {390: 'violet', 391: 'violet', 392: 'violet'}
# Greffes (voir greffe.py) : n° du Pokédex -> morceaux pris dans un autre jeu.
# Cosmog et Cosmovum d'Épée n'ont pas les étoiles (shader d'écran, sans
# texture dans la ROM) ; Violet les a en vrais morceaux « eff_star ».
#   a_travers : étoiles dessinées par-dessus tout (non utilisé : les étoiles
#               de derrière apparaissaient aussi, en gros losanges blancs)
#   interieur : matériaux transparents qui entourent les étoiles
GREFFES = {
    789: {'jeu': 'violet', 'materiaux': ['eff_star'], 'interieur': ['BodyDOmoVco']},
    # Cosmovum : seulement les éclats « eff_star_b » ; « eff_star_a » donne les
    # lignes blanches, visibles seulement pendant les attaques.
    790: {'jeu': 'violet', 'materiaux': ['eff_star_b'], 'interieur': ['BodyCVco']},
}
# Pokémon pris directement dans Z-A (maillage ET animations, sans chimère) :
# exception voulue par l'utilisateur pour tous les Zygarde
DIRECT_ZA = {666, 669, 670, 671, 718}  # 669-671 : Flabebe, Floette, Florges Rouge (UL : animations cassees, texture rouge) ; 666 : Prismillon Blizzard pris en Ultra-Soleil (texture blanche), comme ses autres motifs
ATTENTE_PREFEREE = {1007: 'battlewait01_loop', 1008: 'battlewait01_loop'}
# Jeux sources d'animations, dans l'ordre de préférence
ORDRE_ANIMATIONS = ('za', 'violet', 'lpa')
# Écarlate/Violet : le 1er chiffre du code dit où est le Pokémon
# (vérifié avec l'inventaire de Pingoléon, Pikachu et Dracaufeu)
MILIEU_SV = {'0': 'terre', '1': 'nage', '2': 'vol'}
# animations « équivalentes » repérées à l'œil (même mouvement d'un jeu à
# l'autre), gardées toutes les deux mais indexées ensemble
EQUIVALENCES = os.path.join(ICI, 'equivalences_animations.json')


def nom_animation(jeu, nom):
    """« SV_nage_defaultwait01_loop », « SV_terre_attack01 », « ZA_10400_attack01 »,
    « USUM_combat_00 » : le jeu d'abord, puis la nomenclature."""
    m = re.match(r'^(\d)(\d{4})_(.+)$', nom)
    if jeu == 'violet':
        if m:
            milieu = MILIEU_SV.get(m.group(1), 'code' + m.group(1))
            return f'SV_{milieu}_{m.group(3)}'
        return f'SV_terre_{nom}'
    return f'{ABREGE[jeu]}_{nom}'


def renommer(g, jeu_modele, jeu_anim, n):
    """Renomme toutes les animations ; le nom d'origine reste dans les extras."""
    vus = set()
    noms = {}
    for i, a in enumerate(g.get('animations', [])):
        if a['name'] == 'nuage_dynamax':
            continue
        transf = 'transfert' in a.get('extras', {})
        jeu = a['extras']['reserve'] if a.get('extras', {}).get('reserve') else (jeu_anim if transf else jeu_modele)
        origine = a['name']
        nouveau = nom_animation(jeu, origine)
        if nouveau in vus:  # deux codes pour le même nom : on garde le code
            nouveau = f'{ABREGE[jeu]}_{origine}'
        vus.add(nouveau)
        a['name'] = nouveau
        a.setdefault('extras', {}).update({'jeu': ABREGE[jeu], 'nom_dans_le_jeu': origine})
        noms[(ABREGE[jeu], origine)] = (i, nouveau)
    # équivalences connues pour ce Pokémon
    try:
        eq = json.load(open(EQUIVALENCES, encoding='utf-8')).get(str(n), [])
    except Exception:
        eq = []
    groupes = []
    for groupe in eq:
        trouves = [noms[(j, o)][1] for j, o in (x.split(':', 1) for x in groupe) if (j, o) in noms]
        if len(trouves) > 1:
            groupes.append(trouves)
            for i_n in trouves:
                a = [x for x in g['animations'] if x['name'] == i_n][0]
                a['extras']['equivalentes'] = [x for x in trouves if x != i_n]
    if groupes:
        g.setdefault('extras', {})['animations_equivalentes'] = groupes


def lire_plan(chemin):
    import openpyxl
    ws = openpyxl.load_workbook(chemin, read_only=True, data_only=True)['Plan chimère']
    entete, plan = None, {}
    for ligne in ws.iter_rows(values_only=True):
        if entete is None:
            if ligne and ligne[0] == 'N°':
                entete = [str(c or '') for c in ligne]
            continue
        if not ligne or not isinstance(ligne[0], (int, float)):
            continue
        d = dict(zip(entete, ligne))
        plan[int(ligne[0])] = {'nom': d.get('Nom') or '', 'maillage': JEUX.get(d.get('Polygones (maillage)')),
                               'animations': JEUX.get(d.get('Animations'))}
    return plan


def nom_fichier(n, nom):
    """0025_Pikachu : lettres sans accents ni signes, pour tous les logiciels."""
    s = unicodedata.normalize('NFKD', nom).encode('ascii', 'ignore').decode()
    s = re.sub(r'[^A-Za-z0-9]+', '_', s).strip('_') or 'Pokemon'
    return '%04d_%s' % (n, s)


# Pseudo-forme des modèles FEMELLES (différence mâle/femelle : fleur de Florizarre, crête de
# Déflaisan...) : jamais une vraie forme, chimère à part « NNNN_Nom_femelle.glb ».
FEMELLE = 100


def sources(racine):
    """Fichiers .glb disponibles, par jeu : (n° du Pokédex, forme) -> (normal,
    shiny). Toutes les formes du jeu (régionales, méga-évolutions de Z-A...) ;
    une forme mâle/femelle différente n'est pas une forme (la 1re est gardée).
    Ultra-Soleil/Lune : forme de base seulement, ses numéros de fichiers mêlent
    formes et différences mâle/femelle sans table sûre pour les séparer."""
    import catalogue as af
    m3d = os.path.join(racine, 'image', 'modeles_3d')
    fichiers = {}        # contenu de chaque dossier, lu une seule fois
    dispo = {k: {} for k in ('epee', 'ul', 'violet', 'za', 'lpa', 'rosa', 'epee_gmax', 'bdsp')}

    def garde(jeu, n, base, forme=0, dossier=None):
        d = os.path.join(m3d, dossier or jeu)
        if d not in fichiers:
            fichiers[d] = set(os.listdir(d)) if os.path.isdir(d) else set()
        if base + '.glb' in fichiers[d] and (n, forme) not in dispo[jeu]:
            rare = base + '_rare.glb'
            dispo[jeu][(n, forme)] = (os.path.join(d, base + '.glb'), os.path.join(d, rare) if rare in fichiers[d] else None)
    cat, gmax = af.catalogue_epee(os.path.join(racine, 'ROMS', 'romfs-epee'))
    for paquet, (n, forme) in sorted((cat or {}).items()):
        garde('epee', n, paquet, forme)
    # Perle Étincelante (convertir_bdsp.py) : mêmes noms de paquets qu'Épée
    # (pm0479_11 = Motisma...), fichier « paquet_00 » ; les Pokémon absents
    # d'Épée (Simiabraz...) : n° et forme lus dans le nom pmNNNN_FF
    d_b = os.path.join(m3d, 'bdsp')
    if os.path.isdir(d_b):
        table_b = {p_: v_ for p_, v_ in (cat or {}).items()}
        for f in sorted(os.listdir(d_b)):
            if not (f.startswith('pm') and f.endswith('_00.glb')):
                continue
            paquet = f[:-len('_00.glb')]
            n_f = table_b.get(paquet)
            if paquet.endswith('_01') and n_f and n_f[1] == 0 and paquet[:-3] + '_00' in table_b:
                # le catalogue d'Épée range la femelle sous la forme 0 du mâle : elle passait pour un doublon et la
                # chimère prenait celle d'Épée. Les 52 vont maintenant avec leur mâle de Perle (31/12/2026).
                garde('bdsp', n_f[0], paquet + '_00', FEMELLE)
                continue
            if n_f is None:
                try:
                    n_f = (int(paquet[2:6]), int(paquet[7:9]))
                except ValueError:
                    continue
                # Numéros de paquets BDSP : _00 = forme de base (mâle), _01 =
                # FEMELLE (pas une forme : Méganium femelle prenait la place de
                # Méga-Méganium, forme 1 du Pokédex), _11, _12... = formes 0, 1...
                # (Zarbi A..?, Arceus Normal..Fée, capes de Cheniti, Sancoki
                # Orient...). _99 : paquet hors formes (Giratina), ignoré.
                if n_f[1] == 1:
                    garde('bdsp', n_f[0], paquet + '_00', FEMELLE)
                    continue
                if n_f[1] >= 90:
                    continue
                if n_f[1] >= 11:
                    n_f = (n_f[0], n_f[1] - 11)
            garde('bdsp', n_f[0], paquet + '_00', n_f[1])
    # Épée : son catalogue range la femelle (« _01 ») sous la même forme 0 que le mâle (« _00 ») :
    # Déflaisan, Florizarre... C'est elle.
    for paquet, (n, forme) in sorted((cat or {}).items()):
        if paquet.endswith('_01') and forme == 0 and (cat or {}).get(paquet[:-3] + '_00') == (n, 0):
            garde('epee', n, paquet, FEMELLE)
    # Gigamax d'Épée (2e catalogue) : chimères à part, fichiers « _gmax »
    for paquet, (n, forme) in sorted((gmax or {}).items()):
        garde('epee_gmax', n, paquet, forme, dossier='epee')
    # Pikachu Cosplayeur : seulement dans Saphir Alpha. Fichier du jeu ->
    # n° de forme du Pokédex (vérifié sur les rendus : _12 Rockeur ... _17
    # Cosplayeur sans costume).
    for f_jeu, forme in ((12, 11), (13, 12), (14, 13), (15, 14), (16, 15), (17, 10)):
        garde('rosa', 25, 'pm0025_%02d' % f_jeu, forme)
    for n in range(1, 808):
        garde('ul', n, 'pm%04d_00' % n)
    # Formes d'Ultra-Soleil/Lune vérifiées à la main (fichier -> forme du Pokédex) :
    # Amphinobi Sacha = pm0658_02 (textures « pm0725_13 »), forme 2 du Pokédex ;
    # aucun autre jeu ne l'a.
    garde('ul', 658, 'pm0658_02', 2)
    # Ultra-Necrozma (forme 3 du Pokédex) : seulement dans Ultra-Soleil/Lune,
    # fichier pm0800_03 (pm0800_01 Crinière du Couchant, _02 Ailes de l'Aurore)
    garde('ul', 800, 'pm0800_03', 3)
    # Morphéo : ses formes météo n'existent que dans Ultra-Soleil/Lune (Solaire _01, Eau de
    # Pluie _02, Blizzard _03 : formes 1 à 3 du Pokédex, même ordre que Showdown)
    for k in (1, 2, 3):
        garde('ul', 351, 'pm0351_%02d' % k, k)
    # Rattata et Rattatac d'Alola : aucun jeu Switch converti ne les a (_00 mâle, _01 femelle, _02 Alola)
    for n in (19, 20):
        garde('ul', n, 'pm%04d_02' % n, 1)
    # Vivaldaim et Haydaim : les quatre saisons ont le maillage d'Ultra-Soleil (Violet : animations seulement)
    for n in (585, 586):
        for k in (1, 2, 3):
            garde('ul', n, 'pm%04d_%02d' % (n, k), k)
    # Formes d'Ultra-Lune comparées une à une aux images de HOME (31/12/2026) : elles venaient de Violet ou de Z-A.
    # Racaillou, Gravalanch, Grolem, Tadmorv, Grotadmorv d'Alola ; Plumeline Pom-Pom, Hula, Buyō ; les 9 coupes de
    # Couafarel ; Meloetta Danse ; Hoopa Déchaîné ; Némélios femelle.
    for n, formes in ((74, 1), (75, 1), (76, 1), (88, 1), (89, 1), (648, 1), (720, 1), (741, 3), (676, 9)):
        for k in range(1, formes + 1):
            garde('ul', n, 'pm%04d_%02d' % (n, k), k)
    garde('ul', 668, 'pm0668_01', FEMELLE)
    # Coxy et Coxyclaque femelles (antennes et pattes différentes) : même source que leurs mâles
    for n in (165, 166):
        garde('ul', n, 'pm%04d_01' % n, FEMELLE)
    # Légendes Arceus : la table écrite par convertir_trinity.py donne le
    # n° du Pokédex de chaque dossier (pm0749_00_00 = Grelaçon n° 712...)
    corr = os.path.join(m3d, 'lpa', 'correspondance_pokedex.json')
    if os.path.exists(corr):
        table = json.load(open(corr, encoding='utf-8'))
        for d, v in sorted(table.items(), key=lambda x: (x[1]['forme'], x[1]['sexe'], x[0])):
            garde('lpa', v['pokedex'], d, v['forme'])
            if v['sexe'] == 1 and v['forme'] == 0:
                garde('lpa', v['pokedex'], d, FEMELLE)
    for jeu, dossier in (('violet', 'romfs-violet'), ('za', 'romfs-ZA')):
        try:
            c = af.catalogue(os.path.join(racine, 'ROMS', dossier))
        except Exception:
            c = {}
        # toutes les formes ; le mâle (sexe 0) avant la femelle
        for d, (n, forme, sexe) in sorted(c.items(), key=lambda x: (x[1][1], x[1][2], x[0])):
            garde(jeu, n, d, forme)
            if sexe == 1 and forme == 0:
                garde(jeu, n, d, FEMELLE)
    # Farfuret de Hisui femelle : femelle d'une FORME (FEMELLE + n° de forme), fichier « _f01_femelle »
    for jeu in ('violet', 'lpa'):
        garde(jeu, 215, 'pm0215_01_41', FEMELLE + 1)
    # Tapatoès Bleu, Jaune, Blanc : écrits par convertir_trinity.py (COULEURS)
    for k in range(1, 4):
        garde('violet', 931, 'pm1064_%02d_00' % (11 + k), k)
    # Météno : noyaux Orange à Violet (formes 8 à 13), écrits par convertir_trinity.py (COULEURS)
    for k in range(1, 7):
        garde('violet', 774, 'pm0824_%02d_00' % (12 + k), 7 + k)
    # Méga-Nigirigon : un seul modèle dans Z-A (pm1056_51, forme 3 Méga
    # Affalée) pour les trois formes Méga (4 Courbée, 5 Raide) ;
    # seule la disposition des trois Nigirigon change (POSES_FORMES)
    if (978, 3) in dispo.get('za', {}):
        for f_ in (4, 5):
            dispo['za'].setdefault((978, f_), dispo['za'][(978, 3)])
    return dispo


# Positions posées par le JEU et absentes du modèle comme des animations :
# Méga-Nigirigon, ses trois Nigirigon (racines root_waist_a/b/c) sur le
# plateau, le Nigirigon de la forme au centre. Calées sur les sprites HOME :
# [gauche-droite, avant-arrière, rotation autour de la verticale] (m, rad).
# Sans ça, ils restaient empilés au centre du plateau. Chacun dans sa case, entre les deux
# feuilles vertes (x = ±0,125), le museau vers l'avant : avant, ils étaient tournés de 70°.
POSES_FORMES = {
    (978, 3): {'a': (0.23, -0.05, 0.0), 'b': (0.0, 0.0, 0.0), 'c': (-0.23, 0.07, 0.0)},  # Méga Affalée
    (978, 4): {'b': (0.23, -0.05, 0.0), 'c': (0.0, 0.0, 0.0), 'a': (-0.23, 0.07, 0.0)},  # Méga Courbée
    (978, 5): {'c': (0.23, -0.05, 0.0), 'a': (0.0, 0.0, 0.0), 'b': (-0.23, 0.07, 0.0)},  # Méga Raide
}


def poser_racines(g, n, forme):
    """Écrit les positions de POSES_FORMES dans les nœuds root_waist_x. La
    taille du modèle est tournée de 90° autour de Z : x du monde -> -y de la
    racine, avant-arrière -> z, rotation verticale -> rotation autour de x."""
    import math
    for k, (x_, z_, r_) in POSES_FORMES.get((n, forme), {}).items():
        for nd in g.get('nodes', []):
            if nd.get('name') == 'root_waist_' + k:
                nd['translation'] = [0.0, -x_, z_]
                nd['rotation'] = [math.sin(r_ / 2), 0.0, 0.0, math.cos(r_ / 2)]


# Règles de l'utilisateur (31/12/2026)
# Paquets BDSP que le convertisseur refusait jusqu'au 30/12/2026 : leur chimère a été faite avec Épée quand Épée
# avait le modèle, et elle reste telle quelle. Les autres (ils venaient d'Ultra-Lune ou de Violet) passent à BDSP.
EPEE_GARDE = {123, 170, 171, 183, 184, 194, 212, 214, 239, 251, 290, 291, 329, 330, 347, 355, 415, 416, 442, 462,
              477, 484, 488}


def vient_de_hisui(dispo, n, forme):
    """Formes de Hisui (dossier « _41 »), Pokémon nés à Hisui (899 à 905), formes Originelles de Dialga et Palkia,
    (Capumain femelle : celui de Perle Étincelante, comme le mâle.)"""
    f = dispo.get('lpa', {}).get((n, forme))
    if not f:
        return False
    return (899 <= n <= 905 or (n, forme) in {(483, 1), (484, 1)}
            or os.path.basename(f[0]).endswith('_41.glb'))


def choisir(dispo, jeu, n, forme=0):
    """Source du maillage : le jeu demandé, avec le remplacement de la V1
    pour Perle Étincelante (pas encore de convertisseur)."""
    k = (n, forme)
    if vient_de_hisui(dispo, n, forme):
        return 'lpa', dispo['lpa'][k]
    if n in (585, 586) and k in dispo.get('ul', {}):
        return 'ul', dispo['ul'][k]
    if jeu == 'bdsp' and n in EPEE_GARDE and k in dispo.get('epee', {}):
        return 'epee', dispo['epee'][k]
    # Exception voulue par l'utilisateur : modèles de Z-A tels quels
    if n in DIRECT_ZA and k in dispo.get('za', {}):
        return 'za', dispo['za'][k]
    if exclusive_za(dispo, n, forme):
        return 'za', dispo['za'][k]  # Méga-Évolutions : modèle de Z-A (pas celui d'Ultra-Lune)
    if jeu == 'bdsp' and k in dispo.get('bdsp', {}):
        return 'bdsp', dispo['bdsp'][k]
    if jeu == 'bdsp':
        # Perle Étincelante pas encore convertie : repli choisi à la main pour
        # la lignée de Ouisticram. La flamme 7G (pochoir) sort rose pâle ; celle
        # de Violet a les vraies couleurs (jaune -> rouge) et ses animations
        # sont celles de Violet, sans transfert.
        prefere = REPLI_BDSP.get(n)
        if prefere and k in dispo.get(prefere, {}):
            return prefere, dispo[prefere][k]
        for repli in ('epee', 'ul', 'za', 'violet', 'lpa', 'rosa'):
            if k in dispo[repli]:
                return repli, dispo[repli][k]
        return None, None
    if jeu and k in dispo.get(jeu, {}):
        return jeu, dispo[jeu][k]
    for repli in ('epee', 'ul', 'za', 'violet', 'lpa', 'rosa'):  # jeu demandé pas encore converti
        if k in dispo[repli]:
            return repli, dispo[repli][k]
    return None, None


def exclusive_za(dispo, n, forme):
    """Forme qui n'existe que dans Légendes Z-A : les Méga-Évolutions (et les autres formes
    propres à Z-A). Leur squelette est celui de Z-A : les animations d'Épée, de BDSP ou de
    Violet (transfert ou réserve) le déforment. Elles gardent leurs animations de Z-A."""
    if not forme or (n, forme) not in dispo.get('za', {}) or (n, forme) in dispo.get('ul', {}):
        return False                                       # « ul » : seulement des formes vérifiées à la main (sources)
    # Ultra-Soleil/Lune et ROSA ont aussi des Méga (anciens modèles) : seuls comptent les jeux
    # modernes sans Méga ; une forme absente de tous ceux-là est une forme de Z-A
    return not any((n, forme) in dispo.get(j, {}) for j in ('epee', 'violet', 'bdsp', 'lpa'))


def choisir_animations(dispo, ja, jeu_m, n, forme=0):
    """Jeu et fichier des animations à transférer, ou None pour garder celles
    du modèle. Le jeu du plan d'abord s'il fait partie des sources
    d'animations, puis Z-A, Violet et Légendes Arceus."""
    # Pikachu Cosplayeur (Saphir Alpha) : ses os n'ont aucune pose de repos
    # dans le fichier (positions et liaisons nulles), le transfert ne peut pas
    # placer les articulations -> Catcheur tassé. Il garde ses animations.
    if n == 25 and 10 <= forme <= 15:
        return None
    # Ultra-Necrozma : corps de dragon, aucun autre jeu ne l'a ; les animations
    # de Necrozma (Violet) ne vont pas sur ce squelette -> celles d'Ultra-Lune
    if n == 800 and forme == 3:
        return None
    if n in DIRECT_ZA and (n, forme) in dispo.get('za', {}):
        return None  # Zygarde : ses propres animations de Z-A
    if exclusive_za(dispo, n, forme):
        return None  # Méga-Évolutions : leurs propres animations de Z-A, rien d'autre
    ordre = ([ja] if ja in ORDRE_ANIMATIONS else []) + [j for j in ORDRE_ANIMATIONS if j != ja]
    # les animations de la même forme d'abord, sinon celles de la forme de base
    for k in ((n, forme), (n, 0)) if forme else ((n, 0),):
        for j in ordre:
            if k in dispo.get(j, {}):
                if j == jeu_m and k == (n, forme):
                    return None
                return (j, dispo[j][k][0])
    return None


def choisir_reserve(dispo, n, forme):
    """Réserve d'animations de Perle Étincelante ou d'Épée (demande du
    23/12/2026) : toute chimère du n° 1 au n° 493, formes comprises (Zarbi,
    Méga-Évolutions, formes régionales...), doit en avoir, pour le moteur de
    combat (gestes d'Épée et de BDSP). Même forme d'abord, sinon la forme de
    base ; BDSP avant Épée. Utilisée par faire() seulement si la chimère n'a
    encore aucune animation de ces deux jeux."""
    if n > 493 or exclusive_za(dispo, n, forme):
        return None  # Méga-Évolutions : pas de réserve d'Épée ou de BDSP (autre squelette)
    for k in ((n, forme), (n, 0)) if forme else ((n, 0),):
        for j in ('bdsp', 'epee'):
            if k in dispo.get(j, {}):
                return (j, dispo[j][k][0])
    return None


TAILLE_COMPOSANTE = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
NB_COMPOSANTES = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def donneur_animations_bdsp(a):
    """Dans BDSP, seule la 1re forme d'une espèce porte les animations : les
    autres paquets (Doduo femelle pm0084_01, types d'Arceus pm0493_12..28,
    capes de Cheniti, Giratina f99...) ont le MÊME squelette mais aucune
    animation. Renvoie le paquet de la même espèce, au squelette identique
    (mêmes noms d'os), qui en a ; None sinon."""
    import glob
    m = re.match(r'(pm\d{4})_', os.path.basename(a))
    if not m:
        return None
    def squelette(g_):
        # noms des os des skins : les noms de maillage changent d'une forme
        # à l'autre (pm0084_00_00 / pm0084_01_00), pas ceux des os
        return sorted({g_['nodes'][j].get('name', '') for s in g_.get('skins', []) for j in s['joints']})
    g_a, _ = glb.lire(a)
    os_a = squelette(g_a)
    # le squelette d'une forme peut différer en partie (capes de Cheniti,
    # Cheniselle, Sancoki/Tritosor Mer Orient, Roserade femelle : cheveux,
    # antennes, oreilles propres à la forme) : on garde le paquet qui couvre
    # le plus d'os de la forme, s'il en couvre au moins 40 %. Le corps est
    # animé ; les os propres à la forme restent dans leur pose de repos.
    meilleur, couvert, meilleur_taux = None, 0.4, 0.0
    for c in sorted(glob.glob(os.path.join(os.path.dirname(a), m.group(1) + '_*_00.glb'))):
        if c == a:
            continue
        g_c, _ = glb.lire(c)
        if not (g_c.get('animations') and os_a):
            continue
        taux = len(set(os_a) & set(squelette(g_c))) / len(os_a)
        if taux >= couvert and (meilleur is None or taux > meilleur_taux):
            meilleur, meilleur_taux = c, taux
    return meilleur


def sans_paquet(nom):
    """« pm0186_01_00_TongueASkin » -> « TongueASkin » : le même morceau chez le mâle et la femelle."""
    return re.sub(r'^pm\d{4}_\d\d_\d\d_', '', nom or '')


def morceaux_caches(chemin, donneur):
    """Le jeu cache certains morceaux selon l'animation (ailes ouvertes ou repliées d'Étourmi, langue de Tarpaud, flammes de
    Braségali). Dans le .glb, c'est une déformation qui ramasse le morceau sur son os (vers_glb.py). Le convertisseur la
    déduit des animations ; les paquets femelles n'en ont pas, et tout restait affiché à la fois. On la refait ici
    d'après le mâle. La géométrie n'est pas touchée."""
    g, binaire = glb.lire(chemin)
    gd, _bd = glb.lire(donneur)
    caches = {}
    for x in gd['nodes']:
        me = gd['meshes'][x['mesh']] if 'mesh' in x else None
        if me and any('targets' in p for p in me['primitives']):
            caches[sans_paquet(x.get('name'))] = list(x.get('weights') or me.get('weights') or [0.0])
    types = {5121: 'u1', 5123: '<u2', 5125: '<u4', 5126: '<f4'}

    def lis(i):
        ac = g['accessors'][i]
        bv = g['bufferViews'][ac['bufferView']]
        nb, d = NB_COMPOSANTES[ac['type']], bv.get('byteOffset', 0) + ac.get('byteOffset', 0)
        t = np.dtype(types[ac['componentType']])
        assert bv.get('byteStride', nb * t.itemsize) == nb * t.itemsize
        x_ = np.frombuffer(bytes(binaire[d:d + ac['count'] * nb * t.itemsize]), t).reshape(ac['count'], nb)
        return x_.astype(np.float64) / np.iinfo(t).max if ac.get('normalized') else x_
    faits = 0
    for x in g['nodes']:
        if 'mesh' not in x or 'skin' not in x or sans_paquet(x.get('name')) not in caches:
            continue
        me = g['meshes'][x['mesh']]
        if any('targets' in p for p in me['primitives']):
            continue
        ibm = lis(g['skins'][x['skin']]['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
        origines, deja = np.linalg.inv(ibm)[:, :3, 3], {}
        for p in me['primitives']:
            at = p['attributes']
            if at['POSITION'] not in deja:
                pos, jj = lis(at['POSITION']), lis(at['JOINTS_0']).astype(int)
                dom = jj[np.arange(len(jj)), lis(at['WEIGHTS_0']).argmax(1)]
                delta = (origines[dom] - pos).astype('<f4')
                glb.aligner(binaire)
                g['bufferViews'].append({'buffer': 0, 'byteOffset': len(binaire), 'byteLength': delta.nbytes})
                binaire.extend(delta.tobytes())
                g['accessors'].append({'bufferView': len(g['bufferViews']) - 1, 'componentType': 5126, 'count': len(delta), 'type': 'VEC3',
                                       'min': [float(k) for k in delta.min(0)], 'max': [float(k) for k in delta.max(0)]})
                deja[at['POSITION']] = len(g['accessors']) - 1
            p['targets'] = [{'POSITION': deja[at['POSITION']]}]
        me['weights'] = caches[sans_paquet(x.get('name'))]
        faits += 1
    if faits:
        glb.ecrire(chemin, g, binaire, accents=True)
    return faits


def copier_animations(chemin_cible, chemin_donneur):
    """Copie les animations du donneur (même squelette) dans la cible : les
    données des pistes sont recopiées dans le binaire de la cible et les os
    retrouvés par leur nom. La géométrie n'est pas touchée."""
    g, binaire = glb.lire(chemin_cible)
    gd, bd = glb.lire(chemin_donneur)
    par_nom = {sans_paquet(x.get('name', '')): i for i, x in enumerate(g.get('nodes', []))}
    g.setdefault('accessors', []); g.setdefault('bufferViews', [])

    def recopier(i_acc):
        ac = dict(gd['accessors'][i_acc])
        bv = gd['bufferViews'][ac['bufferView']]
        debut = bv.get('byteOffset', 0) + ac.get('byteOffset', 0)
        long_ = ac['count'] * NB_COMPOSANTES[ac['type']] * TAILLE_COMPOSANTE[ac['componentType']]
        glb.aligner(binaire)
        g['bufferViews'].append({'buffer': 0, 'byteOffset': len(binaire), 'byteLength': long_})
        binaire.extend(bd[debut:debut + long_])
        ac['bufferView'] = len(g['bufferViews']) - 1
        ac.pop('byteOffset', None)
        g['accessors'].append(ac)
        return len(g['accessors']) - 1

    nouvelles = []
    for an in gd.get('animations', []):
        samplers, canaux = [], []
        for c in an['channels']:
            nom_os = sans_paquet(gd['nodes'][c['target']['node']].get('name', ''))
            if nom_os not in par_nom:
                continue
            s = an['samplers'][c['sampler']]
            samplers.append(dict(s, input=recopier(s['input']), output=recopier(s['output'])))
            canaux.append({'sampler': len(samplers) - 1,
                           'target': dict(c['target'], node=par_nom[nom_os])})
        if canaux:
            nouvelles.append(dict(an, samplers=samplers, channels=canaux))
    g['animations'] = g.get('animations', []) + nouvelles
    glb.ecrire(chemin_cible, g, binaire, accents=True)
    return len(nouvelles)


RACINE_ = os.path.dirname(os.path.dirname(os.path.dirname(ICI)))


def recette_de(modele, jeu_m, anim, sources_):
    """Ce qui fabrique un modèle : ses fichiers sources, ses règles et VERSION. Si rien n'a changé, il n'est pas refait."""
    x = [VERSION, jeu_m, anim[0] if anim else None, correctifs.regles_de(modele),
         [[os.path.basename(f), os.path.getsize(f), int(os.path.getmtime(f))] for f in sources_]]
    return hashlib.md5(json.dumps(x, sort_keys=True).encode()).hexdigest()


def etat_de(sortie):
    """extras.chimere d'un modèle déjà fait, ou {}."""
    try:
        return glb.description(sortie)['extras']['chimere']
    except Exception:
        return {}


def chromatique_du_male(jeu_m, a, b=None):
    """Femelles de Perle Étincelante : leur paquet n'a pas de version chromatique, mais leurs images sont celles du
    mâle. On leur donne donc les images chromatiques du mâle, matériau par matériau (même nom, même image).
    Une partie a un paquet chromatique (b), mais avec ses seules images propres : les images communes y sont restées
    normales (ventre vert de Tarpaud chromatique). On part alors de lui et on complète de la même façon."""
    m = re.match(r'(pm\d{4})_01_00\.glb$', os.path.basename(a))
    if jeu_m != 'bdsp' or not m:
        return None
    male, rare = (os.path.join(os.path.dirname(a), m.group(1) + x) for x in ('_00_00.glb', '_00_00_rare.glb'))
    if not (os.path.exists(male) and os.path.exists(rare)):
        return None
    g, binaire = glb.lire(b or a)
    gm, bm = glb.lire(male)
    gr, br = glb.lire(rare)
    if fusion_shiny.structure(gm) != fusion_shiny.structure(gr):
        return None
    par_nom = {x.get('name'): (x, y) for x, y in zip(gm['materials'], gr['materials'])}
    binaire, nouvelles, pareils = bytearray(binaire), {}, 0
    for mt in g['materials']:
        if mt.get('name') not in par_nom:
            continue
        x, y = par_nom[mt['name']]
        rm, rr, avant = dict(fusion_shiny._textures_materiau(x)), dict(fusion_shiny._textures_materiau(y)), pareils
        for chemin, ref in fusion_shiny._textures_materiau(mt):
            if chemin not in rm or chemin not in rr:
                continue
            i = g['textures'][ref['index']]['source']
            if fusion_shiny._octets_image(g, binaire, i) != fusion_shiny._octets_image(gm, bm, gm['textures'][rm[chemin]['index']]['source']):
                continue
            pareils += 1
            ir = gr['textures'][rr[chemin]['index']]['source']
            if ir not in nouvelles:
                o = fusion_shiny._octets_image(gr, br, ir)
                binaire += b'\0' * (-len(binaire) % 4)
                g['bufferViews'].append({'buffer': 0, 'byteOffset': len(binaire), 'byteLength': len(o)})
                binaire += o
                g['images'].append(dict(gr['images'][ir], bufferView=len(g['bufferViews']) - 1))
                nouvelles[ir] = len(g['images']) - 1
            g['textures'].append(dict(g['textures'][ref['index']], source=nouvelles[ir]))
            ref['index'] = len(g['textures']) - 1
        for chemin, valeur in fusion_shiny._reglages(y).items():
            if valeur is not None and (not b or pareils > avant):
                cible = mt
                for k in chemin[:-1]:
                    cible = cible.setdefault(k, {})
                cible[chemin[-1]] = valeur
    return (g, binaire) if pareils else None


def faire(tache):
    n, nom, sortie, (jeu_m, (a, b)), anim, plan_mtime = tache[:6]
    gref = tache[6] if len(tache) > 6 else None  # (réglages, fichier source)
    reserve = tache[7] if len(tache) > 7 else None  # (jeu, fichier) : BDSP ou Épée
    try:
        sources_ = [a] + ([b] if b else []) + ([anim[1]] if anim else []) + ([gref[1]] if gref else []) + ([reserve[1]] if reserve else [])
        modele = os.path.basename(sortie)[:-4]
        recette = recette_de(modele, jeu_m, anim, sources_)
        deja = etat_de(sortie)
        if deja.get('recette') == recette:
            # déjà bon : seules les finitions sont reposées si leur calcul a changé (rapide)
            reg_, eti_ = deja.get('regards') != regards.VERSION, deja.get('compense') != compense.VERSION
            if reg_ or eti_:
                tmp = sortie + '.tmp'
                if reg_:
                    regards.poser(sortie, sources_, tmp)
                if eti_:
                    compense.poser(tmp if reg_ else sortie, tmp)
                os.replace(tmp, sortie)
            return os.path.basename(sortie), 'deja', None
        tmp = sortie + '.tmp'
        rare_male = chromatique_du_male(jeu_m, a, b)
        if b or rare_male:
            try:
                fusion_shiny.fusionner(a, b, tmp, rare_male)
            except ValueError:
                g, binaire = glb.lire(a)  # shiny incompatible : normal seul
                glb.ecrire(tmp, g, binaire, accents=True)
        else:
            g, binaire = glb.lire(a)
            glb.ecrire(tmp, g, binaire, accents=True)
        # Formes BDSP sans animations (voir donneur_animations_bdsp) : elles
        # reçoivent celles de la 1re forme, pour garder les animations du jeu
        # d'origine en plus des 9G, comme toutes les autres chimères (0002).
        if jeu_m == 'bdsp' and not glb.lire(tmp)[0].get('animations'):
            donneur = donneur_animations_bdsp(a)
            if donneur:
                morceaux_caches(tmp, donneur)
                copier_animations(tmp, donneur)
        # Textures animées en continu du jeu du maillage (Éthernatos : motif
        # de BodyC qui défile, animation « loop01 » d'Épée). Elles sont dans
        # les animations du maillage d'origine, que le transfert remplace par
        # celles d'un autre jeu : on les garde à part, dans les extras du
        # fichier, et la visionneuse les joue en permanence.
        permanentes = {}
        g0, _b0 = glb.lire(a)
        # défilements déjà rangés comme permanents par le convertisseur (flammes 3DS)
        for mat, piste in ((g0.get('extras') or {}).get('textures_animees_permanentes') or {}).items():
            permanentes.setdefault(mat, piste)
        for an in g0.get('animations', []):
            if 'loop' not in an.get('name', '').lower():
                continue
            for mat, piste in ((an.get('extras') or {}).get('expressions') or {}).items():
                permanentes.setdefault(mat, dict(piste, animation=an.get('name')))
        # yeux et bouche : jamais en continu (Grenousse, Croâporal, Rubombelle, Bombydou)
        permanentes = {m_: p_ for m_, p_ in permanentes.items()
                       if not any(x_ in m_.lower() for x_ in ('eye', 'iris', 'mouth'))}
        # Visage au repos : la case d'yeux et de bouche de l'attente du jeu du maillage (Mushana dort
        # les yeux fermés). Les animations d'un autre jeu n'ont pas ces consignes : sans ça, la
        # case n° 1 de la texture s'affichait.
        repos_visage = {}
        an_r = next((x for m_ in ('fi01_wait01', 'kw01_wait01', 'ba10_waitA01') for x in g0.get('animations', [])
                     if x.get('name', '').endswith(m_)), None)
        for mat, piste in (((an_r or {}).get('extras') or {}).get('expressions') or {}).items():
            if '#' not in mat and mat not in permanentes and piste.get('t'):
                d_ = [float((piste.get(k) or [0])[0]) for k in ('du', 'dv')]
                if max(map(abs, d_)) > 1e-3:
                    repos_visage[mat] = d_
        info = {}
        if anim:
            essai = os.path.join(tempfile.gettempdir(), 'chimere_%d_%d.glb' % (os.getpid(), n))
            taux, nb = transfert_animations.transferer(tmp, anim[1], essai, '')
            shutil.copyfile(essai, tmp)
            info = {'os_retrouves': round(taux * 100, 1), 'animations_transferees': nb}
        # Réserve BDSP / Épée (voir choisir_reserve) : ajoutée seulement si la
        # chimère n'a encore aucune animation de ces deux jeux (maillage de Z-A,
        # de Violet, de Légendes Arceus, d'Ultra-Lune, de Saphir Alpha, ou forme
        # sans animation). Les animations déjà là restent.
        if reserve:
            g_r, _b_r = glb.lire(tmp)
            jeux = {anim[0] if (anim and 'transfert' in a_.get('extras', {})) else jeu_m for a_ in g_r.get('animations', [])}
            j_r, f_r = reserve
            if not jeux & {'bdsp', 'epee'} and os.path.abspath(f_r) != os.path.abspath(a):
                if j_r == 'bdsp' and not glb.lire(f_r)[0].get('animations'):
                    f_r = donneur_animations_bdsp(f_r) or f_r  # forme BDSP sans animations : la 1re forme
                if glb.lire(f_r)[0].get('animations'):
                    essai_r = os.path.join(tempfile.gettempdir(), 'chimere_reserve_%d_%d.glb' % (os.getpid(), n))
                    taux_r, nb_r = transfert_animations.transferer(tmp, f_r, essai_r, '')
                    if nb_r:
                        g_e, b_e = glb.lire(essai_r)
                        source_r = os.path.basename(f_r)
                        for a_ in g_e.get('animations', []):
                            ex = a_.get('extras', {})
                            if (ex.get('transfert') or {}).get('source') == source_r:
                                ex['reserve'] = j_r
                        glb.ecrire(tmp, g_e, b_e, accents=True)
                        info.update({'reserve': ABREGE[j_r], 'reserve_os_retrouves': round(taux_r * 100, 1),
                                     'reserve_animations': nb_r})
        g, binaire = glb.lire(tmp)
        # annotations (annotations_affichage.json) : échelles animées ignorées
        # aussi dans les animations transférées (piques d'Armulys)
        annot = glb.annotations(os.path.basename(a)[:-4].replace('_rare', ''))
        pres = tuple(annot.get('echelles_ignorees', []))
        if pres:
            for an_ in g.get('animations', []):
                an_['channels'] = [c for c in an_['channels'] if not (
                    c['target'].get('path') == 'scale'
                    and g['nodes'][c['target']['node']].get('name', '').startswith(pres))]
        etats_du_jeu(g, g0, annot)
        if annot.get('etats'):
            deux_etats(g, binaire, annot['etats'], anim[1] if anim else None)
        m_f = re.search(r'_f(\d\d)\.glb$', sortie)
        poser_racines(g, n, int(m_f.group(1)) if m_f else 0)
        renommer(g, jeu_m, anim[0] if anim else jeu_m, n)
        if (n, int(m_f.group(1)) if m_f else 0) in FLAMMES_VIVANTES and 'gmax' not in sortie:
            binaire = flammes_vivantes(g, binaire, *FLAMMES_VIVANTES[(n, int(m_f.group(1)))])
        if n == 257:
            binaire = flammes_poignets(g, binaire)
        if n in YEUX_OUVERTS:
            binaire = ouvrir_yeux(g, binaire)
        # attente jouée en premier par la visionneuse : choix à la main pour les
        # Pokémon dont l'attente « normale » est une pose de repos couchée
        # (Koraidon, Miraidon : forme de balade)
        # 1re animation = une vraie attente. Quand celles du jeu d'origine passent devant (ordre
        # alphabétique : « ba01_landA01 »), le Pokémon entrait en boucle au lieu d'attendre
        # (Axoloto de Paldea et une trentaine de formes).
        A_ = g.get('animations') or []
        if A_ and not re.search(r'wait|_00$|loop', A_[0].get('name', '')):
            for motif in (r'terre_defaultwait01_loop$', r'defaultwait01_loop$', r'battlewait01_loop$',
                          r'kw01_wait01$', r'fi01_wait01$', r'ba10_waitA01$', r'wait'):
                k_ = next((i_ for i_, a_ in enumerate(A_) if re.search(motif, a_.get('name', ''))), None)
                if k_ is not None:
                    A_.insert(0, A_.pop(k_))
                    break
        pref = ATTENTE_PREFEREE.get(n)
        if pref and g.get('animations'):
            g['animations'].sort(key=lambda a_: pref not in a_.get('name', ''))
        g.setdefault('extras', {})['chimere'] = {
            'version': VERSION, 'pokedex': n, 'nom': nom,
            'maillage_et_textures': {'jeu': jeu_m, 'fichier': os.path.basename(a)},
            'squelette_et_animations': {'jeu': anim[0], 'fichier': os.path.basename(anim[1])} if anim else {'jeu': jeu_m}}
        g['extras'].pop('textures_animees_permanentes', None)
        if permanentes:
            g['extras']['textures_animees_permanentes'] = permanentes
        if repos_visage:
            g['extras']['visage_au_repos'] = repos_visage
        if gref:
            r_ = gref[0]
            g['extras']['greffe'] = greffe.greffer(g, binaire, gref[1], r_['materiaux'],
                                                   r_.get('interieur', ()), r_.get('a_travers', False))
            if n == 790:
                etoiles_filantes(g, gref[1], r_['materiaux'])
        g['extras']['chimere']['recette'] = recette
        glb.ecrire(tmp, g, binaire, accents=True)
        faites, ratees = correctifs.appliquer(tmp, modele, os.environ.get('CHIMERE_RACINE') or RACINE_)
        if faites:
            info['correctifs'] = faites
        if ratees:
            info['correctifs_rates'] = ratees
        # yeux et bouche des animations venues d'un autre jeu (regards.py)
        nb_ = regards.poser(tmp, sources_)
        if nb_:
            info['regards'] = nb_
        nb_ = compense.poser(tmp)
        if nb_:
            info['compense'] = nb_
        os.replace(tmp, sortie)
        return os.path.basename(sortie), 'ok', info
    except Exception:
        return os.path.basename(sortie), 'echec', traceback.format_exc()


def etoiles_filantes(g, violet, petites):
    """Cosmovum, attaques spéciales : les étoiles filantes (calque BodyStarVco d'Épée) coulent vers le
    noyau pendant que les petites étoiles (greffées de Violet) s'effacent. Épée donne l'opacité des
    premières ; pour les animations de Violet, c'est sa visibilité du morceau « star_mesh » qui la donne.
    Avant : les deux ensemble, et rien du tout dans les animations de Violet."""
    calque, fondu = 'BodyStarVco', 0.35
    gv, bv = glb.lire(violet)

    def lis(k):
        a = gv['accessors'][k]
        v = gv['bufferViews'][a['bufferView']]
        d = v.get('byteOffset', 0) + a.get('byteOffset', 0)
        return np.frombuffer(bytes(bv[d:d + 4 * a['count']]), '<f4')

    mats = [m for m in g['materials'] if any(m.get('name', '').startswith(p) for p in petites)]
    for m in mats:
        m.setdefault('extras', {})['opacite_au_repos'] = 1.0   # visibles hors de ces attaques
    depart = {'rangeattack02_loop': 0.0667, 'rangeattack02_end': 0.1167}   # suite du défilement (Violet)
    for an in g.get('animations', []):
        ex = an.setdefault('extras', {})
        nom = ex.get('nom_dans_le_jeu', '')
        if calque not in (ex.get('opacites') or {}) and 'rangeattack' in nom:
            src = next((a for a in gv.get('animations', []) if a.get('name', '').endswith(nom)), None)
            c = next((c for c in (src or {}).get('channels', []) if c['target']['path'] == 'weights'
                      and gv['nodes'][c['target']['node']].get('name', '').endswith('star_mesh_shape')), None) \
                or next((c for c in (src or {}).get('channels', []) if c['target']['path'] == 'weights'
                         and 'star_mesh' in gv['nodes'][c['target']['node']].get('name', '')), None)
            if c is None:
                continue
            sm = src['samplers'][c['sampler']]
            t_, v_ = lis(sm['input']), 1.0 - lis(sm['output'])   # poids 1 = caché
            fin = max(float(gv['accessors'][s_['input']].get('max', [0])[0]) for s_ in src['samplers'])
            T, V = [0.0], [float(v_[0])]
            for k in range(1, len(t_)):
                a_, b_ = (float(t_[k]), float(t_[k]) + fondu) if v_[k] > v_[k - 1] else (float(t_[k]) - fondu, float(t_[k]))
                T += [round(a_, 4), round(b_, 4)]
                V += [float(v_[k - 1]), float(v_[k])]
            d0 = depart.get(nom, 0.0)
            ex.setdefault('opacites', {})[calque] = {'t': T, 'v': V}
            ex.setdefault('expressions', {})[calque] = {'t': [0.0, round(fin, 4)], 'du': [-d0, round(-d0 - 0.1 * fin, 4)],
                                                        'dv': [-3 * d0, round(-3 * (d0 + 0.1 * fin), 4)]}   # échelle V = 3
        o = (ex.get('opacites') or {}).get(calque)
        if o:
            for m in mats:
                ex['opacites'][m['name']] = {'t': list(o['t']), 'v': [round(1.0 - x, 4) for x in o['v']]}


def etats_du_jeu(g, g0, annot):
    """Lueurs et 2e couche que le jeu du maillage allume en combat, données aux animations venues d'un
    autre jeu (elles n'ont pas ces consignes) : Xerneas (bois crème au combat, éteints au calme),
    Marshadow (texture noire et verte quand il attaque)."""
    par_fin = lambda fins: next((a for f in fins for a in g0.get('animations', []) if a.get('name', '').endswith(f)), None)
    combat, calme = par_fin(('ba10_waitA01',)), par_fin(('fi01_wait01', 'kw01_wait01'))
    colere = par_fin(('ba20_buturi01',)) if annot.get('couches_decalees') else None
    fixe = lambda p: {'t': [0.0], 'v': [float(p['v'][0])]}
    L = {k: {m: fixe(p) for m, p in (((a or {}).get('extras') or {}).get('lumieres') or {}).items() if p.get('v')}
         for k, a in (('combat', combat), ('calme', calme))}
    change = {m for m in L['combat'] if m in L['calme'] and abs(L['combat'][m]['v'][0] - L['calme'][m]['v'][0]) > 0.05}
    E = {m: p for m, p in (((colere or {}).get('extras') or {}).get('expressions') or {}).items()
         if m.split('#')[0] in annot.get('couches_decalees', {})}
    if not change and not E:
        return
    for an in g.get('animations', []):
        ex = an.setdefault('extras', {})
        if 'transfert' not in ex:
            continue
        nom = an.get('name', '')
        bat = re.search(r'battle|attack|charge|roar|damage|down|land|(^|_)ba\d', nom, re.I)
        if change and not ex.get('lumieres'):
            ex['lumieres'] = {m: L['combat' if bat else 'calme'][m] for m in change}
        if E and re.search(r'attack|roar|ba02|ba2[01]', nom, re.I):
            ex['expressions'] = dict(E, **(ex.get('expressions') or {}))


def deux_etats(g, binaire, E, source):
    """Xerneas : un seul modèle pour ses deux états. L'état de chaque animation d'un autre jeu se lit sur les
    bois que le jeu montre (simples = calme, déchaînés = allumés, les deux = passage de l'un à l'autre) et
    non sur son nom : « stun01 » ou « stepin01 » montraient les bois déchaînés éteints. Pendant loop01_start
    et loop01_end, la couleur suit la courbe du passage d'Épée. Taches du dos et lueur des bois : pistes de Z-A."""
    def lis(k):
        a = g['accessors'][k]
        v = g['bufferViews'][a['bufferView']]
        return np.frombuffer(binaire, '<f4', a['count'], v.get('byteOffset', 0) + a.get('byteOffset', 0))
    noeud = {n.get('name'): i for i, n in enumerate(g['nodes']) if 'mesh' in n}
    n_c, n_d = noeud.get(E['calme']), noeud.get(E['dechaine'])
    pistes = {}
    if source:
        g_s, _ = glb.lire(source)
        pistes = {a['name']: (a.get('extras') or {}).get('etats') or {} for a in g_s.get('animations', [])}
    corps = next((sorted(m for m, p in a['extras']['lumieres'].items() if min(p['v']) < 0.5) for a in g['animations']
                  if a['name'].endswith('fi01_wait01') and (a.get('extras') or {}).get('lumieres')), [])
    if n_c is None or n_d is None or not corps:
        return
    for an in g['animations']:
        ex = an.setdefault('extras', {})
        cache = {c['target']['node']: lis(an['samplers'][c['sampler']]['output']) for c in an['channels']
                 if c['target'].get('path') == 'weights'}
        if n_c not in cache or n_d not in cache:
            continue
        calme, dech = cache[n_c].max() < 0.5, cache[n_d].max() < 0.5
        fin = max(float(lis(an['samplers'][c['sampler']]['input'])[-1]) for c in an['channels'])
        nom = an['name']
        ex['etat'] = 'passage' if len(set(cache[n_c].round())) > 1 or (calme and dech) else 'dechaine' if dech else 'calme'
        if 'transfert' not in ex:
            # la longue transformation d'Épée (son nom est perdu) : bois éteints au début, allumés à la fin
            v = next((p['v'] for m, p in (ex.get('lumieres') or {}).items() if m in corps), [0])
            if v[0] < 0.5 < v[-1]:
                ex['vers'] = 'dechaine'
            continue
        if ex['etat'] == 'passage' and nom.endswith(('_start', '_end')):
            x = np.linspace(0, 1, 21)
            y = x * x * (3 - 2 * x)
            y = 1 - y if nom.endswith('_end') else y
            piste = {'t': [round(float(k * fin), 4) for k in x], 'v': [round(float(k), 4) for k in y]}
            ex['melange_calques'] = {m: piste for m in corps}
            ex['vers'] = 'calme' if nom.endswith('_end') else 'dechaine'
        else:
            piste = {'t': [0.0], 'v': [0.0 if ex['etat'] == 'calme' else 1.0]}
        ex['lumieres'] = {m: piste for m in corps}
        p = pistes.get(nom) or {}
        T = p.get('taches') or [[0.0, 0.0]]
        ex['opacites'] = {E['taches']: {'t': [a for a, _ in T], 'v': [b for _, b in T]}}
        if max(b for _, b in T) > 0.01:
            ex.setdefault('melange_calques', {})[E['bois']] = ex['opacites'][E['taches']]
            B = p.get('bois')
            if B:
                tt = sorted({a for k in ('u', 'v') for a, _ in B[k]})
                val = {k: np.interp(tt, [a for a, _ in B[k]], [b for _, b in B[k]]) for k in ('u', 'v')}
                ex['expressions'] = {E['bois'] + '#lumiere': {
                    't': tt, 'du': [round(float(B['u'][0][1] - q), 4) for q in val['u']],
                    'dv': [round(float(q - B['v'][0][1]), 4) for q in val['v']]}}


def flammes_vivantes(g, binaire, boucle, os_flammes):
    """Typhlosion de Hisui : le jeu ne montre ses flammes qu'en combat ; dans les animations calmes, leurs
    os restent dans la pose de construction (« T-pose »). Comme elles sont affichées en permanence, ces
    animations reçoivent la boucle de flammes du jeu, répétée un nombre entier de fois : aucun saut."""
    b = bytearray(binaire)

    def lis(k):
        a = g['accessors'][k]
        v = g['bufferViews'][a['bufferView']]
        n = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4}[a['type']]
        d = v.get('byteOffset', 0) + a.get('byteOffset', 0)
        return np.frombuffer(bytes(b[d:d + 4 * n * a['count']]), '<f4').reshape(-1, n).copy()

    def ajoute(x, typ, bornes=False):
        nonlocal b
        b += b'\0' * (-len(b) % 4)
        x = np.asarray(x, '<f4')
        g['bufferViews'].append({'buffer': 0, 'byteOffset': len(b), 'byteLength': x.nbytes})
        b += x.tobytes()
        acc = {'bufferView': len(g['bufferViews']) - 1, 'componentType': 5126, 'count': len(x), 'type': typ}
        if bornes:
            acc.update(min=[float(x.min())], max=[float(x.max())])
        g['accessors'].append(acc)
        return len(g['accessors']) - 1

    A = g.get('animations', [])
    src = next((a for a in A if re.search(boucle, a.get('name', ''))), None)
    if src is None:
        return binaire
    flamme = {i for i, n in enumerate(g['nodes']) if re.search(os_flammes, n.get('name', '')) and 'mesh' not in n}
    pistes = {}
    for c in src['channels']:
        if c['target'].get('node') in flamme and c['target']['path'] != 'weights':
            sm = src['samplers'][c['sampler']]
            pistes[(c['target']['node'], c['target']['path'])] = (lis(sm['input'])[:, 0], lis(sm['output']),
                                                                  sm.get('interpolation', 'LINEAR'))
    duree = max(t[-1] for t, _v, _i in pistes.values())
    for an in A:
        if an is src or re.search(r'eye\d|mouth\d|loop01', an.get('name', '')):
            continue
        fin, bouge = 0.0, False
        for c in an['channels']:
            sm = an['samplers'][c['sampler']]
            fin = max(fin, float(lis(sm['input']).max()))
            if c['target'].get('node') in flamme and c['target']['path'] == 'rotation':
                bouge = bouge or float(np.ptp(lis(sm['output']), 0).max()) > 1e-3
        if bouge or fin < 0.1:
            continue
        fois = max(1, round(fin / duree))
        k = fin / (fois * duree)
        an['channels'] = [c for c in an['channels'] if c['target'].get('node') not in flamme]
        cache = {}
        for (nd, chemin), (t, v, mode) in pistes.items():
            cle = (len(t), round(float(t[-1]), 4))
            if len(t) == 1:
                tt, vv = np.array([0.0]), v
            else:
                tt = np.concatenate([t[(0 if q == 0 else 1):] + q * duree for q in range(fois)]) * k
                vv = np.concatenate([v[(0 if q == 0 else 1):] for q in range(fois)])
            cle = tt.tobytes()
            if cle not in cache:
                cache[cle] = ajoute(tt, 'SCALAR', True)
            an['samplers'].append({'input': cache[cle], 'interpolation': mode,
                                   'output': ajoute(vv, 'VEC4' if chemin == 'rotation' else 'VEC3')})
            an['channels'].append({'sampler': len(an['samplers']) - 1, 'target': {'node': nd, 'path': chemin}})
    g['buffers'][0]['byteLength'] = len(b)
    return bytes(b)


YEUX_OUVERTS = (656, 657, 658)


def ouvrir_yeux(g, binaire):
    """Grenousse, Croâporal, Amphinobi : dans l'attente et la marche de Z-A, le jeu remplace l'œil par un
    œil à pupille en trait (morceau « EyeB »). La visionneuse montre le Pokémon comme HOME et comme les
    jeux en combat : pupille ovale. On ne touche qu'aux animations calmes ; sommeil, dégâts, attaques
    et clignements gardent les consignes du jeu."""
    quoi = {}
    for i, nd in enumerate(g['nodes']):
        nom = g['meshes'][nd['mesh']]['name'] if 'mesh' in nd else ''
        if 'EyeBSkin' in nom or 'IrisSkin' in nom:
            quoi[i] = 1.0 if 'EyeBSkin' in nom else 0.0
            if 'weights' in g['meshes'][nd['mesh']]:
                g['meshes'][nd['mesh']]['weights'] = [quoi[i]]
            if 'weights' in nd:
                nd['weights'] = [quoi[i]]
    binaire = bytearray(binaire)
    for an in g.get('animations', []):
        if not re.search(r'wait|idle|walk|run|turn|loop', an.get('name', ''), re.I) or \
                re.search(r'sleep|down|damage|rest|eat|attack|sick|hate|sad', an.get('name', ''), re.I):
            continue
        for c in an['channels']:
            if c['target'].get('path') != 'weights' or c['target'].get('node') not in quoi:
                continue
            smp = an['samplers'][c['sampler']]
            acc = g['accessors'][smp['output']]
            v = g['bufferViews'][acc['bufferView']]
            d = v.get('byteOffset', 0) + acc.get('byteOffset', 0)
            vals = np.frombuffer(bytes(binaire[d:d + 4 * acc['count']]), '<f4')
            if len(set(vals.tolist())) != 1 or vals[0] == quoi[c['target']['node']]:
                continue
            binaire += b'\0' * (-len(binaire) % 4)
            g['bufferViews'].append({'buffer': 0, 'byteOffset': len(binaire), 'byteLength': 4 * acc['count']})
            binaire += np.full(acc['count'], quoi[c['target']['node']], '<f4').tobytes()
            g['accessors'].append({'bufferView': len(g['bufferViews']) - 1, 'componentType': 5126,
                                   'count': acc['count'], 'type': 'SCALAR'})
            an['samplers'].append(dict(smp, output=len(g['accessors']) - 1))
            c['sampler'] = len(an['samplers']) - 1
    g['buffers'][0]['byteLength'] = len(binaire)
    return bytes(binaire)


def flammes_poignets(g, binaire):
    """Braségali : les flammes des poignets sont cachées au repos (comme HOME) et le jeu du maillage les
    allume pendant ses attaques. Les attaques venues de Z-A ne le disent pas : elles restaient éteintes."""
    noeuds = [i for i, nd in enumerate(g['nodes'])
              if 'mesh' in nd and 'FireMask' in g['meshes'][nd['mesh']]['name'] and 'weights' in g['meshes'][nd['mesh']]]
    if not noeuds:
        return binaire
    b = bytearray(binaire) + b'\0' * (-len(binaire) % 4)
    acc = len(g['accessors'])
    for vals in ([0.0], [0.0]):  # temps, poids (0 = visible)
        g['bufferViews'].append({'buffer': 0, 'byteOffset': len(b), 'byteLength': 4})
        b += np.array(vals, '<f4').tobytes()
        g['accessors'].append({'bufferView': len(g['bufferViews']) - 1, 'componentType': 5126, 'count': 1,
                               'type': 'SCALAR', 'min': vals, 'max': vals})
    for an in g.get('animations', []):
        if not re.search(r'attack|roar|angry', an.get('name', ''), re.I):
            continue
        deja = {c['target'].get('node') for c in an['channels'] if c['target'].get('path') == 'weights'}
        for i in noeuds:
            if i not in deja:
                an['samplers'].append({'input': acc, 'output': acc + 1, 'interpolation': 'STEP'})
                an['channels'].append({'sampler': len(an['samplers']) - 1, 'target': {'node': i, 'path': 'weights'}})
    g['buffers'][0]['byteLength'] = len(b)
    return bytes(b)


def main():
    racine = os.path.abspath(sys.argv[1])
    os.environ['CHIMERE_RACINE'] = racine  # lue par les processus de fabrication
    filtres = [int(x) for x in sys.argv[2:] if x.isdigit()]
    # le plan est rangé dans ROMS\biblio-animation ; l'ancien emplacement
    # (racine du projet) reste accepté
    essais = [os.path.join(racine, 'ROMS', 'biblio-animation', 'plan_bibliotheque_chimere.xlsx'),
              os.path.join(racine, 'plan_bibliotheque_chimere.xlsx')]
    chemin_plan = next((c for c in essais if os.path.exists(c)), None)
    if not chemin_plan:
        print('Plan introuvable :', ' ou '.join(essais))
        return 1
    print('Plan :', chemin_plan)
    plan = lire_plan(chemin_plan)
    print(f'Plan : {len(plan)} Pokemon. Recherche des modeles convertis...')
    dispo = sources(racine)
    print('  modeles disponibles : ' + ', '.join(f'{k} {len(v)}' for k, v in dispo.items()))
    sortie_dir = os.path.join(racine, 'image', 'modeles_3d', 'final', 'chimere')
    os.makedirs(sortie_dir, exist_ok=True)
    plan_mtime = os.path.getmtime(chemin_plan)
    taches, index, manquants = [], {}, []
    formes_de = {}
    for nom_jeu, jeu_ in dispo.items():
        if nom_jeu == 'epee_gmax':
            continue
        for (n_, f_) in jeu_:
            formes_de.setdefault(n_, set()).add(f_)
    for n, p in sorted(plan.items()):
        if filtres and n not in filtres:
            continue
        jeu_prevu = EXCEPTIONS_MAILLAGE.get(n, p['maillage'])
        for forme in sorted(formes_de.get(n, {0}) | {0}):
            jeu_m, fichiers = choisir(dispo, jeu_prevu, n, forme)
            if not jeu_m:
                if forme == 0:
                    manquants.append(n)
                continue
            ja = p['animations']
            fem = forme >= FEMELLE
            vraie = forme - FEMELLE if fem else forme          # la femelle d'une forme garde le n° de sa forme
            anim = choisir_animations(dispo, ja, jeu_m, n, forme if (n, forme) == (668, FEMELLE) else vraie)  # Némélios femelle : sa crinière a ses os
            nomf = nom_fichier(n, p['nom']) + ('_f%02d' % vraie if vraie else '') + ('_femelle' if fem else '')
            index[nomf + '.glb'] = {'pokedex': n, 'forme': vraie, 'femelle': fem, 'nom': p['nom'], 'maillage_prevu': jeu_prevu,
                                    'maillage_utilise': jeu_m, 'animations_prevues': ja,
                                    'animations_utilisees': anim[0] if anim else jeu_m, 'shiny': bool(fichiers[1])}
            tache = (n, p['nom'], os.path.join(sortie_dir, nomf + '.glb'), (jeu_m, fichiers), anim, plan_mtime)
            r_g = GREFFES.get(n) if forme == 0 and jeu_m != (GREFFES.get(n) or {}).get('jeu') else None
            if r_g and (n, 0) in dispo.get(r_g['jeu'], {}):
                tache += ((r_g, dispo[r_g['jeu']][(n, 0)][0]),)
                index[nomf + '.glb']['greffe'] = r_g['jeu']
            else:
                tache += (None,)
            tache += (choisir_reserve(dispo, n, vraie),)
            taches.append(tache)
        # Gigamax : maillage et animations d'Épée tels quels (pas de transfert :
        # aucun autre jeu n'a ces modèles). Le nuage Dynamax manque encore.
        for (n_g, forme), fichiers in sorted(dispo['epee_gmax'].items()):
            if n_g != n:
                continue
            nomf = nom_fichier(n, p['nom']) + '_gmax' + ('_f%02d' % forme if forme else '')
            index[nomf + '.glb'] = {'pokedex': n, 'forme': forme, 'gigamax': True, 'nom': p['nom'],
                                    'maillage_prevu': 'epee', 'maillage_utilise': 'epee', 'animations_prevues': 'epee',
                                    'animations_utilisees': 'epee', 'shiny': bool(fichiers[1])}
            taches.append((n, p['nom'], os.path.join(sortie_dir, nomf + '.glb'), ('epee', fichiers), None, plan_mtime))
    remplaces = sum(1 for v in index.values() if v['maillage_prevu'] != v['maillage_utilise'])
    print(f'{len(taches)} chimere(s) a assembler, {remplaces} avec un autre maillage que prevu '
          f'(Perle Etincelante pas encore convertie), {len(manquants)} sans aucun modele.')
    refaits = []

    def fait(cle, etat, info, journal):  # cle : nom du fichier de la chimère (voir faire)
        index[cle]['etat'] = 'echec' if etat == 'echec' else 'ok'
        if etat == 'ok':
            refaits.append(cle)
        if etat != 'echec':
            for x_ in (info or {}).get('correctifs_rates', []):
                journal.write(f'[CORRECTIF] {cle} : {x_}\n'); print(f'  correctif saute : {cle} ({x_})')
            index[cle].update(info or {})
    bilan = tout_faire(faire, taches, os.path.join(sortie_dir, 'journal_chimere.txt'), 50, 4, fait)
    if manquants:
        print('Sans aucun modele converti : ' + ', '.join(map(str, manquants)))
    # l'index garde aussi les chimères déjà faites lors d'un lancement précédent
    chemin_index = os.path.join(sortie_dir, 'index.json')
    ancien = {}
    if filtres and os.path.exists(chemin_index):
        ancien = json.load(open(chemin_index, encoding='utf-8'))
    ancien.update(index)
    with open(chemin_index, 'w', encoding='utf-8') as f_:
        json.dump(ancien, f_, indent=1, ensure_ascii=False)
    if refaits:
        import placer_lustres  # lustres Téracristal : reposés sur les modèles refaits
        try:
            placer_lustres.actualiser(os.path.join(racine, 'image', 'modeles_3d'), refaits)
        except Exception as e_:
            print('  lustres Teracristal non replaces :', type(e_).__name__, e_)
    return 1 if bilan.get('echec') else 0


if __name__ == '__main__':
    sys.exit(main())
