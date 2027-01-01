# -*- coding: utf-8 -*-
"""Particules des jeux Switch (nn::vfx, fichiers « VFXB ») : réglages, images et petites formes. Sert aux effets du
Téracristal (convertir_effets_tera.py) et aux éclairs du Dynamax (convertir_nuage_dynamax.py).

Écrit dans la sortie :
  effets/<effet>.json      réglages des émetteurs
  textures/<nom>.webp      images des particules
  formes/<nom>.json        petites formes 3D (géométrie intacte)
"""
import hashlib, json, os, struct

import numpy as np
from PIL import Image

import bntx, gfpak

RIEN, RIEN8 = 0xffffffff, 0xffffffffffffffff
TAILLE_MAX = 512


def sections(d, o):
    while True:
        m = d[o:o + 4]
        taille, enfant, suivant, attr, corps = struct.unpack_from('<5I', d, o + 4)
        yield o, m, taille, enfant, attr, corps, struct.unpack_from('<H', d, o + 0x1c)[0]
        if suivant == RIEN:
            return
        o += suivant


def chaine(b, o):
    return b[o:o + 0x60].split(b'\0')[0].decode('latin1')


def table(d, o, enfant):
    """Descripteurs GTNT / G3NT : [(identifiant, données)]"""
    q = o + enfant
    x, out = q + struct.unpack_from('<I', d, q + 0x14)[0], []
    while True:
        i, suite, n = struct.unpack_from('<QII', d, x)
        out.append((i, d[x + 16:x + 16 + n]))
        if not suite:
            return out
        x += suite


def _demi(a):
    return np.frombuffer(a, '<f2').astype(float)


def composante(d, o, pas, nv, fmt):
    brut = np.frombuffer(d, np.uint8, nv * pas - 0 if o + nv * pas <= len(d) else len(d) - o, o)
    n = {0x518: 12, 0x515: 8, 0x20e: 4, 0x10b: 4, 0x512: 4, 0x109: 2, 0x112: 4, 0x212: 4, 0x517: 8, 0x519: 16, 0x20b: 4, 0x209: 2}[fmt]
    if len(brut) < nv * pas:
        brut = np.concatenate([brut, np.zeros(nv * pas - len(brut), np.uint8)])
    b = brut.reshape(nv, pas)[:, :n].tobytes()
    if fmt in (0x518, 0x517, 0x519):
        return np.frombuffer(b, '<f4').reshape(nv, -1).astype(float)
    if fmt in (0x515, 0x512):
        return _demi(b).reshape(nv, -1)
    if fmt == 0x20e:
        u = np.frombuffer(b, '<u4')
        c = np.stack([(u >> k) & 1023 for k in (0, 10, 20)], 1).astype(int)
        return np.maximum(np.where(c > 511, c - 1024, c) / 511, -1)
    if fmt in (0x10b, 0x109):
        return np.frombuffer(b, np.uint8).reshape(nv, -1) / 255
    if fmt == 0x112:
        return np.frombuffer(b, '<u2').reshape(nv, -1) / 65535
    if fmt == 0x212:
        return np.maximum(np.frombuffer(b, '<i2').reshape(nv, -1) / 32767, -1)
    return np.maximum(np.frombuffer(b, np.int8).reshape(nv, -1) / 127, -1)


def formes_fres(d):
    """Modèles d'un FRES (version 9) : positions, couleurs, coordonnées, faces."""
    u = lambda f, o: struct.unpack_from('<' + f, d, o)
    tampon = u('Q', u('Q', 0xb0)[0] + 8)[0]
    out, o = [], -1
    while True:
        o = d.find(b'FMDL', o + 1)
        if o < 0:
            return out
        nm = u('Q', o + 8)[0]
        nom = d[nm + 2:nm + 2 + u('H', nm)[0]].decode()
        fv, fs = u('Q', o + 0x20)[0], u('Q', o + 0x28)[0]
        attrs, tailles, pas = u('Q', fv + 8)[0], u('Q', fv + 0x30)[0], u('Q', fv + 0x38)[0]
        dec, na, nb = u('IBB', fv + 0x48)
        nv = u('I', fv + 0x50)[0]
        x, tampons = tampon + dec, []
        for k in range(nb):
            x = (x + 7) & ~7
            tampons.append((x, u('I', pas + 16 * k)[0]))
            x += u('I', tailles + 16 * k)[0]
        f = {'nom': nom}
        for k in range(na):
            no = u('Q', attrs + 16 * k)[0]
            a = d[no + 2:no + 2 + u('H', no)[0]].decode()
            fmt = struct.unpack_from('>H', d, attrs + 16 * k + 8)[0]
            dec, ix = u('HH', attrs + 16 * k + 12)
            if a in ('_p0', '_n0', '_c0', '_u0', '_u1', '_u11'):
                f[{'_u11': '_u1'}.get(a, a)[1:]] = composante(d, tampons[ix][0] + dec, tampons[ix][1], nv, fmt)
        mail = u('Q', fs + 0x18)[0]
        fo, _prim, fi, compte, premier = u('5I', mail + 0x20)
        f['i'] = (np.frombuffer(d, ('<u1', '<u2', '<u4')[fi], compte, tampon + fo).astype(int) + premier)
        out.append(f)


def prim(b):
    """Ancien bloc de forme « PRIM » : tous les sommets sont rangés par 4 réels."""
    v = struct.unpack_from('<22I', b)
    ident = struct.unpack_from('<Q', b)[0]
    nbs, nbi, decs = v[2:14:2], v[14], v[15:21]
    f = {'nom': 'prim_%08x' % (ident & RIEN)}
    lit = lambda k: np.frombuffer(b, '<f4', nbs[k] * 4, decs[k]).reshape(-1, 4).astype(float)
    f['p0'] = lit(0)
    if nbs[1] == nbs[0]:
        f['n0'] = lit(1)
    if nbs[3] == nbs[0]:
        f['c0'] = lit(3)
    if nbs[4] == nbs[0]:
        f['u0'], f['u1'] = lit(4)[:, :2], lit(4)[:, 2:]
    f['i'] = np.frombuffer(b, '<u4', nbi, decs[5]).astype(int)
    return ident, f


def cles(d, o, n, comps):
    out = []
    for k in range(min(n, 8)):
        v = struct.unpack_from('<4f', d, o + 16 * k)
        out.append([round(x, 4) for x in (v[:comps] + v[3:])])
    return out


def emetteur(d, sec, idtex, idforme):
    o, _m, _t, _e, attr, corps, _n = sec
    b = o + corps
    f = lambda q, n=1: [round(x, 5) if abs(x) < 1e6 else 0 for x in struct.unpack_from('<%df' % n, d, b + q)]
    i = lambda q, n=1: list(struct.unpack_from('<%di' % n, d, b + q))
    o8 = lambda q, n=1: list(d[b + q:b + q + n])
    nk = i(0x60, 6)
    typ = o8(0x99c, 4)                             # couleur 0, 1, opacité 0, 1 : 0 fixe, 1 au hasard, 2 à clés sur la vie, 3 en boucle
    e = {
        'nom': chaine(d, b + 0x10), 'suit': d[b + 0x752],
        'pos': f(0x770, 3), 'posH': f(0x77c, 3), 'rot': f(0x788, 3), 'rotH': f(0x794, 3), 'ech': f(0x7a0, 3),
        'coup': d[b + 0x7f0], 'gravMonde': d[b + 0x7f1],
        'debut': i(0x7f4)[0], 'duree': i(0x7fc)[0], 'taux': f(0x800)[0], 'tauxH': i(0x804)[0], 'pas': i(0x808)[0], 'pasH': i(0x80c)[0],
        'dispersion': f(0x810)[0],
        'grav': [round(x * f(0xbc)[0], 5) for x in f(0xb0, 3)], 'air': f(0xc0)[0], 'centre': f(0xd0, 2),
        'vol': d[b + 0x838], 'arc': f(0x840, 3), 'creux': f(0x850)[0], 'ligneC': f(0x854)[0], 'ligneL': f(0x858)[0],
        'rayon': [round(x * y, 5) for x, y in zip(f(0x85c, 3), f(0x868, 3))],
        'infini': d[b + 0x8a8], 'face': d[b + 0x8aa], 'vie': i(0x8b8)[0], 'vieH': i(0x8bc)[0],
        'rayonne': f(0x964)[0], 'vit': f(0x968)[0], 'dir': f(0x96c, 3), 'angle': f(0x978)[0], 'cote': f(0x97c)[0], 'diff': f(0x980, 3), 'vitH': f(0x98c)[0],
        'r0': f(0x700, 3), 'rH': f(0x710, 3), 'rV': f(0x720, 3), 'rVH': f(0x730, 3), 'rSens': o8(0x8ad, 3),
        'taille': f(0x9c0, 3), 'tailleH': f(0x9cc, 3), 'kT': cles(d, b + 0x600, nk[4], 3), 'kP': cles(d, b + 0x680, nk[5], 1),
        'typ': typ, 'c0': f(0x9a0, 4), 'c1': f(0x9b0, 4),
        'kC0': cles(d, b + 0x3c0, nk[0], 3), 'kA0': cles(d, b + 0x440, nk[1], 1),
        'kC1': cles(d, b + 0x4c0, nk[2], 3), 'kA1': cles(d, b + 0x540, nk[3], 1),
        'melange': d[b + 0x89e], 'cotes': d[b + 0x89f], 'profondeur': d[b + 0x899],
        'comb': o8(0x8f8, 14), 'nuanceur': d[b + 0x908], 'deform': f(0x100, 2),
        'tex': [],
    }
    # Interrupteurs de rotation, un par axe : un axe éteint ne tourne pas du tout,
    # même si des angles sont restés dans le fichier (anneaux d'Hydromax, tornades).
    for axe, allume in enumerate(o8(0x8b0, 3)):
        if not allume:
            for k in ('r0', 'rH', 'rV', 'rVH'):
                e[k][axe] = 0.0
    boucle = o8(0x8d8, 5)                          # couleur 0, opacité 0, couleur 1, opacité 1, taille : clés répétées toutes les n images
    if any(boucle):
        e['boucle'] = [n if b_ else 0 for b_, n in zip(boucle, i(0x8e4, 5))]
    for k in range(3):
        t = struct.unpack_from('<Q', d, b + 0x9f0 + 0x20 * k)[0]
        if t == RIEN8 or t not in idtex:
            e['tex'].append(None)
            continue
        s, a, u = 0x110 + 0x90 * k, 0xa50 + 16 * k, 0x2c0 + 0x50 * k
        n = max(1, min(32, int(f(s)[0])))
        e['tex'].append({
            'f': idtex[t], 'bord': o8(0x9f8 + 0x20 * k, 2), 'an': o8(a, 9),
            'im': i(s + 0x10, n), 'freq': f(s + 4)[0], 'nb': f(s + 8)[0],
            'uv': f(u, 15), 'div': f(u + 0x48, 2)})
    p = struct.unpack_from('<Q', d, b + 0x8c8)[0]
    if p in idforme:
        e['forme'] = idforme[p]
    p = struct.unpack_from('<Q', d, b + 0x878)[0]
    if e['vol'] == 15 and p in idforme:
        e['volForme'] = idforme[p]
    if attr != RIEN:
        for s in sections(d, o + attr):
            c = s[0] + s[5]
            m = s[1].decode('latin1')
            if m[:2] == 'EA':                      # réglage de l'émetteur animé dans le temps
                actif, nb = struct.unpack_from('<BxxxI', d, c)
                boucle_, per = d[c + 1], struct.unpack_from('<I', d, c + 8)[0]
                if actif and 0 < nb <= 8:
                    k = [[round(x, 4) for x in struct.unpack_from('<4f', d, c + 12 + 16 * j)] for j in range(nb)]
                    e.setdefault('anim', {})[m] = {'k': k, 'n': per if boucle_ else 0}
            elif m == 'FRND':
                e['remous'] = [round(x, 4) for x in struct.unpack_from('<3f', d, c + 4)] + [struct.unpack_from('<f', d, c + 16)[0]]
            elif m == 'FSPN':
                v, axe = struct.unpack_from('<fI', d, c)
                e['tourne'] = [round(v, 5), axe, round(struct.unpack_from('<f', d, c + 8)[0], 5)]
            elif m == 'FCOV':
                e['aimant'] = [round(x, 4) for x in struct.unpack_from('<5f', d, c)]
    return e


class Convertisseur:
    prefixe = ''        # devant les noms d'images et de formes des autres jeux

    def __init__(self, romfs, sortie):
        self.romfs, self.sortie = romfs, sortie
        self.images, self.formes = {}, {}
        for x in ('effets', 'textures', 'formes', 'modeles'):
            os.makedirs(os.path.join(sortie, x), exist_ok=True)

    def ecrit(self, chemin, objet):
        with open(os.path.join(self.sortie, chemin), 'w', encoding='utf-8') as f:
            json.dump(objet, f, ensure_ascii=False, separators=(',', ':'))

    def image(self, nom, w, h, rgba, ordre):
        """Remet les canaux dans l'ordre voulu par le jeu (masques : rouge partout)."""
        nom = self.prefixe + nom
        a = np.frombuffer(rgba, np.uint8).reshape(h, w, 4)
        cle = hashlib.md5(rgba).hexdigest()[:8]
        if (nom, cle) in self.images:
            return self.images[nom, cle]
        plans = [np.zeros((h, w), np.uint8), np.full((h, w), 255, np.uint8)] + [a[..., k] for k in range(4)]
        im = Image.fromarray(np.stack([plans[c] for c in ordre], 2), 'RGBA')
        if max(w, h) > TAILLE_MAX:
            r = TAILLE_MAX / max(w, h)
            im = im.resize((max(1, int(w * r)), max(1, int(h * r))), Image.LANCZOS)
        fichier = nom if all(n != nom for n, _ in self.images) else nom + '_' + cle
        im.save(os.path.join(self.sortie, 'textures', fichier + '.webp'), quality=88, exact=True, method=4)
        self.images[nom, cle] = fichier
        return fichier

    def forme(self, f):
        cle = self.prefixe + f['nom']
        doc = {'i': [int(x) for x in f['i']]}
        for a, n in (('p', 3), ('n0', 3), ('c0', 4), ('u0', 2), ('u1', 2)):
            v = f.get('p0' if a == 'p' else a)
            if v is not None:
                doc[a] = [round(float(x), 4) for x in v[:, :n].ravel()]
        texte = json.dumps(doc, separators=(',', ':'))
        if self.formes.get(cle, texte) != texte:
            cle += '_' + hashlib.md5(texte.encode()).hexdigest()[:6]
        if cle not in self.formes:
            self.formes[cle] = texte
            with open(os.path.join(self.sortie, 'formes', cle + '.json'), 'w') as s:
                s.write(texte)
        return cle

    def effet(self, nom, d=None):
        p = os.path.join(self.romfs, 'bin/archive/battle/effect', nom + '.gfpak')
        if d is None and not os.path.exists(p):
            return False
        d = d or next((bytes(f['data']) for f in gfpak.lire(p) if f['data'][:4] == b'VFXB'), None)
        if d is None:
            return False
        idtex, idforme, ensembles = {}, {}, []
        for o, m, taille, enfant, _a, corps, n in sections(d, 0x40):
            if m == b'GRTF' and enfant != RIEN:
                b = d[o + corps:o + corps + taille]
                nb, infos = struct.unpack_from('<IQ', b, 0x24)
                ordre = []
                for k in range(nb):
                    q = struct.unpack_from('<Q', b, infos + 8 * k)[0]
                    ordre.append(b[q + 0x58:q + 0x5c])
                noms = {}
                for t, c in zip(bntx.lire(b), ordre):
                    noms[t[0]] = self.image(t[0], t[1], t[2], t[3], c)
                for i, x in table(d, o, enfant):
                    x = x.split(b'\0')[0].decode()
                    if x in noms:
                        idtex[i] = noms[x]
            elif m == b'G3PR' and enfant != RIEN and taille:
                b = d[o + corps:o + corps + taille]
                for (i, _x), f in zip(table(d, o, enfant), formes_fres(b)):
                    idforme[i] = self.forme(f)
            elif m == b'PRMA' and enfant != RIEN and n:
                for s in sections(d, o + enfant):
                    f = prim(d[s[0] + s[5]:s[0] + s[5] + s[2]])
                    if f:
                        idforme[f[0]] = self.forme(f[1])
            elif m == b'ESTA' and enfant != RIEN:
                ensembles = [s for s in sections(d, o + enfant)]
        liste = []

        def visite(debut, pere):
            for s in sections(d, debut):
                e = emetteur(d, s, idtex, idforme)
                if pere is not None:
                    e['pere'] = pere
                liste.append(e)
                moi = len(liste) - 1
                if s[3] != RIEN:
                    visite(s[0] + s[3], moi)
        for s in ensembles:
            if s[3] != RIEN:
                visite(s[0] + s[3], None)
        self.ecrit('effets/%s.json' % nom, liste)
        return True
