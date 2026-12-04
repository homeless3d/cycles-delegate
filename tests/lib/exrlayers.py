"""Reads the layers husk writes for a render product with several render vars (hython).

husk writes one EXR sub-image per render var, named like the var (`driver:parameters:aov:name`)."""
import numpy as np
import OpenImageIO as oiio


def read_layers(path):
    """{name: float32 array (height, width, channels)} and {name: channel names}."""
    inp = oiio.ImageInput.open(path)
    assert inp is not None, f"cannot open {path}: {oiio.geterror()}"
    layers, channels = {}, {}
    index = 0
    while inp.seek_subimage(index, 0):
        spec = inp.spec()
        name = spec.get_string_attribute("name", "") or f"subimage{index}"
        # integer images (husk's `int` format) are read as they are, not normalised to 0..1
        kind = oiio.UINT if str(spec.format) in ("uint", "int") else oiio.FLOAT
        layers[name] = np.array(inp.read_image(kind)).reshape(spec.height, spec.width, spec.nchannels)
        channels[name] = list(spec.channelnames)
        index += 1
    inp.close()
    return layers, channels


def formats(path):
    """{name: pixel format as a string} per sub-image."""
    inp = oiio.ImageInput.open(path)
    out, index = {}, 0
    while inp.seek_subimage(index, 0):
        spec = inp.spec()
        out[spec.get_string_attribute("name", "")] = str(spec.format)
        index += 1
    return out


def header(path):
    """Attributes of the first sub-image as a dict of strings."""
    spec = oiio.ImageInput.open(path).spec()
    return {a.name: str(a.value) for a in spec.extra_attribs}
