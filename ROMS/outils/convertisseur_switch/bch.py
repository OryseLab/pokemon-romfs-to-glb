# Lecture des fichiers « BCH » (format H3D de Nintendo), utilisés par
# X/Y et Rubis Oméga/Saphir Alpha pour les Pokémon. Disposition reprise de
# SPICA (gdkchan) : un en-tête, des sections, et une table de « relocation »
# qui transforme les adresses relatives en adresses absolues dans le fichier.
import struct
import numpy as np
import gfl2

class Bch:
    def __init__(s, d):
        s.b = bytearray(d)
        if s.b[:3] != b'BCH':
            raise ValueError('pas un BCH')
        s.ver = s.b[4]
        p = 8
        def i32():
            nonlocal p
            v = struct.unpack_from('<i', s.b, p)[0]; p += 4; return v
        s.contenu, s.chaines, s.commandes, s.brut = i32(), i32(), i32(), i32()
        s.brut_ext = i32() if s.ver >= 0x21 else 0
        s.reloc = i32()
        _lc, _ls, _lcmd, _lb = i32(), i32(), i32(), i32()
        if s.ver >= 0x21: i32()
        s.lg_reloc = i32()
        s._reloger()

    def _adr(s, sec):
        return {0: s.contenu, 1: s.chaines, 2: s.commandes, 3: s.commandes, 4: s.brut,
                5: s.brut, 6: s.brut, 7: s.brut | (1 << 31), 8: s.brut, 9: s.brut_ext,
                10: s.brut_ext, 11: s.brut_ext, 12: s.brut_ext | (1 << 31), 13: s.brut_ext}.get(sec, 0)

    def _reloger(s):
        bc = s.ver
        for o in range(0, s.lg_reloc, 4):
            v = struct.unpack_from('<I', s.b, s.reloc + o)[0]
            ptr = v & 0x1FFFFFF
            cible = (v >> 25) & 0xF
            source = v >> 29
            if 7 < bc < 0x21 and cible >= 6:
                cible -= 1
            elif bc < 7 and cible >= 3:
                cible += 1
            if cible != 1:
                ptr <<= 2
            a = s._adr(source) + ptr
            if a + 4 > len(s.b):
                continue
            val = (struct.unpack_from('<I', s.b, a)[0] + s._adr(cible)) & 0xFFFFFFFF
            struct.pack_into('<I', s.b, a, val)

    def u(s, f, p):
        return struct.unpack_from('<' + f, s.b, p)
    def u32(s, p):
        return struct.unpack_from('<I', s.b, p)[0]
    def chaine(s, p):
        a = s.u32(p)
        if not a:
            return ''
        e = s.b.index(0, a)
        return s.b[a:e].decode('ascii', 'replace')
    def liste(s, p):
        """(adresse, nombre) d'une liste référencée (pointeur puis longueur)."""
        return s.u32(p), s.u32(p + 4)
    def mots(s, p):
        a, n = s.liste(p)
        return struct.unpack_from('<%dI' % n, s.b, a) if a and n else ()

    def dico(s, i):
        """i-ème dictionnaire de la racine (0 modèles, 3 textures, 8 squelette
        animé, 9 matériaux animés, 10 visibilité)."""
        a, n = s.liste(s.contenu + 12 * i)
        return a, n

# --- squelette ---------------------------------------------------------------
def _os(B, p):
    drap = B.u32(p); parent = B.u('h', p + 4)[0]
    S = B.u('3f', p + 8); R = B.u('3f', p + 20); T = B.u('3f', p + 32)
    return {'nom': B.chaine(p + 92), 'parent': parent, 'S': S, 'R': R, 'T': T,
            'drap': drap, 'ssc': None, 'skin': True}

# --- uniformes du vertex shader (échelles des attributs) -------------------
def _uniformes(cmds):
    uni = {}
    idx = 0; b32 = False; mots24 = [0, 0, 0]
    for reg, ps in gfl2._commandes(cmds):
        if reg == 0x2C0:
            idx = (ps[0] & 0xFF) << 2; b32 = (ps[0] >> 31) != 0
        elif 0x2C1 <= reg <= 0x2C8:
            for prm in ps:
                ui = (idx >> 2) & 0x5F
                v = uni.setdefault(ui, [0.0, 0.0, 0.0, 0.0])
                if b32:
                    f = struct.unpack('<f', struct.pack('<I', prm))[0]
                    v[3 - (idx & 3)] = f
                else:
                    mots24[idx & 3] = prm
                    if idx & 3 == 2:
                        idx += 1
                        uni[ui] = list(gfl2._vec24(*mots24))
                idx += 1
    return uni

def _maillage(B, p, squelette):
    mat_i = B.u('H', p)[0]; drap = B.b[p + 2]; noeud = B.u('H', p + 4)[0]
    cmds = B.mots(p + 8)
    a_sm, n_sm = B.liste(p + 16)
    formats = attrs = perm = 0; adr = stride = 0; nb_tot = 0
    fixes = {}; idx_fixe = 0; mots = [0, 0, 0]
    for reg, ps in gfl2._commandes(cmds):
        q = ps[0]
        if reg == 0x201: formats |= q
        elif reg == 0x202: formats |= q << 32
        elif reg == 0x203: adr = q
        elif reg == 0x204: attrs |= q
        elif reg == 0x205: attrs |= (q & 0xFFFF) << 32; stride = (q >> 16) & 0xFF
        elif reg == 0x232: idx_fixe = q
        elif reg == 0x233: mots = [q, 0, 0]
        elif reg == 0x234: mots[1] = q
        elif reg == 0x235: mots[2] = q; fixes[idx_fixe] = tuple(mots)
        elif reg == 0x242: nb_tot = q + 1
        elif reg == 0x2BB: perm |= q
        elif reg == 0x2BC: perm |= q << 32
    uni = _uniformes(cmds)
    u7 = uni.get(7, [1, 1, 1, 1]); u8 = uni.get(8, [1, 1, 1, 1]); decal = np.array(uni.get(6, [0, 0, 0, 0])[:3], np.float32)
    echelle = {0: u7[0], 1: u7[1], 2: u7[2], 3: u7[3], 4: u8[0], 5: u8[1], 6: u8[2], 8: u8[3]}
    liste_attr, liste_fixe = [], []
    for i in range(nb_tot):
        if (formats >> (48 + i)) & 1:
            liste_fixe.append(((perm >> (i * 4)) & 0xF, np.array(gfl2._vec24(*fixes.get(i, (0, 0, 0))), np.float32)))
        else:
            pi = (attrs >> (i * 4)) & 0xF
            nom = (perm >> (pi * 4)) & 0xF
            fmt = (formats >> (pi * 4)) & 0xF
            liste_attr.append((nom, fmt & 3, (fmt >> 2) + 1))
    # sous-maillages : index de sommets et palette d'os
    sous = []
    max_i = 0
    for k in range(n_sm):
        q = a_sm + 52 * k
        peau = B.b[q]; nb_os = B.u('H', q + 2)[0]
        palette = list(B.u('20H', q + 4))[:nb_os]
        c = B.mots(q + 44)
        ad_i = nb_i = prim = 0
        for reg, ps in gfl2._commandes(c):
            if reg == 0x227: ad_i = ps[0]
            elif reg == 0x228: nb_i = ps[0]
            elif reg == 0x25E: prim = ps[0] >> 8
        a_ = ad_i & 0x7FFFFFFF
        if ad_i >> 31:
            ind = np.frombuffer(bytes(B.b[a_:a_ + 2 * nb_i]), '<u2').astype(np.uint32)
        else:
            ind = np.frombuffer(bytes(B.b[a_:a_ + nb_i]), 'u1').astype(np.uint32)
        if prim == 1:
            t_ = []
            for z in range(len(ind) - 2):
                x, y, w = ind[z], ind[z + 1], ind[z + 2]
                if x == y or y == w or x == w: continue
                t_ += [x, y, w] if z % 2 == 0 else [y, x, w]
            ind = np.array(t_, np.uint32)
        if len(ind): max_i = max(max_i, int(ind.max()))
        sous.append({'peau': peau, 'palette': palette, 'indices': ind})
    n = max_i + 1
    tab = np.frombuffer(bytes(B.b[adr:adr + n * stride]), np.uint8).reshape(n, stride)
    v = {}; o = 0
    for nom, f, el in liste_attr:
        t = np.dtype(gfl2._DT[f]).itemsize
        o = (o + t - 1) // t * t
        a = np.ascontiguousarray(tab[:, o:o + t * el]).view(gfl2._DT[f]).reshape(n, el).astype(np.float32)
        o += t * el
        a = a * echelle.get(nom, 1.0)
        if nom == gfl2.POS:
            a = a + decal[:el]
        v[nom] = a
    for nom, val in liste_fixe:
        v.setdefault(nom, np.tile(val[None, :4], (n, 1)))
    return {'materiau': mat_i, 'noeud': noeud, 'peau_maillage': (drap >> 2) & 3, 'v': v, 'sous': sous}

def _materiau(B, p):
    params = B.u32(p)
    tc = []
    for k in range(3):
        q = params + 12 + 24 * k
        drap, typ_t, mapping, _cam = B.u('BBBb', q)
        tc.append({'transformation': typ_t, 'echelle': B.u('2f', q + 4), 'rotation': B.u('f', q + 12)[0],
                   'translation': B.u('2f', q + 16)})
    # répétitions des textures (miroir...)
    if B.ver >= 0x21:
        am = B.u32(p + 24); a_noms = p + 28
    else:
        am = p + 24; a_noms = p + 24 + 48
    wraps = []
    for k in range(3):
        q = am + 16 * k
        wraps.append((B.b[q + 1], B.b[q + 2]) if am else (0, 0))
    noms_tex = [B.chaine(a_noms + 4 * k) for k in range(3)]
    return {'nom': B.chaine(a_noms + 12), 'textures': noms_tex, 'coords': tc, 'wraps': wraps}

def _noms_arbre(B, a):
    """Arbre de Patricia : noms des nœuds (le 1er est la racine vide)."""
    noms = []; maxi = 0; i = 0
    while i <= maxi:
        q = a + 12 * i
        _ref, g, d = B.u('IHH', q)
        maxi = max(maxi, g, d)
        if i: noms.append(B.chaine(q + 8))
        i += 1
    return noms

def lire_modele(d):
    B = Bch(d)
    a, n = B.dico(0)
    p = B.u32(a)  # 1er modèle
    # disposition : drapeaux (4), matrice (48), matériaux (dico 12), maillages
    # (8), 4 calques (32), [découpage (8)], squelette (dico 12), visibilité (8)...
    off = p + 64 + 8 + 32 + (8 if B.ver >= 7 else 0)
    os_a, os_n = B.liste(off)
    squelette = [_os(B, os_a + 100 * k) for k in range(os_n)]
    for o in squelette:  # même règle que les modèles GFL2 (voir gfl2.ssc_par_defaut)
        o['ssc'] = gfl2.ssc_par_defaut(o['nom'], o['parent'])
    ma_a, ma_n = B.liste(p + 52)
    materiaux = [_materiau(B, ma_a + (44 if B.ver >= 0x21 else 88) * k) for k in range(ma_n)]
    me_a, me_n = B.liste(p + 64)
    maillages = [_maillage(B, me_a + 56 * k, squelette) for k in range(me_n)]
    # noms des nœuds de maillage (la visibilité animée s'y réfère)
    q = off + 12 + 8  # après squelette (dico) et visibilité (liste)
    arbre = B.u32(q + 8)
    noeuds = _noms_arbre(B, arbre) if arbre else []
    return {'nom': B.chaine(q), 'os': squelette, 'materiaux': materiaux, 'maillages': maillages,
            'noeuds': noeuds}

# formats de texture PICA -> codes GFL2 (décodeur commun dans gfl2.py)
_FMT = {0: 0x04, 1: 0x03, 2: 0x17, 3: 0x02, 4: 0x16, 5: 0x23, 6: 0x24, 7: 0x25,
        8: 0x26, 9: 0x27, 10: 0x28, 11: 0x29, 12: 0x2A, 13: 0x2B}
_BPP = {0: 32, 1: 24, 2: 16, 3: 16, 4: 16, 5: 16, 6: 16, 7: 8, 8: 8, 9: 8, 10: 4, 11: 4, 12: 4, 13: 8}

def lire_textures(d):
    out = {}
    B = Bch(d)
    a, n = B.dico(3)
    for k in range(n):
        p = B.u32(a + 4 * k)
        cmds = B.mots(p)
        w = h = adr = 0
        for reg, ps in gfl2._commandes(cmds):
            if reg == 0x82: h = ps[0] & 0x7FF; w = (ps[0] >> 16) & 0x7FF
            elif reg == 0x85: adr = ps[0]
        fmt = B.b[p + 24]
        lg = w * h * _BPP.get(fmt, 32) // 8
        try:
            out[B.chaine(p + 28)] = (w, h, gfl2._decode(bytes(B.b[adr:adr + lg]), w, h, _FMT[fmt]))
        except Exception:
            pass
    return out

# --- animations --------------------------------------------------------------
def _courbe(B, a):
    """Groupe d'images clés (version ≥ 0x20) -> (interpolation, [(image, valeur, pente_entree, pente_sortie)])."""
    interp, quant, n = B.u('BBH', a + 12)
    vs, vo, fs, _inv = B.u('4f', a + 16)
    p = B.u32(a + 32)
    cles = []
    for _ in range(n):
        if quant == 0:
            f, v, si, so = B.u('4f', p); p += 16
        elif quant == 1:
            fv, si, so = B.u('Ihh', p); p += 8
            f, v, si, so = fv & 0xFFF, (fv >> 12) & 0xFFFFF, si / 256, so / 256
        elif quant == 2:
            f, v = B.b[p], B.u('H', p + 1)[0]
            sl = B.b[p + 3] | B.b[p + 4] << 8 | B.b[p + 5] << 16
            si = ((sl << 20) & 0xFFFFFFFF); si = (si - (1 << 32) if si >> 31 else si) >> 20
            so = ((sl << 8) & 0xFFFFFFFF); so = (so - (1 << 32) if so >> 31 else so) >> 20
            si, so = si / 32, so / 32; p += 6
        elif quant == 3:
            f, v, si = B.u('3f', p); so = si; p += 12
        elif quant == 4:
            f, v, si = B.u('HHh', p); f, si = f / 32, si / 256; so = si; p += 6
        elif quant == 5:
            f = B.b[p]; vsl = B.b[p + 1] | B.b[p + 2] << 8 | B.b[p + 3] << 16
            v = vsl & 0xFFF
            sl = (vsl << 8) & 0xFFFFFFFF; sl = (sl - (1 << 32) if sl >> 31 else sl) >> 20
            si = so = sl / 32; p += 4
        elif quant == 6:
            f, v = B.u('2f', p); si = so = 0; p += 8
        else:
            fv = B.u32(p); f, v = fv & 0xFFF, (fv >> 12) & 0xFFFFF; si = so = 0; p += 4
        cles.append((f * fs, v * vs + vo, si, so))
    return interp, cles

def _valeurs(courbe, nb, defaut):
    """Valeur à chaque image 0..nb (même calcul que SPICA)."""
    x = np.full(nb + 1, defaut, np.float64)
    if courbe is None:
        return x
    interp, cles = courbe
    if len(cles) == 1:
        x[:] = cles[0][1]; return x
    if not cles:
        return x
    c = np.array([k[:2] + tuple(k[2:4]) for k in cles], np.float64)
    i = np.arange(nb + 1)
    avant = np.maximum(np.searchsorted(c[:, 0], i, 'right') - 1, 0)
    apres = np.minimum(np.searchsorted(c[:, 0], i, 'left'), len(c) - 1)
    apres[c[apres, 0] == c[-1, 0]] = len(c) - 1
    (f0, v0, _e, s0), (f1, v1, e1, _s) = c[avant].T, c[apres].T
    x = v0.copy()
    k = np.flatnonzero(f0 != f1) if interp else []
    if len(k):
        d, l = (i - f0)[k], (f1 - f0)[k]
        f0, v0, s0, v1, e1 = (t[k] for t in (f0, v0, s0, v1, e1))
        if interp == 1:
            x[k] = v0 + (v1 - v0) * d / l
        else:
            w = d / l
            x[k] = v0 + (v0 - v1) * (2 * w - 3) * w * w + (d * (w - 1)) * (s0 * (w - 1) + e1 * w)
    return x

def _emplacement(B, a, constant, existe):
    if not existe:
        return None
    if constant:
        return (0, [(0.0, B.u('f', a)[0], 0, 0)])
    return _courbe(B, B.u32(a))

def _anims(B, i_dico):
    a, n = B.dico(i_dico)
    out = []
    for k in range(n):
        p = B.u32(a + 4 * k)
        nom = B.chaine(p)
        nb = int(round(B.u('f', p + 8)[0]))
        e_a, e_n = B.liste(p + 12)
        elems = []
        for j in range(e_n):
            q = B.u32(e_a + 4 * j)
            elems.append((B.chaine(q), B.u('H', q + 4)[0], B.u('H', q + 6)[0], q + 8))
        out.append((nom, nb, elems))
    return out

def _quat_euler(r):
    cx, sx = np.cos(r[:, 0] / 2), np.sin(r[:, 0] / 2)
    cy, sy = np.cos(r[:, 1] / 2), np.sin(r[:, 1] / 2)
    cz, sz = np.cos(r[:, 2] / 2), np.sin(r[:, 2] / 2)
    return np.stack([sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz,
                     cx * cy * sz - sx * sy * cz, cx * cy * cz + sx * sy * sz], 1)

def lire_animation(d, squelette, materiaux=None):
    """Un fichier BCH d'animation -> [(nom, anim)] au format de gfbanm (Épée).
    Squelette, défilement de texture (yeux/bouche) et visibilité."""
    B = Bch(d)
    res = {}
    defaut = {o['nom']: o for o in squelette}
    def anim(nom, nb):
        if nom not in res:
            res[nom] = {'images': nb, 'ips': 30, 'os': {}, 'materiaux': {}, 'visibilite': {}}
        res[nom]['images'] = max(res[nom]['images'], nb)
        return res[nom]
    for nom, nb, elems in _anims(B, 8):
        an = anim(nom, nb); im = np.arange(nb + 1, dtype=np.float32)
        for nom_e, cible, prim, q in elems:
            o = defaut.get(nom_e)
            if o is None:
                continue
            if prim == 4:  # transformation (échelle, rotation Euler, translation)
                dr = B.u32(q)
                base = list(o['S']) + list(o['R']) + list(o['T'])
                cm, xm = 1 << 6, 1 << 16
                cl = []
                for e in range(9):
                    cl.append(_emplacement(B, q + 4 + 4 * e, dr & cm, not (dr & xm)))
                    cm <<= 1; xm <<= 1
                    if cm == 1 << 12: cm <<= 1
                c = np.stack([_valeurs(cl[e], nb, base[e]) for e in range(9)], 1)
                pis = {}
                if any(cl[0:3]): pis['S'] = (im, c[:, 0:3].astype(np.float32))
                if any(cl[3:6]): pis['R'] = (im, _quat_euler(c[:, 3:6]).astype(np.float32))
                if any(cl[6:9]): pis['T'] = (im, c[:, 6:9].astype(np.float32))
                if pis:
                    an['os'][nom_e] = pis
            elif prim == 7:  # quaternions déjà calculés, une valeur par image
                dr = B.u32(q); adrs = B.u('3I', q + 4)
                vals = []
                for e, (cm, xm, taille) in enumerate(((4, 32, 3), (2, 16, 4), (1, 8, 3))):
                    if dr & xm or not adrs[e]:
                        vals.append(None); continue
                    a_, nbv = adrs[e], 1
                    if not dr & cm:
                        _d, _f, _fl, a_, nbv = B.u('ffIII', adrs[e])
                    v = np.array(B.u('%df' % (taille * nbv), a_), np.float32).reshape(nbv, taille)
                    vals.append(v[np.clip(np.arange(nb + 1), 0, nbv - 1)])
                pis = {}
                if vals[0] is not None: pis['S'] = (im, vals[0])
                if vals[1] is not None: pis['R'] = (im, vals[1])
                if vals[2] is not None: pis['T'] = (im, vals[2])
                an['os'][nom_e] = pis
    for nom, nb, elems in _anims(B, 9):
        an = anim(nom, nb); im = np.arange(nb + 1, dtype=np.float32)
        for nom_e, cible, prim, q in elems:
            if cible != 21 or prim != 2:  # translation de la texture 0
                continue
            dr = B.u32(q)
            cu = _emplacement(B, q + 4, dr & 1, not dr & (1 << 8))
            cv = _emplacement(B, q + 8, dr & 2, not dr & (1 << 9))
            v = an['materiaux'].setdefault(nom_e, {})
            if cu: v['TU'] = (im, _valeurs(cu, nb, 0).astype(np.float32))
            if cv: v['TV'] = (im, _valeurs(cv, nb, 0).astype(np.float32))
    for nom, nb, elems in _anims(B, 10):
        an = anim(nom, nb); im = np.arange(nb + 1, dtype=np.float32)
        for nom_e, cible, prim, q in elems:
            if prim != 8:
                continue
            a_, n_ = B.liste(q + 12)
            bits = [(B.b[a_ + (i >> 3)] >> (i & 7)) & 1 for i in range(n_)] if a_ else [1]
            bits = np.array([bits[min(i, len(bits) - 1)] for i in range(nb + 1)])
            an['visibilite'][nom_e] = (im, bits)
    return list(res.items())

# --- mouvements du squelette (format « GF1 » de X/Y et ROSA) -----------------
def _u24(d, p):
    return d[p] | d[p + 1] << 8 | d[p + 2] << 16

def _squelette_gf1(d, p):
    nb = d[p]; p += 2
    infos = [(None, 0)]
    for _ in range(1, nb):
        infos.append((d[p], d[p + 1])); p += 3
    noms = ['Origin']
    for _ in range(1, nb):
        e = d.index(0, p); noms.append(d[p:e].decode('ascii', 'replace')); p = e + 1
    return [(noms[i], infos[i][1]) for i in range(nb)]

def _mouvement_gf1(d, p, sq):
    n_oct, nb = struct.unpack_from('<HH', d, p); p += 4
    octs = []; n_cles = 0; cur = 0
    for i in range(n_oct):
        if i & 7 == 0:
            cur = _u24(d, p); p += 3
        octs.append(cur & 7); cur >>= 3
        if octs[-1] > 5: n_cles += 1
    f16 = nb > 0xFF
    if f16 and p & 1: p += 1
    listes = []
    for _ in range(n_cles):
        if f16: c = struct.unpack_from('<H', d, p)[0]; p += 2
        else: c = d[p]; p += 1
        im = [0]
        for _ in range(c):
            if f16: im.append(struct.unpack_from('<H', d, p)[0]); p += 2
            else: im.append(d[p]); p += 1
        im.append(nb)
        listes.append(im)
    p = (p + 3) & ~3
    os_ = {}
    i_oct, elem, kl = 2, 0, 0
    while i_oct < n_oct:
        o = octs[i_oct]; i_oct += 1
        if o == 1:
            elem += 3; continue
        nom_os, drap = sq[elem // 9] if elem // 9 < len(sq) else ('?', 0)
        pistes = os_.setdefault(nom_os, {'monde': bool(drap & 8)})
        k = elem % 9
        if o == 0: c = (0, [(0, 0.0, 0, 0)])
        elif o in (2, 3, 4): c = (0, [(0, np.pi * {2: 0.5, 3: 1.0, 4: -0.5}[o], 0, 0)])
        elif o == 5: c = (0, [(0, struct.unpack_from('<f', d, p)[0], 0, 0)]); p += 4
        elif o == 6:
            im = listes[kl]; kl += 1
            v = struct.unpack_from('<%df' % len(im), d, p); p += 4 * len(im)
            c = (1, [(im[j], v[j], 0, 0) for j in range(len(im))])
        else:
            im = listes[kl]; kl += 1
            v = struct.unpack_from('<%df' % (2 * len(im)), d, p); p += 8 * len(im)
            # pente : même facteur 1/30 que SPICA
            c = (2, [(im[j], v[2 * j], v[2 * j + 1] / 30, v[2 * j + 1] / 30) for j in range(len(im))])
        pistes[k] = c
        elem += 1
    return nb, os_

def lire_mouvements(d, squelette):
    """Paquet de mouvements -> [(indice, anim)] au format gfbanm."""
    n = struct.unpack_from('<I', d, 0)[0]
    adrs = struct.unpack_from('<%dI' % n, d, 4)
    sq = _squelette_gf1(d, adrs[0])
    defaut = {o['nom']: o for o in squelette}
    res = []
    for i in range(1, n):
        if not adrs[i]:
            continue
        nb, os_ = _mouvement_gf1(d, adrs[i], sq)
        im = np.arange(nb + 1, dtype=np.float32)
        an = {'images': nb, 'ips': 30, 'os': {}, 'materiaux': {}, 'visibilite': {}}
        for nom, pis in os_.items():
            o = defaut.get(nom)
            if o is None:
                continue
            base = list(o['T']) + list(o['R']) + list(o['S'])
            c = np.stack([_valeurs(pis.get(k), nb, base[k]) for k in range(9)], 1)
            out = {}
            if any(k in pis for k in (0, 1, 2)): out['T'] = (im, c[:, 0:3].astype(np.float32))
            if any(k in pis for k in (3, 4, 5)): out['R'] = (im, _quat_euler(c[:, 3:6]).astype(np.float32))
            if any(k in pis for k in (6, 7, 8)): out['S'] = (im, c[:, 6:9].astype(np.float32))
            if out:
                an['os'][nom] = out
        res.append((i - 1, an))
    return res

def _sans_prefixe(nom):
    """« pm0025_00_ba10_waitA01 » -> « ba10_waitA01 » (aussi pour les animations
    prêtées par une autre forme, dont le préfixe n'est pas celui du modèle)."""
    import re
    return re.sub(r'^pm\d{4}_\d{2}_', '', nom)

# --- assemblage ----------------------------------------------------------------
def _matrices_monde(os_):
    """Matrices 4x4 (repos) de chaque os dans l'espace du modèle."""
    def locale(o):
        sx, sy, sz = o['S']; rx, ry, rz = o['R']
        cx, sx_ = np.cos(rx), np.sin(rx); cy, sy_ = np.cos(ry), np.sin(ry); cz, sz_ = np.cos(rz), np.sin(rz)
        Rx = np.array([[1, 0, 0], [0, cx, -sx_], [0, sx_, cx]])
        Ry = np.array([[cy, 0, sy_], [0, 1, 0], [-sy_, 0, cy]])
        Rz = np.array([[cz, -sz_, 0], [sz_, cz, 0], [0, 0, 1]])
        M = np.eye(4); M[:3, :3] = Rz @ Ry @ Rx @ np.diag([sx, sy, sz]); M[:3, 3] = o['T']
        return M
    out = [None] * len(os_)
    def monde(i):
        if out[i] is None:
            p = os_[i]['parent']
            out[i] = (monde(p) if 0 <= p < len(os_) and p != i else np.eye(4)) @ locale(os_[i])
        return out[i]
    for i in range(len(os_)):
        monde(i)
    return out

def vers_gfl2(m):
    """Modèle BCH -> même structure que gfl2.lire_modele, pour réutiliser
    vers_glb_3ds (UV « Maya », expressions, visibilité...)."""
    mats = {}
    for mt in m['materiaux']:
        c = mt['coords'][0]
        mats[mt['nom']] = {'nom': mt['nom'], 'unites': [{'texture': mt['textures'][0], 'unite': 0,
                           'echelle': c['echelle'], 'rotation': c['rotation'], 'translation': c['translation'],
                           'wrap': mt['wraps'][0]}] if mt['textures'][0] else []}
    noms_mat = [mt['nom'] for mt in m['materiaux']]
    mondes = None
    groupes = {}
    for me in m['maillages']:
        nom = m['noeuds'][me['noeud']] if me['noeud'] < len(m['noeuds']) else 'maillage%d' % me['noeud']
        for sm in me['sous']:
            v = dict(me['v'])
            # un seul os par sommet : le poids est une constante (1, 0, 0, 1) dont le dernier 1 n'est qu'un
            # remplissage ; gardé, il attachait à moitié la jambe gauche à l'os de la droite
            if gfl2.BIDX in v and gfl2.BWGT in v and v[gfl2.BWGT].shape[1] > v[gfl2.BIDX].shape[1]:
                v[gfl2.BWGT] = v[gfl2.BWGT].copy()
                v[gfl2.BWGT][:, v[gfl2.BIDX].shape[1]:] = 0
            if sm['peau'] != 1 and gfl2.POS in v:
                # os « rigide » : sommets rangés dans le repère de l'os -> espace du modèle
                if mondes is None:
                    mondes = _matrices_monde(m['os'])
                j = v.get(gfl2.BIDX, np.zeros((len(v[gfl2.POS]), 1)))[:, 0].astype(int)
                pal = np.array(sm['palette'] or [0])
                M = np.stack([mondes[pal[min(x, len(pal) - 1)]] for x in j])
                p = v[gfl2.POS][:, :3]
                v[gfl2.POS] = (np.einsum('nij,nj->ni', M[:, :3, :3], p) + M[:, :3, 3]).astype(np.float32)
                if gfl2.NRM in v:
                    nr = np.einsum('nij,nj->ni', M[:, :3, :3], v[gfl2.NRM][:, :3])
                    v[gfl2.NRM] = (nr / np.maximum(np.linalg.norm(nr, axis=1, keepdims=True), 1e-8)).astype(np.float32)
                w = np.zeros((len(p), 4), np.float32); w[:, 0] = 1
                v[gfl2.BWGT] = w
            # le tampon de sommets est commun à tous les sous-maillages : on ne
            # garde que les sommets de celui-ci (sinon des copies inutilisées,
            # rattachées aux os d'une autre palette, alourdissent le fichier)
            utiles, ind = np.unique(sm['indices'], return_inverse=True)
            v = {k: a[utiles] for k, a in v.items()}
            groupes.setdefault(nom, []).append({'v': v, 'indices': ind.astype(np.uint32), 'palette': sm['palette'],
                                                'materiau': noms_mat[me['materiau']] if me['materiau'] < len(noms_mat) else ''})
    maillages = [{'nom': nom, 'sous': sous} for nom, sous in groupes.items()]
    return {'os': m['os'], 'materiaux': mats, 'maillages': maillages}

def animations_paquet(paquet_brut, squelette, prefixe, nom_defaut):
    """Paquet d'animations ROSA (combat « PB », Poké Récré « PK »...) :
    [0] mouvements du squelette, [1] infos, puis plusieurs séries d'autant de
    BCH (visibilité, matériaux...) rangées dans le même ordre que les mouvements."""
    if not paquet_brut or paquet_brut[:1] != b'P':
        return []
    pk = gfl2.paquet(paquet_brut)
    if len(pk) < 3:
        return []
    n = (len(pk) - 2) // 4
    mouv = {}
    if pk[0][:4] != b'\0\0\0\0' and len(pk[0]) > 8:
        try:
            mouv = dict(lire_mouvements(pk[0], squelette))
        except Exception as e:
            print('   mouvements illisibles :', e)
    res = []
    for k in range(n):
        an = mouv.get(k)
        nom = None
        for serie in range(4):
            x = pk[2 + serie * n + k] if 2 + serie * n + k < len(pk) else b''
            if x[:3] != b'BCH':
                continue
            try:
                for nom_a, a in lire_animation(x, squelette):
                    nom = nom or nom_a
                    if an is None:
                        an = a
                    else:
                        an['materiaux'].update(a['materiaux']); an['visibilite'].update(a['visibilite'])
                        an['images'] = max(an['images'], a['images'])
            except Exception as e:
                print('   animation %d illisible : %s' % (k, e))
        if an is None:
            continue
        if nom:
            nom = _sans_prefixe(nom)
        res.append((nom or '%s_%02d' % (nom_defaut, k), an))
    return res

def animations_visage(paquet_brut, squelette, prefixe):
    """Paquet « PF » : animations des yeux et de la bouche (clignements...)."""
    res = []
    if not paquet_brut or paquet_brut[:1] != b'P':
        return res
    for x in gfl2.paquet(paquet_brut):
        if x[:3] != b'BCH':
            continue
        try:
            for nom, a in lire_animation(x, squelette):
                res.append((_sans_prefixe(nom), a))
        except Exception as e:
            print('   animation de visage illisible :', e)
    return res
