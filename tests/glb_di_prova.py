"""Un glb di prova: un cubo color terracotta, scritto a mano, senza librerie.

Per i test del visore (MICRO la serie vista dall'iPad, 23 dic 2026) e per il
banco in Chrome: `python -m tests.glb_di_prova out.glb`.
"""

from __future__ import annotations

import json
import struct
import sys


def cube_glb() -> bytes:
    """Un glTF 2.0 binario valido: 24 vertici, 36 indici, un materiale."""
    faces = [  # normale, quattro vertici
        ((1, 0, 0), [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)]),
        ((-1, 0, 0), [(-1, -1, 1), (-1, 1, 1), (-1, 1, -1), (-1, -1, -1)]),
        ((0, 1, 0), [(-1, 1, -1), (-1, 1, 1), (1, 1, 1), (1, 1, -1)]),
        ((0, -1, 0), [(-1, -1, 1), (-1, -1, -1), (1, -1, -1), (1, -1, 1)]),
        ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
        ((0, 0, -1), [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)]),
    ]
    pos, nor, idx = [], [], []
    for n, quad in faces:
        base = len(pos)
        for v in quad:
            pos.append(tuple(c * 0.5 for c in v))
            nor.append(n)
        idx += [base, base + 1, base + 2, base, base + 2, base + 3]
    bpos = b"".join(struct.pack("<3f", *p) for p in pos)
    bnor = b"".join(struct.pack("<3f", *n) for n in nor)
    bidx = b"".join(struct.pack("<H", i) for i in idx)
    bidx += b"\0" * (-len(bidx) % 4)
    blob = bpos + bnor + bidx
    gltf = {
        "asset": {"version": "2.0", "generator": "stratifield tests"},
        "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "rotation": [0.2, 0.3, 0, 0.93]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1},
                                    "indices": 2, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0.72, 0.38, 0.22, 1],
                                                "metallicFactor": 0, "roughnessFactor": 0.8}}],
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(bpos), "target": 34962},
            {"buffer": 0, "byteOffset": len(bpos), "byteLength": len(bnor), "target": 34962},
            {"buffer": 0, "byteOffset": len(bpos) + len(bnor), "byteLength": 72, "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 24, "type": "VEC3",
             "min": [-0.5, -0.5, -0.5], "max": [0.5, 0.5, 0.5]},
            {"bufferView": 1, "componentType": 5126, "count": 24, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5123, "count": 36, "type": "SCALAR"},
        ],
    }
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    body = (struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


if __name__ == "__main__":
    with open(sys.argv[1], "wb") as out:
        out.write(cube_glb())
