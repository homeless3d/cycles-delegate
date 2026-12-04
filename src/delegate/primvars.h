#pragma once

#include "delegate/material.h"
#include "delegate/motion.h"

#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/rprim.h>
#include <pxr/imaging/hd/sceneDelegate.h>

#include <memory>
#include <vector>

namespace ccl {
class AttributeSet;
}

PXR_NAMESPACE_OPEN_SCOPE

/// Object attribute that is white on an object without a displayColor and absent otherwise: the part of
/// ND_geomcolor_* that makes it read white there, without changing what a reader of `displayColor` sees.
inline constexpr char geomColorFallbackAttribute[] = "__geomcolor_fallback";

/// The values of a displayColor primvar. A colour inherited from an Xform (Houdini's Packed Primitives as
/// Xforms) is a single value, not an array.
inline VtVec3fArray displayColorValues(VtValue const &value)
{
  if (value.IsHolding<VtVec3fArray>()) {
    return value.UncheckedGet<VtVec3fArray>();
  }
  return value.IsHolding<GfVec3f>() ? VtVec3fArray(1, value.UncheckedGet<GfVec3f>()) : VtVec3fArray();
}

/// A primvar shaders can read by name (UsdPrimvarReader_*, geompropvalue): any numeric type, as 1 to
/// 4 floats per value.
struct GenericPrimvar {
  TfToken name;
  HdInterpolation interpolation;
  int components;
  VtVec4fArray values;
  /// The values at uniform times over the shutter when they change (shutterSteps), read at the time of the ray
  std::vector<VtVec4fArray> steps;
};

/// Karma's `velocity` of deforming geometry needs how far each point moves over the shutter (`hc_point_move`, a per-point
/// primvar read by the AOV Output node of every material): the last motion sample minus the first, in the prim's space.
/// Removes the primvar from `primvars` and, when `wanted` and the points move, adds the new one.
void syncPointMovePrimvar(std::vector<GenericPrimvar> &primvars,
                          TimeSamples<VtVec3fArray> const &samples,
                          bool wanted);

/// The numeric primvars of `prim` that have no other use in the delegate. Texture coordinates of
/// meshes (vertex and faceVarying float2) are left out with `meshUVs`: they become UV maps.
std::vector<GenericPrimvar> readGenericPrimvars(HdRprim const &prim, HdSceneDelegate *delegate, bool meshUVs);

/// `value` as 1 to 4 floats per element; false if it is not a numeric array or scalar.
bool primvarToFloats(VtValue const &value, VtVec4fArray *out, int *components);

/// The values over the shutter of the primvars that change (GenericPrimvar::steps: shutterSteps), which Cycles reads at the time of
/// the ray (core patch 0034); with `mean`, primvars of one or three floats that change also get their mean over the shutter as their
/// values (for geometry that cannot take the steps). True if any of them changes in time.
bool samplePrimvarSteps(std::vector<GenericPrimvar> &primvars,
                        HdSceneDelegate *delegate,
                        SdfPath const &id,
                        HdHouCyclesSession const *session,
                        bool mean);

/// Creates the Cycles attribute of a primvar and returns its `count` values to fill in with
/// GenericAttribute::set().
struct GenericAttribute {
  int components;
  void *data;
  void set(size_t i, GfVec4f const &value) const;
};
GenericAttribute addGenericAttribute(ccl::AttributeSet &attributes,
                                     GenericPrimvar const &primvar,
                                     int element,  // ccl::AttributeElement
                                     bool subdivided,
                                     int motionSteps = 0);  // copies over the shutter (core patch 0034), one after the other

/// The primvar descriptors of the prim that is syncing, fetched once. A Sync looks primvars up by name dozens of times
/// (every object and motion setting is one, under two names) and each lookup used to fetch the descriptors of every
/// interpolation again. Made at the top of a Sync, it serves the lookups for that prim on that thread until the Sync ends;
/// lookups for any other prim (an instancer) ask the delegate as before.
class PrimvarScope {
 public:
  PrimvarScope(HdSceneDelegate *delegate, SdfPath const &id);
  ~PrimvarScope();
  PrimvarScope(PrimvarScope const &) = delete;
  PrimvarScope &operator=(PrimvarScope const &) = delete;

  HdPrimvarDescriptorVector const &descriptors(HdInterpolation interpolation) const;
  /// The first interpolation (in Hydra's order) that has a primvar of that name; null if none. `skipInstance`
  /// leaves the per-instance ones out.
  HdPrimvarDescriptor const *find(char const *name, HdInterpolation *interpolation, bool skipInstance = false) const;

  /// The scope of this prim on this thread: the one a Sync made, or its own for the length of the call.
  class Use {
   public:
    Use(HdSceneDelegate *delegate, SdfPath const &id);
    PrimvarScope const *operator->() const { return _scope; }

   private:
    std::unique_ptr<PrimvarScope> _own;
    PrimvarScope const *_scope;
  };

 private:
  HdSceneDelegate *_delegate;
  SdfPath _id;
  PrimvarScope const *_outer;
  mutable HdPrimvarDescriptorVector _descriptors[HdInterpolationCount];
  mutable bool _fetched[HdInterpolationCount] = {};
};

/// Finds a primvar of `prim` in any interpolation. Returns false if it does not exist.
inline bool findPrimvar(HdRprim const &prim,
                        HdSceneDelegate *delegate,
                        TfToken const &name,
                        HdInterpolation &interpolation)
{
  return PrimvarScope::Use(delegate, prim.GetId())->find(name.GetText(), &interpolation) != nullptr;
}

/// Cycles shader of the material bound to a prim, or null for the default surface.
inline ccl::Shader *materialShader(HdSceneDelegate *delegate, SdfPath const &materialId)
{
  auto *material = static_cast<HdHouCyclesMaterial *>(
      delegate->GetRenderIndex().GetSprim(HdPrimTypeTokens->material, materialId));
  return material ? material->shader() : nullptr;
}

PXR_NAMESPACE_CLOSE_SCOPE
