# -*- coding: utf-8 -*-
"""Lire et écrire un .glb, enregistrer une image : le socle commun de tous les convertisseurs."""
import copy
import functools
import hashlib
import io
import json
import os
import struct

ICI = os.path.dirname(os.path.abspath(__file__))


def lire(chemin):
    """(description, données) ; les données sont modifiables."""
    with open(chemin, 'rb') as f:
        d = f.read()
    if d[:4] != b'glTF':
        raise ValueError('pas un .glb : ' + chemin)
    n = struct.unpack_from('<I', d, 12)[0]
    p = 20 + n
    fin = p + 8 + struct.unpack_from('<I', d, p)[0] if p + 8 <= len(d) else p
    return json.loads(d[20:p]), bytearray(d[p + 8:fin])


def description(chemin):
    """La description seule, sans lire les données (rapide)."""
    with open(chemin, 'rb') as f:
        return json.loads(f.read(struct.unpack('<I', f.read(20)[12:16])[0]))


def ecrire(chemin, g, binaire, accents=False):
    """Écrit d'abord à côté : un arrêt en plein milieu ne laisse jamais un modèle coupé."""
    fin = b'\0' * (-len(binaire) % 4)
    g['buffers'] = [{'byteLength': len(binaire) + len(fin)}]
    j = json.dumps(g, separators=(',', ':'), ensure_ascii=not accents).encode('utf-8')
    j += b' ' * (-len(j) % 4)
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    with open(chemin + '.ecrit', 'wb') as f:
        f.write(struct.pack('<4sIII4s', b'glTF', 2, 28 + len(j) + len(binaire) + len(fin), len(j), b'JSON') + j)
        f.write(struct.pack('<I4s', len(binaire) + len(fin), b'BIN\0')); f.write(binaire); f.write(fin)
    os.replace(chemin + '.ecrit', chemin)


def aligner(binaire):
    """Les données glTF commencent à un multiple de 4."""
    binaire.extend(b'\0' * (-len(binaire) % 4))


_PNG = {}


def png(img):
    """Image PIL -> octets PNG (sans perte). Le normal et le chromatique partagent la plupart de leurs
    images : chacune n'est compressée qu'une fois."""
    cle = (img.mode, img.size, hashlib.blake2b(img.tobytes(), digest_size=16).digest())
    if cle not in _PNG:
        f = io.BytesIO(); img.save(f, 'PNG')
        if len(_PNG) > 300:
            _PNG.clear()
        _PNG[cle] = f.getvalue()
    return _PNG[cle]


@functools.lru_cache(None)
def _annotations():
    with open(os.path.join(ICI, 'annotations_affichage.json'), encoding='utf-8') as f:
        return json.load(f)


def annotations(nom):
    """Réglages d'un modèle relevés à la main (annotations_affichage.json)."""
    return copy.deepcopy(_annotations().get(nom, {}))
