#include "delegate/volumeSettings.h"
#include "delegate/lightgroup.h"
#include "delegate/material.h"
#include "delegate/meshObject.h"
#include "delegate/motion.h"
#include "delegate/objectDefaults.h"
#include "delegate/primvars.h"
#include "delegate/session.h"

#include "scene/scene.h"
#include "scene/shader.h"

#include <pxr/base/tf/stringUtils.h>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// A primvar of the prim; Karma's names (`karma:object:*`) also fall back to (or are overridden by) the render settings
VtValue setting(HdRprim const &prim, HdSceneDelegate *delegate, char const *name)
{
  return TfStringStartsWith(name, "karma:object:") ? objectSetting(delegate, prim.GetId(), nullptr, name) :
                                                     objectSetting(delegate, prim.GetId(), name, nullptr);
}

bool floatPrimvar(HdRprim const &prim, HdSceneDelegate *delegate, char const *name, float *out)
{
  const VtValue v = VtValue::Cast<float>(setting(prim, delegate, name));
  if (!v.IsHolding<float>()) {
    return false;
  }
  *out = v.UncheckedGet<float>();
  return true;
}

bool stringPrimvar(HdRprim const &prim, HdSceneDelegate *delegate, char const *name, std::string *out)
{
  *out = stringValue(setting(prim, delegate, name));
  return !out->empty();
}

bool boolPrimvar(HdRprim const &prim, HdSceneDelegate *delegate, char const *name, bool *out)
{
  const VtValue v = VtValue::Cast<int>(setting(prim, delegate, name));
  if (!v.IsHolding<int>()) {
    return false;
  }
  *out = v.UncheckedGet<int>() != 0;
  return true;
}

}  // namespace

std::string VolumeSettings::shaderKey() const
{
  if (*this == VolumeSettings()) {
    return std::string();
  }
  return "|" + std::to_string(stepRate) + "|" + sampling + "|" + interpolation + (homogeneous ? "|h" : "");
}

VolumeSettings readVolumeSettings(HdRprim const &prim, HdSceneDelegate *delegate)
{
  VolumeSettings s;

  float value;
  bool flag;
  std::string name;

  if (boolPrimvar(prim, delegate, "karma:object:volumeuniform", &flag)) {
    s.uniform = flag;
    s.homogeneous = flag;
  }
  if (floatPrimvar(prim, delegate, "cycles:object:volume_step_rate", &value)) {
    s.stepRate = value;
  }
  else {
    // Karma: step rate 0.25 is its default; the quality multiplies the number of steps
    float karma = 0.25f, quality = 1.f;
    const bool hasRate = floatPrimvar(prim, delegate, "karma:object:volumesteprate", &karma);
    const bool hasQuality = floatPrimvar(prim, delegate, "karma:object:volumequality", &quality);
    if (hasRate || hasQuality) {
      s.stepRate = karma / 0.25f * quality;
    }
  }
  s.stepRate = std::max(s.stepRate, 0.01f);

  if (stringPrimvar(prim, delegate, "cycles:object:volume_sampling_method", &name)) {
    s.sampling = name;
  }
  if (stringPrimvar(prim, delegate, "cycles:object:volume_interpolation_method", &name)) {
    s.interpolation = name;
  }
  else if (stringPrimvar(prim, delegate, "karma:object:volumefilter", &name)) {
    s.interpolation = name == "point" ? "closest" :
                      (name == "catrom" || name == "sinc" || name == "blackman" || name == "blackmanharris") ?
                                         "cubic" :
                                         "linear";
  }
  if (boolPrimvar(prim, delegate, "cycles:object:homogeneous_volume", &flag)) {
    s.homogeneous = flag;
  }
  {
    const VtValue v = VtValue::Cast<int>(setting(prim, delegate, "karma:object:vblur"));
    if (!v.IsEmpty()) {
      s.velocityBlur = v.IsHolding<int>() ? v.UncheckedGet<int>() : 0;
    }
  }
  if (!readMotionProps(delegate, prim.GetId()).blur) {
    s.velocityBlur = 0;  // Enable Motion Blur off
  }
  if (floatPrimvar(prim, delegate, "karma:object:volumevblurscale", &value)) {
    s.velocityBlurScale = value;
  }
  return s;
}

void applyVolumeSettings(ccl::Scene *scene, ccl::Shader *shader, VolumeSettings const &s)
{
  shader->set_heterogeneous_volume(!s.homogeneous);
  shader->set_volume_sampling_method(s.sampling == "distance"    ? ccl::VOLUME_SAMPLING_DISTANCE :
                                     s.sampling == "equiangular" ? ccl::VOLUME_SAMPLING_EQUIANGULAR :
                                                                   ccl::VOLUME_SAMPLING_MULTIPLE_IMPORTANCE);
  // the closest voxel is an image setting (see HdHouCyclesField); the shader only has linear and cubic
  shader->set_volume_interpolation_method(s.interpolation == "cubic" ? ccl::VOLUME_INTERPOLATION_CUBIC :
                                                                       ccl::VOLUME_INTERPOLATION_LINEAR);
  shader->tag_update(scene);
}

void syncMeshVolumeSettings(HdRprim const &prim,
                            HdSceneDelegate *delegate,
                            HdHouCyclesMeshObject &geometry,
                            HdHouCyclesSession *session,
                            ccl::Scene *scene)
{
  auto *material = static_cast<HdHouCyclesMaterial *>(
      delegate->GetRenderIndex().GetSprim(HdPrimTypeTokens->material, prim.GetMaterialId()));
  if (!material || !material->hasVolume() || !material->shader()) {
    return;
  }
  const VolumeSettings settings = readVolumeSettings(prim, delegate);
  if (settings == VolumeSettings()) {
    return;
  }
  geometry.setMaterial(material->shaderForVolume(settings, false, session, scene));
}

PXR_NAMESPACE_CLOSE_SCOPE
