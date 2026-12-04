# hython check: Karma's light filters on Cycles: barn doors, gobo, blocker, attenuation and focusTint, each against an image Karma 22
# rendered of the same variant, as 8 x 8 blocks in karma.json. To measure again:
#   RENDERER=BRAY_HdKarma tests/run_test.sh M03_light_filters /opt/hfs22.0
# which writes karma.json instead of comparing. What the Cycles side does is in docs/milestones/M3-lights.md.
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import variant

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
OUT = os.path.join(os.path.dirname(sys.argv[1]), "gobo_quadrants.exr")
BLOCK = 16  # pixels


def write_gobo():
    # Top left red, top right green, bottom left blue, bottom right white: it shows both axes
    buf = oiio.ImageBuf(oiio.ImageSpec(64, 64, 3, oiio.FLOAT))
    for y in range(64):
        for x in range(64):
            buf.setpixel(x, y, (1, 0, 0) if x < 32 and y < 32 else (0, 1, 0) if y < 32 else (0, 0, 1) if x < 32 else (1, 1, 1))
    buf.write(OUT)


def prims(kind, light="", **inputs):
    body = "".join(f"            {t} inputs:{k} = {v}\n" for k, (t, v) in inputs.items())
    return f'''
over "World"
{{
    over "light"
    {{
        rel light:filters = </World/filter>
        {light}
    }}
    def LightFilter "filter"
    {{
        uniform token lightFilter:shaderId = "{kind}"
        uniform token kma:lightFilter:shaderId = "{kind}"
{body}    }}
}}
'''


def barn(light="", **doors):
    return prims("kma_lfilter_barndoor", light, **{k: ("float", v) if not isinstance(v, tuple) else v for k, v in doors.items()})


def gobo(light="", **inputs):
    return prims("kma_lfilter_gobo", light, map=("asset", f"@{OUT}@"), **inputs)


def blocker(**inputs):
    defaults = {"shape": ("string", '"sphere"'), "radius": ("float", 1)}
    defaults.update(inputs)
    return prims("kma_lfilter_blocker", **defaults)


def attenuation(style, light="", **inputs):
    return prims("kma_lfilter_attenuation", light, style=("string", f'"{style}"'), **inputs)


COLOR = ("color3f", "(1, 0.5, 0.25)")
HALF = {"uscale": ("float", 0.5), "vscale": ("float", 0.5)}
CASES = {
    "base": "",
    "left": barn(left=0.25),
    "right": barn(right=0.25),
    "top": barn(top=0.25),
    "bottom": barn(bottom=0.25),
    "left_half": barn(left=0.5),
    "left_all": barn(left=1),
    "left_edge": barn(left=0.25, leftedge=0.25),
    "edge_only": barn(leftedge=0.25),
    "top_edge": barn(top=0.25, topedge=0.5),
    "corner": barn(left=0.25, top=0.25),
    "barn_tint": barn(left=0.25, tint=COLOR, intensity=2),
    "barn_invert": barn(left=0.25, invert=("int", 1)),
    "barn_wide": barn("float inputs:shaping:cone:angle = 60", left=0.25),
    "gobo": gobo(),
    "gobo_decal": gobo(**HALF),
    "gobo_border": gobo(border=("color3f", "(0.5, 0.25, 0.75)"), **HALF),
    "gobo_invert": gobo(invert=("int", 1), **HALF),
    "gobo_streak": gobo(wrap=("string", '"streak"'), **HALF),
    "gobo_repeat": gobo(wrap=("string", '"repeat"'), **HALF),
    "gobo_scale_offset": gobo(wrap=("string", '"repeat"'), uoffset=("float", 0.1), **HALF),
    "gobo_offset": gobo(uoffset=("float", 0.25), voffset=("float", 0.1)),
    "gobo_effect": gobo(effect=("float", 0.5)),
    "gobo_tint": gobo(tint=COLOR, intensity=("float", 0.5)),
    "gobo_cone20": gobo("float inputs:shaping:cone:angle = 20"),
    "gobo_cone45": gobo("float inputs:shaping:cone:angle = 45"),
    "gobo_cone90": gobo("float inputs:shaping:cone:angle = 90"),
    "gobo_cone120": gobo("float inputs:shaping:cone:angle = 120"),
    "sphere": blocker(),
    "sphere_invert": blocker(invert=("int", 1)),
    "sphere_soft": blocker(falloff=("float", 0.5)),
    "sphere_half": blocker(intensity=("float", 0.5)),
    "sphere_tint": blocker(tint=COLOR, intensity=("float", 0.5)),
    "sphere_exposure": blocker(exposure=("float", -1)),
    "box": blocker(shape=("string", '"box"'), width=("float", 4), height=("float", 2), depth=("float", 1)),
    "capsule": blocker(shape=("string", '"capsule"'), radius=("float", 0.5), height=("float", 2)),
    "attn_half": attenuation("half", atten=("float", 2)),
    "attn_quadratic": attenuation("quadratic", poly0=("float", 1), poly1=("float", 0.5), poly2=("float", 0.1)),
    "attn_decay": attenuation("decay", near=("float", 5.2), nearfalloff=("float", 0.2), far=("float", 5.7), farfalloff=("float", 0.2)),
    # Not at 80: Karma limits the colours it sees to 20 (the inverse square law undone, this is about 25 times the rest)
    "attn_none": attenuation("none", "float inputs:intensity = 1"),
    "attn_ramp": attenuation("ramp", "float inputs:intensity = 1", rampnear=("float", 5), rampfar=("float", 5.8),
                             ramp_the_key_positions=("float[]", "[0, 1]"), ramp_the_key_values=("color3f[]", "[(1, 1, 1), (0, 0.5, 1)]")),
    "focus": '''
over "World"
{
    over "light"
    {
        float inputs:shaping:focus = 8
        color3f inputs:shaping:focusTint = (1, 0.5, 0.25)
    }
}
''',
}
# Tolerances: mean difference of the blocks (noise and the few pixels of an edge), and the worst block, whose edge pixels can be off by a pixel
TOLERANCE = {"base": (0.02, 0.2)}
write_gobo()


def blocks(image):
    return image.reshape(128 // BLOCK, BLOCK, 128 // BLOCK, BLOCK, -1)[..., :3].mean(axis=(1, 3))


path = os.path.join(HERE, "karma.json")
reference = json.load(open(path)) if RENDERER == "HdHouCyclesPlugin" else {}
recorded = {}
worst = []
for tag, extra in CASES.items():
    img, _, _ = variant.render(HERE, "", tag, renderer=RENDERER, prims=extra, meta="metersPerUnit = 1")
    got = blocks(img.get_pixels(oiio.FLOAT))
    if RENDERER != "HdHouCyclesPlugin":
        recorded[tag] = np.round(got, 3).tolist()
        continue
    difference = np.abs(got - np.array(reference[tag]))
    mean, largest = float(difference.mean()), float(difference.max())
    print(f"{tag}: mean {mean:.4f}, largest block {largest:.3f}")
    worst.append((mean, largest, tag))
    limit = TOLERANCE.get(tag, (0.012, 0.12))
    assert mean <= limit[0] and largest <= limit[1], (tag, mean, largest)
if RENDERER != "HdHouCyclesPlugin":
    json.dump(recorded, open(path, "w"))
    print("wrote", path)
    sys.exit(0)
print("worst", sorted(worst, reverse=True)[:3])
print("M03_light_filters OK")
