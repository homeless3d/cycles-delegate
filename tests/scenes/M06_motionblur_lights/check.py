# hython check: lights that move over the shutter (see scene.usda). Karma 22 smears the lit spot of a light that slides, swings or
# tilts; the profile along each floor (the 16 pixel rows around its middle) is compared with Karma's: its shape (divided by its
# mean, in 4 column blocks smoothed over 3, within 0.07 on average and 15 % of the peak at most: the noise of the two renderers) and
# its level (the mean, within 10 %). Cycles lights have no motion of their own: core patch 0021. The same scene without motion
# blur (each light where it is at the frame) must fail the comparison, or it would prove nothing; except the tilting rect light,
# whose cosine lobe lights the floor almost the same at every angle (0.019 against 0.013: it shows the time is right, not more).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref
import variant

ROWS = {"sphere": 7.5, "rect": 2.5, "spot": -2.5, "tilt": -7.5}  # world y of the floor's middle; 10 pixels per unit


def profiles(img):
    pixels = img.get_pixels(oiio.FLOAT)
    out = {}
    for tag, y in ROWS.items():
        centre = int(100 - 10 * y)
        profile = pixels[centre - 8:centre + 8, :, :3].mean(axis=(0, 2))
        out[tag] = (profile, float(profile.mean()))
    return out


def smooth(blocks):
    return np.convolve(np.pad(blocks, 1, mode="edge"), np.ones(3) / 3, "valid")


def distance(profile, level, karma):
    """Mean and largest (as a share of the peak) difference of the smoothed shapes."""
    ours = smooth((profile / level).reshape(-1, 4).mean(axis=1))
    theirs = smooth(np.array(karma)[0, :, 0])
    diff = np.abs(ours - theirs)
    return float(diff.mean()), float(diff.max() / theirs.max())


img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
ref = karmaref.Reference(HERE, block=4)
measured = profiles(img)
if ref.recording:
    for tag, (profile, level) in measured.items():
        ref.check(tag, (profile / level).reshape(1, -1, 1).repeat(4, axis=0))
    ref.values["levels"] = {tag: level for tag, (_, level) in measured.items()}
    ref.finish()
    sys.exit(0)

for tag, (profile, level) in measured.items():
    mean, largest = distance(profile, level, ref.values[tag])
    expected = ref.values["levels"][tag]
    print(f"{tag}: shape {mean:.3f} on average, {largest:.3f} of the peak at most; level {level:.3f}, Karma {expected:.3f}")
    assert mean <= 0.07 and largest <= 0.15, tag
    assert abs(level / expected - 1) < 0.10, f"{tag}: level {level:.3f} against Karma's {expected:.3f}"

still, _, _ = variant.render(HERE, "bool disableMotionBlur = 1", "still", frame=2)
for tag, (profile, level) in profiles(still).items():
    if tag == "tilt":
        continue
    mean, largest = distance(profile, level, ref.values[tag])
    print(f"{tag} without motion blur: shape {mean:.3f}, {largest:.3f} of the peak")
    assert mean > 0.15 or largest > 0.3, f"{tag}: a still light matches Karma's moving one"
print("M06_motionblur_lights OK")
