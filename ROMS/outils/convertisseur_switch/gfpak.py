# Lecture des archives .gfpak (GFLXPACK) d'Épée/Bouclier, Let's Go et
# Légendes Arceus.
# Les noms de fichiers ne sont stockés que sous forme de « hash » : on reconnaît
# donc chaque fichier à son contenu (BNTX = textures, FlatBuffer = modèle...).
import os
import struct
import lz4.block

def lire(chemin):
    b = open(chemin, 'rb').read()
    if b[:8] != b'GFLXPACK':
        raise ValueError('pas une archive GFLXPACK')
    _ver, _pad, nf, nd, info, hachs, dossiers = struct.unpack_from('<IIIIQQQ', b, 8)
    hs = struct.unpack_from('<%dQ' % nf, b, hachs)
    # dossiers les uns à la suite des autres : (hash, nombre, entrées de 16 octets)
    rang_dossier = {}
    o = dossiers
    for d in range(nd):
        _h, c = struct.unpack_from('<QI', b, o); o += 16
        for k in range(c):
            rang_dossier[struct.unpack_from('<QI', b, o + 16 * k)[1]] = d
        o += 16 * c
    fichiers = []
    for i in range(nf):
        _niv, comp, taille, ctaille, _p, off = struct.unpack_from('<HHIIIQ', b, info + 24 * i)
        brut = b[off:off + ctaille]
        if comp == 2:      # LZ4 (cas normal dans Épée/Bouclier)
            data = lz4.block.decompress(brut, uncompressed_size=taille)
        elif comp == 0:    # non compressé
            data = brut
        elif comp == 3:    # Oodle (Légendes Arceus) : le décompresseur de Violet/Z-A
            import ooz
            data = ooz.decompress(brut, taille)
        else:              # 1 = zlib : pas rencontré pour l'instant
            raise ValueError(f'compression {comp} non geree')
        fichiers.append({'hash': hs[i], 'dossier': rang_dossier.get(i, -1), 'data': data})
    return fichiers
