# hython check: aspectRatioConformPolicy. A 40 x 20 aperture (ratio 2) looks at five 0.4-unit quads on a plane 10 units away (focal length 40) and
# is rendered at image aspects 1 and 4 with every policy. The conformed aperture follows the USD definitions:
#   adjustApertureWidth  keeps the vertical aperture, width = height x image aspect      adjustApertureHeight keeps the width
#   expandAperture       the whole aperture stays visible (the one that grows)           cropAperture         the image is filled
#   adjustPixelAspectRatio  the aperture is kept and the pixels are stretched
# A point at distance d, offset X from the axis, lands at X f / d / (conformed half-width) of the half-image. Karma 22 gives the same centres within
# 0.5 px (measured on the cases where the policy changes anything, orthographic too). husk hands the delegate a projection conformed with
# expandAperture whatever the policy, as the setting is for the renderer to apply: the delegate takes the camera's window back and conforms it.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant

APERTURE = (40.0, 20.0)
ORTHO_APERTURE = (160.0, 80.0)
FOCAL, DISTANCE = 40.0, 10.0
MARKS = [(0, 0), (-2, 0), (2, 0), (0, -1), (0, 1)]
HALF = 0.2


def conformed(policy, aspect, aperture):
    aw, ah = aperture
    ratio = aw / ah
    if policy == "expandAperture":
        policy = "adjustApertureHeight" if ratio > aspect else "adjustApertureWidth"
    elif policy == "cropAperture":
        policy = "adjustApertureWidth" if ratio > aspect else "adjustApertureHeight"
    if policy == "adjustApertureWidth":
        return ah * aspect, ah
    if policy == "adjustApertureHeight":
        return aw, aw / aspect
    return aw, ah  # adjustPixelAspectRatio


def components(img):
    """Boxes (x0, y0, x1, y1) of the connected regions where alpha > 0.5."""
    w, h = img.spec().width, img.spec().height
    seen = set()
    boxes = []
    for y in range(h):
        for x in range(w):
            if (x, y) in seen or img.getpixel(x, y)[3] <= 0.5:
                continue
            stack, box = [(x, y)], [x, y, x, y]
            seen.add((x, y))
            while stack:
                cx, cy = stack.pop()
                box = [min(box[0], cx), min(box[1], cy), max(box[2], cx), max(box[3], cy)]
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen and img.getpixel(nx, ny)[3] > 0.5:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            boxes.append(box)
    return boxes


def check(name, img, policy, ortho=False):
    w, h = img.spec().width, img.spec().height
    aw, ah = conformed(policy, w / h, ORTHO_APERTURE if ortho else APERTURE)
    scale = 10.0 if ortho else FOCAL / DISTANCE  # an orthographic window is the aperture in tenths of a unit
    expected = []
    for x, y in MARKS:
        cx, cy = w / 2 + x * scale / (aw / 2) * w / 2, h / 2 - y * scale / (ah / 2) * h / 2
        sx, sy = HALF * scale / (aw / 2) * w / 2, HALF * scale / (ah / 2) * h / 2
        expected.append((cx - sx, cy - sy, cx + sx, cy + sy))
    # marks cut by the frame are not compared
    inside = [e for e in expected if e[0] >= 1 and e[1] >= 1 and e[2] <= w - 1 and e[3] <= h - 1]
    boxes = components(img)
    assert len(inside) >= 3, f"{name}: too few marks inside the frame"
    worst = 0.0
    for e in inside:
        near = min(boxes, key=lambda b: abs((b[0] + b[2] + 1) / 2 - (e[0] + e[2]) / 2) + abs((b[1] + b[3] + 1) / 2 - (e[1] + e[3]) / 2))
        got = (near[0], near[1], near[2] + 1, near[3] + 1)  # pixel edges
        d = max(abs(g - v) for g, v in zip(got, e))
        worst = max(worst, d)
        assert d <= 1.6, f"{name}: mark expected at {tuple(round(v, 1) for v in e)}, found {got}"
    print(f"{name}: {len(inside)} marks, largest edge error {worst:.2f} px")


img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (96, 96)
check("expandAperture (the default), 96x96", img, "expandAperture")
n = 0
for res in ((96, 96), (192, 48)):
    for policy in ("adjustApertureWidth", "adjustApertureHeight", "expandAperture", "cropAperture", "adjustPixelAspectRatio"):
        n += 1
        img, _, _ = variant.render(
            HERE, f'token aspectRatioConformPolicy = "{policy}"\nint2 resolution = ({res[0]}, {res[1]})', f"{policy}_{res[0]}x{res[1]}", frame=2)
        check(f"{policy}, {res[0]}x{res[1]}", img, policy)
# an orthographic camera (aperture 160 x 80, a window of 16 x 8 units) conforms the same way
for policy in ("cropAperture", "adjustApertureHeight"):
    img, _, _ = variant.render(
        HERE, f'token aspectRatioConformPolicy = "{policy}"\nint2 resolution = (96, 96)', f"ortho_{policy}", frame=2,
        prims='over "World"\n{\n over "cam"\n {\n token projection = "orthographic"\n float horizontalAperture = 160\n float verticalAperture = 80\n }\n}\n')
    check(f"orthographic {policy}, 96x96", img, policy, ortho=True)
print("M06_aspect_conform OK")
