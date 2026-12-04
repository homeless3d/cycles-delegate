# hython check: Cycles' mirrorball lens (cycles:camera:panorama_type, no Karma equivalent): spheres in the main directions
# The expected pixel of every sphere follows from the lens formula (tests/pano_common.py) and was
# measured against Karma's kma_physicallens with the same attributes.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import pano_common
pano_common.main("M06_pano_mirrorball")
