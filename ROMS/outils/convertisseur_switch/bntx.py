# Décodage des textures .bntx (format Nintendo Switch).
# Deux étapes : 1) remettre les blocs dans l'ordre normal (la Switch les range
# en « block linear » pour son GPU), 2) décompresser le format BCn en RGBA.
import struct
import numpy as np
import texture2ddecoder as t2d

# format (octet haut) -> (largeur bloc, hauteur bloc, octets par bloc, décodeur)
FORMATS = {0x07: (1, 1, 2, 'r5g6b5'), 0x09: (1, 1, 2, 'rg8'), 0x0a: (1, 1, 2, 'r16'),
    0x02: (1, 1, 1, 'r8'), 0x0b: (1, 1, 4, 'rgba8'), 0x0c: (1, 1, 4, 'bgra8'),
    0x1a: (4, 4, 8, 'bc1'), 0x1b: (4, 4, 16, 'bc2'), 0x1c: (4, 4, 16, 'bc3'),
    0x1d: (4, 4, 8, 'bc4'), 0x1e: (4, 4, 16, 'bc5'), 0x20: (4, 4, 16, 'bc7'),
}

def _dedans(data, larg_blocs, haut_blocs, bpp, bloc_haut):
    """Remet en ordre linéaire une image rangée en « block linear » (GOB 64x8)."""
    gob_l = -(-larg_blocs * bpp // 64)  # largeur de l'image en GOB
    x = np.arange(larg_blocs * bpp, dtype=np.int64)       # octets d'une ligne
    y = np.arange(haut_blocs, dtype=np.int64)[:, None]
    adr = ((y // (8 * bloc_haut)) * 512 * bloc_haut * gob_l
           + (x // 64) * 512 * bloc_haut
           + (y % (8 * bloc_haut) // 8) * 512
           + ((x % 64) // 32) * 256 + ((y % 8) // 2) * 64
           + ((x % 32) // 16) * 32 + (y % 2) * 16 + (x % 16))
    src = np.frombuffer(data, dtype=np.uint8)
    besoin = int(adr.max()) + 1
    if src.size < besoin:  # sécurité : données plus courtes que prévu
        src = np.concatenate([src, np.zeros(besoin - src.size, np.uint8)])
    return src[adr].tobytes()

def lire(b):
    """Renvoie [(nom, largeur, hauteur, RGBA bytes)] pour un fichier .bntx."""
    assert b[:4] == b'BNTX'
    n, infos = struct.unpack_from('<IQ', b, 0x24)
    out = []
    for k in range(n):
        p = struct.unpack_from('<Q', b, infos + 8 * k)[0]
        assert b[p:p + 4] == b'BRTI'
        (flags, dim, tile, swz, mips, samples, fmt, acc, w, h, d, arr, lay,
         lay2) = struct.unpack_from('<2B4H2x2I3i3I', b, p + 0x10)
        nom_adr, _parent, ptrs = struct.unpack_from('<3q', b, p + 0x60)
        ln = struct.unpack_from('<H', b, nom_adr)[0]
        nom = b[nom_adr + 2:nom_adr + 2 + ln].decode()
        mip0 = struct.unpack_from('<q', b, ptrs)[0]
        bw, bh, bpp, dec = FORMATS[fmt >> 8]
        lb, hb = -(-w // bw), -(-h // bh)
        bloc_haut = 1 << (lay & 7)
        # la hauteur de bloc est réduite pour les petites images (règle GPU)
        while bloc_haut > 1 and hb <= (bloc_haut // 2) * 8:
            bloc_haut //= 2
        taille = len(b) - mip0
        lin = _dedans(b[mip0:mip0 + taille], lb, hb, bpp, bloc_haut)
        if dec == 'rgba8':
            rgba = lin
        elif dec == 'bgra8':
            a = np.frombuffer(lin, np.uint8).reshape(-1, 4)[:, [2, 1, 0, 3]]
            rgba = a.tobytes()
        elif dec == 'r8':
            a = np.frombuffer(lin, np.uint8)
            rgba = np.stack([a, a, a, np.full_like(a, 255)], 1).tobytes()
        elif dec == 'r16':                         # gris sur 16 bits : on garde l'octet fort
            a = np.frombuffer(lin, '<u2').astype(np.uint32) >> 8
            rgba = np.stack([a, a, a, np.full_like(a, 255)], 1).astype(np.uint8).tobytes()
        elif dec == 'bc2':                         # couleur du BC1, opacité sur 4 bits par point
            a = np.frombuffer(lin, np.uint8).reshape(-1, 16)
            c = a[:, 8:].reshape(-1, 4, 2)
            c0, c1 = c[:, 0].copy().view('<u2'), c[:, 1].copy().view('<u2')
            rgb = lambda v: np.stack([(v[:, 0] >> 11) * 255 // 31, (v[:, 0] >> 5 & 63) * 255 // 63, (v[:, 0] & 31) * 255 // 31], 1).astype(np.uint32)
            u, v = rgb(c0.astype(np.uint32)), rgb(c1.astype(np.uint32))
            pal = np.stack([u, v, (2 * u + v) // 3, (u + 2 * v) // 3], 1)
            idx = a[:, 12:].copy().view('<u4')[:, 0]
            al = a[:, :8].copy().view('<u8')[:, 0]
            blocs = np.zeros((len(a), 16, 4), np.uint8)
            for i in range(16):
                blocs[:, i, :3] = pal[np.arange(len(a)), idx >> (2 * i) & 3]
                blocs[:, i, 3] = (al >> np.uint64(4 * i) & np.uint64(15)).astype(np.uint8) * 17
            rgba = blocs.reshape(hb, lb, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(hb * 4, lb * 4, 4)[:h, :w].tobytes()
        elif dec == 'rg8':
            a = np.frombuffer(lin, np.uint8).reshape(-1, 2)
            z = np.zeros(len(a), np.uint8)
            rgba = np.stack([a[:, 0], a[:, 1], z, z + 255], 1).tobytes()
        elif dec == 'r5g6b5':
            a = np.frombuffer(lin, '<u2').astype(np.uint32)
            rgba = np.stack([(a & 31) * 255 // 31, (a >> 5 & 63) * 255 // 63, (a >> 11) * 255 // 31,   # rouge dans les bits bas (rocher, arc-en-ciel et eclats du Teracristal)
                            
                             np.full_like(a, 255)], 1).astype(np.uint8).tobytes()
        else:
            bgra = getattr(t2d, 'decode_' + dec)(lin, lb * 4, hb * 4)
            a = np.frombuffer(bgra, np.uint8).reshape(hb * 4, lb * 4, 4)[:h, :w]
            rgba = a[:, :, [2, 1, 0, 3]].copy().tobytes()
            if dec == 'bc5':  # cartes normales : on recalcule Z
                a = np.frombuffer(rgba, np.uint8).reshape(h, w, 4).copy()
                nx = a[..., 0] / 127.5 - 1; ny = a[..., 1] / 127.5 - 1
                a[..., 2] = (np.sqrt(np.clip(1 - nx * nx - ny * ny, 0, 1)) * 127.5 + 127.5).astype(np.uint8)
                a[..., 3] = 255
                rgba = a.tobytes()
        out.append((nom, w, h, rgba, fmt))
    return out


def lire_sonde(b):
    """Image de reflets d'une matière (LocalSpecularProbe : 6 faces 128 x 128, RGBA 16 bits flottants), ou None.
    Rendue en une bande RGB de 6 faces, valeur = 2048 x (octet / 255)^8 (les lumières dépassent largement 1)."""
    from PIL import Image
    b = bytes(b)
    p = struct.unpack_from('<Q', b, struct.unpack_from('<Q', b, 0x28)[0])[0]
    fmt, _acc, w, h, _d, arr = struct.unpack_from('<6I', b, p + 0x1c)
    if fmt >> 8 != 0x15 or (w, h, arr) != (128, 128, 6):
        return None
    m0 = struct.unpack_from('<q', b, struct.unpack_from('<q', b, p + 0x70)[0])[0]
    f = [np.frombuffer(_dedans(b[m0 + i * 131072:m0 + (i + 1) * 131072], 128, 128, 8, 16), '<f2').reshape(128, 128, 4)[..., :3] for i in range(6)]
    v = np.clip(np.concatenate(f, 1).astype(np.float32) / 2048.0, 0, 1) ** 0.125
    return Image.fromarray((v * 255 + 0.5).astype(np.uint8))
