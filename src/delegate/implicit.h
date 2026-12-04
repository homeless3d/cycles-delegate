#pragma once

#include "delegate/meshObject.h"

#include <pxr/imaging/hd/rprim.h>

PXR_NAMESPACE_OPEN_SCOPE

/// USD implicit surfaces (sphere, cube, cone, cylinder, capsule, plane), tessellated with USD's
/// own canonical meshes so shapes match other Hydra renderers.
class HdHouCyclesImplicit final : public HdRprim {
 public:
  HdHouCyclesImplicit(SdfPath const &id, TfToken const &type) : HdRprim(id), _type(type) {}

  static bool isImplicitType(TfToken const &type);
  static TfTokenVector const &supportedTypes();

  HdDirtyBits GetInitialDirtyBitsMask() const override;
  void Sync(HdSceneDelegate *delegate,
            HdRenderParam *renderParam,
            HdDirtyBits *dirtyBits,
            TfToken const &reprToken) override;
  void Finalize(HdRenderParam *renderParam) override;
  TfTokenVector const &GetBuiltinPrimvarNames() const override;

 protected:
  HdDirtyBits _PropagateDirtyBits(HdDirtyBits bits) const override { return bits; }
  void _InitRepr(TfToken const &reprToken, HdDirtyBits *dirtyBits) override {}

 private:
  TfToken _type;
  HdHouCyclesMeshObject _geometry;
};

PXR_NAMESPACE_CLOSE_SCOPE
