# hython check: the gloss of Karma's default surface against Karma 22 (karma.json, recorded with
# RENDERER=BRAY_HdKarma tests/run_test.sh M03_default_surface_phong /opt/hfs22.0). Quads turned 0 to 66 degrees, displayColor 0 (all gloss) and none
# (0.4 of diffuse and the gloss), under a dome of 0.25 and distant lights from 40 and 120 degrees: the mean of the centre of each quad. The gloss is
# a Phong lobe (exponent 5, no cosine of the light, albedo 1/30) in the delegate; the multiple-scattering GGX it replaced (roughness 0.555, colour
# 0.037) is off by 0.0021 on average and 0.0083 at most in the black column here (0.0003 and 0.0016 with the Phong), outside the limits below. The black column is also compared with the lobe's formula.
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref

TILTS = list(range(0, 67, 6))
CELL, PX = 40, 16
ref = karmaref.Reference(HERE, block=1, mean=0.001, largest=0.003)
img = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
assert img.shape[:2] == (CELL * len(TILTS), 128), img.shape


def centre(column, i):
    cx, cy = 64 + column * 48, CELL * i + CELL // 2
    return img[cy - 5:cy + 5, cx - 5:cx + 5, :3].reshape(-1, 3).mean(0)


black = np.array([centre(-1, i) for i in range(len(TILTS))])
none = np.array([centre(1, i) for i in range(len(TILTS))])
ref.check("black", black[None])
# Karma's own noise on the lit white quads is about 0.003 (dome and sun samples), so this column only guards the diffuse part and the sum
ref.check("none", none[None], mean=0.004, largest=0.009)
def dome_albedo(t):
    """Albedo of the lobe (exponent 5, normalised to 1) of a quad turned t degrees, seen head on, over the hemisphere above it."""
    N = np.array([math.sin(math.radians(t)), 0, math.cos(math.radians(t))])
    R = 2 * N[2] * N - np.array([0, 0, 1.0])
    th = (np.arange(600) + 0.5) / 600 * math.pi / 2
    ph = (np.arange(480) + 0.5) / 480 * 2 * math.pi
    T = np.cross(N, [0, 1, 0]); T /= np.linalg.norm(T)
    B = np.cross(N, T)
    s, c = np.sin(th)[:, None], np.cos(th)[:, None]
    wo = (s * np.cos(ph))[..., None] * T + (s * np.sin(ph))[..., None] * B + c[..., None] * N
    cos = wo @ R
    return float((np.where(cos > 0, cos, 0) ** 5 * 6 / (2 * math.pi) * s).sum() * (math.pi / 2 / 600) * (2 * math.pi / 480))


if not ref.recording:
    # the black column is all gloss: albedo 1/30 under the dome of 0.25, and for each sun (irradiance E = 0.3354: 0.6708 measured with Karma for
    # 10 000 and the default angle of a light) the lobe 6 / 2 pi cos^5 of the angle between the mirror direction and the light, without its cosine
    E = 0.3354
    for i, t in enumerate(TILTS):
        N = np.array([math.sin(math.radians(t)), 0, math.cos(math.radians(t))])
        R = 2 * N[2] * N - np.array([0, 0, 1.0])
        want = 0.25 * dome_albedo(t) / 30
        for a in (40, 120):
            L = np.array([math.sin(math.radians(a)), 0, math.cos(math.radians(a))])
            if N @ L > 0 and R @ L > 0:
                want += E * 6 / (2 * math.pi) * (R @ L) ** 5 / 30
        assert abs(black[i, 0] - want) < 0.0015, (t, black[i], want)
ref.finish()
print("M03_default_surface_phong OK")
