#pragma once

#include <pxr/base/gf/vec2f.h>

#include "delegate/motion.h"

#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/camera.h>

#include <string>
#include <vector>

namespace ccl {
class Camera;
}

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;

/// A Hydra camera that also keeps its transform samples over the shutter (camera motion blur).
class HdHouCyclesCamera final : public HdCamera {
 public:
  using HdCamera::HdCamera;

  void Sync(HdSceneDelegate *delegate,
            HdRenderParam *renderParam,
            HdDirtyBits *dirtyBits) override;

  /// Samples the transform again (the shutter changed).
  void resync(HdHouCyclesSession const *session);
  TimeSamples<GfMatrix4d> const &transformSamples() const { return _samples; }
  /// How much wider the half field of view is (its tangent) at the shutter's open and close than at the frame, from
  /// the focal length and vertical aperture there: a zooming camera blurs as in Karma. 1 and 1 when they do not change.
  GfVec2f const &zoom() const { return _zoom; }

  /// `lens_projection` of the camera's Karma lens material ("polar", "cylindrical",
  /// "polar_equidistant"...), empty when the camera has no lens shader or it is a perspective one.
  std::string const &lensProjection() const { return _lensProjection; }
  /// `rollingshutter` and friends of the kma_physicallens bound to the camera; `mode` is empty without one
  struct LensRolling {
    std::string mode;
    double rotation = 0.0;  // degrees, for mode "custom"
    double scale = 1.0;     // tscale
    VtFloatArray positions, values;  // ramp, for mode "custom"
    bool shutterCurve = false;  // scurve_enabled, with the ramp below
    VtFloatArray curvePositions, curveValues;
    // The bokeh: `bokeh_shape` "poly" is a regular polygon of `numsides`, "map" the image `bokeh_map` (its luminance at
    // most 32 texels a side, first row at the top), anything else a disc
    int numSides = 0;
    double bokehRotation = 0.0;  // bokeh_rot, degrees
    double anisotropy = 0.0;     // bokeh anisotropy -1 to 1
    std::vector<float> bokehMap;
    int bokehMapWidth = 0, bokehMapHeight = 0;
    // Tilt (degrees) and shift (scene units on the image plane for a perspective lens, of the ortho width for an orthographic one,
    // of the half frame for the polar ones), curvature (curv_type quadratic 1, cubic 2) and OpenCV distortion (k1 to k6, p1, p2)
    double tiltX = 0.0, tiltY = 0.0, shiftX = 0.0, shiftY = 0.0;
    int curvatureType = 0;
    double curvature = 0.0;
    std::vector<float> distortion;
    // The weight of a camera ray: lens_addtint * addtint * intensity * 2^(lens_exposure + exposure), vignetting, and
    // chromatic aberration (`aberration`, its ramp `aramp` over the wavelength sample)
    GfVec3f tint{1.f};
    double vignetting = 0.0, aberration = 0.0;
    VtFloatArray aberrationPositions, aberrationValues;
    // Lens maps as read (core patch 0033's LensMapKind; the texels' red, luminance or rgb, first row at the top), mapped to
    // their values in applyCamera: focus_map and fstop_map fit red to [near, far]
    struct Map {
      int kind = 0;
      int width = 0, height = 0, channels = 0;
      std::vector<float> values;
    };
    std::vector<Map> maps;
    double focusNear = 0.0, focusFar = 20.0, fstopNear = 0.0, fstopFar = 10.0;
  };
  LensRolling const &lensRolling() const { return _lensRolling; }

 private:
  std::string _lensProjection;
  LensRolling _lensRolling;
  TimeSamples<GfMatrix4d> _samples;
  GfVec2f _zoom{1.f, 1.f};
  HdSceneDelegate *_delegate = nullptr;
};

/// Sets a Cycles camera from Hydra's (already window-conformed) view and projection matrices, the
/// camera's depth of field and motion, and the panoramic lens settings of the session.
/// The camera's full_width/full_height must be set first. `metersPerUnit` converts stage units.
void applyCamera(HdHouCyclesSession const &session,
                 HdHouCyclesCamera const *hdCamera,
                 GfMatrix4d const &worldToView,
                 GfMatrix4d const &projection,
                 ccl::Camera *camera);

PXR_NAMESPACE_CLOSE_SCOPE
