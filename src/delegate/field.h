#pragma once

#include "scene/image.h"

#include <openvdb/Grid.h>

#include <string>
#include <vector>

#include <pxr/base/gf/vec3f.h>
#include <pxr/imaging/hd/field.h>

namespace ccl {
class Scene;
}

PXR_NAMESPACE_OPEN_SCOPE

/// One grid of an OpenVDB file (UsdVolOpenVDBAsset). Loaded through Cycles' image manager, so the
/// volume prims that reference it only keep the image handle.
class HdHouCyclesField final : public HdField {
 public:
  HdHouCyclesField(SdfPath const &id, TfToken const &typeId) : HdField(id), _houdiniAsset(typeId == supportedTypes()[1]) {}

  /// Bprim type names handled: UsdVolOpenVDBAsset and Houdini's HoudiniFieldAsset (a volume or OpenVDB primitive of a .bgeo /
  /// .bgeo.sc / .geo / .vdb file or of an op: path, read by the HDK helper hdHouCyclesGeo.so).
  static TfTokenVector const &supportedTypes()
  {
    static const TfTokenVector types = {TfToken("openvdbAsset"), TfToken("houdiniFieldAsset")};
    return types;
  }

  HdDirtyBits GetInitialDirtyBitsMask() const override { return DirtyParams; }
  void Sync(HdSceneDelegate *delegate, HdRenderParam *renderParam, HdDirtyBits *dirtyBits) override;

  ccl::ImageHandle const &imageHandle() const { return _handle; }
  /// The same grid sampled at the closest voxel (Karma's point volume filter), loaded on first use.
  ccl::ImageHandle const &closestHandle(ccl::Scene *scene);
  /// The three scalar grids of a vector field (Houdini stores a vector volume as `vel.x`, `vel.y`, `vel.z`) as one
  /// three-channel image; empty when one of them did not load.
  static ccl::ImageHandle vectorHandle(HdHouCyclesField const &x, HdHouCyclesField const &y, HdHouCyclesField const &z,
                                       std::string const &name, ccl::Scene *scene);
  /// Karma's velocity blur of a volume (measured on Karma 22, Lattice Deformation and Lookup Offset alike): every voxel of
  /// this scalar grid sweeps along `velocity` (in the grid's units per second) from the time `open` to `close` (seconds from
  /// the frame), and the grid keeps at each point the mean of the values that pass it over the times they are there, whatever
  /// the time of the ray.
  /// `velocity` is a vector grid or three scalar ones (x, y, z); empty when this grid or the velocity did not load.
  ccl::ImageHandle sweptHandle(std::vector<HdHouCyclesField const *> const &velocity, float open, float close, bool closest,
                               ccl::Scene *scene) const;
  /// Edge of a voxel in the grid's world units (0 if the grid did not load).
  double voxelSize() const { return _voxelSize; }
  /// Grid is a level set (signed distance field), not a density-like fog volume.
  bool isLevelSet() const { return _levelSet; }
  /// The loaded grid, null if it did not load.
  openvdb::GridBase::ConstPtr const &grid() const { return _grid; }

 private:
  ccl::ImageHandle _handle;
  openvdb::GridBase::ConstPtr _grid;  // for vectorHandle
  ccl::ImageHandle _closest;
  double _voxelSize = 0.0;
  bool _levelSet = false;
  std::string _filePath, _gridName;
  int _fieldIndex = 0;
  bool _houdiniAsset = false;
  bool _synced = false;
};

/// Polygons of a Houdini geometry file read by the HDK helper (hou_mesh_read): counter-clockwise faces, one normal per corner.
struct HoudiniMesh {
  std::vector<GfVec3f> points;
  std::vector<int> counts, indices;
  std::vector<GfVec3f> normals;
};
/// `isoSurface`: the iso-surface of the file's first OpenVDB primitive (Karma Procedural `vdbiso`) instead of all its polygons
/// and level sets (`file`). False with `error` set when the helper or the file cannot provide them.
bool readHoudiniMesh(std::string const &path, bool isoSurface, HoudiniMesh &mesh, std::string &error);

PXR_NAMESPACE_CLOSE_SCOPE
