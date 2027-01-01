# -*- coding: utf-8 -*-
# Correctifs de la bibliothèque, Pokémon par Pokémon. Appliqués par assembler_chimere.py PENDANT la fabrication de
# chaque modèle . Les règles sont dans regles_correctifs.json :
# une ligne par modèle. Changer une règle ne refait que les modèles qui la portent.
#  - ne touche jamais au maillage ni à l'ordre des animations ;
#  - une règle qui échoue est sautée, seule ; le modèle sort quand même et l'échec est écrit dans journal_chimere.txt.
import json, math, os, struct, sys
from io import BytesIO
import numpy as np
from PIL import Image
import glb  # noqa: E402

ICI = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, ICI)
_TYPES = {5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
_NB = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


class Glb:
    def __init__(self, chemin):
        self.j, self.b = glb.lire(chemin); self.images = {}

    def ecrire(self, chemin):
        glb.ecrire(chemin, self.j, self.b, accents=True)

    def vue(self, octets):
        glb.aligner(self.b)
        self.j['bufferViews'].append({'buffer': 0, 'byteOffset': len(self.b), 'byteLength': len(octets)}); self.b += octets
        return len(self.j['bufferViews']) - 1

    def lire(self, i):
        a = self.j['accessors'][i]; v = self.j['bufferViews'][a['bufferView']]; n = _NB[a['type']]
        return np.frombuffer(bytes(self.b), _TYPES[a['componentType']], a['count'] * n,
                             v.get('byteOffset', 0) + a.get('byteOffset', 0)).reshape(-1, n) if n else None

    def accesseur(self, vue, nb, modele, **plus):
        a = dict({k: modele[k] for k in ('componentType', 'type', 'normalized') if k in modele}, bufferView=vue, count=nb, **plus)
        self.j['accessors'].append(a); return len(self.j['accessors']) - 1

    def materiau(self, nom):
        return next((m for m in self.j['materials'] if m.get('name') == nom), None)

    def image(self, i_tex):
        im = self.j['images'][self.j['textures'][i_tex]['source']]; v = self.j['bufferViews'][im['bufferView']]; o = v.get('byteOffset', 0)
        return Image.open(BytesIO(bytes(self.b[o:o + v['byteLength']]))).convert('RGBA')

    def texture(self, im, comme):
        """Ajoute une image ; même répétition que la texture « comme »."""
        o = glb.png(im)
        if o not in self.images:
            self.j['images'].append({'mimeType': 'image/png', 'bufferView': self.vue(o)}); self.images[o] = len(self.j['images']) - 1
        t = dict(self.j['textures'][comme], source=self.images[o]); self.j['textures'].append(t)
        return len(self.j['textures']) - 1


def jeu_texture(mt, role):
    return next((t['jeuTexture']['index'] for t in (mt.get('extras') or {}).get('textures_jeu', []) if t.get('role') == role and 'jeuTexture' in t), None)

def _lin(x):
    return np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4)

def _srgb(x):
    return np.where(x <= .0031308, x * 12.92, 1.055 * np.clip(x, 0, 1) ** (1 / 2.4) - .055)


# --- 1. Couleurs animées d'Ultra-Soleil / Ultra-Lune (« section 5 » des animations) -------------
_archive = None
def _ul(ctx, nom):
    global _archive
    import garc, gfl2, texenv
    if _archive is None:
        _archive = garc.Garc(garc.trouver(os.path.join(ctx['racine'], 'ROMS', 'romfs-UL'), 'a', '0', '9', '4'))
    g = _archive; t = g.lire(0); p, _nb, _dr = struct.unpack_from('<HBB', t, (int(nom[2:6]) - 1) * 4)
    b = 1 + 9 * (p + int(nom[7:9])); pk = gfl2.paquet(g.lire(b)); mo = gfl2.lire_modele(pk[0]); mo['shaders'] = texenv.lire_shaders(pk[2:])
    T = gfl2.lire_textures(g.lire(b + 1)); R = dict(T, **gfl2.lire_textures(g.lire(b + 2)))
    return g, b, mo, T, R

def _pistes_ul(g, b):
    import gfl2, gfmotion
    out = {}
    for ip in range(4):
        d = g.lire(b + 4 + ip)
        if not d or d[:2] != b'PC': continue
        for k, m in enumerate(gfl2.paquet(d)):
            if len(m) >= 16 and struct.unpack_from('<I', m, 0)[0] == 0x60000:
                out['%s_%02d' % (gfmotion.NOMS_PAQUETS[ip], k)] = gfmotion.couleurs_animees(m)
    return out

def _poser(g, sorte, anim, materiau, v):
    """Écrit une courbe (30 images par seconde) dans les extras de l'animation."""
    v = [round(float(x), 3) for x in v]
    garde = [i for i in range(len(v)) if i in (0, len(v) - 1) or v[i] != v[i - 1] or v[i] != v[i + 1]]
    anim.setdefault('extras', {}).setdefault(sorte, {})[materiau] = {'t': [round(i / 30, 4) for i in garde], 'v': [v[i] for i in garde]}

def _anims_ul(g):
    return {a['extras']['nom_dans_le_jeu']: a for a in g.j['animations'] if (a.get('extras') or {}).get('jeu') == 'USUM'}

def ultra_necrozma(g, r, ctx):
    G, b, _mo, _T, _R = _ul(ctx, r['source']); pistes = _pistes_ul(G, b); A = _anims_ul(g)
    for m in g.j['materials']:
        nom = m['name'].replace('_shiny', ''); pbr = m['pbrMetallicRoughness']; base = pbr['baseColorTexture']['index']
        if nom in r['corps']: clair = jeu_texture(m, 'Unite0')
        elif nom in r['dore']: clair = jeu_texture(m, 'Unite1')
        else: continue
        i = g.texture(g.image(clair), base)
        if nom in r['dore']:    # au KO, retour à la texture sombre
            m['extras']['bascule'] = {'jeuTexture': {'index': base}, 'de': 'couleur C2 (alpha) du jeu : 1 = doré, 0 = sombre'}
        pbr['baseColorTexture'] = {'index': i}
        m['emissiveTexture'] = {'index': i}; m['emissiveFactor'] = [r['lumiere']] * 3
        m['extras']['eclat_3ds'] = r['eclat']
    n = 0
    for nom_a, mats in pistes.items():
        if nom_a not in A: continue
        for nom, p in mats.items():
            c2, c3 = (p.get('C2') or [None] * 4)[3], (p.get('C3') or [None] * 4)[3]
            if nom in r['dore'] and c2 and min(c2) < .99: _poser(g, 'bascules', A[nom_a], nom, [1 - x for x in c2]); n += 1
            if nom in r['corps'] + r['dore'] and c3 and max(c3) > .01: _poser(g, 'eclats', A[nom_a], nom, c3); n += 1
    return '%d courbes' % n

def couleurs_animees_ul(g, r, ctx):
    """Le jeu change une couleur pendant une animation : on calcule la texture aux deux bouts avec
    ses propres combineurs, et la page passe de l'une à l'autre."""
    import copy, vers_glb_3ds as V
    G, b, mo, T, R = _ul(ctx, r['source']); pistes = _pistes_ul(G, b); A = _anims_ul(g); fait = []
    for nom in r['materiaux']:
        if nom not in mo['materiaux'] or g.materiau(nom) is None: continue
        C = mo['materiaux'][nom]['constantes']; bout, courbes = {}, {}
        for nom_a, mats in pistes.items():
            for cle, comp in mats.get(nom, {}).items():
                if cle[0] != 'C' or int(cle[1:]) >= len(C): continue
                for i, x in enumerate(comp):
                    if not x: continue
                    repos = C[int(cle[1:])][i] / 255; loin = max(x, key=lambda y: abs(y - repos))
                    if abs(loin - repos) < .12: continue
                    c = (int(cle[1:]), i)
                    if c not in bout or abs(loin - repos) > abs(bout[c] - repos): bout[c] = loin
                    courbes.setdefault(nom_a, {})[c] = (repos, x)
        if not bout: continue
        for mt, tx in ((g.materiau(nom), T), (g.materiau(nom + '_shiny'), R)):
            if mt is None: continue
            m2 = copy.deepcopy(mo); k2 = [list(c) for c in m2['materiaux'][nom]['constantes']]
            for (c, i), v in bout.items(): k2[c][i] = int(round(v * 255))
            m2['materiaux'][nom]['constantes'] = k2
            m2['materiaux'] = {nom: m2['materiaux'][nom]}
            tt = V.cuire(m2, tx); w, h, o = tt[m2['materiaux'][nom]['texture_finale']]
            base = mt['pbrMetallicRoughness']['baseColorTexture']['index']
            mt['extras']['bascule'] = {'jeuTexture': {'index': g.texture(Image.frombytes('RGBA', (w, h), o), base)}, 'de': 'couleurs animees du jeu'}
        for nom_a, cs in courbes.items():
            if nom_a not in A: continue
            (c, (repos, x)) = max(cs.items(), key=lambda z: max(abs(y - z[1][0]) for y in z[1][1]))
            _poser(g, 'bascules', A[nom_a], nom, [min(1, max(0, (y - repos) / (bout[c] - repos))) for y in x])
        fait.append(nom)
    return ', '.join(fait)


# --- 2. Cristaux de Légendes Z-A -----------------------------------------------------------------
def couleurs_chromatiques(g, r, ctx):
    """La fusion normal + chromatique gardait les couleurs du normal (gemmes « FresnelEffect »)."""
    f = os.path.join(ctx['racine'], 'image', 'modeles_3d', 'za', g.j['extras']['chimere']['maillage_et_textures']['fichier'].replace('.glb', '_rare.glb'))
    fait = []
    for mr in Glb(f).j['materials']:
        q = (mr.get('extras') or {}).get('parametres_jeu') or {}
        n = g.materiau(mr['name'])
        if 'FresnelEffect' not in (q.get('shaders') or []) or n is None or n['extras']['parametres_jeu'] == q: continue
        s = g.materiau(mr['name'] + '_shiny')
        if s is None:   # pas de version chromatique : on la crée
            s = json.loads(json.dumps(n)); s['name'] = mr['name'] + '_shiny'; g.j['materials'].append(s)
            i, k = g.j['materials'].index(n), len(g.j['materials']) - 1
            for me in g.j['meshes']:
                for p in me['primitives']:
                    if p.get('material') == i:
                        p.setdefault('extensions', {})['KHR_materials_variants'] = {'mappings': [{'material': i, 'variants': [0]}, {'material': k, 'variants': [1]}]}
        s['extras']['parametres_jeu'] = q; fait.append(mr['name'])
    return ', '.join(fait)

def teinte_cristaux(g, r, ctx):
    """Couleur de la gemme écrite dans le .glb : juste aussi hors de la visionneuse (avant : blanche)."""
    fait = []
    for m in g.j['materials']:
        p = (m.get('extras') or {}).get('parametres_jeu') or {}
        if 'FresnelEffect' not in (p.get('shaders') or []): continue
        c, k = p['couleurs'].get('BaseColorLayer1', [1, 1, 1]), float(p['valeurs'].get('LayerMaskScale1', 1))
        if m['pbrMetallicRoughness'].get('baseColorFactor'): continue
        m['pbrMetallicRoughness']['baseColorFactor'] = [round(1 + (x - 1) * k, 4) for x in c[:3]] + [1]
        fait.append(m['name'])
    return ', '.join(fait)

def crane_blanc(g, r, ctx):
    """Méga-Oniglali : os blanc et fissures sombres écrits dans l'image du modèle."""
    for m in g.j['materials']:
        if m['name'].replace('_shiny', '') != r['materiau']: continue
        p = m['extras']['parametres_jeu']; c, v = p['couleurs'], p['valeurs']
        base = np.asarray(g.image(jeu_texture(m, 'BaseColorMap')), np.float64) / 255
        h, l = base.shape[:2]
        masque = np.asarray(g.image(jeu_texture(m, 'BaseColorMap1')).resize((l, h), Image.BILINEAR), np.float64)[..., :1] / 255
        carte = _lin(base[..., :3]); k = float(v.get('LayerMaskScale1', 1))
        sombre = carte * (1 + (np.array(c['BaseColorLayer1'][:3]) - 1) * k); os_ = carte * np.array(c['EmissionColor'][:3])
        x = _srgb(sombre + (os_ - sombre) * masque * float(v.get('FresnelAlphaMin', .5)))
        im = Image.fromarray((np.concatenate([x, np.ones((h, l, 1))], -1) * 255 + .5).astype(np.uint8), 'RGBA')
        m['pbrMetallicRoughness']['baseColorTexture'] = {'index': g.texture(im, m['pbrMetallicRoughness']['baseColorTexture']['index'])}
        m['pbrMetallicRoughness'].pop('baseColorFactor', None)
        m['extras']['os_cuit'] = True
    return r['materiau']

def gemme_lady(g, r, ctx):
    src = next(t['jeuTexture']['index'] for m in g.j['materials'] for t in (m.get('extras') or {}).get('textures_jeu', []) if t['nom'].endswith('_BodyA1') and 'jeuTexture' in t)
    m = g.materiau('CommonDia'); im = g.image(src)
    # planche lue à l'échelle 2 x 1 : on l'écrit deux fois côte à côte, sans toucher aux coordonnées
    x = Image.new('RGBA', (im.width * 2, im.height)); x.paste(im, (0, 0)); x.paste(im, (im.width, 0))
    m['pbrMetallicRoughness']['baseColorTexture'] = {'index': g.texture(x, m['pbrMetallicRoughness']['baseColorTexture']['index'])}
    m['pbrMetallicRoughness']['roughnessFactor'] = .25
    return 'CommonDia'


# --- 3. Mouvement permanent (« loop01 ») ---------------------------------------------------------
def mouvement_permanent(g, r, ctx):
    """Le jeu joue « loop01 » en continu par-dessus toutes les animations (rubans de Suicune...).
    Chaque animation du même jeu reçoit la liste des os qu'elle laisse figés : la page y joue la boucle
    à sa vraie vitesse, sans fin. Pour les autres visionneuses, les pistes sont aussi recopiées dans le
    fichier quand la durée de l'animation le permet sans fausser la vitesse (portée de Lokhlass : un tour
    en 24 s, impossible dans une attente de 3 s : la page seule la fait tourner)."""
    J = g.j; noms = {a['name']: a for a in J['animations']}; octets = bytes(g.b); caches = {}, {}, {}
    def donnees(i):
        a = J['accessors'][i]; v = J['bufferViews'][a['bufferView']]
        return np.frombuffer(octets, _TYPES[a['componentType']], a['count'] * _NB[a['type']], v.get('byteOffset', 0) + a.get('byteOffset', 0)).reshape(a['count'], -1)
    def bouge(i, seuil):
        x = donnees(i).astype(np.float64); d = J['accessors'][i]['componentType']
        return float(np.ptp(x, 0).max()) / {5122: 32767, 5120: 127}.get(d, 1) > seuil
    total = 0
    for prefixe, boucle in r['boucles'].items():
        L = noms[boucle]; pistes = {}
        for c in L['channels']:
            s = L['samplers'][c['sampler']]
            if bouge(s['output'], 1e-3) and s.get('interpolation', 'LINEAR') == 'LINEAR': pistes[(c['target']['node'], c['target']['path'])] = s
        duree_l = max(J['accessors'][s['input']]['max'][0] for s in pistes.values())
        ips = 30.0 if abs(duree_l * 30 - round(duree_l * 30)) < .05 else 60.0; nl = max(1, int(round(duree_l * ips))); ips = nl / duree_l
        def rejouee(s, tours):
            """Sortie de la boucle, échantillonnée régulièrement et répétée « tours » fois."""
            if (s['output'], tours) in caches[0]: return caches[0][(s['output'], tours)]
            t = donnees(s['input'])[:, 0].astype(np.float64); x = donnees(s['output']); mod = J['accessors'][s['output']]
            if len(t) != nl + 1 or np.abs(t - np.arange(nl + 1) / ips).max() > 2e-3:
                y = x.astype(np.float64)
                if y.shape[1] == 4:
                    for k in range(1, len(y)):
                        if (y[k] * y[k - 1]).sum() < 0: y[k] = -y[k]
                z = np.stack([np.interp(np.arange(nl + 1) / ips, t, y[:, k]) for k in range(y.shape[1])], 1)
                if y.shape[1] == 4: z *= np.linalg.norm(y, axis=1).mean() / np.linalg.norm(z, axis=1, keepdims=True)
                x = z.astype(x.dtype)
            z = np.concatenate([x[:-1]] * tours + [x[-1:]])
            caches[0][(s['output'], tours)] = (g.vue(z.tobytes()), mod); return caches[0][(s['output'], tours)]
        for a in J['animations']:
            if not a['name'].startswith(prefixe) or 'loop01' in a['name'] or any(x in a['name'] for x in r.get('sauf', [])): continue
            duree = max(J['accessors'][s['input']]['max'][0] for s in a['samplers']); n = int(round(duree * ips))
            if n < 2: continue
            en_boucle = a['name'].endswith('_loop')
            tours = max(1, round(duree / duree_l)) if en_boucle else math.ceil(n / nl)
            nb = tours * nl + 1 if en_boucle else n + 1
            temps = np.linspace(0, duree, nb, dtype=np.float32)
            existe = {(c['target'].get('node'), c['target']['path']): c for c in a['channels']}; i_t = None
            # un os que l'animation bouge déjà garde son mouvement (attaques) : on décide os par os
            occupes = {k[0] for k, c in existe.items() if k in pistes and bouge(a['samplers'][c['sampler']]['output'], 2e-3)}
            libres = sorted({k[0] for k in pistes} - occupes)
            if libres: a.setdefault('extras', {})['mouvement_permanent'] = {'boucle': boucle, 'os': [J['nodes'][i]['name'] for i in libres]}
            if en_boucle and not .75 <= tours * duree_l / duree <= 1.34: continue
            for cle, s in pistes.items():
                if cle[0] in occupes: continue
                if i_t is None:
                    if (duree, nb) not in caches[1]:
                        caches[1][(duree, nb)] = g.accesseur(g.vue(temps.tobytes()), nb, {'componentType': 5126, 'type': 'SCALAR'}, min=[0.0], max=[float(temps[-1])])
                    i_t = caches[1][(duree, nb)]
                vue, mod = rejouee(s, tours)
                if (vue, nb) not in caches[2]: caches[2][(vue, nb)] = g.accesseur(vue, nb, mod)
                a['samplers'].append({'input': i_t, 'output': caches[2][(vue, nb)], 'interpolation': 'LINEAR'}); k = len(a['samplers']) - 1
                if cle in existe: existe[cle]['sampler'] = k
                else: a['channels'].append({'sampler': k, 'target': {'node': cle[0], 'path': cle[1]}})
                total += 1
    return '%d pistes' % total


# --- 4. Os accrochés ailleurs d'un jeu à l'autre --------------------------------------------------
class _Pose:
    """Position dans l'espace d'un os, image par image, pour une animation donnée."""
    def __init__(self, g, anim, temps):
        self.g, self.t = g, temps; self.N = g.j['nodes']; self.cache = {}
        self.parent = {c: i for i, n in enumerate(self.N) for c in n.get('children', [])}; self.p = {}
        for c in anim['channels']:
            if 'node' in c['target']: self.p[(c['target']['node'], c['target']['path'])] = anim['samplers'][c['sampler']]
    def composante(self, i, quoi, defaut):
        s = self.p.get((i, quoi)); n = len(self.t)
        if s is None: return np.tile(np.array(self.N[i].get(quoi, defaut), float), (n, 1))
        t, x = self.g.lire(s['input'])[:, 0].astype(float), self.g.lire(s['output']).astype(float)
        x = x / {5122: 32767, 5120: 127}.get(self.g.j['accessors'][s['output']]['componentType'], 1)
        if quoi == 'rotation':
            for k in range(1, len(x)):
                if (x[k] * x[k - 1]).sum() < 0: x[k] = -x[k]
        y = np.stack([np.interp(self.t, t, x[:, k]) for k in range(x.shape[1])], 1)
        return y / np.linalg.norm(y, axis=1, keepdims=True) if quoi == 'rotation' else y
    def monde(self, i):
        if i in self.cache: return self.cache[i]
        T, q, S = (self.composante(i, a, b) for a, b in (('translation', [0, 0, 0]), ('rotation', [0, 0, 0, 1]), ('scale', [1, 1, 1])))
        x, y, z, w = q.T; M = np.zeros((len(self.t), 4, 4)); M[:, 3, 3] = 1; M[:, :3, 3] = T
        M[:, :3, :3] = np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1),
                                 np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1),
                                 np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1)], 1) * S[:, None, :]
        if i in self.parent: M = self.monde(self.parent[i]) @ M
        self.cache[i] = M; return M

def _quats(R):
    out = []
    for m in R:
        K = np.array([[m[0, 0] - m[1, 1] - m[2, 2], 0, 0, 0], [m[0, 1] + m[1, 0], m[1, 1] - m[0, 0] - m[2, 2], 0, 0],
                      [m[0, 2] + m[2, 0], m[1, 2] + m[2, 1], m[2, 2] - m[0, 0] - m[1, 1], 0],
                      [m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1], m[0, 0] + m[1, 1] + m[2, 2]]]) / 3
        q = np.linalg.eigh(K)[1][:, -1]
        out.append(-q if out and (q * out[-1]).sum() < 0 else q)
    return np.array(out)

def os_raccroches(g, r, ctx):
    """Hoopa enchaîné : anneaux des cornes, accrochés au bassin dans Ultra-Lune et à la tête dans Z-A.
    Leur place par rapport à la tête est relue dans le modèle d'origine, à chaque image."""
    src = Glb(os.path.join(ctx['racine'], 'image', 'modeles_3d', r['jeu'], r['source'] + '.glb'))
    nc = {n['name']: i for i, n in reversed(list(enumerate(g.j['nodes'])))}; ns = {n['name']: i for i, n in reversed(list(enumerate(src.j['nodes'])))}
    A = {a['name']: a for a in src.j['animations']}; fait = 0; ref_c, ref_s = r['reference']
    f = float(r['taille'])
    for a in g.j['animations']:
        if not a['name'].startswith(r['prefixe']): continue
        b = A.get((a.get('extras') or {}).get('nom_dans_le_jeu')) or A.get(a['name'][len(r['prefixe']):])
        if b is None: continue
        duree = max(g.j['accessors'][s['input']]['max'][0] for s in a['samplers']); n = max(2, int(round(duree * 30)) + 1)
        t = np.linspace(0, duree, n); pc, ps = _Pose(g, a, t), _Pose(src, b, t)
        tete = pc.monde(nc[ref_c]); inv = np.linalg.inv(ps.monde(ns[ref_s])); voulu = {}
        for x, y in r['os']:
            M = inv @ ps.monde(ns[y]); M[:, :3, 3] *= f; voulu[nc[x]] = tete @ M
        i_t = g.accesseur(g.vue(t.astype(np.float32).tobytes()), n, {'componentType': 5126, 'type': 'SCALAR'}, min=[0.0], max=[float(np.float32(duree))])
        touches = {i for x, _y in r['os'] for i in (nc[x], nc[x + '_ssc'])}
        a['channels'] = [c for c in a['channels'] if c['target'].get('node') not in touches]
        for x, _y in r['os']:
            i, s_ = nc[x], nc[x + '_ssc']; p = pc.parent[s_]
            L = np.linalg.inv(voulu[p] if p in voulu else pc.monde(p)) @ voulu[i]
            S = np.linalg.norm(L[:, :3, :3], axis=1)
            for noeud, quoi, v, typ in ((s_, 'translation', L[:, :3, 3], 'VEC3'), (s_, 'scale', np.ones((n, 3)), 'VEC3'),
                                        (i, 'rotation', _quats(L[:, :3, :3] / S[:, None, :]), 'VEC4'), (i, 'scale', S, 'VEC3')):
                o = g.accesseur(g.vue(v.astype(np.float32).tobytes()), n, {'componentType': 5126, 'type': typ})
                a['samplers'].append({'input': i_t, 'output': o, 'interpolation': 'LINEAR'})
                a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': noeud, 'path': quoi}})
        fait += 1
    return '%d animations' % fait

def os_en_pose(g, r, ctx):
    """Os que le transfert n'a pas su relier : ils restaient en pose neutre (griffes étirées de Tortank, bout
    de queue brisé de Miradar). Ils prennent la pose qu'ils ont dans l'attente d'origine du modèle."""
    J = g.j; N = J['nodes']; orph = set(J['extras']['transfert_animations']['os_cible_sans_correspondance'])
    force = set(r.get('forcer', []))      # reliés au mauvais os (griffe qui suivait la jambe...)
    orph |= force; orph |= {x + '_ssc' for x in orph}; force |= {x + '_ssc' for x in force}; ids = {i for i, n in enumerate(N) if n.get('name') in orph}
    propre = next(a for a in J['animations'] if a['name'] == r['attente']); pose = {}
    for c in propre['channels']:
        if c['target'].get('node') in ids and c['target']['path'] in ('translation', 'rotation', 'scale'):
            pose[(c['target']['node'], c['target']['path'])] = propre['samplers'][c['sampler']]['output']
    i_t = g.accesseur(g.vue(np.zeros(1, np.float32).tobytes()), 1, {'componentType': 5126, 'type': 'SCALAR'}, min=[0.0], max=[0.0]); un = {}
    for cle, o in pose.items():     # première image seulement, partagée par toutes les animations
        a = J['accessors'][o]; un[cle] = g.accesseur(a['bufferView'], 1, a, byteOffset=a.get('byteOffset', 0))
    n = 0
    for a in J['animations']:
        if not a['name'].startswith(r['prefixe']): continue
        a['channels'] = [c for c in a['channels'] if c['target'].get('node') not in ids or N[c['target']['node']]['name'] not in force]
        deja = {(c['target'].get('node'), c['target']['path']) for c in a['channels']}; tenus = {i for i, _p in deja}
        for cle, o in un.items():
            if cle[0] in tenus: continue
            a['samplers'].append({'input': i_t, 'output': o, 'interpolation': 'STEP'})
            a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': cle[0], 'path': cle[1]}}); n += 1
    if r.get('vivants'):     # os qui respirent sans arrêt (volutes de la fumée d'Entei) : boucle d'origine, jouée par la page
        import re
        os_ = [N[i]['name'] for i in sorted(ids) if re.match(r['vivants'], N[i]['name'])]
        dur = lambda x: max(J['accessors'][s['input']]['max'][0] for s in x['samplers']); T = dur(propre)
        for a in J['animations']:
            if not a['name'].startswith(r['prefixe']): continue
            a['extras']['mouvement_permanent'] = {'boucle': r['attente'], 'os': os_}
            if abs(dur(a) - T) < .02:      # même durée : écrit aussi dans l'animation (visible hors de la visionneuse)
                cles = {(c['target'].get('node'), c['target']['path']) for c in propre['channels'] if N[c['target'].get('node', 0)]['name'] in os_}
                a['channels'] = [c for c in a['channels'] if (c['target'].get('node'), c['target']['path']) not in cles]
                for c in propre['channels']:
                    if (c['target'].get('node'), c['target']['path']) in cles:
                        a['samplers'].append(dict(propre['samplers'][c['sampler']])); a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': dict(c['target'])})
    return '%d os, %d pistes' % (len({i for i, _p in un}), n)

def _nom_violet(x):
    import re
    x = re.sub(r'^L(?=[A-Z])', 'left_', x); x = re.sub(r'^R(?=[A-Z])', 'right_', x); x = re.sub(r'(?<=[a-z])(?=[A-Z])', '_', x)
    return re.sub(r'([A-Za-z])(\d+)$', lambda m: '%s_%02d' % (m[1], int(m[2])), x).lower()

def animations_recopiees(g, r, ctx):
    """Smogo, Smogogo : squelette IDENTIQUE dans Diamant/Perle et Violet (même place, même sens, os par os). Le
    transfert général l'agrandissait quand même (1,48 puis 0,68 sur chaque os) : mâchoire rentrée dans la bouche,
    gaz trop loin et découpés. On recopie donc les pistes du jeu telles quelles ; un os sans équivalent garde sa
    pose de l'attente d'origine. L'identité est vérifiée ici : sinon la règle refuse de s'appliquer."""
    src = Glb(os.path.join(ctx['racine'], 'image', 'modeles_3d', r['jeu'], g.j['extras']['transfert_animations']['source'])); S = src.j; J = g.j
    nc = {n['name']: i for i, n in reversed(list(enumerate(J['nodes'])))}; ns = {n['name']: i for i, n in reversed(list(enumerate(S['nodes'])))}
    A = {a['name']: a for a in S['animations']}; ren = J['extras']['transfert_animations']['os_renommes']
    os_ = [n for n in nc if n + '_ssc' in nc]; lien = {n: ren.get(n) or _nom_violet(n) for n in os_}
    lien = {n: y for n, y in lien.items() if y in ns}
    propre = next(a for a in J['animations'] if a['name'] == r['attente']); repos = _Pose(g, propre, np.zeros(1)); rs = _Pose(src, A['defaultwait01_loop'], np.zeros(1))
    for n, y in lien.items():
        if n in r['libres']: continue
        a, b = repos.composante(nc[n + '_ssc'], 'translation', [0, 0, 0]), rs.composante(ns.get(y + '_ssc', ns[y]), 'translation', [0, 0, 0])
        q, k = repos.composante(nc[n], 'rotation', [0, 0, 0, 1])[0], rs.composante(ns[y], 'rotation', [0, 0, 0, 1])[0]
        assert np.abs(a - b).max() < .003 and abs(q @ k) > .9995, 'squelettes differents : ' + n
    cible = {}
    for n, y in lien.items():
        cible[ns[y]] = nc[n]
        if y + '_ssc' in ns: cible[ns[y + '_ssc']] = nc[n + '_ssc']
    noeuds = {nc[x] for n in os_ for x in (n, n + '_ssc')}
    i_t = g.accesseur(g.vue(np.zeros(1, np.float32).tobytes()), 1, {'componentType': 5126, 'type': 'SCALAR'}, min=[0.0], max=[0.0]); fixe = {}
    base = {'translation': [0, 0, 0], 'rotation': [0, 0, 0, 1], 'scale': [1, 1, 1]}; retour = {v: k for k, v in cible.items()}
    for i in noeuds:                 # valeur tenue quand l'animation du jeu ne bouge pas l'os
        for quoi, d in base.items():
            v = np.array(S['nodes'][retour[i]].get(quoi, d), float) if i in retour else repos.composante(i, quoi, d)[0]
            fixe[(i, quoi)] = g.accesseur(g.vue(np.asarray(v, np.float32).tobytes()), 1, {'componentType': 5126, 'type': 'VEC4' if quoi == 'rotation' else 'VEC3'})
    copie = {}
    def prends(i):
        if i not in copie:
            v = src.lire(i); a = S['accessors'][i]; copie[i] = g.accesseur(g.vue(v.tobytes()), a['count'], a, **{k: a[k] for k in ('min', 'max') if k in a})
        return copie[i]
    fait = 0
    for a in J['animations']:
        e = a.get('extras') or {}
        if e.get('jeu') != 'SV': continue
        b = A.get(e.get('nom_dans_le_jeu'))
        if b is None: continue
        a['channels'] = [c for c in a['channels'] if c['target'].get('node') not in noeuds]; tenus = set()
        for c in b['channels']:
            i = cible.get(c['target'].get('node'))
            if i is None or c['target']['path'] not in base: continue
            s = b['samplers'][c['sampler']]; a['samplers'].append({'input': prends(s['input']), 'output': prends(s['output']), 'interpolation': s.get('interpolation', 'LINEAR')})
            a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': i, 'path': c['target']['path']}}); tenus.add((i, c['target']['path']))
        for cle, o in fixe.items():
            if cle in tenus: continue
            a['samplers'].append({'input': i_t, 'output': o, 'interpolation': 'STEP'}); a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': cle[0], 'path': cle[1]}})
        fait += 1
    return '%d animations, %d os' % (fait, len(lien))

def doigts_rapparies(g, r, ctx):
    """Miaouss d'Alola & co : les doigts, tres proches, avaient ete relies a l'os du doigt VOISIN et le dernier a rien
    (griffe de Miaouss sortie en permanence : le jeu la rentre en reduisant l'os). Ici chaque doigt reprend les pistes
    de l'os situe exactement au meme endroit. Un os dont le repere differe est laisse tel quel."""
    t = g.j['extras']['transfert_animations']; k = t.get('rapport_de_taille') or 1; J = g.j
    src = Glb(os.path.join(ctx['racine'], 'image', 'modeles_3d', r['jeu'], t['source'])); S = src.j
    nc = {n['name']: i for i, n in reversed(list(enumerate(J['nodes'])))}; ns = {n['name']: i for i, n in reversed(list(enumerate(S['nodes'])))}
    def monde(X):
        par = {c: i for i, x in enumerate(X['nodes']) for c in x.get('children', [])}
        def m(i):
            x = X['nodes'][i]; a, b, c, d = x.get('rotation', [0, 0, 0, 1]); M = np.eye(4)
            M[:3, :3] = np.array([[1-2*(b*b+c*c), 2*(a*b-c*d), 2*(a*c+b*d)], [2*(a*b+c*d), 1-2*(a*a+c*c), 2*(b*c-a*d)], [2*(a*c-b*d), 2*(b*c+a*d), 1-2*(a*a+b*b)]]) * np.array(x.get('scale', [1, 1, 1])); M[:3, 3] = x.get('translation', [0, 0, 0])
            return m(par[i]) @ M if i in par else M
        return m
    mc, ms = monde(J), monde(S); lien = {}
    for n, y in r['os'].items():
        a, b = mc(nc[n]), ms(ns[y]); H = r['hauteur']
        assert np.linalg.norm(a[:3, 3] - b[:3, 3] * k) < .003 * H, 'os a une autre place : ' + n
        if np.abs(a[:3, :3] - b[:3, :3]).max() < .05: lien[n] = y
    assert lien, 'reperes differents'
    base = {'translation': [0, 0, 0], 'rotation': [0, 0, 0, 1], 'scale': [1, 1, 1]}; cible = {}
    for n, y in lien.items():        # la place d'un os est portee par « _ssc » (Epee, Violet, Z-A) ou « _tr » (Diamant/Perle)
        place = next((nc[x] for x in (n + '_ssc', n + '_tr') if x in nc), nc[n]); cible[(ns.get(y + '_ssc', ns[y]), 'translation')] = (place, 'translation')
        cible[(ns[y], 'rotation')] = (nc[n], 'rotation'); cible[(ns[y], 'scale')] = (nc[n], 'scale')
        if n + '_ssc' in nc and y + '_ssc' in ns: cible[(ns[y + '_ssc'], 'scale')] = (nc[n + '_ssc'], 'scale')
    pris = set(cible.values()); A = {a['name']: a for a in S['animations']}; copie = {}; fixe = {}
    i_t = g.accesseur(g.vue(np.zeros(1, np.float32).tobytes()), 1, {'componentType': 5126, 'type': 'SCALAR'}, min=[0.0], max=[0.0])
    for (q, quoi), but in cible.items():
        v = np.array(S['nodes'][q].get(quoi, base[quoi]), np.float32) * (k if quoi == 'translation' else 1)
        fixe[but] = g.accesseur(g.vue(v.astype(np.float32).tobytes()), 1, {'componentType': 5126, 'type': 'VEC4' if quoi == 'rotation' else 'VEC3'})
    def prends(i, echelle):
        if (i, echelle) not in copie:
            a = S['accessors'][i]; v = src.lire(i)
            if echelle: assert a['componentType'] == 5126; v = (v * k).astype(np.float32)
            copie[(i, echelle)] = g.accesseur(g.vue(v.tobytes()), a['count'], a, **({} if echelle else {q: a[q] for q in ('min', 'max') if q in a}))
        return copie[(i, echelle)]
    fait = 0
    for a in J['animations']:
        e = a.get('extras') or {}; b = A.get(e.get('nom_dans_le_jeu'))
        if e.get('jeu') != r['prefixe'] or b is None: continue
        a['channels'] = [c for c in a['channels'] if (c['target'].get('node'), c['target']['path']) not in pris]; tenus = set()
        for c in b['channels']:
            quoi = c['target']['path']; i, _ = cible.get((c['target'].get('node'), quoi), (None, None))
            if i is None: continue
            q = b['samplers'][c['sampler']]; a['samplers'].append({'input': prends(q['input'], False), 'output': prends(q['output'], quoi == 'translation' and k != 1), 'interpolation': q.get('interpolation', 'LINEAR')})
            a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': i, 'path': quoi}}); tenus.add((i, quoi))
        for cle, o in fixe.items():
            if cle in tenus: continue
            a['samplers'].append({'input': i_t, 'output': o, 'interpolation': 'STEP'}); a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': cle[0], 'path': cle[1]}})
        fait += 1
    assert fait, 'aucune animation'
    return '%d animations, %d os sur %d (%s)' % (fait, len(lien), len(r['os']), ' '.join(sorted(set(r['os']) - set(lien))))

def morceau_montre(g, r, ctx):
    """Corps caché par erreur : Violet a deux corps (ailes pliées / ouvertes, repu / affamé) et en cache un ; ici le
    maillage n'en a qu'UN, qui porte le nom du corps caché. Il reste donc toujours visible (Cornèbre, Morpeko)."""
    ids = {i for i, n in enumerate(g.j['nodes']) if 'mesh' in n and any(n['name'].endswith(x) for x in r['morceaux'])}; n = 0
    for i in ids:
        for d in (g.j['nodes'][i], g.j['meshes'][g.j['nodes'][i]['mesh']]):
            if d.get('weights'): d['weights'] = [0.0] * len(d['weights'])
    for a in g.j['animations']:
        k = len(a['channels']); a['channels'] = [c for c in a['channels'] if not (c['target'].get('node') in ids and c['target']['path'] == 'weights')]; n += k - len(a['channels'])
    return '%d pistes' % n

def couche_echangee(g, r, ctx):
    """Morpeko affamé : Épée dessine le violet comme une 2e couche (« _iris ») posée sur le pelage normal. Le fichier
    gardait le pelage normal devant : la 2e couche prend sa place (et son nom), l'ancien pelage devient invisible."""
    M = g.j['materials']; fait = []
    for m in [x for x in M if '_iris' in x['name']]:
        n = m['name'].replace('_iris', ''); v = g.materiau(n)
        if v is None: continue
        v['name'], m['name'] = m['name'], n; m['extras'] = json.loads(json.dumps(v.get('extras', {}))); m['doubleSided'] = v.get('doubleSided', False)
        v['alphaMode'] = 'BLEND'; v['pbrMetallicRoughness']['baseColorFactor'] = [1, 1, 1, 0]; fait.append(n)
    if r.get('visage'): g.j['extras']['visage_au_repos'] = r['visage']
    return ', '.join(fait)

def calque_eteint(g, r, ctx):
    """Charmillon, Hexagel : la 2e couche de l'oeil est a 0 dans le jeu (image « endormie ») ; le fichier la posait
    toujours sur l'oeil, qui paraissait sombre ou gris. Elle devient invisible."""
    fait = []
    for m in g.j['materials']:
        if m['name'].replace('_shiny', '') in r['materiaux']:
            m['alphaMode'] = 'MASK'; m['alphaCutoff'] = 0.5; m['pbrMetallicRoughness']['baseColorFactor'] = [1, 1, 1, 0]; fait.append(m['name'])
    assert fait; return ', '.join(fait)

def matiere(g, r, ctx):
    """Reglages d'une matiere compares au sprite HOME : teinte et opacite (« base »), lumiere propre (« emission »),
    melange additif retire (« sans » : liste d'extras)."""
    fait = []
    for m in g.j['materials']:
        if m['name'].replace('_shiny', '') != r['materiau']: continue
        if 'base' in r: m['pbrMetallicRoughness']['baseColorFactor'] = r['base']
        if 'image_du_jeu' in r:      # une autre image du materiau (pepites de Grolem d'Alola : celle qui luit)
            t = next(x for x in m['extras']['textures_jeu'] if x['nom'] == r['image_du_jeu'])['jeuTexture']['index']
            m['pbrMetallicRoughness']['baseColorTexture'] = dict(m['pbrMetallicRoughness']['baseColorTexture'], index=t); m.pop('emissiveTexture', None)
        if 'saturation' in r or r.get('image_propre'):      # couleurs plus vives / image a soi (deux yeux, deux cases)
            t = m['pbrMetallicRoughness']['baseColorTexture']; x = np.asarray(g.image(t['index']), np.float32).copy()
            gris = x[..., :3].mean(-1, keepdims=True); x[..., :3] = np.clip(gris + (x[..., :3] - gris) * r.get('saturation', 1), 0, 255)
            m['pbrMetallicRoughness']['baseColorTexture'] = dict(t, index=g.texture(Image.fromarray(x.astype(np.uint8), 'RGBA'), t['index']))
            m.pop('emissiveTexture', None)
        if 'alpha' in r:      # opacite seule : la teinte (normale ou chromatique) reste
            m['pbrMetallicRoughness']['baseColorFactor'] = m['pbrMetallicRoughness'].get('baseColorFactor', [1, 1, 1, 1])[:3] + [r['alpha']]
        if 'emission' in r:
            m['emissiveFactor'] = r['emission']
            if any(r['emission']) and 'emissiveTexture' not in m: m['emissiveTexture'] = dict(m['pbrMetallicRoughness']['baseColorTexture'])
            if not any(r['emission']): m.pop('emissiveTexture', None)
        for k in r.get('sans', []): m.get('extras', {}).pop(k, None)
        if 'mode' in r: m['alphaMode'] = r['mode']
        if 'coque' in r:      # enveloppe qui laisse voir l'interieur, jamais le decor (flamme de Toutombe, comme Melancolux)
            m['alphaMode'] = 'BLEND'; m['pbrMetallicRoughness']['baseColorFactor'] = [1, 1, 1, r['coque']]
            m.setdefault('extras', {}).update(coque=True, coque_alpha=r['coque'])
        fait.append(m['name'])
    assert fait; return ', '.join(fait)

def visage(g, r, ctx):
    """Cases des yeux et de la bouche au repos (Sorbouboul : une tete aux yeux ouverts, l'autre souriante, comme HOME)."""
    g.j['extras'].setdefault('visage_au_repos', {}).update(r['cases']); return ', '.join(r['cases'])

def lumiere_attaque(g, r, ctx):
    """Mega-Pharamp : ses perles ne s'allument que pendant les attaques, les rugissements et l'appel de la Mega (le jeu
    le fait par un effet a part, absent du modele)."""
    n = 0
    for m in g.j['materials']:
        if m['name'].replace('_shiny', '') != r['materiau']: continue
        c = m['extras']['parametres_jeu']['couleurs']['EmissionColor'][:3]
        m['extras']['lumiere_couleur'] = [round(x * r.get('force', 1), 4) for x in c]
    for a in g.j['animations']:
        k = a['name'].lower()
        if not any(x in k for x in ('attack', 'roar', 'appeal', 'charge')): continue
        T = max(g.j['accessors'][s_['input']]['max'][0] for s_ in a['samplers'])
        t, v = (([0, T], [0, 1]) if k.endswith('_start') else ([0, T], [1, 0]) if k.endswith('_end') else
                ([0, T / 2, T], [1, .75, 1]) if k.endswith('_loop') else ([0, .2 * T, .4 * T, .75 * T, T], [0, 0, 1, 1, 0]))
        a.setdefault('extras', {}).setdefault('lumieres', {})[r['materiau']] = {'t': [round(x, 3) for x in t], 'v': v}; n += 1
    assert n; return '%d animations' % n

def os_en_place(g, r, ctx):
    """Cacnea : les animations de Violet perdaient l'avancee de la machoire (z = 0) : le creux de la bouche sortait
    devant le visage. Ces os gardent leur place d'origine (ils tournent et grossissent toujours)."""
    N = g.j['nodes']; n = 0
    for a in g.j['animations']:
        if not a['name'].startswith(r['prefixe']): continue
        k = len(a['channels']); a['channels'] = [c for c in a['channels'] if not (N[c['target'].get('node', 0)].get('name') in r['os'] and (r.get('tout') or c['target']['path'] == 'translation'))]; n += k - len(a['channels'])
    assert n; return '%d pistes' % n

def taches_spinda(g, r, ctx):
    """Spinda : chaque octet de la VIP (constante de chiffrement) place une tache. Perle Etincelante range les 256 positions
    possibles de chacune dans son composant « PatcheelPattern » : table recopiee dans le fichier, la page fait le reste."""
    import UnityPy
    f = os.path.join(ctx['racine'], 'ROMS', 'romfs-SP', 'Data', 'StreamingAssets', 'AssetAssistant', 'Pokemon Database', 'pokemons', 'battle', 'pm0327_00_00')
    S = {o.path_id: o for o in UnityPy.load(f).objects}; T = {}
    for o in S.values():
        if o.type.name != 'MonoBehaviour': continue
        d = o.read_typetree()
        for u in d.get('UVDatas') or []:
            m = S[S[u['renderer']['m_PathID']].read_typetree()['m_Materials'][0]['m_PathID']].read_typetree()['m_Name'].split('-')[-1]
            T[m] = [round(q[k], 4) for q in u['UVs'] for k in ('x', 'y')]
    assert len(T) == 4 and all(len(x) == 512 for x in T.values())
    g.j['extras']['taches_spinda'] = {'echelle': 8, 'positions': T}; return '4 x 256 positions'

def animations_retirees(g, r, ctx):
    """Tauros de Paldea : ces formes n'existent pas dans Diamant/Perle ; les animations du Tauros normal, transférées
    sur un corps qui n'a pas les mêmes queues ni les mêmes os, le déformaient."""
    n = len(g.j['animations']); g.j['animations'] = [a for a in g.j['animations'] if not a['name'].startswith(r['prefixe'])]
    assert g.j['animations']; return '%d animations' % (n - len(g.j['animations']))

def regard_recentre(g, r, ctx):
    """Coxy et Coxyclaque femelles, Rattata d'Alola (Ultra-Lune) : la position « au repos » de l'oeil, de l'iris et de la
    bouche avait ete ecrite avec un decalage fixe (0,25 ; -5,75 ; 2,25 ; -1,5) : image de l'oeil en morceaux. Piste
    qui ne fait que ce decalage : retiree ; piste qui bouge autour : ramenee a zero."""
    ote = ramene = 0
    for a in g.j['animations']:
        e = (a.get('extras') or {}).get('expressions') or {}
        for nom, d in r['decalages'].items():
            p = e.get(nom)
            if not p or not p.get('du'): continue
            u, v = p['du'], p.get('dv') or [0]
            if all(abs(x - d) < 1e-3 for x in u) and all(abs(x) < 1e-3 for x in v): del e[nom]; ote += 1
            elif 'Iris' in nom and all(abs(x - d) < .6 for x in u): p['du'] = [round(x - d, 4) for x in u]; ramene += 1
        if (a.get('extras') or {}).get('expressions') == {}: del a['extras']['expressions']
    assert ote, 'aucun decalage'
    return '%d pistes retirees, %d ramenees' % (ote, ramene)

def contour_retourne(g, r, ctx):
    """Miraidon : antennes, bout de la queue et avant-bras sont doublés d'une coque bleue aux faces RETOURNÉES ; le
    jeu n'en voit que le fond, d'où un simple liseré. Dessinée des deux côtés, elle cachait le dégradé.
    Primo-Kyogre : même principe, le jaune des noyaux est une coque retournée autour du noyau orange."""
    J = g.j; fait = []; copie = {}
    for me in J['meshes']:
        for p in me['primitives']:
            m = J['materials'][p['material']]
            if m['name'] not in r['materiaux'] or 'indices' not in p: continue
            X = g.lire(p['attributes']['POSITION']).astype(float); X = X - X.mean(0); I = g.lire(p['indices']).ravel().reshape(-1, 3)
            if (X[I[:, 0]] * np.cross(X[I[:, 1]], X[I[:, 2]])).sum() >= 0: continue
            i = p['material']
            def une_face(i):
                if i not in copie: J['materials'].append(dict(json.loads(json.dumps(J['materials'][i])), doubleSided=False)); copie[i] = len(J['materials']) - 1
                return copie[i]
            p['material'] = une_face(i)
            for v in p.get('extensions', {}).get('KHR_materials_variants', {}).get('mappings', []): v['material'] = une_face(v['material'])   # chromatique
            fait.append(me['name'].split('_00_')[-1])
    return ', '.join(fait)

def manchons_droits(g, r, ctx):
    """Volcanion : dans Z-A, l'os du manchon de l'avant-bras (et de la jambe) perd son inclinaison d'origine (16 et
    15 degrés) : poignets et chevilles cassés. Dans Épée il ne bouge jamais. On lui rend sa pose ; la main et le
    pied, accrochés dessous, gardent exactement leur place dans l'espace."""
    J = g.j; nc = {n['name']: i for i, n in reversed(list(enumerate(J['nodes'])))}; fait = 0
    propre = _Pose(g, next(a for a in J['animations'] if a['name'] == r['attente']), np.zeros(1))
    for a in J['animations']:
        if not a['name'].startswith(r['prefixe']): continue
        duree = max(J['accessors'][s['input']]['max'][0] for s in a['samplers']); n = max(2, int(round(duree * 60)) + 1); t = np.linspace(0, duree, n)
        P = _Pose(g, a, t); voulu = {b: P.monde(nc[b]).copy() for _x, b in r['os']}
        ch = {(c['target'].get('node'), c['target']['path']): c for c in a['channels']}
        def pose(i, quoi, v, typ):
            if (i, quoi) in ch: a['channels'].remove(ch.pop((i, quoi)))
            o = g.accesseur(g.vue(np.asarray(v, np.float32).tobytes()), len(v), {'componentType': 5126, 'type': typ})
            a['samplers'].append({'input': i_t, 'output': o, 'interpolation': 'LINEAR'}); a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': i, 'path': quoi}})
        i_t = g.accesseur(g.vue(t.astype(np.float32).tobytes()), n, {'componentType': 5126, 'type': 'SCALAR'}, min=[0.0], max=[float(np.float32(duree))])
        for m, _b in r['os']: pose(nc[m], 'rotation', np.repeat(propre.composante(nc[m], 'rotation', [0, 0, 0, 1]), n, 0), 'VEC4')
        P = _Pose(g, a, t)
        for m, b in r['os']:
            i, s_ = nc[b], nc[b + '_ssc']; L = np.linalg.inv(P.monde(P.parent[s_])) @ voulu[b]; S = np.linalg.norm(L[:, :3, :3], axis=1)
            pose(s_, 'translation', L[:, :3, 3], 'VEC3'); pose(i, 'rotation', _quats(L[:, :3, :3] / S[:, None, :]), 'VEC4')
        fait += 1
    return '%d animations' % fait

def machoire_recalee(g, r, ctx):
    """Tritosor : dans Perle Étincelante, la peau de la tête suit « Head_tr » et la mâchoire est accrochée à « Head ».
    Après le transfert, « Head » monte et grossit (x 1,25) mais pas « Head_tr » : la mâchoire sortait par le museau.
    On la remet, à chaque image, à sa place d'origine par rapport à la vraie tête."""
    J = g.j; nc = {n['name']: i for i, n in reversed(list(enumerate(J['nodes'])))}; m, s_, vraie = nc['Jaw'], nc['Jaw_ssc'], nc[r['tete']]
    P = _Pose(g, next(a for a in J['animations'] if a['name'] == r['attente']), np.zeros(1))
    place = (np.linalg.inv(P.monde(vraie)) @ P.monde(s_))[0, :, 3]; fait = 0; pire = 0.0
    for a in J['animations']:
        if not a['name'].startswith(r['prefixe']): continue
        duree = max(J['accessors'][s['input']]['max'][0] for s in a['samplers']); n = max(2, int(round(duree * 30)) + 1); t = np.linspace(0, duree, n)
        P = _Pose(g, a, t); L = (np.linalg.inv(P.monde(P.parent[s_])) @ (P.monde(vraie) @ place)[..., None])[:, :3, 0]
        pire = max(pire, float(np.abs(L - P.composante(s_, 'translation', [0, 0, 0])).max()))
        a['channels'] = [c for c in a['channels'] if (c['target'].get('node'), c['target']['path']) != (s_, 'translation')]
        i_t = g.accesseur(g.vue(t.astype(np.float32).tobytes()), n, {'componentType': 5126, 'type': 'SCALAR'}, min=[0.0], max=[float(np.float32(duree))])
        o = g.accesseur(g.vue(L.astype(np.float32).tobytes()), n, {'componentType': 5126, 'type': 'VEC3'})
        a['samplers'].append({'input': i_t, 'output': o, 'interpolation': 'LINEAR'}); a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': s_, 'path': 'translation'}}); fait += 1
    return '%d animations, deplacee de %.3f' % (fait, pire)

def bouche_du_maillage(g, r, ctx):
    """Florizarre : sur le maillage de Perle, la bouche se ferme avec trois os. Quand « Jaw » se ferme, « LJaw » et « RJaw »
    rentrent les coins et les dents. Z-A n'a que « jaw » : les coins ne bougeaient plus, la mâchoire était poussée vers l'avant
    et les dents du bas passaient devant la lèvre. On garde l'ouverture de Z-A, le pivot de Perle, et les coins suivent
    l'ouverture comme dans les animations de Perle (qui sont dans le fichier : rien n'est réglé à la main)."""
    J = g.j; N = J['nodes']; nc = {n['name']: i for i, n in reversed(list(enumerate(N)))}; coins = ('LJaw', 'RJaw')
    angle = lambda q: 2 * np.degrees(np.arctan2(np.abs(q[..., 2]), np.abs(q[..., 0])))
    def piste(a, nom, quoi):
        for c in a['channels']:
            if c['target'].get('node') == nc.get(nom) and c['target']['path'] == quoi:
                s = a['samplers'][c['sampler']]; return g.lire(s['input'])[:, 0].astype(float), g.lire(s['output']).astype(float), s
        return None
    def lire(p, t, sens=None):
        v = np.stack([np.interp(t, p[0], p[1][:, k]) for k in range(p[1].shape[1])], 1)
        if sens is not None: v = v * np.where((v * sens).sum(1) < 0, -1, 1)[:, None]; v /= np.linalg.norm(v, axis=1, keepdims=True)
        return v
    # Perle : place des coins selon l'ouverture, par pas d'un demi-degré
    O, V = [], {k: [] for k in coins}; repos = {k: np.array(N[nc[k]]['rotation'], float) for k in coins}
    for a in J['animations']:
        p = piste(a, 'Jaw', 'rotation') if a['name'].startswith('BDSP_') else None
        if p is None or piste(a, 'LJaw', 'rotation') is None or piste(a, 'LJaw_ssc', 'translation') is None: continue
        O.append(angle(p[1]))
        for k in coins: V[k].append(np.c_[lire(piste(a, k, 'rotation'), p[0], repos[k]), lire(piste(a, k + '_ssc', 'translation'), p[0])])
    if not O: return ''
    O = np.concatenate(O); V = {k: np.concatenate(x) for k, x in V.items()}; cases = np.round(O * 2) / 2; pas = np.unique(cases)
    T = {k: np.array([np.median(x[cases == c], 0) for c in pas]) for k, x in V.items()}; ferme = float(np.percentile(O, 1))
    ferme_za = min(float(angle(p[1]).min()) for a in J['animations'] if a['name'].startswith('ZA_') and 'wait' in a['name'] for p in [piste(a, 'Jaw', 'rotation')] if p)
    j0 = N[nc['Jaw_ssc']]['translation']; n = 0
    def ajoute(a, nom, quoi, t, v):
        ty = {'componentType': 5126}; v = np.asarray(v, np.float32); t = np.asarray(t, np.float32)
        a['channels'] = [c for c in a['channels'] if (c['target'].get('node'), c['target']['path']) != (nc[nom], quoi)]
        a['samplers'].append({'input': g.accesseur(g.vue(t.tobytes()), len(t), dict(ty, type='SCALAR'), min=[float(t[0])], max=[float(t[-1])]),
                              'output': g.accesseur(g.vue(v.tobytes()), len(v), dict(ty, type='VEC%d' % v.shape[1])), 'interpolation': 'LINEAR'})
        a['channels'].append({'sampler': len(a['samplers']) - 1, 'target': {'node': nc[nom], 'path': quoi}})
    for a in J['animations']:
        p = piste(a, 'Jaw', 'rotation') if a['name'].startswith('ZA_') else None
        if p is None: continue
        t, x = p[0], np.radians(np.maximum(ferme, angle(p[1]) - ferme_za + ferme) / 2)
        ajoute(a, 'Jaw', 'rotation', t, np.c_[np.cos(x), 0 * x, np.sin(x), 0 * x]); ajoute(a, 'Jaw_ssc', 'translation', t[:1], [j0])
        for k in coins:
            v = np.stack([np.interp(np.degrees(2 * x), pas, T[k][:, q]) for q in range(7)], 1); v[:, :4] /= np.linalg.norm(v[:, :4], axis=1, keepdims=True)
            ajoute(a, k, 'rotation', t, v[:, :4]); ajoute(a, k + '_ssc', 'translation', t, v[:, 4:])
        n += 1
    return '%d animations ; fermee a %.1f degres (Z-A : %.1f)' % (n, ferme, ferme_za)

def lueur_sans_addition(g, r, ctx):
    """Météno noyau : un triangle est marqué dans deux couches à la fois (1re et 4e). Sa couleur prenait bien la
    dernière, mais sa lueur ADDITIONNAIT les deux : il brillait deux fois plus que les autres. La dernière couche
    remplace la précédente, pour la lueur comme pour la couleur."""
    n = 0
    for m in g.j['materials']:
        if m['name'].replace('_shiny', '') not in r['materiaux'] or 'emissiveTexture' not in m: continue
        lym = np.asarray(g.image(jeu_texture(m, 'LayerMaskMap')), np.float64) / 255
        E = np.asarray(g.image(m['emissiveTexture']['index'])).copy(); trop = np.sort(lym, 2)[..., -2] > .02   # deux couches à la fois, bords compris
        if lym.shape[:2] != E.shape[:2] or not trop.any(): continue
        p = m['extras']['parametres_jeu']
        coul = [np.array(p['couleurs']['EmissionColorLayer%d' % k][:3]) * p['valeurs'].get('EmissionIntensityLayer%d' % k, 0) for k in (1, 2, 3, 4)]
        lin = _lin(E[..., :3] / 255.0); pur = lambda *v: np.median(lin[(np.round(lym) == v).all(2) & (np.abs(lym - np.round(lym)).max(2) < .02)], 0)
        if np.abs(pur(1, 0, 0, 0) - coul[0]).max() > .02:      # chromatique : réglages du normal, on relit les couleurs dans l'image
            coul = [pur(1, 0, 0, 0), pur(0, 1, 0, 0), pur(0, 0, 1, 0), pur(1, 0, 0, 1) - pur(1, 0, 0, 0)]
        L = np.zeros(lym.shape[:2] + (3,))
        for k in range(4): L = L + (coul[k] - L) * lym[..., k:k + 1]
        assert np.isfinite(L).all()
        E[trop, :3] = np.clip(np.round(_srgb(L[trop]) * 255), 0, 255).astype(np.uint8)
        m['emissiveTexture']['index'] = g.texture(Image.fromarray(E), m['emissiveTexture']['index']); n += 1
    assert n, 'aucune couche en double'
    return '%d textures' % n

def lumiere_des_attaques(g, r, ctx):
    """Pierroteknik : les points de sa tête s'allument seulement pendant ses attaques (éteints sur HOME) ; Épée
    laisse la lumière à 1 dans toutes ses animations. Elle monte au début de l'attaque et s'éteint avant la fin."""
    J = g.j; n = 0; bas = float(r.get('repos', 0))      # Félinferno : ceinture tiède au repos, comme sur HOME
    for m in J['materials']:      # cœur du grelot de Matoufeu : plein dans la planche, il disparaissait derrière la boule
        if m['name'].replace('_shiny', '') in r.get('pleins', []): m['alphaMode'] = 'OPAQUE'; m['extras'].pop('coque', None)
        if m['name'].replace('_shiny', '') in r.get('voiles', []): m['extras'].pop('coque', None)      # flamme : vraie transparence (sinon tache blanche)
    for m in J['materials']:
        if m['name'].replace('_shiny', '') in r['materiaux'] and 'emission_au_repos' in m.get('extras', {}): m['extras']['emission_au_repos']['valeur'] = bas
    for a in J['animations']:
        attaque = any(x in a['name'] for x in r['attaques']); d = max(J['accessors'][s['input']]['max'][0] for s in a['samplers'])
        L = a.setdefault('extras', {}).setdefault('lumieres', {})
        fin = a['name'].rsplit('_', 1)[-1]
        if attaque and fin in ('start', 'loop', 'end'):      # attaque en trois morceaux : monte, reste, s'éteint
            x0 = {'start': (bas, 1.0), 'loop': (1.0, 1.0), 'end': (1.0, bas)}[fin]
            for x in r['materiaux']: L[x] = {'t': [0.0, round(d * .6, 4)], 'v': list(x0)}
            n += 1; continue
        for x in r['materiaux']: L[x] = {'t': [0.0, round(d * .2, 4), round(d * .7, 4), round(d * .95, 4)], 'v': [bas, 1.0, 1.0, bas]} if attaque else {'t': [0.0], 'v': [bas]}
        n += attaque
    return 'allumee dans %d animations' % n

def voile_sans_doublure(g, r, ctx):
    """Corayôme : son corps de fantôme est translucide (alpha 0,54), mais une doublure opaque (« _iris », faite pour
    les yeux) était dessinée dessous : on ne voyait plus la petite tête à l'intérieur. Doublure rendue invisible."""
    n = 0
    for m in g.j['materials']:
        if m.get('extras', {}).get('coque'): m['extras']['coque_alpha'] = r['alpha']      # lu par la page (coques3D)
        if not m['name'].replace('_shiny', '').endswith('_iris'): continue
        m['alphaMode'] = 'MASK'; m['alphaCutoff'] = 0.5; m['pbrMetallicRoughness'] = {'metallicFactor': 0.0, 'roughnessFactor': 1.0, 'baseColorFactor': [1.0, 1.0, 1.0, 0.0]}
        m.pop('emissiveTexture', None); m.pop('emissiveFactor', None); n += 1
    return '%d matieres' % n

def oeil_sous_la_peau(g, r, ctx):
    """Têtampoule, Ampibidou : la planche de l'œil est un grand rectangle orange ou jaune ; dans le jeu, la peau
    (LowerEyelidColorMap, percée de deux trous) passe PAR-DESSUS. Elle n'était pas dessinée : bandes jaunes."""
    n = 0
    for m in g.j['materials']:
        i = jeu_texture(m, 'LowerEyelidColorMap')
        if i is None: continue
        bt = m['pbrMetallicRoughness']['baseColorTexture']; et = m.get('emissiveTexture'); peau = g.image(i)
        b = g.image(bt['index']); w, h = max(b.width, peau.width), max(b.height, peau.height)
        t = lambda im: np.stack([np.asarray(c.resize((w, h), Image.BICUBIC), np.float64) for c in im.split()], -1) / 255
        B, P = t(b), t(peau); k = P[..., 3:]; te = np.array((m['extras']['parametres_jeu']['couleurs'].get('BaseColorLayer8') or [1, 1, 1])[:3])
        enc = lambda x: Image.fromarray((np.concatenate([np.clip(x, 0, 1), np.ones((h, w, 1))], -1) * 255 + .5).astype(np.uint8), 'RGBA')
        bt['index'] = g.texture(enc(B[..., :3] * (1 - k) + _srgb(_lin(P[..., :3]) * te) * k), bt['index'])
        if et: et['index'] = g.texture(enc(t(g.image(et['index']))[..., :3] * (1 - k)), et['index'])
        n += 1
    assert n
    return '%d matieres' % n

def animations_du_modele_devant(g, r, ctx):
    """Éthernatos Infinimax : les animations de Violet sont faites pour sa forme normale (corps disloqué).
    Les siennes, celles d'Épée, passent en premier ; les autres restent, à la suite."""
    A = g.j['animations']; g.j['animations'] = [a for a in A if a['name'].startswith(r['prefixe'])] + [a for a in A if not a['name'].startswith(r['prefixe'])]
    return g.j['animations'][0]['name']


# --- 5. Couleurs de matériaux d'Épée -------------------------------------------------------------
def couleur_ajoutee(g, r, ctx):
    """Éthernatos Infinimax : le jeu AJOUTE « L1AddColor0 » à la couleur et au calque (chair rose, et non
    rouge saumon : comparé au sprite HOME)."""
    fait = []
    for m in g.j['materials']:
        if m['name'].replace('_shiny', '') not in r['materiaux']: continue
        plus = np.array(m['extras']['parametres_jeu']['col']['L1AddColor0'][:3])
        for ref in (m['pbrMetallicRoughness'].get('baseColorTexture'), m.get('emissiveTexture')):
            if not ref: continue
            x = np.asarray(g.image(ref['index']), np.float64) / 255; vide = (x[..., :3].max(-1) < .02) & (x[..., 3] < .02)
            y = _srgb(np.clip(_lin(x[..., :3]) + plus, 0, .92))
            # zones où l'image n'a pas de couleur à elle (alpha 0) : rose mesuré sur le sprite HOME
            if ref is m['pbrMetallicRoughness'].get('baseColorTexture') and 'rose' in r:
                salmon = (np.abs(x[..., :3] - np.array(r['remplace']) / 255).max(-1) < .04); y[salmon] = np.array(r['rose']) / 255
            y[..., 2] = np.clip(y[..., 2] * r.get('bleu', 1), 0, 1); y[vide] = 0
            ref['index'] = g.texture(Image.fromarray((np.concatenate([y, x[..., 3:]], -1) * 255 + .5).astype(np.uint8), 'RGBA'), ref['index'])
        fait.append(m['name'])
    return ', '.join(fait)

def muscles_mouscoto(g, r, ctx):
    """Le calque jaune ne colore que quelques points (son alpha, 2e jeu de coordonnées) : il couvrait tout.
    Le reste brille de sa propre couleur ; le bord doré vient du reflet « sphere_0877d_env »."""
    fait = []
    for m in g.j['materials']:
        nom = m['name'].replace('_shiny', '')
        if nom == r['calque']:
            x = np.asarray(g.image(jeu_texture(m, 'LyCol0Tex'))).copy(); x[..., :3] = (x[..., :3] * (x[..., 3:] / 255.0)).astype(np.uint8)
            m['emissiveTexture']['index'] = g.texture(Image.fromarray(x, 'RGBA'), m['emissiveTexture']['index'])
            m['extras'].pop('masque_lumiere', None); m['extras']['lumiere_melange'] = True; fait.append(m['name'])
        elif nom in r['lumineux']:
            b = m['pbrMetallicRoughness']['baseColorTexture']; x = np.asarray(g.image(b['index']), np.float64) / 255
            y = _srgb(_lin(x[..., :3]) * r['force'])
            m['emissiveTexture'] = dict(b, index=g.texture(Image.fromarray((y * 255 + .5).astype(np.uint8), 'RGB').convert('RGBA'), b['index']))
            m['emissiveFactor'] = [1, 1, 1]; fait.append(m['name'])
    return ', '.join(fait)

def yeux_led(g, r, ctx):
    """Yeux à points lumineux des Paradoxes du futur : trop sombres à côté du reste de la tête (comparés
    aux sprites HOME). Les vides noirs entre les points sont en partie comblés par leur couleur (fermeture :
    le contour du dessin ne bouge pas), puis la lumière est montée SANS changer la teinte.
    « rouge_seul » : ne touche que la pupille rose (Têtes-de-Fer, dont la texture porte aussi la tête bleue)."""
    from PIL import ImageFilter
    def ferme(x, n):
        f = [Image.fromarray((x[..., c] * 255 + .5).astype(np.uint8)).filter(ImageFilter.MaxFilter(n)).filter(ImageFilter.MinFilter(n)) for c in range(x.shape[-1])]
        return np.stack([np.asarray(a, np.float64) / 255 for a in f], -1)
    fait = []; cache = {}
    for m in g.j['materials']:
        if m['name'].replace('_shiny', '') not in r['materiaux'] or not m.get('emissiveTexture'): continue
        fondu = m.get('alphaMode') == 'BLEND'
        for ref in (m['emissiveTexture'], m['pbrMetallicRoughness'].get('baseColorTexture')):
            if not ref or (ref is not m['emissiveTexture'] and not fondu): continue
            cle = ref['index']
            if cle not in cache:
                x = np.asarray(g.image(cle), np.float64) / 255
                y = x + r['comble'] * (ferme(x, r['grille']) - x)
                li = _lin(y[..., :3]); haut = li.max(-1, keepdims=True)
                li = li * np.minimum(r['gain'], 1 / np.maximum(haut, 1e-4))
                z = np.concatenate([_srgb(np.clip(li, 0, 1)), np.clip(y[..., 3:] * (r['plein'] if fondu else 1), 0, 1)], -1)
                if r.get('rouge_seul'):
                    q = Image.fromarray(((x[..., 0] > x[..., 1] * 1.4 + .05) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(r['grille'])).filter(ImageFilter.MinFilter(r['grille']))
                    q = np.asarray(q)[..., None] > 0; z = np.where(q, z, x)
                cache[cle] = g.texture(Image.fromarray((z * 255 + .5).astype(np.uint8), 'RGBA'), cle)
            ref['index'] = cache[cle]
        fait.append(m['name'])
    return ', '.join(fait)

def paupieres(g, r, ctx):
    """Yeux de Violet à paupières (« EyelidType ») : le jeu RELÈVE la paupière au repos en décalant sa planche
    (UVScaleOffset2, 0,6 pour Dofin ; paupière du bas : UVScaleOffset4). Le convertisseur la dessinait sans
    décalage, donc à mi-hauteur : regard blasé. On redessine l'œil avec la paupière à sa place, et on donne à la
    page l'œil nu, les planches et les pistes du jeu (clignements), lues dans les .tracm (paupieres.py)."""
    import paupieres as P_jeu, vers_glb_trinity as V
    fait = []; faits = set()
    for m in g.j['materials']:
        ex = m.get('extras') or {}; p = ex.get('parametres_jeu') or {}; o = p.get('options') or {}; nom = m['name'].replace('_shiny', '')
        haut, bas = jeu_texture(m, 'UpperEyelidColorMap'), jeu_texture(m, 'LowerEyelidColorMap')
        if o.get('EyelidType') not in ('All', 'Upper') or haut is None: continue
        images = {t['nom']: g.image(t['jeuTexture']['index']) for t in ex['textures_jeu'] if 'jeuTexture' in t}
        c = p['couleurs']
        mt = {'nom': nom, 'textures': {t['role']: {'fichier': t['nom']} for t in ex['textures_jeu'] if 'jeuTexture' in t}, 'f4': c, 'f': p['valeurs'],
              'options': o, 'shader': p['shaders'], 'alpha': p.get('alpha', '')}
        nu = V.couleur_base(mt, images).convert('RGBA')
        if nu.getchannel('A').getextrema()[0] < 255: continue      # planche découpée (petites têtes de Pomdorochi) : jamais couverte
        lum = V._lumiere(mt, images); bt = m['pbrMetallicRoughness']['baseColorTexture']; et = m.get('emissiveTexture')
        w, h = max(256, nu.width), max(256, nu.height)
        nu = nu.resize((w, h), Image.BICUBIC)
        if r.get('reflet'): nu, lum = _reflet(g, m, p, r['reflet'], w, h)
        a = np.asarray(nu, np.float64)[..., :3] / 255; voile = np.ones((h, w, 1))
        yy, xx = np.mgrid[0:h, 0:w]; u, v = (xx + .5) / w, (yy + .5) / h
        P = {'oeil': {'index': g.texture(nu, bt['index'])}}
        for cle, i, uv, teinte in (('haut', haut, 'UVScaleOffset2', 'BaseColorLayer7'), ('bas', bas if o['EyelidType'] == 'All' else None, 'UVScaleOffset4', 'BaseColorLayer8')):
            if i is None: continue
            so = [float(x) for x in c.get(uv, [1, 1, 0, 0])]; so[2] = -(so[2] - round(so[2])) + 0.0  # tour complet (1.0) = aucun décalage : Chongjian ; le jeu lit « UV - décalage », V vers le haut
            te = [min(1.0, max(0.0, float(x))) for x in c.get(teinte, [1, 1, 1])[:3]]
            im = np.asarray(g.image(i), np.float64) / 255; H, L = im.shape[:2]
            pl = im[np.clip(((v * so[1] + so[3]) * H).astype(int), 0, H - 1), np.clip(((u * so[0] + so[2]) * L).astype(int), 0, L - 1)]
            k = pl[..., 3:]; a = a * (1 - k) + _srgb(_lin(pl[..., :3]) * np.array(te)) * k; voile = voile * (1 - k)
            P[cle] = {'jeuTexture': {'index': i}, 'uv': [round(x, 4) for x in so], 'teinte': [round(x, 4) for x in te]}
        bt['index'] = g.texture(Image.fromarray((np.concatenate([np.clip(a, 0, 1), np.ones((h, w, 1))], -1) * 255 + .5).astype(np.uint8), 'RGBA'), bt['index'])
        if lum is not None and et:
            x = np.clip(V._taille(lum, w, h), 0, 1)
            enc = lambda y: Image.fromarray((np.concatenate([_srgb(y), np.ones((h, w, 1))], -1) * 255 + .5).astype(np.uint8), 'RGBA')
            P['lueur'] = {'index': g.texture(enc(x), et['index'])}; et['index'] = g.texture(enc(x * voile), et['index'])
        ex['paupieres'] = P; faits.add(nom); fait.append(m['name'])
    source = g.j['extras']['chimere']['maillage_et_textures']; n = 0
    pistes = P_jeu.du_modele(ctx['racine'], source['fichier'][:-4]) if fait else {}
    for an in g.j['animations']:
        e = an.get('extras') or {}
        L = pistes.get(e.get('nom_dans_le_jeu')) if e.get('jeu') == 'SV' else None
        entier = lambda z: [None if q is None else q - round(q) + 0.0 if k in (0, 2) else q for k, q in enumerate(z)]
        d = {mat: {'t': x['t'], 'v': [entier(z) for z in x['v']]} for x in L or [] for mat in x['m'] if mat in faits}
        if d: an['extras']['paupieres'] = d; n += 1
    return '%s ; %d animations' % (', '.join(fait), n) if fait else ''

def _reflet(g, m, p, reflet, w, h):
    """Œil redessiné par ses couches, avec les deux reflets de HOME. Celui du haut est calculé par le jeu (vernis de
    l'œil) ; le convertisseur le posait au milieu, sur la pupille, avec une encoche noire et un anneau blanc."""
    lym = np.stack([np.asarray(x.resize((w, h), Image.BICUBIC), np.float64) for x in g.image(jeu_texture(m, 'LayerMaskMap')).split()], -1) / 255; c = np.ones((h, w, 3))
    for k in range(4): c += (np.array(p['couleurs']['BaseColorLayer%d' % (k + 1)][:3]) - c) * lym[..., k:k + 1]
    yy, xx = np.mgrid[0:h, 0:w]; x0, y0, rx, ry, penche = reflet; u, v = (xx + .5) / w - x0, (yy + .5) / h - y0
    d = np.hypot((u - penche * v) / rx, v / ry); haut = np.clip((1 - d) * min(rx * w, ry * h) / 1.5 + .5, 0, 1)[..., None]
    c = c + (1 - c) * haut; lum = np.maximum(lym[..., 3:4], haut) * np.ones(3)
    return Image.fromarray((np.concatenate([_srgb(np.clip(c, 0, 1)), np.ones((h, w, 1))], -1) * 255 + .5).astype(np.uint8), 'RGBA'), lum

def paupieres_et_reflet(g, r, ctx):
    """Dofin et Superdofin : paupières, plus le reflet du haut de l'œil à sa place."""
    return paupieres(g, r, ctx)

def paupieres_entieres(g, r, ctx):
    """Chongjian : planches de paupières décalées d'un tour complet ; lues au bord de l'image, elles
    donnaient des rayures, œil à la fois ouvert et fermé."""
    return paupieres(g, r, ctx)

def texture_en_gris(g, r, ctx):
    """Méga-Golgopathe : la planche des bras et des jambes n'a qu'UN canal dans le jeu (nuances de gris) ; lue comme
    du rouge pur, elle rendait les membres rouges. Couleurs du jeu reposées dessus par le masque des couches."""
    fait = []
    for m in g.j['materials']:
        nom = m['name'].replace('_shiny', ''); teintes = r['materiaux'].get(nom)
        if not teintes: continue
        ref = m['pbrMetallicRoughness']['baseColorTexture']; im = g.image(ref['index']); w, h = im.size
        for t in m['extras']['textures_jeu']:
            if t.get('role') == 'BaseColorMap': tj = t['jeuTexture']
        alb = g.image(tj['index']); a = np.asarray(alb); assert a[..., 1:3].max() == 0, 'planche deja en couleurs'
        gris = Image.merge('RGBA', [alb.split()[0]] * 3 + [alb.split()[3]]); tj['index'] = g.texture(gris, tj['index'])
        L = teintes if m['name'].endswith('_shiny') else [m['extras']['parametres_jeu']['couleurs']['BaseColorLayer%d' % k][:3] for k in (1, 2, 3, 4)]
        lym = np.stack([np.asarray(x.resize((w, h), Image.BILINEAR), np.float64) for x in g.image(jeu_texture(m, 'LayerMaskMap')).split()], -1) / 255; c = np.ones((h, w, 3))
        for k in range(4): c += (np.array(L[k]) - c) * lym[..., k:k + 1]
        c = _srgb(np.clip(c * _lin(np.asarray(gris.split()[0].resize((w, h), Image.BILINEAR), np.float64) / 255)[..., None], 0, 1)) * 255
        ecart = np.abs(c[..., 0] - np.asarray(im)[..., 0]).mean()
        ref['index'] = g.texture(Image.fromarray(np.dstack([(c + .5).astype(np.uint8), np.asarray(im)[..., 3]]), 'RGBA'), ref['index']); fait.append('%s (ecart rouge %.1f)' % (m['name'], ecart))
    assert fait, 'materiau introuvable'
    return ', '.join(fait)

def images_repetees(g, r, ctx):
    """Ho-Oh, Ogerpon, Terapagos... : dans la fiche du jeu, le mode « 1 » veut dire REPETER l'image (cristaux repetes 8 fois),
    le convertisseur l'ecrivait « bord etire » : la ou l'image deborde, on ne voyait que son bord (yeux blancs de Ho-Oh)."""
    J = g.j; neuf = {}; fait = set(); miroir = False
    def repete(i):       # « miroir » : la carte des couches est en miroir (mode 6) sur une image de fond unie (flammes de Flamigator)
        t = J['textures'][i]; s = J['samplers'][t['sampler']] if 'sampler' in t else {}
        if 33071 not in (s.get('wrapS'), s.get('wrapT')): return i
        if (i, miroir) not in neuf:
            s2 = dict(s, **{k: 10497 for k in ('wrapS', 'wrapT') if s.get(k) == 33071})
            if miroir: s2['wrapS'] = 33648
            if s2 not in J['samplers']: J['samplers'].append(s2)
            J['textures'].append(dict(t, sampler=J['samplers'].index(s2))); neuf[(i, miroir)] = len(J['textures']) - 1
        return neuf[(i, miroir)]
    def visite(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if (k.endswith('Texture') or k == 'jeuTexture') and isinstance(v, dict) and isinstance(v.get('index'), int): v['index'] = repete(v['index'])
                else: visite(v)
        elif isinstance(x, list):
            for v in x: visite(v)
    for m in J['materials']:
        if m['name'].replace('_shiny', '') in r['materiaux']: miroir = m['name'].replace('_shiny', '') in r.get('miroir', []); visite(m); fait.add(m['name'])
    assert fait and neuf, 'rien a repeter'
    return ', '.join(sorted(fait))

def couches_glissantes(g, r, ctx):
    """Éthernatos Infinimax : marbré FIXE sous une planche de traits blancs qui glisse seule (un tour en 50 s). Le
    convertisseur avait fondu les deux en une image. La page refait le montage (couchesGlissantes3D) ; ailleurs, on
    voit le marbré sans les traits. Aussi : lueur du corps au fil des animations (L1AddColor0Val, lue dans Épée) et
    2e boucle du jeu (loop02, anneau de la tête) jouée en même temps que la première."""
    J = g.j; fait = []; ext = 'KHR_texture_transform'
    for m in J['materials']:
        if m['name'] not in r['materiaux']: continue
        i = {t['role']: t['jeuTexture']['index'] for t in m['extras']['textures_jeu'] if 'jeuTexture' in t}; pj = m['extras']['parametres_jeu']; val, col = pj['val'], pj['col']
        e = [val['Layer1UVScaleU'], val['Layer1UVScaleV']]
        m['extras']['couches_glissantes'] = {'dessus': i['Col0Tex'], 'dessous': i['LyCol0Tex'], 'echelle': e, 'traits': bool(pj['switch'].get('SwitchPriority')),
                                             'ajout': [round(x, 4) for x in col['L1AddColor0'][:3]], 'bord': [round(x, 4) for x in col['RimColor'][:3]], 'teinte': r['teinte']}   # teinte : mesurée sur HOME (nos couleurs brutes tiraient vers l'orange)
        m['pbrMetallicRoughness']['baseColorTexture'] = {'index': i['LyCol0Tex'], 'texCoord': 1, 'extensions': {ext: {'scale': e}}}
        for k in ('emissiveTexture', 'emissiveFactor', 'alphaMode'): m.pop(k, None)
        for k in ('lumiere_melange', 'coque'): m['extras'].pop(k, None)
        fait.append(m['name'])
    # le marbré se lit sur le 1er jeu de coordonnées du jeu (UV0, celui de BodyA : mêmes sommets), les traits sur le 2e
    faites = set()
    for me in J['meshes']:
        uv0 = [p['attributes']['TEXCOORD_0'] for p in me['primitives'] if J['materials'][p['material']]['name'] == r['uv0_de']]
        for p in me['primitives']:
            if uv0 and J['materials'][p['material']]['name'] in fait and J['accessors'][uv0[0]]['count'] == J['accessors'][p['attributes']['POSITION']]['count']: p['attributes']['TEXCOORD_1'] = uv0[0]; faites.add(uv0[0])
    # lumière blanche au creux de la paume : elle éclaire par elle-même (EmissionMaskUse), sans être une coque
    for m in J['materials']:
        if m['name'] in r.get('lumieres', []):
            m['extras'].pop('coque', None); m.setdefault('extensions', {})['KHR_materials_unlit'] = {}; m['alphaMode'] = 'BLEND'
            if 'KHR_materials_unlit' not in J.setdefault('extensionsUsed', []): J['extensionsUsed'].append('KHR_materials_unlit')
    assert fait, 'materiau introuvable'
    if ext not in J.setdefault('extensionsUsed', []): J['extensionsUsed'].append(ext)
    # lueur du corps, animation par animation
    n = 0; archive = os.path.join(ctx['racine'], 'ROMS', 'romfs-epee', 'bin', 'archive', 'pokemon', r['source'] + '.gfpak')
    if os.path.exists(archive):
        import gfpak, gfbanm, gfbmdl
        noms = gfbanm.noms_possibles([x.strip() for x in open(os.path.join(ICI, 'noms_animations.txt'), encoding='utf-8') if x.strip()], [r['source'], r['source'].rsplit('_', 1)[0]])
        A = {a['name']: a for a in J['animations']}
        for f in gfpak.lire(archive):
            if f['data'][:4] not in (b'BNTX', b'BNSH'):
                try: mo = gfbmdl.lire(f['data'])
                except Exception: mo = {'maillages': []}
                for ma in mo['maillages']:                                   # morceau sans BodyA (cou) : UV0 repris dans le jeu
                    for me in J['meshes']:
                        for p in me['primitives']:
                            acc = J['accessors'][p['attributes']['POSITION']]
                            if J['materials'][p['material']]['name'] not in fait or p['attributes'].get('TEXCOORD_1') in faites or 'UV0' not in ma['v'] or len(ma['v']['UV0']) != acc['count']: continue
                            u = np.asarray(ma['v']['UV0'], np.float32).copy(); u[:, 1] = 1 - u[:, 1]
                            p['attributes']['TEXCOORD_1'] = g.accesseur(g.vue(u.tobytes()), len(u), {'componentType': 5126, 'type': 'VEC2'}); faites.add(p['attributes']['TEXCOORD_1'])
            nom = noms.get(f['hash']); a = A.get('SWSH_' + (nom[len(r['source']) + 1:-7] if nom else 'sans_nom_%016x' % f['hash']))
            if a is None: continue
            x = gfbanm.lire(f['data'])
            for mat in fait:
                p = x['materiaux'].get(mat, {}).get('L1AddColor0Val')
                if p is None or len(p[0]) < 2 or max(p[1]) < .002: continue
                T, V = [float(t) / x['ips'] for t in p[0]], [round(float(v), 3) for v in p[1]]
                K = [k for k in range(len(V)) if k in (0, len(V) - 1) or abs(2 * V[k] - V[k - 1] - V[k + 1]) > .0015 or k % 12 == 0]
                a.setdefault('extras', {}).setdefault('ajouts', {})[mat] = {'t': [round(T[k], 4) for k in K], 'v': [V[k] for k in K]}; n += 1
    # 2e boucle : os qu'elle seule fait bouger, et que l'animation laisse figés
    L = next(a for a in J['animations'] if a['name'] == r['boucle2'])
    def bouge(a, c): return float(np.ptp(g.lire(a['samplers'][c['sampler']]['output']).astype(np.float64), 0).max()) > (2e-3 if J['accessors'][a['samplers'][c['sampler']]['output']]['componentType'] == 5126 else 60)
    os2 = {c['target']['node'] for c in L['channels'] if c['target']['path'] != 'weights' and bouge(L, c)} - {None}
    un = {J['nodes'].index(x) for x in J['nodes'] if x.get('name') in set(sum(((a.get('extras') or {}).get('mouvement_permanent', {}).get('os', []) for a in J['animations'] if a is L), []))}
    for a in J['animations']:
        if a is L: continue
        pris = {c['target'].get('node') for c in a['channels'] if c['target'].get('node') in os2 and c['target']['path'] != 'weights' and bouge(a, c)}
        libres = sorted(os2 - pris - un)
        if libres: a.setdefault('extras', {})['mouvement_permanent_2'] = {'boucle': r['boucle2'], 'os': [J['nodes'][i]['name'] for i in libres]}
    return '%s ; %d lueurs ; %s : %s' % (', '.join(fait), n, r['boucle2'], ', '.join(J['nodes'][i]['name'] for i in sorted(os2 - un)))

def contour_noir(g, r, ctx):
    """Flotillon : contour des yeux et cils, noirs dans le jeu et sur HOME ; notre rendu leur donnait le jaune-brun
    de la planche du corps. Matière noire à eux, sans toucher au corps."""
    J = g.j; fait = 0; i_m = None
    for me in J['meshes']:
        if r['morceau'] not in me['name']: continue
        for q in me['primitives']:
            if i_m is None:
                J['materials'].append({'name': 'contour_noir', 'doubleSided': True, 'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 0.9, 'baseColorFactor': [0.003, 0.003, 0.003, 1.0]}})
                i_m = len(J['materials']) - 1
            q['material'] = i_m; fait += 1
            for v in q.get('extensions', {}).get('KHR_materials_variants', {}).get('mappings', []): v['material'] = i_m
    assert fait, 'morceau introuvable'
    return '%d morceau(x)' % fait

def defilement_inverse(g, r, ctx):
    """Sable de Dunaconda Gigamax : la texture (2e couche, Layer1) glissait dans le sens INVERSE du nuage, à la même
    vitesse : les deux s'annulaient et elle paraissait immobile. Dans le bon sens elle tourne deux fois plus vite que
    lui. Retours à 0 déroulés : plus d'image floue à chaque tour."""
    n = 0
    for expr in [g.j['extras'].get('textures_animees_permanentes') or {}] + [(a.get('extras') or {}).get('expressions') or {} for a in g.j['animations']]:
        for nom, p in expr.items():
            if nom not in r['materiaux'] or not p.get('du'): continue
            d = np.asarray(p['du'], np.float64); saut = np.zeros(len(d)); dd = np.diff(d); saut[1:] = np.cumsum(-np.round(dd) * (np.abs(dd) > .5))
            p['du'] = [round(float(-x), 4) for x in d + saut]; n += 1
    return '%d pistes' % n if n else ''

def interieur_plein(g, r, ctx):
    """Couronne de Sylveroy : deux morceaux partagent la meme matiere transparente, la coque et l'interieur (pistil). Dans
    le jeu l'interieur est plein, dessine d'abord, et ne se voit qu'a travers l'etoile mauve du dessus. Avant, c'etait une
    2e coque peinte par-dessus la premiere. L'interieur recoit sa matiere, opaque ; ses parois prennent la teinte vue a
    travers l'etoile (« paroi », mesuree sur une video d'Epee ou sur HOME). « bas » : couronne des cavaliers, plus
    lumineuse et plus pale vers le bas (HOME)."""
    J = g.j; neuves = {}; coques = set()
    def interieur(i):
        if i in neuves: return neuves[i]
        m = json.loads(json.dumps(J['materials'][i])); m['name'] = m['name'].replace('_shiny', '') + '_interieur' + ('_shiny' if m['name'].endswith('_shiny') else '')
        for k in ('alphaMode', 'emissiveTexture', 'emissiveFactor'): m.pop(k, None)
        for k in ('coque', 'emission_au_repos'): m['extras'].pop(k, None)
        t = m['pbrMetallicRoughness']['baseColorTexture']; a = np.asarray(g.image(t['index']).convert('RGBA') if hasattr(g.image(t['index']), 'convert') else g.image(t['index'])).copy()
        h, w = a.shape[:2]; yy, xx = np.mgrid[0:h, 0:w]; pistil = (xx > .64 * w) & (yy > .78 * h)
        a[~pistil, :3] = r['paroi']; a[..., 3] = 255
        pied = pistil & (a[..., 1].astype(int) > a[..., 0].astype(int) + 12)      # pied vert du pistil : on le devine a peine
        a[pied, :3] = a[pied, :3] * .15 + np.array(r['paroi']) * .85
        m['pbrMetallicRoughness']['baseColorTexture'] = dict(t, index=g.texture(Image.fromarray(a.astype(np.uint8), 'RGBA').convert('RGB'), t['index']))
        if r.get('lueur'):      # l'interieur s'eclaire un peu lui-meme : dans le jeu l'etoile est unie, sans ombre
            m['emissiveTexture'] = dict(m['pbrMetallicRoughness']['baseColorTexture']); m['emissiveFactor'] = [r['lueur']] * 3
        if r.get('eclaire'):    # la couronne s'allume (rugissement, attaques) : l'interieur aussi, au meme moment
            l = a[..., :3].astype(np.float64); l[~pistil] = r['eclaire']; l[pied] = r['eclaire']
            m['emissiveTexture'] = dict(m['pbrMetallicRoughness']['baseColorTexture'], index=g.texture(Image.fromarray(l.astype(np.uint8), 'RGB'), t['index']))
            m['emissiveFactor'] = [0.0, 0.0, 0.0]; m['extras']['emission_au_repos'] = {'valeur': 0.0}
        J['materials'].append(m); neuves[i] = len(J['materials']) - 1
        return neuves[i]
    for me in J['meshes']:
        for p in me['primitives']:
            v = ((p.get('extensions') or {}).get('KHR_materials_variants') or {}).get('mappings', [])
            if me['name'].endswith(r['dedans']):
                p['material'] = interieur(p['material'])
                for x in v: x['material'] = interieur(x['material'])
            elif me['name'].endswith(r['dehors']): coques.update([p['material']] + [x['material'] for x in v])
    assert neuves and coques, 'morceaux introuvables'
    if r.get('eclaire'):
        for an in J['animations']:
            L = (an.get('extras') or {}).get('lumieres') or {}
            for i in list(neuves):
                n = J['materials'][i]['name'].replace('_shiny', '')
                if n in L: L[n + '_interieur'] = L[n]
    if 'bas' in r:
        for i in coques:
            m = J['materials'][i]; t = m['emissiveTexture']; e = np.asarray(g.image(t['index'])).astype(np.float64).copy()[..., :3]
            msk = np.asarray(g.image(jeu_texture(m, 'EmissionMaskTex'))).astype(np.float64)[..., 0]; ly = np.asarray(g.image(jeu_texture(m, 'LyCol0Tex'))).astype(np.float64)[..., :3]
            H, W = e.shape[:2]; h, w = msk.shape; x = (np.arange(W) + .5) / W * 2; x = np.where(x > 1, 2 - x, x)      # deux motifs par image, en miroir
            ix = np.minimum((x * w).astype(int), w - 1); iy = np.minimum(((np.arange(H) + .5) / H * h).astype(int), h - 1)
            k = msk[iy][:, ix][..., None] / 255; L = ly[iy][:, ix]; vert = ((L[..., 1] > L[..., 0] + 60) & (L[..., 1] > L[..., 2]))[..., None]
            e = np.where(vert, L * k + np.array(r['bas'], np.float64) * (1 - k), e)
            m['emissiveTexture'] = dict(t, index=g.texture(Image.fromarray(np.clip(e, 0, 255).astype(np.uint8), 'RGB'), t['index']))
    return ', '.join(sorted(J['materials'][i]['name'] for i in neuves.values()))

def verifier(g):
    """Chaque donnée citée existe et tient dans sa zone (sinon le modèle ne s'ouvrirait plus)."""
    J = g.j
    for v in J['bufferViews']: assert v.get('byteOffset', 0) + v['byteLength'] <= len(g.b), 'zone hors du fichier'
    for a in J['accessors']:
        if 'bufferView' not in a: continue
        v = J['bufferViews'][a['bufferView']]; t = _NB[a['type']] * np.dtype(_TYPES[a['componentType']]).itemsize; pas = v.get('byteStride') or t
        assert a.get('byteOffset', 0) + (a['count'] - 1) * pas + t <= v['byteLength'], 'donnee trop courte'
    for a in J['animations']:
        for s in a['samplers']:
            e, o = J['accessors'][s['input']]['count'], J['accessors'][s['output']]['count']
            assert o % e == 0, 'piste incoherente dans ' + a['name']
    for m in J['materials']:
        for t in (m['pbrMetallicRoughness'].get('baseColorTexture'), m.get('emissiveTexture')):
            assert t is None or t['index'] < len(J['textures']), 'texture absente'

REGLES = {f.__name__: f for f in (bouche_du_maillage, taches_spinda, os_en_place, calque_eteint, matiere, visage, lumiere_attaque, ultra_necrozma, couleurs_animees_ul, couleurs_chromatiques, teinte_cristaux, crane_blanc, gemme_lady, mouvement_permanent, os_raccroches, os_en_pose, animations_recopiees, doigts_rapparies, morceau_montre, couche_echangee, animations_retirees, regard_recentre, contour_retourne, machoire_recalee, oeil_sous_la_peau, lumiere_des_attaques, voile_sans_doublure, lueur_sans_addition, manchons_droits, animations_du_modele_devant, couleur_ajoutee, muscles_mouscoto, yeux_led, paupieres, paupieres_et_reflet, paupieres_entieres, texture_en_gris, images_repetees, couches_glissantes, contour_noir, defilement_inverse, interieur_plein)}

_CONF = None

def regles_de(modele):
    """Règles d'un modèle (« 0219_Volcaropod »), dans l'ordre du fichier."""
    global _CONF
    if _CONF is None: _CONF = json.load(open(os.path.join(ICI, 'regles_correctifs.json'), encoding='utf-8'))
    return _CONF['modeles'].get(modele, [])

def appliquer(chemin, modele, racine):
    """Applique les règles du modèle au fichier « chemin ». Renvoie (faites, ratées)."""
    regles = regles_de(modele)
    if not regles: return [], []
    ctx = {'racine': racine, 'nom': modele}; faites, ratees = [], []; g = Glb(chemin)
    for r in regles:
        avant = (json.dumps(g.j), bytes(g.b))
        try:
            uv_changees = r['regle'] == 'couches_glissantes'      # cette règle corrige le choix des coordonnées de texture, rien d'autre
            forme = lambda g: json.dumps([[{k: v for k, v in p['attributes'].items() if not (uv_changees and k.startswith('TEXCOORD'))}, p.get('indices')] for m in g.j['meshes'] for p in m['primitives']])
            anims = [a['name'] for a in g.j['animations']]; mailles = forme(g)
            info = REGLES[r['regle']](g, r, ctx); memes = [a['name'] for a in g.j['animations']]
            if r['regle'] == 'animations_retirees': anims = [x for x in anims if not x.startswith(r['prefixe'])]
            assert anims == memes or (r['regle'] == 'animations_du_modele_devant' and sorted(anims) == sorted(memes)), "ordre des animations change"
            assert mailles == forme(g), 'maillage change'
            verifier(g); faites.append('%s : %s' % (r['regle'], info))
        except Exception as e:
            g.j, g.b, g.images = json.loads(avant[0]), bytearray(avant[1]), {}
            ratees.append('%s : %s' % (r['regle'], str(e) or type(e).__name__))
    g.j['extras']['chimere']['correctifs'] = [x.split(' : ')[0] for x in faites]
    g.ecrire(chemin); verifier(Glb(chemin))
    return faites, ratees
