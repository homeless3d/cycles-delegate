# hython check: the shape of the out of focus highlight (bokeh). An emitter 16 cm across, 500 cm from a 50 mm f/0.5 camera focused at 50 cm
# (a centimetre stage), blurs to a disc on 128 x 128: D (f / F) |d - F| / d = 9 mm on the sensor, 32 px at 3.56 px/mm (Cycles' thin lens is a pinhole
# with an offset origin, so the scale is f / F). cycles:camera:blades makes the aperture a regular polygon with its vertices on the circle, so
# the outline of the highlight has as many lobes as blades, and an area N / (2 pi) sin(2 pi / N) of the disc's (a little more: the emitter's own
# image, 5 px, rounds the corners). blades_rotation turns the lobes by that angle, aperture_ratio stretches the highlight.
# Karma 22, same scene, plain camera: 35.1 px at half its plateau. Its highlight is flat at the emitter's radiance and reaches half of the emitter's
# image further (the difference is 1.5 px with an emitter of 3 px, 3 px with one of 6), so the scale agrees; focused at 20 and 30 cm too
# (25.8 and 31.8 px against 22.3 and 28.7), which excludes the f / (F - f) of a real thin lens (28 and 33 px before that half image).
# A polygonal bokeh cannot be compared: with a kma_physicallens bound (the only way to ask Karma for one) it rendered the
# scene without any depth of field, whatever fstop / focus / focal were set on the lens.
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant

BINS = 72


def highlight(img):
    """The image after a 5 x 5 average, its threshold (half of the plateau), the pixels above it and their centroid."""
    w, h = img.spec().width, img.spec().height
    px = [[img.getpixel(x, y)[0] for x in range(w)] for y in range(h)]
    sm = {(x, y): sum(px[y + j][x + i] for i in range(-2, 3) for j in range(-2, 3)) / 25 for x in range(2, w - 2) for y in range(2, h - 2)}
    plateau = sorted(sm.values())[-300]  # well inside the (about 1000 pixels of) highlight
    pts = [(x + 0.5, y + 0.5) for (x, y), v in sm.items() if v > 0.5 * plateau]
    return (sm, 0.5 * plateau, pts), (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def outline(blob, c):
    """Radius of the outline at BINS angles (counter-clockwise from +x, y up): coming from outside, where the image first passes the threshold."""
    sm, threshold, _ = blob
    r = []
    for i in range(BINS):
        a = math.radians((i + 0.5) * 360 / BINS)
        d = 40.0
        while d > 0:
            x, y = c[0] + d * math.cos(a) - 0.5, c[1] - d * math.sin(a) - 0.5
            if sm.get((int(round(x)), int(round(y))), 0.0) > threshold:
                break
            d -= 0.25
        r.append(d)
    return [(r[i - 1] + 2 * r[i] + r[(i + 1) % BINS]) / 4 for i in range(BINS)]


def lobes(r):
    """Angles (degrees) of the local maxima that stand out of the outline."""
    mean = sum(r) / BINS
    out = []
    for i in range(BINS):
        window = [r[(i + k) % BINS] for k in range(-4, 5)]
        if r[i] == max(window) and r[i] > mean + 0.25 * (max(r) - min(r)):
            if not out or (i * 360 / BINS - out[-1]) > 20:
                out.append(i * 360 / BINS + 180 / BINS)
    return out


def render(tag, lines):
    img, _, _ = variant.render(HERE, lines, tag)
    return highlight(img)


def area(blob):
    return len(blob[2])


disc, centre = highlight(oiio.ImageBuf(sys.argv[1]))
disc_area = area(disc)
diameter = 2 * math.sqrt(disc_area / math.pi)
print(f"round aperture: area {disc_area} px, diameter {diameter:.1f} px, centre {centre[0]:.1f}, {centre[1]:.1f}")
assert 29 <= diameter <= 35 and abs(centre[0] - 64) < 1 and abs(centre[1] - 64) < 1
r = outline(disc, centre)
print(f"   outline radius {min(r):.1f} .. {max(r):.1f} px")
assert max(r) - min(r) < 2.5, "the round aperture has a lobed outline"

for n in (5, 6):
    blob, c = render(f"blades{n}", f"int cycles:camera:blades = {n}")
    ratio = area(blob) / disc_area
    ideal = n / (2 * math.pi) * math.sin(2 * math.pi / n)
    found = lobes(outline(blob, c))
    print(f"{n} blades: area {ratio:.3f} of the disc (a sharp regular polygon: {ideal:.3f}), {len(found)} lobes at {found}")
    assert ideal - 0.05 <= ratio <= ideal + 0.08, f"{n} blades: area ratio {ratio:.3f}"
    assert len(found) == n, f"{n} blades: {len(found)} lobes in the outline"
    gaps = [(found[(i + 1) % n] - found[i]) % 360 for i in range(n)]
    assert all(abs(g - 360 / n) < 18 for g in gaps), f"{n} blades: lobes not evenly spaced {gaps}"


def phase(blob, c, n):
    """Mean angle of the lobes modulo the angle between them (circular mean)."""
    period = 360.0 / n
    a = [math.radians(x % period / period * 360) for x in lobes(outline(blob, c))]
    return math.degrees(math.atan2(sum(math.sin(v) for v in a), sum(math.cos(v) for v in a))) / 360 * period


p0 = phase(*render("blades6_rot0", "int cycles:camera:blades = 6\ndouble cycles:camera:blades_rotation = 0"), 6)
for degrees in (10, 25):
    p = phase(*render(f"blades6_rot{degrees}", f"int cycles:camera:blades = 6\ndouble cycles:camera:blades_rotation = {degrees}"), 6)
    shift = (p - p0) % 60
    print(f"blades_rotation {degrees}: the lobes turn by {shift:.1f} degrees")
    assert abs(shift - degrees) < 8 or abs(shift - degrees - 60) < 8 or abs(shift - degrees + 60) < 8, f"rotation {degrees} turned the lobes by {shift:.1f}"

blob, c = render("ratio2", "double cycles:camera:aperture_ratio = 2")
pts = blob[2]
wide = max(p[0] for p in pts) - min(p[0] for p in pts)
tall = max(p[1] for p in pts) - min(p[1] for p in pts)
print(f"aperture_ratio 2: {wide:.1f} px wide, {tall:.1f} px tall")
assert abs(wide - tall) > 0.25 * max(wide, tall), "aperture_ratio did not stretch the highlight"
print("M06_bokeh OK")
