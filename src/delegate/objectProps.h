#pragma once

#include "delegate/motion.h"

#include <pxr/imaging/hd/rprim.h>
#include <pxr/imaging/hd/sceneDelegate.h>

#include <string>

PXR_NAMESPACE_OPEN_SCOPE

/// Karma's Holdout Mode (`karma:object:holdoutmode`): a matte cuts a hole where the camera sees the
/// object, a shadow catcher also collects the shadow other objects cast on it.
enum class HoldoutMode { None, Matte, ShadowCatcher };

/// Per-object state that is not geometry: which rays see the object and how it is held out. The
/// defaults leave the object as it always was.
struct ObjectProps {
  unsigned rayVisibility = ~0u;  ///< ccl::Object visibility bits; ~0 sees every ray
  HoldoutMode holdout = HoldoutMode::None;
  MotionProps motion;  ///< the Motion Blur folder: which motion of the prim blurs, and how
  int maxDiffuse = -1, maxGlossy = -1, maxTransmission = -1;  ///< bounce limits of the object, -1 = only the global ones
  /// ccl::Object shadow_terminator_geometry_offset: Karma's Fix Shadow Terminator (`smoothp`, on by default) is Cycles'
  /// default 0.1; off, the shadow rays leave the flat triangle as in Karma (0)
  float terminatorOffset = 0.1f;
  int faceCulling = 0;  ///< Karma's Backface Culling (`cull_backface`): 0 off, 1 back faces, 2 front faces (core patch 0030)
  /// Karma's Treat As Light Source (`treat_as_lightsource`) 0: the emission is not sampled as a light, only found by the
  /// rays that bounce, one bounce more (core patch 0032). Not authored, Cycles samples it, as Karma's 1
  bool lightSource = true;
  /// Karma's Enable Caustics on the object (`causticsenable`): the caustics it casts. 0 the render settings' switches (not
  /// authored on the prim, or the same as their default), 1 on, 2 off (core patch 0041)
  int caustics = 0;
  std::string assetName;  ///< `primvars:__assetname`: what the Cryptomatte asset layers name (Karma: no entry without it)
};

/// Karma's render visibility expression (`primary|shadow`, `-diffuse&-reflect`, `*`, empty for none)
/// as ccl::Object visibility bits; ~0 for "every ray".
unsigned parseRenderVisibility(std::string const &expression);

/// Reads the object properties authored on `prim` (the primvars of the Geometry settings, which are
/// constant and inherit down the hierarchy). Returns the defaults when none is authored.
ObjectProps readObjectProps(HdRprim const &prim, HdSceneDelegate *delegate);

PXR_NAMESPACE_CLOSE_SCOPE
