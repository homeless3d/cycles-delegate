"""Compare a render with values recorded from Karma, block by block (hython).

    ref = karmaref.Reference(scene_dir)
    ref.check("tag", pixels)         # pixels: H x W x channels
    ref.finish()

With RENDERER set (RENDERER=BRAY_HdKarma tests/run_test.sh <scene> /opt/hfs22.0) it records karma.json in the scene instead of
comparing. The blocks average out the noise and the pixel filter, which are not what these checks are about.
"""
import json
import os

import numpy as np


class Reference:
    def __init__(self, scene_dir, block=16, mean=0.012, largest=0.12):
        self.path = os.path.join(scene_dir, "karma.json")
        self.block, self.mean, self.largest = block, mean, largest
        self.recording = os.environ.get("RENDERER", "HdHouCyclesPlugin") != "HdHouCyclesPlugin"
        self.values = {} if self.recording else json.load(open(self.path))

    @property
    def renderer(self):
        return os.environ.get("RENDERER", "HdHouCyclesPlugin")

    def blocks(self, pixels):
        h, w = pixels.shape[:2]
        n = self.block
        return pixels[: h // n * n, : w // n * n].reshape(h // n, n, w // n, n, -1).mean(axis=(1, 3))

    def check(self, tag, pixels, mean=None, largest=None):
        got = self.blocks(pixels)
        if self.recording:
            self.values[tag] = np.round(got, 3).tolist()
            return
        difference = np.abs(got - np.array(self.values[tag]))
        print(f"{tag}: mean {difference.mean():.4f}, largest block {difference.max():.3f}")
        assert difference.mean() <= (self.mean if mean is None else mean), tag
        assert difference.max() <= (self.largest if largest is None else largest), tag

    def finish(self):
        if self.recording:
            json.dump(self.values, open(self.path, "w"))
            print("wrote", self.path)
