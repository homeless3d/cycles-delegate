// SPDX-License-Identifier: Apache-2.0
#pragma once

/// C interface of hdHouCyclesGeo, the helper library that reads the volumes of Houdini geometry (.bgeo, .bgeo.sc, .geo, .bgeo.gz,
/// .vdb through Houdini's own translator, and op: paths of SOP geometry that lives in the session) with the HDK.
/// It is a separate shared object because the HDK headers need Houdini's own compile flags (C++ standard, defines) that the
/// delegate does not use; the delegate loads it with dlopen and calls the functions below (field.cpp; the meshes: points.cpp).
extern "C" {

struct HouVolume {
  int res[3];           // voxels in x, y and z of `data`
  double xform[16];     // row-major: index (voxel centre) -> position in the space of the geometry, as a row-vector matrix
  float *data;          // res[0] * res[1] * res[2] * components floats, x fastest; freed by hou_volume_free. Null when the
                        // voxels came through the sink (a sparse OpenVDB primitive)
  int components;       // 1, or 3 for a vector OpenVDB primitive
  int levelSet;         // an OpenVDB primitive of class level set
  float background[3];  // value of the inactive voxels
  char error[256];      // set when the function returns 0
};

/// Receives the active voxels and tiles (min..max inclusive) of a sparse primitive; `value` has `components` floats.
typedef void (*HouVoxelSink)(void *user, int const min[3], int const max[3], float const *value);

/// Reads one volume or OpenVDB primitive of the file. `index` is the number of the primitive in the file, which is what Solaris
/// writes in fieldIndex and what Karma reads:
///   - the primitive numbered `index`, when it is a volume and it is called `name` (or `name` is empty);
///   - otherwise the `index`-th volume called `name` (the USD schema's meaning), or the first one when there are fewer;
///   - otherwise, with no volume of that name, the primitive numbered `index` whatever its name (as Karma).
/// Returns 1 on success. The header of `out` is filled before the sink is called.
int hou_volume_read(char const *path, char const *name, int index, HouVolume *out, HouVoxelSink sink, void *user);
void hou_volume_free(HouVolume *volume);

/// Polygons of a geometry file, for the Karma Procedural LOP's `file` and `vdbiso` (points.cpp). Faces are counter-clockwise
/// seen from the front (USD's right handed); `normals` has one normal per face corner: the file's N (point or vertex), else
/// the face's own normal (flat, as Karma shades polygons without N), and for iso-surfaces the surface's smooth normal.
struct HouMesh {
  int numPoints;
  float *points;   // 3 per point, in the space of the file
  int numFaces;
  int *counts;     // corners per face
  int numCorners;
  int *indices;    // point of each corner
  float *normals;  // 3 per corner
  char error[256];
};

/// isoSurface 0 (`file`): every polygon of the file (polygon soups, quadrics and surfaces converted, packed primitives unpacked),
/// plus the iso-surface (iso-value 0) of each level-set OpenVDB primitive. isoSurface 1 (`vdbiso`): the iso-surface of the first
/// OpenVDB primitive only, which must be a level set. Returns 1 on success.
int hou_mesh_read(char const *path, int isoSurface, HouMesh *out);
void hou_mesh_free(HouMesh *mesh);

}
