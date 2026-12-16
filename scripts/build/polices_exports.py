"""Polices des exports PDF (1.12) : conversion WOFF 1.0 -> TrueType, bibliothèque standard seule (zlib, struct).

Source : web/frontend/node_modules/@fontsource/inter/files/inter-{latin,latin-ext}-{400,600,700}-normal.woff
(Inter, SIL Open Font License 1.1, déjà dépendance du client). Les WOFF de Fontsource sont à contours TrueType (glyf),
que reportlab sait intégrer ; les OTF (contours CFF) ne le sont pas. Résultat dans web/backend/app/data/fonts/.
    python scripts/build/polices_exports.py ENTREE.woff SORTIE.ttf
"""
import struct, sys, zlib
def woff_to_sfnt(data: bytes) -> bytes:
    sig, flavor, length, numTables = struct.unpack(">4sIIH", data[:14])
    assert sig == b"wOFF", sig
    entries = []
    for i in range(numTables):
        tag, off, clen, olen, csum = struct.unpack(">4sIIII", data[44 + 20 * i: 64 + 20 * i])
        raw = data[off:off + clen]
        entries.append((tag, csum, zlib.decompress(raw) if clen < olen else raw))
    entries.sort(key=lambda e: e[0])
    es = 1
    while es * 2 <= numTables: es *= 2
    sr = es * 16; sel = es.bit_length() - 1
    head = struct.pack(">IHHHH", flavor, numTables, sr, sel, numTables * 16 - sr)
    off = 12 + 16 * numTables; dirs = b""; body = b""
    for tag, csum, t in entries:
        dirs += struct.pack(">4sIII", tag, csum, off + len(body), len(t))
        body += t + b"\0" * ((4 - len(t) % 4) % 4)
    return head + dirs + body
if __name__ == "__main__":
    d = open(sys.argv[1], "rb").read(); print(hex(struct.unpack(">I", d[4:8])[0]))
    open(sys.argv[2], "wb").write(woff_to_sfnt(d))
