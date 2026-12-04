# hython check: a sphere light whose Contributions is 'diffuse' lights the diffuse plane (ring means measured with Karma 22).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [0.7583, 0.7374, 0.6595, 0.5986, 0.5023, 0.4386, 0.3542, 0.2965, 0.2497, 0.2043, 0.1758, 0.1456]
for i, want in enumerate(KARMA):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.06 * want + 0.003, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
print("M03_contribs_on OK")
