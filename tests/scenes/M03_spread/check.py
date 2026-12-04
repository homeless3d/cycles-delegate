# hython check: a 1 x 1 rect light, intensity 10, Karma spread 0.5 (inputs:karma:light:spread, Cycles name
# inputs:cycles:light:spread): a Gaussian lobe around its axis that keeps (about 85 % of) the power. Ring means measured with
# Karma 22. The lobe width follows Karma's at 0.3 .. 0.8 only approximately (see spreadSigma in light.cpp): 30 % on the
# rings, which fall off steeply.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [1.017, 0.6386, 0.2259, 0.0655, 0.0134]
for i, want in enumerate(KARMA):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.3 * want + 0.005, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
print("M03_spread OK")
