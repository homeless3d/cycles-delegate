#include "delegate/mesh.h"
#include "delegate/objectDefaults.h"
#include "delegate/volumeSettings.h"
#include "delegate/lightgroup.h"
#include "delegate/instancer.h"
#include "delegate/primvars.h"
#include "delegate/motion.h"
#include "delegate/session.h"
#include "delegate/util.h"

#include "scene/light.h"
#include "scene/scene.h"

#include <algorithm>

#include <pxr/imaging/hd/extComputationUtils.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/imaging/pxOsd/tokens.h>

PXR_NAMESPACE_OPEN_SCOPE

HdDirtyBits HdHouCyclesMesh::GetInitialDirtyBitsMask() const
{
  return HdChangeTracker::DirtyTopology | HdChangeTracker::DirtyPoints |
         HdChangeTracker::DirtyNormals | HdChangeTracker::DirtySubdivTags |
         HdChangeTracker::DirtyTransform |
         HdChangeTracker::DirtyVisibility | HdChangeTracker::DirtyPrimvar |
         HdChangeTracker::DirtyInstancer | HdChangeTracker::DirtyRenderTag | HdChangeTracker::DirtyMaterialId |
         HdChangeTracker::DirtyCategories;
}

HdDirtyBits HdHouCyclesMesh::_PropagateDirtyBits(HdDirtyBits bits) const
{
  // Topology changes clear the Cycles mesh, so everything must be repopulated (face-varying
  // primvars such as UVs are laid out by the topology)
  if (bits & HdChangeTracker::DirtyTopology) {
    bits |= HdChangeTracker::DirtyPoints | HdChangeTracker::DirtyPrimvar;
  }
  return bits;
}

namespace {
/// Points that an ExtComputation computes, evaluated on the CPU: UsdSkel skinning in Hydra, which is how Houdini 22's Crowd
/// procedural hands over its agents unless it bakes them (M09_crowd_procedural). Only the frame's pose: no deformation blur.
VtValue computedPoints(HdSceneDelegate *delegate, SdfPath const &id, HdExtComputationPrimvarDescriptor *source)
{
  for (HdExtComputationPrimvarDescriptor const &desc : delegate->GetExtComputationPrimvarDescriptors(id, HdInterpolationVertex)) {
    if (desc.name == HdTokens->points) {
      const HdExtComputationUtils::ValueStore values = HdExtComputationUtils::GetComputedPrimvarValues({desc}, delegate);
      const auto it = values.find(desc.name);
      *source = desc;
      return it == values.end() ? VtValue() : it->second;
    }
  }
  return VtValue();
}

/// How finely a subdivision or displaced surface is diced, as Karma does: a dicing rate in pixels
/// (`primvars:cycles:object:dicing_rate`) over Karma's `dicingquality` (rate = 1 / quality, Karma's default 0.5),
/// and at most 2^`dicingdepthmax` rows and columns a face (Karma's -1, no limit of its own: Cycles' 6).
/// Displacement of the bound material: how it is applied (bump, true or both). Cycles' own
/// `primvars:cycles:object:displacement_method` wins over Karma's `primvars:karma:object:truedisplace` (0 bump,
/// 1 true, 2 disabled, 3 both).
void syncDisplacement(HdRprim const &prim,
                      HdSceneDelegate *delegate,
                      HdHouCyclesMeshObject &geometry,
                      HdHouCyclesSession *session,
                      ccl::Scene *scene)
{
  const SdfPath &id = prim.GetId();
  float rate = 2.f;
  const VtValue cyclesRate = VtValue::Cast<float>(objectSetting(delegate, id, "cycles:object:dicing_rate", nullptr));
  const VtValue karmaQuality = VtValue::Cast<float>(objectSetting(delegate, id, nullptr, "karma:object:dicingquality"));
  if (cyclesRate.IsHolding<float>() && cyclesRate.UncheckedGet<float>() > 0.f) {
    rate = cyclesRate.UncheckedGet<float>();
  }
  else if (karmaQuality.IsHolding<float>() && karmaQuality.UncheckedGet<float>() > 0.f) {
    rate = 1.f / karmaQuality.UncheckedGet<float>();
  }
  int maxLevel = 6;
  const VtValue depthMax = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:dicingdepthmax"));
  if (depthMax.IsHolding<int>() && depthMax.UncheckedGet<int>() >= 0) {
    maxLevel = depthMax.UncheckedGet<int>();
  }

  auto *material = static_cast<HdHouCyclesMaterial *>(
      delegate->GetRenderIndex().GetSprim(HdPrimTypeTokens->material, prim.GetMaterialId()));
  if (!material || !material->hasDisplacement()) {
    geometry.setDisplacement(false, rate, maxLevel);
    return;
  }
  int method = 1;
  const VtValue displace = objectSetting(delegate, id, "cycles:object:displacement_method", "karma:object:truedisplace");
  if (displace.IsHolding<std::string>() || displace.IsHolding<TfToken>()) {
    const std::string name = stringValue(displace);
    method = name == "bump" ? 0 : name == "both" ? 2 : 1;
  }
  else if (!displace.IsEmpty()) {
    const VtValue v = VtValue::Cast<int>(displace);
    const int style = v.IsHolding<int>() ? v.UncheckedGet<int>() : 1;
    method = style == 1 ? 1 : style == 3 ? 2 : 0;  // "disabled" has no per-object switch in Cycles: bump
  }
  // the shader with this object's method (a copy of the material's when it differs from the material's own)
  geometry.setMaterial(material->shaderForDisplacement(method, session, scene));
  geometry.setDisplacement(method != 0, rate, maxLevel);
}
}  // namespace

void HdHouCyclesMesh::Sync(HdSceneDelegate *delegate,
                           HdRenderParam *renderParam,
                           HdDirtyBits *dirtyBits,
                           TfToken const &)
{
  if (*dirtyBits == HdChangeTracker::Clean) {
    return;
  }

  const SdfPath &id = GetId();
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  const PrimvarScope primvars(delegate, id);
  const double metersPerUnit = session->metersPerUnit();

  // First everything that is read from Hydra, into the prim's own data and without the Cycles scene: Hydra syncs the prims in
  // parallel, and under the scene lock they would wait for each other while they read (nine tenths of the sync of a small mesh,
  // tools/bench_sync.sh). Nothing above the lock below touches a Cycles node or changes the session.
  _geometry.prepare(session);
  _geometry.setRenderTag(GetRenderTag());
  _geometry.setPrimId(GetPrimId());
  const bool categoriesDirty = (*dirtyBits & HdChangeTracker::DirtyCategories) != 0;
  if (categoriesDirty) {
    _geometry.setCategories(delegate->GetCategories(id));
    _geometry.setSceneName(cryptomatteName(delegate, id));
  }

  _UpdateInstancer(delegate, dirtyBits);
  HdInstancer::_SyncInstancerAndParents(delegate->GetRenderIndex(), GetInstancerId());

  if (*dirtyBits & HdChangeTracker::DirtyMaterialId) {
    SetMaterialId(delegate->GetMaterialId(id));
    _geometry.setMaterial(materialShader(delegate, GetMaterialId()));
  }
  const MeshLightSpec lightSpec = readMeshLight(delegate, id);
  auto *const material = static_cast<HdHouCyclesMaterial *>(
      delegate->GetRenderIndex().GetSprim(HdPrimTypeTokens->material, GetMaterialId()));

  _UpdateVisibility(delegate, dirtyBits);
  if (HdChangeTracker::IsVisibilityDirty(*dirtyBits, id)) {
    _geometry.setVisible(IsVisible() && !_isPortal);
  }

  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id)) {
    _geometry.setTransform(sampleTransform(delegate, id, session), metersPerUnit);
  }

  // One topology for everything below: GetMeshTopology returns by value and the scene delegate builds it anew on every call
  // (a range-for over `GetMeshTopology(delegate).GetGeomSubsets()` would also iterate the subsets of a destroyed topology:
  // Houdini 22 frees them, so the loop read and incremented reference counts in freed memory)
  const bool topologyDirty = HdChangeTracker::IsTopologyDirty(*dirtyBits, id);
  const bool subdivDirty = topologyDirty || HdChangeTracker::IsSubdivTagsDirty(*dirtyBits, id);
  const bool subsetsDirty = topologyDirty || (*dirtyBits & HdChangeTracker::DirtyMaterialId);
  if (subdivDirty || subsetsDirty) {
    const HdMeshTopology topology = GetMeshTopology(delegate);
    if (topologyDirty) {
      _geometry.setTopology(topology, id);
    }
    if (subsetsDirty) {
      std::vector<HdHouCyclesMeshObject::Subset> subsets;
      SdfPathVector materials{GetMaterialId()};  // what a change of some material is checked against (resyncGeometry)
      for (HdGeomSubset const &subset : topology.GetGeomSubsets()) {
        // Face sets are the only subset type. Do not test `type`: Houdini 22 leaves it uninitialised
        subsets.push_back({subset.indices, materialShader(delegate, subset.materialId)});
        materials.push_back(subset.materialId);
      }
      _geometry.setSubsets(std::move(subsets));
      _geometry.setMaterials(std::move(materials));
    }
    if (subdivDirty) {
      const TfToken scheme = topology.GetScheme();
      const bool subdivide = scheme == PxOsdOpenSubdivTokens->catmullClark;
      // Karma does not refine Loop meshes either: they render as their control mesh, shaded smooth
      const bool loop = scheme == PxOsdOpenSubdivTokens->loop;
      _geometry.setSmoothWithoutNormals(subdivide || loop);
      _geometry.setSubdivision(subdivide, delegate->GetSubdivTags(id));
    }
  }

  if (*dirtyBits & (HdChangeTracker::DirtyNormals | HdChangeTracker::DirtyPrimvar |
                    HdChangeTracker::DirtyTopology))
  {
    bool found = false;
    for (HdInterpolation interpolation : {HdInterpolationVertex, HdInterpolationFaceVarying}) {
      for (HdPrimvarDescriptor const &desc : primvars.descriptors(interpolation)) {
        if (desc.name == HdTokens->normals) {
          _geometry.setNormals(delegate->Get(id, HdTokens->normals), interpolation);
          found = true;
        }
      }
    }
    if (!found) {
      _geometry.setNormals(VtValue(), HdInterpolationVertex);
    }
  }

  if (*dirtyBits & (HdChangeTracker::DirtyPoints | HdChangeTracker::DirtyPrimvar)) {
    VtValue value = delegate->Get(id, HdTokens->points);
    HdExtComputationPrimvarDescriptor computed;
    if (!value.IsHolding<VtVec3fArray>()) {
      value = computedPoints(delegate, id, &computed);
    }
    if (value.IsHolding<VtVec3fArray>()) {
      // Karma's "Velocity Blur" (primvars:karma:object:vblur) is off by default
      const VtValue blur = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:vblur"));
      const int velocityBlur = blur.IsHolding<int>() ? blur.UncheckedGet<int>() : 0;
      _geometry.setPoints(samplePoints(delegate, id, session, value.UncheckedGet<VtVec3fArray>(), velocityBlur,
                                       computed.name.IsEmpty() ? nullptr : &computed));
    }
    else {
      TF_WARN("Invalid points for %s", id.GetText());
    }
  }

  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id) ||
      HdChangeTracker::IsInstancerDirty(*dirtyBits, id))
  {
    _geometry.setInstances(readInstances(*this, delegate));
  }

  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _geometry.setProps(readObjectProps(*this, delegate));
    {
      // Refinement level of a deforming subdivision surface (0: from the face count)
      int level = 0;
      HdInterpolation interpolation;
      const TfToken name("cycles:object:subd_motion_level");
      if (findPrimvar(*this, delegate, name, interpolation)) {
        const VtValue v = VtValue::Cast<int>(delegate->Get(id, name));
        level = v.IsHolding<int>() ? std::clamp(v.UncheckedGet<int>(), 0, 5) : 0;
      }
      _geometry.setSubdMotionLevel(level);
    }
    _geometry.setLightGroup(lightGroupOfPrim(*this, delegate));
    _geometry.syncUVs(*this, delegate);
    _geometry.syncPrimvars(*this, delegate);
    _geometry.syncDisplayColor(*this, delegate, session->displayColorSurface());
  }

  // Karma's Is Portal (`karma:object:isportal`): the mesh is not drawn, the dome light only comes in through it. Karma 22
  // renders a quad with it as its Portal Light of the same size (measured: either winding, invisible to the camera,
  // M09_geometry_portal). Cycles' portals are rectangles, so each planar rectangle of the mesh becomes a portal on each side
  // (Cycles' portal faces one way); other faces have no Cycles equivalent and are left out with a warning.
  const bool portalsDirty = (*dirtyBits & (HdChangeTracker::DirtyPrimvar | HdChangeTracker::DirtyPoints |
                                           HdChangeTracker::DirtyTopology | HdChangeTracker::DirtyTransform)) != 0;
  bool portal = _isPortal;
  if (portalsDirty) {
    const VtValue flag = VtValue::Cast<int>(objectSetting(delegate, id, "cycles:object:isportal", "karma:object:isportal"));
    portal = flag.IsHolding<int>() && flag.UncheckedGet<int>() != 0;
  }

  // Now the Cycles scene: its nodes, and what the session keeps of the prim
  bool build = false;
  {
    const SceneLock lock(renderParam);
    _geometry.create(lock.scene, id, session);
    if (categoriesDirty) {
      session->markLinksDirty();
    }
    if (*dirtyBits & (HdChangeTracker::DirtyMaterialId | HdChangeTracker::DirtyPrimvar)) {
      syncDisplacement(*this, delegate, _geometry, session, lock.scene);
      syncMeshVolumeSettings(*this, delegate, _geometry, session, lock.scene);
    }
    _geometry.setEmission(lightSpec, metersPerUnit);
    _geometry.setMaterialObject(material);
    if (portalsDirty) {
      syncPortals(delegate, lock.scene, metersPerUnit, portal);
    }
    build = _geometry.beginCommit(lock.scene);
  }
  // The Cycles mesh is built without the lock (triangulation, normals, attributes, tangents: most of the sync of a big mesh,
  // the internal QA notes), so that the prims of a stage build theirs in parallel
  if (build) {
    _geometry.build(session->scene());
  }
  const SceneLock lock(renderParam);
  _geometry.finishCommit(lock.scene);
  session->setViewDependent(id, _geometry.dicingFollowsView());
  *dirtyBits = HdChangeTracker::Clean;
}

void HdHouCyclesMesh::syncPortals(HdSceneDelegate *delegate, ccl::Scene *scene, double metersPerUnit, bool portal)
{
  const SdfPath &id = GetId();
  for (ccl::Light *light : _portals) {
    scene->delete_node(light);
  }
  _portals.clear();
  if (portal != _isPortal) {
    _isPortal = portal;
    _geometry.setVisible(IsVisible() && !_isPortal);
  }
  if (!portal) {
    return;
  }
  const VtValue value = delegate->Get(id, HdTokens->points);
  if (!value.IsHolding<VtVec3fArray>()) {
    return;
  }
  VtVec3fArray const &points = value.UncheckedGet<VtVec3fArray>();
  const HdMeshTopology topology = GetMeshTopology(delegate);
  VtIntArray const &counts = topology.GetFaceVertexCounts();
  VtIntArray const &indices = topology.GetFaceVertexIndices();
  const GfMatrix4d toWorld = delegate->GetTransform(id);
  const ccl::Transform unit = ccl::transform_scale(ccl::make_float3(float(metersPerUnit)));
  size_t offset = 0, skipped = 0;
  for (int count : counts) {
    GfVec3d p[4];
    bool valid = count == 4 && offset + 4 <= indices.size();
    for (int k = 0; valid && k < 4; k++) {
      const int index = indices[offset + k];
      valid = index >= 0 && size_t(index) < points.size();
      p[k] = valid ? toWorld.Transform(GfVec3d(points[index])) : GfVec3d(0.0);
    }
    offset += count;
    const GfVec3d u = p[1] - p[0], v = p[3] - p[0];
    const double lu = u.GetLength(), lv = v.GetLength();
    // a rectangle: the fourth corner closes the parallelogram and the sides are square to each other
    valid = valid && lu > 0.0 && lv > 0.0 && (p[2] - (p[0] + u + v)).GetLength() < 1e-3 * (lu + lv) &&
            std::abs(GfDot(u, v)) < 1e-3 * lu * lv;
    if (!valid) {
      skipped++;
      continue;
    }
    const GfVec3d centre = (p[0] + p[2]) * 0.5;
    for (int side = 0; side < 2; side++) {
      const GfVec3d axisU = u / lu, axisV = (side == 0 ? v : -v) / lv;
      const GfVec3d normal = GfCross(axisU, axisV);
      GfMatrix4d frame(1.0);
      frame.SetRow(0, GfVec4d(axisU[0], axisU[1], axisU[2], 0.0));
      frame.SetRow(1, GfVec4d(axisV[0], axisV[1], axisV[2], 0.0));
      frame.SetRow(2, GfVec4d(normal[0], normal[1], normal[2], 0.0));
      frame.SetRow(3, GfVec4d(centre[0], centre[1], centre[2], 1.0));
      ccl::Light *light = scene->create_node<ccl::Light>();
      light->name = id.GetString() + "/portal" + std::to_string(_portals.size());
      light->set_light_type(ccl::LIGHT_AREA);
      light->set_is_portal(true);
      light->set_size(1.f);
      light->set_sizeu(float(lu));
      light->set_sizev(float(lv));
      light->set_tfm(unit * convertTransform(frame));
      light->set_shader(scene->default_light);
      light->tag_update(scene);
      _portals.push_back(light);
    }
  }
  if (skipped) {
    TF_WARN("%s: %zu faces of a portal mesh are not planar rectangles and are left out (Cycles' portals are rectangles)",
            id.GetText(), skipped);
  }
}

void HdHouCyclesMesh::Finalize(HdRenderParam *renderParam)
{
  static_cast<HdHouCyclesSession *>(renderParam)->setViewDependent(GetId(), false);
  const SceneLock lock(renderParam);
  for (ccl::Light *light : _portals) {
    lock.scene->delete_node(light);
  }
  _portals.clear();
  _geometry.destroy(lock.scene);
}

PXR_NAMESPACE_CLOSE_SCOPE
