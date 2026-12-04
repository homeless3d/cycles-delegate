"""Shared by the motion blur scenes made of rows of unit emissive prims (hython): M06_motionblur_karma_velocity,
M06_motionblur_blur_scale, M06_motionblur_nurbs, M06_motionblur_instance_karma, M06_motionblur_sample_times.

The scenes are 400x200, orthographic at 20 px per unit, centred on the origin, one prim per row at y = 4, 2, 0, -2, -4. With
`karma:global:samplesperpixel` set, Karma's alpha is the coverage averaged over the shutter (with its default 9 primary samples
it is too coarse to compare), so each row's alpha profile (the mean of the 12 pixel rows around the prim's centre, in blocks of
4 columns) is compared with the one recorded from Karma 22 (karma.json, see karmaref.py).
"""
import numpy as np
import OpenImageIO as oiio

import karmaref

ROWS = (4, 2, 0, -2, -4)


def profiles(img):
    """{y: alpha profile (400 values)} of an ImageBuf."""
    pixels = img.get_pixels(oiio.FLOAT)
    out = {}
    for y in ROWS:
        centre = int(100 - 20 * y)
        out[y] = pixels[centre - 6:centre + 6, :, 3].mean(axis=0)
    return out


def extent(profile, threshold=0.02):
    """First and last column whose coverage is above `threshold` (None when empty)."""
    xs = np.nonzero(profile > threshold)[0]
    return (int(xs[0]), int(xs[-1])) if len(xs) else None


def check_karma(scene_dir, img, names, mean=0.006, largest=0.05):
    """Each row against Karma 22: `names` {y: tag}. Records karma.json when RENDERER is not the Cycles delegate."""
    ref = karmaref.Reference(scene_dir, block=4, mean=mean, largest=largest)
    for y, profile in profiles(img).items():
        if y in names:
            ref.check(names[y], profile.reshape(1, -1, 1).repeat(4, axis=0))
    ref.finish()
    return ref.recording
