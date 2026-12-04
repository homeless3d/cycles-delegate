#include "delegate/instancer.h"
#include "delegate/objectProps.h"
#include "delegate/session.h"

#include <pxr/imaging/hd/renderDelegate.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/rprim.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/imaging/hd/tokens.h>

#include <cmath>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// The first of `names` the instancer carries with a value for instance `i`.
InstancePrimvar const *find(InstancePrimvars const &primvars, std::initializer_list<char const *> names, size_t i)
{
  for (char const *name : names) {
    auto it = primvars.byName.find(TfToken(name));
    if (it != primvars.byName.end() && i < it->second.valid.size() && it->second.valid[i]) {
      return &it->second;
    }
  }
  return nullptr;
}

/// Per-instance holdout: a mode name (Cycles' attribute) or Karma's integer 0, 1, 2.
std::optional<HoldoutMode> holdoutOf(InstancePrimvar const &p, size_t i)
{
  auto mode = [](int n) { return n == 1 ? HoldoutMode::Matte : n == 2 ? HoldoutMode::ShadowCatcher : HoldoutMode::None; };
  if (p.components == 1) {
    return mode(int(std::lround(p.floats[i])));
  }
  if (p.components == 0) {
    const std::string &name = p.strings[i];
    if (name == "matte") { return HoldoutMode::Matte; }
    if (name == "shadow_catcher" || name == "background") { return HoldoutMode::ShadowCatcher; }
    if (name == "none" || name.empty()) { return HoldoutMode::None; }
  }
  return std::nullopt;
}

bool isObjectProperty(TfToken const &name)
{
  static const char *const names[] = {"cycles:object:rendervisibility", "karma:object:rendervisibility",
                                      "cycles:object:holdout_mode",    "karma:object:holdoutmode",
                                      "cycles:object:lightgroup",      "karma:object:lpetag",
                                      "karma:object:instance_vblur"};
  for (const char *n : names) {
    if (name == n) {
      return true;
    }
  }
  return false;
}

}  // namespace

ObjectInstances readInstances(HdRprim const &prim, HdSceneDelegate *delegate)
{
  ObjectInstances instances;
  HdRenderIndex &index = delegate->GetRenderIndex();
  auto *instancer = static_cast<HdHouCyclesInstancer *>(index.GetInstancer(prim.GetInstancerId()));
  if (!instancer) {
    return instances;
  }
  instances.instanced = true;
  instances.motionProps = readMotionProps(delegate, instancer->GetId());
  auto *session = static_cast<HdHouCyclesSession *>(index.GetRenderDelegate()->GetRenderParam());
  instances.transforms = instancer->ComputeInstanceTransforms(prim.GetId());
  instances.motion = instancer->ComputeInstanceTransformSamples(prim.GetId(), session, instances.transforms);

  // What differs per instance
  const InstancePrimvars primvars = instancer->ComputeInstancePrimvars(prim.GetId());
  if (primvars.byName.empty() || primvars.count != instances.transforms.size()) {
    return instances;
  }
  instances.overrides.resize(primvars.count);
  // `overrideobject` in the render settings replaces the instances' own values too
  const bool holdoutOverridden = objectSettingOverridden(delegate, "karma:object:holdoutmode");
  const bool lightGroupOverridden = objectSettingOverridden(delegate, "karma:object:lpetag");
  const bool visibilityReset = renderVisibilityReset(delegate);
  for (size_t i = 0; i < primvars.count; i++) {
    InstanceOverride &over = instances.overrides[i];
    if (InstancePrimvar const *p = visibilityReset ? nullptr : find(primvars, {"cycles:object:rendervisibility", "karma:object:rendervisibility"}, i)) {
      if (p->components == 0) {
        over.rayVisibility = parseRenderVisibility(p->strings[i]);
      }
    }
    if (InstancePrimvar const *p = holdoutOverridden ? nullptr : find(primvars, {"cycles:object:holdout_mode", "karma:object:holdoutmode"}, i)) {
      over.holdout = holdoutOf(*p, i);
    }
    if (InstancePrimvar const *p = lightGroupOverridden ? nullptr : find(primvars, {"cycles:object:lightgroup", "karma:object:lpetag"}, i)) {
      if (p->components == 0) {
        over.lightGroup = p->strings[i];
      }
    }
    for (auto const &[name, p] : primvars.byName) {
      if (p.components == 0 || !p.valid[i] || isObjectProperty(name)) {
        continue;
      }
      InstanceAttribute attribute;
      attribute.name = name.GetString();
      attribute.components = p.components;
      for (int k = 0; k < p.components; k++) {
        attribute.value[k] = p.floats[i * p.components + k];
      }
      if (name == HdTokens->displayColor && p.components == 3) {
        over.color = GfVec3f(attribute.value[0], attribute.value[1], attribute.value[2]);
      }
      over.attributes.push_back(std::move(attribute));
    }
  }
  return instances;
}

PXR_NAMESPACE_CLOSE_SCOPE
