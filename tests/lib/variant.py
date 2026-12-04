"""Helper for check.py scripts that render variants of their own scene (hython).

`render(scene_dir, lines)` layers `lines` (USDA attribute lines for /Render/settings) over the scene
with a sublayer (which does not carry the stage's metadata: `meta` adds lines such as metersPerUnit = 1), renders it with husk and returns (ImageBuf, metadata dict, husk stderr).
It relies on the environment run_test.sh sets up (husk on PATH, HOUDINI_PATH, LD_LIBRARY_PATH).
"""
import os
import subprocess

import OpenImageIO as oiio


def render(scene_dir, lines="", tag="variant", renderer="HdHouCyclesPlugin", prims="", frame=None, meta=""):
    scene = os.path.join(scene_dir, "scene.usda")
    out_dir = os.path.join(os.path.dirname(os.path.dirname(scene_dir)), "out", os.path.basename(scene_dir), "variants")
    os.makedirs(out_dir, exist_ok=True)
    layer = os.path.join(out_dir, tag + ".usda")
    # a sublayer does not carry the stage's start time code (and husk 21 ignores it: -f)
    time = f"\n    startTimeCode = {frame}\n    endTimeCode = {frame}" if frame is not None else ""
    body = "\n".join("            " + line for line in lines.strip().splitlines())
    with open(layer, "w") as f:
        f.write(f'''#usda 1.0
(
    renderSettingsPrimPath = "/Render/settings"{time}
    {meta}
    subLayers = [@{scene}@]
)

over "Render"
{{
    over "settings"
    {{
{body}
    }}
}}
{prims}
''')
    exr = os.path.join(out_dir, tag + ".exr")
    if os.path.exists(exr):
        os.remove(exr)  # a stale image must never satisfy the check
    proc = subprocess.run(["husk", *(["-f", str(frame)] if frame is not None else []), "--renderer", renderer, "-o", exr, layer], capture_output=True, text=True)
    assert proc.returncode == 0 and os.path.exists(exr), f"husk failed for {tag}:\n{proc.stdout}\n{proc.stderr}"
    spec = oiio.ImageInput.open(exr).spec()
    meta = {a.name: a.value for a in spec.extra_attribs}
    return oiio.ImageBuf(exr), meta, proc.stdout + proc.stderr
