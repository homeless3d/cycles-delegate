"""Helpers of the M09 object-property checks (hython): region means and renders of variants of a scene."""
import os

import numpy as np

from exrlayers import read_layers
from variant import render


def box_mean(layers, name, box):
    """Mean of every channel of layer `name` over box = (x0, x1, y0, y1) in pixels."""
    x0, x1, y0, y1 = box
    a = layers[name]
    return a[y0:y1, x0:x1].reshape(-1, a.shape[2]).mean(axis=0)


def render_layers(scene_dir, lines="", tag="variant", prims=""):
    """Renders the scene with `lines` added to its render settings and `prims` (USDA text) layered over it;
    returns {layer name: array (height, width, channels)} of the image husk wrote."""
    render(scene_dir, lines, tag, prims=prims)
    out = os.path.join(os.path.dirname(os.path.dirname(scene_dir)), "out", os.path.basename(scene_dir), "variants", tag + ".exr")
    return read_layers(out)[0]


def over_prims(*entries):
    """USDA text that layers prims under /World: each entry is (path below /World, metadata text or "", attribute lines).
    A path of several names (`objs/sphere`) is layered through `over` of each parent."""
    body = ""
    for path, meta, attrs in entries:
        names = path.split("/")
        indent = "    "
        text = ""
        for n, name in enumerate(names):
            last = n == len(names) - 1
            text += f'{indent}over "{name}" {meta if last else ""}\n{indent}{{\n'
            indent += "    "
        text += attrs + "\n"
        for _ in names:
            indent = indent[:-4]
            text += f"{indent}}}\n"
        body += text
    return f'''
over "World"
{{
{body}}}
'''


def over_prim(path, body):
    """USDA text that layers `body` (attribute lines) over the prim /World/<path>."""
    return over_prims((path, "", body))
