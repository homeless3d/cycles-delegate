#!/usr/bin/env bash
# Prints pixels of an EXR: tools/pxl.sh <hfs> file.exr x,y [x,y ...]   (debug helper)
HFS=$1; shift; cd "$HFS"; set +u; source ./houdini_setup >/dev/null; cd - >/dev/null
hython -c "
import sys, OpenImageIO as oiio
img = oiio.ImageBuf(sys.argv[1]); s = img.spec()
print(s.width, s.height, s.nchannels)
for a in sys.argv[2:]:
    xy = tuple(map(int, a.split(',')))
    print(xy, [round(v, 4) for v in img.getpixel(*xy)])
" "$@"
