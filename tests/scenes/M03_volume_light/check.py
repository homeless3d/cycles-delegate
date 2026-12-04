# hython check: the fire volume of M05_vdb_fire (flame emission (2, 0.8, 0.2), absorption) with UsdLuxLightAPI, seen from above over
# a grey floor 2 units below. Karma 22 (256 spp, ring means, ring i = i <= r < i + 1 pixels):
#  - the volume itself looks as without LightAPI: rings 2..5 red = 1.264, 1.030, 0.829, 0.544 (green 0.4, blue 0.1 of that);
#  - the volume is a light: husk adds no headlight (the floor would be 0.38 everywhere) and the floor is lit orange by the
#    flame: far rings 9..14 red = 0.0241, 0.0211, 0.0193, 0.0164, 0.0149, 0.0134, green / red = 0.40 and blue / red = 0.10.
# Cycles has no light sampling for volume emission: the floor is lit by path tracing only (noisier, but physical). The floor has no
# material: Karma's default surface (0.4 x its displayColor 0.5). With it, Karma's volume light casts the emission alone (Karma / Cycles
# 1.05 over rings 9..14); the factor 0.5 used before only made up for the brighter default surface of the delegate's earlier versions.
# Far rings are within 20 % of Karma's (9..14: 0.0241 .. 0.0134), the camera view within 10 %.
# The light's colour and intensity scale what the volume casts, not what the camera sees: M03_volume_light_color.
# Karma 21 vs 22: Karma 21 renders this volume light about seven times brighter than 22 (ring 2 red 8.9, 22: 1.26). The table is Karma 22's; Cycles gives
# 1.28 on both versions.
import sys
import numpy as np
import OpenImageIO as oiio

img = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert img.shape[:2] == (32, 32), img.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
ring = lambda i, c: img[..., c][(r >= i) & (r < i + 1)].mean()
for i, want in zip(range(2, 6), (1.264, 1.030, 0.829, 0.544)):
    assert abs(ring(i, 0) - want) <= 0.1 * want, f"volume ring {i}: got {ring(i, 0):.3f}, Karma {want:.3f}"
far = [ring(i, 0) for i in range(9, 15)]
karma = [0.0241, 0.0211, 0.0193, 0.0164, 0.0149, 0.0134]
for got, want in zip(far, karma):
    assert abs(got - want) <= 0.2 * want, f"floor far from the volume: got {got:.4f}, Karma {want:.4f}"
g = np.mean([ring(i, 1) / ring(i, 0) for i in range(9, 15)])
b = np.mean([ring(i, 2) / ring(i, 0) for i in range(9, 15)])
assert abs(g - 0.40) < 0.05 and abs(b - 0.10) < 0.03, f"colour ratios g {g:.3f}, b {b:.3f}"
print("M03_volume_light OK")
