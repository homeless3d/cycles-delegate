# hython check: coincident surfaces under a dome (core patch 0053, the internal QA notes). The central quarter of
# each of the four columns: a black square in the floor's plane (hidden) and a copy of the floor in its plane leave the floor at
# its albedo, 0.5 (a coincident surface is the same surface; Cycles without the patch: 0.0), a black square 1 unit above it
# still occludes (closed form 0.0002), the open floor is 0.5. Within 2 % (the open columns) and below 0.005 (the occluded one).
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (50, 200), a.shape
lum = a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722
cols = [float(lum[13:38, c * 50 + 13:c * 50 + 38].mean()) for c in range(4)]
for name, c in (("coincident black square", 0), ("coincident copy", 1), ("open floor", 3)):
    assert abs(cols[c] / 0.5 - 1) <= 0.02, f"{name}: {cols[c]:.4f} against 0.5 (columns {cols})"
assert cols[2] < 0.005, f"the square 1 unit above must still occlude: {cols[2]:.4f} (columns {cols})"
print("M09_coincident_surfaces OK", [round(c, 4) for c in cols])
