#include "delegate/objectDefaults.h"
#include "delegate/primvars.h"
#include "delegate/session.h"

#include <pxr/base/tf/stringUtils.h>
#include <pxr/imaging/hd/renderDelegate.h>
#include <pxr/imaging/hd/renderIndex.h>

#include <unordered_map>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

constexpr char kObjectPrefix[] = "karma:object:";
const TfToken kOverrideObject("karma:global:overrideobject");
const TfToken kCyclesOverrideObject("cycles:override_object");  // the Cycles tab's alias, which wins

/// The Render Settings LOP authors the menus of `karma:object:*` as tokens holding the menu labels (the
/// geometry primvars are integers). Karma takes the label at its index and ignores any other spelling
/// (measured: `"matte"` and `"Ribbons"` do nothing). Houdini 21 and 22 label one item differently.
const std::unordered_map<std::string, std::vector<std::vector<std::string>>> kMenus = {
    {"holdoutmode", {{"None"}, {"Matte"}, {"Background"}}},
    {"point_style", {{"Discs"}, {"Spheres"}, {"Oriented Discs"}}},
    {"curve_style", {{"Flat Ribbons"}, {"Rounded Curves"}, {"Oriented Ribbons"}, {"USD Default Behaviour"}}},
    {"curve_basis",
     {{"Geometry Default"}, {"Force Linear"}, {"Force Bezier"}, {"Force B-Spline"}, {"Force Catmull-Rom"}}},
    {"vblur", {{"No Velocity Blur"}, {"Velocity Blur"}, {"Acceleration Blur"}}},
    {"instance_vblur", {{"No Velocity Blur"}, {"Velocity Blur"}, {"Acceleration Blur"}}},
    {"blurstyle", {{"Linear Blur"}, {"Rotation Blur"}}},
    {"volumevblurmode", {{"Lattice Deformation"}, {"Lookup Offset"}}},
    {"treat_as_lightsource", {{"No"}, {"Yes"}, {"Auto"}}},
    {"cull_backface", {{"Off"}, {"Cull Backface"}, {"Cull Frontface"}}},
    {"truedisplace",
     {{"Displacement as Bump", "Bump Mapped Displacement"},
      {"True Displacement"},
      {"Disable Displacement Shader"},
      {"Bump Added to Displacement"}}},
};

/// A menu label as Karma's integer; other values unchanged, an unknown label empty
VtValue fromLabel(std::string const &name, VtValue const &value)
{
  if (!value.IsHolding<TfToken>() && !value.IsHolding<std::string>()) {
    return value;
  }
  const auto menu = kMenus.find(name);
  if (menu == kMenus.end()) {
    return value;  // a string property (`lpetag`, `volumefilter`)
  }
  const std::string label = value.IsHolding<TfToken>() ? value.UncheckedGet<TfToken>().GetString() :
                                                          value.UncheckedGet<std::string>();
  for (size_t i = 0; i < menu->second.size(); i++) {
    for (std::string const &item : menu->second[i]) {
      if (label == item) {
        return VtValue(int(i));
      }
    }
  }
  return VtValue();
}

bool globMatch(char const *pattern, char const *text)
{
  if (*pattern == '\0') {
    return *text == '\0';
  }
  if (*pattern == '*') {
    return globMatch(pattern + 1, text) || (*text != '\0' && globMatch(pattern, text + 1));
  }
  return *text != '\0' && (*pattern == '?' || *pattern == *text) && globMatch(pattern + 1, text + 1);
}

ObjectDefaults const *defaultsOf(HdSceneDelegate *delegate)
{
  // The render index of a Cycles prim always holds this delegate, whose render parameter is the session
  HdRenderParam *param = delegate->GetRenderIndex().GetRenderDelegate()->GetRenderParam();
  return param ? &static_cast<HdHouCyclesSession *>(param)->objectDefaults() : nullptr;
}

VtValue primvarValue(HdSceneDelegate *delegate, SdfPath const &id, char const *name)
{
  // not per instance: an object setting on a native instance's own value is ignored, as Karma 22 does (M09_native_instance_velocity)
  HdInterpolation interpolation;
  const PrimvarScope::Use scope(delegate, id);  // (named: the descriptor found lives in it)
  HdPrimvarDescriptor const *desc = scope->find(name, &interpolation, true);
  return desc ? delegate->Get(id, desc->name) : VtValue();
}

}  // namespace

bool matchesNamePattern(std::string const &name, std::string const &pattern)
{
  bool matched = false;
  for (std::string word : TfStringTokenize(pattern, " ,\t\n")) {
    const bool exclude = word[0] == '^';
    if (exclude) {
      word.erase(0, 1);
    }
    if (globMatch(word.c_str(), name.c_str())) {
      matched = !exclude;
    }
  }
  return matched;
}

bool ObjectDefaults::set(TfToken const &key, VtValue const &value, bool *changed)
{
  std::string const &text = key.GetString();
  if (key == kOverrideObject || key == kCyclesOverrideObject) {
    std::string pattern;
    if (value.IsHolding<std::string>()) {
      pattern = value.UncheckedGet<std::string>();
    }
    else if (value.IsHolding<TfToken>()) {
      pattern = value.UncheckedGet<TfToken>().GetString();
    }
    (key == kOverrideObject ? _karmaPattern : _cyclesPattern) = pattern;
    const std::string &effective = _cyclesPattern.empty() ? _karmaPattern : _cyclesPattern;
    *changed = effective != _pattern;
    _pattern = effective;
    return true;
  }
  if (!TfStringStartsWith(text, kObjectPrefix)) {
    return false;
  }
  const std::string name = text.substr(sizeof(kObjectPrefix) - 1);
  const VtValue stored = fromLabel(name, value);
  const auto it = _values.find(name);
  if (stored.IsEmpty()) {
    *changed = it != _values.end();
    if (*changed) {
      _values.erase(it);
    }
    return true;
  }
  *changed = it == _values.end() || it->second != stored;
  _values[name] = stored;
  return true;
}

VtValue ObjectDefaults::value(std::string const &name) const
{
  const auto it = _values.find(name);
  return it == _values.end() ? VtValue() : it->second;
}

bool ObjectDefaults::overrides(std::string const &name) const
{
  return !_pattern.empty() && _values.count(name) != 0 && matchesNamePattern(name, _pattern);
}

bool ObjectDefaults::resetsRenderVisibility() const
{
  return !_pattern.empty() && (matchesNamePattern("rendermask", _pattern) || matchesNamePattern("visibilitymask", _pattern));
}

VtValue objectSetting(HdSceneDelegate *delegate, SdfPath const &id, char const *cyclesName, char const *karmaName)
{
  ObjectDefaults const *defaults = karmaName ? defaultsOf(delegate) : nullptr;
  const std::string shortName = karmaName ? std::string(karmaName).substr(sizeof(kObjectPrefix) - 1) : std::string();
  if (defaults && defaults->overrides(shortName)) {
    return defaults->value(shortName);
  }
  for (char const *name : {cyclesName, karmaName}) {
    if (name) {
      const VtValue value = primvarValue(delegate, id, name);
      if (!value.IsEmpty()) {
        return value;
      }
    }
  }
  return defaults ? defaults->value(shortName) : VtValue();
}

VtValue objectDefault(HdSceneDelegate *delegate, char const *karmaName)
{
  ObjectDefaults const *defaults = defaultsOf(delegate);
  return defaults ? defaults->value(std::string(karmaName).substr(sizeof(kObjectPrefix) - 1)) : VtValue();
}

bool objectSettingOverridden(HdSceneDelegate *delegate, char const *karmaName)
{
  ObjectDefaults const *defaults = defaultsOf(delegate);
  return defaults && defaults->overrides(std::string(karmaName).substr(sizeof(kObjectPrefix) - 1));
}

bool renderVisibilityReset(HdSceneDelegate *delegate)
{
  ObjectDefaults const *defaults = defaultsOf(delegate);
  return defaults && defaults->resetsRenderVisibility();
}

PXR_NAMESPACE_CLOSE_SCOPE
