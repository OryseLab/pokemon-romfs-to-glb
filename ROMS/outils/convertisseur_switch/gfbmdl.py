# Lecture d'un modèle .gfbmdl (Épée/Bouclier, Let's Go) en tableaux numpy.
import numpy as np
from fb import racine

# (type numpy, octets) par format de buffer Game Freak
_FMT = {0: ('<f4', 4), 1: ('<f2', 2), 3: ('u1', 1), 5: ('<u2', 2), 8: ('u1', 1)}
# noms des attributs (numéros du format)
_NOM = {0: 'POS', 1: 'NRM', 2: 'TAN', 3: 'UV0', 4: 'UV1', 5: 'UV2', 6: 'UV3',
        7: 'COL0', 8: 'COL1', 9: 'COL2', 10: 'COL3', 11: 'JOINTS', 12: 'WEIGHTS',
        13: 'BITAN', 14: 'INCONNU'}

def lire(b):
    m = racine(b)
    mod = {'textures': m.vstr(2), 'materiaux': [], 'maillages': [], 'os': []}
    for mt in m.vtab(6):
        tex = []
        for tm in mt.vtab(11):
            p = tm.tab(2)
            tex.append({'sampler': tm.s_(0), 'index': tm.sc(1, 'i'),
                        'wrap': (p.sc(1, 'I'), p.sc(2, 'I')) if p else (0, 0)})
        mod['materiaux'].append({
            'nom': mt.s_(0), 'textures': tex,
            'switch': {x.s_(0): x.sc(1, 'B') for x in mt.vtab(12)},
            'val': {x.s_(0): x.sc(1, 'f') for x in mt.vtab(13)},
            'col': {x.s_(0): x.st(1, '3f') for x in mt.vtab(14)},
            'common_sw': {x.s_(0): x.sc(1, 'B') for x in (mt.tab(20).vtab(0) if mt.tab(20) else [])},
            'common_int': {x.s_(0): x.sc(1, 'i') for x in (mt.tab(20).vtab(1) if mt.tab(20) else [])},
        })
    for o in m.vtab(9):
        # Les index d'os des sommets renvoient à la liste des os SANS champ
        # « RigidCheck » (vérifié sur Zacian face à un modèle de référence).
        # L'ancienne règle « type == 1 » décalait les os (Spine1 au lieu de Spine2...).
        mod['os'].append({'nom': o.s_(0), 'skin': not o.has(10), 'parent': o.sc(2, 'i', -1),
                          # « segment scale compensate » (Maya) : l'os n'hérite pas
                          # de l'échelle de son parent
                          'ssc': bool(o.sc(4, 'B')),
                          'S': o.st(5, '3f') or (1, 1, 1), 'R': o.st(6, '3f') or (0, 0, 0),
                          'T': o.st(7, '3f') or (0, 0, 0)})
    groupes = m.vtab(7)
    for gi, me in enumerate(m.vtab(8)):
        attrs = [(a.sc(0, 'I'), a.sc(1, 'I'), a.sc(2, 'I')) for a in me.vtab(1)]
        stride = sum(_FMT[f][1] * n for _, f, n in attrs)
        data = me.vbytes(2)
        nv = len(data) // stride
        dt = np.dtype([(_NOM.get(t, 'A%d' % t), _FMT[f][0], (n,)) for t, f, n in attrs])
        v = np.frombuffer(data[:nv * stride], dtype=dt)
        champs = {}
        for t, f, n in attrs:
            nom = _NOM.get(t, 'A%d' % t)
            a = v[nom].astype(np.float32)
            if f == 8:  # « BytesAsFloat » : octet 0..255 -> 0..1
                a = a / 255.0
            champs[nom] = a
        polys = []
        for p in me.vtab(0):
            a, n = p.vec(1)
            polys.append((p.sc(0, 'I'), np.frombuffer(b[a:a + 2 * n], '<u2').copy()))
        g = groupes[gi] if gi < len(groupes) else None
        mod['maillages'].append({'v': champs, 'polys': polys,
                                 'os_groupe': g.sc(0, 'I') if g else 0})
    return mod
