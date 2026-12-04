# hython check: colour management. Decision: the delegate renders scene-referred linear Rec.709 and leaves OCIO
# (display/file transforms) to husk, which tags the EXR linear Rec.709 like Karma does ("Linear Rec.709 (sRGB)" in H21, "lin_rec709" in H22).
# Karma measured (Houdini 21): sRGB-read 8-bit grey 128 -> 0.2109 (decoded 128/255 = 0.2158), same with the default
# colour space, orange (0.8, 0.4, 0.1) under a dome of 1 -> (0.8206, 0.4103, 0.1026). Cycles gives the analytic
# 0.2159 / (0.8, 0.4, 0.1), within the usual 6 % of Karma. A "raw" texture is not decoded: analytic 128/255 = 0.502
# (Karma gave 0.466 there, which is not raw; the analytic value is used).
import sys
import OpenImageIO as oiio

path = sys.argv[1]
img = oiio.ImageBuf(path)
meta = {a.name: a.value for a in oiio.ImageInput.open(path).spec().extra_attribs}
assert meta.get("oiio:ColorSpace") in ("Linear Rec.709 (sRGB)", "lin_rec709"), meta.get("oiio:ColorSpace")  # H21 / H22 OCIO names


def px(x):
    return img.getpixel(int(32 + 4 * x), 8)[:3]


def near(got, want, tol, what):
    assert all(abs(g - w) <= max(tol * w, 0.01) for g, w in zip(got, want)), f"{what}: got {got}, want {want}"


near(px(-6), (0.2109,) * 3, 0.06, "sRGB texture")
near(px(2), (0.2109,) * 3, 0.06, "auto colour space texture")
near(px(-2), (0.502,) * 3, 0.01, "raw texture")
near(px(6), (0.8206, 0.4103, 0.1026), 0.06, "orange diffuse")
print("M08_colorspace OK")
