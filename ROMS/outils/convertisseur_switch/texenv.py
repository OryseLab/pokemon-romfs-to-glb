# -*- coding: utf-8 -*-
# « TexEnv » de la 3DS : chaque matériau mélange jusqu'à 3 textures et des
# couleurs constantes en 6 étapes (combineurs du GPU PICA200). Le glTF n'a
# qu'une texture de couleur : on calcule ici (« cuisson ») la couleur que ces
# étapes donnent, sans l'éclairage (que la visionneuse refait elle-même).
# Sans ça : Marshadow tout blanc (sa texture est en unité 1, l'unité 0 est vide).
import struct
import numpy as np
import gfl2

# sources des combineurs
PRIM, FRAG_PRIM, FRAG_SEC, T0, T1, T2, T3, PREV_BUF, CONST, PREV = 0, 1, 2, 3, 4, 5, 6, 13, 14, 15
ECLAIRAGE = (PRIM, FRAG_PRIM, FRAG_SEC)
# nombre d'arguments utilisés par chaque mode
N_ARGS = {0: 1, 1: 2, 2: 2, 3: 2, 4: 3, 5: 2, 6: 2, 7: 2, 8: 3, 9: 3}

def lire_shaders(sous_paquets):
    """Paquets « PS »/« PC » du modèle -> {nom: (étapes, maj_tampon, couleur_tampon)}."""
    out = {}
    for x in sous_paquets:
        if not x or x[:2] not in (b'PS', b'PC'):
            continue
        for y in gfl2.paquet(x):
            if len(y) < 0x80 or struct.unpack_from('<I', y, 0)[0] != 0x15041213:
                continue
            try:
                nom, info = _shader(y)
                out[nom] = info
            except Exception:
                pass
    return out

def _shader(y):
    L = gfl2._L(y); L.u('II'); L.aligne(); L.section()
    nom = L.ch_fixe(0x40); L.u('II'); L.aligne()
    lg, _n, _h, _p = L.u('IIII'); L.ch_fixe(0x40)
    cmds = struct.unpack_from('<%dI' % (lg >> 2), y, L.p)
    etapes = [{'src': (15, 15, 15, 15, 15, 15), 'op': (0,) * 6, 'mode': (0, 0), 'echelle': (0, 0)} for _ in range(6)]
    maj = 0; tampon = 0
    for reg, ps in gfl2._commandes(cmds):
        q = ps[0]
        if reg == 0xE0:
            maj = q
        elif reg == 0xFD:
            tampon = q
        elif 0xC0 <= reg <= 0xFF:
            s = (reg >> 3) & 7
            s = s - 2 if s >= 6 else s
            k = reg & 7
            if not 0 <= s <= 5 or (reg >> 3) in (0x1C, 0x1D):
                continue
            e = etapes[s]
            if k == 0:
                e['src'] = tuple((q >> (4 * i)) & 15 for i in range(3)) + tuple((q >> (16 + 4 * i)) & 15 for i in range(3))
            elif k == 1:
                e['op'] = tuple((q >> (4 * i)) & 15 for i in range(3)) + tuple((q >> (12 + 4 * i)) & 7 for i in range(3))
            elif k == 2:
                e['mode'] = (q & 15, (q >> 16) & 15)
            elif k == 4:
                e['echelle'] = (q & 3, (q >> 16) & 3)
    return nom, (etapes, maj, tampon)

def _rgba(u32):
    return np.array([(u32 >> s) & 255 for s in (0, 8, 16, 24)], np.float32) / 255

def _combine(mode, a, b, c, rgb):
    if mode == 0: r = a
    elif mode == 1: r = a * b
    elif mode == 2: r = a + b
    elif mode == 3: r = a + b - 0.5
    elif mode == 4: r = a * c + b * (1 - c)
    elif mode == 5: r = a - b
    elif mode in (6, 7):
        d = 4 * (((a[..., :3] - 0.5) * (b[..., :3] - 0.5)).sum(-1, keepdims=True))
        r = np.broadcast_to(d, a.shape[:-1] + (3 if rgb else 1,))
    elif mode == 8: r = a * b + c
    elif mode == 9: r = (a + b) * c
    else: r = a
    return r

def _op_couleur(v, op):
    base = op & ~1
    if base == 2: x = np.repeat(v[..., 3:4], 3, -1)
    elif base == 4: x = np.repeat(v[..., 0:1], 3, -1)
    elif base == 8: x = np.repeat(v[..., 1:2], 3, -1)
    elif base == 12: x = np.repeat(v[..., 2:3], 3, -1)
    else: x = v[..., :3]
    return 1 - x if op & 1 else x

def _op_alpha(v, op):
    base = op & ~1
    x = v[..., {0: 3, 2: 0, 4: 1, 6: 2}.get(base, 3)][..., None]
    return 1 - x if op & 1 else x

def _alpha_sans_lumiere(source, e, srcs, mode, lueur, forme):
    """Alpha d'une étape avec la lumière (couleur des sommets, reflets) à 0."""
    args = []
    for j in range(3):
        s = srcs[j] if j < len(srcs) else None
        v = source(s, 1) if s is not None else None
        if s == PREV and lueur is not None:
            a = 1 - lueur if e['op'][3 + j] & 1 else lueur
        elif v is None:
            a = np.zeros(forme + (1,), np.float32) if s is not None else np.ones(forme + (1,), np.float32)
        else:
            a = _op_alpha(v, e['op'][3 + j])
        args.append(a)
    return np.clip(_combine(mode, *args, rgb=False) * (1, 2, 4, 1)[e['echelle'][1]], 0, 1).astype(np.float32)

def evaluer(shader, constantes, assign, tex, forme, primaire=None):
    """Couleur (RGBA, valeurs 0..1, tableau de forme `forme`+(4,)) produite par
    les étapes, éclairage mis de côté : une étape qui utilise l'éclairage
    (couleur des sommets, lumière du fragment) est sautée et laisse passer
    le résultat précédent. tex : {0|1|2: tableau RGBA}. Renvoie aussi les
    unités de texture réellement utilisées.
    primaire : couleur des sommets (RGBA 0..1) quand elle est la même sur tout
    le matériau (enveloppes de flammes : 1,1,1,1) ; l'étape qui l'utilise est
    alors calculée exactement au lieu d'être sautée comme de l'éclairage."""
    etapes, maj, tampon_coul = shader
    blanc = np.ones(forme + (4,), np.float32)
    prec = blanc.copy()
    tampon = np.broadcast_to(_rgba(tampon_coul), forme + (4,)).copy()
    utilisees = set()
    # Alpha « de lueur » : même calcul, mais lumière à 0, quand l'alpha courant est une
    # quantité de lumière. Sert aux lueurs ajoutées à la couleur (voir plus bas).
    lueur = None
    couleur = set()   # unités qui servent à la couleur (pas seulement à l'alpha)
    for i, e in enumerate(etapes):
        const = np.broadcast_to(np.array(constantes[assign[i]] if i < len(assign) and assign[i] < len(constantes)
                                         else (255, 255, 255, 255), np.float32) / 255, forme + (4,))
        def source(s, canal=0):
            if s in (T0, T1, T2):
                u = s - T0
                if u in tex:
                    utilisees.add(u)
                    if canal == 0:
                        couleur.add(u)
                    return tex[u]
                return blanc
            if s == CONST: return const
            if s == PREV: return prec
            if s == PREV_BUF: return tampon
            if s == PRIM and primaire is not None:
                return np.broadcast_to(np.asarray(primaire, np.float32), forme + (4,))
            return None  # éclairage
        nouveau = prec.copy()
        lueur_suiv = lueur
        for canal in (0, 1):  # 0 couleur, 1 alpha
            mode = e['mode'][canal]
            srcs = e['src'][3 * canal:3 * canal + N_ARGS.get(mode, 1)]
            eclairage = [s for s in srcs if s in ECLAIRAGE and not (s == PRIM and primaire is not None)]
            if eclairage or mode in (6, 7):
                if canal == 1 and mode not in (6, 7):
                    lueur_suiv = _alpha_sans_lumiere(source, e, srcs, mode, lueur, forme)
                # voile clair des bords (« dodo_Hair », « CheerFur » : coupes de Couafarel, pompons de Plumeline) :
                # l'étape suivante passe d'une couleur constante (bord) à la texture (face) selon cet alpha.
                # Vu de face, il vaut 0 : la texture. Avant, la couleur constante recouvrait tout.
                s_ = etapes[i + 1] if canal == 1 and i < 5 else None
                if s_ and PRIM in eclairage and s_['mode'][0] == 4 and s_['src'][:3] == (CONST, PREV, PREV) and s_['op'][2] == 2:
                    nouveau[..., 3:4] = 0.0
                continue  # étape d'éclairage : on garde le résultat précédent
            if canal == 1:
                lueur_suiv = (_alpha_sans_lumiere(source, e, srcs, mode, lueur, forme)
                              if lueur is not None and PREV in srcs else None)
            # Lueur AJOUTÉE à la couleur en proportion d'une lumière (feuilles, ailes et
            # glace : shaders « kurumiru », « rediba », « pururill », « baivanilla »...).
            # L'ajouter en entier voilait de blanc 200 modèles (Maskadra, Prismillon,
            # Aéromite...) : on ne garde que la part qui vient d'une texture (reflet).
            ajout = canal == 0 and lueur is not None and mode in (2, 8)
            args = []
            for j in range(3):
                v = source(e['src'][3 * canal + j], canal) if j < len(srcs) else blanc
                if v is None:
                    v = blanc
                if ajout and j < len(srcs) and srcs[j] == PREV and (e['op'][j] & ~1) == 2:
                    v = np.concatenate([v[..., :3], lueur], -1)
                args.append(_op_couleur(v, e['op'][j]) if canal == 0 else _op_alpha(v, e['op'][3 + j]))
            r = _combine(mode, *args, rgb=(canal == 0)) * (1, 2, 4, 1)[e['echelle'][canal]]
            if canal == 0:
                nouveau[..., :3] = np.clip(r, 0, 1)
            else:
                nouveau[..., 3:4] = np.clip(r, 0, 1)
        # le tampon reçoit l'entrée de l'étape (le résultat de l'étape d'avant),
        # pour les étapes 1 à 4 marquées (même ordre que SPICA)
        if 1 <= i <= 4:
            if (maj >> (7 + i)) & 1:
                tampon[..., :3] = prec[..., :3]
            if (maj >> (11 + i)) & 1:
                tampon[..., 3:4] = prec[..., 3:4]
        prec = nouveau
        lueur = lueur_suiv
    return prec, utilisees, couleur
