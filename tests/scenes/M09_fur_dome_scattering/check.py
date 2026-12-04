# hython check: fur scattered from strand to strand under a dome. The mean colour of the frame
# (strands cover all of it) is within 3 % of the analytic reference of tools/fur_dome_reference.py (an independent Monte Carlo
# of the same fibres with Chiang's BSDF: 0.4502 0.2906 0.1218), per channel. The delegate renders 0.4514 0.2918 0.1225. A
# renderer that drops or absorbs the light passing between strands falls short. The scene's render var is multi-sampled and
# Karma's automatic ray bias is off, as fair comparisons of thin hair need: so set, Karma
# passes too (0.4499 0.2909 0.1221 in Karma 21, 0.4511 0.2915 0.1223 in Karma 22; with its defaults 0.31 to 0.36 in red).
import sys
import OpenImageIO as oiio

REF = (0.4502, 0.2906, 0.1218)
a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (64, 64), a.shape
mean = a[..., :3].reshape(-1, 3).mean(0)
for c in range(3):
    assert abs(mean[c] / REF[c] - 1) <= 0.03, f"mean colour {mean} against the reference {REF}"
assert abs(a[..., 3].mean() - 1) < 1e-3, f"the strands cover the frame: alpha {a[..., 3].mean()}"
print("M09_fur_dome_scattering OK", mean)
