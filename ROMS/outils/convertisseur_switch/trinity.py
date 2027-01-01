# Lecture des modèles Trinity (Écarlate/Violet, Légendes Z-A) :
# .trmdl (liste), .trskl (squelette), .trmsh (maillages), .trmbf (données),
# .trmtr (matériaux). Schémas : projet PokeDocs (pkZukan).
import numpy as np
from fb import racine

# type de donnée Trinity -> (type numpy, nombre de composantes, normalisé)
_TYPES = {20: ('u1', 4, True), 22: ('u1', 4, False), 36: ('<u4', 1, False), 37: ('<i4', 1, False),
          39: ('<u2', 4, True), 43: ('<f2', 4, False), 48: ('<f4', 2, False), 51: ('<f4', 3, False),
          54: ('<f4', 4, False)}
_NOM = {1: 'POS', 2: 'NRM', 3: 'TAN', 4: 'BITAN', 5: 'COL', 6: 'UV', 7: 'JOINTS', 8: 'WEIGHTS'}

def lire_squelette(b):
    sk = racine(b)
    os_ = []
    for nd in sk.vtab(1):
        t = nd.tab(1)
        os_.append({'nom': nd.s_(0), 'parent': nd.sc(4, 'i', -1), 'rig': nd.sc(5, 'i', -1),
                    'S': t.st(0, '3f') if t else (1, 1, 1), 'R': t.st(1, '3f') if t else (0, 0, 0),
                    'T': t.st(2, '3f') if t else (0, 0, 0),
                    # os déformant : n'hérite pas de l'échelle du parent (comme Épée)
                    'ssc': nd.sc(5, 'i', -1) >= 0})
    # les index d'os des sommets renvoient au numéro « rig » (liste des os
    # déformants) : on note pour chaque numéro le nœud correspondant
    rig = {}
    for i, o in enumerate(os_):
        if o['rig'] >= 0:
            rig[o['rig']] = i
    return os_, rig

def lire_maillages(b_msh, b_buf):
    ms = racine(b_msh)
    bf = racine(b_buf).vtab(1)
    out = []
    for k, me in enumerate(ms.vtab(1)):
        va = me.vtab(3)[0]
        stride = va.vtab(1)[0].sc(0, 'I')
        attrs = [(a.sc(1, 'I'), a.sc(2, 'I'), a.sc(3, 'I'), a.sc(4, 'I')) for a in va.vtab(0)]
        buf = bf[k]
        vb = buf.vtab(1)[0].vbytes(0)
        ib = buf.vtab(0)[0].vbytes(0)
        nv = len(vb) // stride
        brut = np.frombuffer(vb[:nv * stride], np.uint8).reshape(nv, stride)
        v = {}
        for attr, couche, typ, pos in attrs:
            if typ not in _TYPES:
                continue
            dt, n, norm = _TYPES[typ]
            taille = np.dtype(dt).itemsize * n
            a = np.ascontiguousarray(brut[:, pos:pos + taille]).view(dt).reshape(nv, n).astype(np.float32)
            if norm:
                a = a / (255.0 if np.dtype(dt).itemsize == 1 else 65535.0)
            nom = _NOM.get(attr, 'A%d' % attr) + ('' if couche == 0 else str(couche))
            v.setdefault(nom, a)
        ptype = me.sc(2, 'I')
        idt = ['u1', '<u2', '<u4', '<u8'][ptype]
        idx = np.frombuffer(ib, idt).astype(np.uint32)
        polys = [(mi.s_(3), idx[mi.sc(1, 'I'):mi.sc(1, 'I') + mi.sc(0, 'I')]) for mi in me.vtab(4)]
        out.append({'nom': me.s_(12) or me.s_(0), 'forme': me.s_(0), 'v': v, 'polys': polys})
    return out

def lire_animation(b):
    """.tranm : même codage des pistes d'os qu'Épée (gfbanm)."""
    import gfbanm
    r = racine(b)
    info = r.tab(0)
    pistes = {}
    ba = r.tab(1)
    for t in (ba.vtab(0) if ba else []):
        pistes[t.s_(0)] = {'S': gfbanm._piste(t, 1, 2, 0, False),
                           'R': gfbanm._piste(t, 3, 4, 0, True),
                           'T': gfbanm._piste(t, 5, 6, 0, False)}
    return {'images': info.sc(1, 'I') if info else 0, 'ips': (info.sc(2, 'I') if info else 30) or 30, 'os': pistes}

def lire_materiaux(b):
    t = racine(b)
    mats = {}
    for mt in t.vtab(1):
        tex = {x.s_(0): {'fichier': x.s_(1), 'slot': x.sc(2, 'I')} for x in mt.vtab(2)}
        samp = mt.vtab(3)
        for nom, d in tex.items():
            s = samp[d['slot']] if d['slot'] < len(samp) else None
            d['wrap'] = (s.sc(9, 'I'), s.sc(10, 'I')) if s else (0, 0)
        if 'BaseColorMap' in tex and 'LayerMaskMap' in tex:   # fond uni repete, carte des couches en miroir (flammes de Flamigator)
            tex['BaseColorMap']['wrap'] = tuple(6 if b_ == 1 and m_ == 6 else b_ for b_, m_ in zip(tex['BaseColorMap']['wrap'], tex['LayerMaskMap']['wrap']))
        sh = {}
        for s in mt.vtab(1):
            for v in s.vtab(1):
                sh[v.s_(0)] = v.s_(1)
        mats[mt.s_(0)] = {'nom': mt.s_(0), 'textures': tex,
                          'shader': [s.s_(0) for s in mt.vtab(1)], 'options': sh,
                          'f': {x.s_(0): x.sc(1, 'f') for x in mt.vtab(4)},
                          'f4': {x.s_(0): x.st(1, '4f') for x in mt.vtab(7)},
                          'alpha': mt.s_(15) or 'Opaque'}
    return mats
