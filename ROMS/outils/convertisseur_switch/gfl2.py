# Lecture des modèles Pokémon 3DS (Soleil/Lune, Ultra-Soleil/Ultra-Lune) :
# format « GFL2 » de Game Freak. Structures reprises de SPICA (gdkchan).
# Les maillages sont stockés comme des commandes pour le GPU de la 3DS (PICA200).
import struct
import numpy as np

def paquet(d):
    """Paquet « PC », « PS »... : liste de sous-fichiers."""
    n = struct.unpack_from('<H', d, 2)[0]
    pos = [struct.unpack_from('<I', d, 4 + 4 * k)[0] for k in range(n + 1)]
    return [d[pos[k]:pos[k + 1]] for k in range(n)]

class _L:
    """Petit lecteur binaire séquentiel."""
    def __init__(s, b, p=0):
        s.b, s.p = b, p
    def u(s, f):
        v = struct.unpack_from('<' + f, s.b, s.p); s.p += struct.calcsize('<' + f)
        return v if len(v) > 1 else v[0]
    def octets(s, n):
        v = s.b[s.p:s.p + n]; s.p += n; return v
    def ch_octet(s):
        n = s.u('B'); return s.octets(n).decode('ascii', 'replace')
    def ch_int(s):
        n = s.u('i'); return s.octets(n).decode('ascii', 'replace')
    def ch_fixe(s, n):
        return s.octets(n).split(b'\0')[0].decode('ascii', 'replace')
    def aligne(s):
        if s.p & 0xF:
            s.p += 0x10 - (s.p & 0xF)
    def section(s):
        magie = s.ch_fixe(8); lg = s.u('I'); s.u('I')
        return magie, lg

def _commandes(cmds):
    """Décode un flux de commandes PICA en liste (registre, [paramètres])."""
    out = []
    i = 0
    while i + 1 < len(cmds):
        param = cmds[i]; cmd = cmds[i + 1]; i += 2
        reg = cmd & 0xFFFF
        extra = (cmd >> 20) & 0x7FF
        consecutif = (cmd >> 31) != 0
        if consecutif:
            for k in range(extra + 1):
                out.append((reg + k, [param]))
                if k < extra:
                    param = cmds[i]; i += 1
        else:
            ps = [param] + list(cmds[i:i + extra]); i += extra
            out.append((reg, ps))
        if i & 1:
            i += 1
    return out

def _f24(v):
    if v & 0x7FFFFF == 0:
        return 0.0 if not (v >> 23) & 1 else -0.0
    man = v & 0xFFFF; exp = ((v >> 16) & 0x7F) + 64; sig = (v >> 23) & 1
    return struct.unpack('<f', struct.pack('<I', (man << 7) | (exp << 23) | (sig << 31)))[0]

def _vec24(w0, w1, w2):
    return (_f24(w2 & 0xFFFFFF), _f24((w2 >> 24) | ((w1 & 0xFFFF) << 8)),
            _f24((w1 >> 16) | ((w0 & 0xFF) << 16)), _f24(w0 >> 8))

# noms d'attributs PICA
POS, NRM, TAN, COL, UV0, UV1, UV2, BIDX, BWGT = range(9)
_ECH = [1 / 127, 1 / 255, 1 / 32767, 1.0]
_DT = ['i1', 'u1', '<i2', '<f4']

def _uniforme0(cmds):
    """Valeur (x, y, z, w) de l'uniforme flottant 0 du vertex shader, ou None."""
    idx = 0; b32 = False; mots = [0, 0, 0]; val = None
    for reg, ps in _commandes(cmds):
        if reg == 0x2C0:
            idx = (ps[0] & 0xFF) << 2; b32 = (ps[0] >> 31) != 0
        elif 0x2C1 <= reg <= 0x2C8:
            for prm in ps:
                ui = (idx >> 2) & 0x5F
                if b32:
                    if ui == 0:
                        val = val or [0.0, 0.0, 0.0, 0.0]
                        val[3 - (idx & 3)] = struct.unpack('<f', struct.pack('<I', prm))[0]
                else:
                    mots[idx & 3] = prm
                    if idx & 3 == 2:
                        idx += 1
                        if ui == 0:
                            val = list(_vec24(*mots))
                idx += 1
    return val

def _maillage(L):
    magie, lg = L.section()
    debut = L.p
    L.u('I'); nom = L.ch_fixe(0x40); L.u('I')
    L.octets(32)
    n_sous, _bpv = L.u('Ii')
    L.octets(0x10)
    listes = []
    while True:
        lgc, idx, cnt, _pad = L.u('IIII')
        listes.append(struct.unpack_from('<%dI' % (lgc >> 2), L.b, L.p)); L.p += lgc
        if idx >= cnt - 1:
            break
    sous = []
    for _ in range(n_sous):
        # le nom est complété par des zéros/espaces : on les retire, sinon il ne
        # correspond plus au nom du matériau
        L.u('I'); nom_m = L.ch_int().split('\0')[0].strip()
        nb_os = L.u('B'); palette = list(L.octets(0x1F))[:nb_os]
        nv, ni, lv, li = L.u('iiii')
        sous.append({'materiau': nom_m, 'palette': palette, 'tailles': (nv, ni, lv, li)})
    for k, sm in enumerate(sous):
        formats = attrs = perm = 0
        nb_tot = 0; stride = 0
        fixes = {}; idx_fixe = 0; mots = [0, 0, 0]
        for reg, ps in _commandes(listes[k * 3]):
            p = ps[0]
            if reg == 0x201: formats |= p
            elif reg == 0x202: formats |= p << 32
            elif reg == 0x204: attrs |= p
            elif reg == 0x205:
                attrs |= (p & 0xFFFF) << 32; stride = (p >> 16) & 0xFF
            elif reg == 0x232: idx_fixe = p
            elif reg == 0x233: mots = [p, 0, 0]
            elif reg == 0x234: mots[1] = p
            elif reg == 0x235:
                mots[2] = p; fixes[idx_fixe] = tuple(mots)
            elif reg == 0x242: nb_tot = p + 1
            elif reg == 0x2BB: perm |= p
            elif reg == 0x2BC: perm |= p << 32
        liste_attr, liste_fixe = [], []
        for i in range(nb_tot):
            if (formats >> (48 + i)) & 1:
                nom_a = (perm >> (i * 4)) & 0xF
                v = np.array(_vec24(*fixes.get(i, (0, 0, 0))), np.float32)
                if nom_a in (COL, BWGT):
                    v = v / 255
                liste_fixe.append((nom_a, v))
            else:
                pi = (attrs >> (i * 4)) & 0xF
                nom_a = (perm >> (pi * 4)) & 0xF
                fmt = (formats >> (pi * 4)) & 0xF
                liste_attr.append((nom_a, fmt & 3, (fmt >> 2) + 1))
        adr = cnt = 0; prim = 0
        for reg, ps in _commandes(listes[k * 3 + 2]):
            if reg == 0x227: adr = ps[0]
            elif reg == 0x228: cnt = ps[0]
            elif reg == 0x25E: prim = ps[0] >> 8
        nv, ni, lv, li = sm['tailles']
        brut = L.octets(lv)
        p0 = L.p
        if adr >> 31:
            ind = np.frombuffer(L.b[p0:p0 + 2 * cnt], '<u2').astype(np.uint32)
        else:
            ind = np.frombuffer(L.b[p0:p0 + cnt], 'u1').astype(np.uint32)
        L.p = p0 + li
        # attributs entrelacés : chacun aligné sur la taille de sa composante
        n = len(brut) // stride if stride else 0
        tab = np.frombuffer(brut[:n * stride], np.uint8).reshape(n, stride) if n else None
        v = {}; o = 0
        for nom_a, f, el in liste_attr:
            t = np.dtype(_DT[f]).itemsize
            o = (o + t - 1) // t * t
            a = np.ascontiguousarray(tab[:, o:o + t * el]).view(_DT[f]).reshape(n, el).astype(np.float32)
            o += t * el
            if nom_a != BIDX:
                a = a * _ECH[f]
            v[nom_a] = a
        for nom_a, val in liste_fixe:
            v.setdefault(nom_a, np.tile(val[None, :4], (n, 1)))
        if prim == 1:  # bande de triangles -> triangles
            t_ = []
            for q in range(len(ind) - 2):
                a_, b_, c_ = ind[q], ind[q + 1], ind[q + 2]
                if a_ == b_ or b_ == c_ or a_ == c_:
                    continue
                t_ += [a_, b_, c_] if q % 2 == 0 else [b_, a_, c_]
            ind = np.array(t_, np.uint32)
        sm['v'] = v; sm['indices'] = ind
    L.p = debut + lg
    return {'nom': nom, 'sous': sous}

def _materiau(L):
    magie, lg = L.section()
    debut = L.p
    def hn():
        L.u('I'); return L.ch_octet()
    nom = hn(); shader = hn(); hn(); frag = hn()
    L.u('IIII')
    L.u('b'); assign = list(L.octets(6)); L.u('B')
    couleurs = [L.u('BBBB') for _ in range(12)]
    L.octets(4 * 10 + 4 * 9 + 4 + 16)
    n_unites = L.u('I')
    unites = []
    for _ in range(n_unites):
        tn = hn(); unite, mapping = L.u('BB')
        sc = L.u('ff'); rot = L.u('f'); tr = L.u('ff')
        wu, wv, mag, mi, lod = L.u('IIIII')
        unites.append({'texture': tn, 'unite': unite, 'echelle': sc, 'rotation': rot,
                       'translation': tr, 'wrap': (wu, wv), 'mapping': mapping, 'source_uv': 0})
    # réglages de fin de rendu : test alpha (découpe), mélange (transparence),
    # faces cachées (registres du GPU, comme dans SPICA)
    ops = {'alpha_test': None, 'melange': False, 'culling': 2, 'ecrit_profondeur': True}
    try:
        L.aligne()
        lg_c = L.u('I'); L.u('iIi'); L.octets(16)
        cmds = struct.unpack_from('<%dI' % (lg_c >> 2), L.b, L.p)
        # jeu de coordonnées de chaque unité (uniforme 0 du vertex shader, comme
        # « TextureSources » dans SPICA) : 0 = UV0, 1 = UV1...
        sources = _uniforme0(cmds)
        if sources is not None:
            for u in unites:
                if 0 <= u['unite'] < 4:
                    u['source_uv'] = int(round(sources[u['unite']]))
        for reg, ps in _commandes(cmds):
            q = ps[0]
            if reg == 0x104 and q & 1:
                ops['alpha_test'] = ((q >> 4) & 7, (q >> 8) & 255)
            elif reg == 0x100:
                ops['melange'] = bool((q >> 8) & 1)
            elif reg == 0x101:
                ops['fonction_melange'] = ((q >> 16) & 15, (q >> 20) & 15)
                ops['equation'] = q & 7
            elif reg == 0x040:
                ops['culling'] = q & 3
            elif reg == 0x107:
                ops['ecrit_profondeur'] = bool((q >> 12) & 1)
                ops['masque_couleur'] = (q >> 8) & 15
            elif reg == 0x105:
                ops['pochoir'] = {'actif': bool(q & 1), 'fonction': (q >> 4) & 7, 'masque_ecriture': (q >> 8) & 255,
                                  'reference': (q >> 16) & 255, 'masque': (q >> 24) & 255}
            elif reg == 0x106:
                ops['pochoir_op'] = (q & 7, (q >> 4) & 7, (q >> 8) & 7)
    except Exception:
        pass
    L.p = debut + lg
    return {'nom': nom, 'shader': shader, 'frag': frag, 'assign': assign, 'unites': unites,
            'constantes': couleurs[:6], 'diffuse': couleurs[11], 'ops': ops}

def ssc_par_defaut(nom, parent):
    """Os qui n'héritent pas de l'échelle de leur parent (« segment scale
    compensate »). Les modèles 3DS ne le disent pas, mais les mêmes Pokémon
    dans Épée le précisent : tous les vrais os le sont, sauf la racine,
    « Origin » et les repères d'effets « Eff... ». Sans ça, les animations
    qui écrasent la colonne à 80 % (attente de Pikachu) écrasaient aussi la
    tête et les bras."""
    return parent >= 0 and nom != 'Origin' and not nom.startswith('Eff')


def lire_modele(d):
    L = _L(d)
    L.u('II'); L.aligne()
    L.section()
    def table():
        n = L.u('I')
        return [(L.u('I'), L.ch_fixe(0x40))[1] for _ in range(n)]
    shaders = table(); textures = table(); materiaux = table(); maillages = table()
    L.octets(32); L.octets(64)
    lg_inc, off_inc = L.u('II'); L.u('Q')
    L.p += off_inc + lg_inc
    n_os = L.u('i'); L.octets(0xC)
    os_ = []
    for _ in range(n_os):
        nom = L.ch_octet(); parent = L.ch_octet(); drap = L.u('B')
        S = L.u('fff'); R = L.u('fff'); T = L.u('fff')
        os_.append({'nom': nom, 'parent_nom': parent, 'S': S, 'R': R, 'T': T, 'drap': drap})
    noms = {o['nom']: i for i, o in enumerate(os_)}
    for o in os_:
        o['parent'] = noms.get(o['parent_nom'], -1)
        o['ssc'] = ssc_par_defaut(o['nom'], o['parent'])
    L.aligne()
    n_lut, lg_lut = L.u('ii'); L.aligne()
    L.p += n_lut * (16 + lg_lut)
    mats = [_materiau(L) for _ in materiaux]
    mshs = [_maillage(L) for _ in maillages]
    return {'os': os_, 'materiaux': {m['nom']: m for m in mats}, 'maillages': mshs}

def lire_textures(d):
    """Paquet de textures -> {nom: (largeur, hauteur, RGBA en bytes)}."""
    out = {}
    for t in paquet(d):
        if len(t) < 0x80 or struct.unpack_from('<I', t, 0)[0] != 0x15041213:
            continue
        L = _L(t); L.u('II'); L.section()
        lg = L.u('I'); L.octets(0xC)
        nom = L.ch_fixe(0x40)
        w, h, fmt, _mip = L.u('HHHH'); L.octets(0x10)
        brut = L.octets(lg)
        try:
            out[nom] = (w, h, _decode(brut, w, h, fmt))
        except Exception:
            pass
    return out

_ZT = [0, 1, 8, 9, 2, 3, 10, 11, 16, 17, 24, 25, 18, 19, 26, 27, 4, 5, 12, 13, 6, 7, 14, 15,
       20, 21, 28, 29, 22, 23, 30, 31, 32, 33, 40, 41, 34, 35, 42, 43, 48, 49, 56, 57, 50, 51,
       58, 59, 36, 37, 44, 45, 38, 39, 46, 47, 52, 53, 60, 61, 54, 55, 62, 63]

def _decode(b, w, h, fmt):
    """Texture 3DS -> RGBA (lignes de haut en bas comme SPICA, image retournée)."""
    if fmt in (0x2A, 0x2B):
        return _etc1(b, w, h, fmt == 0x2B)
    bpp = {0x02: 2, 0x03: 3, 0x04: 4, 0x16: 2, 0x17: 2, 0x23: 2, 0x24: 2, 0x25: 1, 0x26: 1, 0x27: 1}.get(fmt)
    if bpp is None:
        raise ValueError('format %x' % fmt)
    px = np.frombuffer(b[:w * h * bpp], np.uint8).reshape(-1, bpp)
    if fmt == 0x04: rgba = px[:, [3, 2, 1, 0]]
    elif fmt == 0x03: rgba = np.c_[px[:, [2, 1, 0]], np.full(len(px), 255, np.uint8)]
    else:
        v = px[:, 0].astype(np.uint32) | (px[:, 1].astype(np.uint32) << 8 if bpp == 2 else 0)
        if fmt == 0x02:
            rgba = np.stack([((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63, (v & 31) * 255 // 31, np.full_like(v, 255)], 1)
        elif fmt == 0x16:
            rgba = np.stack([((v >> 12) & 15) * 17, ((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17], 1)
        elif fmt == 0x17:
            rgba = np.stack([((v >> 11) & 31) * 255 // 31, ((v >> 6) & 31) * 255 // 31, ((v >> 1) & 31) * 255 // 31, (v & 1) * 255], 1)
        elif fmt == 0x23:
            rgba = np.stack([px[:, 1], px[:, 1], px[:, 1], px[:, 0]], 1)
        elif fmt == 0x25:
            rgba = np.stack([px[:, 0]] * 3 + [np.full(len(px), 255, np.uint8)], 1)
        elif fmt == 0x26:
            rgba = np.stack([np.full(len(px), 255, np.uint8)] * 3 + [px[:, 0]], 1)
        elif fmt == 0x27:
            l_ = (px[:, 0] >> 4) * 17; a_ = (px[:, 0] & 15) * 17
            rgba = np.stack([l_, l_, l_, a_], 1)
        else:
            rgba = np.stack([px[:, 0], px[:, 1] if bpp > 1 else px[:, 0], np.zeros(len(px), np.uint8), np.full(len(px), 255, np.uint8)], 1)
    rgba = rgba.astype(np.uint8)
    out = np.zeros((h, w, 4), np.uint8)
    z = np.array(_ZT); zx = z & 7; zy = z >> 3
    k = 0
    for ty in range(0, h, 8):
        for tx in range(0, w, 8):
            out[ty + zy, tx + zx] = rgba[k:k + 64]; k += 64
    return out.tobytes()  # 1re ligne de données = haut de l image (V inversé par vers_glb)

def _etc1(b, w, h, alpha):
    import texture2ddecoder as t2d
    bw, bh = w // 4, h // 4
    lin = bytearray(bw * bh * 8)
    alph = np.zeros((h, w), np.uint8)
    p = 0
    for ty in range(0, h, 8):
        for tx in range(0, w, 8):
            for t, (ox, oy) in enumerate(((0, 0), (4, 0), (0, 4), (4, 4))):
                if alpha:
                    a64 = struct.unpack_from('<Q', b, p)[0]; p += 8
                    for px_ in range(4):
                        for py_ in range(4):
                            alph[ty + oy + py_, tx + ox + px_] = ((a64 >> (((px_ * 4) + py_) * 4)) & 15) * 17
                blk = b[p:p + 8][::-1]; p += 8
                bx, by = (tx + ox) // 4, (ty + oy) // 4
                o = (by * bw + bx) * 8
                lin[o:o + 8] = blk
    bgra = np.frombuffer(t2d.decode_etc1(bytes(lin), w, h), np.uint8).reshape(h, w, 4)
    rgba = bgra[:, :, [2, 1, 0, 3]].copy()
    rgba[:, :, 3] = alph if alpha else 255
    return rgba.tobytes()
