#include "delegate/light.h"
#include "delegate/instancer.h"
#include "delegate/lightgroup.h"
#include "delegate/meshlight.h"
#include "delegate/motion.h"
#include "delegate/session.h"
#include "delegate/util.h"

#include "scene/light.h"
#include "scene/mesh.h"
#include "scene/object.h"
#include "scene/pointcloud.h"
#include "scene/scene.h"
#include "scene/shader.h"
// shader.h must precede background.h, or set_shader() picks the bool overload
#include "scene/background.h"
#include "scene/shader_graph.h"
#include "scene/shader_nodes.h"
#include "util/hash.h"
#include "util/ies.h"
#include "util/path.h"

#include <pxr/base/gf/math.h>
#include <pxr/imaging/hd/changeTracker.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/usd/sdf/assetPath.h>

#include <pxr/imaging/hd/material.h>

#include <algorithm>
#include <cmath>
#include <tuple>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

template<typename T>
T lightParam(HdSceneDelegate *delegate, SdfPath const &id, TfToken const &name, T fallback)
{
  const VtValue value = delegate->GetLightParamValue(id, name);
  return value.IsEmpty() ? fallback : VtValue::Cast<T>(value).GetWithDefault(fallback);
}

/// A Cycles light attribute (`inputs:cycles:light:<name>`), or Karma's equivalent
/// (`inputs:karma:light:<karmaName>`, empty for none), or the fallback.
VtValue cyclesLightValue(HdSceneDelegate *delegate, SdfPath const &id, char const *name, char const *karmaName)
{
  VtValue value = delegate->GetLightParamValue(id, TfToken(std::string("inputs:cycles:light:") + name));
  if (value.IsEmpty() && karmaName[0]) {
    value = delegate->GetLightParamValue(id, TfToken(std::string("inputs:karma:light:") + karmaName));
  }
  return value;
}

template<typename T>
T cyclesLightParam(HdSceneDelegate *delegate, SdfPath const &id, char const *name, char const *karmaName, T fallback)
{
  const VtValue value = cyclesLightValue(delegate, id, name, karmaName);
  return value.IsEmpty() ? fallback : VtValue::Cast<T>(value).template GetWithDefault<T>(fallback);
}

/// Karma's "Contributions" pattern ("diffuse", "diffuse|volume|sss", "-diffuse & -volume & -sss"...)
/// as the ray types a Cycles light is used for.
struct Contributions {
  bool diffuse = true, glossy = true, transmission = true, scatter = true;
};

Contributions parseContributions(std::string const &pattern)
{
  Contributions result;
  if (pattern.empty() || pattern == "*") {
    return result;
  }
  // Categories: diffuse, reflect, coat, sss, volume. Positive terms are united, negative ones ("-x",
  // joined by &) remove from everything
  const char *all[] = {"diffuse", "reflect", "coat", "sss", "volume"};
  bool on[5] = {false, false, false, false, false};
  const bool negative = pattern.find('-') != std::string::npos;
  for (bool &b : on) {
    b = negative;
  }
  for (int i = 0; i < 5; i++) {
    const std::string name = all[i];
    size_t at = 0;
    while ((at = pattern.find(name, at)) != std::string::npos) {
      const bool minus = at > 0 && pattern[at - 1] == '-';
      on[i] = minus ? false : true;
      at += name.size();
    }
  }
  result.diffuse = on[0] || on[3];
  result.glossy = on[1] || on[2];
  result.transmission = on[1] || on[2];
  result.scatter = on[4];
  return result;
}

/// Karma's `spread` (1 = the whole hemisphere, 0 = a parallel beam) is a Gaussian lobe around the
/// light's axis that keeps the power. Standard deviation in radians by spread, from Karma 22 on a
/// 1 x 1 rect light 4 units above a plane (the lobe of the light's own size taken out): 0.3 -> 5.4,
/// 0.5 -> 9.7, 0.8 -> 29 degrees; between the samples it is interpolated in log space.
float spreadSigma(float spread)
{
  static const float s[] = {0.f, 0.3f, 0.5f, 0.8f, 0.9f, 0.999f};
  static const float degrees[] = {1.f, 5.4f, 9.7f, 29.1f, 60.f, 400.f};
  for (int i = 0; i < 5; i++) {
    if (spread <= s[i + 1]) {
      const float t = (spread - s[i]) / (s[i + 1] - s[i]);
      return GfDegreesToRadians(std::exp(std::log(degrees[i]) * (1.f - t) + std::log(degrees[i + 1]) * t));
    }
  }
  return GfDegreesToRadians(400.f);
}

/// 1 / (2 * integral of the lobe times cos * sin over the hemisphere): the factor that keeps the light's power.
float lobeNormalization(float sigma)
{
  double sum = 0.0;
  const int steps = 2000;
  for (int i = 0; i < steps; i++) {
    const double theta = (i + 0.5) * (M_PI_2 / steps);
    sum += std::exp(-theta * theta / (2.0 * sigma * sigma)) * std::cos(theta) * std::sin(theta) * (M_PI_2 / steps);
  }
  return float(0.5 / sum);
}

/// Light filters (UsdLuxLightFilter, listed in the light's `filters`). Cycles has none, but a Karma gel
/// (kma_lfilter_gel) only scales the colour of the light, which Cycles can do: tint, intensity,
/// exposure, and diffuse / specular switching ray types off. The same five parameters of a barn door or
/// gobo work the same way; what those two and blockers and attenuation filters do by direction or lit point
/// is in the shader, see populateShader.
struct GelFilter {
  GfVec3f tint{1.f};
  float scale = 1.f;  // intensity * 2^exposure
  float diffuse = 1.f, specular = 1.f;
};

GelFilter readGelFilters(HdSceneDelegate *delegate, SdfPath const &lightId)
{
  GelFilter gel;
  const VtValue filters = delegate->GetLightParamValue(lightId, TfToken("filters"));
  if (!filters.IsHolding<SdfPathVector>()) {
    return gel;
  }
  for (SdfPath const &path : filters.UncheckedGet<SdfPathVector>()) {
    const VtValue resource = delegate->GetMaterialResource(path);
    if (!resource.IsHolding<HdMaterialNetworkMap>()) {
      continue;
    }
    for (auto const &entry : resource.UncheckedGet<HdMaterialNetworkMap>().map) {
      for (HdMaterialNode const &node : entry.second.nodes) {
        if (node.identifier != TfToken("kma_lfilter_gel") && node.identifier != TfToken("kma_lfilter_barndoor") &&
            node.identifier != TfToken("kma_lfilter_gobo"))
        {
          continue;
        }
        auto value = [&](char const *name, auto fallback) {
          const auto it = node.parameters.find(TfToken(name));
          using T = decltype(fallback);
          return it == node.parameters.end() ? fallback : VtValue::Cast<T>(it->second).template GetWithDefault<T>(fallback);
        };
        for (int i = 0; i < 3; i++) {
          gel.tint[i] *= value("tint", GfVec3f(1.f))[i];
        }
        gel.scale *= value("intensity", 1.f) * std::exp2(value("exposure", 0.f));
        gel.diffuse *= value("diffuse", 1.f);
        gel.specular *= value("specular", 1.f);
      }
    }
  }
  return gel;
}

std::string assetPath(VtValue const &value)
{
  if (!value.IsHolding<SdfAssetPath>()) {
    return std::string();
  }
  SdfAssetPath const &asset = value.UncheckedGet<SdfAssetPath>();
  return asset.GetResolvedPath().empty() ? asset.GetAssetPath() : asset.GetResolvedPath();
}

/// Mean of an IES profile over the sphere, in the units of Cycles' IES node. Dividing by it keeps
/// the light's power, which is what shaping:ies:normalize asks for. Zero if it cannot be read.
float iesMean(std::string const &path)
{
  std::string text;
  ccl::IESFile ies;
  if (!ccl::path_read_text(path, text) || !ies.load(text) || ies.packed_size() == 0) {
    return 0.f;
  }
  std::vector<float> data(size_t(ies.packed_size()));
  ies.pack(data.data());
  const int numH = ccl::__float_as_int(data[0]), numV = ccl::__float_as_int(data[1]);
  float const *h = data.data() + 2, *v = h + numH, *values = v + numV;

  // Trapezoids over the vertical angle, weighted by the solid angle of each band
  auto band = [&](int column) {
    float sum = 0.f;
    float const *intensity = values + size_t(column) * numV;
    for (int i = 0; i + 1 < numV; i++) {
      sum += 0.5f * (intensity[i] + intensity[i + 1]) * (std::cos(v[i]) - std::cos(v[i + 1]));
    }
    return 0.5f * sum;
  };
  if (numH < 2) {
    return band(0);
  }
  float sum = 0.f;
  for (int i = 0; i + 1 < numH; i++) {
    sum += 0.5f * (band(i) + band(i + 1)) * (h[i + 1] - h[i]);
  }
  return sum / (h[numH - 1] - h[0]);
}

const TfToken kPortalLight("portalLight");
const TfToken kUnknownLight("unknownLight");
const TfToken kSkyDomeLight("skyDomeLight");

/// Which Houdini light a generic "light" sprim is, from its material network's node identifier (the
/// universal network for the portal, Karma's for the sky dome). Unknown if it is none we know.
TfToken genericLightKind(HdSceneDelegate *delegate, SdfPath const &id)
{
  const VtValue resource = delegate->GetMaterialResource(id);
  if (resource.IsHolding<HdMaterialNetworkMap>()) {
    for (auto const &entry : resource.UncheckedGet<HdMaterialNetworkMap>().map) {
      for (HdMaterialNode const &node : entry.second.nodes) {
        if (node.identifier == TfToken("PortalLight")) {
          return kPortalLight;
        }
        if (node.identifier == TfToken("KMAskyDomeLight")) {
          return kSkyDomeLight;
        }
      }
    }
  }
  return kUnknownLight;
}

/// The light's transform over the shutter, as steps of Cycles' ray time (0 to 1): the stage's samples of the prim, or
/// empty when it does not move. Karma blurs lights as it does any prim; like its objects, the samples inside the shutter and its
/// ends are spread evenly over it (Match Karma Motion Blur). The kernel interpolates the steps linearly and keeps the directions
/// unit length, so a turning light gets at least 9 steps.
ccl::array<ccl::Transform> lightMotion(HdSceneDelegate *delegate,
                                       SdfPath const &id,
                                       HdHouCyclesSession const *session,
                                       ccl::Transform const &unit)
{
  ccl::array<ccl::Transform> steps;
  float open, close;
  if (!session->shutterInterval(&open, &close)) {
    return steps;
  }
  const TimeSamples<GfMatrix4d> samples = sampleTransform(delegate, id, session);
  if (!samples.moving()) {
    return steps;
  }
  std::vector<float> times = samples.times;
  std::vector<ccl::Transform> values;
  for (GfMatrix4d const &m : samples.values) {
    values.push_back(unit * convertTransform(m));
  }
  if (session->karmaMotion()) {
    std::vector<float> at{open};
    for (const float t : samples.times) {
      if (t > open + 1e-4f && t < close - 1e-4f) {
        at.push_back(t);
      }
    }
    at.push_back(close);
    std::vector<ccl::Transform> even;
    for (const float t : at) {
      even.push_back(interpolateTransform(samples.times, values, t));
    }
    times = uniformTimes(open, close, at.size());
    values = std::move(even);
  }
  return resampleTransforms(times, values, open, close,
                            alignedStepCount(times, open, close, std::max<size_t>(motionStepCount(times.size()), 9)));
}

}  // namespace

TfTokenVector const &HdHouCyclesLight::supportedTypes()
{
  static const TfTokenVector types = {HdPrimTypeTokens->domeLight,
                                      HdPrimTypeTokens->distantLight,
                                      HdPrimTypeTokens->diskLight,
                                      HdPrimTypeTokens->rectLight,
                                      HdPrimTypeTokens->sphereLight,
                                      HdPrimTypeTokens->cylinderLight,
                                      // Houdini's lights without a Hydra type of their own (PortalLight,
                                      // KarmaSkyDomeLight) arrive as "light"; the material network says which
                                      TfToken("light")};
  return types;
}

HdDirtyBits HdHouCyclesLight::GetInitialDirtyBitsMask() const
{
  return DirtyTransform | DirtyParams | DirtyCollection;
}

void HdHouCyclesLight::Sync(HdSceneDelegate *delegate,
                            HdRenderParam *renderParam,
                            HdDirtyBits *dirtyBits)
{
  if (*dirtyBits == Clean) {
    return;
  }

  _delegate = delegate;
  const SceneLock lock(renderParam);
  const SdfPath &id = GetId();
  if (_type == TfToken("light")) {
    _type = genericLightKind(delegate, id);
    if (_type == kSkyDomeLight) {
      _type = HdPrimTypeTokens->domeLight;
      _sky = true;
    }
  }
  if (_type == kUnknownLight) {
    *dirtyBits = Clean;
    return;
  }
  const double metersPerUnit = static_cast<HdHouCyclesSession *>(renderParam)->metersPerUnit();

  if (!_light) {
    _light = lock.scene->create_node<ccl::Light>();
    _light->name = id.GetString();
    _light->set_random_id(ccl::hash_uint2(ccl::hash_string(_light->name.c_str()), 0));
    _light->set_use_mis(true);
    _light->set_use_camera(false);
    _light->set_shader(lock.scene->create_node<ccl::Shader>());
    _light->set_light_type(_type == HdPrimTypeTokens->domeLight    ? ccl::LIGHT_BACKGROUND :
                           _type == HdPrimTypeTokens->distantLight ? ccl::LIGHT_DISTANT :
                           _type == HdPrimTypeTokens->diskLight || _type == HdPrimTypeTokens->rectLight || _type == kPortalLight ?
                                                                     ccl::LIGHT_AREA :
                                                                     ccl::LIGHT_POINT);
    _light->set_ellipse(_type == HdPrimTypeTokens->diskLight);
    _light->set_is_portal(_type == kPortalLight);
    _light->set_size(1.f);  // area lights are sized by sizeu/sizev times this
  }

  if (*dirtyBits & DirtyTransform) {
    const ccl::Transform unit = ccl::transform_scale(ccl::make_float3(float(metersPerUnit)));
    _light->set_tfm(unit * convertTransform(delegate->GetTransform(id)));
    // The light over the shutter: not for the world (a dome) and portals, which are not positioned lights
    _motion.clear();
    if (_type != HdPrimTypeTokens->domeLight && _type != kPortalLight) {
      _motion = lightMotion(delegate, id, static_cast<HdHouCyclesSession const *>(renderParam), unit);
    }
    _light->set_motion(_motion);
  }

  ccl::Object *const previousTube = _tubeObject;
  // UsdLux diffuse / specular multipliers (and those of gel filters). Zero switches the ray type off; equal ones scale the light.
  // Different ones (both above zero) split it: the light keeps diffuse and volume rays at the diffuse share, a copy of it the
  // glossy and transmission rays at the specular share (Cycles evaluates a light once for all the closures of a point)
  float diffuseShare = 1.f, specularShare = 1.f;
  bool glossyRays = true, transmissionRays = true;
  if (*dirtyBits & (DirtyParams | DirtyTransform)) {
    const GelFilter gel = readGelFilters(delegate, id);
    GfVec3f color = lightParam<GfVec3f>(delegate, id, HdLightTokens->color, GfVec3f(1.f));
    for (int i = 0; i < 3; i++) {
      color[i] *= gel.tint[i];
    }
    const float intensity = lightParam<float>(delegate, id, HdLightTokens->intensity, 1.f) * gel.scale;
    const float exposure = lightParam<float>(delegate, id, HdLightTokens->exposure, 0.f);
    ccl::float3 strength = ccl::make_float3(color[0], color[1], color[2]) * intensity *
                           std::exp2(exposure);

    // UsdLux intensities are radiance. Cycles wants watts for point and area lights (hence pi);
    // sun and world strengths already match Karma's output one to one (checked against it)
    if (_type != HdPrimTypeTokens->distantLight && _type != HdPrimTypeTokens->domeLight) {
      strength *= float(M_PI);
    }
    // A point light has no area: UsdLux (and Karma) read the intensity as radiant intensity, which
    // is 4x what Cycles gives for the radiance-derived strength above. Karma ignores this hint on
    // cylinder lights
    const bool point = _type == HdPrimTypeTokens->sphereLight &&
                       lightParam<bool>(delegate, id, TfToken("treatAsPoint"), false);
    if (point) {
      strength *= 4.f;
    }
    // Candela values in an IES file are scaled by Cycles' loader differently from Karma; factor
    // measured over a range of intensities, candela values and radii (M03_ies). With normalize the
    // profile only shapes the light. Rect and disk lights go through the same node
    const std::string ies = assetPath(delegate->GetLightParamValue(id, HdLightTokens->shapingIesFile));
    if (!ies.empty()) {
      const float mean = lightParam<bool>(delegate, id, HdLightTokens->shapingIesNormalize, false) ?
                             iesMean(ies) :
                             0.f;
      strength *= mean > 0.f ? 1.f / mean : 12.83f;
    }
    _light->set_normalize(lightParam<bool>(delegate, id, HdLightTokens->normalize, false));
    _light->set_use_camera(lightParam<bool>(delegate, id, TfToken("visibleInPrimaryRay"), false) ||
                           cyclesLightParam<bool>(delegate, id, "use_camera", "renderlightgeo", false));
    _light->set_use_mis(cyclesLightParam<bool>(delegate, id, "use_mis", "", true));
    _light->set_use_caustics(cyclesLightParam<bool>(delegate, id, "use_caustics", "contributescaustics", true));
    // Karma's Illuminate Background Holdout: a light that adds new light to the plate. Its shadow is left out of the shadow
    // catcher (the shadow AOV), and indirect rays see the background holdouts lit by it (core patch 0040; M09_illuminate_holdouts)
    _light->set_is_shadow_catcher(!cyclesLightParam<bool>(delegate, id, "illuminate_holdouts", "illumbackground", false));
    if (_type == HdPrimTypeTokens->domeLight && _light->is_shadow_catcher_is_modified()) {
      lock.scene->background->tag_update(lock.scene);  // the world carries the dome's flag (patch 0040)
    }
    _light->set_max_bounces(cyclesLightParam<int>(delegate, id, "max_bounces", "", 1024));
    _light->set_shadow_distance(std::max(lightParam<float>(delegate, id, TfToken("shadow:distance"), 0.f), 0.f));
    {
      const Contributions c = parseContributions(
          stringValue(delegate->GetLightParamValue(id, TfToken("inputs:karma:light:contribs"))));
      diffuseShare = std::max(lightParam<float>(delegate, id, HdLightTokens->diffuse, 1.f) * gel.diffuse, 0.f);
      specularShare = std::max(lightParam<float>(delegate, id, HdLightTokens->specular, 1.f) * gel.specular, 0.f);
      const bool diffuseOn = diffuseShare > 0.f, specularOn = specularShare > 0.f;
      glossyRays = cyclesLightParam<bool>(delegate, id, "use_glossy", "", c.glossy) && specularOn;
      transmissionRays = cyclesLightParam<bool>(delegate, id, "use_transmission", "", c.transmission) && specularOn;
      _light->set_use_diffuse(cyclesLightParam<bool>(delegate, id, "use_diffuse", "", c.diffuse) && diffuseOn);
      _light->set_use_glossy(glossyRays);
      _light->set_use_transmission(transmissionRays);
      _light->set_use_scatter(cyclesLightParam<bool>(delegate, id, "use_scatter", "", c.scatter) && diffuseOn);
    }
    // The share the light itself is scaled by: the diffuse one, or the only one that is not zero
    const float lightShare = diffuseShare > 0.f ? diffuseShare : specularShare;
    strength *= lightShare;
    if (_type == HdPrimTypeTokens->domeLight) {
      // Karma downsamples the HDRI to this size for light sampling; Cycles' is the resolution of the sampling map
      _light->set_map_resolution(std::max(cyclesLightParam<int>(delegate, id, "map_resolution", "hdri_max_isize", 1024), 16));
    }
    _light->set_cast_shadow(lightParam<bool>(delegate, id, HdLightTokens->shadowEnable, true));
    {
      const ccl::ustring group(lightGroupOfLight(delegate, id));
      _light->set_lightgroup(group);
      if (_type == HdPrimTypeTokens->domeLight) {
        lock.scene->background->set_lightgroup(group);  // the dome's light comes from the background
      }
    }

    // Area lights are sized in light space: the transform already scales them to metres
    const float unit = float(metersPerUnit);
    if (_type == HdPrimTypeTokens->distantLight) {
      _light->set_angle(GfDegreesToRadians(lightParam<float>(delegate, id, HdLightTokens->angle, 0.53f)));
      // The sky atmosphere drawn with Cycles' Nishita sky, this light being its sun
      static_cast<HdHouCyclesSession *>(renderParam)
          ->setNishitaSun(_light, stringValue(cyclesLightValue(delegate, id, "sky_model", "")) == "Nishita");
    }
    else if (_type == HdPrimTypeTokens->diskLight) {
      const float size = 2.f * lightParam<float>(delegate, id, HdLightTokens->radius, 0.5f);
      _light->set_sizeu(size);
      _light->set_sizev(size);
    }
    else if (_type == HdPrimTypeTokens->rectLight || _type == kPortalLight) {
      _light->set_sizeu(lightParam<float>(delegate, id, HdLightTokens->width, 1.f));
      _light->set_sizev(lightParam<float>(delegate, id, HdLightTokens->height, 1.f));
    }
    else if (_type == HdPrimTypeTokens->sphereLight || _type == HdPrimTypeTokens->cylinderLight) {
      _light->set_size(point ? 0.f : lightParam<float>(delegate, id, HdLightTokens->radius, 0.5f) * unit);
    }

    // UsdLux' default cone half-angle is 90 degrees, which restricts nothing on a sphere (but Cycles
    // would make it a hemisphere). Softness is the share of the cone's angle that fades, in Cycles
    // the share of its cosine range. Rect and disk lights do it in their shader
    const VtValue coneValue = delegate->GetLightParamValue(id, HdLightTokens->shapingConeAngle);
    const float cone = GfDegreesToRadians(VtValue::Cast<float>(coneValue).GetWithDefault(90.f));
    const bool shaped = !coneValue.IsEmpty() && cone < float(M_PI_2);
    if (_type == HdPrimTypeTokens->sphereLight || _type == HdPrimTypeTokens->cylinderLight) {
      const float softness = GfClamp(lightParam<float>(delegate, id, HdLightTokens->shapingConeSoftness, 0.f), 0.f, 1.f);
      const float cosCone = std::cos(cone);
      _light->set_spot_angle(2.f * cone);
      _light->set_spot_smooth((std::cos(cone * (1.f - softness)) - cosCone) / (1.f - cosCone));
      _light->set_light_type(shaped ? ccl::LIGHT_SPOT : ccl::LIGHT_POINT);
    }

    const float tubeLength = lightParam<float>(delegate, id, HdLightTokens->length, 1.f);
    const bool line = lightParam<bool>(delegate, id, TfToken("treatAsLine"), false);
    // A line has no radius of its own: Karma's output only depends on its length, and its falloff along and across
    // the line matches an ideal line about 1.5 times as long as `length` (fitted on the ring means of M03_cylinder_line)
    const float tubeRadius = line ? 0.005f * tubeLength : lightParam<float>(delegate, id, HdLightTokens->radius, 0.5f);
    const bool tube = _type == HdPrimTypeTokens->cylinderLight && ies.empty() && !shaped;
    const bool visible = delegate->GetVisible(id);
    // A disabled light has zero strength so the light manager counts it as off. The light of a tube
    // stays in the scene like that, so the world knows there is a light
    _light->set_strength(visible && !tube ? strength : ccl::zero_float3());
    _light->set_is_enabled(visible && !tube);
    _tubeRadiance = GfVec3f(0.f);
    if (tube) {
      // Half the radiance of a surface emitter, as measured with Karma over radius and length
      GfVec3f radiance = 0.5f * color * intensity * std::exp2(exposure) * lightShare;
      if (line) {
        radiance *= 1.897f / tubeRadius;  // measured with Karma, where normalize does nothing here
      }
      else if (lightParam<bool>(delegate, id, HdLightTokens->normalize, false)) {
        radiance /= 2.f * float(M_PI) * tubeRadius * tubeLength;  // per unit of the tube's area
      }
      _tubeRadiance = radiance;
    }

    // The shader is made of the light's parameters; only a dome's also of its transform (its image turns with it). A light
    // that is only moved keeps its graph: a new one would be compiled again at every step of a drag
    if ((*dirtyBits & DirtyParams) || _type == HdPrimTypeTokens->domeLight) {
      populateShader(delegate, lock.scene, tube);
    }
    if (tube) {
      syncTube(lock.scene, tubeRadius, line ? 1.5f * tubeLength : tubeLength, visible,
               cyclesLightParam<bool>(delegate, id, "lightgeo_casts_shadow", "lightgeocastsshadow", false));
    }
    else {
      destroyTube(lock.scene);
    }
    syncCard(lock.scene, visible && _light->get_use_camera() && !tube &&
                             (_type == HdPrimTypeTokens->rectLight || _type == HdPrimTypeTokens->diskLight ||
                              (_type == HdPrimTypeTokens->sphereLight && !point)));
  }

  // UsdLux shadow:color: the light that reaches a shadowed point is the light times this colour (default black).
  // Cycles' shadow rays are all or nothing, so a second light that casts no shadow carries the share c and the
  // light itself the share 1 - c: lit points get both, shadowed ones only c. Not part of light linking, and
  // not for dome lights, cylinder tubes or invisible lights
  if (*dirtyBits & (DirtyParams | DirtyTransform)) {
    const GfVec3f c = lightParam<GfVec3f>(delegate, id, TfToken("shadow:color"), GfVec3f(0.f));
    const bool tinted = (c[0] > 0.f || c[1] > 0.f || c[2] > 0.f) && _type != HdPrimTypeTokens->domeLight &&
                        !_tubeObject && _light->get_is_enabled() &&
                        lightParam<bool>(delegate, id, HdLightTokens->shadowEnable, true);
    if (tinted && !_shadowLight) {
      _shadowLight = lock.scene->create_node<ccl::Light>();
      _shadowLight->name = id.GetString() + ":shadowcolor";
    }
    if (!tinted && _shadowLight) {
      lock.scene->delete_node(_shadowLight);
      _shadowLight = nullptr;
    }
    if (_shadowLight) {
      for (ccl::SocketType const &socket : _light->type->inputs) {
        _shadowLight->copy_value(socket, *_light, socket);
      }
      const ccl::float3 share = ccl::make_float3(GfClamp(c[0], 0.f, 1.f), GfClamp(c[1], 0.f, 1.f), GfClamp(c[2], 0.f, 1.f));
      const ccl::float3 full = _light->get_strength();
      _light->set_strength(full * (ccl::make_float3(1.f) - share));
      _shadowLight->set_strength(full * share);
      _shadowLight->set_cast_shadow(false);
      // A ray leaving a surface meets only the first of two lights in the same place: the share would be lost to those rays
      // (a glossy reflection of the light came out darker). Sampled directly only, it is never met by them
      _shadowLight->set_use_mis(false);
      if (_shadowLight->is_modified()) {
        _shadowLight->tag_update(lock.scene);
      }
    }
  }

  // Karma's "Single Sided" off: area lights emit from both sides. Cycles' emit forward only, so a second light
  // looks the other way (it is not part of light linking)
  if (*dirtyBits & (DirtyParams | DirtyTransform)) {
    const bool both = (_type == HdPrimTypeTokens->rectLight || _type == HdPrimTypeTokens->diskLight) &&
                      !cyclesLightParam<bool>(delegate, id, "single_sided", "singlesided", true);
    if (both && !_backLight) {
      _backLight = lock.scene->create_node<ccl::Light>();
      _backLight->name = id.GetString() + ":back";
    }
    if (!both && _backLight) {
      lock.scene->delete_node(_backLight);
      _backLight = nullptr;
    }
    if (both && _shadowLight && !_backShadowLight) {
      _backShadowLight = lock.scene->create_node<ccl::Light>();
      _backShadowLight->name = id.GetString() + ":backshadowcolor";
    }
    if (!(both && _shadowLight) && _backShadowLight) {
      lock.scene->delete_node(_backShadowLight);
      _backShadowLight = nullptr;
    }
    // Turned around the light's own Y axis (x and z negated)
    ccl::Transform turn = ccl::transform_identity();
    turn.x.x = -1.f;
    turn.z.z = -1.f;
    for (auto const &pair : {std::make_pair(_backLight, _light), std::make_pair(_backShadowLight, _shadowLight)}) {
      ccl::Light *back = pair.first, *front = pair.second;
      if (!back) {
        continue;
      }
      for (ccl::SocketType const &socket : front->type->inputs) {
        back->copy_value(socket, *front, socket);
      }
      // Behind the card when there is one: seen from behind, the camera must meet this light first
      const ccl::Transform behind = ccl::transform_translate(ccl::make_float3(0.f, 0.f, 2.f * _cardOffset)) * turn;
      back->set_tfm(front->get_tfm() * behind);
      ccl::array<ccl::Transform> backMotion(_motion.size());
      for (size_t s = 0; s < _motion.size(); s++) {
        backMotion[s] = _motion[s] * behind;
      }
      back->set_motion(backMotion);
      if (back->is_modified()) {
        back->tag_update(lock.scene);
      }
    }
  }

  // Different diffuse and specular multipliers: a copy of each light for the glossy and transmission rays. Not for domes (one
  // world: it keeps the diffuse share) and tubes (an emissive mesh)
  if (*dirtyBits & (DirtyParams | DirtyTransform)) {
    const bool split = diffuseShare > 0.f && specularShare > 0.f && diffuseShare != specularShare &&
                       (glossyRays || transmissionRays) && _light->get_is_enabled() &&
                       _type != HdPrimTypeTokens->domeLight;
    std::vector<ccl::Light *> sources;
    if (split) {
      for (ccl::Light *light : {_light, _shadowLight, _backLight, _backShadowLight}) {
        if (light) {
          sources.push_back(light);
        }
      }
    }
    while (_specularTwins.size() > sources.size()) {
      lock.scene->delete_node(_specularTwins.back());
      _specularTwins.pop_back();
    }
    for (size_t i = 0; i < sources.size(); i++) {
      if (i == _specularTwins.size()) {
        _specularTwins.push_back(lock.scene->create_node<ccl::Light>());
        _specularTwins.back()->name = sources[i]->name.string() + ":specular";
      }
      ccl::Light *twin = _specularTwins[i];
      for (ccl::SocketType const &socket : sources[i]->type->inputs) {
        twin->copy_value(socket, *sources[i], socket);
      }
      twin->set_strength(sources[i]->get_strength() * (specularShare / diffuseShare));
      twin->set_use_diffuse(false);
      twin->set_use_scatter(false);
      twin->set_use_glossy(glossyRays);
      twin->set_use_transmission(transmissionRays);
      twin->set_use_camera(false);  // the camera sees the light once
      sources[i]->set_use_glossy(false);
      sources[i]->set_use_transmission(false);
      // A ray that leaves a surface meets only the first of two lights in the same place, and a light that ignores its ray
      // type then gives nothing: the reflections of the light would be lost. Lights without MIS are not met by such rays, so
      // the diffuse share is sampled directly only (diffuse light needs no hit) and the glossy rays meet the copy
      sources[i]->set_use_mis(false);
      if (sources[i]->is_modified()) {
        sources[i]->tag_update(lock.scene);
      }
      if (twin->is_modified()) {
        twin->tag_update(lock.scene);
      }
    }
  }

  std::vector<ccl::Light *> helpers;
  for (ccl::Light *helper : {_shadowLight, _backLight, _backShadowLight}) {
    if (helper) {
      helpers.push_back(helper);
    }
  }
  helpers.insert(helpers.end(), _specularTwins.begin(), _specularTwins.end());
  helpers.insert(helpers.end(), _instanceLights.begin(), _instanceLights.end());
  if ((*dirtyBits & DirtyCollection) || _tubeObject != previousTube || helpers != _helpers) {
    _helpers = helpers;
    auto *session = static_cast<HdHouCyclesSession *>(renderParam);
    session->setLinkedLight(this,
                            {_light,
                             _tubeObject,
                             lightParam<TfToken>(delegate, id, HdTokens->lightLink, TfToken()),
                             lightParam<TfToken>(delegate, id, HdTokens->shadowLink, TfToken()),
                             helpers});
  }
  if (*dirtyBits & (DirtyParams | DirtyTransform)) {
    _instancesDirty = true;  // the copies follow the light (syncInstances)
  }
  if (_light->is_modified()) {
    _light->tag_update(lock.scene);
  }
  *dirtyBits = Clean;
}

void HdHouCyclesLight::syncInstances(HdRenderParam *renderParam)
{
  if (!_light || !_delegate || _type == HdPrimTypeTokens->domeLight || _type == kPortalLight) {
    return;
  }
  const SdfPath &id = GetId();
  VtMatrix4dArray xforms;
  const SdfPath instancerId = _delegate->GetInstancerId(id);
  if (!instancerId.IsEmpty()) {
    if (auto *instancer = static_cast<HdHouCyclesInstancer *>(_delegate->GetRenderIndex().GetInstancer(instancerId))) {
      // Hydra syncs an instancer for the rprims that use it: one that only instances lights is never synced
      HdChangeTracker &tracker = _delegate->GetRenderIndex().GetChangeTracker();
      HdDirtyBits bits = tracker.GetInstancerDirtyBits(instancerId);
      if (bits != HdChangeTracker::Clean) {
        instancer->Sync(_delegate, renderParam, &bits);
        tracker.MarkInstancerClean(instancerId);
      }
      xforms = instancer->ComputeInstanceTransforms(id);
    }
  }
  if (!_instancesDirty && xforms == _instanceXforms) {
    return;
  }
  const SceneLock lock(renderParam);
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  _instancesDirty = false;
  const size_t copies = xforms.empty() ? 0 : xforms.size() - 1;
  const bool countChanged = copies != _instanceLights.size();
  _instanceXforms = xforms;
  while (_instanceLights.size() > copies) {
    lock.scene->delete_node(_instanceLights.back());
    _instanceLights.pop_back();
  }
  while (_instanceTubes.size() > (_tubeObject ? copies : 0)) {
    lock.scene->delete_node(_instanceTubes.back());
    _instanceTubes.pop_back();
  }
  if (!xforms.empty()) {
    // Each instance: the light's own transform, then the instance's. Instances do not blur (the light's motion is dropped)
    const ccl::Transform unit = ccl::transform_scale(ccl::make_float3(float(session->metersPerUnit())));
    const GfMatrix4d local = _delegate->GetTransform(id);
    auto place = [&](size_t i) { return unit * convertTransform(local * xforms[i]); };
    ccl::array<ccl::Transform> still;
    for (size_t i = 0; i < copies; i++) {
      if (i == _instanceLights.size()) {
        _instanceLights.push_back(lock.scene->create_node<ccl::Light>());
        _instanceLights.back()->name = _light->name.string() + ":instance" + std::to_string(i + 1);
      }
      ccl::Light *copy = _instanceLights[i];
      const ccl::ustring name = copy->name;
      for (ccl::SocketType const &socket : _light->type->inputs) {
        copy->copy_value(socket, *_light, socket);
      }
      copy->name = name;
      copy->set_random_id(ccl::hash_uint2(ccl::hash_string(name.c_str()), 0));
      copy->set_tfm(place(i + 1));
      copy->set_motion(still);
      if (copy->is_modified()) {
        copy->tag_update(lock.scene);
      }
    }
    _light->set_tfm(place(0));
    _light->set_motion(still);
    if (_light->is_modified()) {
      _light->tag_update(lock.scene);
    }
    if (_tubeObject) {
      _tubeObject->set_tfm(place(0));
      _tubeObject->set_motion(still);
      _tubeObject->tag_update(lock.scene);
      for (size_t i = 0; i < copies; i++) {
        if (i == _instanceTubes.size()) {
          _instanceTubes.push_back(lock.scene->create_node<ccl::Object>());
        }
        ccl::Object *tube = _instanceTubes[i];
        for (ccl::SocketType const &socket : _tubeObject->type->inputs) {
          tube->copy_value(socket, *_tubeObject, socket);
        }
        tube->set_random_id(ccl::hash_uint2(_tubeObject->get_random_id(), uint(i + 1)));
        tube->set_tfm(place(i + 1));
        tube->tag_update(lock.scene);
      }
    }
  }
  if (countChanged) {
    // The copies follow the light's linking: registered with its helpers
    std::vector<ccl::Light *> helpers;
    for (ccl::Light *helper : _helpers) {
      if (std::find(_instanceLights.begin(), _instanceLights.end(), helper) == _instanceLights.end() &&
          helper->name.string().find(":instance") == std::string::npos)
      {
        helpers.push_back(helper);
      }
    }
    helpers.insert(helpers.end(), _instanceLights.begin(), _instanceLights.end());
    _helpers = helpers;
    session->setLinkedLight(this,
                            {_light,
                             _tubeObject,
                             lightParam<TfToken>(_delegate, id, HdTokens->lightLink, TfToken()),
                             lightParam<TfToken>(_delegate, id, HdTokens->shadowLink, TfToken()),
                             helpers});
  }
}

void HdHouCyclesLight::resync(HdRenderParam *renderParam)
{
  if (_delegate) {
    HdDirtyBits bits = DirtyTransform | DirtyParams;
    Sync(_delegate, renderParam, &bits);
  }
}

void HdHouCyclesLight::syncTube(ccl::Scene *scene, float radius, float length, bool visible, bool castsShadow)
{
  if (!_tubeMesh) {
    _tubeMesh = scene->create_node<ccl::Mesh>();
    _tubeMesh->name = _light->name;
    _tubeObject = scene->create_node<ccl::Object>();
    _tubeObject->set_geometry(_tubeMesh);
    _tubeObject->set_random_id(_light->get_random_id());
  }

  // The caps do not emit (UsdLux), so an open tube along X
  constexpr int kSides = 32;
  _tubeMesh->clear(true);
  _tubeMesh->reserve_mesh(2 * kSides, 2 * kSides);
  for (int i = 0; i < kSides; i++) {
    const float angle = 2.f * float(M_PI) * float(i) / kSides;
    const float y = radius * std::cos(angle), z = radius * std::sin(angle);
    _tubeMesh->add_vertex(ccl::make_float3(-0.5f * length, y, z));
    _tubeMesh->add_vertex(ccl::make_float3(0.5f * length, y, z));
  }
  for (int i = 0; i < kSides; i++) {
    const int a = 2 * i, b = a + 1, c = 2 * ((i + 1) % kSides), d = c + 1;
    _tubeMesh->add_triangle(a, c, b, 0, true);
    _tubeMesh->add_triangle(b, c, d, 0, true);
  }
  ccl::array<ccl::Node *> shaders(1);
  shaders[0] = _light->get_shader();
  _light->get_shader()->tag_used(scene);
  _tubeMesh->set_used_shaders(shaders);
  _tubeMesh->tag_update(scene, true);

  // Only seen by what it lights: it must not shadow other lights or itself
  const uint hidden = (castsShadow ? 0u : uint(ccl::PATH_RAY_SHADOW)) | (_light->get_use_camera() ? 0u : uint(ccl::PATH_RAY_CAMERA));
  _tubeObject->set_visibility(visible ? uint(ccl::PATH_RAY_ALL_VISIBILITY) & ~hidden : 0u);
  _tubeObject->set_tfm(_motion.empty() ? _light->get_tfm() : _motion[_motion.size() / 2]);
  _tubeObject->set_motion(_motion);
  _tubeObject->tag_update(scene);
}

void HdHouCyclesLight::syncCard(ccl::Scene *scene, bool on)
{
  if (!on) {
    destroyCard(scene);
    return;
  }
  const bool sphere = _type == HdPrimTypeTokens->sphereLight;
  if (!_cardObject) {
    _cardShader = scene->create_node<ccl::Shader>();  // no closure: black, and the path ends
    _cardShader->name = ccl::ustring("defaultshader");  // what Karma's Cryptomatte material layers give a light
    _cardShader->set_graph(std::make_unique<ccl::ShaderGraph>());
    _cardShader->tag_update(scene);
    if (sphere) {
      _cardGeometry = scene->create_node<ccl::PointCloud>();
    }
    else {
      _cardGeometry = scene->create_node<ccl::Mesh>();
    }
    _cardObject = scene->create_node<ccl::Object>();
    _cardObject->name = ccl::ustring();  // Karma's Cryptomatte object layers have no entry for a light
    _cardObject->set_geometry(_cardGeometry);
    _cardObject->set_random_id(_light->get_random_id());
  }

  ccl::Transform tfm = _light->get_tfm();
  ccl::array<ccl::Transform> cardMotion(_motion);
  if (!cardMotion.empty()) {
    tfm = _motion[_motion.size() / 2];
  }
  if (sphere) {
    // Just inside the light's sphere (exact, a point of a point cloud): the camera meets the light first and adds its emission.
    // The radius is already in metres and Cycles ignores the transform's scale, so the object only has the light's position
    auto *cloud = static_cast<ccl::PointCloud *>(_cardGeometry);
    cloud->clear(true);
    cloud->reserve(1);
    cloud->add_point(ccl::make_float3(0.f), (1.f - 1e-3f) * _light->get_size());
    tfm = ccl::transform_translate(ccl::make_float3(tfm.x.w, tfm.y.w, tfm.z.w));  // the middle step's position, when it moves
    for (size_t s = 0; s < cardMotion.size(); s++) {
      cardMotion[s] = ccl::transform_translate(ccl::make_float3(_motion[s].x.w, _motion[s].y.w, _motion[s].z.w));
    }
    _cardOffset = 0.f;
  }
  else {
    // In the light's space, just behind its plane (Cycles' area lights emit along -z): the camera meets the light first
    auto *mesh = static_cast<ccl::Mesh *>(_cardGeometry);
    const float hu = 0.5f * _light->get_sizeu() * _light->get_size();
    const float hv = 0.5f * _light->get_sizev() * _light->get_size();
    _cardOffset = 1e-3f * std::max(hu, hv);
    const bool ellipse = _light->get_ellipse();
    const int sides = ellipse ? 48 : 4;
    mesh->clear(true);
    mesh->reserve_mesh(sides + 1, sides);
    mesh->add_vertex(ccl::make_float3(0.f, 0.f, _cardOffset));
    for (int i = 0; i < sides; i++) {
      const float angle = 2.f * float(M_PI) * float(i) / sides;
      const float x = ellipse ? std::cos(angle) : (i == 0 || i == 3 ? 1.f : -1.f);
      const float y = ellipse ? std::sin(angle) : (i < 2 ? 1.f : -1.f);
      mesh->add_vertex(ccl::make_float3(hu * x, hv * y, _cardOffset));
    }
    for (int i = 0; i < sides; i++) {
      mesh->add_triangle(0, 1 + i, 1 + (i + 1) % sides, 0, false);
    }
  }
  ccl::array<ccl::Node *> shaders(1);
  shaders[0] = _cardShader;
  _cardGeometry->set_used_shaders(shaders);
  _cardGeometry->tag_update(scene, true);

  _cardObject->set_visibility(ccl::PATH_RAY_CAMERA);
  _cardObject->set_pass_id(0);
  _cardObject->set_tfm(tfm);
  _cardObject->set_motion(cardMotion);
  _cardObject->tag_update(scene);
}

void HdHouCyclesLight::destroyCard(ccl::Scene *scene)
{
  if (_cardObject) {
    scene->delete_node(_cardObject);
    scene->delete_node(_cardGeometry);
    scene->delete_node(_cardShader);
    _cardObject = nullptr;
    _cardGeometry = nullptr;
    _cardShader = nullptr;
  }
  _cardOffset = 0.f;
}

void HdHouCyclesLight::destroyTube(ccl::Scene *scene)
{
  if (_tubeObject) {
    scene->delete_node(_tubeObject);
    scene->delete_node(_tubeMesh);
    _tubeObject = nullptr;
    _tubeMesh = nullptr;
  }
}

/// Karma's light filters that depend on the direction of the light ray or on the lit point, as nodes of the light's shader: a
/// light shader knows the ray (Incoming, Ray Length) and the point on the light (Position), and so the lit point. Measured
/// against Karma 22 (M03_light_filters); attenuation is `kma_lfilter_attenuation` of $HFS/houdini/vex/include/usd_light.h.
/// `shaping` gets what scales the strength, `color` what tints it.
static void addLightFilters(HdSceneDelegate *delegate, ccl::ShaderGraph *graph, SdfPath const &lightId, float coneDegrees, bool noCone,
                     ccl::ShaderOutput **shaping, ccl::ShaderOutput **color, bool *spatial)
{
  const VtValue filters = delegate->GetLightParamValue(lightId, TfToken("filters"));
  if (!filters.IsHolding<SdfPathVector>()) {
    return;
  }
  auto math = [&](ccl::NodeMathType type, ccl::ShaderOutput *a, ccl::ShaderOutput *b, float constant = 0.f) {
    auto *node = graph->create_node<ccl::MathNode>();
    node->set_math_type(type);
    graph->connect(a, node->input("Value1"));
    if (b) {
      graph->connect(b, node->input("Value2"));
    }
    else {
      node->set_value2(constant);
    }
    return node->output("Value");
  };
  auto smooth = [&](ccl::ShaderOutput *value, float from, float to) {  // 0 below from, 1 above to
    if (to <= from) {
      return math(ccl::NODE_MATH_GREATER_THAN, value, nullptr, from);
    }
    auto *node = graph->create_node<ccl::MapRangeNode>();
    node->set_range_type(ccl::NODE_MAP_RANGE_SMOOTHSTEP);
    graph->connect(value, node->input("Value"));
    node->input("From Min")->set(from);
    node->input("From Max")->set(to);
    node->input("To Min")->set(0.f);
    node->input("To Max")->set(1.f);
    return node->output("Result");
  };
  auto multiplyInto = [&](ccl::ShaderOutput **into, ccl::ShaderOutput *factor) {
    *into = *into ? math(ccl::NODE_MATH_MULTIPLY, *into, factor) : factor;
  };
  auto tintInto = [&](ccl::ShaderOutput *factor) {
    if (*color) {
      auto *product = graph->create_node<ccl::VectorMathNode>();
      product->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
      graph->connect(*color, product->input("Vector1"));
      graph->connect(factor, product->input("Vector2"));
      *color = product->output("Vector");
    }
    else {
      *color = factor;
    }
  };

  // Direction of the ray in the space of the light, and how far ahead of the light it goes (lights emit along -Z)
  ccl::ShaderOutput *dirX = nullptr, *dirY = nullptr, *ahead = nullptr;
  auto direction = [&]() {
    if (!dirX) {
      auto *geometry = graph->create_node<ccl::GeometryNode>();
      auto *toLight = graph->create_node<ccl::VectorTransformNode>();
      // As a normal: the kernel only handles the transform of a light for normals
      toLight->set_transform_type(ccl::NODE_VECTOR_TRANSFORM_TYPE_NORMAL);
      toLight->set_convert_from(ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD);
      toLight->set_convert_to(ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT);
      graph->connect(geometry->output("Incoming"), toLight->input("Vector"));
      auto *split = graph->create_node<ccl::SeparateXYZNode>();
      graph->connect(toLight->output("Vector"), split->input("Vector"));
      dirX = split->output("X");
      dirY = split->output("Y");
      ahead = math(ccl::NODE_MATH_MULTIPLY, split->output("Z"), nullptr, -1.f);
    }
  };
  ccl::ShaderOutput *distance = nullptr;
  auto rayLength = [&]() {
    if (!distance) {
      distance = graph->create_node<ccl::LightPathNode>()->output("Ray Length");
    }
    return distance;
  };

  for (SdfPath const &path : filters.UncheckedGet<SdfPathVector>()) {
    const VtValue resource = delegate->GetMaterialResource(path);
    if (!resource.IsHolding<HdMaterialNetworkMap>()) {
      continue;
    }
    for (auto const &entry : resource.UncheckedGet<HdMaterialNetworkMap>().map) {
      for (HdMaterialNode const &node : entry.second.nodes) {
        auto value = [&](char const *name, auto fallback) {
          const auto it = node.parameters.find(TfToken(name));
          using T = decltype(fallback);
          return it == node.parameters.end() ? fallback : VtValue::Cast<T>(it->second).template GetWithDefault<T>(fallback);
        };
        auto text = [&](char const *name, std::string const &fallback) {
          const auto it = node.parameters.find(TfToken(name));
          if (it == node.parameters.end()) {
            return fallback;
          }
          return it->second.IsHolding<TfToken>() ? it->second.UncheckedGet<TfToken>().GetString() :
                                                   it->second.GetWithDefault<std::string>(fallback);
        };

        if (node.identifier == TfToken("kma_lfilter_barndoor")) {
          // Each door slides linearly in angle across the cone: 0 at its side, 1 across the whole cone. Its soft edge
          // continues inwards from there as a smoothstep, in the same units
          direction();
          const float cone = GfDegreesToRadians(std::min(coneDegrees, 180.f));
          auto across = [&](ccl::ShaderOutput *side, float sign) {  // 0 at the side the door comes from, 1 at the other
            ccl::ShaderOutput *angle = math(ccl::NODE_MATH_ARCTAN2, side, ahead);
            return math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, angle, nullptr, sign * 0.5f / cone), nullptr, 0.5f);
          };
          ccl::ShaderOutput *mask = nullptr;
          for (auto const &door : {std::tuple(dirX, 1.f, "left", "leftedge"), std::tuple(dirX, -1.f, "right", "rightedge"),
                                   std::tuple(dirY, -1.f, "top", "topedge"), std::tuple(dirY, 1.f, "bottom", "bottomedge")})
          {
            const float position = value(std::get<2>(door), 0.f), edge = value(std::get<3>(door), 0.f);
            if (position > 0.f || edge > 0.f) {
              multiplyInto(&mask, smooth(across(std::get<0>(door), std::get<1>(door)), position, position + edge));
            }
          }
          if (mask) {
            if (value("invert", 0) != 0) {
              mask = math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, mask, nullptr, -1.f), nullptr, 1.f);
            }
            multiplyInto(shaping, mask);
            *spatial = true;
          }
        }
        else if (node.identifier == TfToken("kma_lfilter_gobo")) {
          const std::string map = assetPath(node.parameters.count(TfToken("map")) ? node.parameters.at(TfToken("map")) : VtValue());
          if (map.empty()) {
            continue;
          }
          // The map covers the cone if it is under 90 degrees, otherwise a tangent of 0.5 either way (measured; Houdini's help
          // calls it "45 degrees"). u = (u - 0.5 - offset) / scale + 0.5, v upwards
          direction();
          const float reach = !noCone && coneDegrees < 90.f ? std::tan(GfDegreesToRadians(coneDegrees)) : 0.5f;
          auto coordinate = [&](ccl::ShaderOutput *side, float scale, float offset) {
            ccl::ShaderOutput *plane = math(ccl::NODE_MATH_DIVIDE, side, ahead);
            return math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, plane, nullptr, 0.5f / reach / scale), nullptr, 0.5f - offset / scale);
          };
          ccl::ShaderOutput *u = coordinate(dirX, std::max(value("uscale", 1.f), 1e-4f), value("uoffset", 0.f));
          ccl::ShaderOutput *v = coordinate(dirY, std::max(value("vscale", 1.f), 1e-4f), value("voffset", 0.f));
          auto *uv = graph->create_node<ccl::CombineXYZNode>();
          graph->connect(u, uv->input("X"));
          graph->connect(v, uv->input("Y"));
          auto *tex = graph->create_node<ccl::ImageTextureNode>();
          tex->set_filename(ccl::ustring(map));
          const std::string wrap = text("wrap", "decal");
          tex->set_extension(wrap == "repeat" ? ccl::EXTENSION_REPEAT : wrap == "streak" ? ccl::EXTENSION_EXTEND : ccl::EXTENSION_CLIP);
          graph->connect(uv->output("Vector"), tex->input("Vector"));
          ccl::ShaderOutput *result = tex->output("Color");
          const GfVec3f border = value("border", GfVec3f(0.f));
          if (wrap != "repeat" && wrap != "streak" && border != GfVec3f(0.f)) {
            ccl::ShaderOutput *inside = math(ccl::NODE_MATH_MULTIPLY,
                                             math(ccl::NODE_MATH_MULTIPLY, smooth(u, 0.f, 0.f), math(ccl::NODE_MATH_LESS_THAN, u, nullptr, 1.f)),
                                             math(ccl::NODE_MATH_MULTIPLY, smooth(v, 0.f, 0.f), math(ccl::NODE_MATH_LESS_THAN, v, nullptr, 1.f)));
            auto *mix = graph->create_node<ccl::MixNode>();
            mix->set_mix_type(ccl::NODE_MIX_BLEND);
            mix->set_color1(ccl::make_float3(border[0], border[1], border[2]));
            graph->connect(result, mix->input("Color2"));
            graph->connect(inside, mix->input("Fac"));
            result = mix->output("Color");
          }
          if (value("invert", 0) != 0) {
            auto *invert = graph->create_node<ccl::InvertNode>();
            invert->set_fac(1.f);
            graph->connect(result, invert->input("Color"));
            result = invert->output("Color");
          }
          const float effect = value("effect", 1.f);
          if (effect != 1.f) {
            auto *mix = graph->create_node<ccl::MixNode>();
            mix->set_mix_type(ccl::NODE_MIX_BLEND);
            mix->set_fac(effect);
            mix->set_color1(ccl::one_float3());
            graph->connect(result, mix->input("Color2"));
            result = mix->output("Color");
          }
          tintInto(result);
          multiplyInto(shaping, smooth(ahead, 0.f, 0.f));  // nothing behind the light
          *spatial = true;
        }
        else if (node.identifier == TfToken("kma_lfilter_blocker")) {
          // By the lit point, in world space around the origin: Karma 22 ignores the transform of the filter prim. Inside
          // the light is (1 - intensity) * tint * 2^exposure, with a smoothstep from -falloff to +falloff around the surface
          auto *geometry = graph->create_node<ccl::GeometryNode>();
          auto *scaled = graph->create_node<ccl::VectorMathNode>();
          scaled->set_math_type(ccl::NODE_VECTOR_MATH_SCALE);
          graph->connect(geometry->output("Incoming"), scaled->input("Vector1"));
          graph->connect(rayLength(), scaled->input("Scale"));
          auto *lit = graph->create_node<ccl::VectorMathNode>();
          lit->set_math_type(ccl::NODE_VECTOR_MATH_ADD);
          graph->connect(geometry->output("Position"), lit->input("Vector1"));
          graph->connect(scaled->output("Vector"), lit->input("Vector2"));
          ccl::ShaderOutput *point = lit->output("Vector");

          auto vectorMath = [&](ccl::NodeVectorMathType type, ccl::ShaderOutput *a, ccl::float3 b) {
            auto *m = graph->create_node<ccl::VectorMathNode>();
            m->set_math_type(type);
            graph->connect(a, m->input("Vector1"));
            m->set_vector2(b);
            return m;
          };
          const std::string shape = text("shape", "sphere");
          ccl::ShaderOutput *surface;  // signed distance to the shape
          if (shape == "box") {
            const float round = std::max(value("roundedcorner", 0.1f), 0.f);
            const ccl::float3 half = ccl::make_float3(value("width", 1.f), value("height", 1.f), value("depth", 1.f)) * 0.5f;
            auto *absolute = vectorMath(ccl::NODE_VECTOR_MATH_ABSOLUTE, point, ccl::zero_float3());
            ccl::ShaderOutput *q = vectorMath(ccl::NODE_VECTOR_MATH_SUBTRACT, absolute->output("Vector"), half - ccl::make_float3(round))->output("Vector");
            ccl::ShaderOutput *outside = vectorMath(ccl::NODE_VECTOR_MATH_LENGTH, vectorMath(ccl::NODE_VECTOR_MATH_MAXIMUM, q, ccl::zero_float3())->output("Vector"), ccl::zero_float3())->output("Value");
            auto *parts = graph->create_node<ccl::SeparateXYZNode>();
            graph->connect(q, parts->input("Vector"));
            ccl::ShaderOutput *largest = math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_MAXIMUM, parts->output("X"), parts->output("Y")), parts->output("Z"));
            surface = math(ccl::NODE_MATH_SUBTRACT, math(ccl::NODE_MATH_ADD, outside, math(ccl::NODE_MATH_MINIMUM, largest, nullptr, 0.f)), nullptr, round);
          }
          else if (shape == "capsule") {
            // Along Y, `height` between the centres of its two caps
            auto *parts = graph->create_node<ccl::SeparateXYZNode>();
            graph->connect(point, parts->input("Vector"));
            const float half = value("height", 1.f) * 0.5f;
            auto *clamp = graph->create_node<ccl::ClampNode>();
            clamp->set_clamp_type(ccl::NODE_CLAMP_MINMAX);
            clamp->set_min(-half);
            clamp->set_max(half);
            graph->connect(parts->output("Y"), clamp->input("Value"));
            auto *axis = graph->create_node<ccl::CombineXYZNode>();
            graph->connect(clamp->output("Result"), axis->input("Y"));
            auto *fromAxis = graph->create_node<ccl::VectorMathNode>();
            fromAxis->set_math_type(ccl::NODE_VECTOR_MATH_DISTANCE);
            graph->connect(point, fromAxis->input("Vector1"));
            graph->connect(axis->output("Vector"), fromAxis->input("Vector2"));
            surface = math(ccl::NODE_MATH_SUBTRACT, fromAxis->output("Value"), nullptr, value("radius", 0.5f));
          }
          else {
            surface = math(ccl::NODE_MATH_SUBTRACT, vectorMath(ccl::NODE_VECTOR_MATH_LENGTH, point, ccl::zero_float3())->output("Value"), nullptr, value("radius", 0.5f));
          }
          const float falloff = std::max(value("falloff", 0.f), 0.f);
          // 1 outside, 0 inside
          ccl::ShaderOutput *outsideShape = smooth(surface, -falloff, falloff);
          if (value("invert", 0) == 0) {
            // keep
          }
          else {
            outsideShape = math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, outsideShape, nullptr, -1.f), nullptr, 1.f);
          }
          const GfVec3f tint = value("tint", GfVec3f(1.f)) * (1.f - value("intensity", 1.f)) * std::exp2(value("exposure", 0.f));
          auto *mix = graph->create_node<ccl::MixNode>();
          mix->set_mix_type(ccl::NODE_MIX_BLEND);
          mix->set_color1(ccl::make_float3(tint[0], tint[1], tint[2]));
          mix->set_color2(ccl::one_float3());
          graph->connect(outsideShape, mix->input("Fac"));
          tintInto(mix->output("Color"));
          *spatial = true;
        }
        else if (node.identifier == TfToken("kma_lfilter_attenuation")) {
          // kma_lfilter_attenuation of usd_light.h: "scale" undoes the inverse square law the light already has
          const std::string style = text("style", "");
          ccl::ShaderOutput *dist = rayLength();
          ccl::ShaderOutput *scale = math(ccl::NODE_MATH_MULTIPLY, dist, dist);
          ccl::ShaderOutput *factor = nullptr;
          if (style == "half") {
            // scale * atten / (dist + atten)
            const float atten = std::max(value("atten", 1e6f), 1e-6f);
            factor = math(ccl::NODE_MATH_DIVIDE, scale, math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, dist, nullptr, 1.f / atten), nullptr, 1.f));
          }
          else if (style == "quadratic") {
            ccl::ShaderOutput *polynomial = math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, dist, math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, dist, nullptr, value("poly2", 1.f)), nullptr, value("poly1", 0.f))), nullptr, value("poly0", 0.f));
            factor = math(ccl::NODE_MATH_DIVIDE, scale, polynomial);
          }
          else if (style == "decay") {
            const float near = value("near", 0.f), far = value("far", 1e6f);
            ccl::ShaderOutput *in = smooth(dist, near, near + value("nearfalloff", 0.1f));
            ccl::ShaderOutput *out = smooth(dist, far - value("farfalloff", 0.1f), far);
            factor = math(ccl::NODE_MATH_MULTIPLY, in, math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, out, nullptr, -1.f), nullptr, 1.f));
          }
          else if (style == "none") {
            factor = scale;
          }
          else if (style == "ramp") {
            // The ramp as a table (read as linear, whatever the basis of its keys), between rampnear and rampfar
            const float rampNear = value("rampnear", 1.f), rampFar = value("rampfar", 1e6f);
            const VtFloatArray keys = value("ramp_the_key_positions", VtFloatArray());
            const VtVec3fArray colors = value("ramp_the_key_values", VtVec3fArray());
            if (rampNear < rampFar && keys.size() == colors.size() && !keys.empty()) {
              ccl::array<ccl::float3> table(256);
              ccl::array<float> alpha(256);
              for (int i = 0; i < 256; i++) {
                const float x = float(i) / 255.f;
                size_t next = 0;
                while (next < keys.size() && keys[next] < x) {
                  next++;
                }
                GfVec3f c = colors[std::min(next, keys.size() - 1)];
                if (next > 0 && next < keys.size() && keys[next] > keys[next - 1]) {
                  c = GfLerp((x - keys[next - 1]) / (keys[next] - keys[next - 1]), colors[next - 1], colors[next]);
                }
                table[i] = ccl::make_float3(c[0], c[1], c[2]);
                alpha[i] = 1.f;
              }
              auto *ramp = graph->create_node<ccl::RGBRampNode>();
              ramp->set_ramp(table);
              ramp->set_ramp_alpha(alpha);
              ramp->set_interpolate(true);
              auto *clamp = graph->create_node<ccl::ClampNode>();
              clamp->set_clamp_type(ccl::NODE_CLAMP_MINMAX);
              clamp->set_min(0.f);
              clamp->set_max(1.f);
              graph->connect(math(ccl::NODE_MATH_DIVIDE, math(ccl::NODE_MATH_SUBTRACT, dist, nullptr, rampNear), nullptr, rampFar - rampNear), clamp->input("Value"));
              graph->connect(clamp->output("Result"), ramp->input("Fac"));
              tintInto(ramp->output("Color"));
              factor = scale;
            }
          }
          if (factor) {
            multiplyInto(shaping, factor);
            *spatial = true;
          }
        }
      }
    }
  }
}

void HdHouCyclesLight::populateShader(HdSceneDelegate *delegate, ccl::Scene *scene, bool tube)
{
  const SdfPath &id = GetId();
  const bool dome = _type == HdPrimTypeTokens->domeLight;
  auto graph = std::make_unique<ccl::ShaderGraph>();

  ccl::ShaderNode *emitter;
  if (dome) {
    auto *background = graph->create_node<ccl::BackgroundNode>();
    background->set_color(_light->get_strength());  // only the shader is used for world lights
    graph->connect(background->output("Background"), graph->output()->input("Surface"));
    emitter = background;
  }
  else {
    auto *emission = graph->create_node<ccl::EmissionNode>();
    // A Cycles light scales its shader by its strength; on a tube the shader is all there is
    emission->set_color(ccl::make_float3(tube ? _tubeRadiance[0] : 1.f,
                                         tube ? _tubeRadiance[1] : 1.f,
                                         tube ? _tubeRadiance[2] : 1.f));
    emission->set_strength(1.f);
    graph->connect(emission->output("Emission"), graph->output()->input("Surface"));
    emitter = emission;
  }

  // The colour feeding the emitter; textures and temperature multiply into it
  ccl::ShaderOutput *tint = nullptr;
  if (lightParam<bool>(delegate, id, HdLightTokens->enableColorTemperature, false)) {
    auto *blackbody = graph->create_node<ccl::BlackbodyNode>();
    blackbody->set_temperature(lightParam<float>(delegate, id, HdLightTokens->colorTemperature, 6500.f));
    tint = blackbody->output("Color");
  }

  auto math = [&](ccl::NodeMathType type, ccl::ShaderOutput *a, ccl::ShaderOutput *b, float constant = 0.f) {
    auto *node = graph->create_node<ccl::MathNode>();
    node->set_math_type(type);
    graph->connect(a, node->input("Value1"));
    if (b) {
      graph->connect(b, node->input("Value2"));
    }
    else {
      node->set_value2(constant);
    }
    return node->output("Value");
  };

  // What scales the emission over directions: the IES profile and the focus
  ccl::ShaderOutput *shaping = nullptr;
  bool spatial = false;
  const std::string ies = assetPath(delegate->GetLightParamValue(id, HdLightTokens->shapingIesFile));
  if (!ies.empty() && !dome) {
    auto *node = graph->create_node<ccl::IESLightNode>();
    node->set_filename(ccl::ustring(ies));

    // applyAngleScale() of UsdLux: rebuild the direction from the rescaled angle to the axis
    const float angleScale = lightParam<float>(delegate, id, HdLightTokens->shapingIesAngleScale, 0.f);
    if (angleScale != 0.f) {
      // The emission direction in light space, what the IES node reads when left unconnected
      auto *incoming = graph->create_node<ccl::GeometryNode>();
      auto *toLight = graph->create_node<ccl::VectorTransformNode>();
      toLight->set_transform_type(ccl::NODE_VECTOR_TRANSFORM_TYPE_NORMAL);
      toLight->set_convert_from(ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD);
      toLight->set_convert_to(ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT);
      graph->connect(incoming->output("Incoming"), toLight->input("Vector"));
      auto *split = graph->create_node<ccl::SeparateXYZNode>();
      graph->connect(toLight->output("Vector"), split->input("Vector"));
      // Cycles' IES node reads the angle to -Z
      ccl::ShaderOutput *theta = math(ccl::NODE_MATH_ARCCOSINE,
                                      math(ccl::NODE_MATH_MULTIPLY, split->output("Z"), nullptr, -1.f),
                                      nullptr);
      if (angleScale < 0.f) {
        theta = math(ccl::NODE_MATH_SUBTRACT, theta, nullptr, float(M_PI));
      }
      theta = math(ccl::NODE_MATH_DIVIDE, theta, nullptr, std::fabs(angleScale));
      auto *clamp = graph->create_node<ccl::ClampNode>();
      clamp->set_clamp_type(ccl::NODE_CLAMP_MINMAX);
      clamp->set_min(0.f);
      clamp->set_max(float(M_PI));
      graph->connect(theta, clamp->input("Value"));
      theta = clamp->output("Result");

      auto *flat = graph->create_node<ccl::CombineXYZNode>();
      graph->connect(split->output("X"), flat->input("X"));
      graph->connect(split->output("Y"), flat->input("Y"));
      auto *around = graph->create_node<ccl::VectorMathNode>();
      around->set_math_type(ccl::NODE_VECTOR_MATH_NORMALIZE);
      graph->connect(flat->output("Vector"), around->input("Vector1"));
      auto *unit = graph->create_node<ccl::SeparateXYZNode>();
      graph->connect(around->output("Vector"), unit->input("Vector"));
      ccl::ShaderOutput *sine = math(ccl::NODE_MATH_SINE, theta, nullptr);
      auto *direction = graph->create_node<ccl::CombineXYZNode>();
      graph->connect(math(ccl::NODE_MATH_MULTIPLY, unit->output("X"), sine), direction->input("X"));
      graph->connect(math(ccl::NODE_MATH_MULTIPLY, unit->output("Y"), sine), direction->input("Y"));
      graph->connect(math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_COSINE, theta, nullptr), nullptr, -1.f),
                     direction->input("Z"));
      graph->connect(direction->output("Vector"), node->input("Vector"));
    }
    shaping = node->output("Fac");
    spatial = true;
  }

  ccl::ShaderOutput *focusColor = nullptr;
  // Area lights: focusFactor = |emission direction . light normal| ^ focus and the cone. Cycles'
  // spread would concentrate the light's power and has no hard edge, so both are in the shader
  const float focus = lightParam<float>(delegate, id, HdLightTokens->shapingFocus, 0.f);
  const VtValue coneValue = delegate->GetLightParamValue(id, HdLightTokens->shapingConeAngle);
  const float cone = GfDegreesToRadians(VtValue::Cast<float>(coneValue).GetWithDefault(90.f));
  const bool hasCone = !coneValue.IsEmpty() && cone < float(M_PI_2);
  const float spread = GfClamp(cyclesLightParam<float>(delegate, id, "spread", "spread", 1.f), 0.f, 1.f);
  if ((focus > 0.f || hasCone || spread < 1.f) &&
      (_type == HdPrimTypeTokens->rectLight || _type == HdPrimTypeTokens->diskLight))
  {
    auto *geometry = graph->create_node<ccl::GeometryNode>();
    auto *dot = graph->create_node<ccl::VectorMathNode>();
    dot->set_math_type(ccl::NODE_VECTOR_MATH_DOT_PRODUCT);
    graph->connect(geometry->output("Incoming"), dot->input("Vector1"));
    graph->connect(geometry->output("Normal"), dot->input("Vector2"));
    ccl::ShaderOutput *cosine = math(ccl::NODE_MATH_ABSOLUTE, dot->output("Value"), nullptr);
    if (focus > 0.f) {
      // usd_light.h: Ce *= lerp(focusTint, 1, focusAmount). Black, the default, is a plain scale
      ccl::ShaderOutput *factor = math(ccl::NODE_MATH_POWER, cosine, nullptr, focus);
      const GfVec3f focusTint = lightParam<GfVec3f>(delegate, id, TfToken("shaping:focusTint"), GfVec3f(0.f));
      if (focusTint == GfVec3f(0.f)) {
        shaping = shaping ? math(ccl::NODE_MATH_MULTIPLY, shaping, factor) : factor;
      }
      else {
        auto *mix = graph->create_node<ccl::MixNode>();
        mix->set_mix_type(ccl::NODE_MIX_BLEND);
        mix->set_color1(ccl::make_float3(focusTint[0], focusTint[1], focusTint[2]));
        mix->set_color2(ccl::one_float3());
        graph->connect(factor, mix->input("Fac"));
        focusColor = mix->output("Color");
      }
    }
    if (spread < 1.f) {
      const float sigma = spreadSigma(spread);
      ccl::ShaderOutput *angle = math(ccl::NODE_MATH_ARCCOSINE, cosine, nullptr);
      ccl::ShaderOutput *square = math(ccl::NODE_MATH_MULTIPLY, angle, angle);
      ccl::ShaderOutput *falloff = math(ccl::NODE_MATH_MULTIPLY, square, nullptr, -0.5f / (sigma * sigma));
      ccl::ShaderOutput *lobe = math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_EXPONENT, falloff, nullptr), nullptr,
                                     0.85f * lobeNormalization(sigma));  // Karma loses about 15 % of the power with a narrow lobe
      shaping = shaping ? math(ccl::NODE_MATH_MULTIPLY, shaping, lobe) : lobe;
    }
    if (hasCone) {
      const float softness = GfClamp(lightParam<float>(delegate, id, HdLightTokens->shapingConeSoftness, 0.f), 0.f, 1.f);
      ccl::ShaderOutput *angle = math(ccl::NODE_MATH_ARCCOSINE, cosine, nullptr);
      ccl::ShaderOutput *factor;
      if (softness > 0.f) {
        auto *fade = graph->create_node<ccl::MapRangeNode>();
        fade->set_range_type(ccl::NODE_MAP_RANGE_SMOOTHSTEP);
        graph->connect(angle, fade->input("Value"));
        fade->input("From Min")->set(cone * (1.f - softness));
        fade->input("From Max")->set(cone);
        fade->input("To Min")->set(1.f);
        fade->input("To Max")->set(0.f);
        factor = fade->output("Result");
      }
      else {
        factor = math(ccl::NODE_MATH_LESS_THAN, angle, nullptr, cone);
      }
      shaping = shaping ? math(ccl::NODE_MATH_MULTIPLY, shaping, factor) : factor;
    }
    spatial = true;
  }
  // Sphere lights have no fixed normal: the focus goes by the axis of the light (usd_light.h: abs(dot(light_zaxis, LL)))
  if (focus > 0.f && _type == HdPrimTypeTokens->sphereLight) {
    auto *geometry = graph->create_node<ccl::GeometryNode>();
    auto *toLight = graph->create_node<ccl::VectorTransformNode>();
    toLight->set_transform_type(ccl::NODE_VECTOR_TRANSFORM_TYPE_NORMAL);
    toLight->set_convert_from(ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD);
    toLight->set_convert_to(ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT);
    graph->connect(geometry->output("Incoming"), toLight->input("Vector"));
    auto *split = graph->create_node<ccl::SeparateXYZNode>();
    graph->connect(toLight->output("Vector"), split->input("Vector"));
    ccl::ShaderOutput *factor = math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_ABSOLUTE, split->output("Z"), nullptr), nullptr, focus);
    const GfVec3f focusTint = lightParam<GfVec3f>(delegate, id, TfToken("shaping:focusTint"), GfVec3f(0.f));
    if (focusTint == GfVec3f(0.f)) {
      shaping = shaping ? math(ccl::NODE_MATH_MULTIPLY, shaping, factor) : factor;
    }
    else {
      auto *mix = graph->create_node<ccl::MixNode>();
      mix->set_mix_type(ccl::NODE_MIX_BLEND);
      mix->set_color1(ccl::make_float3(focusTint[0], focusTint[1], focusTint[2]));
      mix->set_color2(ccl::one_float3());
      graph->connect(factor, mix->input("Fac"));
      focusColor = mix->output("Color");
    }
    spatial = true;
  }

  ccl::ShaderOutput *filterColor = focusColor;
  if (!dome) {
    addLightFilters(delegate, graph.get(), id, GfRadiansToDegrees(cone), coneValue.IsEmpty(), &shaping, &filterColor, &spatial);
  }
  if (shaping) {
    graph->connect(shaping, emitter->input("Strength"));
  }

  // Only dome and rect lights have a texture in UsdLux (Karma ignores one on anything else)
  const std::string texture = assetPath(delegate->GetLightParamValue(id, HdLightTokens->textureFile));
  ccl::ShaderOutput *image = nullptr;
  if (!texture.empty() && (dome || _type == HdPrimTypeTokens->rectLight)) {
    if (dome) {
      // UsdLux maps the lat-long image with +Y as the pole, its centre facing +Z and the
      // u coordinate growing towards -X (measured against Karma). Cycles' environment texture
      // has +Z as the pole and the centre facing +X, so permute the axes (x, y, z) -> (z, x, y)
      // and undo the dome's own rotation first.
      ccl::Transform rotation = _light->get_tfm();
      ccl::transform_set_column(&rotation, 3, ccl::zero_float3());  // direction only
      ccl::Transform axes;
      axes.x = ccl::make_float4(0.f, 0.f, 1.f, 0.f);
      axes.y = ccl::make_float4(1.f, 0.f, 0.f, 0.f);
      axes.z = ccl::make_float4(0.f, 1.f, 0.f, 0.f);
      auto *coords = graph->create_node<ccl::TextureCoordinateNode>();
      coords->set_ob_tfm(rotation * ccl::transform_inverse(axes));  // the node applies the inverse
      coords->set_use_transform(true);
      auto *env = graph->create_node<ccl::EnvironmentTextureNode>();
      env->set_filename(ccl::ustring(texture));
      graph->connect(coords->output("Object"), env->input("Vector"));
      image = env->output("Color");
      spatial = true;
    }
    else {
      auto *coords = graph->create_node<ccl::GeometryNode>();
      auto *tex = graph->create_node<ccl::ImageTextureNode>();
      tex->set_filename(ccl::ustring(texture));
      // Karma's "Flip Rectangle Light Texture" (default "Flip X": seen from the lit side the image is
      // mirrored in U compared to the parametric coordinate)
      const VtValue flipValue = cyclesLightValue(delegate, id, "rect_texture_flip", "recttextureflip");
      const std::string flipMode = flipValue.IsEmpty() ? "Flip X" : stringValue(flipValue);
      const bool flipX = flipMode == "Flip X" || flipMode == "Flip XY";
      const bool flipY = flipMode == "Flip Y" || flipMode == "Flip XY";
      auto *flip = graph->create_node<ccl::MappingNode>();
      flip->set_mapping_type(ccl::NODE_MAPPING_TYPE_POINT);
      flip->input("Scale")->set(ccl::make_float3(flipX ? -1.f : 1.f, flipY ? -1.f : 1.f, 1.f));
      flip->input("Location")->set(ccl::make_float3(flipX ? 1.f : 0.f, flipY ? 1.f : 0.f, 0.f));
      graph->connect(coords->output("Parametric"), flip->input("Vector"));
      graph->connect(flip->output("Vector"), tex->input("Vector"));
      image = tex->output("Color");
    }
  }

  ccl::ShaderOutput *skyHorizon = nullptr;  // 1 above the horizon, 0 below: the sky fades into the ground colour
  ccl::float3 skyGround = ccl::zero_float3();
  if (_sky) {
    // Karma's physical sky: the sun's position (degrees above the horizon and around the up axis,
    // azimuth 0 towards -Z) plus turbidity and ground albedo. Cycles' sky texture takes Z as up
    const LightNodeParams node = readLightNodeParams(delegate, id);
    const float altitude = GfDegreesToRadians(nodeParam<float>(node, "solar_altitude", 45.f));
    const float azimuth = GfDegreesToRadians(nodeParam<float>(node, "solar_azimuth", 0.f));
    const GfVec3f albedo = nodeParam<GfVec3f>(node, "ground_albedo", GfVec3f(0.5f));
    auto *sky = graph->create_node<ccl::SkyTextureNode>();
    sky->set_sky_type(ccl::NODE_SKY_HOSEK);
    sky->set_sun_disc(false);
    sky->set_turbidity(nodeParam<float>(node, "turbidity", 3.f));
    sky->set_ground_albedo((albedo[0] + albedo[1] + albedo[2]) / 3.f);
    // sun direction in the sky texture's space (X right, Y -Z of the stage, Z up)
    sky->set_sun_direction(ccl::make_float3(std::sin(azimuth) * std::cos(altitude), std::cos(azimuth) * std::cos(altitude), std::sin(altitude)));
    // directions in the dome's own frame, turned to Z up: (x, y, z) -> (x, -z, y)
    ccl::Transform rotation = _light->get_tfm();
    ccl::transform_set_column(&rotation, 3, ccl::zero_float3());
    ccl::Transform up;
    up.x = ccl::make_float4(1.f, 0.f, 0.f, 0.f);
    up.y = ccl::make_float4(0.f, 0.f, -1.f, 0.f);
    up.z = ccl::make_float4(0.f, 1.f, 0.f, 0.f);
    auto *coords = graph->create_node<ccl::TextureCoordinateNode>();
    coords->set_ob_tfm(ccl::transform_inverse(up) * rotation);
    coords->set_use_transform(true);
    graph->connect(coords->output("Object"), sky->input("Vector"));
    image = sky->output("Color");
    spatial = true;

    // Below the horizon Karma shows `ground_color`, unscaled by intensity and exposure. The sky stays
    // full above the horizon and fades into it below; horizon_blur is the width of the fade (about
    // 1.1 degrees per unit, measured by looking at the horizon, and a bigger blur lights more)
    const GfVec3f ground = nodeParam<GfVec3f>(node, "ground_color", GfVec3f(0.f));
    skyGround = ccl::make_float3(ground[0], ground[1], ground[2]);
    const float blur = nodeParam<float>(node, "horizon_blur", 0.5f);
    auto *toSky = graph->create_node<ccl::VectorMathNode>();
    toSky->set_math_type(ccl::NODE_VECTOR_MATH_NORMALIZE);
    graph->connect(coords->output("Object"), toSky->input("Vector1"));
    auto *parts = graph->create_node<ccl::SeparateXYZNode>();
    graph->connect(toSky->output("Vector"), parts->input("Vector"));
    if (blur > 0.f) {
      const float width = std::sin(GfDegreesToRadians(1.1f * blur));
      auto *fade = graph->create_node<ccl::MapRangeNode>();
      fade->set_range_type(ccl::NODE_MAP_RANGE_SMOOTHSTEP);
      graph->connect(parts->output("Z"), fade->input("Value"));
      fade->input("From Min")->set(-width);
      fade->input("From Max")->set(0.f);
      fade->input("To Min")->set(0.f);
      fade->input("To Max")->set(1.f);
      skyHorizon = fade->output("Result");
    }
    else {
      skyHorizon = math(ccl::NODE_MATH_GREATER_THAN, parts->output("Z"), nullptr, 0.f);
    }
  }

  auto multiply = [&](ccl::ShaderOutput *a, ccl::ShaderOutput *b) {
    auto *math = graph->create_node<ccl::VectorMathNode>();
    math->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
    graph->connect(a, math->input("Vector1"));
    graph->connect(b, math->input("Vector2"));
    return math->output("Vector");
  };
  ccl::ShaderOutput *color = image && tint ? multiply(image, tint) : image ? image : tint;
  if (color && (dome || tube)) {
    // The strength is baked in the shader's colour, so scale the colour source by it
    auto *scale = graph->create_node<ccl::VectorMathNode>();
    scale->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
    scale->set_vector2(dome ? _light->get_strength() :
                              ccl::make_float3(_tubeRadiance[0], _tubeRadiance[1], _tubeRadiance[2]));
    graph->connect(color, scale->input("Vector1"));
    color = scale->output("Vector");
    if (skyHorizon) {
      auto *mix = graph->create_node<ccl::MixNode>();
      mix->set_mix_type(ccl::NODE_MIX_BLEND);
      mix->set_color1(skyGround);
      graph->connect(color, mix->input("Color2"));
      graph->connect(skyHorizon, mix->input("Fac"));
      color = mix->output("Color");
    }
  }
  if (filterColor) {
    if (color) {
      auto *product = graph->create_node<ccl::VectorMathNode>();
      product->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
      graph->connect(color, product->input("Vector1"));
      graph->connect(filterColor, product->input("Vector2"));
      color = product->output("Vector");
    }
    else {
      color = filterColor;
    }
  }
  if (color) {
    graph->connect(color, emitter->input("Color"));
  }

  ccl::Shader *shader = _light->get_shader();
  // The tube of a cylinder light is emissive geometry: sampled as a light however dim it is (Cycles' automatic choice leaves
  // emission under 0.5 to the rays that hit it)
  shader->set_emission_sampling_method(tube ? ccl::EMISSION_SAMPLING_FRONT_BACK : ccl::EMISSION_SAMPLING_AUTO);
  shader->set_graph(std::move(graph));
  shader->tag_update(scene);
  shader->has_surface_spatial_varying = spatial;
}

void HdHouCyclesLight::Finalize(HdRenderParam *renderParam)
{
  if (!_light) {
    return;
  }
  const SceneLock lock(renderParam);
  static_cast<HdHouCyclesSession *>(renderParam)->removeLinkedLight(this);
  static_cast<HdHouCyclesSession *>(renderParam)->setNishitaSun(_light, false);
  // The light owns its shader; the world must not keep pointing at it
  ccl::Shader *shader = _light->get_shader();
  if (lock.scene->background->get_shader() == shader) {
    lock.scene->background->set_shader(lock.scene->default_background);
  }
  destroyTube(lock.scene);
  destroyCard(lock.scene);
  for (ccl::Light *twin : _specularTwins) {
    lock.scene->delete_node(twin);
  }
  _specularTwins.clear();
  for (ccl::Light *copy : _instanceLights) {
    lock.scene->delete_node(copy);
  }
  _instanceLights.clear();
  for (ccl::Object *tube : _instanceTubes) {
    lock.scene->delete_node(tube);
  }
  _instanceTubes.clear();
  if (_backLight) {
    lock.scene->delete_node(_backLight);
    _backLight = nullptr;
  }
  if (_backShadowLight) {
    lock.scene->delete_node(_backShadowLight);
    _backShadowLight = nullptr;
  }
  if (_shadowLight) {
    lock.scene->delete_node(_shadowLight);
    _shadowLight = nullptr;
  }
  lock.scene->delete_node(_light);
  lock.scene->delete_node(shader);
  _light = nullptr;
}

PXR_NAMESPACE_CLOSE_SCOPE
