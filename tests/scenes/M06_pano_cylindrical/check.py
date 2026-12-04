# hython check: Karma 22 lens 'cylindrical' (longitude to the right, camera direction a quarter in, y = 5 W tan(latitude) px, so spheres are tall strips; Karma 21 differs) on a 3:2 frame
# The expected pixel of every sphere follows from the lens formula (tests/pano_common.py) and was
# measured against Karma's kma_physicallens with the same attributes.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import pano_common
pano_common.main("M06_pano_cylindrical")
