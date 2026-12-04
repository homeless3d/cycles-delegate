"""Renders the material images of the Cycles native node help pages (docs/help/images/cycles/*.jpg).

Run it through hython (OpenImageIO and numpy), from the Houdini install to render with, e.g.

    cd /opt/hfs22.0 && source houdini_setup && cd - && hython tools/make_cycles_help_images.py [--hfs /opt/hfs22.0]
        [--install install/hfs22] [--only key ...] [--samples 96] [--keep-exr]

Every image is the same scene (tools/cycles_help_scene.py): Houdini's shaderball asset (`$HH/usd/assets/shaderball/shaderball.usd`,
`$HH` = `$HFS/houdini`) with the material of tools/cycles_help_spec.py bound to its `PreviewSurface` mesh, the same dome plus one
distant light and the same camera. The render is 3x larger than the picture and is box filtered down after the transparent
background is replaced by a grey one (premultiplied RGBA over grey, then the sRGB curve), as docs/comparison/build.py does.
husk runs with `nice -n 19`; Houdini 22 sometimes segfaults at start (docs/h22_issues.md), so a render is retried.
"""
import argparse
import glob
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402
import OpenImageIO as oiio  # noqa: E402

import cycles_help_scene as cs  # noqa: E402
import cycles_help_spec as spec  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BACKGROUND = 0.13  # linear grey behind the ball (sRGB 0.40)
JPEG_QUALITY = 90


def srgb(x):
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def convert(exr, jpg, size):
    """Premultiplied RGBA EXR (3x larger than `size`) over the grey, box filter down, sRGB, JPEG."""
    px = oiio.ImageBuf(exr).get_pixels(oiio.FLOAT)
    ss = px.shape[0] // size
    rgb = np.clip(px[..., :3] + (1.0 - px[..., 3:4]) * BACKGROUND, 0.0, 1.0)
    rgb = rgb.reshape(size, ss, size, ss, 3).mean(axis=(1, 3))
    out = (srgb(rgb) * 255.0 + 0.5).astype(np.uint8)
    spec_ = oiio.ImageSpec(size, size, 3, oiio.UINT8)
    spec_.attribute("CompressionQuality", JPEG_QUALITY)
    buf = oiio.ImageBuf(spec_)
    buf.set_pixels(oiio.ROI(), out)
    os.makedirs(os.path.dirname(jpg), exist_ok=True)
    if not buf.write(jpg):
        raise RuntimeError(buf.geterror())


def husk_cmd(hfs, install, usda, exr):
    """A clean shell (the environment of the hython that runs this script makes husk crash) that sources houdini_setup as
    tests/run_test.sh does."""
    ocio = sorted(glob.glob(os.path.join(hfs, "packages", "ocio", "houdini-config-*.ocio")))[0]
    return ["env", "-i", "HOME=" + os.environ["HOME"], "PATH=/usr/local/bin:/usr/bin:/bin", "LC_ALL=C", "bash", "-c",
            f'cd "{hfs}"; source ./houdini_setup >/dev/null; export LD_LIBRARY_PATH="{hfs}/dsolib" HOUDINI_PACKAGE_SKIP=1 OCIO="{ocio}" '
            f'HOUDINI_PATH="{install}/houdini;&"; exec nice -n 19 husk -f 1 --renderer HdHouCyclesPlugin -o "{exr}" "{usda}"']


def render(hfs, install, usda, exr, log):
    for attempt in range(3):
        if os.path.exists(exr):
            os.remove(exr)
        with open(log, "w") as f:
            rc = subprocess.call(husk_cmd(hfs, install, usda, exr), stdout=f, stderr=subprocess.STDOUT)
        if os.path.exists(exr):
            return True
        if rc != -11 and rc != 139:  # not Houdini's start-up segfault: no use retrying
            break
        time.sleep(30)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hfs", default=os.environ.get("HFS", "/opt/hfs22.0"))
    ap.add_argument("--install", default=None, help="delegate install (default install/hfs<major> of the repository checkout)")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--samples", type=int, default=cs.SAMPLES)
    ap.add_argument("--size", type=int, default=cs.SIZE)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "help", "images", "cycles"))
    ap.add_argument("--work", default=None, help="directory for the scenes and EXRs (default tests/out/help/hfs<major>)")
    ap.add_argument("--suffix", default="", help="added to the image file names (to compare Houdini versions)")
    args = ap.parse_args()
    hfs = os.path.abspath(args.hfs)
    major = os.path.basename(hfs.rstrip("/")).replace("hfs", "").split(".")[0]
    install = args.install or os.path.join(ROOT, "install", "hfs" + major)
    if not os.path.isdir(os.path.join(install, "houdini")):  # a worktree has no install of its own: the main checkout's
        alt = os.path.join(ROOT, "..", "..", "..", "install", "hfs" + major)
        install = os.path.normpath(alt) if os.path.isdir(alt) else install
    work = args.work or os.path.join(ROOT, "tests", "out", "help", "hfs" + major)
    os.makedirs(work, exist_ok=True)
    keys = args.only or list(spec.IMAGES)
    print(f"Houdini {hfs}, delegate {install}, {len(keys)} images, {args.samples} spp, {args.size}px")
    failed = []
    for key in keys:
        img = spec.IMAGES[key]
        usda, exr = os.path.join(work, key + ".usda"), os.path.join(work, key + ".exr")
        text = cs.scene_usda(img.case(), hfs, key + ".exr", size=args.size * 3, samples=args.samples).replace("@$HFS", "@" + hfs)
        open(usda, "w").write(text)
        t0 = time.time()
        if not render(hfs, install, usda, exr, os.path.join(work, key + ".log")):
            print(f"{key}: FAILED (see {work}/{key}.log)")
            failed.append(key)
            continue
        convert(exr, os.path.join(args.out, key + args.suffix + ".jpg"), args.size)
        print(f"{key}: {time.time() - t0:.0f} s")
    if failed:
        sys.exit("failed: " + " ".join(failed))


if __name__ == "__main__":
    main()
