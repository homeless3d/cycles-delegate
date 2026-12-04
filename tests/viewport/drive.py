# SPDX-License-Identifier: Apache-2.0
# Drives Houdini's real Solaris viewport with the Cycles delegate (tests/run_viewport_test.sh). It runs inside the GUI, from the
# event-loop callback in houdini/scripts/python/uiready.py: steps() is a generator and every `yield` hands control back to the UI.
# The delegate prints one "[tile-timing]" line per tile update on stderr (HD_HOU_CYCLES_TILE_TIMING=1, in the log named by
# HOU_CYCLES_VIEWPORT_STDERR); those lines are how the test sees the render refine, restart and stop.
import json
import os
import re
import subprocess
import time
import traceback

import hou
from PySide6 import QtCore, QtGui

HIP = os.environ["HOU_CYCLES_VIEWPORT_HIP"]
OUT = os.environ["HOU_CYCLES_VIEWPORT_OUT"]
STDERR = os.environ["HOU_CYCLES_VIEWPORT_STDERR"]
RENDERERS = os.environ.get("HOU_CYCLES_VIEWPORT_RENDERERS", "Cycles CPU,Cycles GPU").split(",")
SETTLE = float(os.environ.get("HOU_CYCLES_VIEWPORT_SETTLE", "6"))  # seconds without updates that count as converged
LINE = re.compile(r"\[tile-timing\] (\d+)x(\d+) aovs=(\d+) total_ms=([\d.]+) write_ms=([\d.]+) read_ms=([\d.]+) samples=(-?\d+)")  # t_ms (a clock) follows

results = {"checks": [], "renderers": {}}


def check(name, ok, detail=""):
    results["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)})
    print("[viewport-test] %s %s %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)
    return ok


class Log:
    """Tile updates the delegate reported since a mark."""

    def __init__(self):
        self.offset = os.path.getsize(STDERR) if os.path.exists(STDERR) else 0

    def mark(self):
        self.offset = os.path.getsize(STDERR)

    def updates(self):
        with open(STDERR, "rb") as f:
            f.seek(self.offset)
            text = f.read().decode("utf8", "replace")
        found = []
        for m in LINE.finditer(text):
            w, h, aovs, total, write, read, samples = m.groups()
            found.append({"w": int(w), "h": int(h), "total_ms": float(total), "write_ms": float(write), "samples": int(samples)})
        return found


def wait(seconds):
    end = time.time() + seconds
    while time.time() < end:
        yield


def wait_for(predicate, timeout):
    """Generator: yields until predicate() or the timeout; the last value is in `box`."""
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        yield
    return predicate()


def quiet_window(log, window=None):
    """Predicate for wait_for: no tile update for `window` seconds and the process nearly idle over that time (a slow machine can take
    longer than the window between two updates, so the CPU is looked at too)."""
    window = window or SETTLE
    state = {"n": -1, "t": time.time(), "cpu": cpu_seconds()}

    def settled():
        n = len(log.updates())
        now = time.time()
        if n != state["n"] or (now - state["t"] >= window and (cpu_seconds() - state["cpu"]) / (now - state["t"]) > 0.6):
            state.update(n=n, t=now, cpu=cpu_seconds())
        return now - state["t"] >= window

    return settled


def viewer():
    return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)


def grab(name):
    """The viewport as the GUI shows it (an X11 grab of its window); returns (path, mean luminance, luminance spread)."""
    # QScreen.grabWindow gives black for the GL window: the grab is done by the X server (ImageMagick's import) on the main window
    # and cropped to the viewport
    v = viewer()
    window, main = v.qtWindow(), hou.qt.mainWindow()
    path = os.path.join(OUT, name + ".png")
    full = os.path.join(OUT, name + "_window.png")
    # without Houdini's libraries (LD_LIBRARY_PATH): ImageMagick would pick up Houdini's libpng and friends
    env = {k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH"}
    done = subprocess.run([os.environ.get("HOU_CYCLES_VIEWPORT_IMPORT", "import"), "-window", hex(int(main.winId())), full], env=env, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError("import failed: %s" % done.stderr[-500:])
    origin = window.mapTo(main, QtCore.QPoint(0, 0))
    image = QtGui.QImage(full).copy(origin.x(), origin.y(), window.width(), window.height()).convertToFormat(QtGui.QImage.Format_RGB32)
    os.remove(full)
    image.save(path)
    values = []
    step = max(1, min(image.width(), image.height()) // 120)
    for y in range(0, image.height(), step):
        for x in range(0, image.width(), step):
            c = image.pixelColor(x, y)
            values.append((c.red() + c.green() + c.blue()) / 3.0)
    mean = sum(values) / max(len(values), 1)
    spread = (sum((p - mean) ** 2 for p in values) / max(len(values), 1)) ** 0.5
    return path, mean, spread, image, step


def difference(a, b, step):
    """Mean absolute difference (0..255) between two grabs of the same size."""
    if a.size() != b.size():
        return 255.0
    total = count = 0
    for y in range(0, a.height(), step):
        for x in range(0, a.width(), step):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            total += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue())
            count += 3
    return total / max(count, 1)


def cpu_seconds():
    return time.process_time()


_x = {}


def move_camera(clicks):
    """A real camera move: mouse wheel clicks over the viewport (zoom, positive = in), sent to the X server with XTEST like a user's mouse.
    Changing the viewport camera from Python moves the view but Houdini does not redraw, and Qt events posted to the viewport are ignored."""
    import ctypes
    if not _x:
        _x["x11"] = ctypes.CDLL("libX11.so.6")
        _x["xtst"] = ctypes.CDLL("libXtst.so.6")
        _x["x11"].XOpenDisplay.restype = ctypes.c_void_p
        _x["x11"].XOpenDisplay.argtypes = [ctypes.c_char_p]
        _x["dpy"] = ctypes.c_void_p(_x["x11"].XOpenDisplay(os.environ["DISPLAY"].encode()))
    w = viewer().qtWindow()
    g = w.mapToGlobal(QtCore.QPoint(w.width() // 2, w.height() // 2))
    x11, xtst, dpy = _x["x11"], _x["xtst"], _x["dpy"]
    xtst.XTestFakeMotionEvent(dpy, -1, g.x(), g.y(), 0)
    for _ in range(abs(clicks)):
        button = 4 if clicks > 0 else 5
        xtst.XTestFakeButtonEvent(dpy, button, 1, 0)
        xtst.XTestFakeButtonEvent(dpy, button, 0, 0)
    x11.XFlush(dpy)


def test_renderer(name, log):
    info = results["renderers"].setdefault(name, {})
    v = viewer()
    log.mark()
    v.setHydraRenderer(name)
    check("%s: renderer selected" % name, v.currentHydraRenderer() == name, v.currentHydraRenderer())

    # 1. refines: several updates with the sample count going up
    ok = yield from wait_for(lambda: len(log.updates()) >= 3, 90)
    updates = log.updates()
    check("%s: first image arrives and refines" % name, ok, "%d updates, samples %s" % (len(updates), [u["samples"] for u in updates[:6]]))
    if not ok:
        return
    samples = [u["samples"] for u in updates]
    check("%s: sample count grows" % name, max(samples) > min(samples), samples[:8])
    info["tile"] = "%dx%d" % (updates[0]["w"], updates[0]["h"])

    # 2. converges: updates stop
    ok = yield from wait_for(quiet_window(log), 240)
    final = log.updates()
    check("%s: converges and stops updating" % name, ok, "%d updates, final samples %d" % (len(final), final[-1]["samples"]))
    info["updates_to_converge"] = len(final)
    info["final_samples"] = final[-1]["samples"]
    info["tile_total_ms"] = [round(u["total_ms"], 2) for u in final[-5:]]

    # an idle converged viewport costs (almost) no CPU
    c0, t0 = cpu_seconds(), time.time()
    yield from wait(4)
    idle = (cpu_seconds() - c0) / (time.time() - t0)
    info["idle_cores_converged"] = round(idle, 3)
    check("%s: converged viewport is idle" % name, idle < 0.6, "%.2f cores" % idle)

    # 3. the image is there
    path, mean, spread, image, step = grab("%s_converged" % name.replace(" ", "_"))
    info["image"] = path
    check("%s: viewport shows an image" % name, spread > 4.0, "luminance mean %.1f spread %.1f" % (mean, spread))

    # 3b. the viewport's render statistics: the elapsed time and the progress text under the renderer menu, top right, come from the keys
    # Houdini reads in the delegate's GetRenderStats (totalClockTime, renderProgressAnnotation, ...). Without those keys the corner is
    # empty (0 pixels of text on Houdini 21 before they were added, 476 after). hou.SceneViewer.setShowRenderStats does not hide them.
    yield from wait(2)
    path_hud, _, _, hud, _ = grab("%s_stats" % name.replace(" ", "_"))
    x0, y0, y1 = max(hud.width() - 320, 0), 30, 62
    lum = [[(lambda c: (c.red() + c.green() + c.blue()) / 3.0)(hud.pixelColor(x, y)) for x in range(x0, hud.width())] for y in range(y0, min(y1, hud.height()))]
    flat = sorted(v for row in lum for v in row)
    median = flat[len(flat) // 2] if flat else 0
    text = sum(abs(v - median) > 50 for v in flat)
    info["stats_overlay_text_pixels"] = text
    info["stats_overlay_image"] = path_hud
    check("%s: render stats text is drawn in the viewport corner" % name, text > 150, "%d text pixels under the renderer menu" % text)

    # 4. a camera move restarts it
    log.mark()
    move_camera(3)
    ok = yield from wait_for(lambda: len(log.updates()) >= 2, 60)
    after = log.updates()
    check("%s: camera move restarts the render" % name, ok and after[0]["samples"] < final[-1]["samples"] / 2, "%d updates, first samples %s" % (len(after), after[0]["samples"] if after else None))
    ok = yield from wait_for(quiet_window(log), 240)
    check("%s: converges again after the move" % name, ok, "%d updates" % len(log.updates()))
    path2, mean2, spread2, image2, _ = grab("%s_moved" % name.replace(" ", "_"))
    delta = difference(image, image2, step)
    info["move_difference"] = round(delta, 2)
    check("%s: image changed with the camera" % name, delta > 1.0, "mean abs difference %.1f" % delta)
    move_camera(-3)
    yield from wait(1)


def steps():
    try:
        os.makedirs(OUT, exist_ok=True)
        hou.hipFile.load(HIP, suppress_save_prompt=True, ignore_load_warnings=True)
        stage = hou.node("/stage")
        v = viewer()
        v.setPwd(stage)
        cam = stage.node("cam")
        cam.setCurrent(True, clear_all_selected=True)
        cam.setDisplayFlag(True)
        yield from wait(3)
        available = v.hydraRenderers()
        results["available_renderers"] = list(available)
        log = Log()
        for name in RENDERERS:
            if name not in available:
                check("%s: listed in the viewport's renderer menu" % name, False, available)
                continue
            check("%s: listed in the viewport's renderer menu" % name, True)
            yield from test_renderer(name, log)

        # switching to Karma and back must not hang or kill Houdini
        if "Karma CPU" in available and "Karma CPU" not in RENDERERS and os.environ.get("HOU_CYCLES_VIEWPORT_KARMA", "1") == "1":
            v.setHydraRenderer("Karma CPU")
            yield from wait(8)
            log.mark()
            v.setHydraRenderer(RENDERERS[0])
            ok = yield from wait_for(lambda: len(log.updates()) >= 1, 60)
            check("switching to Karma CPU and back to %s works" % RENDERERS[0], ok)
    except Exception:
        check("driver ran to the end", False, traceback.format_exc())
    results["ok"] = all(c["ok"] for c in results["checks"]) and len(results["checks"]) > 0
    with open(os.path.join(OUT, "result.json"), "w") as f:
        json.dump(results, f, indent=1)
    hou.exit(exit_code=0, suppress_save_prompt=True)
    yield
