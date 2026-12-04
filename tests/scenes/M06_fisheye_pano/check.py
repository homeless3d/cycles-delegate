# hython check: Karma lens 'polar_equidistant' (r = f theta, 180 degrees across the width): spheres at 0, 30 (45 deg round), 45 (right), 45 (up), 80 (left), 60 (down) degrees off the axis
# The expected pixel of every sphere follows from the lens formula (tests/pano_common.py) and was
# measured against Karma's kma_physicallens with the same attributes.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import pano_common
pano_common.main("M06_fisheye_pano")
