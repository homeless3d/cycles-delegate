# hython check: camera-facing ribbons keep their vertex normals and vertex colours per vertex. The left half of the strands is red,
# the right half green (a vertex displayColor), and the device's peak memory (husk writes the delegate's render statistics into the
# EXR header) stays under LIMIT_MB. With the normals limited against the ribbon's faces, every triangle corner was unwelded and the
# colours stored per corner: 199.7 MB on Houdini 22, 113.8 MB welded; see the internal QA notes.
import sys
import OpenImageIO as oiio

LIMIT_MB = 150

path = sys.argv[1]
img = oiio.ImageBuf(path)
assert (img.spec().width, img.spec().height) == (192, 64)


def region(x0, x1):
    """Mean colour of the covered pixels (alpha > 0.5) in a column range, normalised by its brightest channel"""
    total, n = [0.0, 0.0, 0.0], 0
    for y in range(8, 56):
        for x in range(x0, x1):
            p = img.getpixel(x, y)
            if p[3] > 0.5:
                total = [t + v / p[3] for t, v in zip(total, p[:3])]
                n += 1
    assert n > 200, f"columns {x0}-{x1}: only {n} covered pixels"
    mean = [t / n for t in total]
    return [v / max(max(mean), 1e-6) for v in mean]


left, right = region(20, 80), region(112, 172)
assert left[1] < 0.1 and left[2] < 0.1, f"left half should be red: {left}"
assert right[0] < 0.1 and right[2] < 0.1, f"right half should be green: {right}"
meta = {a.name: a.value for a in oiio.ImageInput.open(path).spec().extra_attribs}
peak = meta["peakMemory"] / 1e6
print(f"left {left}, right {right}, peak {peak:.1f} MB")
if LIMIT_MB is not None:
    assert peak < LIMIT_MB, f"device peak memory {peak:.1f} MB, more than {LIMIT_MB} MB: ribbon unwelded or colours per corner?"
print("M09_hair_ribbon_memory OK")
