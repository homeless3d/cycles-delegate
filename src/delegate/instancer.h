#pragma once

#include "delegate/motion.h"
#include "delegate/objectSet.h"

#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/gf/vec3f.h>
#include <pxr/base/gf/vec4f.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/vt/value.h>
#include <pxr/imaging/hd/instancer.h>

#include <map>
#include <string>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;

/// One primvar of an instancer, flattened to what the delegate uses: `components` floats per instance
/// (1 to 4), or strings (`components` 0). `valid[i]` is false for an instance the primvar does not reach.
struct InstancePrimvar {
  int components = 0;
  std::vector<float> floats;
  std::vector<std::string> strings;
  std::vector<char> valid;
};

/// The per-instance primvars of a prototype, in the order of `ComputeInstanceTransforms`.
struct InstancePrimvars {
  size_t count = 0;
  std::map<TfToken, InstancePrimvar> byName;
};

/// Samples of one per-instance array over the shutter.
template<class T> struct Series {
  std::vector<float> times;
  std::vector<VtArray<T>> values;
};

/// Collects the per-instance primvars of a PointInstancer (or native instancer) and turns them
/// into one matrix per instance of a prototype. Parent instancers (nesting) are folded in.
class HdHouCyclesInstancer final : public HdInstancer {
 public:
  HdHouCyclesInstancer(HdSceneDelegate *delegate, SdfPath const &id) : HdInstancer(delegate, id) {}

  void Sync(HdSceneDelegate *delegate, HdRenderParam *renderParam, HdDirtyBits *dirtyBits) override;

  /// The instance matrices at the frame itself.
  VtMatrix4dArray ComputeInstanceTransforms(SdfPath const &prototypeId);

  /// The matrices over the shutter, uniformly spaced and with an odd number of steps, as Cycles wants
  /// them; a single step when nothing in this instancer or its parents moves. Instances move with
  /// the time samples of the instancer's transforms, or with its `velocities` (and `accelerations`)
  /// when `primvars:karma:object:instance_vblur` asks for it, Karma's switch (default off).
  /// `frame` is ComputeInstanceTransforms() of the same prototype, which is what a still instancer returns.
  TimeSamples<VtMatrix4dArray> ComputeInstanceTransformSamples(SdfPath const &prototypeId,
                                                               HdHouCyclesSession const *session,
                                                               VtMatrix4dArray const &frame);

  /// Every instance primvar this instancer and its parents carry, other than the transform ones and
  /// Hydra's own; the nearest instancer that has a name wins.
  InstancePrimvars ComputeInstancePrimvars(SdfPath const &prototypeId);

 private:
  /// The arrays that place the instances, at one time.
  struct Arrays {
    VtVec3fArray translate;
    VtVec4fArray rotate;
    VtVec3fArray scale;
    VtMatrix4dArray transform;
  };

  /// What the delegate sampled of this instancer over the shutter.
  struct Motion {
    Series<GfVec3f> translate;
    Series<GfVec4f> rotate;
    Series<GfVec3f> scale;
    Series<GfMatrix4d> transform;
    std::vector<float> instancerTimes;
    std::vector<GfMatrix4d> instancerTransform;
    VtVec3fArray velocities, accelerations;  ///< when the instancer asks for velocity blur
    VtVec3fArray angularVelocities;          ///< degrees per second about each axis, with velocity blur
    float velocityScale = 1.f;               ///< motion:blurScale on velocity blur (Cycles' own way; Karma's leaves it)
    int velocityBlur = 0;
    std::vector<float> times;  ///< where to evaluate; empty when nothing moves
  };

  void syncPrimvars();
  /// The instance matrices (before the parents) for the given arrays.
  /// `offsets` move the instances, `spins` turn them about their own origin after their orientation (both optional).
  VtMatrix4dArray compose(VtIntArray const &indices,
                          Arrays const &arrays,
                          VtVec3fArray const *offsets,
                          std::vector<GfMatrix4d> const *spins = nullptr) const;
  /// `karma`: the session's cycles:motion_blur_karma.
  Motion fetchMotion(float open, float close, bool karma) const;
  /// The matrices of `prototypeId` at `time` (frames from the current one), parents folded in;
  /// `motions[level]` is this instancer's, the next its parent's.
  VtMatrix4dArray transformsAt(SdfPath const &prototypeId,
                               std::vector<Motion> const &motions,
                               size_t level,
                               float time,
                               double fps);
  int velocityBlur() const;

  Arrays _current;
  VtVec3fArray _velocities;
  VtVec3fArray _accelerations;
  VtVec3fArray _angularVelocities;
  std::map<TfToken, VtValue> _primvars;  ///< generic instance primvars, as Hydra gave them
  std::map<TfToken, InstancePrimvar> _flatPrimvars;  ///< the same as floats or strings, made when they sync
};

/// The instances of `prim`'s prototype: whether it has an instancer at all, one transform per
/// instance and the values that differ per instance. The one place the rprims ask the instancer.
ObjectInstances readInstances(HdRprim const &prim, HdSceneDelegate *delegate);

PXR_NAMESPACE_CLOSE_SCOPE
