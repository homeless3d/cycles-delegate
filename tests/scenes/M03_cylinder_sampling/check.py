# hython check: a cylinder light of intensity 0.8 at 8 samples is sampled as a light. Its rings on the plane are those of
# M03_cylinder (measured with Karma at intensity 5) times 0.16, and no pixel of the lit area is black: left to chance hits
# (before), 85 % of them were.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [0.0832, 0.075, 0.0623, 0.0635, 0.0492, 0.0448, 0.0342, 0.0303]
for i, at5 in enumerate(KARMA, 3):
    want = 0.16 * at5
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.3 * want + 0.0002, f"ring {i}: got {got:.5f}, Karma {want:.5f}"
black = float((a[(r >= 3) & (r < 11)] <= 0.0).mean())
assert black < 0.02, f"{black:.0%} of the lit pixels are black: the tube is not sampled as a light"
print("M03_cylinder_sampling OK")
