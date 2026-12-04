#pragma once

#include "delegate/objectDefaults.h"
#include "delegate/primvars.h"

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/vt/value.h>
#include <pxr/imaging/hd/sceneDelegate.h>

#include <string>

PXR_NAMESPACE_OPEN_SCOPE

/// Light groups (Karma: LPE tags). The AOV `C.*<L.'name'>` collects the lights and emissive
/// geometry that carry `name`. Cycles' attribute first, Karma's as an alias:
///   lights    `inputs:cycles:light:lightgroup`  /  `inputs:karma:light:lpetag`
///   geometry  `primvars:cycles:object:lightgroup`  /  `primvars:karma:object:lpetag`
inline std::string stringValue(VtValue const &value)
{
  if (value.IsHolding<std::string>()) {
    return value.UncheckedGet<std::string>();
  }
  if (value.IsHolding<TfToken>()) {
    return value.UncheckedGet<TfToken>().GetString();
  }
  if (value.IsHolding<VtArray<std::string>>()) {
    VtArray<std::string> const &a = value.UncheckedGet<VtArray<std::string>>();
    return a.empty() ? std::string() : a[0];
  }
  if (value.IsHolding<VtArray<TfToken>>()) {
    VtArray<TfToken> const &a = value.UncheckedGet<VtArray<TfToken>>();
    return a.empty() ? std::string() : a[0].GetString();
  }
  return std::string();
}

inline std::string lightGroupOfLight(HdSceneDelegate *delegate, SdfPath const &id)
{
  for (char const *name : {"inputs:cycles:light:lightgroup", "inputs:karma:light:lpetag"}) {
    const std::string group = stringValue(delegate->GetLightParamValue(id, TfToken(name)));
    if (!group.empty()) {
      return group;
    }
  }
  return std::string();
}

/// Karma's `lpetag` in the render settings is every object's default (or override, see objectDefaults.h)
inline std::string lightGroupOfPrim(HdRprim const &prim, HdSceneDelegate *delegate)
{
  return stringValue(objectSetting(delegate, prim.GetId(), "cycles:object:lightgroup", "karma:object:lpetag"));
}

PXR_NAMESPACE_CLOSE_SCOPE
