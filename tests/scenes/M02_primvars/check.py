# hython check: primvars read by shaders. Under a dome of 1, pixel = value; every value below is
# analytic. Karma reads the same primvars on this scene, in the same places and order, but its
# UsdPreviewSurface does not give pixel = value (0.6 comes out as 0.77), so it is not compared.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)
def at(cx, dx):
    return img.getpixel(int(96 + (-5.25 + 1.5 * cx + dx) * 16), 32)[:3]
def near(got, want, name, tol=0.04):
    assert all(abs(g - w) < tol for g, w in zip(got, want)), f"{name}: got {got}, expected {want}"
near(at(0, 0), (0.6, 0.6, 0.6), "constant float")
near(at(1, -0.3), (1, 0, 0), "uniform left")
near(at(1, 0.3), (0, 0, 1), "uniform right")
near(at(2, -0.3), (0.25, 0, 0), "vertex left")
near(at(2, 0.3), (0.75, 0, 0), "vertex right")
near(at(3, -0.3), (0, 1, 0), "faceVarying left")
near(at(3, 0.3), (1, 1, 0), "faceVarying right")
near(at(4, -0.3), (0.25, 0, 0), "float2 left")
near(at(4, 0.3), (0.75, 0, 0), "float2 right")
near(at(5, 0), (0.2, 0.4, 0.8), "subdivided, geompropvalue")
near(at(6, -0.3), (0.75, 0, 0.25), "curve vertex left", 0.07)  # the pixel centre is off by 0.03 units
near(at(6, 0.3), (0.25, 0, 0.75), "curve vertex right", 0.07)
near(at(7, 0), (0.3, 0.3, 0.3), "point constant")
print("M02_primvars OK")
