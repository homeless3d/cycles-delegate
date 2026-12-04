#include "delegate/aov.h"

#include <pxr/base/tf/stringUtils.h>
#include <pxr/base/vt/value.h>
#include <pxr/imaging/hd/tokens.h>

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <cstdlib>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

using Part = AovSpec::Part;

std::string setting(HdRenderPassAovBinding const &binding, char const *key)
{
  const auto it = binding.aovSettings.find(TfToken(key));
  if (it == binding.aovSettings.end()) {
    return std::string();
  }
  if (it->second.IsHolding<std::string>()) {
    return it->second.UncheckedGet<std::string>();
  }
  if (it->second.IsHolding<TfToken>()) {
    return it->second.UncheckedGet<TfToken>().GetString();
  }
  return std::string();
}

AovSpec unsupported(std::string const &note)
{
  AovSpec spec;
  spec.note = note;
  return spec;
}

AovSpec single(ccl::PassType type, AovSpec::Post post = AovSpec::Post::None, bool albedo = false)
{
  AovSpec spec;
  spec.supported = true;
  spec.parts.push_back({type, albedo});
  spec.post = post;
  return spec;
}

/// The emission of geometry: the emission pass of the light group every object without one is given (kGeometryEmissionGroup)
AovSpec geometryEmission()
{
  AovSpec spec;
  spec.supported = true;
  spec.parts.push_back({ccl::PASS_EMISSION, false, "hc_emission_geometry", kGeometryEmissionGroup});
  return spec;
}

/// An AOV the materials write (AOV Output node): one pass of `type`, named after the node kind.
AovSpec shaderAov(AovSpec::ShaderKind kind, bool color, std::string const &primvar = std::string())
{
  AovSpec spec;
  spec.supported = true;
  spec.shaderKind = kind;
  spec.primvar = primvar;
  spec.primvarColor = color;
  Part part;
  part.type = color ? ccl::PASS_AOV_COLOR : ccl::PASS_AOV_VALUE;
  part.name = AovSpec::shaderPassName(kind, primvar);
  spec.parts.push_back(part);
  return spec;
}

/// Computed from the camera and the position / depth / normal passes; `parts` are those inputs.
AovSpec derived(AovSpec::Derived what, std::vector<ccl::PassType> const &inputs, bool geometricNormal = false)
{
  AovSpec spec;
  spec.supported = true;
  spec.post = AovSpec::Post::Derived;
  spec.derived = what;
  for (ccl::PassType type : inputs) {
    spec.parts.push_back({type, false, std::string()});
  }
  if (geometricNormal) {
    // Cycles has no geometric normal pass: the materials write it
    spec.shaderKind = AovSpec::ShaderKind::TrueNormal;
    Part part;
    part.type = ccl::PASS_AOV_COLOR;
    part.name = AovSpec::shaderPassName(AovSpec::ShaderKind::TrueNormal, std::string());
    spec.parts.push_back(part);
  }
  return spec;
}

/// How many bounces after the first surface a light path expression covers.
enum class Depth { Direct, Indirect, All };

/// Karma's raw sources (`ray:hitP`, ...), the names husk's Karma Standard AOVs use.
AovSpec fromRaw(std::string const &source, std::string const &dataType)
{
  if (source == "ray:hitP") {
    return single(ccl::PASS_POSITION, AovSpec::Post::Position);
  }
  if (source == "ray:hitPz") {
    return single(ccl::PASS_DEPTH, AovSpec::Post::Depth);
  }
  if (source == "ray:hitN") {
    return single(ccl::PASS_NORMAL);
  }
  if (source == "ray:hituv") {
    return single(ccl::PASS_UV, AovSpec::Post::Uv);
  }
  if (source == "ray:hdprim") {
    return single(ccl::PASS_OBJECT_ID, AovSpec::Post::Id);  // Hydra's index of the prim
  }
  // Karma's primid and element are the face inside the prim (measured: 0..3 on a four-face mesh, 0 on every
  // single-face prim); on curves and points the curve / point, that Cycles does not number
  if (source == "ray:primid" || source == "ray:element") {
    return shaderAov(AovSpec::ShaderKind::ElementId, false);
  }
  if (source == "ray:velocity") {
    // Karma: the move of the point under the pixel over the shutter interval, in world units (0.5 for a quad moving 1 unit
    // per frame with a shutter that reaches half a frame ahead), 0 where motion blur is off. From the object's transform
    // samples and the samples of its points (meshes, curves and points)
    AovSpec spec = shaderAov(AovSpec::ShaderKind::Velocity, true);
    spec.post = AovSpec::Post::Position;  // stage units
    return spec;
  }
  if (source == "ray:hdinst") {
    return shaderAov(AovSpec::ShaderKind::InstanceId, false);
  }
  if (source == "ray:hitNg") {
    return shaderAov(AovSpec::ShaderKind::TrueNormal, true);
  }
  using D = AovSpec::Derived;
  if (source == "ray:hitP_camera") {
    return derived(D::PCamera, {ccl::PASS_POSITION, ccl::PASS_DEPTH});
  }
  if (source == "ray:hitN_camera") {
    return derived(D::NCamera, {ccl::PASS_NORMAL, ccl::PASS_DEPTH});
  }
  if (source == "ray:hitNg_camera") {
    return derived(D::NgCamera, {ccl::PASS_DEPTH}, true);
  }
  if (source == "ray:hitdist") {
    return derived(D::HitDistance, {ccl::PASS_POSITION, ccl::PASS_DEPTH});
  }
  if (source == "ray:origin") {
    return derived(D::RayOrigin, {ccl::PASS_POSITION, ccl::PASS_DEPTH});
  }
  if (source == "ray:direction") {
    return derived(D::RayDirection, {ccl::PASS_POSITION, ccl::PASS_DEPTH});
  }
  if (source == "ray:hitN_facingratio") {
    return derived(D::FacingN, {ccl::PASS_POSITION, ccl::PASS_DEPTH, ccl::PASS_NORMAL});
  }
  if (source == "ray:hitNg_facingratio") {
    return derived(D::FacingNg, {ccl::PASS_POSITION, ccl::PASS_DEPTH}, true);
  }
  if (source == "ray:motionvector") {
    AovSpec spec = single(ccl::PASS_MOTION, AovSpec::Post::Motion);
    spec.sourceChannels = 4;
    return spec;
  }
  if (source == "AO") {
    return single(ccl::PASS_AO);
  }
  if (source == "export_basecolor") {
    AovSpec spec = single(ccl::PASS_DIFFUSE_COLOR);
    spec.note = "approximated by Cycles' diffuse colour";
    return spec;
  }
  if (source.compare(0, 4, "ray:") == 0 || source.compare(0, 4, "stat") == 0 || source.empty()) {
    return unsupported("raw source '" + source + "' has no Cycles equivalent");
  }
  // Any other name is a value the materials export (Karma AOV 2.0 nodes become `aov:<name>` inputs of the shader, e.g.
  // the pyro shader's aov_fire / aov_scatter): written by the AOV Output nodes the material translation makes for them,
  // 0 where no material writes it, as in Karma
  AovSpec spec = shaderAov(AovSpec::ShaderKind::Material,
                           !(dataType == "float" || dataType == "int" || dataType == "half" || dataType.empty()), source);
  return spec;
}

/// Light path expressions in the forms Karma's standard AOVs and Houdini's per-light AOVs use:
/// `C<scatter>[.*|.+]<terminal>` with the terminal `L`, `O`, `[LO]` or `A`, a light group written
/// `<L.'name'>` instead of the terminal, and the modifiers `unoccluded;` `shadow;` `holdout;`.
AovSpec fromLpe(std::string expr)
{
  expr.erase(std::remove_if(expr.begin(), expr.end(), [](unsigned char c) { return std::isspace(c); }),
             expr.end());
  const std::string original = expr;

  const size_t semicolon = expr.find(';');
  if (semicolon != std::string::npos) {
    // `shadow;<expr>` and `holdouts;shadow;<expr>`: the light a shadow catcher loses to other
    // objects, from Cycles' shadow catcher pass (the ratio of the lit and the unshadowed image)
    std::vector<std::string> modifiers;
    for (size_t start = 0, end; (end = expr.find(';', start)) != std::string::npos; start = end + 1) {
      modifiers.push_back(expr.substr(start, end - start));
    }
    if (modifiers == std::vector<std::string>{"shadow"} || modifiers == std::vector<std::string>{"unoccluded"}) {
      // The same image plus the light its shadow rays lost to something opaque (core patch 0005). Karma's
      // `shadow;X` is 1 - X / unoccluded;X per channel (measured), computed when the pixels are read
      AovSpec spec = fromLpe(expr.substr(semicolon + 1));
      if (!spec.supported) {
        return spec;
      }
      const std::vector<AovSpec::Part> parts = spec.parts;
      for (AovSpec::Part const &part : parts) {
        ccl::PassType blocked = ccl::PASS_NONE;
        switch (part.type) {
          case ccl::PASS_COMBINED: blocked = ccl::PASS_BLOCKED; break;
          case ccl::PASS_DIFFUSE_DIRECT: blocked = ccl::PASS_BLOCKED_DIFFUSE_DIRECT; break;
          case ccl::PASS_DIFFUSE_INDIRECT: blocked = ccl::PASS_BLOCKED_DIFFUSE_INDIRECT; break;
          case ccl::PASS_GLOSSY_DIRECT: blocked = ccl::PASS_BLOCKED_GLOSSY_DIRECT; break;
          case ccl::PASS_GLOSSY_INDIRECT: blocked = ccl::PASS_BLOCKED_GLOSSY_INDIRECT; break;
          case ccl::PASS_TRANSMISSION_DIRECT: blocked = ccl::PASS_BLOCKED_TRANSMISSION_DIRECT; break;
          case ccl::PASS_TRANSMISSION_INDIRECT: blocked = ccl::PASS_BLOCKED_TRANSMISSION_INDIRECT; break;
          default: break;
        }
        if (blocked != ccl::PASS_NONE) {
          AovSpec::Part added = part;
          added.type = blocked;
          spec.parts.push_back(added);
        }
      }
      if (modifiers[0] == "shadow") {
        spec.post = AovSpec::Post::ShadowRatio;
        spec.shadowParts = parts.size();
      }
      return spec;
    }
    if (std::find(modifiers.begin(), modifiers.end(), "shadow") != modifiers.end()) {
      AovSpec spec = single(ccl::PASS_SHADOW_CATCHER, AovSpec::Post::ShadowCatcher);
      spec.sourceChannels = 4;
      spec.note = "Cycles' shadow catcher pass: all the light the catcher loses to other objects, not only the direct light";
      return spec;
    }
    if (modifiers == std::vector<std::string>{"holdout"} || modifiers == std::vector<std::string>{"holdouts"}) {
      // The light of what a holdout hides, on the pixels where it is the first hit (core patch 0011). Both names are the same in
      // Karma (measured), and so are Matte and Shadow Catcher. The last part is the holdout's combined pass, for its coverage
      AovSpec inner = fromLpe(expr.substr(semicolon + 1));
      if (!inner.supported) {
        return inner;
      }
      if (!inner.lightgroup.empty()) {
        return unsupported("LPE '" + original + "': the holdout passes have no light groups");
      }
      AovSpec spec;
      spec.supported = true;
      spec.post = AovSpec::Post::Holdout;
      for (AovSpec::Part const &part : inner.parts) {
        ccl::PassType holdout = ccl::PASS_NONE;
        switch (part.type) {
          case ccl::PASS_COMBINED: holdout = ccl::PASS_HOLDOUT; break;
          case ccl::PASS_DIFFUSE_DIRECT: holdout = ccl::PASS_HOLDOUT_DIFFUSE_DIRECT; break;
          case ccl::PASS_DIFFUSE_INDIRECT: holdout = ccl::PASS_HOLDOUT_DIFFUSE_INDIRECT; break;
          case ccl::PASS_GLOSSY_DIRECT: holdout = ccl::PASS_HOLDOUT_GLOSSY_DIRECT; break;
          case ccl::PASS_GLOSSY_INDIRECT: holdout = ccl::PASS_HOLDOUT_GLOSSY_INDIRECT; break;
          case ccl::PASS_TRANSMISSION_DIRECT: holdout = ccl::PASS_HOLDOUT_TRANSMISSION_DIRECT; break;
          case ccl::PASS_TRANSMISSION_INDIRECT: holdout = ccl::PASS_HOLDOUT_TRANSMISSION_INDIRECT; break;
          default: return unsupported("LPE '" + original + "': the holdout passes have no such light");
        }
        AovSpec::Part mapped = part;
        mapped.type = holdout;
        spec.parts.push_back(mapped);
      }
      spec.parts.push_back({ccl::PASS_HOLDOUT, false});
      return spec;
    }
    return unsupported("LPE '" + original + "': the modifier '" + expr.substr(0, semicolon) +
                       "' (occlusion / holdout split) has no Cycles equivalent");
  }

  // `<L.'name'>` as the terminal: the combined pass of one light group
  std::string lightgroup;
  const size_t tag = expr.find("<L.'");
  if (tag != std::string::npos && expr.size() > tag + 6 && expr.compare(expr.size() - 2, 2, "'>") == 0) {
    lightgroup = expr.substr(tag + 4, expr.size() - 2 - (tag + 4));
    expr = expr.substr(0, tag) + "L";
  }

  if (expr.empty() || expr[0] != 'C') {
    return unsupported("LPE '" + original + "' does not start at the camera");
  }

  // Karma's `sss` (C<TD>.*L) and `coat` (C<...'coat'>.*L) AOVs. Cycles has no pass per closure type: the
  // diffuse (subsurface scattering) or glossy light is multiplied by the weight of the closure in the material
  if (lightgroup.empty() && (expr == "C<TD>.*L" || expr == "C<...'coat'>.*L")) {
    const bool sss = expr == "C<TD>.*L";
    AovSpec spec;
    spec.supported = true;
    spec.post = AovSpec::Post::Masked;
    spec.shaderKind = sss ? AovSpec::ShaderKind::SssMask : AovSpec::ShaderKind::CoatMask;
    const ccl::PassType direct = sss ? ccl::PASS_DIFFUSE_DIRECT : ccl::PASS_GLOSSY_DIRECT;
    const ccl::PassType indirect = sss ? ccl::PASS_DIFFUSE_INDIRECT : ccl::PASS_GLOSSY_INDIRECT;
    spec.parts.push_back({direct, true, std::string()});
    spec.parts.push_back({indirect, true, std::string()});
    Part mask;
    mask.type = ccl::PASS_AOV_VALUE;
    mask.name = AovSpec::shaderPassName(spec.shaderKind, std::string());
    spec.parts.push_back(mask);  // the last part is the mask
    spec.note = sss ? "Cycles has no pass for subsurface scattering: the diffuse light of materials with a subsurface weight" :
                      "Cycles has no pass for the coat: the glossy light of materials with a coat weight (the base specular is included)";
    return spec;
  }

  // Terminal
  char terminal = 0;
  std::string mid;
  if (expr.size() >= 5 && expr.compare(expr.size() - 4, 4, "[LO]") == 0) {
    terminal = 'B';  // lights and emission
    mid = expr.substr(1, expr.size() - 5);
  }
  else if (expr.size() >= 2 && (expr.back() == 'L' || expr.back() == 'O' || expr.back() == 'A')) {
    terminal = expr.back();
    mid = expr.substr(1, expr.size() - 2);
  }
  else {
    return unsupported("LPE '" + original + "' has no Cycles equivalent");
  }

  // Scatter class and depth
  enum class Scatter { None, Any, Diffuse, Glossy, Transmission, Volume } scatter = Scatter::None;
  Depth depth = Depth::Direct;
  std::string tail = mid;
  struct Prefix { char const *text; Scatter scatter; };
  static const Prefix prefixes[] = {
      {"<RD>", Scatter::Diffuse}, {"<RG>", Scatter::Glossy}, {"<RS>", Scatter::Glossy},
      {"<TD>", Scatter::Transmission}, {"<TG>", Scatter::Transmission}, {"<TS>", Scatter::Transmission},
      {"<R.>", Scatter::Any}, {"<..>", Scatter::Any}, {"V", Scatter::Volume}, {"D", Scatter::Diffuse},
      {"G", Scatter::Glossy}};
  bool matched = false;
  for (Prefix const &prefix : prefixes) {
    const std::string text = prefix.text;
    if (mid.compare(0, text.size(), text) == 0) {
      scatter = prefix.scatter;
      tail = mid.substr(text.size());
      matched = true;
      break;
    }
  }
  if (!matched) {
    tail = mid;
  }
  if (terminal == 'A') {
    // Albedo: `CDA`, `C<RG>A`, `C<TG>A`, `C<TG>*DA`
    if (tail == "*D" || tail == "*G") {
      tail.clear();
    }
    if (!tail.empty() || scatter == Scatter::None || scatter == Scatter::Any || scatter == Scatter::Volume) {
      return unsupported("LPE '" + original + "' has no Cycles equivalent");
    }
    const ccl::PassType type = scatter == Scatter::Diffuse ? ccl::PASS_DIFFUSE_COLOR :
                               scatter == Scatter::Glossy  ? ccl::PASS_GLOSSY_COLOR :
                                                             ccl::PASS_TRANSMISSION_COLOR;
    AovSpec spec = single(type);
    if (original.find("<TG>*D") != std::string::npos || original.find("<TD>") != std::string::npos) {
      spec.note = "transmitted diffuse albedo approximated by Cycles' transmission colour";
    }
    return spec;
  }
  if (tail.empty()) {
    depth = Depth::Direct;
  }
  else if (tail == ".*") {
    depth = Depth::All;
  }
  else if (tail == ".+") {
    depth = Depth::Indirect;
  }
  else {
    return unsupported("LPE '" + original + "' has no Cycles equivalent");
  }

  if (!lightgroup.empty() && (scatter == Scatter::None || scatter == Scatter::Any)) {
    AovSpec spec = single(ccl::PASS_COMBINED);
    spec.lightgroup = ccl::ustring(lightgroup);
    return spec;
  }
  // The closure passes have light groups too (core patch 0009)

  if (terminal == 'O') {
    if (scatter != Scatter::None && scatter != Scatter::Any) {
      return unsupported("LPE '" + original + "' has no Cycles equivalent");
    }
    // Karma's `O` is the emission of geometry, the lights it draws are `L`: the emission pass of the light group the delegate gives to every object
    AovSpec spec = geometryEmission();
    if (depth != Depth::Direct) {
      spec.note = "indirect emission is not separated: Cycles' emission pass covers all emitters";
    }
    return spec;
  }

  // Terminals L and [LO]
  if (scatter == Scatter::None && terminal == 'L' && depth == Depth::Direct && lightgroup.empty() && original == "CL") {
    // The lights the camera sees: Karma's rect/sphere lights drawn with `renderlightgeo`. Cycles' emission pass has them (8.0 against
    // Karma's 7.8) and the emissive geometry, which Karma counts under `O`: that is taken off by its own light group
    AovSpec spec = geometryEmission();
    spec.parts.insert(spec.parts.begin(), Part{ccl::PASS_EMISSION, false, "", ""});
    spec.post = AovSpec::Post::Difference;
    spec.note = "";
    return spec;
  }
  if (scatter == Scatter::None) {
    if (terminal == 'B' && depth == Depth::All) {
      return single(ccl::PASS_COMBINED);  // C.*[LO]: the beauty
    }
    return unsupported("LPE '" + original + "' (lights seen by the camera) has no Cycles equivalent");
  }
  if (scatter == Scatter::Any && depth == Depth::All) {
    return single(ccl::PASS_COMBINED);  // C.*L, C<R.>.*L
  }

  struct Triple { ccl::PassType direct, indirect; };
  Triple triple;
  switch (scatter) {
    case Scatter::Diffuse: triple = {ccl::PASS_DIFFUSE_DIRECT, ccl::PASS_DIFFUSE_INDIRECT}; break;
    case Scatter::Glossy: triple = {ccl::PASS_GLOSSY_DIRECT, ccl::PASS_GLOSSY_INDIRECT}; break;
    case Scatter::Transmission: triple = {ccl::PASS_TRANSMISSION_DIRECT, ccl::PASS_TRANSMISSION_INDIRECT}; break;
    case Scatter::Volume: triple = {ccl::PASS_VOLUME_DIRECT, ccl::PASS_VOLUME_INDIRECT}; break;
    default: return unsupported("LPE '" + original + "' has no Cycles equivalent");
  }
  const bool albedo = scatter != Scatter::Volume;
  AovSpec spec;
  spec.supported = true;
  if (depth != Depth::Indirect) {
    spec.parts.push_back({triple.direct, albedo});
  }
  if (depth != Depth::Direct) {
    spec.parts.push_back({triple.indirect, albedo});
  }
  if (scatter == Scatter::Transmission && original.find("<T") != std::string::npos &&
      original.find("<TG>") == std::string::npos) {
    spec.note = "diffuse and glossy transmission are not separated";
  }
  spec.lightgroup = ccl::ustring(lightgroup);
  return spec;
}

}  // namespace

std::string cryptomatteLayerName(int type, int layer)
{
  static const char *const names[] = {"CryptoObject", "CryptoMaterial", "CryptoAsset"};
  char suffix[8];
  std::snprintf(suffix, sizeof(suffix), "%02d", layer);
  return std::string(names[type]) + suffix;
}

std::string AovSpec::shaderPassName(ShaderKind kind, std::string const &primvar)
{
  switch (kind) {
    case ShaderKind::TrueNormal: return "aov_hc_ng";
    case ShaderKind::InstanceId: return "aov_hc_instance";
    case ShaderKind::ElementId: return "aov_hc_element";
    case ShaderKind::SssMask: return "aov_hc_sss";
    case ShaderKind::CoatMask: return "aov_hc_coat";
    case ShaderKind::Velocity: return "aov_hc_velocity";
    default: return "aov_" + primvar;
  }
}

std::string AovSpec::passName(Part const &part) const
{
  if (!part.name.empty()) {
    return part.name;
  }
  std::string name = "hc" + std::to_string(int(part.type)) + (part.albedo ? "a" : "");
  if (!lightgroup.empty()) {
    name += "_" + lightgroup.string();
  }
  return name;
}

/// Karma's Cryptomatte render vars are primvars named `__name` (objects), `__materialname` and
/// `__assetname`. They show the preview colour; `cryptomatte:object` etc. as a raw source gives a
/// layer of ids and coverages (the AOV name ends in the layer number: CryptoObject00, ...).
AovSpec cryptomatte(int type, int layer, int rank)
{
  AovSpec spec;
  spec.supported = true;
  spec.cryptoType = type;
  spec.cryptoLayer = layer;
  spec.cryptoRank = std::max(rank, 2);
  Part part;
  part.type = ccl::PASS_CRYPTOMATTE;
  part.name = cryptomatteLayerName(type, std::max(layer, 0));
  spec.parts.push_back(part);
  if (layer < 0) {
    spec.post = AovSpec::Post::CryptoPreview;
    spec.sourceChannels = 4;
  }
  else {
    spec.sourceChannels = 4;
  }
  return spec;
}

bool wantsIntegerOutput(HdRenderPassAovBinding const &binding)
{
  const std::string format = setting(binding, "driver:parameters:aov:format");
  return format.compare(0, 3, "int") == 0 || format.compare(0, 4, "uint") == 0;
}

namespace {
AovSpec resolveSource(HdRenderPassAovBinding const &binding);
}

AovSpec resolveAov(HdRenderPassAovBinding const &binding)
{
  AovSpec spec = resolveSource(binding);
  const auto it = binding.aovSettings.find(TfToken("driver:parameters:aov:cycles:denoise"));
  if (it != binding.aovSettings.end()) {
    VtValue const &v = it->second;
    spec.denoise = v.IsHolding<bool>() ? v.UncheckedGet<bool>() : v.IsHolding<int>() ? v.UncheckedGet<int>() != 0 : true;
  }
  return spec;
}

namespace {
AovSpec resolveSource(HdRenderPassAovBinding const &binding)
{
  TfToken const &name = binding.aovName;

  // Hydra's own AOV names (viewport, other clients, tests that bind them directly)
  if (name == HdAovTokens->color) {
    return single(ccl::PASS_COMBINED);
  }
  if (name == HdAovTokens->depth) {
    return single(ccl::PASS_DEPTH, AovSpec::Post::Depth);
  }
  if (name == HdAovTokens->normal) {
    return single(ccl::PASS_NORMAL);
  }
  if (name == HdAovTokens->primId) {
    return single(ccl::PASS_OBJECT_ID, AovSpec::Post::Id);
  }

  const std::string type = setting(binding, "sourceType");
  const std::string source = setting(binding, "sourceName");
  if (type == "lpe") {
    return fromLpe(source);
  }
  if (type == "raw" && source.compare(0, 12, "cryptomatte:") == 0) {
    const std::string kind = source.substr(12);
    const int cryptoType = kind == "object" ? 0 : kind == "material" ? 1 : kind == "asset" ? 2 : -1;
    if (cryptoType < 0) {
      return unsupported("Cryptomatte source '" + source + "' is not object, material or asset");
    }
    // The layer is the number the AOV name ends with: CryptoObject00, CryptoObject01, ...
    std::string digits = name.GetString();
    digits = digits.substr(digits.find_last_not_of("0123456789") + 1);
    return cryptomatte(cryptoType, digits.empty() ? 0 : std::atoi(digits.c_str()), 6);
  }
  if (type == "raw") {
    return fromRaw(source, setting(binding, "dataType"));
  }
  if (type == "intrinsic") {
    if (source == "ray:pixelsamples") {
      return single(ccl::PASS_SAMPLE_COUNT, AovSpec::Post::SampleCount);
    }
    if (source == "stat:cputime") {
      AovSpec spec = single(ccl::PASS_SAMPLE_COUNT, AovSpec::Post::CpuTime);
      spec.note = "Cycles does not time pixels: the render's CPU seconds shared out by each pixel's sample count";
      return spec;
    }
    if (source == "stat:indirectraycount") {
      return unsupported("'stat:indirectraycount': Karma writes about 1 on every pixel (measured), a count Cycles does not keep");
    }
    return unsupported("intrinsic '" + source + "' has no Cycles equivalent");
  }
  // Cycles' own attribute first, Karma's as an alias
  int rank = 6;
  for (char const *key : {"driver:parameters:aov:karma:cryptomatterank", "driver:parameters:aov:cycles:cryptomatterank"}) {
    const auto it = binding.aovSettings.find(TfToken(key));
    if (it != binding.aovSettings.end() && it->second.IsHolding<int>()) {
      rank = it->second.UncheckedGet<int>();
    }
  }
  if (type == "primvar") {
    const int kind = source == "__name" ? 0 : source == "__materialname" ? 1 : source == "__assetname" ? 2 : -1;
    if (kind >= 0) {
      AovSpec spec = cryptomatte(kind, -1, rank);
      spec.cryptoSidecar = setting(binding, "driver:parameters:aov:cycles:cryptomattesidecar");
      if (spec.cryptoSidecar.empty()) {
        spec.cryptoSidecar = setting(binding, "driver:parameters:aov:karma:cryptomattesidecar");
      }
      return spec;
    }
  }
  if (type == "primvar" && !source.empty()) {
    // Any other primvar: Cycles writes it through an AOV Output node that the delegate adds to the materials
    const std::string dataType = setting(binding, "dataType");
    return shaderAov(AovSpec::ShaderKind::Primvar,
                     !(dataType == "float" || dataType == "int" || dataType == "half" || dataType.empty()),
                     source);
  }
  if (type.empty()) {
    return unsupported("AOV '" + name.GetString() + "' is not a known Hydra AOV and has no source");
  }
  return unsupported(type + " source '" + source + "' is not supported");
}

}  // namespace

PXR_NAMESPACE_CLOSE_SCOPE
