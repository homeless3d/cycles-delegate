#pragma once

#include "delegate/meshObject.h"
#include "delegate/motion.h"
#include "delegate/objectSet.h"
#include "delegate/primvars.h"

#include <pxr/imaging/hd/points.h>

namespace ccl {
class Scene;
class Shader;
class PointCloud;
}

PXR_NAMESPACE_OPEN_SCOPE

/// Points rendered as Cycles point cloud spheres, or as discs (camera-facing or oriented by `normals`)
/// when `primvars:karma:object:point_style` says so; `widths` are diameters.
class HdHouCyclesPoints final : public HdPoints {
 public:
  explicit HdHouCyclesPoints(SdfPath const &id) : HdPoints(id) {}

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
  /// Karma's "Render Points As": 0 discs, 1 spheres, 2 oriented discs.
  enum Style { Discs = 0, Spheres = 1, OrientedDiscs = 2 };
  void syncDiscs(HdSceneDelegate *delegate, HdRenderParam *renderParam, HdDirtyBits *dirtyBits);
  /// Fills _pointSamples from `points` samples or velocities; _points becomes the middle step.
  void samplePositions(HdSceneDelegate *delegate, HdHouCyclesSession const *session);
  /// Colours and generic primvars that change over the shutter, read at the time of the ray (core patch 0034): _colorSteps and
  /// GenericPrimvar::steps at uniform times; `colorName` is the colour primvar (displayColor, or the Karma Procedural's color).
  void samplePrimvarMotion(HdSceneDelegate *delegate, TfToken const &colorName, HdHouCyclesSession const *session);
  std::vector<VtVec3fArray> _colorSteps;
  bool _primvarAnimated = false;
  /// The Karma Procedural's `file` and `vdbiso` points as one mesh (rebuilt when `rebuild`), under the scene lock.
  void syncProcedural(HdSceneDelegate *delegate, HdRenderParam *renderParam, ccl::Scene *scene, HdDirtyBits dirtyBits,
                      bool rebuild);

  Style _style = Spheres;
  HdHouCyclesMeshObject _discs;  // the geometry when _style is not Spheres
  HdHouCyclesMeshObject _procedural;  // the Karma Procedural's `file` and `vdbiso` geometry (see points.cpp)
  ObjectInstances _instances;    // as the instancer reported them
  bool _baked = false;           // camera-facing discs of instances are built per instance, in world space
  ccl::PointCloud *_cloud = nullptr;
  HdHouCyclesObjectSet _objects;
  std::vector<GenericPrimvar> _primvars;
  ccl::Shader *_material = nullptr;
  VtVec3fArray _points;
  TimeSamples<VtVec3fArray> _pointSamples;  // positions over the shutter (the middle one is _points)
  TimeSamples<VtFloatArray> _widthSamples;  // `widths` over the shutter: Karma blurs the radius of points
  VtValue _widths;
  float _widthScale = 1.f;  // Karma's Width Scale object property
  bool _karmaProcedural = false;  // the Karma Procedural LOP's points: spheres of `radius` and `color` (see points.cpp)
  VtVec3fArray _colors;
  HdInterpolation _colorsInterpolation = HdInterpolationConstant;
  HdInterpolation _widthsInterpolation = HdInterpolationConstant;
};

PXR_NAMESPACE_CLOSE_SCOPE
