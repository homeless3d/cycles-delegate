#include "delegate/implicit.h"
#include "delegate/instancer.h"
#include "delegate/primvars.h"
#include "delegate/volumeSettings.h"
#include "delegate/motion.h"
#include "delegate/session.h"

#include "scene/scene.h"

#include <cmath>
#include <vector>

#include <pxr/base/gf/matrix4d.h>
#include <pxr/imaging/hd/planeSchema.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/imaging/hd/sceneIndex.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/usd/usdGeom/tokens.h>
#include <pxr/imaging/pxOsd/meshTopology.h>
#include <pxr/imaging/pxOsd/tokens.h>
#include <pxr/usdImaging/usdImaging/implicitSurfaceMeshUtils.h>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

double doubleParam(HdSceneDelegate *delegate, SdfPath const &id, char const *name, double fallback)
{
  const VtValue value = delegate->Get(id, TfToken(name));
  return value.IsEmpty() ? fallback : VtValue::Cast<double>(value).GetWithDefault(fallback);
}

TfToken axisParam(HdSceneDelegate *delegate, SdfPath const &id)
{
  const VtValue value = delegate->Get(id, TfToken("axis"));
  return value.IsHolding<TfToken>() ? value.UncheckedGet<TfToken>() : TfToken("Z");
}

/// UsdGeomPlane has no legacy scene delegate adapter, so its parameters only exist in the scene
/// index data source.
void planeParams(HdSceneDelegate *delegate, SdfPath const &id, double &width, double &length, TfToken &axis)
{
  const HdSceneIndexBaseRefPtr index = delegate->GetRenderIndex().GetTerminalSceneIndex();
  if (!index) {
    return;
  }
  const HdPlaneSchema schema = HdPlaneSchema::GetFromParent(index->GetPrim(id).dataSource);
  if (!schema) {
    return;
  }
  if (HdDoubleDataSourceHandle v = schema.GetWidth()) {
    width = v->GetTypedValue(0.0f);
  }
  if (HdDoubleDataSourceHandle v = schema.GetLength()) {
    length = v->GetTypedValue(0.0f);
  }
  if (HdTokenDataSourceHandle v = schema.GetAxis()) {
    axis = v->GetTypedValue(0.0f);
  }
}

VtVec3fArray transformed(VtVec3fArray const &points, GfMatrix4d const &m)
{
  VtVec3fArray out(points.size());
  for (size_t i = 0; i < points.size(); i++) {
    out[i] = GfVec3f(m.Transform(GfVec3d(points[i])));
  }
  return out;
}

}  // namespace

bool HdHouCyclesImplicit::isImplicitType(TfToken const &type)
{
  for (TfToken const &t : supportedTypes()) {
    if (t == type) {
      return true;
    }
  }
  return false;
}

TfTokenVector const &HdHouCyclesImplicit::supportedTypes()
{
  static const TfTokenVector types = {HdPrimTypeTokens->sphere,
                                      HdPrimTypeTokens->cube,
                                      HdPrimTypeTokens->cone,
                                      HdPrimTypeTokens->cylinder,
                                      HdPrimTypeTokens->capsule,
                                      HdPrimTypeTokens->plane};
  return types;
}

HdDirtyBits HdHouCyclesImplicit::GetInitialDirtyBitsMask() const
{
  return HdChangeTracker::DirtyTopology | HdChangeTracker::DirtyPoints |
         HdChangeTracker::DirtyParams | HdChangeTracker::DirtyTransform |
         HdChangeTracker::DirtyVisibility | HdChangeTracker::DirtyPrimvar |
         HdChangeTracker::DirtyInstancer | HdChangeTracker::DirtyRenderTag | HdChangeTracker::DirtyMaterialId |
         HdChangeTracker::DirtyCategories;
}

TfTokenVector const &HdHouCyclesImplicit::GetBuiltinPrimvarNames() const
{
  static const TfTokenVector names;
  return names;
}

void HdHouCyclesImplicit::Sync(HdSceneDelegate *delegate,
                               HdRenderParam *renderParam,
                               HdDirtyBits *dirtyBits,
                               TfToken const &)
{
  if (*dirtyBits == HdChangeTracker::Clean) {
    return;
  }

  const SdfPath &id = GetId();
  const PrimvarScope primvarScope(delegate, id);
  const double metersPerUnit = static_cast<HdHouCyclesSession *>(renderParam)->metersPerUnit();

  // Read from Hydra without the scene lock, which the end of the sync takes (see HdHouCyclesMesh::Sync)
  _geometry.prepare(static_cast<HdHouCyclesSession *>(renderParam));
  _geometry.setRenderTag(GetRenderTag());
  _geometry.setPrimId(GetPrimId());
  if (*dirtyBits & HdChangeTracker::DirtyCategories) {
    _geometry.setCategories(delegate->GetCategories(id));
    _geometry.setSceneName(cryptomatteName(delegate, id));
    static_cast<HdHouCyclesSession *>(renderParam)->markLinksDirty();
  }

  _UpdateInstancer(delegate, dirtyBits);
  HdInstancer::_SyncInstancerAndParents(delegate->GetRenderIndex(), GetInstancerId());

  if (*dirtyBits & HdChangeTracker::DirtyMaterialId) {
    SetMaterialId(delegate->GetMaterialId(id));
    _geometry.setMaterial(materialShader(delegate, GetMaterialId()));
  }
  const bool volumeSettingsDirty = (*dirtyBits & (HdChangeTracker::DirtyMaterialId | HdChangeTracker::DirtyPrimvar)) != 0;
  const MeshLightSpec lightSpec = readMeshLight(delegate, id);
  auto *const material = static_cast<HdHouCyclesMaterial *>(
      delegate->GetRenderIndex().GetSprim(HdPrimTypeTokens->material, GetMaterialId()));

  _UpdateVisibility(delegate, dirtyBits);
  if (HdChangeTracker::IsVisibilityDirty(*dirtyBits, id)) {
    _geometry.setVisible(IsVisible());
  }

  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id)) {
    _geometry.setTransform(
        sampleTransform(delegate, id, static_cast<HdHouCyclesSession *>(renderParam)), metersPerUnit);
  }

  // The shape depends on parameters (radius, height...), so any geometry change rebuilds it
  const HdDirtyBits shapeBits = HdChangeTracker::DirtyTopology | HdChangeTracker::DirtyPoints |
                                HdChangeTracker::DirtyParams;
  if (*dirtyBits & shapeBits) {
    const TfToken axis = axisParam(delegate, id);
    PxOsdMeshTopology topology;
    VtVec3fArray points;

    bool subdivide = false;
    if (_type == HdPrimTypeTokens->sphere) {
      // Karma renders UsdImaging's meshes (the sphere 10 x 10 faces) as Catmull-Clark surfaces, whose limit lies inside the
      // sphere: 0.921 of the radius at the equator, 0.985 at the poles (Karma 21, M02_implicit_sphere). The same here.
      topology = UsdImagingGetUnitSphereMeshTopology();
      points = transformed(UsdImagingGetUnitSphereMeshPoints(),
                           UsdImagingGenerateSphereOrCubeTransform(2.0 * doubleParam(delegate, id, "radius", 1.0)));
      subdivide = true;
    }
    else if (_type == HdPrimTypeTokens->cube) {
      topology = UsdImagingGetUnitCubeMeshTopology();
      points = transformed(UsdImagingGetUnitCubeMeshPoints(),
                           UsdImagingGenerateSphereOrCubeTransform(
                               doubleParam(delegate, id, "size", 2.0)));
    }
    else if (_type == HdPrimTypeTokens->cone || _type == HdPrimTypeTokens->cylinder) {
      const bool cone = _type == HdPrimTypeTokens->cone;
      topology = cone ? UsdImagingGetUnitConeMeshTopology() : UsdImagingGetUnitCylinderMeshTopology();
      points = transformed(cone ? UsdImagingGetUnitConeMeshPoints() : UsdImagingGetUnitCylinderMeshPoints(),
                           UsdImagingGenerateConeOrCylinderTransform(doubleParam(delegate, id, "height", 2.0),
                                                                     doubleParam(delegate, id, "radius", 1.0), axis));
      subdivide = true;
    }
    else if (_type == HdPrimTypeTokens->capsule) {
      topology = UsdImagingGetCapsuleMeshTopology();
      points = UsdImagingGenerateCapsuleMeshPoints(doubleParam(delegate, id, "height", 1.0),
                                                   doubleParam(delegate, id, "radius", 0.5), axis);
      subdivide = true;
    }
    else {  // plane
      double width = 2.0, length = 2.0;
      TfToken planeAxis = TfToken("Z");
      planeParams(delegate, id, width, length, planeAxis);
      topology = UsdImagingGetPlaneTopology();
      points = UsdImagingGeneratePlaneMeshPoints(width, length, planeAxis);
    }

    _geometry.setTopology(HdMeshTopology(topology), id);
    _geometry.setPoints(points);
    _geometry.setNormals(VtValue(), HdInterpolationVertex);
    // The cube and plane have hard edges that shared vertices would blur; the rounded shapes are smooth
    _geometry.setSmoothWithoutNormals(subdivide);
    _geometry.setSubdivision(subdivide, PxOsdSubdivTags());
  }

  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id) ||
      HdChangeTracker::IsInstancerDirty(*dirtyBits, id))
  {
    _geometry.setInstances(readInstances(*this, delegate));
  }

  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _geometry.setProps(readObjectProps(*this, delegate));
    _geometry.syncPrimvars(*this, delegate);
    _geometry.syncDisplayColor(
        *this, delegate, static_cast<HdHouCyclesSession *>(renderParam)->displayColorSurface());
  }

  const SceneLock lock(renderParam);
  _geometry.create(lock.scene, id, static_cast<HdHouCyclesSession *>(renderParam));
  if (volumeSettingsDirty) {
    syncMeshVolumeSettings(*this, delegate, _geometry, static_cast<HdHouCyclesSession *>(renderParam), lock.scene);
  }
  _geometry.setEmission(lightSpec, metersPerUnit);
  _geometry.setMaterialObject(material);
  _geometry.commit(lock.scene);
  *dirtyBits = HdChangeTracker::Clean;
}

void HdHouCyclesImplicit::Finalize(HdRenderParam *renderParam)
{
  const SceneLock lock(renderParam);
  _geometry.destroy(lock.scene);
}

PXR_NAMESPACE_CLOSE_SCOPE
