# -*- coding: utf-8 -*-
# Convertit les modèles 3D d'Écarlate/Violet, de Légendes Z-A et de
# Légendes Arceus en .glb.
# Lancé par LANCER.bat violet, za, arceus :
#   python convertir_trinity.py DOSSIER_ROMFS DOSSIER_SORTIE [pm0025 ...]
# Violet, Z-A : le dossier romfs doit contenir arc\data.trpfd et arc\data.trpfs.
# Légendes Arceus : le dossier romfs contient bin\archive\pokemon\*.gfpak
# (même format de modèles, autre emballage : voir lpa.py).
# Pour chaque Pokémon : <nom>.glb (normal) et <nom>_rare.glb (shiny).
# Animations : attente, cri, dégâts, K.O., marche, course, joie, repos,
# sommeil + TOUTES les attaques ; --toutes-animations pour tout garder.
# Une table « correspondance_pokedex.json » (dossier pmXXXX_YY_ZZ -> n° du
# Pokédex, forme, sexe) est écrite à côté des .glb : les numéros des dossiers
# ne sont pas ceux du Pokédex.
import os
import re
import sys
import traceback
import numpy as np

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from PIL import Image  # noqa: E402
from fb import racine  # noqa: E402
import trpak, trinity, bntx, vers_glb_trinity, tracm, lpa, eclairages  # noqa: E402
from memoire import tout_faire  # noqa: E402
import json  # noqa: E402
import glb  # noqa: E402

# codes d'animations connus : chacun est confirmé par l'empreinte d'un fichier de Violet ou de Z-A
CODES = [l.strip() for l in open(os.path.join(ICI, 'codes_animations_trinity.txt'), encoding='utf-8') if l.strip()]
# animations gardées par défaut (fin du nom, sans le numéro à 5 chiffres)
ESSENTIELLES = ('defaultwait01_loop', 'battlewait01_loop', 'roar01', 'damage01', 'down01_start',
                'walk01_loop', 'run01_loop', 'glad01', 'sleep01_loop', 'rest01_loop')
# + toutes les attaques (attack01/02/03, rangeattack, directionattack, charge...) :
# chaque Pokémon a les siennes (Méga-Zygarde en a une dizaine)
MOTS_ATTAQUE = ('attack', 'charge', 'wideuse', 'beam')

def gardee(court):
    return court in ESSENTIELLES or any(m in court for m in MOTS_ATTAQUE)

_ROMFS = {}

def romfs(chemin):
    # une lecture de l'index par processus (il est gros : ~20 Mo)
    if chemin not in _ROMFS:
        if not os.path.exists(os.path.join(chemin, 'arc', 'data.trpfd')) and \
                os.path.isdir(os.path.join(chemin, 'bin', 'archive', 'pokemon')):
            _ROMFS[chemin] = lpa.RomfsLPA(chemin)  # Légendes Arceus
        else:
            _ROMFS[chemin] = trpak.Romfs(os.path.join(chemin, 'arc'))
    return _ROMFS[chemin]

def est_lpa(rf):
    return getattr(rf, 'lpa', False)

def prefixe(rf):
    # Écarlate/Violet : pokemon/data ; Légendes Z-A : ik_pokemon/data ;
    # Légendes Arceus : bin/pokemon
    if est_lpa(rf):
        return 'bin/pokemon'
    return 'ik_pokemon/data' if any(n.startswith('arc/ik_pokemondata') for n in rf.noms[:20000]) else 'pokemon/data'

def liste_modeles(rf):
    """Les dossiers de modèles (pm0025_00_00...) se lisent dans les noms de paquets."""
    if est_lpa(rf):
        return list(rf.noms)  # une archive par modèle
    vus = set()
    for n in rf.noms:
        for m in re.finditer(r'pokemondatapm(\d{4})(pm\1_\d{2}_\d{2})', n):
            vus.add(m.group(2))
    return sorted(vus)

_DECODEES = {}


def _images(rf, dossier, mats):
    if dossier not in _DECODEES:
        _DECODEES.clear(); _DECODEES[dossier] = {}      # un modèle à la fois
    deja, imgs = _DECODEES[dossier], {}
    for mt in mats.values():
        for t in mt['textures'].values():
            f = t['fichier']
            if not f or f in imgs:
                continue
            if f in deja:
                imgs[f] = deja[f]
                continue
            chemin = os.path.normpath(dossier + '/' + f).replace('\\', '/')
            d = rf.lire(chemin)
            if d is None or d[:4] != b'BNTX':
                continue
            try:
                nom, w, h, rgba, _fmt = bntx.lire(d)[0]
                imgs[f] = deja[f] = Image.frombytes('RGBA', (w, h), rgba)
            except Exception:
                pass  # format de texture inconnu : on garde le reste du modèle
    for m_ in glb.annotations(os.path.basename(dossier)).get('cristal_reflets', []):
        f = (mats.get(m_, {}).get('textures') or {}).get('LocalSpecularProbe', {}).get('fichier')
        d = rf.lire(dossier + '/' + f) if f else None
        im = bntx.lire_sonde(d) if d else None
        if im is not None:
            imgs[f] = im.convert('RGBA')
    for f, n in glb.annotations(os.path.basename(dossier)).get('trame', {}).items():
        if f in imgs:
            imgs[f] = trame(imgs[f], *n)
    return imgs

def trame(im, nx, ny, pas=12, trait=0.24):
    """Écran à points (tête de Têtes-de-Fer). La texture du jeu a 144 cases pour 512 pixels, 3,56 pixels par case : les
    traits y tombent tantôt sur un pixel, tantôt sur deux, d'où des croix et des cases écrasées vues de près. On relit
    chaque case (allumée ou non) et on redessine la même trame à « pas » pixels par case, traits réguliers."""
    a = np.asarray(im.convert('RGBA')).astype(np.float32) / 255; h, w = a.shape[:2]
    def phase(p, n):       # place du premier trait noir, en cases (la trame est une onde de n périodes)
        x = (np.arange(len(p)) + 0.5) / len(p)
        return ((np.angle(((p - p.mean()) * np.exp(-2j * np.pi * n * x)).sum()) + np.pi) / (-2 * np.pi)) % 1.0
    tout = a[..., :3].max(-1)
    fx, fy = phase(tout.max(0), nx), phase(tout.max(1), ny)
    X, Y = np.floor((np.arange(w) + 0.5) / w * nx - fx).astype(int) % nx, np.floor((np.arange(h) + 0.5) / h * ny - fy).astype(int) % ny
    cases = np.zeros((ny, nx, 4), np.float32)
    np.maximum.at(cases, (Y[:, None].repeat(w, 1), X[None].repeat(h, 0)), a)
    def axe(n, f):         # numéro de case et force du point, le long d'un axe
        t = (np.arange(n * pas) + 0.5) / pas - f; c = np.floor(t); d = np.minimum(t - c, 1 - (t - c)) * pas
        return c.astype(int) % n, np.clip(d - trait * pas / 2 + 0.5, 0, 1)
    (cx, kx), (cy, ky) = axe(nx, fx), axe(ny, fy)
    r = cases[cy][:, cx] * (ky[:, None] * kx[None])[..., None]
    return Image.fromarray((np.clip(r, 0, 1) * 255 + .5).astype(np.uint8), 'RGBA')

def cases_yeux(cm, mats_yeux):
    """Yeux dessinés sur une planche de 2 x 4 cases (Pokémon du Futur) : quelle case le jeu montre, image par image
    (ouvert, mi-clos, fermé, joie, colère...). Même format que les planches des autres jeux (« expressions »)."""
    ex, ips = {}, float(cm.get('ips') or 60)
    for m in mats_yeux:
        fb = (cm.get('valeurs', {}).get(m) or {}).get('FlipBookFrame')
        so = (cm.get('materiaux', {}).get(m) or {}).get('UVScaleOffset')
        if fb:
            L = [(t, (int(round(v)) % 2) * 0.5, (int(round(v)) // 2) * 0.25) for t, v in fb]
        elif so:
            lit = lambda p, t: float(np.interp(t, [x for x, _ in p], [y for _, y in p])) if p else 0.0
            L = [(t, -lit(so[2], t), lit(so[3], t)) for t in sorted({t for p in so[2:4] for t, _ in p})]
        else:
            continue
        L = [(round(t / ips, 4), round(u, 4) + 0.0, round(v, 4) + 0.0) for t, u, v in L]
        L = [x for i, x in enumerate(L) if i in (0, len(L) - 1) or x[1:] != L[i - 1][1:] or x[1:] != L[i + 1][1:]]
        if any(abs(u) > 0.2 or abs(v) > 0.2 for _t, u, v in L):
            ex[m] = {'t': [x[0] for x in L], 'du': [x[1] for x in L], 'dv': [x[2] for x in L]}
    return ex

def etats_xerneas(cm):
    """Pistes du jeu, en secondes : « taches » = opacité des taches du dos (alpha de la couleur d'eff_body),
    « bois » = décalage (U, V) de la couche lumineuse des bois déchaînés (body_b_00)."""
    ips, m = float(cm.get('ips') or 60), cm.get('materiaux', {})
    t_ = (m.get('eff_body') or {}).get('BaseColor')
    b_ = (m.get('body_b_00') or {}).get('UVScaleOffset5')
    arr = lambda x: [[round(a / ips, 4), round(b, 4)] for a, b in x]
    out = {}
    if t_ and t_[3]:
        out['taches'] = arr(t_[3])
    if b_ and b_[2] and b_[3]:
        out['bois'] = {'u': arr(b_[2]), 'v': arr(b_[3])}
    return out

# Matières dont le jeu change les couleurs lumineuses pendant une attaque : sphère de Méga-Darkrai, rose unie au repos,
# qui devient un œil (iris bleu, contour violet, pupille blanche) dans « megaappeal01 » et « rangeattack02 ».
YEUX_OUVERTS = {'pm0491_51_00': 'body_b_03'}

def oeil_ouvert(cm, mat):
    """({réglage: couleur de l'œil ouvert}, piste {t, v}) ; v = 0 (repos) à 1 (ouvert). (None, None) si rien ne bouge."""
    ips, regl = float(cm.get('ips') or 60), (cm.get('materiaux', {}).get(mat) or {})
    P = {(k, c): p[c] for k, p in regl.items() if k.startswith('EmissionColorLayer') for c in range(3) if p[c]}
    if not P:
        return None, None
    T = sorted({a for p in P.values() for a, _ in p})
    val = {k: np.interp(T, [a for a, _ in p], [float(b) for _, b in p]) for k, p in P.items()}
    # couleur du repos = celle du matériau, commune aux trois calques (rose 1 / 0 / 0,15)
    ref = {k: (1.0, 0.0, 0.15)[k[1]] for k in val}
    ecart = sum(np.abs(v - ref[k]) for k, v in val.items())
    if ecart.max() < 0.05:
        return None, None
    i = int(ecart.argmax())
    coul = {}
    for (k, c), v in val.items():
        coul.setdefault(k, [0.0, 0.0, 0.0, 1.0])[c] = float(v[i])
    return coul, {'t': [round(a / ips, 4) for a in T], 'v': [round(float(x), 4) for x in ecart / ecart.max()]}

def lueurs_ouvertes(cm):
    """Mêmes attaques : l'intensité lumineuse des calques passe de 0 à 1 (fissures blanches qui virent au rose, bout de la
    queue). {matière: ({réglage: valeur la plus forte}, piste {t, v})}."""
    ips, out = float(cm.get('ips') or 60), {}
    for mat, regl in cm.get('valeurs', {}).items():
        P = {k: v for k, v in regl.items() if k.startswith('EmissionIntensityLayer') and max(b for _, b in v) > 0.05}
        if P:
            forts = {k: float(max(b for _, b in v)) for k, v in P.items()}
            k0 = max(forts, key=forts.get)
            out[mat] = (forts, {'t': [round(a / ips, 4) for a, _ in P[k0]], 'v': [round(float(b) / forts[k0], 4) for _, b in P[k0]]})
    return out

_LOOP_ZYGARDE = {}
# modèles dont les lumières changent pendant les animations (eclairages.py)
LUMIERES = set(open(os.path.join(ICI, 'modeles_a_lumieres.txt'), encoding='utf-8').read().split())

def lueurs_zygarde(nom, court, cm, an, rf, dossier):
    """Facettes de Zygarde (.tracm de Z-A), au format de la page.
    - eff_body_c : carte où chaque hexagone a sa case ; colonne = nombre d'hexagones allumés (0 aucun, -0,25
      un cinquième, -0,875 tous). « loop01 » la fait défiler sans fin (6 s pour le 10 %, 27 s pour le 50 %) :
      les hexagones s'allument les uns après les autres. Les attaques les allument tous.
    - eff_body_d, eff_eye : l'alpha de la couleur est l'opacité (2e couche de facettes ; hexagone blanc de l'œil).
    - Zygarde Parfait : hexagones de la cape et de la queue mats au repos (HOME), allumés pendant les attaques.
    Le jeu lit la texture à « UV - décalage »."""
    ips, m = float(cm.get('ips') or 60), cm.get('materiaux', {})
    fin = max(float(cm.get('images') or 1) - 1, 1) / ips
    def piste(mat, prop, c):
        x = ((m.get(mat) or {}).get(prop) or [[]] * 4)[c]
        return ([a / ips for a, _ in x], [b for _, b in x]) if x else ([0.0], [0.0])
    r4 = lambda x: [round(float(k), 4) for k in x]
    ex = {}
    parfait = nom == 'pm0770_13_00'
    base = {'pm0770_12_00': {'eff_body_d': 1.0}}.get(nom, {})
    for mat in ('eff_body_c', 'eff_body_d'):
        if mat not in m:
            continue
        (tu, u), (tv, v) = piste(mat, 'UVScaleOffset', 2), piste(mat, 'UVScaleOffset', 3)
        if mat == 'eff_body_c' and not parfait:
            if nom not in _LOOP_ZYGARDE:
                b = rf.lire(f'{dossier}/{nom}_08201_loop01_loop.tracm')
                c_ = tracm.lire(b) if b else {}
                _LOOP_ZYGARDE[nom] = (float(c_.get('images') or 361) - 1) / float(c_.get('ips') or 60)
            T = _LOOP_ZYGARDE[nom]
            k_ = [0.0, 0.29, 0.71, 1.0]  # étapes hors des quarts : la page y voit un défilement, pas des cases de regards
            an['permanentes'] = {mat: {'t': [round(k * T, 4) for k in k_], 'du': [0.25] * 4, 'dv': k_}}
            if max(map(abs, u)) < 1e-3 or court.startswith('loop01'):
                continue  # le défilement permanent suffit
            t = sorted({round(x, 4) for x in tu + tv + [0.0, fin]})
            ex.setdefault('expressions', {})[mat] = {
                't': t, 'du': r4(-min(-0.25, float(np.interp(x, tu, u))) for x in t),
                'dv': r4(float(np.interp(x, tv, v)) + x / T for x in t)}
            continue
        t = sorted({round(x, 4) for x in tu + tv})
        ex.setdefault('expressions', {})[mat] = {
            't': t, 'du': r4(base.get(mat, 0.0) - float(np.interp(x, tu, u)) for x in t),
            'dv': r4(float(np.interp(x, tv, v)) for x in t)}
    for mat in ('eff_body_d', 'eff_eye'):
        if mat in m and not parfait:
            t, v = piste(mat, 'BaseColor', 3)
            ex.setdefault('opacites', {})[mat] = {'t': r4(t), 'v': r4(v)}
    if parfait:
        p = {'t': [0.0], 'v': [0.0]}
        if re.search(r'attack|charge|roar|appeal', court):
            d = min(0.25, fin / 3)
            debut, bout = not court.endswith(('_loop', '_end')), not court.endswith(('_loop', '_start'))
            p = {'t': r4([0, d, fin - d, fin]), 'v': [0.0 if debut else 1.0, 1.0, 1.0, 0.0 if bout else 1.0]}
        ex['lumieres'] = {k: p for k in ('body_b', 'body_a_01')}
    if ex:
        an['extras_page'] = ex

# Météno, forme Noyau : un seul modèle pour les sept couleurs. Le jeu les range dans le .trmmt :
# réglage « color », sept valeurs (Rouge, Orange, Jaune, Vert, Bleu, Indigo, Violet) écrites comme une
# petite animation des couleurs de calque. Le Rouge est le modèle normal ; un fichier de plus par
# autre couleur, numérotés à la suite : pm0824_13_00 (Orange) ... pm0824_18_00 (Violet).
COULEURS = {'pm0824_12_00': ['pm0824_%02d_00' % k for k in range(13, 19)],
            # Tapatoès : plumage Vert dans le fichier, puis Bleu, Jaune et Blanc (chromatiques compris)
            'pm1064_11_00': ['pm1064_%02d_00' % k for k in range(12, 15)]}


def couleurs_trmmt(b):
    """[{matériau: {réglage: (r, v, b, 1)}}] pour chaque valeur du réglage « color »."""
    for jeu in racine(b).vtab(2):
        for c in jeu.vtab(3):
            if jeu.s_(0) != 'normal' or c.s_(0) != 'color' or c.tab(4) is None:
                continue
            a, n = c.tab(4).vec(0)                            # .tracm complet, rangé à l'intérieur
            m = tracm.lire(b[a:a + n])['materiaux']
            def valeur(piste, t):                             # dernière clé atteinte (pas de fondu entre couleurs)
                return next((float(v) for k, v in reversed(piste) if k <= t), float(piste[0][1]))
            return [{mat: {nom: tuple(valeur(p, t) for p in pistes[:3]) + (1.0,)
                           for nom, pistes in regl.items() if all(pistes[:3])}
                     for mat, regl in m.items()} for t in range(c.sc(3, 'I') + 1)]
    return []


VERSION = 'v1'  # à augmenter pour tout reconvertir


def convertir(args):
    chemin_romfs, nom, sortie, mode = args
    toutes = mode == 'toutes'
    try:
        notes = glb.annotations(nom)
        temoin = os.path.join(sortie, f'{nom}.{VERSION}{mode[0]}.ok')  # le mode d'animations change : on reconvertit
        if os.path.exists(temoin):
            return (nom, 'deja', [])
        rf = romfs(chemin_romfs)
        pre = prefixe(rf)
        dossier = f'{pre}/{nom[:6]}/{nom}'
        b_mdl = rf.lire(f'{dossier}/{nom}.trmdl')
        if b_mdl is None:
            return (nom, 'vide', [])
        mdl = racine(b_mdl)
        f_msh = mdl.vtab(1)[0].s_(0)
        f_skl = mdl.tab(2).s_(0) if mdl.tab(2) else nom + '.trskl'
        f_mtr = (mdl.vstr(3) or [nom + '.trmtr'])[0]
        b_msh = rf.lire(f'{dossier}/{f_msh}')
        b_buf = rf.lire(f'{dossier}/' + f_msh.replace('.trmsh', '.trmbf'))
        if b_msh is None or b_buf is None:
            b_buf = b_buf or rf.lire(f'{dossier}/{racine(b_msh).s_(2)}') if b_msh else None
        b_skl = rf.lire(f'{dossier}/{f_skl}')
        if b_msh is None or b_buf is None or b_skl is None:
            return (nom, 'vide', [])
        os_, rig = trinity.lire_squelette(b_skl)
        ms = trinity.lire_maillages(b_msh, b_buf)
        # animations : on essaie chaque code connu (le jeu ne garde que des hash)
        animations, vus, ouverts, lueurs = [], set(), {}, {}
        for code in (CODES if mode != 'aucune' else []):
            court = code[6:]
            if not toutes and not gardee(court):
                continue
            # même animation sous un autre numéro (0xxxx terrain, 2xxxx méga...) :
            # gardée aussi, sous son nom complet pour ne pas écraser la première
            if court in vus and not toutes and not any(m in court for m in MOTS_ATTAQUE):
                continue  # attente, marche... : une seule version suffit
            nom_anim = court if court not in vus else code
            b_anm = rf.lire(f'{dossier}/{nom}_{code}.tranm')
            if b_anm is None:
                continue
            try:
                an = trinity.lire_animation(b_anm)
                b_cm = rf.lire(f'{dossier}/{nom}_{code}.tracm')
                cm_ = tracm.lire(b_cm) if b_cm else {}
                an['visibilite'] = cm_.get('visibilite', {})
                an['cm'] = cm_
                if notes.get('yeux_en_cases'):
                    c_ = cases_yeux(cm_, notes['yeux_en_cases'])
                    if c_:
                        an.setdefault('extras_page', {})['expressions'] = c_
                if nom.startswith('pm0770_1'):
                    lueurs_zygarde(nom, court, cm_, an, rf, dossier)
                if nom == 'pm0768_00_00':  # Xerneas : lueur des bois et taches du dos, image par image
                    an['etats'] = etats_xerneas(cm_)
                if nom in YEUX_OUVERTS:
                    coul_, piste_ = oeil_ouvert(cm_, YEUX_OUVERTS[nom])
                    if coul_:
                        ouverts, an['extras_page'] = dict(ouverts, **{YEUX_OUVERTS[nom]: coul_}), {'bascules': {YEUX_OUVERTS[nom]: piste_}}
                    for mat_, (forts_, piste_) in lueurs_ouvertes(cm_).items():
                        lueurs[mat_] = forts_
                        an.setdefault('extras_page', {'bascules': {}})['bascules'][mat_] = piste_
                if 'loop0' in court:  # matières qui défilent en continu (lave de Primo-Groudon)
                    an['materiaux'], an['images_cm'], an['ips_cm'] = cm_.get('materiaux', {}), cm_.get('images', 0), cm_.get('ips', 60)
            except Exception:
                continue
            vus.add(court)
            animations.append((nom_anim, an))
        # 1re animation = celle jouée par défaut par les visionneuses : l'attente
        # (sinon l'attente de combat, sinon une autre attente)
        def rang(a):
            n_ = a[0]
            return (0 if n_ == 'defaultwait01_loop' else 1 if n_ == 'battlewait01_loop'
                    else 2 if 'wait' in n_ else 3, n_)
        animations.sort(key=rang)
        ecrits, etats_l, normaux = [], {}, None
        for suffixe, f_mat in (('', f_mtr), ('_rare', f_mtr.replace('.trmtr', '_rare.trmtr'))):
            b_mtr = rf.lire(f'{dossier}/{f_mat}')
            if b_mtr is None:
                continue
            mats = trinity.lire_materiaux(b_mtr)
            for mt_ in mats.values():
                mt_['ecran_a_points'] = mt_['textures'].get('LayerMaskMap', {}).get('fichier') in notes.get('trame', {})
            for m_ in notes.get('yeux_en_cases', ()):
                if m_ in mats and notes.get('sans_pupille'):
                    mats[m_]['sans_pupille'] = notes['sans_pupille']
            if normaux is None:
                normaux = mats
                if nom in LUMIERES:
                    etats_l = eclairages.chercher(nom, mats, _images(rf, dossier, mats), animations, glb.annotations(nom))
            eclairages.poser(etats_l, mats, normaux)
            for mat_, coul_ in ouverts.items():
                mats[mat_]['oeil_ouvert'] = coul_
            for mat_, forts_ in lueurs.items():
                mats[mat_]['lueur_ouverte'] = forts_
            vers_glb_trinity.ecrire(os_, rig, ms, mats, _images(rf, dossier, mats),
                                    os.path.join(sortie, nom + suffixe + '.glb'), animations)
            ecrits.append(nom + suffixe + '.glb')
            teintes = couleurs_trmmt(rf.lire(f'{dossier}/{nom}.trmmt') or b'') if nom in COULEURS else []
            for k, autre in enumerate(COULEURS.get(nom, []), 1):
                if k >= len(teintes):
                    break
                m2 = trinity.lire_materiaux(b_mtr)
                if not suffixe or nom == 'pm1064_11_00':      # Météno : le noyau chromatique a la même couleur partout
                    for mat, regl in teintes[k].items():
                        if mat in m2:
                            m2[mat]['f4'].update(regl)
                vers_glb_trinity.ecrire(os_, rig, ms, m2, _images(rf, dossier, m2),
                                        os.path.join(sortie, autre + suffixe + '.glb'), animations)
                ecrits.append(autre + suffixe + '.glb')
        # Textures rangées dans le dossier du modèle mais citées par aucun de ses
        # matériaux : elles habillent un AUTRE modèle. Cas trouvé le 23/12/2026 :
        # pm1120_1X_99 (masque Téra d'Ogerpon) contient body_a_alb, la texture du
        # corps et du masque d'Ogerpon en forme Téra (visage orange, couronne
        # turquoise...), posée par le jeu sur pm1120_1X_00. La visionneuse la lit à
        # côté du modèle (nom_body_a_alb.png).
        cites = set()
        for f_mat in (f_mtr, f_mtr.replace('.trmtr', '_rare.trmtr')):
            b_ = rf.lire(f'{dossier}/{f_mat}')
            if b_ is not None:
                for mt_ in trinity.lire_materiaux(b_).values():
                    cites.update(t_['fichier'] for t_ in mt_['textures'].values())
        for f_tx in (f'{nom}_body_a_alb.bntx', f'{nom}_body_a_alb_rare.bntx'):
            if f_tx in cites:
                continue
            d_ = rf.lire(f'{dossier}/{f_tx}')
            if d_ is None or d_[:4] != b'BNTX':
                continue
            try:
                _n, w_, h_, rgba_, _f = bntx.lire(d_)[0]
                Image.frombytes('RGBA', (w_, h_), rgba_).save(os.path.join(sortie, f_tx.replace('.bntx', '.png')))
                ecrits.append(f_tx.replace('.bntx', '.png'))
            except Exception:
                pass
        open(temoin, 'w').write('\n'.join(ecrits))
        return (nom, 'ok' if ecrits else 'vide', ecrits)
    except Exception as e:
        return (nom, 'echec', [f'{type(e).__name__}: {e}', traceback.format_exc(limit=3)])

def main():
    if len(sys.argv) < 3:
        print('Usage : convertir_trinity.py DOSSIER_ROMFS DOSSIER_SORTIE [filtres]')
        return 2
    chemin_romfs, sortie = sys.argv[1], sys.argv[2]
    filtres = [a for a in sys.argv[3:] if not a.startswith('--')]
    # --sans-animations l'emporte (lancer.py ajoute --toutes-animations par défaut)
    mode = ('aucune' if '--sans-animations' in sys.argv[3:] else
            'toutes' if '--toutes-animations' in sys.argv[3:] else 'essentielles')
    os.makedirs(sortie, exist_ok=True)
    print('Lecture de l\'index du romfs...')
    rf = romfs(chemin_romfs)
    noms = liste_modeles(rf)
    # Table dossier -> Pokémon, lue dans le catalogue du jeu
    # (poke_resource_table.trpmcatalog : espèce, forme, sexe -> dossier du modèle).
    # Les numéros de dossiers ne suivent pas le Pokédex : pm0801 = Vorastérie,
    # Magearna = pm0882_11_00...
    # Légendes Arceus : catalogue rangé à part, et chemins complets
    # (bin/pokemon/pm0749/pm0749_00_00/mdl/... = Grelaçon n° 712) ; le
    # n° qu'il donne est déjà celui du Pokédex national (Cerbyllin = 899).
    try:
        if est_lpa(rf):
            cat_ = racine(rf.lire('bin/pokemon/table/poke_resource_table.trpmcatalog'))
        else:
            cat_ = racine(rf.lire(prefixe(rf).replace('/data', '') + '/catalog/catalog/poke_resource_table.trpmcatalog'))
        table = {}
        # Correspondance interne -> national donnée par le jeu lui-même (même
        # source que catalogue.py) : Violet et Z-A numérotent la 9G à leur façon (interne 1005 = Malvalame, n° 937).
        nat = {}
        if not est_lpa(rf):
            try:
                for e in racine(rf.lire('avalon/data/personal_array.bin')).vtab(0):
                    interne, forme_, national, _x = e.st(0, '4H')
                    if forme_ == 0:
                        nat[interne] = national
            except Exception as ex:
                nat = {}
                print('  numeros du Pokedex illisibles dans le jeu : 9G mal numerotee.', ex)
        for e in cat_.vtab(1):
            si = e.tab(0)
            if est_lpa(rf):
                m_ = re.search(r'pm\d{4}_\d{2}_\d{2}', e.s_(1) or '')
                dossier = m_.group(0) if m_ else None
            else:
                dossier = (e.s_(1) or '').split('/')[1] if '/' in (e.s_(1) or '') else None
            if si is None or not dossier:
                continue
            n_ = si.sc(0, 'H') if est_lpa(rf) else nat.get(si.sc(0, 'H'), si.sc(0, 'H'))
            table.setdefault(dossier, {'pokedex': n_, 'forme': si.sc(1, 'H'), 'sexe': si.sc(2, 'B')})
        json.dump(dict(sorted(table.items())), open(os.path.join(sortie, 'correspondance_pokedex.json'), 'w'), indent=1)
        print(f'Table de correspondance : {len(table)} modeles -> Pokedex')
    except Exception as e:
        print(f'Table de correspondance impossible : {e}')
    if filtres:
        noms = [n for n in noms if any(f in n for f in filtres)]
    # chunksize : les formes d'un même Pokémon restent ensemble (même paquet)
    bilan = tout_faire(convertir, [(chemin_romfs, n, sortie, mode) for n in noms], os.path.join(sortie, 'journal_conversion.txt'), chunksize=4)
    return 1 if bilan.get('echec') else 0

if __name__ == '__main__':
    sys.exit(main())
