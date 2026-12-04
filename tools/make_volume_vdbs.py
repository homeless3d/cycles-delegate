# hython tools/make_volume_vdbs.py  -- writes the test VDB files of the M05 scenes.
# Houdini ships no pyopenvdb, so the grids are made with SOPs and saved as .vdb through a ROP.
import os
import hou

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")


def fog(geo, source, name, voxel, expr=None):
    node = geo.createNode("vdbfrompolygons")
    node.setInput(0, source)
    node.parm("voxelsize").set(voxel)
    node.parm("builddistance").set(0)
    node.parm("buildfog").set(1)
    node.parm("fogname").set(name)
    node.parm("fillinterior").set(1)
    out = node
    if expr:
        wr = geo.createNode("volumewrangle")
        wr.setInput(0, node)
        wr.parm("snippet").set(expr)
        out = wr
    return out


def write(path, build):
    geo = hou.node("/obj").createNode("geo")
    nodes = build(geo)
    merge = geo.createNode("merge")
    for i, n in enumerate(nodes):
        merge.setInput(i, n)
    rop = geo.createNode("rop_geometry")
    rop.setInput(0, merge)
    rop.parm("sopoutput").set(os.path.abspath(path))
    rop.render()
    geo.destroy()


def box_density(geo):
    # Density 1 in the voxels with |x|,|y|,|z| < 0.95 and 0 elsewhere: with trilinear filtering the
    # ramp between the last full voxel (0.9) and the first empty one (1.0) puts the edge at 0.95,
    # so a ray through the middle crosses 1.9 units of density 1.
    box = geo.createNode("box")
    for p in ("sizex", "sizey", "sizez"):
        box.parm(p).set(2)
    return [fog(geo, box, "density", 0.1,
                "@density = max(max(abs(@P.x), abs(@P.y)), abs(@P.z)) < 0.95 ? 1.0 : 0.0;")]


def fire(geo):
    sph = geo.createNode("sphere")
    sph.parm("type").set(2)  # polygon mesh
    sph.parmTuple("rad").set((1, 1, 1))
    return [
        fog(geo, sph, "density", 0.05),
        fog(geo, sph, "temperature", 0.05, "@temperature *= 2.0;"),
        fog(geo, sph, "flame", 0.05),
    ]


def sdf(geo):
    sph = geo.createNode("sphere")
    sph.parm("type").set(2)
    sph.parmTuple("rad").set((1, 1, 1))
    sph.parm("rows").set(60)
    sph.parm("cols").set(120)
    node = geo.createNode("vdbfrompolygons")
    node.setInput(0, sph)
    node.parm("voxelsize").set(0.05)
    node.parm("builddistance").set(1)
    node.parm("distancename").set("surface")
    node.parm("buildfog").set(0)
    return [node]


def moving_box(geo, density="1.0", velx="48.0"):
    # A box of density 1 (|x|,|y|,|z| < 0.45, voxel 0.05) and a "vel" vector grid of (48, 0, 0) units per second (2 per
    # frame at 24 fps) that is defined well outside the box (|x|,|y|,|z| < 2.4, voxel 0.25): Cycles advects the
    # lookup position by the velocity found there, so the field must reach where the blur goes
    box = geo.createNode("box")
    for p in ("sizex", "sizey", "sizez"):
        box.parm(p).set(1)
    dens = fog(geo, box, "density", 0.05,
               f"@density = max(max(abs(@P.x), abs(@P.y)), abs(@P.z)) < 0.45 ? {density} : 0.0;")
    wide = geo.createNode("box")
    for p in ("sizex", "sizey", "sizez"):
        wide.parm(p).set(5)
    comps = [fog(geo, wide, name, 0.25, f"@{name} = max(max(abs(@P.x), abs(@P.y)), abs(@P.z)) < 2.4 ? {value} : 0.0;")
             for name, value in (("velx", velx), ("vely", 0.0), ("velz", 0.0))]
    merge = geo.createNode("merge")
    for i, c in enumerate(comps):
        merge.setInput(i, c)
    vec = geo.createNode("vdbvectormerge")
    vec.setInput(0, merge)
    vec.parm("merge_name").set("vel")
    vec.parm("usexname").set(0)
    for parm, name in (("xgroup", "velx"), ("ygroup", "vely"), ("zgroup", "velz")):
        vec.parm(parm).set("@name=" + name)
    vec.parm("remove_sources").set(1)
    return [dens, vec]


def houdini_volume(path):
    """A native Houdini volume "density" (16 voxels per side, 1 inside) saved as .bgeo.sc: what a HoudiniFieldAsset points to."""
    geo = hou.node("/obj").createNode("geo")
    vol = geo.createNode("volume")
    vol.parm("initialval1").set(1)
    vol.parm("name").set("density")
    for p in ("sizex", "sizey", "sizez"):
        vol.parm(p).set(1)
    for p in ("divsx", "divsy", "divsz"):
        vol.parm(p).set(16)
    vol.parm("dimensionsource1").set(1) if False else None
    rop = geo.createNode("rop_geometry")
    rop.setInput(0, vol)
    rop.parm("sopoutput").set(os.path.abspath(path))
    rop.render()
    geo.destroy()


def houdini_velocity(path):
    """The moving box of moving.vdb as native Houdini volumes: density (1 inside |x|,|y|,|z| < 0.45, voxel 0.05) and the
    vector volume vel (48, 0, 0), which Houdini saves as three volumes vel.x, vel.y, vel.z, over |x|,|y|,|z| < 2.5 (voxel 0.25)."""
    geo = hou.node("/obj").createNode("geo")
    dens = geo.createNode("volume")
    dens.parm("name").set("density")
    for p in ("sizex", "sizey", "sizez"):
        dens.parm(p).set(1)
    dens.parm("samplediv").set(20)  # voxel 0.05
    wr = geo.createNode("volumewrangle")
    wr.setInput(0, dens)
    wr.parm("snippet").set("@density = max(max(abs(@P.x), abs(@P.y)), abs(@P.z)) < 0.45 ? 1.0 : 0.0;")
    vel = geo.createNode("volume")
    vel.parm("name").set("vel")
    vel.parm("rank").set(1)  # vector
    vel.parm("initialval1").set(48.0)
    for p in ("sizex", "sizey", "sizez"):
        vel.parm(p).set(5)
    vel.parm("samplediv").set(20)  # voxel 0.25
    merge = geo.createNode("merge")
    merge.setInput(0, wr)
    merge.setInput(1, vel)
    rop = geo.createNode("rop_geometry")
    rop.setInput(0, merge)
    rop.parm("sopoutput").set(os.path.abspath(path))
    rop.render()
    geo.destroy()


houdini_volume_path = os.path.join(ROOT, "M05_houdini_field", "density.bgeo.sc")
import sys
everything = {"M05_vdb_density/box.vdb": box_density, "M05_vdb_fire/fire.vdb": fire, "M05_vdb_sdf/sphere_sdf.vdb": sdf,
              "M05_vdb_velocity/moving.vdb": moving_box,
              # M06_motionblur_volume: the moving box with a density ramp along x (0.2 to 1), and with a velocity sheared in y
              "M06_motionblur_volume/ramp.vdb": lambda geo: moving_box(geo, density="0.2 + 0.8 * (@P.x + 0.45) / 0.9"),
              "M06_motionblur_volume/shear.vdb": lambda geo: moving_box(geo, velx="48.0 * @P.y / 0.45")}
if len(sys.argv) >= 2 and "M05_houdini_field/density.bgeo.sc" in sys.argv[1:]:
    os.makedirs(os.path.dirname(houdini_volume_path), exist_ok=True)
    houdini_volume(houdini_volume_path)
if len(sys.argv) >= 2 and "M05_houdini_velocity/moving.bgeo.sc" in sys.argv[1:]:
    os.makedirs(os.path.join(ROOT, "M05_houdini_velocity"), exist_ok=True)
    houdini_velocity(os.path.join(ROOT, "M05_houdini_velocity", "moving.bgeo.sc"))
for name, build in everything.items():
    if len(sys.argv) < 2 or name in sys.argv[1:]:
        write(os.path.join(ROOT, name), build)
print("done")
