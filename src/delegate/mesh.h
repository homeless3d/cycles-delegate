#pragma once

#include "delegate/meshObject.h"

#include <pxr/imaging/hd/mesh.h>

#include <vector>

namespace ccl {
class Light;
}

PXR_NAMESPACE_OPEN_SCOPE

/// Triangulated mesh with transform and visibility. Primvars, subdivision, instancing and
/// materials arrive in M2/M4.
class HdHouCyclesMesh final : public HdMesh {
 public:
  explicit HdHouCyclesMesh(SdfPath const &id) : HdMesh(id) {}

  HdDirtyBits GetInitialDirtyBitsMask() const override;
  void Sync(HdSceneDelegate *delegate,
            HdRenderParam *renderParam,
            HdDirtyBits *dirtyBits,
            TfToken const &reprToken) override;
  void Finalize(HdRenderParam *renderParam) override;

 protected:
  HdDirtyBits _PropagateDirtyBits(HdDirtyBits bits) const override;
  void _InitRepr(TfToken const &reprToken, HdDirtyBits *dirtyBits) override {}

 private:
  void syncPortals(HdSceneDelegate *delegate, ccl::Scene *scene, double metersPerUnit, bool portal);

  HdHouCyclesMeshObject _geometry;
  bool _isPortal = false;  ///< Karma's Is Portal: the mesh itself is not drawn
  std::vector<ccl::Light *> _portals;  ///< Karma's Is Portal: a Cycles portal on each side of every planar rectangle (mesh.cpp)
};

PXR_NAMESPACE_CLOSE_SCOPE
