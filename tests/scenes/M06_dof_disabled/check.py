# hython check: same scene as M06_dof with the disableDepthOfField render setting (husk forwards it):
# every bar stays pin sharp.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
row = [img.getpixel(x, 64)[3] for x in range(128)]
for name, lo, hi in (("near", 8, 40), ("focus", 50, 80), ("far", 96, 120)):
    cols = [x for x in range(lo, hi) if row[x] > 0.02]
    assert 1 <= len(cols) <= 3, f"{name} bar spans {len(cols)} px with depth of field disabled"
print("M06_dof_disabled OK")
