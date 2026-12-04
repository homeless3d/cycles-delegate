#include "delegate/objectProps.h"
#include "delegate/objectDefaults.h"
#include "delegate/lightgroup.h"
#include "delegate/primvars.h"

#include "kernel/types.h"

#include <pxr/base/tf/stringUtils.h>

#include <cctype>
#include <cstdio>
#include <mutex>
#include <set>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

// Karma's ray types as the Cycles visibility bits. The mask is built from these six only:
// PATH_RAY_REFLECT is set on every reflected ray, so leaving it in an object's mask would make the
// object visible to all of them whatever the diffuse and glossy bits say.
constexpr unsigned kPrimary = ccl::PATH_RAY_CAMERA;
constexpr unsigned kShadow = ccl::PATH_RAY_SHADOW;  // opaque and transparent
constexpr unsigned kDiffuse = ccl::PATH_RAY_DIFFUSE;
constexpr unsigned kReflect = ccl::PATH_RAY_GLOSSY;  // singular rays carry the glossy bit too
constexpr unsigned kRefract = ccl::PATH_RAY_TRANSMIT;
constexpr unsigned kVolume = ccl::PATH_RAY_VOLUME_SCATTER;
constexpr unsigned kAll = kPrimary | kShadow | kDiffuse | kReflect | kRefract | kVolume;

// husk does not print Tf warnings, so this goes straight to stderr; each text once
void warnOnce(std::string const &message)
{
  static std::mutex mutex;
  static std::set<std::string> seen;
  const std::lock_guard<std::mutex> lock(mutex);
  if (seen.insert(message).second) {
    std::fprintf(stderr, "hdHouCycles: warning: %s\n", message.c_str());
  }
}

/// Bits of one token; false for a name that is not a Karma ray type. `sss` is accepted and has no
/// bit: Cycles' random walk has no object visibility.
bool tokenBits(std::string const &token, unsigned *bits)
{
  if (token == "primary") { *bits = kPrimary; }
  else if (token == "shadow") { *bits = kShadow; }
  else if (token == "diffuse") { *bits = kDiffuse; }
  else if (token == "reflect") { *bits = kReflect; }
  else if (token == "refract") { *bits = kRefract; }
  else if (token == "volume") { *bits = kVolume; }
  else if (token == "sss") { *bits = 0; }
  else { return false; }
  return true;
}

}  // namespace

unsigned parseRenderVisibility(std::string const &expression)
{
  std::string text;
  for (char c : expression) {
    if (!std::isspace(static_cast<unsigned char>(c))) {
      text += c;
    }
  }
  if (text == "*") {
    return ~0u;
  }

  // Terms joined by `|`, each the intersection of factors joined by `&`; a factor is `*`, a token
  // or `-token`. Empty means no ray type.
  unsigned mask = 0;
  for (std::string const &term : TfStringSplit(text, "|")) {
    unsigned termMask = kAll;
    for (std::string factor : TfStringSplit(term, "&")) {
      const bool negative = !factor.empty() && factor[0] == '-';
      if (negative) {
        factor.erase(0, 1);
      }
      unsigned bits = 0;
      if (factor == "*") {
        bits = kAll;
      }
      else if (!tokenBits(factor, &bits)) {
        warnOnce("Unknown ray type '" + factor + "' in render visibility '" + expression + "', ignored");
        continue;
      }
      termMask &= negative ? (kAll & ~bits) : bits;
    }
    mask |= termMask;
  }
  return mask == kAll ? ~0u : mask;
}

namespace {

HoldoutMode holdoutFromValue(VtValue const &value, bool *known)
{
  *known = true;
  if (value.IsHolding<std::string>() || value.IsHolding<TfToken>()) {
    const std::string name = TfStringToLower(stringValue(value));
    if (name == "none" || name.empty()) { return HoldoutMode::None; }
    if (name == "matte") { return HoldoutMode::Matte; }
    if (name == "shadow_catcher" || name == "background") { return HoldoutMode::ShadowCatcher; }
    warnOnce("Unknown holdout mode '" + name + "', ignored");
    *known = false;
    return HoldoutMode::None;
  }
  // Karma's integer: 0 none, 1 matte, 2 background
  const VtValue number = VtValue::Cast<int>(value);
  if (number.IsHolding<int>()) {
    const int mode = number.UncheckedGet<int>();
    return mode == 1 ? HoldoutMode::Matte : mode == 2 ? HoldoutMode::ShadowCatcher : HoldoutMode::None;
  }
  *known = false;
  return HoldoutMode::None;
}

}  // namespace

ObjectProps readObjectProps(HdRprim const &prim, HdSceneDelegate *delegate)
{
  ObjectProps props;
  const SdfPath &id = prim.GetId();
  HdInterpolation interpolation;

  // Bounce limits per object (Karma's diffuselimit, reflectlimit, refractlimit, on objects as well as in the render settings).
  // The render settings' value is already the global limit; when `overrideobject` names it, the objects' own go.
  auto limit = [&](char const *cyclesName, char const *karmaName, bool karmaCountsOneLess, int *out) {
    if (objectSettingOverridden(delegate, karmaName)) {
      return;
    }
    for (char const *name : {cyclesName, karmaName}) {
      if (findPrimvar(prim, delegate, TfToken(name), interpolation)) {
        const VtValue value = VtValue::Cast<int>(delegate->Get(id, TfToken(name)));
        if (value.IsHolding<int>()) {
          const int v = std::max(value.UncheckedGet<int>(), 0);
          *out = name == karmaName && karmaCountsOneLess && v > 0 ? v + 1 : v;  // see M08_light_paths
          return;
        }
      }
    }
  };
  limit("cycles:object:max_diffuse_bounces", "karma:object:diffuselimit", false, &props.maxDiffuse);
  limit("cycles:object:max_glossy_bounces", "karma:object:reflectlimit", false, &props.maxGlossy);
  limit("cycles:object:max_transmission_bounces", "karma:object:refractlimit", true, &props.maxTransmission);

  const bool visibilityReset = renderVisibilityReset(delegate);
  for (char const *name : {"cycles:object:rendervisibility", "karma:object:rendervisibility"}) {
    if (visibilityReset) {
      break;
    }
    if (findPrimvar(prim, delegate, TfToken(name), interpolation)) {
      const VtValue value = delegate->Get(id, TfToken(name));
      if (value.IsHolding<std::string>() || value.IsHolding<TfToken>() ||
          value.IsHolding<VtArray<std::string>>() || value.IsHolding<VtArray<TfToken>>())
      {
        props.rayVisibility = parseRenderVisibility(stringValue(value));
        break;
      }
    }
  }
  // Also a default (or an override) of the render settings, which Karma applies to every object; `rendervisibility`
  // there does nothing in Karma (measured, with and without `overrideobject`), so it is not read from them
  {
    bool known;
    const HoldoutMode mode =
        holdoutFromValue(objectSetting(delegate, id, "cycles:object:holdout_mode", "karma:object:holdoutmode"), &known);
    if (known) {
      props.holdout = mode;
    }
  }
  // Fix Shadow Terminator: only shadow rays from smooth-shaded triangles move, in Karma (getSmoothP) as in Cycles
  {
    const VtValue smoothp = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:smoothp"));
    if (smoothp.IsHolding<int>() && smoothp.UncheckedGet<int>() == 0) {
      props.terminatorOffset = 0.f;
    }
  }
  // Backface Culling: rays of every type pass through the culled side (measured with Karma 22, M09_cull_backface). Treat As
  // Light Source 0: the emission counts one bounce more (M09_treat_as_lightsource)
  {
    const VtValue cull = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:cull_backface"));
    if (cull.IsHolding<int>()) {
      props.faceCulling = cull.UncheckedGet<int>();
    }
    const VtValue light = VtValue::Cast<int>(objectSetting(delegate, id, nullptr, "karma:object:treat_as_lightsource"));
    props.lightSource = !(light.IsHolding<int>() && light.UncheckedGet<int>() == 0);
  }
  // Enable Caustics gates the caustics the object casts, measured (a glass ball throws its caustic with it on whatever the
  // render settings say; the value on the receiving floor changes nothing). The render settings' value is already the
  // integrator's switch, so only a value of the prim that differs from it is the object's own (M09_caustics_per_object)
  {
    const VtValue own = VtValue::Cast<int>(
        objectSetting(delegate, id, "cycles:object:causticsenable", "karma:object:causticsenable"));
    const VtValue fallback = VtValue::Cast<int>(objectDefault(delegate, "karma:object:causticsenable"));
    if (own.IsHolding<int>()) {
      const bool on = own.UncheckedGet<int>() != 0;
      const bool settings = fallback.IsHolding<int>() && fallback.UncheckedGet<int>() != 0;
      if (on != settings || !fallback.IsHolding<int>()) {
        props.caustics = on ? 1 : 2;
      }
    }
  }
  if (findPrimvar(prim, delegate, TfToken("__assetname"), interpolation)) {
    props.assetName = stringValue(delegate->Get(id, TfToken("__assetname")));
  }
  props.motion = readMotionProps(delegate, id);
  return props;
}

PXR_NAMESPACE_CLOSE_SCOPE
