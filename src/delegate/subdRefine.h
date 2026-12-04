#pragma once

#include <pxr/base/gf/vec2f.h>
#include <pxr/base/gf/vec3f.h>
#include <pxr/base/gf/vec4f.h>
#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/meshTopology.h>
#include <pxr/imaging/pxOsd/refinerFactory.h>
#include <pxr/imaging/pxOsd/subdivTags.h>

#include <memory>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

/// A Catmull-Clark mesh refined uniformly on the CPU. Cycles dices subdivision surfaces at render
/// time and cannot move their vertices over the shutter, so a deforming one is refined here (once per
/// motion sample, with the same topology) and handed to Cycles as a plain mesh with motion steps.
class SubdRefiner {
 public:
  /// Refines `topology` (with `tags`: creases, corners, boundary rules) `level` times. `valid()` is
  /// false when OpenSubdiv rejects the topology.
  SubdRefiner(HdMeshTopology const &topology, PxOsdSubdivTags const &tags, int level);
  ~SubdRefiner();

  bool valid() const { return _refiner != nullptr; }
  int level() const { return _level; }

  /// The refined mesh: quads, no subdivision scheme, same orientation. Faces of holes are holes.
  HdMeshTopology const &topology() const { return _refined; }
  /// Refined face -> face of the original topology.
  std::vector<int> const &parentFace() const { return _parentFace; }

  /// Refined positions or vertex-interpolated primvar (a value per original point -> per refined point).
  VtVec3fArray vertex(VtVec3fArray const &values) const;
  VtVec2fArray vertex(VtVec2fArray const &values) const;
  VtVec4fArray vertex(VtVec4fArray const &values) const;
  /// Where the refined vertices go on the limit surface (OpenSubdiv's limit masks, creases and boundaries included): a vertex
  /// refined `level` times is a control point of the limit surface, not a point on it, and the mesh drawn from them is smaller
  /// than the surface Karma and Cycles' own dicing give. With `normals`, the limit normals too (empty when that fails):
  /// per vertex, or per corner of the refined faces (`cornerNormals`) when a crease is still sharp at this level, because the
  /// surface has a different normal on each side of it. `leftHanded` is the orientation of the topology.
  bool limit(VtVec3fArray const &values, VtVec3fArray *positions, VtVec3fArray *normals, bool leftHanded, bool *cornerNormals) const;
  /// Face-varying values (one per corner of the original) -> one per corner of the refined faces.
  VtVec3fArray faceVarying(VtVec3fArray const &values) const;
  VtVec2fArray faceVarying(VtVec2fArray const &values) const;
  VtVec4fArray faceVarying(VtVec4fArray const &values) const;
  /// Per-face values -> per-face values of the refined mesh (children repeat the parent's).
  template<class T> VtArray<T> uniform(VtArray<T> const &values) const
  {
    VtArray<T> out(_parentFace.size());
    for (size_t i = 0; i < _parentFace.size(); i++) {
      out[i] = size_t(_parentFace[i]) < values.size() ? values[size_t(_parentFace[i])] : T();
    }
    return out;
  }

  /// A level that keeps the refined mesh below about `maxFaces` quads (at least 1, at most `maxLevel`).
  static int automaticLevel(size_t faces, int maxLevel = 3, size_t maxFaces = 400000);

 private:
  template<class Vec> VtArray<Vec> refine(VtArray<Vec> const &values, bool faceVarying) const;

  PxOsdTopologyRefinerSharedPtr _refiner;
  int _level = 0;
  HdMeshTopology _refined;
  std::vector<int> _parentFace;
};

PXR_NAMESPACE_CLOSE_SCOPE
