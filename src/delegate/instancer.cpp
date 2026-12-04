#include "delegate/instancer.h"
#include "delegate/objectDefaults.h"
#include "delegate/objectProps.h"
#include "delegate/primvars.h"
#include "delegate/session.h"

#include <pxr/base/gf/math.h>
#include <pxr/base/gf/quatd.h>
#include <pxr/base/gf/quatf.h>
#include <pxr/base/gf/quath.h>
#include <pxr/base/gf/rotation.h>
#include <pxr/base/gf/vec2f.h>
#include <pxr/base/gf/vec3d.h>
#include <pxr/base/vt/typeHeaders.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/imaging/hd/tokens.h>

#include <algorithm>
#include <cmath>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

constexpr size_t kMaxSamples = 16;

/// Delegates provide quaternions as half/float quaternion arrays or as (real, i, j, k) vec4s.
bool toRotations(VtValue const &value, VtVec4fArray *out)
{
  out->clear();
  if (value.IsHolding<VtQuathArray>()) {
    for (GfQuath const &q : value.UncheckedGet<VtQuathArray>()) {
      out->push_back(GfVec4f(q.GetReal(), q.GetImaginary()[0], q.GetImaginary()[1], q.GetImaginary()[2]));
    }
  }
  else if (value.IsHolding<VtQuatfArray>()) {
    for (GfQuatf const &q : value.UncheckedGet<VtQuatfArray>()) {
      out->push_back(GfVec4f(q.GetReal(), q.GetImaginary()[0], q.GetImaginary()[1], q.GetImaginary()[2]));
    }
  }
  else if (value.IsHolding<VtVec4fArray>()) {
    *out = value.UncheckedGet<VtVec4fArray>();
  }
  else {
    return false;
  }
  return true;
}

GfVec4f lerpValue(float w, GfVec4f const &a, GfVec4f const &b)
{
  // Quaternions: the short way round, renormalised
  const GfVec4f bb = GfDot(a, b) < 0.f ? -b : b;
  GfVec4f q = a * (1.f - w) + bb * w;
  const float length = q.GetLength();
  return length > 1e-12f ? q / length : a;
}
template<class T> T lerpValue(float w, T const &a, T const &b)
{
  return GfLerp(w, a, b);
}
GfMatrix4d lerpValue(float w, GfMatrix4d const &a, GfMatrix4d const &b)
{
  return a * (1.0 - w) + b * double(w);
}

/// The array at `time`; `current` when it was not sampled.
template<class T> VtArray<T> arrayAt(Series<T> const &series, VtArray<T> const &current, float time)
{
  if (series.values.size() < 2) {
    return current;
  }
  const SampleLerp l = sampleLerp(series.times, time);
  VtArray<T> const &a = series.values[l.a];
  VtArray<T> const &b = series.values[l.b];
  if (l.weight == 0.f || a.size() != b.size()) {
    return a;
  }
  VtArray<T> out(a.size());
  for (size_t i = 0; i < a.size(); i++) {
    out[i] = lerpValue(l.weight, a[i], b[i]);
  }
  return out;
}

/// Hydra's name for a numeric value, flattened to floats.
bool flatten(VtValue const &value, InstancePrimvar *out)
{
  out->floats.clear();
  out->strings.clear();
  auto numbers = [&](auto const &array, int components, auto element) {
    out->components = components;
    out->floats.reserve(array.size() * components);
    for (auto const &v : array) {
      element(v);
    }
    return true;
  };
  if (value.IsHolding<VtFloatArray>()) {
    return numbers(value.UncheckedGet<VtFloatArray>(), 1, [&](float v) { out->floats.push_back(v); });
  }
  if (value.IsHolding<VtDoubleArray>()) {
    return numbers(value.UncheckedGet<VtDoubleArray>(), 1, [&](double v) { out->floats.push_back(float(v)); });
  }
  if (value.IsHolding<VtIntArray>()) {
    return numbers(value.UncheckedGet<VtIntArray>(), 1, [&](int v) { out->floats.push_back(float(v)); });
  }
  if (value.IsHolding<VtBoolArray>()) {
    return numbers(value.UncheckedGet<VtBoolArray>(), 1, [&](bool v) { out->floats.push_back(v ? 1.f : 0.f); });
  }
  if (value.IsHolding<VtVec2fArray>()) {
    return numbers(value.UncheckedGet<VtVec2fArray>(), 2, [&](GfVec2f const &v) {
      out->floats.insert(out->floats.end(), v.data(), v.data() + 2);
    });
  }
  if (value.IsHolding<VtVec3fArray>()) {
    return numbers(value.UncheckedGet<VtVec3fArray>(), 3, [&](GfVec3f const &v) {
      out->floats.insert(out->floats.end(), v.data(), v.data() + 3);
    });
  }
  if (value.IsHolding<VtVec3dArray>()) {
    return numbers(value.UncheckedGet<VtVec3dArray>(), 3, [&](GfVec3d const &v) {
      for (int k = 0; k < 3; k++) {
        out->floats.push_back(float(v[k]));
      }
    });
  }
  if (value.IsHolding<VtVec4fArray>()) {
    return numbers(value.UncheckedGet<VtVec4fArray>(), 4, [&](GfVec4f const &v) {
      out->floats.insert(out->floats.end(), v.data(), v.data() + 4);
    });
  }
  if (value.IsHolding<VtArray<std::string>>()) {
    out->components = 0;
    VtArray<std::string> const &a = value.UncheckedGet<VtArray<std::string>>();
    out->strings.assign(a.begin(), a.end());
    return true;
  }
  if (value.IsHolding<VtArray<TfToken>>()) {
    out->components = 0;
    for (TfToken const &t : value.UncheckedGet<VtArray<TfToken>>()) {
      out->strings.push_back(t.GetString());
    }
    return true;
  }
  return false;
}

size_t sourceSize(InstancePrimvar const &p)
{
  return p.components == 0 ? p.strings.size() : p.floats.size() / size_t(p.components);
}

/// What `source` gives the instances listed by `indices`.
InstancePrimvar gather(InstancePrimvar const &source, VtIntArray const &indices)
{
  InstancePrimvar out;
  out.components = source.components;
  const size_t size = sourceSize(source);
  const size_t n = indices.size();
  out.valid.assign(n, 0);
  if (source.components == 0) {
    out.strings.assign(n, std::string());
  }
  else {
    out.floats.assign(n * size_t(source.components), 0.f);
  }
  for (size_t i = 0; i < n; i++) {
    const int index = indices[i];
    if (index < 0 || size_t(index) >= size) {
      continue;
    }
    out.valid[i] = 1;
    if (source.components == 0) {
      out.strings[i] = source.strings[index];
    }
    else {
      std::copy_n(&source.floats[size_t(index) * source.components], source.components,
                  &out.floats[i * source.components]);
    }
  }
  return out;
}

void copyElement(InstancePrimvar const &from, size_t i, InstancePrimvar *to, size_t j)
{
  to->valid[j] = 1;
  if (from.components == 0) {
    to->strings[j] = from.strings[i];
  }
  else {
    std::copy_n(&from.floats[i * from.components], from.components, &to->floats[j * from.components]);
  }
}

}  // namespace

void HdHouCyclesInstancer::Sync(HdSceneDelegate *delegate, HdRenderParam *, HdDirtyBits *dirtyBits)
{
  _UpdateInstancer(delegate, dirtyBits);

  if (HdChangeTracker::IsAnyPrimvarDirty(*dirtyBits, GetId())) {
    syncPrimvars();
  }
}

void HdHouCyclesInstancer::syncPrimvars()
{
  HdSceneDelegate *const delegate = GetDelegate();
  HdChangeTracker &tracker = delegate->GetRenderIndex().GetChangeTracker();
  const HdDirtyBits dirtyBits = tracker.GetInstancerDirtyBits(GetId());

  HdPrimvarDescriptorVector const descriptors = delegate->GetPrimvarDescriptors(GetId(), HdInterpolationInstance);
  // A primvar that is no longer authored must stop applying
  auto present = [&](TfToken const &name) {
    for (HdPrimvarDescriptor const &desc : descriptors) {
      if (desc.name == name) {
        return true;
      }
    }
    return false;
  };
  if (!present(HdInstancerTokens->instanceTranslations)) {
    _current.translate.clear();
  }
  if (!present(HdInstancerTokens->instanceRotations)) {
    _current.rotate.clear();
  }
  if (!present(HdInstancerTokens->instanceScales)) {
    _current.scale.clear();
  }
  if (!present(HdInstancerTokens->instanceTransforms)) {
    _current.transform.clear();
  }
  if (!present(HdTokens->velocities)) {
    _velocities.clear();
  }
  if (!present(HdTokens->accelerations)) {
    _accelerations.clear();
  }
  if (!present(TfToken("angularVelocities"))) {
    _angularVelocities.clear();
  }
  for (auto it = _primvars.begin(); it != _primvars.end();) {
    it = present(it->first) ? std::next(it) : _primvars.erase(it);
  }

  for (HdPrimvarDescriptor const &desc : descriptors) {
    if (!HdChangeTracker::IsPrimvarDirty(dirtyBits, GetId(), desc.name)) {
      continue;
    }
    const VtValue value = delegate->Get(GetId(), desc.name);
    if (value.IsEmpty()) {
      continue;
    }

    if (desc.name == HdInstancerTokens->instanceTranslations) {
      _current.translate = value.Get<VtVec3fArray>();
    }
    else if (desc.name == HdInstancerTokens->instanceRotations) {
      if (!toRotations(value, &_current.rotate)) {
        TF_WARN("Unsupported instance rotation type %s", value.GetTypeName().c_str());
      }
    }
    else if (desc.name == HdInstancerTokens->instanceScales) {
      _current.scale = value.Get<VtVec3fArray>();
    }
    else if (desc.name == HdInstancerTokens->instanceTransforms) {
      _current.transform = value.Get<VtMatrix4dArray>();
    }
    else if (desc.name == HdTokens->velocities || desc.name == TfToken("v")) {
      // Houdini's `v` travels as `velocities` on a point instancer and as `v` on native instances
      if (value.IsHolding<VtVec3fArray>() && (desc.name == HdTokens->velocities || _velocities.empty())) {
        _velocities = value.UncheckedGet<VtVec3fArray>();
      }
      if (desc.name == TfToken("v")) {
        _primvars[desc.name] = value;
      }
    }
    else if (desc.name == HdTokens->accelerations) {
      if (value.IsHolding<VtVec3fArray>()) {
        _accelerations = value.UncheckedGet<VtVec3fArray>();
      }
    }
    else if (desc.name == TfToken("angularVelocities")) {
      if (value.IsHolding<VtVec3fArray>()) {
        _angularVelocities = value.UncheckedGet<VtVec3fArray>();
      }
    }
    else if (desc.name.GetString().compare(0, 6, "hydra:") != 0 && desc.name.GetString().compare(0, 2, "__") != 0) {
      _primvars[desc.name] = value;
    }
  }

  // As floats, once: every prototype asks for all of them (ComputeInstancePrimvars), each from its own thread
  _flatPrimvars.clear();
  for (auto const &[name, value] : _primvars) {
    InstancePrimvar flat;
    if (flatten(value, &flat)) {
      _flatPrimvars.emplace(name, std::move(flat));
    }
  }

  tracker.MarkInstancerClean(GetId());
}

VtMatrix4dArray HdHouCyclesInstancer::compose(VtIntArray const &indices,
                                              Arrays const &arrays,
                                              VtVec3fArray const *offsets,
                                              std::vector<GfMatrix4d> const *spins) const
{
  const GfMatrix4d instancerTransform = GetDelegate()->GetInstancerTransform(GetId());

  // Hydra's column-vector formula T * R * S * X, written for row vectors: the explicit matrix
  // acts first, then scale, rotate, translate, and finally the instancer's own transform.
  VtMatrix4dArray transforms;
  transforms.reserve(indices.size());
  for (const int index : indices) {
    GfMatrix4d local(1);
    if (size_t(index) < arrays.transform.size()) {
      local = arrays.transform[index];
    }
    if (size_t(index) < arrays.scale.size()) {
      GfMatrix4d s(1);
      s.SetScale(arrays.scale[index]);
      local = local * s;
    }
    if (size_t(index) < arrays.rotate.size()) {
      GfMatrix4d r(1);
      const GfVec4f &q = arrays.rotate[index];
      r.SetRotate(GfQuatd(q[0], q[1], q[2], q[3]));
      local = local * r;
    }
    if (spins && size_t(index) < spins->size()) {
      local = local * (*spins)[index];  // UsdGeomPointInstancer: the angular velocity turns after the orientation
    }
    const bool moved = offsets && size_t(index) < offsets->size();
    if (size_t(index) < arrays.translate.size() || moved) {
      GfVec3f translation(0.f);
      if (size_t(index) < arrays.translate.size()) {
        translation = arrays.translate[index];
      }
      if (moved) {
        translation += (*offsets)[index];
      }
      GfMatrix4d t(1);
      t.SetTranslate(translation);
      local = local * t;
    }
    transforms.push_back(local * instancerTransform);
  }
  return transforms;
}

VtMatrix4dArray HdHouCyclesInstancer::ComputeInstanceTransforms(SdfPath const &prototypeId)
{
  VtMatrix4dArray transforms = compose(GetDelegate()->GetInstanceIndices(GetId(), prototypeId), _current, nullptr);

  if (auto *parent = static_cast<HdHouCyclesInstancer *>(
          GetDelegate()->GetRenderIndex().GetInstancer(GetParentId())))
  {
    VtMatrix4dArray nested;
    const VtMatrix4dArray outers = parent->ComputeInstanceTransforms(GetId());
    nested.reserve(outers.size() * transforms.size());
    for (GfMatrix4d const &outer : outers) {
      for (GfMatrix4d const &inner : transforms) {
        nested.push_back(inner * outer);
      }
    }
    return nested;
  }
  return transforms;
}

int HdHouCyclesInstancer::velocityBlur() const
{
  const VtValue value = VtValue::Cast<int>(objectSetting(GetDelegate(), GetId(), nullptr, "karma:object:instance_vblur"));
  return value.IsHolding<int>() ? value.UncheckedGet<int>() : 0;
}

HdHouCyclesInstancer::Motion HdHouCyclesInstancer::fetchMotion(float open, float close, bool karma) const
{
  HdSceneDelegate *const delegate = GetDelegate();
  Motion motion;
  // motion:blurScale: the instances move as over a shutter `scale` times as long (sample times scaled back below). UsdImaging
  // hands a PointInstancer's own motion:blurScale over when the prim has the MotionAPI, which is also when Karma 22 reads it
  // (M06_motionblur_instance_blur_scale)
  const float scale = readBlurScale(delegate, GetId());
  if (scale <= 0.f) {
    return motion;
  }
  motion.velocityScale = karma ? 1.f : scale;
  open *= scale;
  close *= scale;

  auto sample = [&](TfToken const &name, auto *series, auto convert) {
    std::vector<float> times;
    std::vector<VtValue> values;
    const size_t n = sampleAllPrimvar(delegate, GetId(), name, open, close, kMaxSamples, &times, &values);
    if (n < 2) {
      return;
    }
    for (size_t i = 0; i < n; i++) {
      series->times.push_back(times[i] / scale);
      series->values.emplace_back();
      if (!convert(values[i], &series->values.back())) {
        series->times.clear();
        series->values.clear();
        return;
      }
    }
  };
  sample(HdInstancerTokens->instanceTranslations, &motion.translate, [](VtValue const &v, VtVec3fArray *out) {
    if (!v.IsHolding<VtVec3fArray>()) {
      return false;
    }
    *out = v.UncheckedGet<VtVec3fArray>();
    return true;
  });
  sample(HdInstancerTokens->instanceRotations, &motion.rotate, toRotations);
  sample(HdInstancerTokens->instanceScales, &motion.scale, [](VtValue const &v, VtVec3fArray *out) {
    if (!v.IsHolding<VtVec3fArray>()) {
      return false;
    }
    *out = v.UncheckedGet<VtVec3fArray>();
    return true;
  });
  sample(HdInstancerTokens->instanceTransforms, &motion.transform, [](VtValue const &v, VtMatrix4dArray *out) {
    if (!v.IsHolding<VtMatrix4dArray>()) {
      return false;
    }
    *out = v.UncheckedGet<VtMatrix4dArray>();
    return true;
  });
  {
    std::vector<float> times;
    std::vector<GfMatrix4d> values;
    const size_t n = sampleAllTransform(delegate, GetId(), true, open, close, kMaxSamples, &times, &values);
    for (size_t i = 0; n > 1 && i < n; i++) {
      motion.instancerTimes.push_back(times[i] / scale);
      motion.instancerTransform.push_back(values[i]);
    }
  }

  // Velocities replace samples that are not there, only when the instancer asks for them
  motion.velocityBlur = velocityBlur();
  if (motion.velocityBlur > 0 && (!_velocities.empty() || !_angularVelocities.empty())) {
    motion.velocities = _velocities;
    if (motion.velocityBlur > 1) {
      motion.accelerations = _accelerations;
    }
    motion.angularVelocities = _angularVelocities;
  }

  std::vector<float> all;
  for (std::vector<float> const *times : {&motion.translate.times, &motion.rotate.times, &motion.scale.times,
                                          &motion.transform.times, &motion.instancerTimes})
  {
    all.insert(all.end(), times->begin(), times->end());
  }
  std::sort(all.begin(), all.end());
  all.erase(std::unique(all.begin(), all.end(), [](float a, float b) { return std::abs(a - b) < 1e-5f; }), all.end());
  motion.times = all;
  if (motion.times.size() < 2 && (!motion.velocities.empty() || !motion.angularVelocities.empty())) {
    // Positions are linear in time with velocities alone; accelerations and turns need a few steps to curve (Karma
    // samples those at instance_samples times, which the object set takes from these)
    const size_t steps = motionStepCount(motion.accelerations.empty() && motion.angularVelocities.empty() ? 2 : 5);
    motion.times.clear();
    for (size_t s = 0; s < steps; s++) {
      motion.times.push_back(motionStepTime(open, close, s, steps) / scale);
    }
  }
  if (motion.times.size() < 2) {
    motion.times.clear();
  }
  return motion;
}

VtMatrix4dArray HdHouCyclesInstancer::transformsAt(SdfPath const &prototypeId,
                                                   std::vector<Motion> const &motions,
                                                   size_t level,
                                                   float time,
                                                   double fps)
{
  Motion const &m = motions[level];
  Arrays arrays;
  arrays.translate = arrayAt(m.translate, _current.translate, time);
  arrays.rotate = arrayAt(m.rotate, _current.rotate, time);
  arrays.scale = arrayAt(m.scale, _current.scale, time);
  arrays.transform = arrayAt(m.transform, _current.transform, time);

  VtVec3fArray offsets;
  std::vector<GfMatrix4d> spins;
  if (!m.velocities.empty() || !m.angularVelocities.empty()) {
    const float dt = time * m.velocityScale / float(fps);
    offsets = m.velocities;
    for (size_t i = 0; i < offsets.size(); i++) {
      offsets[i] *= dt;
      if (i < m.accelerations.size()) {
        offsets[i] += m.accelerations[i] * (0.5f * dt * dt);
      }
    }
    for (GfVec3f const &w : m.angularVelocities) {
      const double degrees = double(w.GetLength()) * dt;
      spins.push_back(degrees != 0.0 ? GfMatrix4d(GfRotation(GfVec3d(w), degrees), GfVec3d(0.0)) : GfMatrix4d(1.0));
    }
  }
  VtMatrix4dArray transforms = compose(GetDelegate()->GetInstanceIndices(GetId(), prototypeId), arrays,
                                       offsets.empty() ? nullptr : &offsets, spins.empty() ? nullptr : &spins);
  if (m.instancerTimes.size() > 1) {
    // compose() applied the instancer's transform at the frame; swap in the one at `time`
    const GfMatrix4d frame = GetDelegate()->GetInstancerTransform(GetId());
    const SampleLerp l = sampleLerp(m.instancerTimes, time);
    const GfMatrix4d at = l.weight == 0.f ? m.instancerTransform[l.a] :
                                            lerpValue(l.weight, m.instancerTransform[l.a], m.instancerTransform[l.b]);
    const GfMatrix4d change = frame.GetInverse() * at;
    for (GfMatrix4d &t : transforms) {
      t = t * change;
    }
  }

  if (auto *parent = static_cast<HdHouCyclesInstancer *>(
          GetDelegate()->GetRenderIndex().GetInstancer(GetParentId())))
  {
    VtMatrix4dArray nested;
    const VtMatrix4dArray outers = parent->transformsAt(GetId(), motions, level + 1, time, fps);
    nested.reserve(outers.size() * transforms.size());
    for (GfMatrix4d const &outer : outers) {
      for (GfMatrix4d const &inner : transforms) {
        nested.push_back(inner * outer);
      }
    }
    return nested;
  }
  return transforms;
}

TimeSamples<VtMatrix4dArray> HdHouCyclesInstancer::ComputeInstanceTransformSamples(
    SdfPath const &prototypeId, HdHouCyclesSession const *session, VtMatrix4dArray const &frame)
{
  TimeSamples<VtMatrix4dArray> out;
  out.times = {0.f};
  out.values = {frame};

  float open, close;
  if (!session || !session->shutterInterval(&open, &close)) {
    return out;
  }

  std::vector<Motion> motions;
  std::vector<float> times;
  for (HdHouCyclesInstancer *level = this; level;
       level = static_cast<HdHouCyclesInstancer *>(
           GetDelegate()->GetRenderIndex().GetInstancer(level->GetParentId())))
  {
    motions.push_back(level->fetchMotion(open, close, session->karmaMotion()));
    times.insert(times.end(), motions.back().times.begin(), motions.back().times.end());
  }
  if (times.empty()) {
    return out;
  }
  std::sort(times.begin(), times.end());
  times.erase(std::unique(times.begin(), times.end(), [](float a, float b) { return std::abs(a - b) < 1e-5f; }), times.end());

  out.times = times;
  out.values.clear();
  for (float t : times) {
    out.values.push_back(transformsAt(prototypeId, motions, 0, t, session->fps()));
    if (out.values.back().size() != frame.size()) {
      // The instance count changes over the shutter: it cannot be blurred
      out.times = {0.f};
      out.values = {frame};
      break;
    }
  }
  return out;
}

InstancePrimvars HdHouCyclesInstancer::ComputeInstancePrimvars(SdfPath const &prototypeId)
{
  const VtIntArray indices = GetDelegate()->GetInstanceIndices(GetId(), prototypeId);
  InstancePrimvars own;
  own.count = indices.size();
  for (auto const &[name, source] : _flatPrimvars) {
    own.byName[name] = gather(source, indices);
  }

  auto *parent = static_cast<HdHouCyclesInstancer *>(
      GetDelegate()->GetRenderIndex().GetInstancer(GetParentId()));
  if (!parent) {
    return own;
  }
  // The same order as the nested transforms: each outer instance, then each of this one's. The
  // nearest instancer that has a value for an instance wins.
  const InstancePrimvars outer = parent->ComputeInstancePrimvars(GetId());
  InstancePrimvars nested;
  nested.count = outer.count * own.count;
  std::map<TfToken, int> names;
  for (auto const &[name, p] : own.byName) {
    names[name] = p.components;
  }
  for (auto const &[name, p] : outer.byName) {
    if (!names.count(name)) {
      names[name] = p.components;
    }
  }
  for (auto const &[name, components] : names) {
    InstancePrimvar result;
    result.components = components;
    result.valid.assign(nested.count, 0);
    if (components == 0) {
      result.strings.assign(nested.count, std::string());
    }
    else {
      result.floats.assign(nested.count * size_t(components), 0.f);
    }
    auto in = own.byName.find(name);
    auto out = outer.byName.find(name);
    const bool hasIn = in != own.byName.end() && in->second.components == components;
    const bool hasOut = out != outer.byName.end() && out->second.components == components;
    for (size_t o = 0; o < outer.count; o++) {
      for (size_t i = 0; i < own.count; i++) {
        const size_t j = o * own.count + i;
        if (hasIn && in->second.valid[i]) {
          copyElement(in->second, i, &result, j);
        }
        else if (hasOut && out->second.valid[o]) {
          copyElement(out->second, o, &result, j);
        }
      }
    }
    nested.byName[name] = std::move(result);
  }
  return nested;
}

PXR_NAMESPACE_CLOSE_SCOPE
