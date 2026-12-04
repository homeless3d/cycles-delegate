#pragma once

#include <pxr/base/gf/vec3f.h>
#include <pxr/base/vt/value.h>
#include <pxr/imaging/hd/material.h>
#include <pxr/imaging/hd/sceneDelegate.h>

#include <cmath>
#include <map>

PXR_NAMESPACE_OPEN_SCOPE

/// A geometry light: a mesh, implicit surface or volume with UsdLuxLightAPI (what Houdini's Geometry
/// Light LOP authors). Hydra delivers it as the usual rprim whose material network has a `light`
/// terminal, with the light's inputs as that node's parameters.
struct MeshLightSpec {
  bool isLight = false;
  GfVec3f radiance{0.f};  // colour * intensity * 2^exposure, before normalize and temperature
  bool normalize = false;
  bool temperature = false;
  float kelvin = 6500.f;
};

/// The inputs of the `light` terminal's node, by name without the `inputs:` prefix. Lights Hydra has no
/// type for (Houdini's sky dome, mesh lights) are only readable this way: GetLightParamValue does not
/// find their inputs.
using LightNodeParams = std::map<TfToken, VtValue>;

inline LightNodeParams readLightNodeParams(HdSceneDelegate *delegate, SdfPath const &id)
{
  LightNodeParams params;
  const VtValue resource = delegate->GetMaterialResource(id);
  if (resource.IsHolding<HdMaterialNetworkMap>()) {
    auto const &map = resource.UncheckedGet<HdMaterialNetworkMap>().map;
    const auto light = map.find(TfToken("light"));
    if (light != map.end() && !light->second.nodes.empty()) {
      for (auto const &entry : light->second.nodes.back().parameters) {
        params[entry.first] = entry.second;
      }
    }
  }
  return params;
}

template<typename T> T nodeParam(LightNodeParams const &params, char const *name, T fallback)
{
  const auto it = params.find(TfToken(name));
  return it == params.end() ? fallback : VtValue::Cast<T>(it->second).template GetWithDefault<T>(fallback);
}

inline MeshLightSpec readMeshLight(HdSceneDelegate *delegate, SdfPath const &id)
{
  MeshLightSpec spec;
  const VtValue resource = delegate->GetMaterialResource(id);
  if (!resource.IsHolding<HdMaterialNetworkMap>() ||
      resource.UncheckedGet<HdMaterialNetworkMap>().map.count(TfToken("light")) == 0)
  {
    return spec;
  }
  // UsdLux: only "noMaterialResponse" (the default) takes the radiance from the light's inputs, the
  // other modes take it from the material (Karma 22 renders nothing from the inputs then)
  const VtValue mode = delegate->GetLightParamValue(id, TfToken("light:materialSyncMode"));
  if (mode.IsHolding<TfToken>() && mode.UncheckedGet<TfToken>() != TfToken("noMaterialResponse")) {
    return spec;
  }
  spec.isLight = true;
  const LightNodeParams params = readLightNodeParams(delegate, id);
  spec.radiance = nodeParam<GfVec3f>(params, "color", GfVec3f(1.f)) * nodeParam<float>(params, "intensity", 1.f) *
                  std::exp2(nodeParam<float>(params, "exposure", 0.f));
  spec.normalize = nodeParam<bool>(params, "normalize", false);
  spec.temperature = nodeParam<bool>(params, "enableColorTemperature", false);
  spec.kelvin = nodeParam<float>(params, "colorTemperature", 6500.f);
  return spec;
}

PXR_NAMESPACE_CLOSE_SCOPE
