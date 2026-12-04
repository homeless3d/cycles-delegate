#include "delegate/curves.h"
#include "delegate/objectDefaults.h"
#include "delegate/instancer.h"
#include "delegate/lightgroup.h"
#include "delegate/primvars.h"
#include "delegate/motion.h"
#include "delegate/nurbs.h"
#include "delegate/session.h"

#include "scene/attribute.h"
#include "scene/hair.h"
#include "scene/pointcloud.h"
#include "scene/scene.h"
#include "scene/shader.h"

#include <pxr/base/tf/stringUtils.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/sceneIndex.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/imaging/hd/types.h>
#include <pxr/imaging/pxOsd/tokens.h>
#include <pxr/usd/usdGeom/tokens.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <optional>
#include <array>
#include <cmath>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

constexpr int kSamplesPerSegment = 8;      // keys per cubic segment up to kManyCurves curves
constexpr int kSamplesPerSegmentMany = 3;  // above that: groomed fur, where memory counts more than the curve's shape
constexpr size_t kManyCurves = 10000;
constexpr float kDefaultWidth = 1.f;  // Karma's width for curves (and points) that have none: one unit
constexpr int kRoundSegments = 32;    // polygon sides of a whole disc on the joints and ends of ribbons

using Basis = std::array<std::array<float, 4>, 4>;

/// Rows multiply [t^3 t^2 t 1]; columns weigh the four control points.
Basis basisMatrix(TfToken const &basis)
{
  if (basis == HdTokens->bezier) {
    return {{{-1, 3, -3, 1}, {3, -6, 3, 0}, {-3, 3, 0, 0}, {1, 0, 0, 0}}};
  }
  if (basis == HdTokens->bSpline) {
    const float s = 1.f / 6.f;
    return {{{-s, 3 * s, -3 * s, s}, {3 * s, -6 * s, 3 * s, 0}, {-3 * s, 0, 3 * s, 0}, {s, 4 * s, s, 0}}};
  }
  const float h = 0.5f;  // catmullRom, also used for centripetalCatmullRom
  return {{{-h, 3 * h, -3 * h, h}, {2 * h, -5 * h, 4 * h, -h}, {-h, 0, h, 0}, {0, 2 * h, 0, 0}}};
}

template<typename T> T evaluate(Basis const &m, T const c[4], float t)
{
  const float powers[4] = {t * t * t, t * t, t, 1.f};
  T result = c[0] * 0.f;
  for (int k = 0; k < 4; k++) {
    float weight = 0.f;
    for (int row = 0; row < 4; row++) {
      weight += powers[row] * m[row][k];
    }
    result += c[k] * weight;
  }
  return result;
}


/// A constant primvar of the Geometry settings, under its Cycles name and then Karma's alias
bool readOverride(HdRprim const &prim, HdSceneDelegate *delegate, char const *cyclesName, char const *karmaName, VtValue *out)
{
  HdInterpolation interpolation;
  for (char const *name : {cyclesName, karmaName}) {
    if (name && findPrimvar(prim, delegate, TfToken(name), interpolation)) {
      *out = delegate->Get(prim.GetId(), TfToken(name));
      return true;
    }
  }
  return false;
}

/// 0 the topology's own basis, 1 linear, 2 bezier, 3 bSpline, 4 catmullRom. The Cycles attribute is a
/// token (`default`, `linear`, `bezier`, `bspline`, `catmullRom`), Karma's an int in the same order.
int readCurveBasis(HdRprim const &prim, HdSceneDelegate *delegate)
{
  VtValue value = objectSetting(delegate, prim.GetId(), "cycles:object:curve_basis", "karma:object:curve_basis");
  if (value.IsHolding<std::string>() || value.IsHolding<TfToken>()) {
    const std::string name = TfStringToLower(stringValue(value));
    return name == "linear" ? 1 : name == "bezier" ? 2 : name == "bspline" ? 3 : name == "catmullrom" ? 4 : 0;
  }
  value = VtValue::Cast<int>(value);
  if (value.IsHolding<int>() && value.UncheckedGet<int>() >= 0 && value.UncheckedGet<int>() <= 4) {
    return value.UncheckedGet<int>();
  }
  return 0;
}

/// Wang hash of a curve index as a float in [0, 1): Cycles' per-strand "Random" for Hair Info and
/// the hair BSDF's random colour and roughness
float curveRandom(size_t index)
{
  unsigned x = unsigned(index) + 0x9e3779b9u;
  x = (x ^ 61u) ^ (x >> 16);
  x *= 9u;
  x ^= x >> 4;
  x *= 0x27d4eb2du;
  x ^= x >> 15;
  return float(x >> 8) * (1.0f / 16777216.0f);
}

}  // namespace

float readWidthScale(HdRprim const &prim, HdSceneDelegate *delegate)
{
  const VtValue value = VtValue::Cast<float>(
      objectSetting(delegate, prim.GetId(), "cycles:object:width_scale", "karma:object:width_scale"));
  return value.IsHolding<float>() ? std::max(value.UncheckedGet<float>(), 0.f) : 1.f;
}

HdDirtyBits HdHouCyclesCurves::GetInitialDirtyBitsMask() const
{
  return HdChangeTracker::DirtyTopology | HdChangeTracker::DirtyPoints |
         HdChangeTracker::DirtyPrimvar | HdChangeTracker::DirtyTransform |
         HdChangeTracker::DirtyVisibility | HdChangeTracker::DirtyInstancer |
         HdChangeTracker::DirtyWidths | HdChangeTracker::DirtyRenderTag | HdChangeTracker::DirtyMaterialId |
         HdChangeTracker::DirtyCategories;
}

void HdHouCyclesCurves::Sync(HdSceneDelegate *delegate,
                             HdRenderParam *renderParam,
                             HdDirtyBits *dirtyBits,
                             TfToken const &)
{
  if (*dirtyBits == HdChangeTracker::Clean) {
    return;
  }

  const SdfPath &id = GetId();
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  const PrimvarScope primvarScope(delegate, id);
  // The scene is locked only while Cycles nodes are made, filled or deleted: what is read from Hydra and computed from it in
  // between needs no lock, and prims sync in parallel (see HdHouCyclesMesh::Sync)
  std::optional<SceneLock> lock;
  const double metersPerUnit = session->metersPerUnit();

  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    Style style = Round;
    const VtValue value = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:curve_style"));
    if (value.IsHolding<int>() && value.UncheckedGet<int>() >= 0 && value.UncheckedGet<int>() <= 2) {
      style = Style(value.UncheckedGet<int>());
    }
    if (style != _style) {
      // Switching between hair and mesh ribbons: drop the old geometry and repopulate everything
      lock.emplace(renderParam);
      destroyHair(session, lock->scene);
      _ribbons.destroy(lock->scene);
      lock.reset();
      session->setViewDependent(id, false);
      _style = style;
      *dirtyBits |= GetInitialDirtyBitsMask();
    }
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _widthScale = readWidthScale(*this, delegate);
    _curveBasis = _nurbs ? 0 : readCurveBasis(*this, delegate);  // tessellated NURBS are already polylines
    _curveSamples = 0;
    VtValue samples;
    if (readOverride(*this, delegate, "cycles:object:curve_samples", nullptr, &samples)) {
      samples = VtValue::Cast<int>(samples);
      _curveSamples = samples.IsHolding<int>() ? std::clamp(samples.UncheckedGet<int>(), 0, 64) : 0;
    }
  }
  const bool ribbon = _style != Round;
  // Everything the object set and the ribbon mesh have in common
  auto target = [&](auto &&apply) {
    if (ribbon) {
      apply(_ribbons);
    }
    else {
      apply(_objects);
      apply(_capObjects);
    }
  };

  if (ribbon) {
    _ribbons.prepare(session);  // (created with the commit at the end)
    _ribbons.setRibbon(true);
  }
  else if (!_hair) {
    lock.emplace(renderParam);
    _hair = lock->scene->create_node<ccl::Hair>();
    _hair->name = id.GetString();
    ccl::array<ccl::Node *> shaders(1);
    shaders[0] = lock->scene->default_surface;
    lock->scene->default_surface->tag_used(lock->scene);
    _hair->set_used_shaders(shaders);
    _objects.attach(static_cast<HdHouCyclesSession *>(renderParam), _hair, id);
    lock.reset();
  }

  bool rebuildMaterial = false;
  target([&](auto &o) {
    o.setRenderTag(GetRenderTag());
    o.setPrimId(GetPrimId());
  });
  if (*dirtyBits & HdChangeTracker::DirtyCategories) {
    target([&](auto &o) { o.setCategories(delegate->GetCategories(id)); });
    target([&](auto &o) { o.setSceneName(cryptomatteName(delegate, id)); });
    static_cast<HdHouCyclesSession *>(renderParam)->markLinksDirty();
  }
  _UpdateInstancer(delegate, dirtyBits);
  HdInstancer::_SyncInstancerAndParents(delegate->GetRenderIndex(), GetInstancerId());

  if (*dirtyBits & HdChangeTracker::DirtyMaterialId) {
    SetMaterialId(delegate->GetMaterialId(id));
    ccl::Shader *const shader = materialShader(delegate, GetMaterialId());
    rebuildMaterial = shader != _material;
    _material = shader;
    if (ribbon) {
      _ribbons.setMaterial(shader);
    }
  }



  _UpdateVisibility(delegate, dirtyBits);
  if (HdChangeTracker::IsVisibilityDirty(*dirtyBits, id)) {
    target([&](auto &o) { o.setVisible(IsVisible()); });
  }
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id)) {
    const auto transform = sampleTransform(delegate, id, session);
    target([&](auto &o) { o.setTransform(transform, metersPerUnit); });
  }
  bool instancesChanged = false;
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id) ||
      HdChangeTracker::IsInstancerDirty(*dirtyBits, id))
  {
    _instances = readInstances(*this, delegate);
    target([&](auto &o) { o.setInstances(_instances); });
    instancesChanged = true;
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    const ObjectProps props = readObjectProps(*this, delegate);
    target([&](auto &o) { o.setProps(props); });
  }

  bool rebuild = rebuildMaterial || (ribbon && instancesChanged && (_baked || _instances.instanced));
  if (!_nurbs && HdChangeTracker::IsTopologyDirty(*dirtyBits, id)) {
    _topology = GetBasisCurvesTopology(delegate);
    rebuild = true;
  }
  if (!_nurbs && (*dirtyBits & (HdChangeTracker::DirtyPoints | HdChangeTracker::DirtyPrimvar))) {
    const VtValue value = delegate->Get(id, HdTokens->points);
    _points = value.IsHolding<VtVec3fArray>() ? value.UncheckedGet<VtVec3fArray>() :
                                                 VtVec3fArray();
    _pointSamples = {};
    _pointSamples.times = {0.f};
    _pointSamples.values = {_points};
    if (!_points.empty()) {
      // Deformation blur: samples of `points` over the shutter or, without them, Karma's Velocity Blur
      // (`primvars:karma:object:vblur`, off by default) from `velocities` and `accelerations`
      const VtValue blur = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:vblur"));
      const int velocityBlur = blur.IsHolding<int>() ? blur.UncheckedGet<int>() : 0;
      _pointSamples = samplePoints(delegate, id, session, _points, velocityBlur);
      _points = _pointSamples.values[_pointSamples.values.size() / 2];
      if (!ribbon) {
        _objects.setDeformAnimated(_pointSamples.animated);
        _capObjects.setDeformAnimated(_pointSamples.animated);
      }
    }
    rebuild = true;
  }
  if (!_nurbs && (*dirtyBits & (HdChangeTracker::DirtyWidths | HdChangeTracker::DirtyPrimvar))) {
    _widths = VtValue();
    _widthsInterpolation = HdInterpolationConstant;
    if (findPrimvar(*this, delegate, HdTokens->widths, _widthsInterpolation)) {
      _widths = delegate->Get(id, HdTokens->widths);
    }
    rebuild = true;
  }
  if (_nurbs) {
    // NurbsCurves reach Hydra only as scene-index data: evaluate the splines into dense linear curves
    const HdDirtyBits nurbsBits = HdChangeTracker::DirtyTopology | HdChangeTracker::DirtyPoints |
                                  HdChangeTracker::DirtyWidths | HdChangeTracker::DirtyPrimvar;
    if (*dirtyBits & nurbsBits) {
      const HdSceneIndexBaseRefPtr sceneIndex = delegate->GetRenderIndex().GetTerminalSceneIndex();
      nurbs::TessellatedCurves tess;
      const HdContainerDataSourceHandle source = sceneIndex ? sceneIndex->GetPrim(id).dataSource : nullptr;
      if (source && nurbs::tessellateCurves(source, tess)) {
        _topology = HdBasisCurvesTopology(HdTokens->linear, TfToken(), HdTokens->nonperiodic, tess.counts, VtIntArray());
        _points = tess.points;
        // Deformation blur: the control points over the shutter (samples or velocity blur), tessellated at every step
        _pointSamples = {};
        _pointSamples.times = {0.f};
        _pointSamples.values = {_points};
        const VtValue controlValue = nurbs::primvarValue(source, HdTokens->points);
        if (controlValue.IsHolding<VtVec3fArray>()) {
          int velocityBlur = 0;
          HdInterpolation interpolation;
          if (findPrimvar(*this, delegate, TfToken("karma:object:vblur"), interpolation)) {
            const VtValue blur = VtValue::Cast<int>(delegate->Get(id, TfToken("karma:object:vblur")));
            velocityBlur = blur.IsHolding<int>() ? blur.UncheckedGet<int>() : 0;
          }
          const TimeSamples<VtVec3fArray> controls =
              samplePoints(delegate, id, session, controlValue.UncheckedGet<VtVec3fArray>(), velocityBlur);
          _pointSamples.animated = controls.animated;
          if (controls.moving() && controls.values.size() % 2 == 1) {
            TimeSamples<VtVec3fArray> steps;
            steps.times = controls.times;
            steps.animated = true;
            for (VtVec3fArray const &step : controls.values) {
              nurbs::TessellatedCurves moved;
              if (!nurbs::tessellateCurves(source, moved, &step) || moved.points.size() != tess.points.size()) {
                steps.values.clear();
                break;
              }
              steps.values.push_back(std::move(moved.points));
            }
            if (!steps.values.empty()) {
              _pointSamples = std::move(steps);
              _points = _pointSamples.values[_pointSamples.values.size() / 2];
            }
          }
          if (!ribbon) {
            _objects.setDeformAnimated(_pointSamples.animated);
            _capObjects.setDeformAnimated(_pointSamples.animated);
          }
        }
        _widths = tess.widths.empty() ? VtValue() : VtValue(tess.widths);
        _widthsInterpolation = tess.widthsInterpolation;
        _colors = tess.colors;
        _colorsInterpolation = tess.colorsInterpolation;
        _nurbsSmooth = tess.smooth;
        _primvars.clear();
        for (nurbs::SourcePrimvar &source : tess.primvars) {
          if (!source.values.empty()) {
            _primvars.push_back({source.name, source.interpolation, source.components, std::move(source.values)});
          }
        }
      }
      else {
        TF_WARN("NurbsCurves %s has inconsistent orders, knots or points", id.GetText());
        _topology = HdBasisCurvesTopology();
        _points.clear();
        _primvars.clear();
      }
      if (!ribbon) {
        const GfVec3f color = _colorsInterpolation == HdInterpolationConstant && !_colors.empty() ? _colors[0] : GfVec3f(0.8f);
        _objects.setColor(color, !_colors.empty());
        _capObjects.setColor(color, !_colors.empty());
      }
      rebuild = true;
    }
  }
  else if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _colors.clear();
    _colorsInterpolation = HdInterpolationConstant;
    if (findPrimvar(*this, delegate, HdTokens->displayColor, _colorsInterpolation)) {
      _colors = displayColorValues(delegate->Get(id, HdTokens->displayColor));
      // A Hair Procedural writes its strands over the guide prim: Cd on the guides' primitives stays there, one value per
      // guide, and Karma then shows no colour. Without this the strands would all take the last value.
      const size_t expected = _colorsInterpolation == HdInterpolationUniform ? _topology.GetCurveVertexCounts().size() :
                              _colorsInterpolation == HdInterpolationVertex  ? _points.size() :
                                                                               _colors.size();
      if (_colors.size() != expected) {
        _colors.clear();
      }
    }
    if (!ribbon) {
      const GfVec3f color = _colorsInterpolation == HdInterpolationConstant && !_colors.empty() ? _colors[0] : GfVec3f(0.8f);
      _objects.setColor(color, !_colors.empty());
      _capObjects.setColor(color, !_colors.empty());
    }
    _primvars.clear();
    if (ribbon) {
      // The only extra primvar a ribbon needs is its orientation; it travels through the same key
      // evaluation as the other primvars (as the first, three-component one)
      GenericPrimvar normals{HdTokens->normals, HdInterpolationConstant, 3, VtVec4fArray()};
      // Karma only orients cubic curves: its linear oriented ribbons stay camera-facing (measured with
      // the same normals on both, Karma 21)
      if (_style == OrientedRibbons && _topology.GetCurveType() != HdTokens->linear &&
          findPrimvar(*this, delegate, HdTokens->normals, normals.interpolation))
      {
        const VtValue value = delegate->Get(id, HdTokens->normals);
        if (value.IsHolding<VtVec3fArray>()) {
          for (GfVec3f const &n : value.UncheckedGet<VtVec3fArray>()) {
            normals.values.push_back(GfVec4f(n[0], n[1], n[2], 0.f));
          }
        }
      }
      if (!normals.values.empty()) {
        _primvars.push_back(std::move(normals));
      }
      // ...followed by the generic primvars, which become vertex attributes of the ribbon mesh
      if (!_nurbs) {
        for (GenericPrimvar &primvar : readGenericPrimvars(*this, delegate, false)) {
          _primvars.push_back(std::move(primvar));
        }
      }
    }
    else if (!_nurbs) {
      _primvars = readGenericPrimvars(*this, delegate, false);
    }
    samplePrimvarMotion(delegate, id, session);
    rebuild = true;
  }

  if (rebuild) {
    // Karma's `velocity` also follows the points of curves that deform; the primvar goes through the same key evaluation
    // as the others (a ribbon keeps its orientation, if any, as the first)
    syncPointMovePrimvar(_primvars, _pointSamples, session->wantsVelocity());
  }

  if (rebuild && ribbon) {
    Keys keys;
    bool varyingColor = false;
    buildKeys(keys, varyingColor, _points, false);

    // Deformation blur from the samples of `points` and, on oriented ribbons, of `normals` (Karma 22 blurs both, and ignores
    // those of `widths`): the steps of whichever has more, the other interpolated onto them
    _normalSamples = {};
    if (!_primvars.empty() && _primvars[0].name == HdTokens->normals) {
      VtVec3fArray normals;
      for (GfVec4f const &n : _primvars[0].values) {
        normals.push_back(GfVec3f(n[0], n[1], n[2]));
      }
      _normalSamples = sampleVec3Primvar(delegate, id, session, HdTokens->normals, normals);
    }
    TimeSamples<VtVec3fArray> points = _pointSamples, normals = _normalSamples;
    _stepTimes.clear();
    std::vector<Keys> motion;
    if (points.moving() || normals.moving()) {
      _stepTimes = points.values.size() >= normals.values.size() ? points.times : normals.times;
      // A ribbon that turns moves its edges along arcs, which Cycles follows by straight lines between the steps: at least 9
      constexpr size_t kTurningSteps = 9;
      if (normals.moving() && _stepTimes.size() < kTurningSteps) {
        const float open = normals.times.front(), close = normals.times.back();
        _stepTimes.clear();
        for (size_t s = 0; s < kTurningSteps; s++) {
          _stepTimes.push_back(motionStepTime(open, close, s, kTurningSteps));
        }
      }
      if (points.moving() && points.times != _stepTimes) {
        points = resampleSteps(points, _stepTimes);
      }
      if (normals.moving() && normals.times != _stepTimes) {
        normals = resampleSteps(normals, _stepTimes);
      }
      for (size_t step = 0; step < _stepTimes.size() && _stepTimes.size() % 2 == 1; step++) {
        if (step == _stepTimes.size() / 2) {
          continue;
        }
        Keys moved;
        bool unused;
        buildKeys(moved, unused, points.moving() ? points.values[step] : _points, true,
                  normals.moving() ? &normals.values[step] : nullptr);
        if (moved.position.size() != keys.position.size()) {
          motion.clear();  // the topology changed over the shutter: no blur
          break;
        }
        motion.push_back(std::move(moved));
      }
      if (motion.size() + 1 != _stepTimes.size()) {
        motion.clear();
      }
    }
    buildRibbons(keys, motion, _pointSamples.animated || _normalSamples.animated, varyingColor, id, delegate, renderParam);
    if (rebuildMaterial) {
      _ribbons.setMaterial(_material);
    }
  }
  else if (rebuild) {
    // HD_HOU_CYCLES_SYNC_TIMING: how long the keys took to build and to hand to Cycles
    static const bool timing = std::getenv("HD_HOU_CYCLES_SYNC_TIMING") != nullptr;
    const auto started = std::chrono::steady_clock::now();
    Keys keys;
    bool varyingColor = false;
    buildKeys(keys, varyingColor, _points, false);

    // Motion steps: the control points of every step but the middle one, evaluated the same way
    const size_t steps = _pointSamples.values.size();
    const bool deform = _pointSamples.moving() && steps % 2 == 1;
    if (deform) {
      for (size_t step = 0; step < steps && deform; step++) {
        if (step == steps / 2) {
          continue;
        }
        Keys moved;
        bool unused;
        buildKeys(moved, unused, _pointSamples.values[step], true);
        if (moved.position.size() != keys.position.size()) {
          keys.motion.clear();  // the topology changed over the shutter: no blur
          break;
        }
        keys.motion.push_back(std::move(moved.position));
      }
    }
    const bool blur = deform && keys.motion.size() == steps - 1;

    // The Cycles curves and spheres, as indices into the keys. Keys are shared by nothing: a polyline has one
    // curve per segment, because a Catmull-Rom spline through its keys would round every corner.
    // (Cycles numbers its keys with an int)
    std::vector<uint32_t> hairKeys, capKeys;
    std::vector<int> hairCounts;
    std::vector<uint32_t> hairSources, capSources;  // the curve each Cycles curve and each cap comes from
    {
      size_t first = 0;
      for (size_t c = 0; c < keys.counts.size(); c++) {
        const size_t n = size_t(keys.counts[c]);
        if (keys.form[c] == Form::Polyline) {
          for (size_t i = 0; i + 1 < n; i++) {
            if (keys.position[first + i] != keys.position[first + i + 1]) {
              hairKeys.push_back(first + i);
              hairKeys.push_back(first + i + 1);
              hairCounts.push_back(2);
              hairSources.push_back(c);
            }
          }
          for (size_t i = 0; i < n; i++) {
            capKeys.push_back(first + i);
            capSources.push_back(c);
          }
        }
        else if (n > 0) {
          for (size_t i = 0; i < n; i++) {
            hairKeys.push_back(first + i);
          }
          hairCounts.push_back(int(n));
          hairSources.push_back(c);
          if (keys.form[c] == Form::SmoothRoundEnds) {
            capKeys.push_back(first);
            capKeys.push_back(first + n - 1);
            capSources.push_back(c);
            capSources.push_back(c);
          }
        }
        first += n;
      }
      size_t kept = 0;
      for (size_t i = 0; i < capKeys.size(); i++) {
        if (keys.radius[capKeys[i]] > 0.f) {
          capKeys[kept] = capKeys[i];
          capSources[kept++] = capSources[i];
        }
      }
      capKeys.resize(kept);
      capSources.resize(kept);
    }

    const auto built = std::chrono::steady_clock::now();
    lock.emplace(renderParam);
    _hair->clear(true);
    _hair->set_motion_steps(blur ? uint(steps) : 0);
    _hair->set_use_motion_blur(blur);
    _hair->reserve_curves(int(hairCounts.size()), int(hairKeys.size()));
    {
      size_t key = 0;
      for (const int count : hairCounts) {
        const int firstKey = int(key);
        for (int i = 0; i < count; i++, key++) {
          GfVec3f const &p = keys.position[hairKeys[key]];
          _hair->add_curve_key(ccl::make_float3(p[0], p[1], p[2]), std::max(keys.radius[hairKeys[key]], 0.f) * 0.5f);
        }
        _hair->add_curve(firstKey, 0);
      }
    }
    if (blur) {
      // The attribute is float4 (position and radius), per key, for every step but the middle one
      ccl::float4 *data = _hair->attributes.add(ccl::ATTR_STD_MOTION_VERTEX_POSITION)->data_float4();
      for (std::vector<GfVec3f> const &step : keys.motion) {
        for (const size_t key : hairKeys) {
          *data++ = ccl::make_float4(step[key][0], step[key][1], step[key][2], std::max(keys.radius[key], 0.f) * 0.5f);
        }
      }
    }
    // Per strand random number: Hair Info's Random and the hair BSDF's Random Color and Roughness
    {
      float *random = _hair->attributes.add(ccl::ATTR_STD_CURVE_RANDOM)->data_float();
      for (size_t c = 0; c < hairSources.size(); c++) {
        random[c] = curveRandom(hairSources[c]);
      }
    }

    // Colours and primvars that change over the shutter: their keys at every step (core patch 0034)
    std::vector<std::vector<GfVec3f>> colorSteps;
    std::vector<std::vector<std::vector<GfVec4f>>> primvarSteps;
    primvarKeySteps(colorSteps, primvarSteps);
    ccl::array<ccl::Node *> shaders(1);
    shaders[0] = lock->scene->default_surface;
    if (varyingColor || !colorSteps.empty()) {
      ccl::Shader *colorShader = static_cast<HdHouCyclesSession *>(renderParam)->displayColorSurface();
      ccl::Attribute *attr = _hair->attributes.add(
          ccl::ustring("displayColor"), ccl::TypeRGBA, ccl::ATTR_ELEMENT_CURVE_KEY);
      if (!colorSteps.empty()) {
        attr->motion_steps = int(colorSteps.size());
        attr->resize(_hair, ccl::ATTR_PRIM_GEOMETRY, false);
      }
      ccl::float4 *data = attr->data_float4();
      for (size_t s = 0; s < std::max<size_t>(colorSteps.size(), 1); s++) {
        std::vector<GfVec3f> const &colors = colorSteps.empty() ? keys.color : colorSteps[s];
        for (const size_t key : hairKeys) {
          GfVec3f const &c = colors[key];
          *data++ = ccl::make_float4(c[0], c[1], c[2], 1.f);
        }
      }
      shaders[0] = colorShader;
    }
    for (size_t m = 0; m < _primvars.size(); m++) {
      const int motionSteps = int(primvarSteps[m].size());
      if (_primvars[m].interpolation == HdInterpolationConstant) {
        GenericAttribute const attr = addGenericAttribute(_hair->attributes, _primvars[m], ccl::ATTR_ELEMENT_MESH, false, motionSteps);
        attr.set(0, _primvars[m].values[0]);
        for (int s = 0; s < motionSteps; s++) {
          attr.set(size_t(s), _primvars[m].steps[s][0]);
        }
        continue;
      }
      if (perCurvePrimvar(m)) {
        // uniform: one value per Cycles curve, that of the curve it comes from
        VtVec4fArray const &values = _primvars[m].values;
        GenericAttribute const attr = addGenericAttribute(_hair->attributes, _primvars[m], ccl::ATTR_ELEMENT_CURVE, false, 0);
        for (size_t c = 0; c < hairSources.size(); c++) {
          attr.set(c, values[std::min<size_t>(hairSources[c], values.size() - 1)]);
        }
        continue;
      }
      GenericAttribute const attr = addGenericAttribute(
          _hair->attributes, _primvars[m], ccl::ATTR_ELEMENT_CURVE_KEY, false, motionSteps);
      for (int s = 0; s < std::max(motionSteps, 1); s++) {
        std::vector<GfVec4f> const &values = motionSteps ? primvarSteps[m][s] : keys.primvars[m];
        for (size_t i = 0; i < hairKeys.size(); i++) {
          attr.set(s * hairKeys.size() + i, values[hairKeys[i]]);
        }
      }
    }
    if (_material) {
      shaders[0] = _material;
    }
    static_cast<ccl::Shader *>(shaders[0])->tag_used(lock->scene);
    ccl::array<ccl::Node *> capShaders(1);
    capShaders[0] = shaders[0];  // setting them empties the array
    _hair->set_used_shaders(shaders);
    _hair->tag_update(lock->scene, true);

    // The spheres of the round joints and ends: the same shader, and every attribute per point (all a point cloud has)
    if (!capKeys.empty() && !_caps) {
      _caps = lock->scene->create_node<ccl::PointCloud>();
      _caps->name = id.GetString();
      _capObjects.attach(session, _caps, id);
      session->addCaps(_caps);
    }
    if (_caps) {
      _caps->clear(true);
      _caps->reserve(int(capKeys.size()));
      for (const size_t key : capKeys) {
        GfVec3f const &p = keys.position[key];
        _caps->add_point(ccl::make_float3(p[0], p[1], p[2]), keys.radius[key] * 0.5f);
      }
      _caps->set_motion_steps(blur ? uint(steps) : 0);
      _caps->set_use_motion_blur(blur);
      if (blur) {
        ccl::float4 *data = _caps->attributes.add(ccl::ATTR_STD_MOTION_VERTEX_POSITION)->data_float4();
        for (std::vector<GfVec3f> const &step : keys.motion) {
          for (const size_t key : capKeys) {
            *data++ = ccl::make_float4(step[key][0], step[key][1], step[key][2], keys.radius[key] * 0.5f);
          }
        }
      }
      if (varyingColor || !colorSteps.empty()) {
        ccl::Attribute *attr = _caps->attributes.add(ccl::ustring("displayColor"), ccl::TypeRGBA, ccl::ATTR_ELEMENT_VERTEX);
        if (!colorSteps.empty()) {
          attr->motion_steps = int(colorSteps.size());
          attr->resize(_caps, ccl::ATTR_PRIM_GEOMETRY, false);
        }
        ccl::float4 *data = attr->data_float4();
        for (size_t s = 0; s < std::max<size_t>(colorSteps.size(), 1); s++) {
          std::vector<GfVec3f> const &colors = colorSteps.empty() ? keys.color : colorSteps[s];
          for (const size_t key : capKeys) {
            GfVec3f const &c = colors[key];
            *data++ = ccl::make_float4(c[0], c[1], c[2], 1.f);
          }
        }
      }
      for (size_t m = 0; m < _primvars.size(); m++) {
        const int motionSteps = int(primvarSteps[m].size());
        GenericAttribute const attr = addGenericAttribute(_caps->attributes, _primvars[m], ccl::ATTR_ELEMENT_VERTEX, false, motionSteps);
        VtVec4fArray const &values = _primvars[m].values;
        for (int s = 0; s < std::max(motionSteps, 1); s++) {
          for (size_t i = 0; i < capKeys.size(); i++) {
            attr.set(s * capKeys.size() + i,
                     _primvars[m].interpolation == HdInterpolationConstant ?
                         (motionSteps ? _primvars[m].steps[s][0] : values[0]) :
                     perCurvePrimvar(m) ? values[std::min<size_t>(capSources[i], values.size() - 1)] :
                         (motionSteps ? primvarSteps[m][s][capKeys[i]] : keys.primvars[m][capKeys[i]]));
          }
        }
      }
      _caps->set_used_shaders(capShaders);
      _caps->tag_update(lock->scene, true);
    }
    if (timing) {
      const auto now = std::chrono::steady_clock::now();
      std::fprintf(stderr, "[sync-timing] curves %s: %zu curves, %zu keys, %zu caps, keys_s=%.3f cycles_s=%.3f\n", id.GetText(),
                   hairCounts.size(), hairKeys.size(), capKeys.size(), std::chrono::duration<double>(built - started).count(),
                   std::chrono::duration<double>(now - built).count());
    }
  }

  if (!lock) {
    lock.emplace(renderParam);
  }
  if (ribbon) {
    _ribbons.create(lock->scene, id, session);
    _ribbons.commit(lock->scene);
  }
  else {
    _objects.sync(lock->scene);
    if (_caps) {
      _capObjects.sync(lock->scene);
    }
  }
  *dirtyBits = HdChangeTracker::Clean;
}

void HdHouCyclesCurves::buildKeys(Keys &keys,
                                  bool &varyingColor,
                                  VtVec3fArray const &points,
                                  bool positionsOnly,
                                  VtVec3fArray const *normals) const
{
  VtIntArray const &counts = _topology.GetCurveVertexCounts();
  VtIntArray const &indices = _topology.GetCurveIndices();
  // The basis of the topology unless `curve_basis` replaces it (Karma's Render Geometry Settings)
  const bool topologyLinear = _topology.GetCurveType() == HdTokens->linear;
  const TfToken topologyBasis = _topology.GetCurveBasis();
  const bool periodic = _topology.GetCurveWrap() == HdTokens->periodic;
  const bool pinned = _topology.GetCurveWrap() == HdTokens->pinned;
  const TfToken overrideBasis = _curveBasis == 2 ? HdTokens->bezier : _curveBasis == 3 ? HdTokens->bSpline : HdTokens->catmullRom;
  const Basis topologyMatrix = basisMatrix(topologyBasis);
  const Basis overrideMatrix = _curveBasis >= 2 ? basisMatrix(overrideBasis) : topologyMatrix;
  const int samples = _curveSamples > 0 ? _curveSamples :
                      counts.size() <= kManyCurves ? kSamplesPerSegment : kSamplesPerSegmentMany;

  VtFloatArray widths;
  if (_widths.IsHolding<VtFloatArray>()) {
    widths = _widths.UncheckedGet<VtFloatArray>();
  }
  auto widthAt = [&](size_t curve, size_t point, size_t pointInCurve) {
    if (widths.empty()) {
      return kDefaultWidth * _widthScale;
    }
    switch (_widthsInterpolation) {
      case HdInterpolationConstant:
        return widths[0] * _widthScale;
      case HdInterpolationUniform:
        return widths[std::min(curve, widths.size() - 1)] * _widthScale;
      default:  // vertex and varying are both sampled per control point here
        return widths[std::min(_widthsInterpolation == HdInterpolationVertex ? point : pointInCurve,
                               widths.size() - 1)] * _widthScale;
    }
  };

  varyingColor = !_colors.empty() && _colorsInterpolation != HdInterpolationConstant;
  auto colorAt = [&](size_t curve, size_t point, size_t pointInCurve) {
    size_t i = _colorsInterpolation == HdInterpolationUniform ? curve :
               _colorsInterpolation == HdInterpolationVertex  ? point :
                                                                 pointInCurve;
    return _colors[std::min(i, _colors.size() - 1)];
  };

  // A motion step needs the orientation of oriented ribbons (the first primvar) and no other primvar
  const bool orientation = _style == OrientedRibbons && !_primvars.empty() && _primvars[0].name == HdTokens->normals;
  const size_t numExtra = positionsOnly ? (orientation ? 1 : 0) : _primvars.size();
  std::vector<char> perKey(numExtra);
  for (size_t m = 0; m < numExtra; m++) {
    perKey[m] = !perCurvePrimvar(m);
  }
  const bool keyColors = varyingColor && !positionsOnly;
  auto extraValue = [&](size_t m, size_t i) {
    if (m == 0 && orientation && normals && !normals->empty()) {
      GfVec3f const &n = (*normals)[std::min(i, normals->size() - 1)];
      return GfVec4f(n[0], n[1], n[2], 0.f);
    }
    return _primvars[m].values[std::min(i, _primvars[m].values.size() - 1)];
  };
  keys = Keys();
  keys.primvars.resize(numExtra);
  keys.counts.reserve(counts.size());
  keys.form.reserve(counts.size());
  // A polyline costs one curve per segment and a sphere per key; groomed fur (kManyCurves) stays one spline per curve
  const bool exact = counts.size() <= kManyCurves;
  // Per curve scratch, reused
  std::vector<GfVec3f> p, col;
  std::vector<float> w;
  std::vector<std::vector<GfVec4f>> extra(numExtra);

  size_t offset = 0;
  for (size_t c = 0; c < counts.size(); c++) {
    const int n = counts[c];
    p.clear();
    w.clear();
    col.clear();
    for (auto &values : extra) {
      values.clear();
    }
    for (int k = 0; k < n; k++) {
      const size_t slot = offset + k;
      const size_t index = indices.empty() ? slot : slot < indices.size() ? size_t(indices[slot]) : SIZE_MAX;
      if (index >= points.size()) {
        p.clear();
        break;
      }
      p.push_back(points[index]);
      w.push_back(widthAt(c, index, k));
      if (keyColors) {
        col.push_back(colorAt(c, index, k));
      }
      for (size_t m = 0; m < numExtra; m++) {
        if (!perKey[m]) {
          continue;
        }
        GenericPrimvar const &primvar = _primvars[m];
        const size_t i = primvar.interpolation == HdInterpolationConstant ? 0 :
                         primvar.interpolation == HdInterpolationUniform  ? c :
                         primvar.interpolation == HdInterpolationVertex   ? index :
                                                                            k;
        extra[m].push_back(extraValue(m, i));
      }
    }
    offset += n;

    // Bezier needs 4 + 3k points (3k for a periodic curve); Karma keeps the topology's basis on a curve that does not have them
    bool useOverride = _curveBasis >= 2;
    if (_curveBasis == 2 && (periodic ? n % 3 != 0 : (n < 4 || (n - 4) % 3 != 0))) {
      useOverride = false;
    }
    const bool linear = _curveBasis == 1 ? true : useOverride ? false : topologyLinear;
    const TfToken basisName = useOverride ? overrideBasis : topologyBasis;
    const Basis &basis = useOverride ? overrideMatrix : topologyMatrix;
    const bool bezier = basisName == HdTokens->bezier;
    const bool catmullRom = basisName == HdTokens->catmullRom || basisName == HdTokens->centripetalCatmullRom;

    const size_t first = keys.position.size();
    if (p.size() >= 2) {
      // Pinned Catmull-Rom curves are Cycles' own form: the control points are the keys
      const bool direct = linear || (catmullRom && pinned && p.size() >= 4);
      if (direct) {
        if (linear && periodic) {
          p.push_back(p.front());
          w.push_back(w.front());
          if (keyColors) {
            col.push_back(col.front());
          }
          for (auto &values : extra) {
            if (!values.empty()) {
              values.push_back(values.front());
            }
          }
        }
        keys.position.insert(keys.position.end(), p.begin(), p.end());
        keys.radius.insert(keys.radius.end(), w.begin(), w.end());
        keys.color.insert(keys.color.end(), col.begin(), col.end());
        for (size_t m = 0; m < numExtra; m++) {
          keys.primvars[m].insert(keys.primvars[m].end(), extra[m].begin(), extra[m].end());
        }
      }
      else {
        if (pinned && !bezier) {
          // Pinned curves reach their end points: repeat them so the basis interpolates there
          const int pad = basisName == HdTokens->bSpline ? 2 : 1;
          p.insert(p.begin(), pad, p.front());
          p.insert(p.end(), pad, p.back());
          w.insert(w.begin(), pad, w.front());
          w.insert(w.end(), pad, w.back());
          if (keyColors) {
            col.insert(col.begin(), pad, col.front());
            col.insert(col.end(), pad, col.back());
          }
          for (auto &values : extra) {
            if (!values.empty()) {
              values.insert(values.begin(), pad, values.front());
              values.insert(values.end(), pad, values.back());
            }
          }
        }
        const int count = int(p.size());
        const int step = bezier ? 3 : 1;
        const int segments = periodic ? count / step : (count >= 4 ? (count - 4) / step + 1 : 0);
        for (int s = 0; s < segments; s++) {
          GfVec3f cp[4];
          float cw[4];
          GfVec3f cc[4];
          for (int k = 0; k < 4; k++) {
            const int i = (s * step + k) % count;
            cp[k] = p[i];
            cw[k] = w[i];
            if (keyColors) {
              cc[k] = col[i];
            }
          }
          for (int j = (s == 0 ? 0 : 1); j <= samples; j++) {
            const float t = float(j) / samples;
            keys.position.push_back(evaluate<GfVec3f>(basis, cp, t));
            keys.radius.push_back(evaluate<float>(basis, cw, t));
            if (keyColors) {
              keys.color.push_back(evaluate<GfVec3f>(basis, cc, t));
            }
            for (size_t m = 0; m < numExtra; m++) {
              if (!perKey[m]) {
                continue;
              }
              GfVec4f const values[4] = {extra[m][(s * step) % count],
                                         extra[m][(s * step + 1) % count],
                                         extra[m][(s * step + 2) % count],
                                         extra[m][(s * step + 3) % count]};
              keys.primvars[m].push_back(evaluate<GfVec4f>(basis, values, t));
            }
          }
        }
      }
    }
    int produced = int(keys.position.size() - first);
    if (produced < 2) {
      // A curve with fewer than two keys is dropped
      keys.position.resize(first);
      keys.radius.resize(first);
      if (keyColors) {
        keys.color.resize(first);
      }
      for (size_t m = 0; m < numExtra; m++) {
        if (perKey[m]) {
          keys.primvars[m].resize(first);
        }
      }
      produced = 0;
    }
    keys.counts.push_back(produced);
    const bool smoothNurbs = c < _nurbsSmooth.size() && _nurbsSmooth[c];
    keys.form.push_back(!exact || !linear ? Form::Smooth : smoothNurbs ? Form::SmoothRoundEnds : Form::Polyline);
  }
}

bool HdHouCyclesCurves::perCurvePrimvar(size_t m) const
{
  GenericPrimvar const &primvar = _primvars[m];
  return _style == Round && primvar.steps.size() < 2 &&
         (primvar.interpolation == HdInterpolationConstant || primvar.interpolation == HdInterpolationUniform);
}

void HdHouCyclesCurves::samplePrimvarMotion(HdSceneDelegate *delegate, SdfPath const &id, HdHouCyclesSession const *session)
{
  _colorSteps.clear();
  _primvarAnimated = false;
  float open, close;
  if (!_colors.empty()) {
    const TimeSamples<VtVec3fArray> samples = sampleVec3Primvar(delegate, id, session, HdTokens->displayColor, _colors);
    _primvarAnimated = samples.animated;
    if (session->shutterInterval(&open, &close)) {
      _colorSteps = shutterSteps(samples, open, close);
    }
  }
  _primvarAnimated |= samplePrimvarSteps(_primvars, delegate, id, session, false);
  if (!_primvars.empty() && _primvars[0].name == HdTokens->normals) {
    _primvars[0].steps.clear();  // the orientation of oriented ribbons blurs as a motion step (_normalSamples)
  }
  _objects.setDeformAnimated(_pointSamples.animated || _primvarAnimated);
  _capObjects.setDeformAnimated(_pointSamples.animated || _primvarAnimated);
}

void HdHouCyclesCurves::primvarKeySteps(std::vector<std::vector<GfVec3f>> &colorSteps,
                                        std::vector<std::vector<std::vector<GfVec4f>>> &primvarSteps)
{
  // buildKeys evaluates the members: each step takes their place in turn
  primvarSteps.assign(_primvars.size(), {});
  if (_colorSteps.size() > 1) {
    const VtVec3fArray frame = _colors;
    for (VtVec3fArray const &step : _colorSteps) {
      _colors = step;
      Keys keys;
      bool varying = false;
      buildKeys(keys, varying, _points, false);
      if (!varying) {  // a constant colour: every key
        keys.color.assign(keys.position.size(), step.empty() ? GfVec3f(0.f) : step[0]);
      }
      colorSteps.push_back(std::move(keys.color));
    }
    _colors = frame;
  }
  for (size_t m = 0; m < _primvars.size(); m++) {
    if (_primvars[m].steps.size() < 2 || _primvars[m].interpolation == HdInterpolationConstant || perCurvePrimvar(m)) {
      continue;
    }
    const VtVec4fArray frame = _primvars[m].values;
    for (VtVec4fArray const &step : _primvars[m].steps) {
      _primvars[m].values = step;
      Keys keys;
      bool varying = false;
      buildKeys(keys, varying, _points, false);
      primvarSteps[m].push_back(std::move(keys.primvars[m]));
    }
    _primvars[m].values = frame;
  }
}

void HdHouCyclesCurves::buildRibbons(Keys const &keys,
                                     std::vector<Keys> const &motion,
                                     bool animated,
                                     bool varyingColor,
                                     SdfPath const &id,
                                     HdSceneDelegate *delegate,
                                     HdRenderParam *renderParam)
{
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  const double metersPerUnit = session->metersPerUnit();
  const bool oriented = !_primvars.empty() && _primvars[0].name == HdTokens->normals;
  session->setViewDependent(id, !oriented);
  HdHouCyclesSession::View const &view = session->view();
  const GfMatrix4d localToWorld = delegate->GetTransform(id);

  // Camera-facing ribbons of instances face the camera from each instance, so every instance gets
  // its own copy of the geometry in world space (and the object carries no instances). Without that
  // they are built once, in the prim's space, facing the camera as seen from the prototype.
  std::vector<RibbonFrame> frames;
  constexpr size_t kMaxBakedKeys = 400000;
  const bool bake = !oriented && _instances.instanced && !_instances.transforms.empty() &&
                    _instances.transforms.size() * keys.position.size() <= kMaxBakedKeys;
  if (bake) {
    for (GfMatrix4d const &instance : _instances.transforms) {
      const GfMatrix4d toWorld = localToWorld * instance;
      frames.push_back({toWorld, float(std::cbrt(std::abs(toWorld.GetDeterminant3()))),
                        GfVec3f(view.towardsEye), view.position});
    }
  }
  else {
    const GfMatrix4d worldToLocal = localToWorld.GetInverse();
    frames.push_back({GfMatrix4d(1.0), 1.f, GfVec3f(worldToLocal.TransformDir(view.towardsEye).GetNormalized()),
                      worldToLocal.Transform(view.position)});
  }

  // Deformation blur: the mesh of every motion step, which must have the same topology. A ribbon that deforms gets one that does
  // not depend on its shape (fixedTopology); if the steps still differ, it is not blurred.
  const bool deform = !motion.empty();
  RibbonMesh mesh;
  ribbonMesh(keys, varyingColor, frames, oriented, bake, view.orthographic, deform, true, mesh);
  TimeSamples<VtVec3fArray> samples;
  samples.times = {0.f};
  samples.values = {mesh.points};
  samples.animated = animated;
  std::vector<VtVec3fArray> stepNormals;
  if (deform) {
    TimeSamples<VtVec3fArray> steps;
    steps.times = _stepTimes;
    steps.animated = true;
    for (size_t s = 0, m = 0; s < _stepTimes.size(); s++) {
      if (s == _stepTimes.size() / 2) {
        steps.values.push_back(mesh.points);
        stepNormals.push_back(mesh.normals);
        continue;
      }
      RibbonMesh step;
      ribbonMesh(motion[m++], false, frames, oriented, bake, view.orthographic, true, false, step);
      if (step.counts != mesh.counts || step.indices != mesh.indices) {
        TF_WARN("Ribbons of %s change topology over the shutter: no deformation blur", id.GetText());
        steps.values.clear();
        break;
      }
      steps.values.push_back(std::move(step.points));
      stepNormals.push_back(std::move(step.normals));
    }
    if (steps.values.size() == _stepTimes.size()) {
      samples = std::move(steps);
    }
    else {
      stepNormals.clear();
    }
  }

  _ribbons.setTopology(HdMeshTopology(PxOsdOpenSubdivTokens->none, UsdGeomTokens->rightHanded, mesh.counts, mesh.indices), id);
  _ribbons.setPoints(samples);
  _ribbons.setNormals(VtValue(mesh.normals), HdInterpolationVertex);
  _ribbons.setMotionNormals(std::move(stepNormals));
  // Colours and primvars that change over the shutter: the ribbon mesh's at every step (core patch 0034)
  std::vector<std::vector<GfVec3f>> colorSteps;
  std::vector<std::vector<std::vector<GfVec4f>>> primvarSteps;
  primvarKeySteps(colorSteps, primvarSteps);
  std::vector<VtVec3fArray> meshColorSteps;
  for (std::vector<GfVec3f> const &colors : colorSteps) {
    Keys step = keys;
    step.color = colors;
    RibbonMesh stepMesh;
    ribbonMesh(step, true, frames, oriented, bake, view.orthographic, deform, true, stepMesh);
    meshColorSteps.push_back(stepMesh.colors);
  }
  for (size_t m = oriented ? 1 : 0; m < primvarSteps.size(); m++) {
    GenericPrimvar &target = mesh.generic[m - (oriented ? 1 : 0)];
    for (std::vector<GfVec4f> const &values : primvarSteps[m]) {
      Keys step = keys;
      step.primvars[m] = values;
      RibbonMesh stepMesh;
      ribbonMesh(step, varyingColor, frames, oriented, bake, view.orthographic, deform, true, stepMesh);
      target.steps.push_back(stepMesh.generic[m - (oriented ? 1 : 0)].values);
    }
  }
  _ribbons.setPrimvars(std::move(mesh.generic));
  if (varyingColor || !meshColorSteps.empty()) {
    // the colours of the first copy repeat for every instance (the frames loop pushed them in order)
    _ribbons.setDisplayColors(meshColorSteps.empty() ? mesh.colors : meshColorSteps[meshColorSteps.size() / 2],
                              HdInterpolationVertex, session->displayColorSurface());
    _ribbons.setDisplayColorSteps(std::move(meshColorSteps));
  }
  else {
    VtVec3fArray constant;
    if (!_colors.empty()) {
      constant.push_back(_colors[0]);
    }
    _ribbons.setDisplayColors(constant, HdInterpolationConstant, session->displayColorSurface());
  }

  // Baked copies are in world space: the object carries neither the prim's transform nor instances
  if (bake) {
    _ribbons.setTransform(GfMatrix4d(1.0), metersPerUnit);
    _ribbons.setInstances(ObjectInstances());
  }
  else if (_baked) {
    _ribbons.setTransform(sampleTransform(delegate, id, session), metersPerUnit);
    _ribbons.setInstances(_instances);
  }
  _baked = bake;
}

void HdHouCyclesCurves::ribbonMesh(Keys const &keys,
                                   bool varyingColor,
                                   std::vector<RibbonFrame> const &frames,
                                   bool oriented,
                                   bool bake,
                                   bool orthographic,
                                   bool fixedTopology,
                                   bool attributes,
                                   RibbonMesh &mesh) const
{
  VtVec3fArray &points = mesh.points, &normals = mesh.normals, &colors = mesh.colors;
  VtIntArray &counts = mesh.counts, &indices = mesh.indices;
  // Generic primvars were evaluated per key; the ribbon has two vertices for each
  std::vector<GenericPrimvar> &generic = mesh.generic;
  if (attributes) {
    for (size_t m = oriented ? 1 : 0; m < _primvars.size(); m++) {
      generic.push_back({_primvars[m].name, HdInterpolationVertex, _primvars[m].components, VtVec4fArray()});
    }
  }
  else {
    varyingColor = false;
  }
  for (RibbonFrame const &frame : frames) {
    size_t first = 0;
    for (size_t curve = 0; curve < keys.counts.size(); curve++) {
      const size_t n = size_t(keys.counts[curve]);
      const size_t start = first;
      first += n;
      if (n < 2) {
        continue;
      }
      std::vector<GfVec3f> position(n), facing(n);
      std::vector<float> half(n);
      for (size_t i = 0; i < n; i++) {
        position[i] = bake ? GfVec3f(frame.toWorld.Transform(GfVec3d(keys.position[start + i]))) :
                             keys.position[start + i];
        half[i] = std::max(keys.radius[start + i], 0.f) * 0.5f * frame.scale;
        GfVec3f f = frame.eyeDirection;
        if (oriented && !keys.primvars.empty() && start + i < keys.primvars[0].size()) {
          GfVec4f const &v = keys.primvars[0][start + i];
          f = GfVec3f(v[0], v[1], v[2]);
        }
        else if (!orthographic) {
          f = GfVec3f(frame.eyePosition - GfVec3d(position[i]));
        }
        if (f.GetLengthSq() == 0.f) {
          f = frame.eyeDirection;
        }
        facing[i] = f.GetNormalized();
      }
      auto vertex = [&](GfVec3f const &p, GfVec3f const &normal, size_t i) {
        points.push_back(p);
        normals.push_back(normal);
        for (size_t m = 0; m < generic.size(); m++) {
          generic[m].values.push_back(keys.primvars[m + (oriented ? 1 : 0)][start + i]);
        }
        if (varyingColor) {
          colors.push_back(keys.color[start + i]);
        }
      };
      // The arc that turns counter-clockwise (seen from the side `facing` points to) from the offset `from`
      // to the offset `to` around a key: alone it closes along its chord, an end of the ribbon; with the key
      // it is a sector, the outside of a bend. With fixedTopology every arc has half a circle's sides whatever its angle, and
      // `open` false (the inside of a bend) draws it with no angle, so that it covers nothing.
      auto arc = [&](size_t i, GfVec3f const &from, GfVec3f const &to, bool sector, bool open = true) {
        if (half[i] <= 0.f && !fixedTopology) {
          return;
        }
        float angle = 0.f;
        if (open) {
          angle = std::atan2(GfDot(GfCross(from, to), facing[i]), GfDot(from, to));
          if (angle < 0.f) {
            angle += 2.f * float(M_PI);
          }
        }
        const int steps = fixedTopology ? kRoundSegments / 2 :
                                          std::max(1, int(std::ceil(angle / (2.f * float(M_PI)) * kRoundSegments)));
        const int base = int(points.size());
        if (sector) {
          vertex(position[i], facing[i], i);
        }
        for (int k = 0; k <= steps; k++) {
          const float a = angle * k / steps;
          vertex(position[i] + from * std::cos(a) + GfCross(facing[i], from) * std::sin(a), facing[i], i);
        }
        counts.push_back(int(points.size()) - base);
        for (int v = base; v < int(points.size()); v++) {
          indices.push_back(v);
        }
      };

      if (keys.form[curve] == Form::Polyline) {
        // Each segment is the strip between the two lines that touch the discs of its keys. Strips must not
        // overlap: coplanar faces shadow each other in Cycles (a ray leaving one starts on the other), so on the
        // inside of a bend both stop where their edges cross, and the outside is filled by a sector.
        struct Segment {
          size_t a, b;
          float length;
          GfVec3f tangent, plusA, minusA, normalA, plusB, minusB, normalB;
          bool bentA = false, bentB = false;    // cut at this key by the inside of a bend
          bool insidePlusA = false, insidePlusB = false;
          GfVec3f crossA{0.f}, crossB{0.f};     // where the edges cross
          float usedA = 0.f;                    // how much of the inner edge the cut at `a` took
        };
        std::vector<Segment> segments;
        GfVec3f lastTangent(0, 1, 0);
        for (size_t i = 0; i + 1 < n; i++) {
          GfVec3f tangent = position[i + 1] - position[i];
          const float length = tangent.Normalize();
          float slope = length > 0.f ? (half[i] - half[i + 1]) / length : 2.f;
          if (std::abs(slope) >= 1.f) {
            if (!fixedTopology) {
              continue;  // no segment, or inside the disc of a key
            }
            // A ribbon that deforms keeps every segment, however small (a sliver within the disc)
            slope = std::clamp(slope, -0.999f, 0.999f);
            if (length <= 0.f) {
              tangent = lastTangent;
            }
          }
          lastTangent = tangent;
          const float cosine = std::sqrt(1.f - slope * slope);
          Segment s;
          s.a = i;
          s.b = i + 1;
          s.length = length;
          s.tangent = tangent;
          auto offsets = [&](size_t key, GfVec3f &plus, GfVec3f &minus, GfVec3f &normal) {
            GfVec3f side = GfCross(tangent, facing[key]);
            if (side.GetLengthSq() < 1e-12f) {
              side = GfCross(tangent, std::abs(tangent[1]) < 0.99f ? GfVec3f(0, 1, 0) : GfVec3f(1, 0, 0));
            }
            side.Normalize();
            plus = (side * cosine + tangent * slope) * half[key];
            minus = (side * -cosine + tangent * slope) * half[key];
            normal = GfCross(side, tangent).GetNormalized();
          };
          offsets(i, s.plusA, s.minusA, s.normalA);
          offsets(i + 1, s.plusB, s.minusB, s.normalB);
          segments.push_back(s);
        }
        if (segments.empty()) {
          continue;
        }
        // The bends: turning left the outside is on the plus side (the right), turning right on the minus side
        for (size_t k = 0; k + 1 < segments.size(); k++) {
          Segment &in = segments[k], &out = segments[k + 1];
          const GfVec3f bend = GfCross(in.tangent, out.tangent);
          const float denominator = GfDot(bend, bend);
          const float turn = GfDot(bend, facing[in.b]);
          if (in.b == out.a && denominator > 1e-8f) {
            const bool insidePlus = turn < 0.f;
            const GfVec3f inEdge = position[in.b] + (insidePlus ? in.plusB : in.minusB);
            const GfVec3f outEdge = position[out.a] + (insidePlus ? out.plusA : out.minusA);
            const GfVec3f between = outEdge - inEdge;
            const float alongIn = GfDot(GfCross(between, out.tangent), bend) / denominator;
            const float alongOut = GfDot(GfCross(between, in.tangent), bend) / denominator;
            if (alongIn <= 0.f && alongOut >= 0.f && -alongIn < in.length - in.usedA && alongOut < out.length) {
              in.bentB = out.bentA = true;
              in.insidePlusB = out.insidePlusA = insidePlus;
              in.crossB = out.crossA = inEdge + in.tangent * alongIn;
              out.usedA = alongOut;
            }
          }
          if (fixedTopology) {
            // Both sides, as the bend may turn the other way at another motion step
            arc(in.b, in.plusB, out.plusA, true, turn > 0.f);
            arc(in.b, out.minusA, in.minusB, true, turn < 0.f);
          }
          else if (turn > 0.f) {
            arc(in.b, in.plusB, out.plusA, true);
          }
          else if (turn < 0.f) {
            arc(in.b, out.minusA, in.minusB, true);
          }
        }
        for (Segment const &s : segments) {
          const int base = int(points.size());
          // An end that is not cut gets the key between its corners with fixedTopology (on the line between them), so that it
          // has as many vertices as a cut one: minus side, key, plus side at `a`; plus side, key, minus side at `b`
          if (!s.bentA) {
            vertex(position[s.a] + s.minusA, s.normalA, s.a);
            if (fixedTopology) {
              vertex(position[s.a], s.normalA, s.a);
            }
            vertex(position[s.a] + s.plusA, s.normalA, s.a);
          }
          else if (s.insidePlusA) {
            vertex(position[s.a] + s.minusA, s.normalA, s.a);
            vertex(position[s.a], s.normalA, s.a);
            vertex(s.crossA, s.normalA, s.a);
          }
          else {
            vertex(s.crossA, s.normalA, s.a);
            vertex(position[s.a], s.normalA, s.a);
            vertex(position[s.a] + s.plusA, s.normalA, s.a);
          }
          if (!s.bentB) {
            vertex(position[s.b] + s.plusB, s.normalB, s.b);
            if (fixedTopology) {
              vertex(position[s.b], s.normalB, s.b);
            }
            vertex(position[s.b] + s.minusB, s.normalB, s.b);
          }
          else if (s.insidePlusB) {
            vertex(s.crossB, s.normalB, s.b);
            vertex(position[s.b], s.normalB, s.b);
            vertex(position[s.b] + s.minusB, s.normalB, s.b);
          }
          else {
            vertex(position[s.b] + s.plusB, s.normalB, s.b);
            vertex(position[s.b], s.normalB, s.b);
            vertex(s.crossB, s.normalB, s.b);
          }
          counts.push_back(int(points.size()) - base);
          for (int v = base; v < int(points.size()); v++) {
            indices.push_back(v);
          }
        }
        arc(segments.front().a, segments.front().minusA, segments.front().plusA, false);
        arc(segments.back().b, segments.back().plusB, segments.back().minusB, false);
        continue;
      }

      const int base = int(points.size());
      GfVec3f firstSide(0.f), lastSide(0.f);
      for (size_t i = 0; i < n; i++) {
        GfVec3f tangent = position[std::min(i + 1, n - 1)] - position[i > 0 ? i - 1 : 0];
        if (tangent.GetLengthSq() == 0.f) {
          tangent = GfVec3f(1, 0, 0);
        }
        tangent.Normalize();
        GfVec3f side = GfCross(tangent, facing[i]);
        if (side.GetLengthSq() < 1e-12f) {
          // The normal runs along the curve: any perpendicular will do
          side = GfCross(tangent, std::abs(tangent[1]) < 0.99f ? GfVec3f(0, 1, 0) : GfVec3f(1, 0, 0));
        }
        side.Normalize();
        const GfVec3f normal = GfCross(side, tangent).GetNormalized();
        vertex(position[i] - side * half[i], normal, i);
        vertex(position[i] + side * half[i], normal, i);
        if (i == 0) {
          firstSide = side * half[i];
        }
        lastSide = side * half[i];
      }
      for (size_t i = 0; i + 1 < n; i++) {
        const int a = base + int(i) * 2;
        counts.push_back(4);
        for (int v : {a, a + 1, a + 3, a + 2}) {
          indices.push_back(v);
        }
      }
      if (keys.form[curve] == Form::SmoothRoundEnds) {
        arc(0, -firstSide, firstSide, false);
        arc(n - 1, lastSide, -lastSide, false);
      }
    }
  }
}

void HdHouCyclesCurves::Finalize(HdRenderParam *renderParam)
{
  const SceneLock lock(renderParam);
  static_cast<HdHouCyclesSession *>(renderParam)->setViewDependent(GetId(), false);
  _ribbons.destroy(lock.scene);
  destroyHair(static_cast<HdHouCyclesSession *>(renderParam), lock.scene);
}

void HdHouCyclesCurves::destroyHair(HdHouCyclesSession *session, ccl::Scene *scene)
{
  if (_hair) {
    _objects.destroy(scene);
    scene->delete_node(_hair);
    _hair = nullptr;
  }
  if (_caps) {
    session->removeCaps(_caps);
    _capObjects.destroy(scene);
    scene->delete_node(_caps);
    _caps = nullptr;
  }
}

PXR_NAMESPACE_CLOSE_SCOPE
