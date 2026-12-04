# hython check: uniform primvars of round curves are kept per curve, not per key. The left half of the strands emits c0 red, the
# right half green (a uniform primvar read by a UsdPrimvarReader_float3), and the device's peak memory (husk writes the delegate's
# render statistics into the EXR header) stays under LIMIT_MB. Cycles uploads only the attributes a shader reads, so on the device
# it is c0 alone: expanded to the 898 000 keys (2000 pinned B-splines of 7 segments, 64 keys each) it took 16 bytes a key and the
# peak was 126.5 MB on Houdini 22; per curve it is 112.2 MB. husk renders with Cycles' static BVH (Embree), which holds
# about 46 MB more of this scene: 158.6 MB per curve, about 173 MB expanded (HD_HOU_CYCLES_BVH=dynamic gives the figures above). The other seven primvars no longer cost 128 bytes a key on the host.
import sys
import OpenImageIO as oiio

LIMIT_MB = 166

path = sys.argv[1]
img = oiio.ImageBuf(path)
assert (img.spec().width, img.spec().height) == (192, 64)


def region(x0, x1):
    """Mean of the covered pixels (alpha > 0.5) in a column range across the strands"""
    total, n = [0.0, 0.0, 0.0], 0
    for y in range(8, 56):
        for x in range(x0, x1):
            p = img.getpixel(x, y)
            if p[3] > 0.5:
                total = [t + v / p[3] for t, v in zip(total, p[:3])]
                n += 1
    assert n > 200, f"columns {x0}-{x1}: only {n} covered pixels"
    return [t / n for t in total]


left, right = region(20, 80), region(112, 172)
assert left[0] > 0.8 and left[1] < 0.05 and left[2] < 0.05, f"left half should emit red: {left}"
assert right[1] > 0.8 and right[0] < 0.05 and right[2] < 0.05, f"right half should emit green: {right}"
meta = {a.name: a.value for a in oiio.ImageInput.open(path).spec().extra_attribs}
peak = meta["peakMemory"] / 1e6
print(f"left {left}, right {right}, peak {peak:.1f} MB")
if LIMIT_MB is not None:
    assert peak < LIMIT_MB, f"device peak memory {peak:.1f} MB, more than {LIMIT_MB} MB: uniform primvars expanded per key?"
print("M09_hair_uniform_primvars OK")
