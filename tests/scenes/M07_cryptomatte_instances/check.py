# hython check: the Cryptomatte names of instances, the manifest Karma 22 writes for this scene, exactly. All instances of a prototype share an id, as in Karma.
import json
import sys

import OpenImageIO as oiio

KARMA = {"/World/points/protos/box": "c7648c06", "/World/points/protos/ball": "67435555", "/World/native_a/s": "698ba035"}
image = oiio.ImageInput.open(sys.argv[1])
manifest = None
index = 0
while True:
    for attribute in image.spec().extra_attribs:
        if attribute.name.endswith("/manifest"):
            manifest = json.loads(attribute.value)
    index += 1
    if not image.seek_subimage(index, 0):
        break
assert manifest == KARMA, manifest
print("M07_cryptomatte_instances OK")
