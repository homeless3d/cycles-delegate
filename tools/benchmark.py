#!/usr/bin/env hython
"""Karma against Cycles on the test scenes: wall time and image difference at equal pixel samples.

Run through tools/benchmark.sh (it sets up the Houdini environment). For each scene a wrapper layer is written
that sub-layers tests/scenes/<scene>/scene.usda and overrides, on the scene's RenderSettings prim, the sample
count for both delegates and optionally the resolution; then husk renders it with each delegate.

  samples:  Cycles reads `samples`; Karma gets `karma:global:convergence_mode = "Path Traced"` and
            `karma:global:pathtracedsamples`, which is a fixed number of samples per pixel (Karma's default is the
            variance-driven "Automatic" mode, which stops early).
  time:     wall clock of the whole husk process, best of --repeat runs, and the CPU time (user + system) of the
            least expensive run, which is less sensitive to other load on the machine. The startup cost (loading Houdini and the
            delegate, an empty 1-sample scene) is measured separately and reported as `startup`.
  diff:     mean absolute error and PSNR between the two linear EXRs over RGBA. PSNR uses peak = max(1, brightest
            Karma pixel). Two different path tracers at a finite sample count differ by noise and by shading model.
"""
import argparse
import json
import os
import platform
import re
import resource
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import OpenImageIO as oiio

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCENES = ["M01_triangle", "M02_subdiv", "M02_instancer", "M03_sphere", "M03_dome_hdri", "M04_standard_surface",
                  "M04_mtlx_texture_ops", "M05_vdb_fire", "M06_dof", "M06_motionblur_xform"]
DELEGATES = {"karma": "BRAY_HdKarma", "cycles": "HdHouCyclesPlugin"}


def wrapper(scene, out_dir, samples, scale):
    src = ROOT / "tests" / "scenes" / scene / "scene.usda"
    text = src.read_text()
    m = re.search(r"int2 resolution = \((\d+), (\d+)\)", text)
    res = f"        int2 resolution = ({int(m.group(1)) * scale}, {int(m.group(2)) * scale})\n" if m else ""
    # strongest layer first: the wrapper is the root layer and overrides the scene's settings prim
    prim = re.search(r'renderSettingsPrimPath = "([^"]+)"', text).group(1)
    parts = prim.strip("/").split("/")
    body = "".join("    " * i + f'over "{p}"\n' + "    " * i + "{\n" for i, p in enumerate(parts))
    pad = "    " * len(parts)
    body += (f"{pad}int samples = {samples}\n{pad}int cycles:samples = {samples}\n"
             f'{pad}token karma:global:convergence_mode = "Path Traced"\n{pad}int karma:global:pathtracedsamples = {samples}\n')
    if res:
        body += pad + res.strip() + "\n"
    body += "".join("    " * i + "}\n" for i in reversed(range(len(parts))))
    layer = out_dir / "wrap.usda"
    # stage metadata such as renderSettingsPrimPath is read from the root layer only: copy the scene's header
    header = re.match(r"#usda 1\.0\n\((.*?)\n\)", text, re.S).group(1)
    layer.write_text(f'#usda 1.0\n({header}\n    subLayers = [@{src}@]\n)\n\n{body}')
    return layer


def render(layer, exr, delegate, timeout):
    env = dict(os.environ)
    for attempt in range(2):  # husk has crashed once at start-up (Karma, Houdini 22) and passed on a retry
        cpu0 = resource.getrusage(resource.RUSAGE_CHILDREN)
        t0 = time.perf_counter()
        proc = subprocess.run(["husk", "--renderer", DELEGATES[delegate], "-o", str(exr), str(layer)], env=env,
                              capture_output=True, text=True, timeout=timeout)
        wall = time.perf_counter() - t0
        cpu1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        if proc.returncode == 0 and exr.exists():
            break
    if proc.returncode != 0 or not exr.exists():
        raise RuntimeError(f"{delegate} failed on {layer}: {proc.stdout[-500:]} {proc.stderr[-500:]}")
    return wall, (cpu1.ru_utime - cpu0.ru_utime) + (cpu1.ru_stime - cpu0.ru_stime)


def best_of(layer, exr, delegate, repeat, timeout):
    runs = []
    for _ in range(repeat):
        if exr.exists():
            exr.unlink()
        runs.append(render(layer, exr, delegate, timeout))
    return min(r[0] for r in runs), min(r[1] for r in runs)  # best wall clock, least CPU time (user + system)


def load(exr):
    buf = oiio.ImageBuf(str(exr))
    return np.asarray(buf.get_pixels(oiio.FLOAT)).astype(np.float64)


def compare(karma_exr, cycles_exr):
    a, b = load(karma_exr), load(cycles_exr)
    if a.shape != b.shape:
        return {"size_mismatch": [list(a.shape), list(b.shape)]}
    a = a[..., :4]
    b = b[..., :4]
    err = np.abs(a - b)
    mse = float(np.mean((a - b) ** 2))
    peak = max(1.0, float(a[..., :3].max()))
    return {"mae": float(err.mean()), "mae_rgb": float(err[..., :3].mean()), "mae_alpha": float(err[..., 3].mean()),
            "karma_mean": float(a[..., :3].mean()), "cycles_mean": float(b[..., :3].mean()),
            "psnr": float(10 * np.log10(peak * peak / mse)) if mse > 0 else float("inf")}


def machine_info():
    cpu = "?"
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    rev = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    return {"cpu": cpu, "threads": os.cpu_count(), "kernel": platform.release(), "git": rev,
            "houdini": os.environ.get("HFS", ""), "hou_version": os.environ.get("HOUDINI_VERSION", "")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hfs", required=True)
    ap.add_argument("--scenes", default=",".join(DEFAULT_SCENES), help="comma separated scene directory names")
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--scale", type=int, default=1, help="integer factor applied to the scene resolution")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--out", default=str(ROOT / "tests" / "out" / "benchmark"))
    ap.add_argument("--json", help="write the raw results here")
    ap.add_argument("--md", help="write the markdown table here")
    args = ap.parse_args()
    load_start = os.getloadavg()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    startup = {}
    tiny = out / "startup"
    tiny.mkdir(exist_ok=True)
    layer = wrapper("M00_loads", tiny, 1, 1)
    for d in DELEGATES:
        startup[d] = best_of(layer, tiny / f"{d}.exr", d, args.repeat, args.timeout)[0]
    print(f"startup (empty 1 sample scene): karma {startup['karma']:.2f}s cycles {startup['cycles']:.2f}s", flush=True)

    results = []
    for scene in args.scenes.split(","):
        d = out / scene
        d.mkdir(exist_ok=True)
        layer = wrapper(scene, d, args.samples, args.scale)
        row = {"scene": scene}
        for deleg in DELEGATES:
            row[deleg + "_s"], row[deleg + "_cpu_s"] = best_of(layer, d / f"{deleg}.exr", deleg, args.repeat, args.timeout)
        row.update(compare(d / "karma.exr", d / "cycles.exr"))
        results.append(row)
        print(json.dumps(row), flush=True)

    info = machine_info()
    info.update({"load_average_start": load_start, "load_average_end": os.getloadavg(), "samples": args.samples, "scale": args.scale, "repeat": args.repeat, "startup_s": startup})
    if args.json:
        Path(args.json).write_text(json.dumps({"info": info, "results": results}, indent=2))

    lines = ["| Scene | Karma wall (s) | Cycles wall (s) | Cycles / Karma | Karma CPU (s) | Cycles CPU (s) | MAE | PSNR (dB) | mean RGB Karma / Cycles |", "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        if "size_mismatch" in r:
            lines.append(f"| {r['scene']} | {r['karma_s']:.2f} | {r['cycles_s']:.2f} | {r['cycles_s'] / r['karma_s']:.2f} | {r['karma_cpu_s']:.1f} | {r['cycles_cpu_s']:.1f} | size differs | | |")
            continue
        lines.append(f"| {r['scene']} | {r['karma_s']:.2f} | {r['cycles_s']:.2f} | {r['cycles_s'] / r['karma_s']:.2f} | "
                     f"{r['karma_cpu_s']:.1f} | {r['cycles_cpu_s']:.1f} | {r['mae']:.4f} | {r['psnr']:.1f} | {r['karma_mean']:.3f} / {r['cycles_mean']:.3f} |")
    table = "\n".join(lines)
    print(table)
    if args.md:
        Path(args.md).write_text(table + "\n")


if __name__ == "__main__":
    main()
