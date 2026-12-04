#pragma once

#include <pxr/base/gf/vec3f.h>
#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/vt/types.h>
#include <pxr/imaging/hd/light.h>

#include "util/array.h"
#include "util/transform.h"

#include <vector>

namespace ccl {
class Geometry;
class Light;
class Mesh;
class Object;
class Scene;
class Shader;
}

PXR_NAMESPACE_OPEN_SCOPE

/// UsdLux lights as Cycles lights. Dome lights become the world (background) shader.
class HdHouCyclesLight final : public HdLight {
 public:
  HdHouCyclesLight(SdfPath const &id, TfToken const &type) : HdLight(id), _type(type) {}

  static TfTokenVector const &supportedTypes();

  HdDirtyBits GetInitialDirtyBitsMask() const override;
  void Sync(HdSceneDelegate *delegate, HdRenderParam *renderParam, HdDirtyBits *dirtyBits) override;
  void Finalize(HdRenderParam *renderParam) override;
  /// Re-reads everything after a change of units (see HdHouCyclesSession::resyncGeometry()).
  void resync(HdRenderParam *renderParam);
  /// A light inside a native instance (or a point instancer's prototype): one copy of it per instance. Run after the
  /// instancers have synced (by the render pass, after Hydra's sync): Hydra syncs lights before instancers.
  void syncInstances(HdRenderParam *renderParam);

 private:
  void populateShader(HdSceneDelegate *delegate, ccl::Scene *scene, bool tube);
  /// Cycles has no cylinder light: the tube is an emissive mesh, in the light's space.
  void syncTube(ccl::Scene *scene, float radius, float length, bool visible, bool castsShadow);
  void destroyTube(ccl::Scene *scene);
  /// Cycles lets camera rays through a light that is visible to the camera (it adds the emission and the ray goes on),
  /// where Karma's light geometry is opaque, and black from behind: a card behind a rect or disk light, a sphere just inside
  /// a sphere light, seen by camera rays only, hide what is behind them.
  void syncCard(ccl::Scene *scene, bool on);
  void destroyCard(ccl::Scene *scene);

  TfToken _type;
  bool _sky = false;  // Houdini's KarmaSkyDomeLight: a dome whose radiance is a physical sky model
  ccl::Light *_light = nullptr;
  ccl::Light *_shadowLight = nullptr;  // carries the share of the light that shadow:color lets through
  ccl::Light *_backShadowLight = nullptr;  // the back side of the shadow colour light
  std::vector<ccl::Light *> _helpers;      // registered for light linking
  ccl::Light *_backLight = nullptr;  // area lights that are not single sided
  // UsdLux diffuse and specular multipliers that differ: the lights above light diffuse surfaces at the diffuse share, and
  // these copies of them (same order: light, shadow colour, back, back shadow colour) the glossy ones at the specular share
  std::vector<ccl::Light *> _specularTwins;
  ccl::Mesh *_tubeMesh = nullptr;
  ccl::Object *_tubeObject = nullptr;
  GfVec3f _tubeRadiance{0.f};
  ccl::Geometry *_cardGeometry = nullptr;
  float _cardOffset = 0.f;  ///< how far behind a rect or disk light its card is, in the light's space
  ccl::Object *_cardObject = nullptr;
  ccl::Shader *_cardShader = nullptr;
  HdSceneDelegate *_delegate = nullptr;
  /// The light's transform over the shutter (Cycles' ray time 0 to 1) when it moves: empty otherwise. Karma blurs lights;
  /// Cycles interpolates them at the ray's time (patch 0021). The tube and the card move with it.
  ccl::array<ccl::Transform> _motion;
  /// Instanced lights: the transforms of the instances as last applied, and the copies of the light (instance 1 on; the
  /// light itself is instance 0) and of a cylinder light's tube object (instance 1 on)
  VtMatrix4dArray _instanceXforms;
  bool _instancesDirty = false;
  std::vector<ccl::Light *> _instanceLights;
  std::vector<ccl::Object *> _instanceTubes;
};

PXR_NAMESPACE_CLOSE_SCOPE
