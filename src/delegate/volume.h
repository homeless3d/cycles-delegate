#pragma once

#include "delegate/objectSet.h"
#include "delegate/volumeSettings.h"

#include "delegate/material.h"

#include <pxr/imaging/hd/volume.h>

namespace ccl {
class Geometry;
class Shader;
class Volume;
}

PXR_NAMESPACE_OPEN_SCOPE

/// UsdVolVolume: a ccl::Volume whose voxel attributes are the OpenVDB grids of the prim's fields
/// (density, color, flame, heat, temperature, velocity; other names stay available to shaders as
/// named attributes). The shader comes from the bound material's volume terminal; without one,
/// a default density-driven smoke shader is used. Fields that are signed distance fields are
/// meshed into a surface instead (Karma's "direct VDB iso surface").
class HdHouCyclesVolume final : public HdVolume {
 public:
  explicit HdHouCyclesVolume(SdfPath const &id) : HdVolume(id) {}

  HdDirtyBits GetInitialDirtyBitsMask() const override;
  void Sync(HdSceneDelegate *delegate,
            HdRenderParam *renderParam,
            HdDirtyBits *dirtyBits,
            TfToken const &reprToken) override;
  void Finalize(HdRenderParam *renderParam) override;

 protected:
  HdDirtyBits _PropagateDirtyBits(HdDirtyBits bits) const override { return bits; }
  void _InitRepr(TfToken const &, HdDirtyBits *) override {}

 private:
  ccl::Geometry *_geometry = nullptr;  // ccl::Volume, or ccl::Mesh for a level set
  bool _isSurface = false;
  HdHouCyclesObjectSet _objects;
  ccl::Shader *_material = nullptr;
  HdHouCyclesMaterial *_materialObj = nullptr;
  bool _usesLightShader = false;  // _material is a copy of the material's shader that holds this volume light
  LightOverlay _lightOverlay;
  bool _materialHasVolume = false;
  VolumeSettings _settings;
  bool _settingsRead = false;
  GfVec3f _blurState{0.f};  // the velocity blur last applied: shutter open and close in seconds, 1 for Karma's way
  // The user step (a voxel / step rate, object space) is given to Cycles in world space: Cycles' object-space volumes
  // would also scale the density by the object's transform, which Karma does not do (squashed slabs absorbed 1.2 times)
  GfMatrix4d _xform{1.0};
  double _metersPerUnit = 1.0;
  float _objectStep = 0.f;
  float worldStep() const;
};

PXR_NAMESPACE_CLOSE_SCOPE
