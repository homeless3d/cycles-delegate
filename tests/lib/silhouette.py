"""Silhouette checks against Karma for scenes of objects laid out along X (16 px/unit).

`karma_areas` are pixel sums of the alpha channel in a window of 2 * `half` (72) px around each object centre (units), measured with Karma 22
(Karma 21 agrees within 1 %). Karma's alpha is about one pixel wider on the right and top edges, so Cycles' exact coverage
comes out 7 to 10 % smaller and never bigger; an object that was subdivided where Karma does not (or the other way round)
moves the area far more than that."""


def area(img, cx, half=36):
    x0 = int(img.spec().width / 2 + cx * 16) - half
    return sum(img.getpixel(x, y)[3] for x in range(max(x0, 0), min(x0 + 2 * half, img.spec().width)) for y in range(img.spec().height))


def check_areas(img, centres, karma_areas, low=0.85, half=36):
    for cx, want in zip(centres, karma_areas):
        got = area(img, cx, half)
        assert low * want < got <= 1.001 * want, f"object at {cx}: alpha area {got:.0f}, Karma {want}"


def check_corners(img, cx, half_x, half_y, cy=0.0):
    """The four corners of the rectangle centred at (cx, cy) are covered (a subdivided corner would be rounded off)."""
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = int(img.spec().width / 2 + (cx + sx * (half_x - 0.05)) * 16), int(img.spec().height / 2 - (cy + sy * (half_y - 0.05)) * 16)
            assert img.getpixel(x, y)[3] > 0.99, f"object at {cx}: corner ({sx}, {sy}) is not covered (rounded off?)"
