# hython check: the ridge of the instanced plane over the far edge of its band. The plane spans about columns 54..202; the
# ridge (u 0.49..0.51) stands near column 128, about 20 px above the far edge and 5 px wide when the mesh is diced for the
# instance's own distance from the camera.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
w, h = img.spec().width, img.spec().height
assert (w, h) == (256, 128)


def top(x):
    for y in range(h):
        if img.getpixel(x, y)[3] > 0.5:
            return y
    return h


flat = sorted(top(x) for x in list(range(80, 112)) + list(range(146, 178)))
edge = flat[len(flat) // 2]
assert edge < h, "the plane is there"
tops = [top(x) for x in range(114, 143)]
lift = edge - min(tops)
width = sum(1 for t in tops if edge - t >= max(lift / 2, 1)) if lift > 0 else 0
print(f"far edge row {edge}, ridge lift {lift} px, width at half height {width} px")
assert lift >= 12, f"the ridge rises {lift} px above the plane, expected about 20"
assert width <= 6, f"the ridge is {width} px wide at half its height, expected about 5 (diced for the instance)"
print("M04_dicing_instances OK")
