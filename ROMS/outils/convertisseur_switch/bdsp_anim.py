# -*- coding: utf-8 -*-
# Animations de Perle Étincelante (Unity, « clips musculaires » génériques)
# -> même structure que gfbanm.lire (Épée) : {'images', 'ips', 'os': {nom:
# {'T','R','S': (images, valeurs)}}, 'materiaux': {}, 'visibilite': {}}.
#
# Un clip Unity range ses courbes en trois blocs, dans cet ordre :
#   1) « streamed » : images clés à coefficients cubiques (a, b, c, d) ;
#   2) « dense »    : une valeur par image, à fréquence fixe ;
#   3) « constant » : une seule valeur.
# Les liaisons (genericBindings) disent à quel os va chaque groupe de
# courbes : le chemin de l'os est donné par son CRC32 (« Origin/Waist/... »).
# Transform (typeID 4) : attribut 1 position (3), 2 rotation (4, quaternion),
# 3 échelle (3), 4 angles d'Euler en degrés (3).
# Unity compte en main gauche : X inversé, comme pour le modèle.
import math
import struct
import zlib

import numpy as np

IPS = 30.0


def _crc(chemin):
    return zlib.crc32(chemin.encode('utf-8')) & 0xFFFFFFFF


def chemins_os(os_):
    """CRC32 du chemin de chaque os (relatif à la racine du Pokémon) -> nom."""
    noms = {}
    for i, o in enumerate(os_):
        parties = []
        j = i
        while j >= 0 and os_[j]['parent'] >= 0:
            parties.append(os_[j].get('nom_unity', os_[j]['nom']))  # chemin Unity d'origine
            j = os_[j]['parent']
        chemin = '/'.join(reversed(parties))
        noms[_crc(chemin)] = o['nom']
    return noms


def _streamed(mots, nb_courbes):
    """Images clés « streamed » -> {courbe: [(temps, a, b, c, d)]}."""
    cles = {}
    b = struct.pack('<%dI' % len(mots), *mots)
    p = 0
    while p + 8 <= len(b):
        t, n = struct.unpack_from('<fI', b, p)
        p += 8
        for _ in range(n):
            i, a_, b_, c_, d_ = struct.unpack_from('<i4f', b, p)
            p += 20
            if math.isfinite(t) and 0 <= i < nb_courbes:
                cles.setdefault(i, []).append((t, a_, b_, c_, d_))
    return cles


def _eval(cles, temps):
    """Valeurs d'une courbe « streamed » aux temps donnés (segments cubiques)."""
    cles = sorted(cles)
    ts = np.array([k[0] for k in cles])
    out = np.empty(len(temps), np.float64)
    for j, t in enumerate(temps):
        k = max(0, int(np.searchsorted(ts, t, side='right')) - 1)
        t0, a, b, c, d = cles[k]
        dt = t - t0 if t >= t0 else 0.0
        out[j] = ((a * dt + b) * dt + c) * dt + d
    return out


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def _quat_euler_deg(e):
    """Angles d'Euler des clips (degrés) -> quaternion : q = Qz . Qy . Qx.
    Vérifié sur Onix (attente) contre la 7G : 0° d'écart sur la tête et le
    cou. L'ordre essayé avant (Qy . Qx . Qz, celui de l'éditeur Unity)
    tordait la tête de 144° et le cou de 15 à 20°."""
    x, y, z = [math.radians(v) / 2 for v in e]
    qx = (math.sin(x), 0.0, 0.0, math.cos(x))
    qy = (0.0, math.sin(y), 0.0, math.cos(y))
    qz = (0.0, 0.0, math.sin(z), math.cos(z))
    return _qmul(_qmul(qz, qy), qx)


def lire_clip(t, noms_os):
    """t : typetree d'un AnimationClip. Renvoie le dict façon gfbanm."""
    mc = t['m_MuscleClip']
    duree = float(mc['m_StopTime']) - float(mc['m_StartTime'])
    nb = max(1, int(round(duree * IPS)) + 1)
    temps = np.arange(nb) / IPS + float(mc['m_StartTime'])
    clip = mc['m_Clip']['data']
    st = clip['m_StreamedClip']
    n_s = int(st['curveCount'])
    de = clip['m_DenseClip']
    n_d = int(de['m_CurveCount'])
    co = clip['m_ConstantClip']['data']
    cles = _streamed(st['data'], n_s)
    dense = np.asarray(de['m_SampleArray'], np.float64)
    nf_d = int(de['m_FrameCount'])
    if n_d and nf_d:
        dense = dense[:nf_d * n_d].reshape(nf_d, n_d)
        t_d = float(de['m_BeginTime']) + np.arange(nf_d) / float(de['m_SampleRate'] or IPS)

    def courbe(i):
        if i < n_s:
            return _eval(cles[i], temps) if i in cles else None
        i -= n_s
        if i < n_d:
            return np.interp(temps, t_d, dense[:, i]) if nf_d else None
        i -= n_d
        if i < len(co):
            return np.full(nb, float(co[i]))
        return None
    os_ = {}
    mats, vis = {}, {}
    i = 0
    for b in t['m_ClipBindingConstant']['genericBindings']:
        nbc = (4 if b['attribute'] == 2 else 3) if b['typeID'] == 4 else 1
        nom_b = noms_os.get(b['path'], '') if b['typeID'] == 4 else ''
        if nom_b.startswith(('CusAnimMat_', 'CusAnimVis_')) and b['attribute'] == 1:
            # Os « porteurs » de Perle Étincelante : leur position (en
            # centièmes) donne une valeur de matériau ou une visibilité.
            #   CusAnimMat_<matériau>_UV_<réglage> : x = U, y = V (yeux, bouche,
            #     défilement des flammes) -> pistes de matériau d'Épée
            #   CusAnimVis_<morceau> : x = 1 visible, 0 caché
            cs = [courbe(i + k) for k in range(2)]
            if all(c is not None for c in cs):
                images = np.arange(nb, dtype=np.float32)
                x, y = cs[0] * 100.0, cs[1] * 100.0
                if nom_b.startswith('CusAnimVis_'):
                    vis[nom_b[len('CusAnimVis_'):]] = (images, (np.abs(x) > 0.5).astype(np.uint8))
                elif '_UV_' in nom_b:
                    mat, reg = nom_b[len('CusAnimMat_'):].split('_UV_', 1)
                    mats.setdefault(mat, {})[reg + 'U'] = (images, x.astype(np.float32))
                    mats.setdefault(mat, {})[reg + 'V'] = (images, y.astype(np.float32))
            i += nbc
            continue
        if b['typeID'] == 4 and b['path'] in noms_os:
            cs = [courbe(i + k) for k in range(nbc)]
            if all(c is not None for c in cs):
                v = np.stack(cs, 1)
                pistes = os_.setdefault(noms_os[b['path']], {})
                images = np.arange(nb, dtype=np.float32)
                if b['attribute'] == 1:
                    v[:, 0] *= -1
                    pistes['T'] = (images, v.astype(np.float32))
                elif b['attribute'] == 2:
                    v[:, 1] *= -1; v[:, 2] *= -1
                    pistes['R'] = (images, v.astype(np.float32))
                elif b['attribute'] == 3:
                    pistes['S'] = (images, v.astype(np.float32))
                elif b['attribute'] == 4:
                    q = np.array([_quat_euler_deg(e) for e in v], np.float32)
                    q[:, 1] *= -1; q[:, 2] *= -1
                    pistes['R'] = (images, q)
        i += nbc
    return {'images': nb, 'ips': IPS, 'os': os_, 'materiaux': mats, 'visibilite': vis}
