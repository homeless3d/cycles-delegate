"""Shared by the deformation blur checks of ribbons and curves (hython): M06_motionblur_ribbons, M06_motionblur_ribbon_shapes.

The scenes are orthographic at 16 px per unit, 320x96, centred on the origin; the shutter spans [0, 1] in `t`. A vertical strip
whose centre is `centre(t)` and half width `half(t)` covers the centre of pixel column `px` during the fraction of the shutter in
which |x - centre(t)| < half(t): the analytic alpha of that column. These scenes give Karma only its default 9 primary samples
(karma:global:samplesperpixel), too coarse for its alpha to be compared value by value, so Karma is compared by the columns it
sweeps only (blurrows.py compares whole profiles, with 256).
"""
import math
import os

import OpenImageIO as oiio

import gpu
import variant

STEPS = 2000


def x_of(px):
    return (px + 0.5 - 160) / 16


def coverage(px, centre, half):
    x = x_of(px)
    return sum(1 for i in range(STEPS) if abs(x - centre((i + 0.5) / STEPS)) < half((i + 0.5) / STEPS)) / STEPS


def check_profile(name, img, row, columns, centre, half, tolerance):
    """The alpha of `columns` on `row` against the analytic coverage; returns the largest deviation."""
    worst = 0.0
    for px in columns:
        got, want = img.getpixel(px, row)[3], coverage(px, centre, half)
        worst = max(worst, abs(got - want))
        assert abs(got - want) <= tolerance, f"{name}: alpha at x={x_of(px):.2f} row {row} is {got:.3f}, expected {want:.3f}"
    return worst


def turning_half(width, u0, u1):
    """Half the apparent width of an oriented ribbon whose normals go linearly from the camera (u = 0) to +x (u = 1), u from u0
    to u1 over the shutter: the ribbon's side follows the normalised normal."""
    def half(t):
        u = u0 + (u1 - u0) * t
        return 0.5 * width * (1 - u) / math.hypot(u, 1 - u)
    return half


def check_extents(name, img, karma, tolerance=2):
    """`karma`: {row: [(first, last) or None per column]}, the columns where Karma 22's alpha (256 path-traced samples) is above
    0.5, each column of the scene within x +/- 2. Cycles' columns with alpha above 0.02 must span the same within `tolerance` px."""
    for row, columns in karma.items():
        for c, want in enumerate(columns):
            lo, hi = max(0, 160 + (-8 + 4 * c - 2) * 16), 160 + (-8 + 4 * c + 2) * 16
            xs = [x for x in range(lo, hi) if img.getpixel(x, row)[3] > 0.02]
            if want is None:
                assert not xs, f"{name}: column {c} row {row} covers {xs[0]}..{xs[-1]}, Karma 22 nothing"
                continue
            assert xs and abs(xs[0] - want[0]) <= tolerance and abs(xs[-1] - want[1]) <= tolerance, \
                f"{name}: column {c} row {row} sweeps {xs[0] if xs else None}..{xs[-1] if xs else None}, Karma 22 {want[0]}..{want[1]}"


def check_gpu(name, scene_dir, cpu_exr, frame, rows=None):
    """The same image on every GPU backend (block means, as M08_gpu_parity); skipped without a GPU. `rows` (first, end) limits the
    comparison to those rows."""
    if os.environ.get("RENDERER", "HdHouCyclesPlugin") != "HdHouCyclesPlugin" or not gpu.available():
        print(f"{name}: GPU skipped")
        return
    crop = (lambda buf: oiio.ImageBufAlgo.cut(buf, oiio.ROI(0, buf.spec().width, rows[0], rows[1]))) if rows else (lambda buf: buf)
    cpu = crop(oiio.ImageBuf(cpu_exr))
    for device in gpu.backends():
        os.environ["CYCLES_DEVICE"] = device
        os.environ["CYCLES_GPUS"] = "first"
        img, meta, _ = variant.render(scene_dir, "", "gpu_" + device, frame=frame)
        assert device in meta["device"].lower() or "nvidia" in meta["device"].lower(), (device, meta["device"])
        diff = gpu.difference(cpu, crop(img))
        print(f"{name}: {device} on {meta['device']} differs from the CPU by {diff:.3f}")
        assert diff <= 0.1, f"{name}: {device} differs from the CPU by {diff:.3f}"
    os.environ.pop("CYCLES_DEVICE", None)
