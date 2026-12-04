"""Helpers of the M09 hair checks (hython): the mean colour of the strand patch for a variant of a scene, and the comparison with Karma."""
import numpy as np

from m9props import over_prim, render_layers

# the strand patch of M09_hair_*: 64 x 48 px, the part of the strands above the floor (x 19..44, y 12..22)
STRANDS = (19, 44, 12, 22)


def region(layers, box=STRANDS, name="C"):
    """Mean of every channel of layer `name` over box = (x0, x1, y0, y1)."""
    x0, x1, y0, y1 = box
    a = layers[name]
    return a[y0:y1, x0:x1].reshape(-1, a.shape[2]).mean(axis=0)


def shader_attrs(**inputs):
    """USDA attribute lines for inputs of the shader at /World/M/h/h (colours are tuples)."""
    lines = []
    for name, value in inputs.items():
        if isinstance(value, tuple):
            lines.append(f"        color3f inputs:{name} = ({value[0]}, {value[1]}, {value[2]})")
        elif isinstance(value, int):
            lines.append(f"        int inputs:{name} = {value}")
        else:
            lines.append(f"        float inputs:{name} = {value}")
    return "\n".join(lines)


def variant(scene_dir, tag, shader=None, prims="", **inputs):
    """Region mean of the render of `scene_dir` with inputs of the shader /World/M/h/h overridden (and `prims`, USDA text, layered over)."""
    attrs = shader_attrs(**inputs) if inputs else ""
    if shader:
        attrs += f'\n        uniform token info:id = "{shader}"'
    return region(render_layers(scene_dir, "", tag, prims=prims + (over_prim("M/h/h", attrs) if attrs else "")))


def compare(rows, rtol=0.10, atol=0.01):
    """rows: {name: (cycles rgb, Karma rgb)}. Prints a table and returns the rows outside max(rtol * Karma, atol)."""
    bad = []
    lines = ["%-16s %-24s %-24s" % ("variant", "Cycles", "Karma 22")]
    for name, (got, want) in rows.items():
        lines.append("%-16s %-24s %-24s" % (name, " ".join("%.3f" % v for v in got[:3]), " ".join("%.3f" % v for v in want)))
        for c in range(3):
            if abs(got[c] - want[c]) > max(rtol * want[c], atol):
                bad.append(f"{name}: channel {c} is {got[c]:.3f}, Karma 22 {want[c]:.3f}")
    print("\n".join(lines))
    return bad
