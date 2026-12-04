# hython check: cycles:gpus. "all" renders on every GPU together, "first" and an index on one, and a list of two on two; a bad
# index warns and falls back. Same image as the husk render on the CPU (Karma 0.4719 at (16, 16), 7 %).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import gpu
import variant

gpu.skip_without_gpu("M08_gpu_multi")
here = os.path.dirname(os.path.abspath(__file__))
names = gpu.gpu_names()


def render(tag, lines):
    img, meta, out = variant.render(here, lines, tag)
    got = img.getpixel(16, 16)[:3]
    assert all(abs(g - 0.4719) <= 0.07 * 0.4719 for g in got), (tag, got)
    print(tag, meta["device"], f"peak {meta.get('peakMemory', 0) / 1e6:.0f} MB")
    print(out[-200:] if "warning" in out else "", end="")
    return meta["device"], out, meta


for backend in gpu.backends():
    device, _, meta = render(backend + "_first", f'string cycles:device = "{backend}"\nstring cycles:gpus = "first"')
    assert "multi" not in device.lower() and names[0] in device, device
    assert meta["peakMemory"] > 0
    device, _, _ = render(backend + "_all", f'string cycles:device = "{backend}"')
    if len(names) > 1:
        assert "multi" in device.lower() and all(n in device for n in names), device
        device, _, _ = render(backend + "_list", f'string cycles:device = "{backend}"\nstring cycles:gpus = "1,0"')
        assert "multi" in device.lower(), device
        device, _, _ = render(backend + "_second", f'string cycles:device = "{backend}"\nstring cycles:gpus = "1"')
        assert names[1] in device, device
    device, out, _ = render(backend + "_bad", f'string cycles:device = "{backend}"\nstring cycles:gpus = "9"')
    assert "NVIDIA" not in device and "no device '9'" in out and "not available" in out, (device, out[-300:])
print("M08_gpu_multi OK")
