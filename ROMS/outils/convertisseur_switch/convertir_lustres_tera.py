# -*- coding: utf-8 -*-
# Lustres teracristal de Violet (les 18 types + Stellaire). Lance par
# LANCER.bat tera :
#   python convertir_lustres_tera.py ARC_DU_ROMFS_VIOLET SORTIE
# Le « lustre » (nom officiel) = trois pieces assemblees, chacune un effet :
#   _crown  : la petite couronne posee sur la tete  -> noeud « couronne »
#   _core   : la gemme au centre de la couronne      -> noeud « coeur »
#   _flower : le gros bijou au-dessus (fontaine Eau) -> noeud « bijou »
# Le fichier .trsot qui les place ne contient aucun decalage (echelles a 1) :
# les trois maillages sont deja a la bonne place autour de la meme origine.
# Ou sont-elles ? Ce ne sont pas des modeles de Pokemon mais des EFFETS de
# combat : effect/battle_ej/ej_transform_endNN (NN = type 00..17, 99 =
# Stellaire). Chaque effet est un fichier VFXB (format d'effet Nintendo) qui
# contient :
#   - un petit BFRES (signature « FRES ») avec le maillage de la piece ;
#   - un BNTX avec ses textures (upt_3_ej_<type>_color1601 = palette).
# On lit le BFRES a la main (une seule version, v9, dans ces fichiers) et on
# ecrit un .glb simple : maillage + texture, sans ombrage (comme dans le jeu,
# ou la couronne est un effet lumineux et non un objet eclaire).
# Sortie : SORTIE/lustres_tera/lustre_tera_NN_<type>.glb
import io
import json
import os
import re
import struct
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import bntx, trinity, trpak  # noqa: E402
import glb  # noqa: E402

TEMOIN = 'lustres-tera-v22'
# Ordre interne des types dans Ecarlate/Violet (99 = Stellaire)
TYPES = ['normal', 'combat', 'vol', 'poison', 'sol', 'roche', 'insecte', 'spectre', 'acier',
         'feu', 'eau', 'plante', 'electrik', 'psy', 'glace', 'dragon', 'tenebres', 'fee']


def U(b, o, f='<Q'):
    return struct.unpack_from(f, b, o)[0]


def _nom(f, p):
    return f[p + 2:p + 2 + U(f, p, '<H')].decode('latin1') if p else ''


def _attribut(f, base, n, fmt, off, stride):
    """Lit un attribut de sommet ; renvoie un tableau float32 (n, k)."""
    brut = np.frombuffer(f, np.uint8, n * stride, base).reshape(n, stride)[:, off:]
    def comme(dt, k):
        return np.ascontiguousarray(brut[:, :np.dtype(dt).itemsize * k]).view(dt).reshape(n, k).astype(np.float32)
    if fmt == 0x1505:  # 4 demi-flottants
        return comme('<f2', 4)
    if fmt == 0x1805:  # 3 flottants
        return comme('<f4', 3)
    if fmt == 0x1705:  # 2 flottants
        return comme('<f4', 2)
    if fmt == 0x1205:  # 2 demi-flottants
        return comme('<f2', 2)
    if fmt == 0x1201:  # 2 x 16 bits non signes normalises
        return comme('<u2', 2) / 65535
    if fmt == 0x1202:  # 2 x 16 bits signes normalises
        return np.maximum(comme('<i2', 2) / 32767, -1)
    if fmt == 0x0901:  # 2 x 8 bits non signes normalises
        return comme('u1', 2) / 255
    if fmt == 0x0e02:  # normale 10/10/10/2 signee : 3 champs de 10 bits
        v = np.ascontiguousarray(brut[:, :4]).view('<u4').reshape(n).astype(np.int64)
        r = np.stack([(v >> s) & 0x3ff for s in (0, 10, 20)], 1)
        r = np.where(r >= 512, r - 1024, r) / 511
        return np.maximum(r, -1).astype(np.float32)
    if fmt == 0x0b01:  # 4 x 8 bits non signes normalises (souvent la couleur)
        return comme('u1', 4) / 255
    if fmt == 0x0b02:  # 4 x 8 bits signes normalises
        return np.maximum(comme('i1', 4) / 127, -1)
    if fmt == 0x1601:  # 4 x 16 bits non signes normalises
        return comme('<u2', 4) / 65535
    if fmt == 0x1602:  # 4 x 16 bits signes normalises
        return np.maximum(comme('<i2', 4) / 32767, -1)
    return None  # format inconnu : attribut ignore (pas besoin de tout arreter)


def lire_bfres(f):
    """[(nom, positions, normales, uv, indices, chaines)] pour un BFRES v9 Switch.
    Positions des champs relevees sur ces fichiers (offsets en octets)."""
    donnees = U(f, U(f, 0xb0) + 8)  # BufferInfo : debut des sommets/indices
    chaines = set(re.findall(rb'[ -~]{4,}', f[U(f, 0x16, '<H'):U(f, 0x16, '<H') + U(f, 0xd8, '<I') + 0x20]))
    out = []
    for k in range(U(f, 0xdc, '<H')):
        M = U(f, 0x28) + 0x78 * k  # bloc FMDL = 0x78 octets (0x70 ratait le 2e modele : tige Eau, chandelier Feu)
        for s in range(U(f, M + 0x6a, '<H')):
            S = U(f, M + 0x28) + 0x60 * s
            V = U(f, S + 0x10)
            n = U(f, V + 0x50, '<I')
            stride = U(f, U(f, V + 0x38), '<I')       # etat du tampon 0 : pas
            base = donnees + U(f, V + 0x48, '<I')      # tampon 0 des sommets
            att = {}
            A = U(f, V + 8)
            for a in range(U(f, V + 0x4c, '<B')):
                e = A + 16 * a
                if U(f, e + 14, '<H') == 0:
                    v_ = _attribut(f, base, n, U(f, e + 8, '<I'), U(f, e + 12, '<H'), stride)
                    if v_ is None:
                        print('  format de sommet ignore : %#x (%s)' % (U(f, e + 8, '<I'), _nom(f, U(f, e))))
                    else:
                        att[_nom(f, U(f, e))] = v_
            me = U(f, S + 0x18)                         # LOD 0 seulement
            typ_i, cnt = U(f, me + 0x28, '<I'), U(f, me + 0x2c, '<I')
            dt = {0: '<u1', 1: '<u2', 2: '<u4'}[typ_i]
            ind = np.frombuffer(f, dt, cnt, donnees + U(f, me + 0x20, '<I')).astype(np.uint32)
            ind = ind + U(f, me + 0x30, '<I')
            uv = att.get('_u0')
            if uv is not None:
                # V tel quel. (Une version l'inversait d'apres la couronne
                # seule : faux. Compare aux captures du jeu le 23/12/2026 :
                # diamant Normal translucide et monture doree, bougies Feu
                # pales et chandelier rouge, tige au losange de la fontaine Eau.)
                uv = uv[:, :2].copy()
            out.append((_nom(f, U(f, S + 8)), att['_p0'][:, :3], att.get('_n0'), uv, ind, chaines, att.get('_c0')))
    return out


def ecrire_glb(chemin, pieces, nom_noeud, eclat=None, stellaire=False, franc=False, teinte=(1.0, 1.0, 1.0), verre_type=False, yeux=None):
    """pieces : [(nom de piece, [(nom, pos, nor, uv, ind, image PIL ou None)])].
    Un noeud par piece, enfants d'un noeud racine.
    eclat : texture scintillante du jeu (upt_0_light0601). En jeu, l'effet la
    pose selon l'angle de vue (facettes irisees du cristal) : on la declare en
    « sphere map » dans les extras, au format que spheres3D de la visionneuse lit deja
    (meme format que les cristaux de Diancie)."""
    binr = io.BytesIO(); vues, acc, meshes, mats, texs, imgs = [], [], [], [], [], []
    def vue(data, cible=None):
        while binr.tell() % 4: binr.write(b'\0')
        v = {'buffer': 0, 'byteOffset': binr.tell(), 'byteLength': len(data)}
        if cible: v['target'] = cible
        binr.write(data); vues.append(v); return len(vues) - 1
    def accesseur(a, typ, ct, cible, minmax=False):
        d = {'bufferView': vue(np.ascontiguousarray(a).tobytes(), cible), 'componentType': ct,
             'count': int(a.shape[0]), 'type': typ}
        if minmax:
            d['min'] = a.min(0).tolist(); d['max'] = a.max(0).tolist()
        acc.append(d); return len(acc) - 1
    i_eclat = None  # texture scintillante, ajoutee une seule fois
    for piece, morceaux, couleur, _rot in pieces:
      prims = []
      # Noyau (gemme) : ses faces « lumineuses » (couleur de sommet _c0 = 10,
      # les autres valent 1) forment le centre blanc et brillant. On les sort
      # en morceau a part (blanc lumineux, opaque) ; le reste de la gemme est
      # translucide (OPACITE_COEUR) pour qu'on voie ce centre.
      liste = []
      for m in morceaux:
          nom, pos, nor, uv, ind, img, c0 = (tuple(m) + (None,))[:7]
          if img is not None and img.info.get('icone'):
              liste.append((nom, pos, nor, uv, ind, img, 'icone'))
          elif piece == 'coeur' and c0 is not None and (c0[:, 0] > 1).any():
              tri = ind.reshape(-1, 3); lum = (c0[:, 0] > 1)[tri].all(1)
              liste.append((nom, pos, nor, uv, tri[~lum].reshape(-1), img, 'gemme'))
              liste.append((nom + '_lueur', pos, nor, uv, tri[lum].reshape(-1), img, 'lueur'))
          else:
              liste.append((nom, pos, nor, uv, ind, img, 'coeur' if piece == 'coeur' else ''))
      for nom, pos, nor, uv, ind, img, genre in liste:
          if len(ind) == 0:
              continue
          at = {'POSITION': accesseur(pos.astype(np.float32), 'VEC3', 5126, 34962, True)}
          if nor is not None:
              l = np.linalg.norm(nor[:, :3], axis=1, keepdims=True); l[l == 0] = 1
              at['NORMAL'] = accesseur((nor[:, :3] / l).astype(np.float32), 'VEC3', 5126, 34962)
          # Materiau eclaire et non « unlit » : la sphere map de la visionneuse a
          # besoin des normales. La palette sert aussi d'emissif pour garder
          # l'aspect lumineux d'un effet.
          mat = {'name': nom, 'doubleSided': True,
                 'pbrMetallicRoughness': {'metallicFactor': 0, 'roughnessFactor': 0.3}}
          if uv is not None and img is not None and genre == 'icone':
              # noyau : l'icone gemme du type telle quelle (pas de palette)
              at['TEXCOORD_0'] = accesseur(uv.astype(np.float32), 'VEC2', 5126, 34962)
              imgs.append({'bufferView': vue(glb.png(img)), 'mimeType': 'image/png', 'name': nom})
              texs.append({'source': len(imgs) - 1, 'sampler': 0})
              mat['pbrMetallicRoughness']['baseColorTexture'] = {'index': len(texs) - 1}
              mat['emissiveTexture'] = {'index': len(texs) - 1}
              mat['emissiveFactor'] = [0.6, 0.6, 0.6]
              mat['alphaMode'] = 'BLEND'
          elif uv is not None and img is not None:
              at['TEXCOORD_0'] = accesseur(uv.astype(np.float32), 'VEC2', 5126, 34962)
              # Cristal : en jeu, l'effet ajoute sur chaque piece des couches
              # blanches / bord lumineux / eclat (emetteurs white_all,
              # add_fresnel_color, flash) qui delavent la palette. On garde la
              # teinte mais on l'eclaircit vers le blanc (captures Poképédia :
              # fantome lavande pale, tete de mort rose pale, ampoule claire).
              a_ = np.asarray(img.convert('RGBA')).astype(np.float32)
              # Transparence par sommet : la ou la palette est blanche ou grise
              # (peu saturee, claire), c'est du verre incolore (ampoule
              # Electrik : on voit l'eclair jaune dedans ; diamant Normal).
              h_, w_ = a_.shape[:2]
              px = a_[(np.clip(uv[:, 1], 0, 0.9999) * h_).astype(int), (np.clip(uv[:, 0] % 1, 0, 0.9999) * w_).astype(int), :3] / 255
              sat = px.max(1) - px.min(1)
              verre = (sat < 0.12) & (px.max(1) > 0.55)
              alpha = np.where(verre, OPACITE_VERRE, OPACITE).astype(np.float32)
              # le verre prend la lueur du type (materiau jewel_mNN du jeu,
              # EmissionColor) : ampoule Electrik jaune, verre Feu rose...
              rgb = np.ones((len(alpha), 3), np.float32)
              rgb[verre] = np.asarray(teinte, np.float32) * TEINTE_VERRE + (1 - TEINTE_VERRE)
              at['COLOR_0'] = accesseur(np.concatenate([rgb, alpha[:, None]], 1), 'VEC4', 5126, 34962)
              g_ = 0.92 if stellaire or franc else PALETTE_GARDEE   # Stellaire : couleurs franches (image HOME)
              a_[..., :3] = a_[..., :3] * g_ + 255 * (1 - g_)
              img = Image.fromarray(a_.clip(0, 255).astype(np.uint8), 'RGBA')
              imgs.append({'bufferView': vue(glb.png(img)), 'mimeType': 'image/png', 'name': nom})
              texs.append({'source': len(imgs) - 1, 'sampler': 0})
              mat['pbrMetallicRoughness']['baseColorTexture'] = {'index': len(texs) - 1}
              mat['emissiveTexture'] = {'index': len(texs) - 1}
              mat['emissiveFactor'] = [0.55, 0.55, 0.55]
              # transparence seulement si la texture a de vrais trous
              if img.mode == 'RGBA' and (np.asarray(img)[..., 3] < 250).any():
                  mat['alphaMode'] = 'BLEND'
          if eclat is not None and nor is not None:
              if i_eclat is None:
                  imgs.append({'bufferView': vue(glb.png(eclat.convert('RGB'))), 'mimeType': 'image/png', 'name': 'upt_0_light0601'})
                  texs.append({'source': len(imgs) - 1, 'sampler': 0}); i_eclat = len(texs) - 1
              mat['extras'] = {'parametres_jeu': {'switch': {'SphereMapEnable': True},
                                                  'col': {'SphereMapColor': [1, 1, 1]},
                                                  'val': {'SphereMapColorVal': 0.9}},
                               'textures_jeu': [{'role': 'SphereMapTex', 'nom': 'upt_0_light0601',
                                                 'jeuTexture': {'index': i_eclat}}]}
          # teinte de l'emetteur : multiplie la palette (ou seule couleur si
          # pas de palette : Stellaire). Au-dela de 1, l'emissif prend le relais.
          if genre == 'icone':
              couleur = (1.0, 1.0, 1.0)
          base = [min(x, 1.0) for x in couleur]
          mat['pbrMetallicRoughness']['baseColorFactor'] = base + [1.0]
          mat['emissiveFactor'] = [min(0.55 * x, 1.0) for x in couleur]
          if 'emissiveTexture' not in mat:
              mat['emissiveFactor'] = [min(0.35 * x, 1.0) for x in couleur]
          # Tous les lustres : cristal translucide aux reflets arc-en-ciel
          # (captures du jeu). Le voile « softedge » du Stellaire est plus leger.
          mat.setdefault('extensions', {})['KHR_materials_iridescence'] = {
              'iridescenceFactor': 1.0 if stellaire else 0.8, 'iridescenceIor': 1.3,
              'iridescenceThicknessMinimum': 200, 'iridescenceThicknessMaximum': 600}
          mat['alphaMode'] = 'BLEND'
          # Transparence (analyse des captures du jeu) : les lustres sont
          # opaques, sauf le verre Electrik (ampoule) et la gemme du noyau ;
          # le voile « softedge » du Stellaire (2e coque sur la 1re) reste leger.
          if genre == 'icone':
              mat['emissiveFactor'] = [0.6, 0.6, 0.6]
          elif genre == 'lueur' and yeux is not None:
              # Les deux YEUX du noyau (cpt_0_mark1608 : yeux blancs cernes de
              # gris), poses sur sa face avant (faces « _c0 = 10 ») sur la
              # couleur de la gemme. UV ramenes au cadre de cette face.
              u_ = uv[:, :2].copy() if uv is not None else np.zeros((len(pos), 2), np.float32)
              sel = np.unique(ind)
              lo, hi = u_[sel].min(0), u_[sel].max(0)
              u_ = (u_ - lo) / np.maximum(hi - lo, 1e-6)
              fond = Image.new('RGBA', yeux.size, tuple(int(255 * min(x, 1.0)) for x in couleur) + (255,))
              fond.alpha_composite(yeux)
              at['TEXCOORD_0'] = accesseur(u_.astype(np.float32), 'VEC2', 5126, 34962)
              imgs.append({'bufferView': vue(glb.png(fond.convert('RGB'))), 'mimeType': 'image/png', 'name': nom})
              texs.append({'source': len(imgs) - 1, 'sampler': 0})
              mat['pbrMetallicRoughness']['baseColorTexture'] = {'index': len(texs) - 1}
              mat['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 1.0, 1.0, 1.0]
              mat['emissiveTexture'] = {'index': len(texs) - 1}
              mat['emissiveFactor'] = [0.8, 0.8, 0.8]
              mat['alphaMode'] = 'OPAQUE'
              at.pop('COLOR_0', None)
          elif genre == 'lueur':
              mat['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 1.0, 1.0, 1.0]
              mat['emissiveFactor'] = [1.0, 1.0, 1.0]
              mat.pop('emissiveTexture', None)
              mat['alphaMode'] = 'OPAQUE'
              at.pop('COLOR_0', None)
          elif nom in ('onde_verre', 'iris_verre'):
              mat['pbrMetallicRoughness']['baseColorFactor'][3] = 0.86 if nom == 'onde_verre' else 0.5
              at.pop('COLOR_0', None)
          elif 'soft' in nom:
              mat['pbrMetallicRoughness']['baseColorFactor'][3] = 0.45
          elif genre in ('gemme', 'coeur'):
              mat['pbrMetallicRoughness']['baseColorFactor'][3] = 0.78 if stellaire else 0.94 if franc else OPACITE_COEUR
              at.pop('COLOR_0', None)
          elif verre_type and 'COLOR_0' in at:
              mat['pbrMetallicRoughness']['baseColorFactor'][3] = 1.0
          else:
              mat['alphaMode'] = 'OPAQUE'
              mat['pbrMetallicRoughness']['baseColorFactor'][3] = 1.0
              at.pop('COLOR_0', None)
          if franc and genre == '' and piece == 'bijou':
              mat['emissiveFactor'] = [0.32, 0.32, 0.32]
          mats.append(mat)
          prims.append({'attributes': at, 'indices': accesseur(ind.astype(np.uint32), 'SCALAR', 5125, 34963),
                        'material': len(mats) - 1})
      meshes.append({'name': piece, 'primitives': prims})
    j = {'asset': {'version': '2.0', 'generator': TEMOIN},
         'scene': 0, 'scenes': [{'nodes': [0]}],
         'nodes': [{'name': nom_noeud, 'children': list(range(1, len(meshes) + 1))}]
                  + [{'name': m['name'], 'mesh': k} for k, m in enumerate(meshes)],
         'meshes': meshes, 'materials': mats, 'accessors': acc, 'bufferViews': vues,
         'buffers': [{'byteLength': 0}]}
    if imgs:
        j.update(images=imgs, textures=texs, samplers=[{'magFilter': 9729, 'minFilter': 9987}])
    # Rotation lente de chaque piece autour de Y (comme l'effet en jeu) :
    # un tour complet en boucle, 9 cles (quaternions tous les 45 degres).
    canaux, echant = [], []
    for k, (piece, _m, _c, rot) in enumerate(pieces):
        if not rot:
            continue
        duree = 2 * np.pi / (abs(rot) * IMAGES_PAR_SECONDE)
        t = np.linspace(0, duree, 9).astype(np.float32)
        ang = np.sign(rot) * np.linspace(0, 2 * np.pi, 9)
        q = np.stack([np.zeros(9), np.sin(ang / 2), np.zeros(9), np.cos(ang / 2)], 1).astype(np.float32)
        a_t = accesseur(t[:, None], 'SCALAR', 5126, None, True); acc[a_t]['min'] = [float(t[0])]; acc[a_t]['max'] = [float(t[-1])]
        echant.append({'input': a_t, 'output': accesseur(q, 'VEC4', 5126, None), 'interpolation': 'LINEAR'})
        canaux.append({'sampler': len(echant) - 1, 'target': {'node': k + 1, 'path': 'rotation'}})
    if canaux:
        j['animations'] = [{'name': 'rotation', 'channels': canaux, 'samplers': echant}]
    j['extensionsUsed'] = ['KHR_materials_iridescence']
    glb.ecrire(chemin, j, binr.getvalue())


PIECES = (('crown', 'couronne'), ('core', 'coeur'), ('flower', 'bijou'))
IMAGES_PAR_SECONDE = 60
PALETTE_GARDEE = 0.6  # part de la couleur de palette (le reste : blanc du cristal)
OPACITE = 0.8         # cristal legerement translucide
OPACITE_VERRE = 0.3   # parties blanches/grises de la palette = verre incolore
TEINTE_VERRE = 0.6    # force de la lueur du type sur ce verre
OPACITE_COEUR = 0.55  # gemme du noyau : on voit son centre lumineux a travers


def teinte_type(rf, t):
    """Couleur de lueur du type : EmissionColor du materiau de peau
    teracristal effect/materials/jewel_mNN (Normal 10,10,10 ; Feu 16,4,4 ;
    Electrik 13,13,1), ramenee a 1 au maximum."""
    nom = f'arc/effectmaterialsjewel_m{t}jewel_m{t}.trmtr.trpak'
    try:
        b = list(rf.paquet(rf.noms.index(nom)).values())[0]
        m = next(iter(trinity.lire_materiaux(b).values()))
        c = m['f4']['EmissionColor'][:3]
        mx = max(c)
        return tuple(x / mx for x in c) if mx > 0 else (1.0, 1.0, 1.0)
    except Exception:
        return (1.0, 1.0, 1.0)  # les effets Nintendo comptent en images de 1/60 s


def reglages_emetteur(d):
    """(couleur RVB, vitesse de rotation en rad/image) du premier emetteur
    (celui qui dessine la piece). Positions relevees le 23/12/2026 en
    comparant les 19 types : octet 2744 = couleur multipliee a la piece
    (couronne Feu 3,0,0 ; Eau 0,2,1 ; Stellaire 0,0.69,1), 2776 = intensite ;
    1032 (coeur) ou 1112 (couronne, bijou) = rotation autour de Y (-0,009)."""
    e = d.find(b'EMTR')
    if e < 0 or U(d, e + 4, '<I') < 2788:
        return (1.0, 1.0, 1.0), 0.0
    f = lambda o: U(d, e + o, '<f')
    col = [f(2744 + 4 * k) * f(2776 + 4 * k) for k in range(3)]
    if not all(0 <= x <= 20 for x in col):
        col = [1.0, 1.0, 1.0]
    rot = f(1032) or f(1112)
    return tuple(col), (rot if abs(rot) < 1 else 0.0)


def position_emetteur(d):
    """(x, y, z) du premier emetteur : place de la piece dans le lustre (octet 2184)."""
    e = d.find(b'EMTR')
    if e < 0 or U(d, e + 4, '<I') < 2200:
        return (0.0, 0.0, 0.0)
    v = tuple(U(d, e + 2184 + 4 * k, '<f') for k in range(3))
    return v if all(abs(x) < 5 for x in v) else (0.0, 0.0, 0.0)


# Lustres des 18 types : pieces de l'effet permanent ej_NN. « bandeau » : petite couronne posee sur la
# tete ; « uni » : sa couleur est celle de l'emetteur « crown », sans palette. « corps » : le bijou.
# Les doublures « soft » (halo additif du jeu) ne sont pas dessinees.
PIECES_TYPES = {
    '00': ('ring', True, ('diamond1', 'tume')), '01': ('ej_fighting_belt', True, ('kakutou', 'efect')),
    '02': ('ring', True, ('locator86',)), '03': ('candle', True, ('scall_hard', 'head', 'eye')),
    '04': ('ring', True, ('body_hard9',)), '05': ('step', True, ('roof_rock1',)),
    '06': ('ring1', True, ('body',)), '07': ('haka', True, ('body_hard', 'eye')),
    '08': ('ring', False, ('steel_hard',)), '09': ('ring', True, ('pill', 'body_hard')),
    '10': ('ring', True, ('pill', 'water_body_hard')), '11': ('wreath_main03', True, ('flower_new2',)),
    '12': ('ring', True, ('body_hard1', 'parts_hard')), '13': ('ring3', True, ('eye_hard', 'eye_center')),
    '14': ('ring1', True, ('ice_body3',)), '15': ('ring1', False, ('body_hard', 'wing_hard', 'eye1')),
    '16': ('ring', True, ('frame1',)), '17': ('ribbon', True, ('body_hard',))}


def emetteurs(d):
    """{nom d'emetteur: couleur RVB lineaire x intensite} d'un VFXB (donnees a l'octet h[5] du bloc)."""
    out = {}
    for m in re.finditer(rb'EMTR', d):
        h = struct.unpack_from('<8I', d, m.start()); b = m.start() + h[5]
        if h[1] < 2520 or b + 2512 > len(d):
            continue
        nom = d[b + 16:b + 80].split(b'\0')[0].decode('latin1')
        c, i = struct.unpack_from('<3f', d, b + 2464), struct.unpack_from('<3f', d, b + 2496)
        out.setdefault(nom, tuple(float(x * y) for x, y in zip(c, i)))
    return out


def pieces_type(rf, t):
    """Lustre permanent d'un des 18 types : [(piece, morceaux, couleur, rotation)] et texture d'eclat."""
    nom = f'arc/effectbattle_ejej_{t}ej_{t}_0.trsot.trpak'
    if nom not in rf.noms or t not in PIECES_TYPES:
        return [], None
    vus = {}
    for d in rf.paquet(rf.noms.index(nom)).values():
        d = bytes(d)
        q = re.search(rb'ej_(crown|core)\d\d', d[:3000]) if d[:4] == b'VFXB' else None
        if q:
            vus.setdefault(q.group(1).decode(), d)
    if set(vus) != {'crown', 'core'}:
        return [], None
    tex = {}
    for d in vus.values():
        for m in re.finditer(rb'BNTX\0\0\0\0', d):
            for n, w, h, rgba, *_ in bntx.lire(d[m.start():m.start() + U(d, m.start() + 0x1c, '<I')]):
                tex.setdefault(n, Image.frombytes('RGBA', (w, h), rgba))
    pal = next((im for n, im in tex.items() if '_color16' in n), None)
    cr = {}
    for m in morceaux_vfxb(vus['crown']):
        cr.setdefault(m[0].split('__')[0], m)
    co = {m[0].split('__')[0]: m for m in morceaux_vfxb(vus['core'])}
    bandeau, uni, corps = PIECES_TYPES[t]
    if pal is None or bandeau not in cr or any(c not in cr for c in corps) or 'core_test_core_test1' not in co:
        return [], None
    e_cr, e_co = emetteurs(vus['crown']), emetteurs(vus['core'])
    blanc = (1.0, 1.0, 1.0)
    def m_(x, img, nom_=None):
        return (nom_ or x[0], x[1], x[2], x[3] if img is not None else None, x[4], img, None)
    # Dragon : le jeu pose la palette en lumiere sur un fond presque noir (dragon noir, ailes rouges)
    pal_corps = pal
    if t == '15':
        a = np.asarray(pal.convert('RGBA')).astype(np.float32); h = a.shape[0] // 2
        a[:h, :, :3] *= 0.42
        pal_corps = Image.fromarray(a.astype(np.uint8), 'RGBA')
    c_b = e_cr.get('crown', blanc) if uni else e_cr.get('crown_base', blanc)
    if t == '08':
        c_b = tuple(min(1.0, 2 * x) for x in c_b)
    if t == '16':
        c_b = (0.045, 0.045, 0.055)   # couronne d'epines : presque noire en jeu (vu par l'utilisateur)
    pieces = [('couronne', [m_(cr[bandeau], None if uni else pal)], c_b, 0.0)]
    x, y, z = position_emetteur(vus['core'])
    g = co['core_test_core_test1']; dec = np.array([x, y, z], np.float32)
    gemme = [(g[0], np.asarray(g[1], np.float32) + dec, g[2], None, g[4], None, None)]
    yeux = tex.get('cpt_0_mark1608')
    if yeux is not None:
        # les deux yeux mechants, sur la face avant (z max de la gemme)
        yeux = yeux.copy(); yeux.info['icone'] = True
        zf = float(np.asarray(g[1])[:, 2].max()) + 0.004
        q = np.array([[-.1, -.125, zf], [.1, -.125, zf], [-.1, .125, zf], [.1, .125, zf]], np.float32) + dec
        gemme.append(('eye1_yeux', q, np.array([[0, 0, 1]] * 4, np.float32), np.array([[0, 1], [1, 1], [0, 0], [1, 0]], np.float32),
                      np.array([0, 1, 2, 1, 3, 2], np.uint32), yeux, None))
    # Acier, Tenebres, Spectre : gemme noire ou gris fonce (l'emetteur donne le gris de son reflet)
    c_g = {'07': (0.09, 0.09, 0.1), '08': (0.025, 0.025, 0.03), '16': (0.025, 0.025, 0.03)}.get(t) or e_co.get('core_ura', blanc)
    pieces.append(('coeur', gemme, c_g, 0.0))
    bijou = []
    for c in corps:
        if c == 'efect':
            # onde de choc du type Combat : turquoise franc (emetteur daia1_ura_Copy1 : 0,51 ; 1 ; 1)
            onde = Image.new('RGBA', (8, 8), (70, 225, 225, 255))
            bijou.append(m_(cr[c], onde, 'onde_verre'))
        elif c == 'eye_hard':
            # oeil du type Psy : l'iris rose (case en bas a gauche de la palette) est du cristal
            # transparent, on voit la pupille (eye_center) au travers
            x_ = cr[c]; tri = np.asarray(x_[4]).reshape(-1, 3); u = np.asarray(x_[3])[tri].mean(1)
            iris = (u[:, 0] < 0.5) & (u[:, 1] > 0.5)
            bijou.append(m_(tuple(x_[:4]) + (tri[~iris].reshape(-1),) + tuple(x_[5:]), pal_corps))
            bijou.append(m_(tuple(x_[:4]) + (tri[iris].reshape(-1),) + tuple(x_[5:]), pal_corps, 'iris_verre'))
        elif c == 'eye_center':
            bijou.append(m_(cr[c], Image.new('RGBA', (8, 8), (70, 8, 130, 255))))   # pupille violet fonce (visible de face, irisPsy3D)
        else:
            bijou.append(m_(cr[c], pal_corps))
    pieces.append(('bijou', bijou, blanc, 0.0))
    return pieces, tex.get('upt_0_light0601')


def pieces_stellaire(rf):
    """Pieces du lustre Stellaire permanent (effet ej_99 ; « ej_transform_end99 » n'est que celui de
    la transformation, teinte en cyan). Verifie le 29/12/2026 sur l'image HOME :
      couronne : pointes (locator22) SANS palette = blanches ; joyaux (crown_jewel1) = 18 cases ;
      bijou    : petite Terapagos turquoise a tete bleue et etoile bleue (body_h, body_h1), ses yeux (eye1) ;
      coeur    : anneau de 18 gemmes (core_h) et leurs vrais symboles (core_icon, planche core1601).
    La palette upt_3_ej_nj_color1601 se lit V tel quel, comme celle des autres types (elle etait
    inversee : couronne bariolee, joyaux cyan). Terapagos n'affiche pas l'anneau (ej_99_trtl)."""
    def lire(nom, noyau):
        if nom not in rf.noms:
            return {}, (0, 0, 0), {}
        for d in rf.paquet(rf.noms.index(nom)).values():
            d = bytes(d)
            if d[:4] != b'VFXB' or noyau not in d[:3000]:
                continue
            tex = {}
            for m in re.finditer(rb'BNTX\0\0\0\0', d):
                for n, w, h, rgba, *_ in bntx.lire(d[m.start():m.start() + U(d, m.start() + 0x1c, '<I')]):
                    tex[n] = Image.frombytes('RGBA', (w, h), rgba)
            return {m[0].split('__')[0]: m for m in morceaux_vfxb(d)}, position_emetteur(d), tex
        return {}, (0, 0, 0), {}
    cr, p_cr, t_cr = lire('arc/effectbattle_ejej_99ej_crown99.ptcl.trpak', b'ej_crown99')
    co, p_co, t_co = lire('arc/effectbattle_ejej_99ej_99_0.trsot.trpak', b'ej_core99')
    nj, planche, yeux = t_cr.get('upt_3_ej_nj_color1601'), t_co.get('upt_3_ej_nj_core1601'), t_cr.get('cpt_0_mark1608')
    if not (nj and planche and {'body_h', 'locator22', 'crown_jewel1'} <= set(cr) and {'core_h', 'core_icon'} <= set(co)):
        return []
    planche = planche.copy(); planche.info['icone'] = True
    def pose(m, dy, img, c0=False):
        return (m[0], np.asarray(m[1], np.float32) + np.array([0, dy, 0], np.float32), m[2], m[3] if img is not None else None, m[4], img, None)
    def devant(m, cristal):
        """Decalques (yeux, symboles) : le jeu les dessine a travers le cristal ; on les pose juste
        devant sa face, sinon ils sont caches dedans."""
        P, X = np.array(m[1], np.float32), np.asarray(cristal[1], np.float32)
        tri = np.asarray(m[4]).reshape(-1, 3)
        for k in range(0, len(tri), 2):
            ids = np.unique(tri[k:k + 2]); c = P[ids].mean(0)
            a, b_, c_ = P[tri[k]]
            n = np.cross(b_ - a, c_ - a); n = n / max(np.linalg.norm(n), 1e-9)
            if n @ (c * np.array([1, 0, 1])) < 0:
                n = -n
            r = np.linalg.norm(np.cross(X - c, n), axis=1); t = (X - c) @ n
            pres = t[(r < np.linalg.norm(P[ids] - c, axis=1).max()) & (np.abs(t) < 0.12)]
            P[ids] += n * ((float(pres.max()) if len(pres) else 0.0) + 0.004)
        return (m[0], P) + tuple(m[2:])
    cr['eye1'] = devant(cr['eye1'], cr['body_h']) if 'eye1' in cr else None
    co['core_icon'] = devant(co['core_icon'], co['core_h'])
    blanc = (1.0, 1.0, 1.0)
    couronne = [pose(cr['locator22'], p_cr[1], None), pose(cr['crown_jewel1'], p_cr[1], nj)]
    bijou = [pose(cr['body_h'], p_cr[1], nj)]
    if yeux is not None and cr.get('eye1') is not None:
        yeux = yeux.copy(); yeux.info['icone'] = True
        bijou.append(pose(cr['eye1'], p_cr[1], yeux))
    anneau = [pose(co['core_h'], p_co[1], nj), pose(co['core_icon'], p_co[1], planche)]
    return [('couronne', couronne, blanc, 0.0), ('coeur', anneau, blanc, -0.009), ('bijou', bijou, blanc, 0.0)]


def numeros_internes(rf):
    """{'1130': 1021} : numero du dossier de modele (pmNNNN) -> numero interne d'espece du jeu, celui
    des fiches de lustre. Egal au numero national jusqu'au 916, different apres (9e generation)."""
    from fb import racine, T
    nom = 'arc/pokemoncatalogcatalogpoke_resource_table.trpmcatalog.trpak'
    if nom not in rf.noms:
        return {}
    b = next((bytes(d) for d in rf.paquet(rf.noms.index(nom)).values() if b'pm0025_' in bytes(d)), None)
    if b is None:
        return {}
    out = {}
    for x in racine(b).vtab(1):
        if not (x._off(0) and x._off(1)):
            continue
        q = x.pos + x._off(1); q += U(b, q, '<I'); m = re.match(rb'pm(\d{4})/', b[q + 4:q + 12])
        q = x.pos + x._off(0); t = T(b, q + U(b, q, '<I'))
        if m and t._off(0):
            out.setdefault(m.group(1).decode(), U(b, t.pos + t._off(0), '<H'))
    return out


def placement_lustres(rf):
    """Fiches du jeu (world/data/gem/gem) : ou poser le lustre de chaque Pokemon. Une fiche par
    « numero national _ sexe _ forme » ; pour chacun des 19 types (Normal .. Fee, Stellaire) :
    os d'accroche, position et rotation (degres) dans le repere de l'os, echelle. Le Stellaire a
    presque partout la meme echelle que les autres types. Terapagos Stellaire (1021_0_02) n'y suit
    pas la regle : le script du jeu le pose sur l'os waist_a, 0,16 plus haut, a l'echelle 0,3, SANS l'anneau
    de gemmes (effet ej_99_trtl : l'emplacement core99 est vide) ; sa couronne a lui le remplace."""
    from fb import racine, T
    nom = 'arc/worlddatagemgemgem_array.bfbs.trpak'
    if nom not in rf.noms:
        return {}
    b = next((bytes(d) for d in rf.paquet(rf.noms.index(nom)).values() if bytes(d[4:8]) != b'BFBS'), None)
    if b is None:
        return {}
    def ch(t, i):
        f = t._off(i)
        if not f:
            return None
        q = t.pos + f + U(b, t.pos + f, '<I')
        return b[q + 4:q + 4 + U(b, q, '<I')].decode()
    out = {}
    for x in racine(b).vtab(0):
        if not (x._off(3) and x._off(4)):
            continue
        q = x.pos + x._off(4); t = T(b, q + U(b, q, '<I'))
        fiches = []
        for i in range(19):
            v = [round(z, 4) for z in struct.unpack_from('<7f', b, x.pos + x._off(3) + 28 * i)]
            fiches.append([ch(t, i)] + v)
        # une seule fiche si les 19 sont pareilles ; sinon {type: fiche} pour celles qui different
        base = max(fiches, key=fiches.count)
        out[ch(x, 0)] = {'base': base, 'types': {str(i if i < 18 else 99): f for i, f in enumerate(fiches) if f != base}}
    out['1021_0_02'] = {'base': ['waist_a', 0.16, 0.0, 0.0, 0.0, 0.0, -90.0, 0.3], 'types': {}, 'vertical': True, 'sans_anneau': True}
    return out


def morceaux_vfxb(d, textures_ext=None):
    """[(nom, pos, nor, uv, ind, palette)] de tous les modeles d'un VFXB.
    textures_ext : textures d'un autre effet, pour un VFXB qui n'a pas de BNTX
    (l'effet « down » reutilise celles de l'effet « end »)."""
    textures = dict(textures_ext or {})
    for m in re.finditer(rb'BNTX\0\0\0\0', d):
        for n, w, h, rgba, *_ in bntx.lire(d[m.start():m.start() + U(d, m.start() + 0x1c, '<I')]):
            textures[n] = Image.frombytes('RGBA', (w, h), rgba)
    out = []
    for m in re.finditer(rb'FRES    ', d):
        f = d[m.start():m.start() + U(d, m.start() + 0x1c, '<I')]
        for nom, pos, nor, uv, ind, chaines, c0 in lire_bfres(f):
            img = next((im for n, im in textures.items() if n.encode() in chaines), None)
            if img is None:
                img = next((im for n, im in textures.items() if '_color' in n), None)
            out.append((nom, pos, nor, uv, ind, img, c0))
    return out


def pieces_en_plus(rf, t, connus, textures_end=None):
    """Modeles du lustre presents dans l'effet « down » du type (le lustre qui
    se brise) mais absents de l'effet « end ». Cas trouve le 23/12/2026 : le fil
    (filament en zigzag) de l'ampoule Electrik, « parts_hard », n'existe que
    dans ej_transform_down12. Les maillages generiques de l'animation
    (upm_, ump_, fx_) sont ignores."""
    out = []
    for nom in rf.noms:
        if f'ej_transform_down{t}ej' not in nom:
            continue
        for d in rf.paquet(rf.noms.index(nom)).values():
            if d[:4] != b'VFXB':
                continue
            try:
                ms = morceaux_vfxb(d, textures_end)
            except Exception:
                continue
            for m in ms:
                if m[0] not in connus and not m[0].startswith(('upm_', 'ump_', 'fx_')):
                    connus.add(m[0]); out.append(m)
    return out


def texture_effet(rf, nom_paquet, nom_tex):
    """Une texture nommee, cherchee dans les VFXB d'un paquet d'effet."""
    if nom_paquet not in rf.noms:
        return None
    for d in rf.paquet(rf.noms.index(nom_paquet)).values():
        if d[:4] != b'VFXB':
            continue
        for m in re.finditer(rb'BNTX\0\0\0\0', d):
            for n, w, h, rgba, *_ in bntx.lire(d[m.start():m.start() + U(d, m.start() + 0x1c, '<I')]):
                if n == nom_tex:
                    return Image.frombytes('RGBA', (w, h), rgba)
    return None


def reglages_peau(rf):
    """Peau teracristal des Pokemon : materiaux effect/materials/jewel_mNN
    (shader PokemonEffect + PokemonEffectClearCoat). Les 19 sont identiques
    sauf EmissionColor (lueur du type) ; le Stellaire a aussi un bord blanc."""
    out = {}
    for i, t in enumerate([f'{k:02d}' for k in range(18)] + ['99']):
        nom = f'arc/effectmaterialsjewel_m{t}jewel_m{t}.trmtr.trpak'
        if nom not in rf.noms:
            continue
        try:
            b = list(rf.paquet(rf.noms.index(nom)).values())[0]
            m = next(iter(trinity.lire_materiaux(b).values()))
        except Exception:
            continue
        out[f'{t}_{TYPES[i] if i < 18 else "stellaire"}'] = {
            'f': {k: round(float(v), 4) for k, v in m.get('f', {}).items()},
            'f4': {k: [round(float(x), 4) for x in v] for k, v in m.get('f4', {}).items()},
            'options': m.get('options', {})}
    return out


def carte_facettes(taille=512, n=90, graine=1234):
    """Carte de relief de facettes, raccordable bord a bord. REMPLACEMENT :
    le materiau jewel_mNN active une carte de relief (EnableNormalMap1, repetee
    x3 par UVScaleOffsetNormal) mais ne la nomme pas, et elle est introuvable
    dans la romfs (materiaux des Pokemon, 1442 effets, dossier systeme ;
    recherche du 23/12/2026). On fabrique des facettes plates : chaque cellule
    de Voronoi (n germes, repetes pour raccorder les bords) recoit une normale
    inclinee au hasard."""
    rng = np.random.default_rng(graine)
    g = rng.random((n, 2)) * taille
    inc = rng.normal(0, 0.45, (n, 2))
    nz = 1 / np.sqrt(1 + (inc ** 2).sum(1))
    nrm = np.stack([inc[:, 0] * nz, inc[:, 1] * nz, nz], 1)
    yy, xx = np.mgrid[0:taille, 0:taille].astype(np.float32)
    meil = np.full((taille, taille), np.inf, np.float32); idx = np.zeros((taille, taille), np.int32)
    for dx in (-taille, 0, taille):
        for dy in (-taille, 0, taille):
            for k in range(n):
                d = (xx - g[k, 0] - dx) ** 2 + (yy - g[k, 1] - dy) ** 2
                plus = d < meil
                meil[plus] = d[plus]; idx[plus] = k
    rgb = ((nrm[idx] * 0.5 + 0.5) * 255).astype(np.uint8)
    return Image.fromarray(rgb, 'RGB')


def convertir_orbe(rf, chemin, d='chara/model_ob/ob0228_takaraball', base='ob0228_00'):
    """Orbe Teracristal : objet ob0228_takaraball (chara/model_ob/...), lu par
    la meme chaine Trinity que les Pokemon (convertir_trinity). Les scenarios
    de la cinematique l'appellent « Tball » (coeur lumineux « Tball_core »)."""
    import trinity as tri
    import vers_glb_trinity
    from convertir_trinity import _images
    from fb import racine
    # d, base : un autre objet du meme genre (Mega-Anneau de Z-A : ik_chara/model_ob/ob0001_00_bangle)
    b_mdl = rf.lire(d + '/' + base + '.trmdl')
    if b_mdl is None:
        return False
    m = racine(b_mdl)
    f_msh = m.vtab(1)[0].s_(0)
    f_skl = m.tab(2).s_(0) if m.tab(2) else base + '.trskl'
    f_mtr = (m.vstr(3) or [base + '.trmtr'])[0]
    b_msh, b_buf = rf.lire(d + '/' + f_msh), rf.lire(d + '/' + f_msh.replace('.trmsh', '.trmbf'))
    b_skl, b_mtr = rf.lire(d + '/' + f_skl), rf.lire(d + '/' + f_mtr)
    if None in (b_msh, b_buf, b_skl, b_mtr):
        return False
    os_, rig = tri.lire_squelette(b_skl)
    ms = tri.lire_maillages(b_msh, b_buf)
    mats = tri.lire_materiaux(b_mtr)
    vers_glb_trinity.ecrire(os_, rig, ms, mats, _images(rf, d, mats), chemin, [])
    return True


PIECES_CRISTAL = ('crystal001', 'daia_out', 'daia_out1', 'daia_ice', 'daia_dust')


def convertir_cristal(rf, chemin, eclat=None):
    """Cristal qui enferme le Pokemon pendant la teracristallisation :
    maillages de la cinematique effect/demo/ej/ej_transform01 (crystal001 =
    le gros cristal, daia_out / daia_out1 = coque de diamant, daia_ice =
    couche de glace, daia_dust = poussiere de cristal). Un noeud par piece. Le
    jeu les anime par ses emetteurs d'effet et ses scenarios (non lus ici) :
    la visionneuse anime lui-meme l'apparition et l'eclatement."""
    pieces = {}
    for nom in rf.noms:
        if 'effectdemoejej_transform01' not in nom:
            continue
        for d in rf.paquet(rf.noms.index(nom)).values():
            if d[:4] != b'VFXB':
                continue
            try:
                ms = morceaux_vfxb(d)
            except Exception:
                continue
            for m in ms:
                cle = m[0].split('__')[0]
                if cle in PIECES_CRISTAL and cle not in pieces:
                    pieces[cle] = m
    if not pieces:
        return []
    liste = [(cle, [pieces[cle]], (1.0, 1.0, 1.0), 0.0) for cle in PIECES_CRISTAL if cle in pieces]
    ecrire_glb(chemin, liste, 'cristal_tera', eclat)
    return [cle for cle, *_ in liste]


def poser_gemme(pieces):
    """Types 00..17 : le « coeur » est une gemme hexagonale posee sur l'AVANT
    de la couronne (captures du jeu), pas au centre ou le fichier la met.
    On la centre sur la face avant : x = 0, z = avant de la couronne,
    y = hauteur moyenne des sommets de cette face avant."""
    cour = next((m for n, m, *_ in pieces if n == 'couronne'), None)
    if not cour:
        return
    pos = np.concatenate([m[1] for m in cour])
    zmax = float(pos[:, 2].max())
    avant = pos[pos[:, 2] > 0.85 * zmax]
    y = float(avant[:, 1].mean()) if len(avant) else float(pos[:, 1].mean())
    for n, morceaux, *_ in pieces:
        if n != 'coeur':
            continue
        tout = np.concatenate([m[1] for m in morceaux])
        centre = (tout.min(0) + tout.max(0)) / 2
        dz = zmax - tout[:, 2].min() * 0.5  # la gemme affleure l'avant
        dec = np.array([-centre[0], y - centre[1], dz - centre[2] * 0], np.float32)
        for k, m in enumerate(morceaux):
            morceaux[k] = (m[0], m[1] + dec) + tuple(m[2:])


def vfxb_pieces(rf, t):
    """{piece: VFXB} pour le type t (00..17, 99). Types 00..17 : les trois
    effets sont dans le meme paquet ; Stellaire (99) : un paquet par piece."""
    if t == '99':
        noms = [f'arc/effectbattle_ejej_transform_end99ej_transform_end99_{p}.ptcl.trpak' for p, _ in PIECES]
    else:
        noms = [f'arc/effectbattle_ejej_transform_end{t}ej_transform_end{t}_0.trsot.trpak']
    out = {}
    for nom in noms:
        if nom not in rf.noms:
            continue
        for d in rf.paquet(rf.noms.index(nom)).values():
            m = re.search(rb'ej_transform_end\d\d_([a-z]+)', d[:3000]) if d[:4] == b'VFXB' else None
            if m and m.group(1).decode() in dict(PIECES):
                out.setdefault(m.group(1).decode(), d)
    return out



def convertir_ogerpon(rf, sortie):
    """Couronnes de cristal d'Ogerpon : son « lustre » à lui, dans les effets
    ej_transform_endNN_mask (05 Roche = masque Fondation, 09 Feu = Fourneau,
    10 Eau = Puits, 11 Plante = Turquoise). Modèles pm1120_*_99_*_mesh (la
    couche dure ; « mesh1 » = couche douce, non gardée). Dessinés dans le repère
    d'Ogerpon, à la mauvaise échelle (celle du point d'accroche, absente des
    fichiers) : on les recentre sur leur milieu, la visionneuse les pose sur le masque."""
    faits = []
    for t in ('05', '09', '10', '11'):
        nom = f'arc/effectbattle_ejej_transform_end{t}_maskej_transform_end{t}_mask.ptcl.trpak'
        if nom not in rf.noms:
            continue
        d = next((x for x in rf.paquet(rf.noms.index(nom)).values() if x[:4] == b'VFXB'), None)
        if d is None:
            continue
        ms = [m for m in morceaux_vfxb(d) if m[0].startswith('pm1120') and not m[0].split('__')[0].endswith('1')]
        if not ms:
            continue
        tout = np.concatenate([np.asarray(m[1], dtype=np.float32) for m in ms])
        c = (tout.max(0) + tout.min(0)) / 2
        ms = [(m[0], np.asarray(m[1], dtype=np.float32) - c) + tuple(m[2:]) for m in ms]
        ecrire_glb(os.path.join(sortie, f'lustre_tera_{t}_ogerpon.glb'), [('couronne', ms, (1.0, 1.0, 1.0), 0.0)], 'lustre_ogerpon_' + t)
        faits.append(t)
    return faits



def convertir_masques_ogerpon(rf, sortie):
    """Masques Téra d'Ogerpon : AUTRES modèles que les masques classiques (qui
    n'apparaissent jamais en forme Téra), rangés dans les effets ej_NN_mask
    (scène qui assemble aussi pm1120_1X_99) : 05 Fondation (pm1120_14_99_mask_mesh1..3),
    09 Fourneau (pm1120_13_99_mask_mesh2..3), 10 Puits (pm1120_19_99_body_a/b_mesh),
    11 Turquoise (pm1120_11_99_mask_mesh). Dessinés dans le repère de l'os
    root_feeler du modèle pm1120_1X_99 (les cornes de l'effet y sont décalées de
    sa position) : recalés dans le repère du modèle Téra sur leurs propres cornes.
    Écrit masque_tera_ogerpon_1X.glb (numéro du modèle Téra)."""
    faits = []
    for t, k in (('05', '14'), ('09', '13'), ('10', '12'), ('11', '11')):
        nom = f'arc/effectbattle_ejej_{t}_maskej_{t}_mask_0.trsot.trpak'
        if nom not in rf.noms:
            continue
        pieces, vus = [], set()
        for d in rf.paquet(rf.noms.index(nom)).values():
            if bytes(d)[:4] != b'VFXB':
                continue
            for m in morceaux_vfxb(bytes(d)):
                cle = m[0].split('__')[0]
                if not cle.startswith('pm1120') or 'gem_mesh' in cle or (cle, len(m[1])) in vus:
                    continue
                vus.add((cle, len(m[1])))
                pieces.append((cle, [m], (1.0, 1.0, 1.0), 0.0))
        # calage : les cornes (gem_mesh) sont dans l'effet ET dans le modèle Téra ;
        # l'écart entre les deux (repère de l'effet -> repère du modèle) est
        # appliqué au masque. Un écart fixe (0 ; 1,47 ; 1,17) laissait le masque
        # Fourneau en retrait de ses cristaux.
        ecart = np.array([0.0, 1.47, 1.17], np.float32)
        try:
            import trinity
            base = f'pokemon/data/pm1120/pm1120_{k}_99/pm1120_{k}_99'
            b_msh, b_buf = rf.lire(base + '.trmsh'), rf.lire(base + '.trmbf')
            ms_ = trinity.lire_maillages(b_msh, b_buf) if b_msh and b_buf else []
            gem_m = next((m_ for m_ in ms_ if 'gem_mesh' in (m_.get('nom') or '') and 'gemmask' not in (m_.get('nom') or '')), None)
            gem_e = None
            for d in rf.paquet(rf.noms.index(nom)).values():
                if bytes(d)[:4] == b'VFXB':
                    for m in morceaux_vfxb(bytes(d)):
                        if 'gem_mesh' in m[0] and gem_e is None:
                            gem_e = np.asarray(m[1], np.float32)
            if gem_m is not None and gem_e is not None:
                pm = np.asarray(gem_m['v']['POS'][:, :3], np.float32)
                # même pièce (même nombre de points) : écart des centres ;
                # sinon écart des boîtes (bas et arrière)
                if len(pm) == len(gem_e):
                    ecart = pm.mean(0) - gem_e.mean(0)
                else:
                    ecart = (pm.max(0) + pm.min(0)) / 2 - (gem_e.max(0) + gem_e.min(0)) / 2
                    ecart[0] = 0.0
        except Exception as e:
            print('  masque', k, ': calage par defaut', type(e).__name__, e)
        pieces = [(c, [(m[0], np.asarray(m[1], np.float32) + ecart) + tuple(m[2:]) for m in ms], te, r) for c, ms, te, r in pieces]
        if pieces:
            print('  masque', k, 'ecart', np.round(ecart, 3))
            ecrire_glb(os.path.join(sortie, f'masque_tera_ogerpon_{k}.glb'), pieces, 'masque_tera_ogerpon_' + k)
            faits.append(k)
    return faits


def main():
    if len(sys.argv) < 3:
        print('Usage : convertir_lustres_tera.py ARC_DU_ROMFS_VIOLET SORTIE')
        return 2
    arc, sortie = sys.argv[1:3]
    sortie = os.path.join(sortie, 'lustres_tera')
    os.makedirs(sortie, exist_ok=True)
    rf = trpak.Romfs(arc)
    # Yeux du noyau : dans les effets ej_NN (meme maillage de noyau), pas dans
    # l'effet du lustre. Palette du Stellaire : upt_3_ej_nj_color1601 (18 cases
    # = les 18 gemmes de son anneau), dans ej_99, lue avec le V inverse.
    yeux = None
    for k in range(18):
        yeux = texture_effet(rf, f'arc/effectbattle_ejej_{k:02d}ej_{k:02d}_0.trsot.trpak', 'cpt_0_mark1608')
        if yeux is not None:
            break
    nj = texture_effet(rf, 'arc/effectbattle_ejej_99ej_99_0.trsot.trpak', 'upt_3_ej_nj_color1601')
    print('yeux du noyau :', 'oui' if yeux else 'introuvables', '; palette Stellaire :', 'oui' if nj else 'introuvable')
    faits = 0
    for i, t in enumerate([f'{k:02d}' for k in range(18)] + ['99']):
        nomtype = TYPES[i] if i < 18 else 'stellaire'
        vfx = vfxb_pieces(rf, t)
        pieces, eclat = [], None
        for cle, nom_piece in PIECES:
            d = vfx.get(cle)
            if d is None:
                print('piece introuvable :', t, cle); continue
            textures = {}
            for m in re.finditer(rb'BNTX\0\0\0\0', d):
                for n, w, h, rgba, *_ in bntx.lire(d[m.start():m.start() + U(d, m.start() + 0x1c, '<I')]):
                    textures[n] = Image.frombytes('RGBA', (w, h), rgba)
            if eclat is None:
                eclat = textures.get('upt_0_light0601')
            morceaux = []
            for m in re.finditer(rb'FRES    ', d):
                f = d[m.start():m.start() + U(d, m.start() + 0x1c, '<I')]
                for nom, pos, nor, uv, ind, chaines, c0 in lire_bfres(f):
                    # texture : celle que le BFRES nomme ; sinon la « _color »
                    # (Stellaire n'en a pas : sa couleur vient de l'effet -> blanc)
                    img = next((im for n, im in textures.items() if n.encode() in chaines), None)
                    if img is None:
                        img = next((im for n, im in textures.items() if '_color' in n), None)
                    morceaux.append((nom, pos, nor, uv, ind, img, c0))
            if morceaux:
                couleur, rot = reglages_emetteur(d)
                # Seuls les cristaux du Stellaire tournent en jeu (l'anneau de
                # gemmes hexagonales) ; la valeur -0,009 lue chez tous les types
                # n'est donc pas une rotation pour les autres.
                if not (t == '99' and cle == 'core'):
                    rot = 0.0
                if t == '99':
                    # La teinte 0 ; 0,69 ; 1 de « ej_transform_end99 » est celle du FLASH de la
                    # transformation : elle rendait tout le lustre cyan. L'effet permanent (ej_99)
                    # est blanc : couronne blanche a joyaux colores, tortue turquoise, etoile bleue
                    # (palette upt_3_ej_nj_color1601), comme sur l'image HOME.
                    couleur = (1.0, 1.0, 1.0)
                    # hauteur de chaque piece : position de son emetteur (anneau 0,63 ; couronne et
                    # tortue -0,08). Avant, l'anneau tournait au pied de la couronne.
                    dy = position_emetteur(d)[1]
                    morceaux = [(m[0], m[1] + np.array([0, dy, 0], np.float32)) + tuple(m[2:]) for m in morceaux]
                pieces.append((nom_piece, morceaux, couleur, rot))
        if not pieces:
            print('pas de maillage :', t); continue
        connus = {m[0] for _p, ms, *_ in pieces for m in ms}
        textures_end = {}
        for dv in vfx.values():
            for m in re.finditer(rb'BNTX\0\0\0\0', dv):
                for n, w, h, rgba, *_ in bntx.lire(dv[m.start():m.start() + U(dv, m.start() + 0x1c, '<I')]):
                    textures_end.setdefault(n, Image.frombytes('RGBA', (w, h), rgba))
        plus = pieces_en_plus(rf, t, connus, textures_end)
        bij = next((p for p in pieces if p[0] == 'bijou'), None)
        if plus and bij:
            bij[1].extend(plus)
            print('  + pieces de l\'effet down :', ', '.join(m[0] for m in plus))
        if t == '99':
            vraies = pieces_stellaire(rf)
            if vraies:
                pieces = vraies
        franc = False
        if t != '99':
            vraies, ecl_ = pieces_type(rf, t)
            if vraies:
                pieces, eclat, franc = vraies, ecl_ or eclat, True
            else:
                poser_gemme(pieces)
        ecrire_glb(os.path.join(sortie, f'lustre_tera_{t}_{nomtype}.glb'), pieces, f'lustre_tera_{nomtype}', eclat, stellaire=(t == '99'), franc=franc,
                   teinte=teinte_type(rf, t), verre_type=(t == '12'),
                   yeux=yeux)
        faits += 1
        print(f'lustre_tera_{t}_{nomtype}.glb : ' + ', '.join(p[0] for p in pieces))
    # Peau teracristal : reglages des 19 materiaux du jeu + carte de facettes
    # (remplacement), lus par le mode Teracristal de la visionneuse.
    peau = reglages_peau(rf)
    with open(os.path.join(sortie, 'teracristal.json'), 'w') as fo:
        json.dump({'temoin': TEMOIN, 'types': peau,
                   'facettes': 'facettes_nrm.png (remplacement : texture du jeu introuvable)'},
                  fo, ensure_ascii=False, separators=(',', ':'))
    pl = placement_lustres(rf)
    if pl:
        with open(os.path.join(sortie, 'placement_lustres.json'), 'w', encoding='utf-8') as fo:
            json.dump({'temoin': TEMOIN, 'note': 'os, position xyz, rotation xyz (degres), echelle ; cle = numero interne_sexe_forme',
                       'interne': numeros_internes(rf), 'pokemon': pl},
                      fo, ensure_ascii=False, separators=(',', ':'))
        print(f'placement_lustres.json ({len(pl)} fiches du jeu)')
        try:
            import placer_lustres
            n_pl = placer_lustres.main(os.path.dirname(os.path.dirname(sortie)), pl, numeros_internes(rf), os.path.join(sortie, 'placement_chimeres.json'))
            print(f'placement_chimeres.json ({n_pl} modeles de la bibliotheque)')
        except Exception as e:
            print('placement des chimeres : echec', type(e).__name__, e)
    carte_facettes().save(os.path.join(sortie, 'facettes_nrm.png'))
    print(f'teracristal.json ({len(peau)} types) et facettes_nrm.png')
    # Orbe Teracristal et cristal de la transformation (mode Teracristal du
    # Pokedex : sequence orbe -> cristal qui enferme le Pokemon -> eclats)
    try:
        ok = convertir_orbe(rf, os.path.join(sortie, 'orbe_tera.glb'))
        print('orbe_tera.glb' if ok else 'orbe introuvable')
    except Exception as e:
        print('orbe : echec', type(e).__name__, e)
    try:
        ecl = texture_effet(rf, 'arc/effectbattle_ejej_transform_end00ej_transform_end00_0.trsot.trpak', 'upt_0_light0601')
        pc = convertir_cristal(rf, os.path.join(sortie, 'cristal_tera.glb'), ecl)
        print('cristal_tera.glb :', ', '.join(pc) if pc else 'introuvable')
    except Exception as e:
        print('cristal : echec', type(e).__name__, e)
    try:
        og = convertir_ogerpon(rf, sortie)
        print('couronnes d Ogerpon :', ', '.join(og) if og else 'introuvables')
        mq = convertir_masques_ogerpon(rf, sortie)
        print('masques Tera d Ogerpon :', ', '.join(mq) if mq else 'introuvables')
    except Exception as e:
        print('Ogerpon : echec', type(e).__name__, e)
    print(f'{faits} lustres ecrits dans {sortie}')
    return 0 if faits else 1


if __name__ == '__main__':
    sys.exit(main())
