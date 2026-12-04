"""Per-ray visibility checks of the M09 scenes (hython): renders a scene once per Karma render visibility expression."""
from m9props import box_mean, over_prim, render_layers


def vis_attr(expr, cycles=False):
    name = "cycles" if cycles else "karma"
    return f'        string primvars:{name}:object:rendervisibility = "{expr}" (interpolation = "constant")'


def variants(scene_dir, prim, expressions, metrics, cycles=()):
    """{tag: {metric: value}} for each expression; `metrics` maps a name to a function of the layers.
    Expressions in `cycles` are authored with the Cycles attribute instead of Karma's."""
    out = {}
    for tag, expr in expressions.items():
        layers = render_layers(scene_dir, "", "vis_" + tag, prims=over_prim(prim, vis_attr(expr, tag in cycles)))
        out[tag] = {name: fn(layers) for name, fn in metrics.items()}
    return out


def table(rows, names):
    lines = ["%-26s" % "expression" + " ".join("%10s" % n for n in names)]
    for tag, values in rows.items():
        lines.append("%-26s" % tag + " ".join("%10.3f" % values[n] for n in names))
    return "\n".join(lines)
