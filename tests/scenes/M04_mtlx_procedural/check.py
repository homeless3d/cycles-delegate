# hython check: MaterialX checkerboard, ramps, noise and conditionals under dome 1. 16 px/unit.
# Checkerboard and the top-bottom ramp match Karma; Karma's left-right ramp is blurred, so ramps
# are checked against the analytic value. noise3d only has to stay within pivot +- amplitude and vary
# (its pattern is not MaterialX's Perlin noise).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (160, 64)

def at(cx, cy, dx, dy):
    return img.getpixel(int(80 + (cx + dx * 0.8) * 16), int(32 - (cy + dy * 0.8) * 16))[:3]

def near(px, want, name, tol=0.04):
    assert all(abs(g - w) <= tol for g, w in zip(px, want)), f"{name}: got {px}, expected {want}"

red, blue = (1, 0, 0), (0, 0, 1)
for (dx, dy), want in {(-.5, .5): red, (.5, .5): blue, (-.5, -.5): blue, (.5, -.5): red}.items():
    near(at(-4, 1, dx, dy), want, f"checker {dx},{dy}")

# sample points sit 0.4 units from the centre of a 1.8 wide quad: u, v = 0.5 +- 0.222
lo, hi = 0.5 - 0.4 * 0.9 / 1.8 * 1.0, 0.5 + 0.4 * 0.9 / 1.8 * 1.0
for dy in (-.5, .5):
    near(at(-2, 1, -.5, dy), (lo,) * 3, "ramplr left")
    near(at(-2, 1, .5, dy), (hi,) * 3, "ramplr right")
for dx in (-.5, .5):
    # MaterialX's v is 0 at the top: valuet (1) is at the top when v = 0, as in Karma
    near(at(0, 1, dx, -.5), (hi,) * 3, "ramptb bottom")
    near(at(0, 1, dx, .5), (lo,) * 3, "ramptb top")

values = [img.getpixel(int(80 + (2 + i / 8 * 1.6 - 0.8) * 16), int(32 - (1 + j / 8 * 1.6 - 0.8) * 16))[0]
          for i in range(1, 8) for j in range(1, 8)]
assert min(values) >= 0.2 - 0.02 and max(values) <= 0.8 + 0.02, f"noise range {min(values)}..{max(values)}"
assert max(values) - min(values) > 0.1, f"noise does not vary: {min(values)}..{max(values)}"

near(at(4, 1, 0, 0), (0.8,) * 3, "ifgreater")
near(at(-4, -1, 0, 0), (0.8,) * 3, "ifgreatereq")
near(at(-2, -1, 0, 0), (0.2,) * 3, "ifequal")
print("M04_mtlx_procedural OK")
