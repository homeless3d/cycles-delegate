# hython check: Karma lens 'polar' (latitude-longitude, the camera direction at the left edge): small spheres at longitude/latitude (0,0), (90,0), (-90,0), (0,45), (180,0), (135,-30), (45, 60)
# The expected pixel of every sphere follows from the lens formula (tests/pano_common.py) and was
# measured against Karma's kma_physicallens with the same attributes.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import pano_common
pano_common.main("M06_equirect_pano")
