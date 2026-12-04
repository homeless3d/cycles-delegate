#include "delegate/motion.h"
#include "delegate/objectDefaults.h"
#include "delegate/lightgroup.h"
#include "delegate/session.h"
#include "delegate/util.h"

#include <pxr/base/gf/math.h>
#include <pxr/base/tf/stringUtils.h>
#include <pxr/imaging/hd/extComputationUtils.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/imaging/hd/tokens.h>

#include <algorithm>
#include <cmath>

PXR_NAMESPACE_OPEN_SCOPE

namespace {
constexpr size_t kMaxSamples = 16;  // stage samples kept per attribute
constexpr size_t kBuffer = 64;      // room for the samples of a stage that is sampled finely, to resample from
}

namespace {

bool intValue(VtValue const &value, int *out)
{
  const VtValue v = VtValue::Cast<int>(value);
  if (!v.IsHolding<int>()) {
    return false;
  }
  *out = v.UncheckedGet<int>();
  return true;
}

}  // namespace

MotionProps readMotionProps(HdSceneDelegate *delegate, SdfPath const &id)
{
  MotionProps props;
  int n;
  if (intValue(objectSetting(delegate, id, "cycles:object:mblur", "karma:object:mblur"), &n)) {
    props.blur = n != 0;
  }
  // The render settings' 0 also switches motion blur off for the objects that author their own 1 (measured with Karma 22,
  // M09_settings_fallbacks)
  if (intValue(objectDefault(delegate, "karma:object:mblur"), &n) && n == 0) {
    props.blur = false;
  }
  if (intValue(objectSetting(delegate, id, "cycles:object:samples_from_stage", "karma:object:samplesfromstage"), &n)) {
    props.samplesFromStage = n != 0;
  }
  if (intValue(objectSetting(delegate, id, "cycles:object:xform_samples", "karma:object:xformsamples"), &n)) {
    props.xformSamples = std::clamp(n, 1, 8);
  }
  if (intValue(objectSetting(delegate, id, "cycles:object:geo_samples", "karma:object:geosamples"), &n)) {
    props.geoSamples = std::clamp(n, 1, 8);
  }
  if (intValue(objectSetting(delegate, id, "cycles:object:instance_samples", "karma:object:instance_samples"), &n)) {
    props.instanceSamples = std::clamp(n, 1, 8);
  }
  // Karma's menu is an integer (0 Linear Blur, 1 Rotation Blur); the Cycles one a token
  const VtValue style = objectSetting(delegate, id, "cycles:object:blur_style", "karma:object:blurstyle");
  if (style.IsHolding<std::string>() || style.IsHolding<TfToken>()) {
    props.linear = TfStringToLower(stringValue(style)) == "linear";
  }
  else if (intValue(style, &n)) {
    props.linear = n == 0;
  }
  return props;
}

float readBlurScale(HdSceneDelegate *delegate, SdfPath const &id)
{
  VtValue value = objectSetting(delegate, id, "blurScale", nullptr);
  if (value.IsEmpty()) {
    value = delegate->Get(id, HdTokens->blurScale);
  }
  const VtValue scale = VtValue::Cast<float>(value);
  return scale.IsHolding<float>() ? std::max(scale.UncheckedGet<float>(), 0.f) : 1.f;
}

size_t alignedStepCount(std::vector<float> const &times, float open, float close, size_t minimum, size_t fallback)
{
  const float span = close - open;
  if (fallback == 0) {
    fallback = minimum;
  }
  if (span <= 0.f) {
    return fallback;
  }
  for (size_t steps = std::max<size_t>(minimum, 3) | 1; steps <= 33; steps += 2) {
    const float last = float(steps - 1);
    bool aligned = true;
    for (const float t : times) {
      const float x = (t - open) / span * last;
      if (x > 1e-3f && x < last - 1e-3f && std::abs(x - std::round(x)) > 2e-3f * last) {
        aligned = false;
        break;
      }
    }
    if (aligned) {
      return steps;
    }
  }
  return fallback;
}

std::vector<float> uniformTimes(float open, float close, size_t count)
{
  std::vector<float> times;
  for (size_t i = 0; i < count; i++) {
    times.push_back(count < 2 ? 0.5f * (open + close) : motionStepTime(open, close, i, count));
  }
  return times;
}

SampleLerp sampleLerp(std::vector<float> const &times, float time)
{
  if (times.size() < 2 || time <= times.front()) {
    return {0, 0, 0.f};
  }
  if (time >= times.back()) {
    return {times.size() - 1, times.size() - 1, 0.f};
  }
  size_t b = size_t(std::upper_bound(times.begin(), times.end(), time) - times.begin());
  const float span = times[b] - times[b - 1];
  return {b - 1, b, span > 0.f ? (time - times[b - 1]) / span : 0.f};
}

namespace {

/// Keeps `keep` of the samples, spread evenly by index over all of them (the first and the last kept).
template<class T> size_t thin(std::vector<float> *times, std::vector<T> *values, size_t n, size_t keep)
{
  if (n <= keep || keep < 2) {
    return n;
  }
  for (size_t i = 0; i < keep; i++) {
    const size_t from = size_t(std::lround(double(i) * double(n - 1) / double(keep - 1)));
    (*times)[i] = (*times)[from];
    (*values)[i] = (*values)[from];
  }
  return keep;
}

}  // namespace

size_t sampleAllPrimvar(HdSceneDelegate *delegate,
                        SdfPath const &id,
                        TfToken const &name,
                        float start,
                        float end,
                        size_t keep,
                        std::vector<float> *times,
                        std::vector<VtValue> *values)
{
  times->resize(kBuffer);
  values->resize(kBuffer);
  size_t n = delegate->SamplePrimvar(id, name, start, end, kBuffer, times->data(), values->data());
  if (n > kBuffer) {
    times->resize(n);
    values->resize(n);
    n = std::min(delegate->SamplePrimvar(id, name, start, end, n, times->data(), values->data()), n);
  }
  return thin(times, values, n, keep);
}

size_t sampleAllTransform(HdSceneDelegate *delegate,
                          SdfPath const &id,
                          bool instancer,
                          float start,
                          float end,
                          size_t keep,
                          std::vector<float> *times,
                          std::vector<GfMatrix4d> *values)
{
  auto sample = [&](size_t room) {
    return instancer ? delegate->SampleInstancerTransform(id, start, end, room, times->data(), values->data()) :
                       delegate->SampleTransform(id, start, end, room, times->data(), values->data());
  };
  times->resize(kBuffer);
  values->resize(kBuffer);
  size_t n = sample(kBuffer);
  if (n > kBuffer) {
    times->resize(n);
    values->resize(n);
    n = std::min(sample(n), n);
  }
  return thin(times, values, n, keep);
}

TimeSamples<GfMatrix4d> sampleTransform(HdSceneDelegate *delegate,
                                        SdfPath const &id,
                                        HdHouCyclesSession const *session)
{
  TimeSamples<GfMatrix4d> out;
  float open, close;
  const float scale = readBlurScale(delegate, id);
  if (session->shutterInterval(&open, &close) && scale > 0.f) {
    // motion:blurScale: the prim moves as over a shutter `scale` times as long (its sample times scaled back below)
    open *= scale;
    close *= scale;
    // UsdImaging linearly interpolates matrices at the ends of the interval it is given, which
    // shrinks rotations. Ask for a wider interval so the authored samples around the shutter come
    // back, drop the synthetic ones at its ends and interpolate rigidly ourselves.
    const float margin = std::max(1.5f, close - open);
    const float from = open - margin, to = close + margin;
    std::vector<float> times;
    std::vector<GfMatrix4d> values;
    const size_t n = sampleAllTransform(delegate, id, false, from, to, kBuffer, &times, &values);
    if (n > 1) {
      size_t first = 0, last = n;
      if (n > 2 && std::abs(times[0] - from) < 1e-4f) {
        first++;
      }
      if (last - first > 2 && std::abs(times[n - 1] - to) < 1e-4f) {
        last--;
      }
      out.times.assign(times.begin() + first, times.begin() + last);
      out.values.assign(values.begin() + first, values.begin() + last);
      for (float &t : out.times) {
        t /= scale;
      }
      out.animated = true;
      return out;
    }
  }
  out.times = {0.f};
  out.values = {delegate->GetTransform(id)};
  // With the shutter closed the samples are not taken: ask if there are any, for any plausible shutter
  float probeTimes[2];
  GfMatrix4d probe[2];
  out.animated = delegate->SampleTransform(id, -100.f, 100.f, 2, probeTimes, probe) > 1;
  return out;
}

namespace {

/// The samples of an array primvar (vec3 or float) over the shutter, resampled to uniform motion steps (see samplePoints).
/// `fetch(open, close, keep, &times, &values)` returns them (the stage's, or those of a computation). False, leaving `out`
/// alone, when there are fewer than two or one does not have the size of `centre`.
template<class A, class Fetch>
bool sampleStage(Fetch const &fetch,
                 MotionProps const &motion,
                 float open,
                 float close,
                 A const &centre,
                 bool karma,
                 TimeSamples<A> &out)
{

  // The stage's samples, or (samples from stage off) `geoSamples` uniform ones over the shutter, interpolated from them.
  // One sample means no blur from positions; velocities do not depend on the count.
  std::vector<float> times;
  std::vector<VtValue> values;
  const bool fromStage = motion.samplesFromStage;
  // At most 17 of the stage's samples (an odd count, evenly spread: as many motion steps)
  const size_t n = motion.geoSamples > 1 ? fetch(open, close, fromStage ? kMaxSamples + 1 : kBuffer, &times, &values) : 0;
  if (n > 1) {
    TimeSamples<A> sampled;
    for (size_t i = 0; i < n; i++) {
      if (!values[i].IsHolding<A>() ||
          values[i].UncheckedGet<A>().size() != centre.size())
      {
        return false;  // topology changes over the shutter cannot be blurred
      }
      sampled.times.push_back(times[i]);
      sampled.values.push_back(values[i].UncheckedGet<A>());
    }
    // Samples that are all the same (a SOP Import of a sim writes the `points`, `normals` and colours of every piece on every frame,
    // whether it deforms or not) are no motion: no motion steps, no motion BVH, no copies of a primvar
    if (std::all_of(sampled.values.begin() + 1, sampled.values.end(), [&](A const &v) { return v == sampled.values[0]; })) {
      out.times = {0.f};
      out.values = {centre};
      out.animated = true;
      return true;
    }
    size_t knots = n;
    if (fromStage && karma) {
      // Karma takes the values at the shutter's ends and the samples inside it, and spreads them evenly over the shutter
      // whatever their times (measured on Karma 22: two samples just inside the shutter hold still for a third of it at
      // each end)
      std::vector<float> at{open};
      for (const float t : sampled.times) {
        if (t > open + 1e-4f && t < close - 1e-4f) {
          at.push_back(t);
        }
      }
      at.push_back(close);
      TimeSamples<A> even;
      even.times = uniformTimes(open, close, at.size());
      for (const float t : at) {
        const SampleLerp l = sampleLerp(sampled.times, t);
        A positions(centre.size());
        for (size_t i = 0; i < centre.size(); i++) {
          positions[i] = GfLerp(l.weight, sampled.values[l.a][i], sampled.values[l.b][i]);
        }
        even.values.push_back(std::move(positions));
      }
      sampled = std::move(even);
      knots = sampled.times.size();
    }
    else if (!fromStage) {
      // Resample to uniform knots by interpolating the authored samples
      TimeSamples<A> uniformKnots;
      uniformKnots.times = uniformTimes(open, close, size_t(motion.geoSamples));
      for (float t : uniformKnots.times) {
        const SampleLerp l = sampleLerp(sampled.times, t);
        A positions(centre.size());
        for (size_t i = 0; i < centre.size(); i++) {
          positions[i] = GfLerp(l.weight, sampled.values[l.a][i], sampled.values[l.b][i]);
        }
        uniformKnots.values.push_back(std::move(positions));
      }
      sampled = std::move(uniformKnots);
      knots = sampled.times.size();
    }
    // Uniform steps over the shutter, as Cycles interpolates between them, on the samples wherever possible: Karma goes
    // linearly from sample to sample, uneven ones included. Cycles goes linearly between steps too, so a step on every sample
    // is all it takes (three for a frame sample in a centred shutter); a step between two samples would only add a copy of
    // every vertex and a time segment to the motion BVH, on a line that is already there
    TimeSamples<A> uniform;
    const size_t steps = alignedStepCount(sampled.times, open, close, knots, motionStepCount(knots));
    for (size_t s = 0; s < steps; s++) {
      const float t = motionStepTime(open, close, s, steps);
      const SampleLerp l = sampleLerp(sampled.times, t);
      A positions(centre.size());
      for (size_t i = 0; i < centre.size(); i++) {
        positions[i] = GfLerp(l.weight, sampled.values[l.a][i], sampled.values[l.b][i]);
      }
      uniform.times.push_back(t);
      uniform.values.push_back(std::move(positions));
    }
    uniform.animated = true;
    out = std::move(uniform);
    return true;
  }
  return false;
}

}  // namespace

TimeSamples<VtVec3fArray> samplePoints(HdSceneDelegate *delegate,
                                       SdfPath const &id,
                                       HdHouCyclesSession const *session,
                                       VtVec3fArray const &centre,
                                       int velocityBlur,
                                       HdExtComputationPrimvarDescriptor const *computed)
{
  // The samples of `points`: the stage's, or those the computation that makes them (UsdSkel's skinning) gives at the times of its
  // inputs (the skeleton's animation)
  auto fetch = [&](float from, float to, size_t keep, std::vector<float> *times, std::vector<VtValue> *values) -> size_t {
    if (!computed) {
      return sampleAllPrimvar(delegate, id, HdTokens->points, from, to, keep, times, values);
    }
    HdExtComputationUtils::SampledValueStore<kMaxSamples> store;
    HdExtComputationUtils::SampleComputedPrimvarValues<kMaxSamples>({*computed}, delegate, from, to, keep, &store);
    auto const it = store.find(computed->name);
    times->clear();
    values->clear();
    if (it != store.end()) {
      for (size_t i = 0; i < it->second.count; i++) {
        times->push_back(it->second.times[i]);
        values->push_back(it->second.values[i]);
      }
    }
    return times->size();
  };
  TimeSamples<VtVec3fArray> out;
  out.times = {0.f};
  out.values = {centre};
  {
    // Whether there are samples at all: only the count (Hydra reads no more values than the room it is given)
    float probeTimes[2];
    VtValue probe[2];
    std::vector<float> computedTimes;
    std::vector<VtValue> computedValues;
    out.animated = (computed ? fetch(-100.f, 100.f, 2, &computedTimes, &computedValues) :
                               delegate->SamplePrimvar(id, HdTokens->points, -100.f, 100.f, 2, probeTimes, probe)) > 1 ||
                   (velocityBlur >= 1 && delegate->Get(id, HdTokens->velocities).IsHolding<VtVec3fArray>());
  }

  float open, close;
  const MotionProps motion = readMotionProps(delegate, id);
  if (!motion.blur || !session->shutterInterval(&open, &close)) {
    return out;
  }
  const VtValue velocities = velocityBlur >= 1 ? delegate->Get(id, HdTokens->velocities) : VtValue();
  const bool hasVelocity = velocities.IsHolding<VtVec3fArray>() &&
                           velocities.UncheckedGet<VtVec3fArray>().size() == centre.size();
  const bool karma = session->karmaMotion();
  const float scale = readBlurScale(delegate, id);

  // Karma ignores the `points` samples of a prim with velocity blur; Cycles' own way takes them first. motion:blurScale
  // stretches the time the samples are taken over.
  if (!(karma && hasVelocity) && scale > 0.f &&
      sampleStage(fetch, motion, open * scale, close * scale, centre, karma, out))
  {
    for (float &t : out.times) {
      t /= scale;
    }
    return out;
  }

  // Extrapolate from the velocities (units per second) and accelerations. Karma does not scale them by motion:blurScale,
  // USD says to
  const float velocityScale = karma ? 1.f : scale;
  if (!hasVelocity || velocityScale <= 0.f) {
    return out;
  }
  VtVec3fArray const &v = velocities.UncheckedGet<VtVec3fArray>();
  const VtValue accel = velocityBlur > 1 ? delegate->Get(id, HdTokens->accelerations) : VtValue();
  const bool hasAccel = accel.IsHolding<VtVec3fArray>() && accel.UncheckedGet<VtVec3fArray>().size() == centre.size();
  const VtVec3fArray none;
  VtVec3fArray const &a = hasAccel ? accel.UncheckedGet<VtVec3fArray>() : none;

  // Positions are linear in time with velocities alone. With accelerations Karma takes `geosamples` positions over the
  // shutter (2 unless authored: open and close) and goes linearly between them; Cycles' own way follows the parabola
  // through 9 steps.
  const size_t knots = !hasAccel ? 2 : karma ? size_t(std::max(motion.geoSamples, 2)) : 5;
  const size_t steps = motionStepCount(knots);
  const float fps = float(session->fps());
  auto at = [&](float t) {
    const float dt = t * velocityScale / fps;
    VtVec3fArray positions(centre.size());
    for (size_t i = 0; i < centre.size(); i++) {
      positions[i] = centre[i] + v[i] * dt + (hasAccel ? a[i] * (0.5f * dt * dt) : GfVec3f(0.f));
    }
    return positions;
  };
  out.times.clear();
  out.values.clear();
  for (size_t s = 0; s < steps; s++) {
    out.times.push_back(motionStepTime(open, close, s, steps));
    if (karma && hasAccel && s % 2 == 1) {
      out.values.emplace_back(centre.size());  // between two of Karma's samples: filled below
    }
    else {
      out.values.push_back(at(out.times.back()));
    }
  }
  if (karma && hasAccel) {
    for (size_t s = 1; s < steps; s += 2) {
      for (size_t i = 0; i < centre.size(); i++) {
        out.values[s][i] = 0.5f * (out.values[s - 1][i] + out.values[s + 1][i]);
      }
    }
  }
  return out;
}

namespace {

template<class A>
TimeSamples<A> samplePrimvar(HdSceneDelegate *delegate,
                             SdfPath const &id,
                             HdHouCyclesSession const *session,
                             TfToken const &name,
                             A const &centre)
{
  TimeSamples<A> out;
  out.times = {0.f};
  out.values = {centre};
  float probeTimes[2];
  VtValue probe[2];
  out.animated = delegate->SamplePrimvar(id, name, -100.f, 100.f, 2, probeTimes, probe) > 1;
  float open, close;
  const MotionProps motion = readMotionProps(delegate, id);
  const float scale = readBlurScale(delegate, id);
  if (out.animated && motion.blur && scale > 0.f && session->shutterInterval(&open, &close) &&
      sampleStage(
          [&](float from, float to, size_t keep, std::vector<float> *times, std::vector<VtValue> *values) {
            return sampleAllPrimvar(delegate, id, name, from, to, keep, times, values);
          },
          motion, open * scale, close * scale, centre, session->karmaMotion(), out))
  {
    for (float &t : out.times) {
      t /= scale;
    }
  }
  return out;
}

template<class A> TimeSamples<A> resample(TimeSamples<A> const &samples, std::vector<float> const &times)
{
  TimeSamples<A> out;
  out.animated = samples.animated;
  for (const float t : times) {
    const SampleLerp l = sampleLerp(samples.times, t);
    A const &a = samples.values[l.a], &b = samples.values[l.b];
    A values(a.size());
    for (size_t i = 0; i < a.size(); i++) {
      values[i] = GfLerp(l.weight, a[i], b[i]);
    }
    out.times.push_back(t);
    out.values.push_back(std::move(values));
  }
  return out;
}

template<class A> A average(TimeSamples<A> const &samples, float open, float close)
{
  constexpr size_t kTimes = 33;
  const TimeSamples<A> steps = resample(samples, uniformTimes(open, close, kTimes));
  A out(steps.values[0].size(), typename A::value_type());  // value-initialised: zero
  for (size_t k = 0; k < kTimes; k++) {
    const float weight = (k == 0 || k == kTimes - 1 ? 0.5f : 1.f) / float(kTimes - 1);
    for (size_t i = 0; i < out.size(); i++) {
      out[i] += steps.values[k][i] * weight;
    }
  }
  return out;
}

template<class A> std::vector<A> steps(TimeSamples<A> const &samples, float open, float close)
{
  if (!samples.moving() || !(close > open) ||
      std::any_of(samples.values.begin(), samples.values.end(), [&](A const &v) { return v.size() != samples.values[0].size(); }))
  {
    return {};
  }
  // The samples are already the motion steps, uniform over the shutter (sampleStage), and the kernel interpolates the copies
  // linearly as the steps are: as many copies as steps (more would only repeat points on the same lines)
  const size_t count = std::clamp<size_t>(samples.values.size(), 3, 17);
  return resample(samples, uniformTimes(open, close, count)).values;
}

}  // namespace

std::vector<VtFloatArray> shutterSteps(TimeSamples<VtFloatArray> const &samples, float open, float close)
{
  return steps(samples, open, close);
}

std::vector<VtVec2fArray> shutterSteps(TimeSamples<VtVec2fArray> const &samples, float open, float close)
{
  return steps(samples, open, close);
}

std::vector<VtVec3fArray> shutterSteps(TimeSamples<VtVec3fArray> const &samples, float open, float close)
{
  return steps(samples, open, close);
}

std::vector<VtVec4fArray> shutterSteps(TimeSamples<VtVec4fArray> const &samples, float open, float close)
{
  return steps(samples, open, close);
}

TimeSamples<VtVec2fArray> sampleVec2Primvar(HdSceneDelegate *delegate,
                                            SdfPath const &id,
                                            HdHouCyclesSession const *session,
                                            TfToken const &name,
                                            VtVec2fArray const &centre)
{
  return samplePrimvar(delegate, id, session, name, centre);
}

TimeSamples<VtVec4fArray> sampleVec4Primvar(HdSceneDelegate *delegate,
                                            SdfPath const &id,
                                            HdHouCyclesSession const *session,
                                            TfToken const &name,
                                            VtVec4fArray const &centre)
{
  return samplePrimvar(delegate, id, session, name, centre);
}

VtVec3fArray averageOverShutter(TimeSamples<VtVec3fArray> const &samples, float open, float close)
{
  return average(samples, open, close);
}

VtFloatArray averageOverShutter(TimeSamples<VtFloatArray> const &samples, float open, float close)
{
  return average(samples, open, close);
}

TimeSamples<VtVec3fArray> sampleVec3Primvar(HdSceneDelegate *delegate,
                                            SdfPath const &id,
                                            HdHouCyclesSession const *session,
                                            TfToken const &name,
                                            VtVec3fArray const &centre)
{
  return samplePrimvar(delegate, id, session, name, centre);
}

TimeSamples<VtFloatArray> sampleFloatPrimvar(HdSceneDelegate *delegate,
                                             SdfPath const &id,
                                             HdHouCyclesSession const *session,
                                             TfToken const &name,
                                             VtFloatArray const &centre)
{
  return samplePrimvar(delegate, id, session, name, centre);
}

TimeSamples<VtVec3fArray> resampleSteps(TimeSamples<VtVec3fArray> const &samples, std::vector<float> const &times)
{
  return resample(samples, times);
}

TimeSamples<VtFloatArray> resampleSteps(TimeSamples<VtFloatArray> const &samples, std::vector<float> const &times)
{
  return resample(samples, times);
}

ccl::Transform interpolateTransform(std::vector<float> const &times,
                                    std::vector<ccl::Transform> const &values,
                                    float time,
                                    bool linear)
{
  const SampleLerp l = sampleLerp(times, time);
  if (l.weight == 0.f) {
    return values[l.a];
  }
  if (linear) {
    const ccl::Transform &a = values[l.a], &b = values[l.b];
    const float w = l.weight;
    ccl::Transform out;
    out.x = a.x + (b.x - a.x) * w;
    out.y = a.y + (b.y - a.y) * w;
    out.z = a.z + (b.z - a.z) * w;
    return out;
  }
  const ccl::Transform pair[2] = {values[l.a], values[l.b]};
  ccl::DecomposedTransform decomposed[2];
  ccl::transform_motion_decompose(decomposed, pair, 2);
  ccl::Transform out;
  ccl::transform_motion_array_interpolate(&out, decomposed, 2, l.weight);
  return out;
}

ccl::array<ccl::Transform> resampleTransforms(std::vector<float> const &times,
                                              std::vector<ccl::Transform> const &values,
                                              float open,
                                              float close,
                                              size_t steps,
                                              bool linear)
{
  if (linear) {
    steps = (steps - 1) * 8 + 1;
  }
  ccl::array<ccl::Transform> out(steps);
  for (size_t s = 0; s < steps; s++) {
    out[s] = interpolateTransform(times, values, motionStepTime(open, close, s, steps), linear);
  }
  return out;
}

PXR_NAMESPACE_CLOSE_SCOPE
