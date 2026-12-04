# hython check: Karma's rolling shutter (kma_physicallens: rollingshutter, tscale, rolling_rotation, toffset_ramp; cycles:camera:rolling_shutter*).
# The model is Karma's own source, $HFS/houdini/vex/include/lens.h: time = clamp(u * tscale + toffset, 0, 1), with u uniform over the
# shutter and toffset running from 0 to 1 along the image. A bar of width 1 sits at x = 3 t - 1.5 at the fraction t of the shutter
# (x = -1.5, 0, 1.5 at frames 1, 2, 3; shutter open from frame 1 to 3; 16 px per unit). The coverage of a pixel is therefore known.
# The lens's time maps (core patch 0033) are in the model too: toffset_map's luminance scales the offset, tscale_map (with
# showtscalemap) replaces tscale, and tscale scales the time without a rolling shutter as well (mode "none", offset 0).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import variant

W, H = 192, 96
RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")  # RENDERER=BRAY_HdKarma tests/run_test.sh ... measures Karma with the same expectation
TOLERANCE = 0.08 if RENDERER == "HdHouCyclesPlugin" else 1.0


def offset(mode, u, v, rotation=0.0, ramp=None):
    """karma_lens_rollingshutter of lens.h."""
    if mode == "none":
        return 0.0
    if mode == "bottom_first":
        return v
    if mode == "top_first":
        return 1 - v
    if mode == "left_first":
        return u
    if mode == "right_first":
        return 1 - u
    a = np.radians(rotation) + np.pi / 2
    d = np.array([np.cos(a), np.sin(a)])
    sample = (d[0] * (u - 0.5) + d[1] * (v - 0.5)) / (abs(d[0]) + abs(d[1])) + 0.5
    return np.interp(sample, ramp[0], ramp[1])


def map_u(u):
    """The luminance of the horizontal ramp maps below (0 to 1 over 64 texels) where the lens reads it: bilinear between texels."""
    return float(np.clip((u * 64 - 0.5) / 63, 0, 1))


def expected(mode, scale, rotation=0.0, ramp=None, toffset_map=False, tscale_map=False):
    n = 256
    tau = (np.arange(n) + 0.5) / n
    out = np.zeros((H, W))
    for row in range(20, 77):  # the bar is 4 units (64 px) tall around the centre
        v = 1 - (row + 0.5) / H
        for px in range(W):
            u = (px + 0.5) / W
            x = (px + 0.5 - W / 2) / 16
            o = offset(mode, u, v, rotation, ramp) * (map_u(u) if toffset_map else 1.0)
            t = np.clip(tau * (map_u(u) if tscale_map else scale) + o, 0, 1)
            out[row, px] = np.mean(np.abs(3 * t - 1.5 - x) < 0.5)
    return out


def check(tag, got, want, tolerance):
    alpha = got.get_pixels(oiio.FLOAT)[..., 3]
    if RENDERER != "HdHouCyclesPlugin":  # Karma's alpha is a hit mask, not a coverage: compare where the bar starts and ends
        diffs = []
        for r in range(22, 75, 4):
            a, w = np.where(alpha[r] > 0.02)[0], np.where(want[r] > 0.02)[0]
            if len(a) and len(w):
                diffs += [abs(int(a[0]) - int(w[0])), abs(int(a[-1]) - int(w[-1]))]
        print(f"{tag}: edge against the model, median {np.median(diffs):.1f} px, largest {max(diffs)} px")
        return
    # one pixel of slack sideways: an edge is antialiased by the pixel filter and the expectation is not
    lo = np.minimum(want, np.minimum(np.roll(want, 1, 1), np.roll(want, -1, 1)))
    hi = np.maximum(want, np.maximum(np.roll(want, 1, 1), np.roll(want, -1, 1)))
    rows = range(20, 77)
    worst = max(float(np.max(lo[r] - alpha[r])) for r in rows)
    worst = max(worst, max(float(np.max(alpha[r] - hi[r])) for r in rows))
    print(f"{tag}: largest deviation {worst:.3f}")
    assert worst <= tolerance, (tag, worst)
    # The expectation must tell these images apart, or the check proves nothing
    other = expected("right_first" if tag.startswith("top") else "top_first", 0.25)
    assert np.max(np.abs(alpha[20:77] - other[20:77])) > 0.5 or "custom" in tag, tag


def lens(mode, scale, extra=""):
    return f'''
over "World"
{{
    over "lens"
    {{
        over "shader"
        {{
            string inputs:rollingshutter = "{mode}"
            float inputs:tscale = {scale}
            {extra}
        }}
    }}
}}
'''


# The scene itself: top first, tscale 0.25
check("top_first 0.25", oiio.ImageBuf(sys.argv[1]), expected("top_first", 0.25), TOLERANCE)

for mode in ("top_first", "bottom_first", "left_first", "right_first"):
    for scale in (0.25, 1.0):
        img, _, _ = variant.render(HERE, "", f"{mode}_{scale}", prims=lens(mode, scale), frame=2, renderer=RENDERER)
        check(f"{mode} {scale}", img, expected(mode, scale), TOLERANCE)

# A ramp along a rotated direction: as with the modes, but through Karma's "custom"
ramp = ([0.0, 0.5, 1.0], [0.0, 0.1, 1.0])
extra = f"float inputs:rolling_rotation = 30\nfloat[] inputs:toffset_ramp_the_key_positions = {list(ramp[0])}\nfloat[] inputs:toffset_ramp_the_key_values = {list(ramp[1])}"
img, _, _ = variant.render(HERE, "", "custom", prims=lens("custom", 0.25, extra), frame=2, renderer=RENDERER)
check("custom", img, expected("custom", 0.25, 30.0, ramp), TOLERANCE)

# The lens's time maps: a ramp from 0 at the left to 1 at the right scales the offset (toffset_map) or is the time scale
# (tscale_map, shown); and tscale 0.5 without a rolling shutter keeps the first half of the shutter
ramp_map = os.path.join(HERE, "..", "..", "out", os.path.basename(HERE), "variants", "ramp_u.exr")
os.makedirs(os.path.dirname(ramp_map), exist_ok=True)
oiio.ImageBuf(np.tile(np.linspace(0, 1, 64, dtype=np.float32)[None, :, None], (8, 1, 3))).write(ramp_map)
img, _, _ = variant.render(HERE, "", "toffset_map", prims=lens("top_first", 0.25, f'string inputs:toffset_map = "{ramp_map}"'),
                           frame=2, renderer=RENDERER)
check("toffset_map", img, expected("top_first", 0.25, toffset_map=True), TOLERANCE)
img, _, _ = variant.render(HERE, "", "tscale_map", prims=lens("top_first", 0.25, f'string inputs:tscale_map = "{ramp_map}"\nint inputs:showtscalemap = 1'),
                           frame=2, renderer=RENDERER)
check("tscale_map", img, expected("top_first", 0.25, tscale_map=True), TOLERANCE)
img, _, _ = variant.render(HERE, "", "none_0.5", prims=lens("none", 0.5), frame=2, renderer=RENDERER)
check("none 0.5", img, expected("none", 0.5), TOLERANCE)

if RENDERER != "HdHouCyclesPlugin":
    sys.exit(0)

# The lens's shutter curve: all the light at the end of the shutter. Without a rolling shutter a ramp from 0 to 1 gives time the density 2 t.
extra = "int inputs:scurve_enabled = 1\nfloat[] inputs:shutter_curve_the_key_positions = [0, 1]\nfloat[] inputs:shutter_curve_the_key_values = [0, 1]"
img, _, _ = variant.render(HERE, "", "curve", prims=lens("none", 1.0, extra), frame=2)
alpha = img.get_pixels(oiio.FLOAT)[..., 3]
n = 512
times = np.sqrt((np.arange(n) + 0.5) / n)  # inverse of the CDF t^2
for px in range(4, W, 8):
    x = (px + 0.5 - W / 2) / 16
    want = np.mean(np.abs(3 * times - 1.5 - x) < 0.5)
    assert abs(alpha[48, px] - want) < 0.08, (px, alpha[48, px], want)
print("shutter curve OK")

# The same through the settings, which beat the lens
img, _, _ = variant.render(
    HERE, 'string cycles:camera:rolling_shutter = "left_first"\ndouble cycles:camera:rolling_shutter_scale = 0.5', "settings", frame=2)
check("settings", img, expected("left_first", 0.5), 0.08)
print("M06_rolling_shutter_karma OK")
