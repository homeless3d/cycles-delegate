# hython check: treatAsPoint sphere light: size 0 and the intensity read as radiant intensity. Mean of
# each ring of pixels around the centre against Karma on this scene (256 spp; its single pixels are
# too noisy to compare, which is how an earlier version of this check ended up with a hand-edited value).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = (0.9692, 0.9173, 0.8443, 0.7389, 0.6464, 0.5503, 0.4558, 0.3724, 0.3173, 0.2683, 0.2198, 0.1823)
for i, want in enumerate(KARMA):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.05 * want, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
print("M03_treat_as_point OK")
