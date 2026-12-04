#pragma once

#include "delegate/meshObject.h"
#include "delegate/motion.h"
#include "delegate/objectSet.h"
#include "delegate/primvars.h"

#include <pxr/imaging/hd/basisCurves.h>

namespace ccl {
class Shader;
class Hair;
class PointCloud;
class Scene;
}

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;

/// Karma's Width Scale (`primvars:cycles:object:width_scale`, else `primvars:karma:object:width_scale`): a
/// factor on the width of curves and points. 1 when it is not authored.
float readWidthScale(HdRprim const &prim, HdSceneDelegate *delegate);

/// BasisCurves as Cycles hair. Cycles only knows Catmull-Rom curves through their keys, so every
/// basis is evaluated into a dense polyline of keys first. Linear curves are polylines as Karma draws
/// them, a sphere swept along straight segments: one Cycles curve per segment and a sphere on every
/// key (round joints and ends; ribbons get the same in their plane). Cubic curves end flat in both renderers.
class HdHouCyclesCurves final : public HdBasisCurves {
 public:
  /// `nurbs`: the prim is a UsdGeomNurbsCurves (Hydra `nurbsCurves`), tessellated into polylines first.
  explicit HdHouCyclesCurves(SdfPath const &id, bool nurbs = false) : HdBasisCurves(id), _nurbs(nurbs) {}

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
  enum class Form : char {
    Smooth,          // a curve through its keys, flat ends
    SmoothRoundEnds, // the same with round ends: NURBS curves of order above 2
    Polyline,        // straight segments, round joints and ends
  };
  /// The keys of all curves after evaluating their basis, one flat array per field.
  struct Keys {
    std::vector<int> counts;  // keys of each curve; 0 for a curve that has none
    std::vector<Form> form;   // per curve
    std::vector<GfVec3f> position;
    std::vector<float> radius;
    std::vector<GfVec3f> color;                  // only when the colour varies along or across the curves
    std::vector<std::vector<GfVec4f>> primvars;  // per generic primvar; empty for one stored per curve (perCurvePrimvar)
    std::vector<std::vector<GfVec3f>> motion;    // positions of every motion step but the middle one
  };
  /// A constant or uniform primvar of round curves that does not change over the shutter: Cycles keeps it per curve (or once),
  /// so it is not expanded to every key (a groom of millions of keys would hold 16 bytes per key and primvar for nothing).
  bool perCurvePrimvar(size_t m) const;
  /// `points` are the control points to evaluate. `positionsOnly` (a motion step) keeps positions, radii and the orientation of
  /// oriented ribbons, which `normals` replaces when given (that step's normals); colours and other primvars are skipped.
  void buildKeys(Keys &keys,
                 bool &varyingColor,
                 VtVec3fArray const &points,
                 bool positionsOnly,
                 VtVec3fArray const *normals = nullptr) const;

  /// Karma's "Render Curves As" (`primvars:karma:object:curve_style`): 0 flat ribbons that face the
  /// camera, 1 round curves (the default), 2 ribbons facing the `normals` primvar. Ribbons are
  /// triangle meshes: Cycles' own ribbon shape is chosen per scene and always faces the camera.
  enum Style { FlatRibbons = 0, Round = 1, OrientedRibbons = 2 };
  /// `motion`: the keys of every motion step but the middle one (`keys`), at _stepTimes; empty without deformation.
  /// `animated`: the points or normals have time samples, even if the shutter is closed.
  void buildRibbons(Keys const &keys,
                    std::vector<Keys> const &motion,
                    bool animated,
                    bool varyingColor,
                    SdfPath const &id,
                    HdSceneDelegate *delegate,
                    HdRenderParam *renderParam);
  /// The space a ribbon is built in: the prim's own (toWorld identity), or one instance's in world space.
  struct RibbonFrame {
    GfMatrix4d toWorld;
    float scale;
    GfVec3f eyeDirection;
    GfVec3d eyePosition;
  };
  struct RibbonMesh {
    VtVec3fArray points, normals, colors;
    VtIntArray counts, indices;
    std::vector<GenericPrimvar> generic;
  };
  /// The ribbon mesh of `keys` for every frame. `fixedTopology`: the same faces whatever the shape (for a ribbon that deforms:
  /// its joints always have both arcs, one of no angle, and arcs half a circle's sides). `attributes` false skips colours and
  /// primvars (a motion step).
  void ribbonMesh(Keys const &keys,
                  bool varyingColor,
                  std::vector<RibbonFrame> const &frames,
                  bool oriented,
                  bool bake,
                  bool orthographic,
                  bool fixedTopology,
                  bool attributes,
                  RibbonMesh &mesh) const;
  void destroyHair(HdHouCyclesSession *session, ccl::Scene *scene);
  /// Colours and generic primvars that change over the shutter, read at the time of the ray (core patch 0034): their values at
  /// uniform times (_colorSteps, GenericPrimvar::steps), sampled by samplePrimvarMotion, and the keys built from each step
  /// (primvarKeySteps: the colour of every key per step; per primvar, its value at every key per step; empty when constant in time).
  void samplePrimvarMotion(HdSceneDelegate *delegate, SdfPath const &id, HdHouCyclesSession const *session);
  void primvarKeySteps(std::vector<std::vector<GfVec3f>> &colorSteps,
                       std::vector<std::vector<std::vector<GfVec4f>>> &primvarSteps);
  std::vector<VtVec3fArray> _colorSteps;
  bool _primvarAnimated = false;

  Style _style = Round;
  ObjectInstances _instances;  // as the instancer reported them
  bool _baked = false;        // camera-facing ribbons of instances are built per instance, in world space
  HdHouCyclesMeshObject _ribbons;  // the geometry when _style is not Round

  bool _nurbs;
  std::vector<bool> _nurbsSmooth;  // per curve of a NURBS prim: order above 2
  ccl::Hair *_hair = nullptr;
  HdHouCyclesObjectSet _objects;
  ccl::PointCloud *_caps = nullptr;  // the spheres on the keys of polylines and round ends; only if there are any
  HdHouCyclesObjectSet _capObjects;
  std::vector<GenericPrimvar> _primvars;
  ccl::Shader *_material = nullptr;
  VtVec3fArray _points;                 // at the middle motion step
  TimeSamples<VtVec3fArray> _pointSamples;  // control points over the shutter
  TimeSamples<VtVec3fArray> _normalSamples;  // normals of oriented ribbons over the shutter (Karma blurs them; not widths)
  std::vector<float> _stepTimes;             // the motion steps of both, when either deforms
  float _widthScale = 1.f;
  int _curveBasis = 0;    // 0 the topology's own, 1 linear, 2 bezier, 3 bSpline, 4 catmullRom
  int _curveSamples = 0;  // keys per cubic segment; 0 picks by curve count
  VtValue _widths;
  HdInterpolation _widthsInterpolation = HdInterpolationConstant;
  VtVec3fArray _colors;
  HdInterpolation _colorsInterpolation = HdInterpolationConstant;
  HdBasisCurvesTopology _topology;
};

PXR_NAMESPACE_CLOSE_SCOPE
