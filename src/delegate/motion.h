#pragma once

#include "util/array.h"
#include "util/transform.h"

#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/gf/vec3f.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/vt/types.h>
#include <pxr/base/vt/value.h>
#include <pxr/base/tf/token.h>
#include <pxr/usd/sdf/path.h>

#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;
class HdSceneDelegate;
struct HdExtComputationPrimvarDescriptor;

/// Samples of one attribute over the shutter. Times are relative to the current frame, in frames.
template<class T> struct TimeSamples {
  std::vector<float> times;
  std::vector<T> values;
  /// The attribute varies in time (even if the shutter is closed and a single sample was taken):
  /// a prim without it needs no new samples when the shutter changes.
  bool animated = false;
  bool moving() const { return values.size() > 1; }
};

/// Karma's Motion Blur folder of one prim (`primvars:karma:object:*`, or the Cycles-named `primvars:cycles:object:*`
/// that win). The defaults are Karma's.
struct MotionProps {
  bool blur = true;              ///< mblur / `cycles:object:mblur`: off collapses the prim's motion to its frame sample
  bool samplesFromStage = true;  ///< samplesfromstage / `samples_from_stage`: take the stage's samples, ignoring the counts below
  int xformSamples = 2;          ///< xformsamples / `xform_samples`: uniform samples over the shutter when not from the stage (1: none)
  int geoSamples = 2;            ///< geosamples / `geo_samples`: the same for point positions (1 also ends the stage's blur)
  bool linear = false;           ///< blurstyle 0 / `blur_style = linear`: matrices are interpolated linearly, not as rotations
  int instanceSamples = 0;       ///< instance_samples / `instance_samples` on an instancer; 0 is not authored (the stage's samples)
  bool operator==(MotionProps const &o) const
  {
    return blur == o.blur && samplesFromStage == o.samplesFromStage && xformSamples == o.xformSamples &&
           geoSamples == o.geoSamples && linear == o.linear && instanceSamples == o.instanceSamples;
  }
};

/// Reads the Motion Blur primvars authored on prim or instancer `id` (constant primvars, inherited down the hierarchy).
MotionProps readMotionProps(HdSceneDelegate *delegate, SdfPath const &id);

/// `motion:blurScale` (UsdGeomMotionAPI) of `id`: 1 when not authored. Karma scales the shutter of the prim's transform,
/// `points` samples and instances by it (not velocity blur, measured on Karma 22).
float readBlurScale(HdSceneDelegate *delegate, SdfPath const &id);

/// The smallest odd number of uniform motion steps over [open, close], from `minimum`, that has a step at each of `times`
/// inside the shutter, so that Cycles' linear interpolation between steps goes through the samples (up to 33 steps;
/// `fallback`, or `minimum` when it is 0, when no count up to that does).
size_t alignedStepCount(std::vector<float> const &times, float open, float close, size_t minimum, size_t fallback = 0);

/// `count` times spread uniformly over [open, close], both ends included.
std::vector<float> uniformTimes(float open, float close, size_t count);

/// Cycles wants an odd number of uniformly spaced motion steps (the middle one is the frame itself).
inline size_t motionStepCount(size_t samples)
{
  return samples < 2 ? 1 : 2 * samples - 1;
}

/// Time of step `i` of `steps` over [open, close].
inline float motionStepTime(float open, float close, size_t i, size_t steps)
{
  return open + (close - open) * float(i) / float(steps - 1);
}

/// Index pair and weight that interpolate the samples at `time` (clamped to the sampled range).
struct SampleLerp {
  size_t a, b;
  float weight;
};
SampleLerp sampleLerp(std::vector<float> const &times, float time);

/// Every stage sample of primvar `name` of `id` over [start, end], at most `keep` of them: Hydra fills no more samples than the
/// room it is given and returns how many there are, so a cache with more samples (a sim written every substep) is asked again
/// with room for all, and then thinned to `keep` spread over the whole interval (the first and last always kept). Taking only
/// the first ones held the motion still for the rest of the shutter.
size_t sampleAllPrimvar(HdSceneDelegate *delegate,
                        SdfPath const &id,
                        TfToken const &name,
                        float start,
                        float end,
                        size_t keep,
                        std::vector<float> *times,
                        std::vector<VtValue> *values);
/// The same for the transform of `id` (`instancer`: the instancer's transform, SampleInstancerTransform).
size_t sampleAllTransform(HdSceneDelegate *delegate,
                          SdfPath const &id,
                          bool instancer,
                          float start,
                          float end,
                          size_t keep,
                          std::vector<float> *times,
                          std::vector<GfMatrix4d> *values);

/// Transform of `id` over the session's shutter; a single sample when there is no motion.
TimeSamples<GfMatrix4d> sampleTransform(HdSceneDelegate *delegate,
                                        SdfPath const &id,
                                        HdHouCyclesSession const *session);

/// Vertex positions of `id` over the shutter, from `points` samples or, failing that, from the
/// `velocities` and `accelerations` primvars, which Karma ignores unless the prim asks for it:
/// `velocityBlur` is `primvars:karma:object:vblur` (0 none, 1 velocities, 2 velocities and
/// accelerations). A single sample when there is no motion. `centre` is the position at the frame itself. `computed`: the points
/// are the output of an ext computation (UsdSkel's skinning), sampled over the shutter by running it at the times of its inputs.
TimeSamples<VtVec3fArray> samplePoints(HdSceneDelegate *delegate,
                                       SdfPath const &id,
                                       HdHouCyclesSession const *session,
                                       VtVec3fArray const &centre,
                                       int velocityBlur,
                                       HdExtComputationPrimvarDescriptor const *computed = nullptr);

/// Any other vec3 array primvar of `id` (curve `normals`) over the shutter, from its own samples as samplePoints takes those of
/// `points` (velocities aside). A single sample, `centre`, when there is no motion.
TimeSamples<VtVec3fArray> sampleVec3Primvar(HdSceneDelegate *delegate,
                                            SdfPath const &id,
                                            HdHouCyclesSession const *session,
                                            TfToken const &name,
                                            VtVec3fArray const &centre);

/// The same for a float array primvar (point `widths`).
TimeSamples<VtFloatArray> sampleFloatPrimvar(HdSceneDelegate *delegate,
                                             SdfPath const &id,
                                             HdHouCyclesSession const *session,
                                             TfToken const &name,
                                             VtFloatArray const &centre);

/// `samples` interpolated linearly at `times` (clamped to the sampled range): two attributes onto the same motion steps.
TimeSamples<VtVec3fArray> resampleSteps(TimeSamples<VtVec3fArray> const &samples, std::vector<float> const &times);
TimeSamples<VtFloatArray> resampleSteps(TimeSamples<VtFloatArray> const &samples, std::vector<float> const &times);

/// The mean of the samples over the shutter [open, close] (trapezoid rule on 33 times, the samples interpolated linearly).
/// Cycles has no attribute that changes in time: a colour or any primvar that does is given its mean, which is what Karma's
/// blur makes of it wherever the shading is linear in the value and the prim does not move across the pixel.
VtVec3fArray averageOverShutter(TimeSamples<VtVec3fArray> const &samples, float open, float close);
VtFloatArray averageOverShutter(TimeSamples<VtFloatArray> const &samples, float open, float close);

/// Primvars of two and four floats over the shutter, as sampleVec3Primvar.
TimeSamples<VtVec2fArray> sampleVec2Primvar(HdSceneDelegate *delegate,
                                            SdfPath const &id,
                                            HdHouCyclesSession const *session,
                                            TfToken const &name,
                                            VtVec2fArray const &centre);
TimeSamples<VtVec4fArray> sampleVec4Primvar(HdSceneDelegate *delegate,
                                            SdfPath const &id,
                                            HdHouCyclesSession const *session,
                                            TfToken const &name,
                                            VtVec4fArray const &centre);

/// A primvar that changes over the shutter as Cycles reads it at the time of the ray (core patch 0034): its values at uniform
/// times from open to close, interpolated linearly from the samples, one for each of the n samples (3 to 17). Empty when the
/// samples do not change or change size.
std::vector<VtFloatArray> shutterSteps(TimeSamples<VtFloatArray> const &samples, float open, float close);
std::vector<VtVec2fArray> shutterSteps(TimeSamples<VtVec2fArray> const &samples, float open, float close);
std::vector<VtVec3fArray> shutterSteps(TimeSamples<VtVec3fArray> const &samples, float open, float close);
std::vector<VtVec4fArray> shutterSteps(TimeSamples<VtVec4fArray> const &samples, float open, float close);

/// The transform at `time` between samples, rigidly interpolated (clamped to the sampled range), or
/// matrix by matrix with `linear` (Karma's Linear Blur: a rotating object shrinks half way).
ccl::Transform interpolateTransform(std::vector<float> const &times,
                                    std::vector<ccl::Transform> const &values,
                                    float time,
                                    bool linear = false);

/// Interpolates (decomposed, so rotations stay rigid) onto `steps` uniform times over [open, close].
/// With `linear`, matrix by matrix, and `steps` is refined so that Cycles' own decomposed interpolation
/// between the steps stays close to the matrix lerp (a multiple of the knot spacing, to keep the knots).
ccl::array<ccl::Transform> resampleTransforms(std::vector<float> const &times,
                                              std::vector<ccl::Transform> const &values,
                                              float open,
                                              float close,
                                              size_t steps,
                                              bool linear = false);

PXR_NAMESPACE_CLOSE_SCOPE
