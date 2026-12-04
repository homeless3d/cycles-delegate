#include "delegate/points.h"
#include "delegate/objectDefaults.h"
#include "delegate/curves.h"
#include "delegate/field.h"
#include "delegate/instancer.h"
#include "delegate/primvars.h"
#include "delegate/motion.h"
#include "delegate/session.h"

#include "scene/attribute.h"
#include "scene/pointcloud.h"
#include "scene/scene.h"
#include "scene/shader.h"

#include <cstdio>
#include <mutex>

#include <pxr/base/gf/quath.h>
#include <pxr/base/gf/rotation.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/tokens.h>

#include <pxr/imaging/pxOsd/tokens.h>
#include <pxr/usd/usdGeom/tokens.h>

#include <algorithm>
#include <cmath>
#include <map>
#include <set>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// The Karma Procedural LOP (deprecated since Houdini 18 but still rendered by Karma 22) authors a Points prim whose vertex
/// primvar `karma_procedural` names what Karma puts on each point at render time: "sphere" (radius `radius`, default 1,
/// colour `color`), "file" (the geometry of the file `filename`) or "vdbiso" (the iso-surface of the VDB `filename`).
/// Spheres are points of the point cloud; the other two are one mesh (_procedural) read by the HDK helper. Measured with
/// Karma 21 and 22: a file or iso-surface is moved to the point and turned by its `orient`; `radius` (where the LOP puts
/// pscale) and `color` do not apply; `file` renders polygons (flat without N) and level-set VDBs as their surface, and
/// `vdbiso` the first VDB of the file only (Karma stops on a fog volume: here it is left out with a warning).
const TfToken kKarmaProcedural("karma_procedural");
const TfToken kKarmaProceduralColor("color");
const TfToken kKarmaProceduralFile("filename");
const TfToken kKarmaProceduralOrient("orient");

VtStringArray stringValues(VtValue const &value)
{
  VtStringArray strings;
  if (value.IsHolding<VtStringArray>()) {
    strings = value.UncheckedGet<VtStringArray>();
  }
  else if (value.IsHolding<VtTokenArray>()) {
    for (TfToken const &t : value.UncheckedGet<VtTokenArray>()) {
      strings.push_back(t.GetString());
    }
  }
  return strings;
}

VtValue karmaProceduralWidths(HdSceneDelegate *delegate, SdfPath const &id, size_t count)
{
  const VtStringArray types = stringValues(delegate->Get(id, kKarmaProcedural));
  VtFloatArray radii;
  const VtValue radiusValue = VtValue::Cast<VtFloatArray>(delegate->Get(id, TfToken("radius")));
  if (radiusValue.IsHolding<VtFloatArray>()) {
    radii = radiusValue.UncheckedGet<VtFloatArray>();
  }
  VtFloatArray widths(count, 2.f);
  for (size_t i = 0; i < count; i++) {
    const std::string type = types.empty() ? std::string("sphere") : types[std::min(i, types.size() - 1)];
    if (type != "sphere") {
      if (type != "file" && type != "vdbiso") {
        static std::once_flag warned;
        std::call_once(warned, [&] {
          std::fprintf(stderr, "hdHouCycles: warning: Karma Procedural '%s' (%s) is not supported\n", type.c_str(), id.GetText());
        });
      }
      widths[i] = 0.f;  // no sphere
      continue;
    }
    widths[i] = radii.empty() ? 2.f : 2.f * radii[std::min(i, radii.size() - 1)];
  }
  return VtValue(widths);
}

/// The `file` and `vdbiso` points of a Karma Procedural as one mesh in the prim's space: each file read once, copied to every
/// point that names it, turned by the point's `orient` and moved to it. Files that cannot be read are reported once each.
HoudiniMesh karmaProceduralMesh(HdSceneDelegate *delegate, SdfPath const &id, VtVec3fArray const &points)
{
  const VtStringArray types = stringValues(delegate->Get(id, kKarmaProcedural));
  const VtStringArray files = stringValues(delegate->Get(id, kKarmaProceduralFile));
  VtQuatfArray orients;
  const VtValue orientValue = delegate->Get(id, kKarmaProceduralOrient);
  if (orientValue.IsHolding<VtQuatfArray>()) {
    orients = orientValue.UncheckedGet<VtQuatfArray>();
  }
  else if (orientValue.IsHolding<VtQuathArray>()) {
    for (GfQuath const &q : orientValue.UncheckedGet<VtQuathArray>()) {
      orients.push_back(GfQuatf(q.GetReal(), GfVec3f(q.GetImaginary())));
    }
  }
  HoudiniMesh result;
  std::map<std::pair<std::string, bool>, HoudiniMesh> loaded;
  for (size_t i = 0; i < points.size() && !types.empty() && !files.empty(); i++) {
    const std::string &type = types[std::min(i, types.size() - 1)];
    if (type != "file" && type != "vdbiso") {
      continue;
    }
    const auto key = std::make_pair(files[std::min(i, files.size() - 1)], type == "vdbiso");
    auto found = loaded.find(key);
    if (found == loaded.end()) {
      std::string error;
      found = loaded.emplace(key, HoudiniMesh()).first;
      if (!readHoudiniMesh(key.first, key.second, found->second, error)) {
        static std::mutex mutex;
        static std::set<std::string> warned;
        const std::lock_guard<std::mutex> guard(mutex);
        if (warned.insert(key.first).second) {
          std::fprintf(stderr, "hdHouCycles: warning: Karma Procedural '%s' of %s: cannot use '%s': %s\n", type.c_str(),
                       id.GetText(), key.first.c_str(), error.c_str());
        }
      }
    }
    HoudiniMesh const &mesh = found->second;
    const GfRotation rotation(i < orients.size() ? GfQuatd(orients[i]) : GfQuatd(1.0));
    const int base = int(result.points.size());
    for (GfVec3f const &p : mesh.points) {
      result.points.push_back(GfVec3f(rotation.TransformDir(GfVec3d(p))) + points[i]);
    }
    for (GfVec3f const &n : mesh.normals) {
      result.normals.push_back(GfVec3f(rotation.TransformDir(GfVec3d(n))));
    }
    result.counts.insert(result.counts.end(), mesh.counts.begin(), mesh.counts.end());
    for (int index : mesh.indices) {
      result.indices.push_back(base + index);
    }
  }
  return result;
}

}  // namespace

namespace {
constexpr float kDefaultWidth = 1.f;  // Karma's width for points that have none: one unit
constexpr int kDiscSegments = 32;
}

HdDirtyBits HdHouCyclesPoints::GetInitialDirtyBitsMask() const
{
  return HdChangeTracker::DirtyPoints | HdChangeTracker::DirtyPrimvar |
         HdChangeTracker::DirtyTransform | HdChangeTracker::DirtyVisibility |
         HdChangeTracker::DirtyInstancer | HdChangeTracker::DirtyWidths | HdChangeTracker::DirtyRenderTag | HdChangeTracker::DirtyMaterialId |
         HdChangeTracker::DirtyCategories;
}

void HdHouCyclesPoints::Sync(HdSceneDelegate *delegate,
                             HdRenderParam *renderParam,
                             HdDirtyBits *dirtyBits,
                             TfToken const &)
{
  if (*dirtyBits == HdChangeTracker::Clean) {
    return;
  }

  const SdfPath &id = GetId();
  const PrimvarScope primvarScope(delegate, id);
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);

  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    HdInterpolation interpolation;
    _karmaProcedural = findPrimvar(*this, delegate, kKarmaProcedural, interpolation);
    Style style = Spheres;
    const VtValue value = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:point_style"));
    if (!_karmaProcedural && value.IsHolding<int>() && value.UncheckedGet<int>() >= 0 && value.UncheckedGet<int>() <= 2) {
      style = Style(value.UncheckedGet<int>());
    }
    if (style != _style) {
      // Switching representation: drop the old geometry and repopulate everything
      const SceneLock lock(renderParam);
      if (_cloud) {
        _objects.destroy(lock.scene);
        lock.scene->delete_node(_cloud);
        _cloud = nullptr;
      }
      _discs.destroy(lock.scene);
      _procedural.destroy(lock.scene);
      session->setViewDependent(id, false);
      _style = style;
      *dirtyBits |= GetInitialDirtyBitsMask();
    }
  }
  if (_style != Spheres) {
    syncDiscs(delegate, renderParam, dirtyBits);
    return;
  }

  // What Hydra has, read without the scene lock: prims sync in parallel (see HdHouCyclesMesh::Sync)
  const double metersPerUnit = session->metersPerUnit();

  bool rebuildMaterial = false;
  _objects.setRenderTag(GetRenderTag());
  _objects.setPrimId(GetPrimId());
  if (*dirtyBits & HdChangeTracker::DirtyCategories) {
    _objects.setCategories(delegate->GetCategories(id));
    _objects.setSceneName(cryptomatteName(delegate, id));
    static_cast<HdHouCyclesSession *>(renderParam)->markLinksDirty();
  }
  _UpdateInstancer(delegate, dirtyBits);
  HdInstancer::_SyncInstancerAndParents(delegate->GetRenderIndex(), GetInstancerId());

  if (*dirtyBits & HdChangeTracker::DirtyMaterialId) {
    SetMaterialId(delegate->GetMaterialId(id));
    ccl::Shader *const shader = materialShader(delegate, GetMaterialId());
    rebuildMaterial = shader != _material;
    _material = shader;
  }



  _UpdateVisibility(delegate, dirtyBits);
  if (HdChangeTracker::IsVisibilityDirty(*dirtyBits, id)) {
    _objects.setVisible(IsVisible());
  }
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id)) {
    _objects.setTransform(
        sampleTransform(delegate, id, static_cast<HdHouCyclesSession *>(renderParam)), metersPerUnit);
  }
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id) ||
      HdChangeTracker::IsInstancerDirty(*dirtyBits, id))
  {
    _objects.setInstances(readInstances(*this, delegate));
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _objects.setProps(readObjectProps(*this, delegate));
  }

  bool rebuild = rebuildMaterial;
  if (*dirtyBits & HdChangeTracker::DirtyPoints) {
    const VtValue value = delegate->Get(id, HdTokens->points);
    _points = value.IsHolding<VtVec3fArray>() ? value.UncheckedGet<VtVec3fArray>() :
                                                 VtVec3fArray();
    samplePositions(delegate, session);
    _objects.setDeformAnimated(_pointSamples.animated || _widthSamples.animated || _primvarAnimated);
    rebuild = true;
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _widthScale = _karmaProcedural ? 1.f : readWidthScale(*this, delegate);
  }
  if (*dirtyBits & (HdChangeTracker::DirtyWidths | HdChangeTracker::DirtyPrimvar)) {
    _widths = VtValue();
    _widthsInterpolation = HdInterpolationConstant;
    if (_karmaProcedural) {
      _widths = karmaProceduralWidths(delegate, id, _points.size());
      _widthsInterpolation = HdInterpolationVertex;
    }
    else if (findPrimvar(*this, delegate, HdTokens->widths, _widthsInterpolation)) {
      _widths = delegate->Get(id, HdTokens->widths);
    }
    _widthSamples = {};
    if (_widths.IsHolding<VtFloatArray>()) {
      _widthSamples = sampleFloatPrimvar(delegate, id, session, HdTokens->widths, _widths.UncheckedGet<VtFloatArray>());
    }
    _objects.setDeformAnimated(_pointSamples.animated || _widthSamples.animated);
    rebuild = true;
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _colors.clear();
    _colorsInterpolation = HdInterpolationConstant;
    const TfToken &colorName = _karmaProcedural ? kKarmaProceduralColor : HdTokens->displayColor;
    if (findPrimvar(*this, delegate, colorName, _colorsInterpolation)) {
      _colors = displayColorValues(delegate->Get(id, colorName));
    }
    _objects.setColor(_colorsInterpolation == HdInterpolationConstant && !_colors.empty() ?
                          _colors[0] :
                          GfVec3f(0.8f),
                      !_colors.empty());
    _primvars = readGenericPrimvars(*this, delegate, false);
    samplePrimvarMotion(delegate, colorName, session);
    rebuild = true;
  }

  const SceneLock lock(renderParam);
  if (!_cloud) {
    _cloud = lock.scene->create_node<ccl::PointCloud>();
    _cloud->name = id.GetString();
    ccl::array<ccl::Node *> shaders(1);
    shaders[0] = lock.scene->default_surface;
    lock.scene->default_surface->tag_used(lock.scene);
    _cloud->set_used_shaders(shaders);
    _objects.attach(static_cast<HdHouCyclesSession *>(renderParam), _cloud, id);
  }

  if (rebuild) {
    _cloud->clear(true);
    VtFloatArray widths;
    if (_widths.IsHolding<VtFloatArray>()) {
      widths = _widths.UncheckedGet<VtFloatArray>();
    }
    _cloud->reserve(int(_points.size()));
    std::vector<float> radii(_points.size());
    for (size_t i = 0; i < _points.size(); i++) {
      const float width = widths.empty() ? kDefaultWidth :
                          _widthsInterpolation == HdInterpolationVertex ?
                                          widths[std::min(i, widths.size() - 1)] :
                                          widths[0];
      radii[i] = std::max(width, 0.f) * _widthScale * 0.5f;
      _cloud->add_point(ccl::make_float3(_points[i][0], _points[i][1], _points[i][2]), radii[i]);
    }

    // Deformation blur: float4 (position and radius) per point for every step but the middle one. Karma blurs the
    // `widths` samples of points too: their radius at each step (the positions stay put when only the widths move)
    TimeSamples<VtVec3fArray> positions = _pointSamples;
    std::vector<VtFloatArray> stepWidths;
    if (_widthSamples.moving() && _widthSamples.values[0].size() == widths.size()) {
      if (!positions.moving()) {
        positions.times = _widthSamples.times;
        positions.values.assign(positions.times.size(), _points);
      }
      stepWidths = resampleSteps(_widthSamples, positions.times).values;
    }
    const bool blur = positions.moving() && positions.values.size() % 2 == 1 && !_points.empty();
    _cloud->set_motion_steps(blur ? uint(positions.values.size()) : 0);
    _cloud->set_use_motion_blur(blur);
    if (blur) {
      ccl::float4 *data = _cloud->attributes.add(ccl::ATTR_STD_MOTION_VERTEX_POSITION)->data_float4();
      for (size_t s = 0; s < positions.values.size(); s++) {
        if (s == positions.values.size() / 2) {
          continue;
        }
        for (size_t i = 0; i < _points.size(); i++) {
          GfVec3f const &p = positions.values[s][i];
          float radius = radii[i];
          if (!stepWidths.empty()) {
            VtFloatArray const &w = stepWidths[s];
            radius = std::max(_widthsInterpolation == HdInterpolationVertex ? w[std::min(i, w.size() - 1)] : w[0], 0.f) *
                     _widthScale * 0.5f;
          }
          *data++ = ccl::make_float4(p[0], p[1], p[2], radius);
        }
      }
    }

    // Per-point colours (vertex/varying interpolation) are read by the displayColor shader
    ccl::array<ccl::Node *> shaders(1);
    shaders[0] = lock.scene->default_surface;
    // ...at every step over the shutter when they change (core patch 0034; a constant colour then too)
    if (!_colors.empty() && (_colorsInterpolation != HdInterpolationConstant || !_colorSteps.empty()) && !_points.empty()) {
      ccl::Attribute *attr = _cloud->attributes.add(
          ccl::ustring("displayColor"), ccl::TypeRGBA, ccl::ATTR_ELEMENT_VERTEX);
      if (!_colorSteps.empty()) {
        attr->motion_steps = int(_colorSteps.size());
        attr->resize(_cloud, ccl::ATTR_PRIM_GEOMETRY, false);
      }
      ccl::float4 *data = attr->data_float4();
      for (size_t s = 0; s < std::max<size_t>(_colorSteps.size(), 1); s++) {
        VtVec3fArray const &colors = _colorSteps.empty() ? _colors : _colorSteps[s];
        for (size_t i = 0; i < _points.size(); i++) {
          GfVec3f const &c = colors[std::min(i, colors.size() - 1)];
          *data++ = ccl::make_float4(c[0], c[1], c[2], 1.f);
        }
      }
      shaders[0] = static_cast<HdHouCyclesSession *>(renderParam)->displayColorSurface();
    }
    // Karma's `velocity` of points that move: how far each goes over the shutter
    std::vector<GenericPrimvar> primvars = _primvars;
    syncPointMovePrimvar(primvars, _pointSamples, static_cast<HdHouCyclesSession *>(renderParam)->wantsVelocity());
    for (GenericPrimvar const &primvar : primvars) {
      // Point clouds only keep per-point attributes, at every step over the shutter when they change
      const int motionSteps = int(primvar.steps.size());
      GenericAttribute const attr = addGenericAttribute(_cloud->attributes, primvar, ccl::ATTR_ELEMENT_VERTEX, false, motionSteps);
      for (int s = 0; s < std::max(motionSteps, 1); s++) {
        VtVec4fArray const &values = motionSteps ? primvar.steps[s] : primvar.values;
        for (size_t i = 0; i < _points.size(); i++) {
          attr.set(s * _points.size() + i, values[std::min(i, values.size() - 1)]);
        }
      }
    }
    if (_material) {
      shaders[0] = _material;
    }
    static_cast<ccl::Shader *>(shaders[0])->tag_used(lock.scene);
    _cloud->set_used_shaders(shaders);
    _cloud->tag_update(lock.scene, true);
  }

  if (_karmaProcedural || _procedural.created()) {
    syncProcedural(delegate, renderParam, lock.scene, *dirtyBits, rebuild);
  }
  _objects.sync(lock.scene);
  *dirtyBits = HdChangeTracker::Clean;
}

void HdHouCyclesPoints::syncProcedural(HdSceneDelegate *delegate, HdRenderParam *renderParam, ccl::Scene *scene,
                                       HdDirtyBits dirtyBits, bool rebuild)
{
  const SdfPath &id = GetId();
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  if (rebuild) {
    HoudiniMesh mesh = _karmaProcedural ? karmaProceduralMesh(delegate, id, _points) : HoudiniMesh();
    if (mesh.counts.empty()) {
      _procedural.destroy(scene);
      return;
    }
    if (!_procedural.created()) {
      _procedural.create(scene, id, session);
      dirtyBits |= GetInitialDirtyBitsMask();
    }
    _procedural.setTopology(HdMeshTopology(PxOsdOpenSubdivTokens->none, UsdGeomTokens->rightHanded,
                                           VtIntArray(mesh.counts.begin(), mesh.counts.end()),
                                           VtIntArray(mesh.indices.begin(), mesh.indices.end())),
                            id);
    _procedural.setPoints(VtVec3fArray(mesh.points.begin(), mesh.points.end()));
    _procedural.setNormals(VtValue(VtVec3fArray(mesh.normals.begin(), mesh.normals.end())), HdInterpolationFaceVarying);
  }
  if (!_procedural.created()) {
    return;
  }
  _procedural.setRenderTag(GetRenderTag());
  _procedural.setPrimId(GetPrimId());
  _procedural.setMaterial(_material);
  if (dirtyBits & HdChangeTracker::DirtyCategories) {
    _procedural.setCategories(delegate->GetCategories(id));
    _procedural.setSceneName(cryptomatteName(delegate, id));
  }
  if (HdChangeTracker::IsVisibilityDirty(dirtyBits, id)) {
    _procedural.setVisible(IsVisible());
  }
  if (HdChangeTracker::IsTransformDirty(dirtyBits, id)) {
    _procedural.setTransform(sampleTransform(delegate, id, session), session->metersPerUnit());
  }
  if (HdChangeTracker::IsTransformDirty(dirtyBits, id) || HdChangeTracker::IsInstancerDirty(dirtyBits, id)) {
    _procedural.setInstances(readInstances(*this, delegate));
  }
  if (dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _procedural.setProps(readObjectProps(*this, delegate));
  }
  _procedural.commit(scene);
}

void HdHouCyclesPoints::samplePositions(HdSceneDelegate *delegate, HdHouCyclesSession const *session)
{
  // Deformation blur: `points` samples over the shutter or, without them, Karma's Velocity Blur
  // (`primvars:karma:object:vblur`, off by default) from `velocities` and `accelerations`
  _pointSamples = {};
  _pointSamples.times = {0.f};
  _pointSamples.values = {_points};
  if (_points.empty()) {
    return;
  }
  const SdfPath &id = GetId();
  const VtValue blur = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:vblur"));
  const int velocityBlur = blur.IsHolding<int>() ? blur.UncheckedGet<int>() : 0;
  _pointSamples = samplePoints(delegate, id, session, _points, velocityBlur);
  _points = _pointSamples.values[_pointSamples.values.size() / 2];
}

void HdHouCyclesPoints::syncDiscs(HdSceneDelegate *delegate, HdRenderParam *renderParam, HdDirtyBits *dirtyBits)
{
  const SdfPath &id = GetId();
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  const double metersPerUnit = session->metersPerUnit();

  // Read and built without the scene lock, which only the commit below needs (see HdHouCyclesMesh::Sync)
  _discs.prepare(session);
  _discs.setRenderTag(GetRenderTag());
  _discs.setPrimId(GetPrimId());
  if (*dirtyBits & HdChangeTracker::DirtyCategories) {
    _discs.setCategories(delegate->GetCategories(id));
    _discs.setSceneName(cryptomatteName(delegate, id));
    session->markLinksDirty();
  }
  _UpdateInstancer(delegate, dirtyBits);
  HdInstancer::_SyncInstancerAndParents(delegate->GetRenderIndex(), GetInstancerId());
  if (*dirtyBits & HdChangeTracker::DirtyMaterialId) {
    SetMaterialId(delegate->GetMaterialId(id));
    _discs.setMaterial(materialShader(delegate, GetMaterialId()));
  }
  _UpdateVisibility(delegate, dirtyBits);
  if (HdChangeTracker::IsVisibilityDirty(*dirtyBits, id)) {
    _discs.setVisible(IsVisible());
  }
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id)) {
    _discs.setTransform(sampleTransform(delegate, id, session), metersPerUnit);
  }
  bool instancesChanged = false;
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id) || HdChangeTracker::IsInstancerDirty(*dirtyBits, id)) {
    _instances = readInstances(*this, delegate);
    _discs.setInstances(_instances);
    instancesChanged = true;
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _discs.setProps(readObjectProps(*this, delegate));
  }

  if (*dirtyBits & HdChangeTracker::DirtyPoints) {
    const VtValue value = delegate->Get(id, HdTokens->points);
    _points = value.IsHolding<VtVec3fArray>() ? value.UncheckedGet<VtVec3fArray>() : VtVec3fArray();
    samplePositions(delegate, session);
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _widthScale = readWidthScale(*this, delegate);
  }
  if (*dirtyBits & (HdChangeTracker::DirtyWidths | HdChangeTracker::DirtyPrimvar)) {
    _widths = VtValue();
    _widthsInterpolation = HdInterpolationConstant;
    if (findPrimvar(*this, delegate, HdTokens->widths, _widthsInterpolation)) {
      _widths = delegate->Get(id, HdTokens->widths);
    }
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _colors.clear();
    _colorsInterpolation = HdInterpolationConstant;
    if (findPrimvar(*this, delegate, HdTokens->displayColor, _colorsInterpolation)) {
      _colors = displayColorValues(delegate->Get(id, HdTokens->displayColor));
    }
    _primvars = readGenericPrimvars(*this, delegate, false);
    samplePrimvarMotion(delegate, HdTokens->displayColor, session);
  }

  const HdDirtyBits shapeBits = HdChangeTracker::DirtyPoints | HdChangeTracker::DirtyWidths |
                                HdChangeTracker::DirtyPrimvar | HdChangeTracker::DirtyTransform;
  if ((*dirtyBits & shapeBits) || (instancesChanged && (_baked || _instances.instanced))) {
    VtVec3fArray normals;
    HdInterpolation interpolation;
    if (_style == OrientedDiscs && findPrimvar(*this, delegate, HdTokens->normals, interpolation)) {
      const VtValue value = delegate->Get(id, HdTokens->normals);
      if (value.IsHolding<VtVec3fArray>()) {
        normals = value.UncheckedGet<VtVec3fArray>();
      }
    }
    HdHouCyclesSession::View const &view = session->view();
    session->setViewDependent(id, normals.empty());
    const GfMatrix4d localToWorld = delegate->GetTransform(id);

    // Camera-facing discs of instances face the camera from each instance, so every instance gets its
    // own copy of the discs in world space (and the object carries no instances). Without that they are
    // built once, in the prim's space, facing the camera as seen from the prototype.
    struct Frame {
      GfMatrix4d toWorld;  // identity in the prim's own space
      float scale;
      GfVec3f eyeDirection;
      GfVec3d eyePosition;
    };
    std::vector<Frame> frames;
    constexpr size_t kMaxBakedDiscs = 20000;
    const bool bake = normals.empty() && _instances.instanced && !_instances.transforms.empty() &&
                      _instances.transforms.size() * _points.size() <= kMaxBakedDiscs;
    if (bake) {
      for (GfMatrix4d const &instance : _instances.transforms) {
        const GfMatrix4d toWorld = localToWorld * instance;
        frames.push_back({toWorld, float(std::cbrt(std::abs(toWorld.GetDeterminant3()))),
                          GfVec3f(view.towardsEye), view.position});
      }
    }
    else {
      const GfMatrix4d toLocal = localToWorld.GetInverse();
      frames.push_back({GfMatrix4d(1.0), 1.f, GfVec3f(toLocal.TransformDir(view.towardsEye).GetNormalized()),
                        toLocal.Transform(view.position)});
    }

    VtFloatArray widths;
    if (_widths.IsHolding<VtFloatArray>()) {
      widths = _widths.UncheckedGet<VtFloatArray>();
    }
    const size_t count = _points.size();
    const size_t discs = count * frames.size();
    VtVec3fArray points(discs * kDiscSegments), faceNormals(discs * kDiscSegments);
    VtIntArray counts, indices;
    counts.assign(discs, kDiscSegments);
    indices.resize(discs * kDiscSegments);
    VtVec3fArray colors;
    std::vector<VtVec3fArray> colorSteps(_colorSteps.size());  // per disc, at every step over the shutter
    const bool perPointColor = !_colors.empty() && (_colorsInterpolation != HdInterpolationConstant || !_colorSteps.empty());
    // per-point primvars are copied to the 32 corners of each disc; constant ones stay constant
    std::vector<GenericPrimvar> generic;
    for (GenericPrimvar const &primvar : _primvars) {
      const bool constant = primvar.interpolation == HdInterpolationConstant || primvar.interpolation == HdInterpolationUniform;
      generic.push_back({primvar.name, constant ? HdInterpolationConstant : HdInterpolationVertex, primvar.components,
                         constant ? VtVec4fArray{primvar.values[0]} : VtVec4fArray()});
      for (VtVec4fArray const &step : primvar.steps) {
        generic.back().steps.push_back(constant ? VtVec4fArray{step[0]} : VtVec4fArray());
      }
    }
    size_t disc = 0;
    for (Frame const &frame : frames) {
      for (size_t i = 0; i < count; i++, disc++) {
        const float width = widths.empty() ? kDefaultWidth :
                            _widthsInterpolation == HdInterpolationVertex ? widths[std::min(i, widths.size() - 1)] :
                                                                            widths[0];
        const GfVec3f center = bake ? GfVec3f(frame.toWorld.Transform(GfVec3d(_points[i]))) : _points[i];
        GfVec3f normal = frame.eyeDirection;
        if (i < normals.size() && normals[i].GetLengthSq() > 0.f) {
          normal = normals[i].GetNormalized();
        }
        else if (!view.orthographic) {
          const GfVec3d toEye = frame.eyePosition - GfVec3d(center);
          if (toEye.GetLengthSq() > 0) {
            normal = GfVec3f(toEye.GetNormalized());
          }
        }
        const GfVec3f up = std::abs(normal[1]) < 0.99f ? GfVec3f(0, 1, 0) : GfVec3f(1, 0, 0);
        const GfVec3f tangent = GfCross(up, normal).GetNormalized();
        const GfVec3f bitangent = GfCross(normal, tangent);
        const float radius = std::max(width, 0.f) * _widthScale * 0.5f * frame.scale;
        for (int k = 0; k < kDiscSegments; k++) {
          const float angle = 2.f * float(M_PI) * k / kDiscSegments;
          points[disc * kDiscSegments + k] = center + (tangent * std::cos(angle) + bitangent * std::sin(angle)) * radius;
          faceNormals[disc * kDiscSegments + k] = normal;
          indices[disc * kDiscSegments + k] = int(disc * kDiscSegments + k);
        }
        if (perPointColor) {
          colors.push_back(_colors[std::min(i, _colors.size() - 1)]);
          for (size_t s = 0; s < _colorSteps.size(); s++) {
            colorSteps[s].push_back(_colorSteps[s][std::min(i, _colorSteps[s].size() - 1)]);
          }
        }
        for (size_t m = 0; m < generic.size(); m++) {
          if (generic[m].interpolation == HdInterpolationVertex) {
            GfVec4f const &v = _primvars[m].values[std::min(i, _primvars[m].values.size() - 1)];
            for (int k = 0; k < kDiscSegments; k++) {
              generic[m].values.push_back(v);
            }
            for (size_t s = 0; s < generic[m].steps.size(); s++) {
              VtVec4fArray const &step = _primvars[m].steps[s];
              for (int k = 0; k < kDiscSegments; k++) {
                generic[m].steps[s].push_back(step[std::min(i, step.size() - 1)]);
              }
            }
          }
        }
      }
    }
    _discs.setTopology(HdMeshTopology(PxOsdOpenSubdivTokens->none, UsdGeomTokens->rightHanded, counts, indices), id);
    // Deformation blur: each disc moves rigidly with its point, keeping the orientation it has at the frame
    TimeSamples<VtVec3fArray> moving = _pointSamples;
    if (!bake) {
      for (VtVec3fArray &step : moving.values) {
        VtVec3fArray corners(points.size());
        for (size_t i = 0; i < count; i++) {
          const GfVec3f offset = step[i] - _points[i];
          for (int k = 0; k < kDiscSegments; k++) {
            corners[i * kDiscSegments + k] = points[i * kDiscSegments + k] + offset;
          }
        }
        step = std::move(corners);
      }
    }
    else {
      moving = TimeSamples<VtVec3fArray>();  // baked copies do not move with the points
      moving.times = {0.f};
      moving.values = {points};
    }
    _discs.setPoints(moving);
    _discs.setNormals(VtValue(faceNormals), HdInterpolationVertex);
    _discs.setPrimvars(std::move(generic));
    if (perPointColor) {
      _discs.setDisplayColors(colors, HdInterpolationUniform, session->displayColorSurface());
      _discs.setDisplayColorSteps(std::move(colorSteps));
    }
    else {
      _discs.setDisplayColors(_colors, HdInterpolationConstant, session->displayColorSurface());
    }

    // Baked copies are in world space: the object carries neither the prim's transform nor instances
    if (bake) {
      _discs.setTransform(GfMatrix4d(1.0), metersPerUnit);
      _discs.setInstances(ObjectInstances());
    }
    else if (_baked) {
      _discs.setTransform(sampleTransform(delegate, id, session), metersPerUnit);
      _discs.setInstances(_instances);
    }
    _baked = bake;
  }

  const SceneLock lock(renderParam);
  _discs.create(lock.scene, id, session);
  _discs.commit(lock.scene);
  *dirtyBits = HdChangeTracker::Clean;
}

void HdHouCyclesPoints::samplePrimvarMotion(HdSceneDelegate *delegate, TfToken const &colorName, HdHouCyclesSession const *session)
{
  _colorSteps.clear();
  _primvarAnimated = false;
  float open, close;
  if (!_colors.empty()) {
    const TimeSamples<VtVec3fArray> samples = sampleVec3Primvar(delegate, GetId(), session, colorName, _colors);
    _primvarAnimated = samples.animated;
    if (session->shutterInterval(&open, &close)) {
      _colorSteps = shutterSteps(samples, open, close);
    }
  }
  _primvarAnimated |= samplePrimvarSteps(_primvars, delegate, GetId(), session, false);
  _objects.setDeformAnimated(_pointSamples.animated || _widthSamples.animated || _primvarAnimated);
}

void HdHouCyclesPoints::Finalize(HdRenderParam *renderParam)
{
  const SceneLock lock(renderParam);
  static_cast<HdHouCyclesSession *>(renderParam)->setViewDependent(GetId(), false);
  _discs.destroy(lock.scene);
  _procedural.destroy(lock.scene);
  if (!_cloud) {
    return;
  }
  _objects.destroy(lock.scene);
  lock.scene->delete_node(_cloud);
  _cloud = nullptr;
}

PXR_NAMESPACE_CLOSE_SCOPE
