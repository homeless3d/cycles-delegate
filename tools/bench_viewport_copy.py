#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Measures what the CPU hand-off of the image to Hydra costs per viewport refresh (docs/milestones/M1-core.md, "GL interop").
# The delegate prints one "[tile-timing]" line per tile update when HD_HOU_CYCLES_TILE_TIMING=1: `read_ms` is Cycles' film -> float buffer
# (get_pass_pixels and post-processing), `write_ms` is the convert + copy into the Hydra render buffer, `total_ms` both. A progressive viewport
# render does exactly that for every refresh; the Solaris viewport then maps the buffer and uploads it to a GL texture (not measured here:
# it needs the GUI, see tests/run_viewport_test.sh).
# Usage: tools/bench_viewport_copy.py [HFS=/opt/hfs21.0] [--sizes 1920x1080,3840x2160] [--devices cpu,gpu] [--seconds 15] [--json out.json]
# Heavy: run it as   flock /tmp/hou_cycles_heavy.lock nice -n 19 ionice -c3 tools/bench_viewport_copy.py
import argparse
import json
import os
import re
import statistics
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINE = re.compile(r"\[tile-timing\] (\d+)x(\d+) aovs=(\d+) total_ms=([\d.]+) write_ms=([\d.]+) read_ms=([\d.]+) samples=(-?\d+) t_ms=([\d.]+)")


def worker(lib_path, width, height, seconds):
    """Runs inside hython: renders a small stage progressively like the viewport does (one Execute per UI tick)."""
    import ctypes
    import time
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdUtils

    lib = ctypes.CDLL(lib_path)
    lib.bench_create.restype = ctypes.c_void_p
    lib.bench_create.argtypes = [ctypes.c_long, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_double]
    lib.bench_tick.argtypes = [ctypes.c_void_p, ctypes.c_double]
    lib.bench_destroy.argtypes = [ctypes.c_void_p]
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, "Y")
    cam = UsdGeom.Camera.Define(stage, "/cam")
    cam.CreateHorizontalApertureAttr(36)
    cam.CreateVerticalApertureAttr(36 * height / width)
    cam.CreateFocalLengthAttr(30)
    cam.AddTranslateOp().Set(Gf.Vec3d(0, 1.5, 6))
    sphere = UsdGeom.Sphere.Define(stage, "/s")
    sphere.AddTranslateOp().Set(Gf.Vec3d(0, 1, 0))
    ground = UsdGeom.Mesh.Define(stage, "/g")
    ground.CreatePointsAttr([(-6, 0, -6), (6, 0, -6), (6, 0, 6), (-6, 0, 6)])
    ground.CreateFaceVertexCountsAttr([4])
    ground.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
    ground.CreateSubdivisionSchemeAttr("none")
    UsdLux.DomeLight.Define(stage, "/dome").CreateIntensityAttr(1.0)
    sid = UsdUtils.StageCache.Get().Insert(stage)
    handle = lib.bench_create(sid.ToLongInt(), b"HdHouCyclesPlugin", b"/cam", width, height, 4096, 1.0)
    assert handle, "bench_create failed"
    end = time.time() + seconds
    while time.time() < end:
        lib.bench_tick(handle, float("nan"))
        time.sleep(0.01)  # the viewport's refresh rate is of this order
    lib.bench_destroy(handle)


def run(hfs, width, height, device, seconds):
    tag = os.path.basename(hfs.rstrip("/")).replace(".0", "")
    install = os.path.join(ROOT, "install", tag)
    lib = os.path.join(ROOT, "build", "hou-" + tag, "hdHouCyclesBench.so")
    env = dict(os.environ)
    shell = (f'cd {hfs} && source ./houdini_setup >/dev/null && cd {ROOT} && export LD_LIBRARY_PATH={hfs}/dsolib:$LD_LIBRARY_PATH && '
             f'exec hython {os.path.abspath(__file__)} --worker {lib} {width} {height} {seconds}')
    env.update({
        "HOUDINI_PATH": f"{install}/houdini;&", "HOUDINI_PACKAGE_SKIP": "1", "PXR_PLUGINPATH_NAME": f"{install}/houdini/dso/usd_plugins",
        "HD_HOU_CYCLES_TILE_TIMING": "1", "CYCLES_DEVICE": device, "LC_ALL": "C",
    })
    ocio = [f for f in os.listdir(f"{hfs}/packages/ocio") if f.startswith("houdini-config-") and f.endswith(".ocio")]
    env.setdefault("OCIO", f"{hfs}/packages/ocio/{sorted(ocio)[0]}")
    proc = subprocess.run(["bash", "-c", shell], env=env, capture_output=True, text=True)
    rows = [tuple(float(x) for x in m.groups()) for m in LINE.finditer(proc.stderr)]
    if not rows:
        sys.stderr.write(proc.stdout + proc.stderr[-2000:])
    return rows


def summarise(rows, width, height):
    if len(rows) < 3:
        return {"updates": len(rows)}
    total = [r[3] for r in rows]
    write = [r[4] for r in rows]
    read = [r[5] for r in rows]
    gaps = [b[7] - a[7] for a, b in zip(rows, rows[1:])]
    median = statistics.median
    p95 = lambda v: sorted(v)[int(0.95 * (len(v) - 1))]
    return {
        "updates": len(rows), "samples_last": int(rows[-1][6]),
        "buffer_mb": round(width * height * 16 / 1e6, 1),
        "total_ms_median": round(median(total), 2), "total_ms_p95": round(p95(total), 2),
        "read_ms_median": round(median(read), 2), "write_ms_median": round(median(write), 2),
        "update_gap_ms_median": round(median(gaps), 1),
        "copy_share_of_gap_percent": round(100 * median(total) / median(gaps), 1) if median(gaps) > 0 else None,
    }


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        worker(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5]))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("hfs", nargs="?", default="/opt/hfs21.0")
    ap.add_argument("--sizes", default="1920x1080,3840x2160")
    ap.add_argument("--devices", default="cpu,gpu")
    ap.add_argument("--seconds", type=float, default=15)
    ap.add_argument("--json")
    args = ap.parse_args()
    out = {}
    for size in args.sizes.split(","):
        width, height = (int(x) for x in size.split("x"))
        for device in args.devices.split(","):
            summary = summarise(run(args.hfs, width, height, device, args.seconds), width, height)
            out[f"{size} {device}"] = summary
            print(f"{size:>10} {device:>3}: {summary}", flush=True)
    if args.json:
        with open(args.json, "w") as f:
            json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
