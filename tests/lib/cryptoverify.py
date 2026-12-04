"""Reads a Cryptomatte EXR as the Cryptomatte specification (1.2.0) describes and checks every pixel (hython).

Independent of the delegate: only OpenImageIO, numpy and the specification's own rules.
  - metadata `cryptomatte/<key>/{name,hash,conversion,manifest}` with key = first 7 hex digits of MurmurHash3_32(name)
  - ranked layers `<name>NN` with channels r, g, b, a = (id, coverage, id, coverage), 32-bit float
  - ids are MurmurHash3_32 of the names, turned into floats by uint32_to_float32
  - every id in the image is in the manifest and the manifest's hex equals the hash of its name
  - per pixel the coverages of the ranks add up to at most 1 (+ epsilon), are sorted from the largest, and
    their sum is the alpha of the beauty where the beauty has one
Returns the list of problems; empty means conforming. `where` says in which sub-image each attribute was found."""
import json
import struct

import numpy as np
import OpenImageIO as oiio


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
    return h ^ (h >> 16)


def id_to_float(h):
    exponent = (h >> 23) & 255
    if exponent in (0, 255):
        h ^= 1 << 23
    return struct.unpack("<f", struct.pack("<I", h))[0]


def read(path):
    """({sub-image name: (spec, float array h x w x c)}, [sub-image specs in file order])"""
    inp = oiio.ImageInput.open(path)
    out, index = {}, 0
    while inp.seek_subimage(index, 0):
        spec = inp.spec()
        out[spec.get_string_attribute("name", "") or f"subimage{index}"] = (
            spec, np.array(inp.read_image(oiio.FLOAT)).reshape(spec.height, spec.width, spec.nchannels))
        index += 1
    inp.close()
    return out


def verify(path, expect_names=None):
    parts = read(path)
    problems, info = [], {}
    meta = {}  # key -> {attribute: (value, sub-image)}
    for part, (spec, _) in parts.items():
        for attr in spec.extra_attribs:
            if attr.name.startswith("cryptomatte/"):
                _, key, field = attr.name.split("/", 2)
                meta.setdefault(key, {})[field] = (str(attr.value), part)
    info["where"] = sorted({v[1] for fields in meta.values() for v in fields.values()})
    manifests = {}
    for key, fields in meta.items():
        missing = {"name", "hash", "conversion", "manifest"} - set(fields)
        if missing:
            problems.append(f"{key}: missing {sorted(missing)}")
            continue
        name = fields["name"][0]
        if fields["hash"][0] != "MurmurHash3_32":
            problems.append(f"{name}: hash {fields['hash'][0]}")
        if fields["conversion"][0] != "uint32_to_float32":
            problems.append(f"{name}: conversion {fields['conversion'][0]}")
        if key != ("%08x" % murmur3(name.encode()))[:7]:
            problems.append(f"{name}: key {key} is not the first 7 digits of the hash of the name")
        manifests[name] = json.loads(fields["manifest"][0])
        for obj, hexhash in manifests[name].items():
            if "%08x" % murmur3(obj.encode()) != hexhash:
                problems.append(f"{name}: manifest hash of {obj} is {hexhash}")
    info["manifests"] = {n: len(m) for n, m in manifests.items()}

    beauty = next((a for p, (s, a) in parts.items() if s.nchannels == 4 and p == "C"), None)
    for name, manifest in manifests.items():
        layer_names = sorted(p for p in parts if p.startswith(name) and p[len(name):].isdigit())
        if not layer_names:
            problems.append(f"{name}: no ranked layers")
            continue
        known = {np.float32(id_to_float(int(h, 16))).tobytes() for h in manifest.values()}
        total = None
        slots = []
        for layer in layer_names:
            spec, pixels = parts[layer]
            if str(spec.format) != "float":
                problems.append(f"{layer}: {spec.format} instead of 32-bit float")
            if [c.split(".")[-1] for c in spec.channelnames] != ["r", "g", "b", "a"]:
                problems.append(f"{layer}: channels {list(spec.channelnames)} are not r, g, b, a")
            slots += [(pixels[..., 0], pixels[..., 1]), (pixels[..., 2], pixels[..., 3])]
        ids = np.stack([s[0] for s in slots], -1)
        cov = np.stack([s[1] for s in slots], -1)
        total = cov.sum(-1)
        if total.max() > 1.0 + 1e-3:
            problems.append(f"{name}: coverage adds up to {total.max()}")
        if np.any(np.diff(cov, axis=-1) > 1e-6):
            problems.append(f"{name}: the ranks are not sorted from the largest coverage")
        for value in np.unique(ids[cov > 0]):
            if np.float32(value).tobytes() not in known:
                problems.append(f"{name}: id {float(value)!r} is not in the manifest")
                break
        # an asset layer only covers what has an asset name (Karma: no entry otherwise), so its sum may be below the alpha
        if beauty is not None:
            alpha_error = np.abs(total - beauty[..., 3]).max() if name != "CryptoAsset" else max((total - beauty[..., 3]).max(), 0.0)
            if alpha_error > 0.05:
                problems.append(f"{name}: coverage sum differs from the beauty's alpha by {alpha_error:.3f}")
            info[name + " alpha error"] = float(alpha_error)
    return problems, info


if __name__ == "__main__":
    import sys
    bad, info = verify(sys.argv[1])
    print(json.dumps(info))
    for line in bad:
        print("PROBLEM", line)
    sys.exit(1 if bad else 0)
