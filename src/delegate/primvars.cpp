#include "delegate/primvars.h"
#include "delegate/session.h"

#include "scene/attribute.h"

#include <pxr/base/gf/vec2f.h>
#include <pxr/base/gf/vec3f.h>
#include <pxr/imaging/hd/tokens.h>

#include <algorithm>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// `components` floats per value, or nothing if `value` is not a numeric array or scalar.
bool toFloats(VtValue const &value, VtVec4fArray *out, int *components)
{
  auto convert = [&](auto const &array, int size, auto element) {
    out->resize(array.size());
    for (size_t i = 0; i < array.size(); i++) {
      (*out)[i] = element(array[i]);
    }
    *components = size;
    return true;
  };
  auto scalar = [](auto v) { return GfVec4f(float(v), 0.f, 0.f, 1.f); };
  auto pair = [](auto const &v) { return GfVec4f(float(v[0]), float(v[1]), 0.f, 1.f); };
  auto triple = [](auto const &v) { return GfVec4f(float(v[0]), float(v[1]), float(v[2]), 1.f); };
  auto quad = [](auto const &v) { return GfVec4f(float(v[0]), float(v[1]), float(v[2]), float(v[3])); };

  if (value.IsHolding<VtFloatArray>()) {
    return convert(value.UncheckedGet<VtFloatArray>(), 1, scalar);
  }
  if (value.IsHolding<VtDoubleArray>()) {
    return convert(value.UncheckedGet<VtDoubleArray>(), 1, scalar);
  }
  if (value.IsHolding<VtIntArray>()) {
    return convert(value.UncheckedGet<VtIntArray>(), 1, scalar);
  }
  if (value.IsHolding<VtBoolArray>()) {
    return convert(value.UncheckedGet<VtBoolArray>(), 1, scalar);
  }
  if (value.IsHolding<VtVec2fArray>()) {
    return convert(value.UncheckedGet<VtVec2fArray>(), 2, pair);
  }
  if (value.IsHolding<VtVec3fArray>()) {
    return convert(value.UncheckedGet<VtVec3fArray>(), 3, triple);
  }
  if (value.IsHolding<VtVec3dArray>()) {
    return convert(value.UncheckedGet<VtVec3dArray>(), 3, triple);
  }
  if (value.IsHolding<VtVec4fArray>()) {
    return convert(value.UncheckedGet<VtVec4fArray>(), 4, quad);
  }
  // Constant primvars may come as a single value
  if (value.IsHolding<float>() || value.IsHolding<double>() || value.IsHolding<int>() ||
      value.IsHolding<bool>())
  {
    *out = VtVec4fArray{GfVec4f(VtValue::Cast<float>(value).UncheckedGet<float>(), 0.f, 0.f, 1.f)};
    *components = 1;
    return true;
  }
  if (value.IsHolding<GfVec2f>()) {
    *out = VtVec4fArray{pair(value.UncheckedGet<GfVec2f>())};
    *components = 2;
    return true;
  }
  if (value.IsHolding<GfVec3f>()) {
    *out = VtVec4fArray{triple(value.UncheckedGet<GfVec3f>())};
    *components = 3;
    return true;
  }
  if (value.IsHolding<GfVec4f>()) {
    *out = VtVec4fArray{value.UncheckedGet<GfVec4f>()};
    *components = 4;
    return true;
  }
  return false;
}

}  // namespace

namespace {
thread_local PrimvarScope const *t_primvarScope = nullptr;
}

PrimvarScope::PrimvarScope(HdSceneDelegate *delegate, SdfPath const &id) : _delegate(delegate), _id(id), _outer(t_primvarScope)
{
  t_primvarScope = this;
}

PrimvarScope::~PrimvarScope()
{
  t_primvarScope = _outer;
}

HdPrimvarDescriptorVector const &PrimvarScope::descriptors(HdInterpolation interpolation) const
{
  if (!_fetched[interpolation]) {
    _descriptors[interpolation] = _delegate->GetPrimvarDescriptors(_id, interpolation);
    _fetched[interpolation] = true;
  }
  return _descriptors[interpolation];
}

HdPrimvarDescriptor const *PrimvarScope::find(char const *name, HdInterpolation *interpolation, bool skipInstance) const
{
  for (int i = 0; i < HdInterpolationCount; i++) {
    if (skipInstance && i == HdInterpolationInstance) {
      continue;
    }
    for (HdPrimvarDescriptor const &desc : descriptors(HdInterpolation(i))) {
      if (desc.name.GetString() == name) {
        *interpolation = HdInterpolation(i);
        return &desc;
      }
    }
  }
  return nullptr;
}

PrimvarScope::Use::Use(HdSceneDelegate *delegate, SdfPath const &id)
{
  for (_scope = t_primvarScope; _scope; _scope = _scope->_outer) {
    if (_scope->_delegate == delegate && _scope->_id == id) {
      return;
    }
  }
  _own = std::make_unique<PrimvarScope>(delegate, id);
  _scope = _own.get();
}

bool primvarToFloats(VtValue const &value, VtVec4fArray *out, int *components)
{
  return toFloats(value, out, components);
}

std::vector<GenericPrimvar> readGenericPrimvars(HdRprim const &prim, HdSceneDelegate *delegate, bool meshUVs)
{
  std::vector<GenericPrimvar> primvars;
  const PrimvarScope::Use scope(delegate, prim.GetId());
  for (HdInterpolation interpolation : {HdInterpolationConstant,
                                        HdInterpolationUniform,
                                        HdInterpolationVarying,
                                        HdInterpolationVertex,
                                        HdInterpolationFaceVarying})
  {
    for (HdPrimvarDescriptor const &desc : scope->descriptors(interpolation)) {
      if (desc.name == HdTokens->points || desc.name == HdTokens->normals ||
          desc.name == HdTokens->widths || desc.name == HdTokens->velocities ||
          desc.name == HdTokens->accelerations ||
          (desc.name == HdTokens->displayColor && interpolation != HdInterpolationConstant))
      {
        continue;  // what is left of displayColor has its own attribute already
      }
      GenericPrimvar primvar{desc.name, interpolation, 0, VtVec4fArray()};
      if (!toFloats(delegate->Get(prim.GetId(), desc.name), &primvar.values, &primvar.components) ||
          primvar.values.empty())
      {
        continue;
      }
      if (meshUVs && primvar.components == 2 &&
          (interpolation == HdInterpolationVertex || interpolation == HdInterpolationFaceVarying))
      {
        continue;
      }
      primvars.push_back(std::move(primvar));
    }
  }
  return primvars;
}

void syncPointMovePrimvar(std::vector<GenericPrimvar> &primvars, TimeSamples<VtVec3fArray> const &samples, bool wanted)
{
  static const TfToken name("hc_point_move");
  primvars.erase(std::remove_if(primvars.begin(), primvars.end(), [](GenericPrimvar const &p) { return p.name == name; }),
                 primvars.end());
  if (!wanted || !samples.moving()) {
    return;
  }
  VtVec3fArray const &first = samples.values.front(), &last = samples.values.back();
  if (first.size() != last.size()) {
    return;
  }
  GenericPrimvar move{name, HdInterpolationVertex, 3, VtVec4fArray(first.size())};
  for (size_t i = 0; i < first.size(); i++) {
    const GfVec3f d = last[i] - first[i];
    move.values[i] = GfVec4f(d[0], d[1], d[2], 1.f);
  }
  primvars.push_back(std::move(move));
}

bool samplePrimvarSteps(std::vector<GenericPrimvar> &primvars,
                        HdSceneDelegate *delegate,
                        SdfPath const &id,
                        HdHouCyclesSession const *session,
                        bool mean)
{
  float open, close;
  const bool shutter = session->shutterInterval(&open, &close);
  bool any = false;
  for (GenericPrimvar &primvar : primvars) {
    const size_t count = primvar.values.size();
    // the steps as four floats (the components the primvar does not have from the frame's values)
    auto addSteps = [&](auto const &steps, auto put) {
      for (auto const &step : steps) {
        VtVec4fArray values = primvar.values;
        for (size_t i = 0; i < count; i++) {
          put(step[i], values[i]);
        }
        primvar.steps.push_back(std::move(values));
      }
    };
    bool animated = false;
    if (primvar.components == 1) {
      VtFloatArray centre(count);
      for (size_t i = 0; i < count; i++) {
        centre[i] = primvar.values[i][0];
      }
      const TimeSamples<VtFloatArray> samples = sampleFloatPrimvar(delegate, id, session, primvar.name, centre);
      animated = samples.animated;
      if (shutter) {
        addSteps(shutterSteps(samples, open, close), [](float v, GfVec4f &out) { out[0] = v; });
      }
      if (mean && !primvar.steps.empty()) {
        const VtFloatArray mean = averageOverShutter(samples, open, close);
        for (size_t i = 0; i < count; i++) {
          primvar.values[i][0] = mean[i];
        }
      }
    }
    else if (primvar.components == 2) {
      VtVec2fArray centre(count);
      for (size_t i = 0; i < count; i++) {
        centre[i] = GfVec2f(primvar.values[i][0], primvar.values[i][1]);
      }
      const TimeSamples<VtVec2fArray> samples = sampleVec2Primvar(delegate, id, session, primvar.name, centre);
      animated = samples.animated;
      if (shutter) {
        addSteps(shutterSteps(samples, open, close), [](GfVec2f const &v, GfVec4f &out) { out[0] = v[0]; out[1] = v[1]; });
      }
    }
    else if (primvar.components == 3) {
      VtVec3fArray centre(count);
      for (size_t i = 0; i < count; i++) {
        centre[i] = GfVec3f(primvar.values[i][0], primvar.values[i][1], primvar.values[i][2]);
      }
      const TimeSamples<VtVec3fArray> samples = sampleVec3Primvar(delegate, id, session, primvar.name, centre);
      animated = samples.animated;
      if (shutter) {
        addSteps(shutterSteps(samples, open, close),
                 [](GfVec3f const &v, GfVec4f &out) { out = GfVec4f(v[0], v[1], v[2], out[3]); });
      }
      if (mean && !primvar.steps.empty()) {
        const VtVec3fArray mean = averageOverShutter(samples, open, close);
        for (size_t i = 0; i < count; i++) {
          primvar.values[i] = GfVec4f(mean[i][0], mean[i][1], mean[i][2], primvar.values[i][3]);
        }
      }
    }
    else if (primvar.components == 4) {
      const TimeSamples<VtVec4fArray> samples = sampleVec4Primvar(delegate, id, session, primvar.name, primvar.values);
      animated = samples.animated;
      if (shutter) {
        addSteps(shutterSteps(samples, open, close), [](GfVec4f const &v, GfVec4f &out) { out = v; });
      }
    }
    any |= animated;
  }
  return any;
}

GenericAttribute addGenericAttribute(ccl::AttributeSet &attributes,
                                     GenericPrimvar const &primvar,
                                     int element,
                                     bool subdivided,
                                     int motionSteps)
{
  const ccl::TypeDesc type = primvar.components == 1 ? ccl::TypeFloat :
                             primvar.components == 2 ? ccl::TypeFloat2 :
                                                       ccl::TypeRGBA;
  ccl::Attribute *attr = attributes.add(
      ccl::ustring(primvar.name.GetString()), type, ccl::AttributeElement(element));
  if (subdivided) {
    attr->flags |= ccl::ATTR_SUBDIVIDED;
  }
  if (motionSteps > 1) {
    attr->motion_steps = motionSteps;
    attr->resize(attributes.geometry, attributes.prim, false);
  }
  return {primvar.components, attr->data()};
}

void GenericAttribute::set(size_t i, GfVec4f const &value) const
{
  if (components == 1) {
    static_cast<float *>(data)[i] = value[0];
  }
  else if (components == 2) {
    static_cast<ccl::float2 *>(data)[i] = ccl::make_float2(value[0], value[1]);
  }
  else {
    static_cast<ccl::float4 *>(data)[i] = ccl::make_float4(value[0], value[1], value[2], value[3]);
  }
}

PXR_NAMESPACE_CLOSE_SCOPE
