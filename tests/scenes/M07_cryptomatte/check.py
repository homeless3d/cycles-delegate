# hython check: Cryptomatte. Three quads: /World/objA (x -4..-0.875, in front), /World/objB (x -1.125..2) and /World/objC
# (x 2..4); A and B use material "one", C uses "two"; 4 px per unit, so pixel 12 is half A and half B.
# Measured with Karma on this scene: the manifest hashes below, ids 913642829232734208 (A, as float bits) and
# -1233945.875 (material one) in layer 00, and a preview R = hash / 2^32 (G, B from the hash shifted by 8, 16 bits).
# husk only writes the layers for Karma's own delegate, so scene.usda asks for them as raw sources
# (`cryptomatte:object`, `cryptomatte:material`, name ending in the layer number) next to Karma's preview vars
# (primvars `__name`, `__materialname`). The manifest goes out as render statistics, which husk writes as EXR header attributes
# named `cryptomatte/<key>/manifest` and so on, the same keys and values as Karma's.
import json
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import header, read_layers


def murmur3(data, seed=0):
    c1, c2, mask = 0xCC9E2D51, 0x1B873593, 0xFFFFFFFF
    h, n = seed, len(data) // 4 * 4
    for (k,) in struct.iter_unpack("<I", data[:n]):
        k = (k * c1) & mask
        k = ((k << 15) | (k >> 17)) & mask
        h ^= (k * c2) & mask
        h = ((h << 13) | (h >> 19)) & mask
        h = (h * 5 + 0xE6546B64) & mask
    k = 0
    for i, byte in enumerate(data[n:]):
        k |= byte << (8 * i)
    if data[n:]:
        k = (k * c1) & mask
        k = ((k << 15) | (k >> 17)) & mask
        h ^= (k * c2) & mask
    h ^= len(data)
    h ^= h >> 16
    h = (h * 0x85EBCA6B) & mask
    h ^= h >> 13
    h = (h * 0xC2B2AE35) & mask
    h ^= h >> 16
    return h


def to_float(h):  # the Cryptomatte spec's uint32_to_float32
    exponent = (h >> 23) & 255
    if exponent in (0, 255):
        h ^= 1 << 23
    return struct.unpack("<f", struct.pack("<I", h))[0]


# Assets (Karma 21, probe with the same scene): `primvars:__assetname = "Hero"` on A and B gives the manifest {"Hero": "..."}; C has no
# asset, so no entry, id 0 and coverage 0 (the key of the layer is f42029d).
karma = {"/World/objA": "5d4ade95", "/World/objB": "4a78acf4", "/World/objC": "3e35648a",
         "/World/Materials/one": "c996a0cf", "/World/Materials/two": "2f182900"}
for name, hexhash in karma.items():
    assert "%08x" % murmur3(name.encode()) == hexhash, f"murmur3({name})"

layers, _ = read_layers(sys.argv[1])
ids = {name: np.float32(to_float(murmur3(name.encode()))) for name in karma}
assert float(ids["/World/objA"]) == 913642829232734208.0 and float(ids["/World/Materials/one"]) == -1233945.875

def slots(prefix, x, y=16):
    """[(id, coverage), ...] of the pixel over the layers, empty slots dropped."""
    out = []
    for layer in range(3):
        p = layers[f"{prefix}{layer:02d}"][y, x]
        out += [(np.float32(p[0]), p[1]), (np.float32(p[2]), p[3])]
    return [(i, c) for i, c in out if c > 0]

def only(got, name, coverage=1.0, tol=0.02):
    assert len(got) == 1 and got[0][0] == ids[name] and abs(got[0][1] - coverage) < tol, f"{name}: {got}"

only(slots("CryptoObject", 4), "/World/objA")
only(slots("CryptoObject", 20), "/World/objB")
only(slots("CryptoObject", 28), "/World/objC")
edge = sorted(slots("CryptoObject", 12), key=lambda s: -s[1])
assert {float(i) for i, _ in edge} == {float(ids["/World/objA"]), float(ids["/World/objB"])}, edge
assert all(abs(c - 0.5) < 0.12 for _, c in edge), edge  # half and half, within the sampling noise
assert abs(sum(c for _, c in edge) - 1.0) < 0.02

# materials: A and B share "one", so the edge pixel has one id
only(slots("CryptoMaterial", 4), "/World/Materials/one")
only(slots("CryptoMaterial", 12), "/World/Materials/one")
only(slots("CryptoMaterial", 28), "/World/Materials/two")

# assets: A and B are one asset (their edge is a single id), C has none
hero = np.float32(to_float(murmur3(b"Hero")))
for x in (4, 12, 20):
    got = slots("CryptoAsset", x)
    assert len(got) == 1 and got[0][0] == hero and abs(got[0][1] - 1.0) < 0.02, f"Hero at {x}: {got}"
assert slots("CryptoAsset", 28) == [], slots("CryptoAsset", 28)

# preview: coverage-weighted colour of the ids, from the hash bytes
def preview(name):
    h = murmur3(name.encode())
    h = struct.unpack("<I", struct.pack("<f", ids[name]))[0]
    return np.array([((h << (8 * c)) & 0xFFFFFFFF) / 4294967295.0 for c in range(3)])

assert np.allclose(layers["CryptoObject"][16, 4], preview("/World/objA"), atol=0.002), layers["CryptoObject"][16, 4]
assert np.allclose(layers["CryptoObject"][16, 28], preview("/World/objC"), atol=0.002)
assert np.allclose(layers["CryptoMaterial"][16, 28], preview("/World/Materials/two"), atol=0.002)

# manifest in the header: the attributes Cryptomatte readers look for (Karma's keys 3ae39a5 and be359d6)
head = header(sys.argv[1])
for key, name, table in (("3ae39a5", "CryptoObject", None), ("be359d6", "CryptoMaterial", None)):
    assert head[f"cryptomatte/{key}/name"] == name
    assert head[f"cryptomatte/{key}/hash"] == "MurmurHash3_32" and head[f"cryptomatte/{key}/conversion"] == "uint32_to_float32"
objects = json.loads(head["cryptomatte/3ae39a5/manifest"])
materials = json.loads(head["cryptomatte/be359d6/manifest"])
for name, hexhash in karma.items():
    table = materials if "Materials" in name else objects
    assert table.get(name) == hexhash, f"manifest {name}: {table.get(name)} != {hexhash}"
assets = json.loads(head["cryptomatte/f42029d/manifest"])
assert head["cryptomatte/f42029d/name"] == "CryptoAsset" and assets == {"Hero": "%08x" % murmur3(b"Hero")}, assets
assert set(objects) == {"/World/objA", "/World/objB", "/World/objC"}, objects
assert set(materials) == {"/World/Materials/one", "/World/Materials/two"}, materials
# every pixel against the specification, read by tests/lib/cryptoverify.py (independent of the delegate); Blender 5.2's own
# Cryptomatte node extracts the same mattes (tests/run_blender_crypto.sh, not part of run_all.sh: it needs Blender)
from cryptoverify import verify
problems, info = verify(sys.argv[1])
assert not problems, problems
assert info["where"] == ["C"], info  # husk puts the header attributes on the first part (the beauty) only
print("M07_cryptomatte OK")
