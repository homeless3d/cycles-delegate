#include "delegate/renderSettings.h"
#include "delegate/variantDefaults.gen.h"

#include "device/device.h"
#include "scene/film.h"
#include "scene/integrator.h"
#include "scene/scene.h"
#include "scene/shader.h"
#include "session/session.h"

#include <pxr/base/tf/diagnostic.h>
#include <pxr/base/tf/stringUtils.h>

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <set>
#include <unordered_map>

#include <pxr/base/js/json.h>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

struct Target {
  const char *name;  // canonical name of the stored value
  int priority;      // when several settings feed one value the highest priority wins
};

// setting name -> value. 3 = plain/`cycles:` names, 2 = Karma setting with the same meaning,
// 1 = Karma setting that only approximates it
const std::unordered_map<std::string, Target> kSettings = {
    // sampling
    {"samples", {"samples", 3}},
    {"cycles:samples", {"samples", 3}},
    {"karma:object:varianceaa_maxsamples", {"samples", 2}},
    {"karma:global:samplesperpixel", {"samples", 1}},
    {"cycles:noise_threshold", {"noise_threshold", 3}},
    {"cycles:adaptive_threshold", {"noise_threshold", 3}},
    {"karma:object:varianceaa_thresh", {"noise_threshold", 2}},
    {"cycles:adaptive_sampling", {"adaptive", 3}},
    {"karma:global:convergence_mode", {"convergence_mode", 1}},
    {"cycles:min_samples", {"min_samples", 3}},
    {"cycles:adaptive_min_samples", {"min_samples", 3}},
    {"karma:object:varianceaa_minsamples", {"min_samples", 2}},
    {"cycles:time_limit", {"time_limit", 3}},
    {"cycles:seed", {"seed", 3}},
    {"randomseed", {"seed", 2}},
    {"karma:global:randomseed", {"seed", 2}},
    // light paths
    {"cycles:max_bounces", {"max_bounces", 3}},
    {"cycles:max_diffuse_bounces", {"max_diffuse", 3}},
    {"karma:object:diffuselimit", {"max_diffuse", 2}},
    {"cycles:max_glossy_bounces", {"max_glossy", 3}},
    {"karma:object:reflectlimit", {"max_glossy", 2}},
    {"cycles:max_transmission_bounces", {"max_transmission", 3}},
    {"karma:object:refractlimit", {"max_transmission", 2}},
    {"cycles:max_volume_bounces", {"max_volume", 3}},
    {"karma:object:volumelimit", {"max_volume", 2}},
    {"cycles:max_transparent_bounces", {"max_transparent", 3}},
    {"cycles:volume_step_rate", {"volume_step_rate", 3}},
    {"cycles:volume_max_steps", {"volume_max_steps", 3}},
    {"cycles:sky_atmosphere_resolution", {"sky_atmosphere_resolution", 3}},
    {"cycles:clamp_direct", {"clamp_direct", 3}},
    {"karma:global:colorlimit", {"clamp_direct", 2}},
    {"cycles:clamp_indirect", {"clamp_indirect", 3}},
    {"karma:global:colorlimitindirect", {"clamp_indirect", 2}},
    {"karma:global:colorlimitindlinked", {"clamp_linked", 2}},
    {"cycles:caustics_reflective", {"caustics_reflective", 3}},
    {"cycles:caustics_refractive", {"caustics_refractive", 3}},
    {"karma:object:causticsenable", {"caustics", 1}},
    {"cycles:filter_glossy", {"filter_glossy", 3}},
    {"cycles:light_tree", {"light_tree", 3}},
    {"cycles:shadow_catcher_alpha", {"shadow_catcher_alpha", 3}},
    // shading
    {"cycles:match_karma_default_shader", {"match_karma_default_shader", 3}},
    // denoising
    {"cycles:denoise", {"denoise", 3}},
    {"cycles:denoise_start_sample", {"denoise_start", 3}},
    {"cycles:denoise_use_albedo", {"denoise_albedo", 3}},
    {"cycles:denoise_use_normals", {"denoise_normal", 3}},
    {"cycles:denoise_prefilter", {"denoise_prefilter", 3}},
    {"cycles:denoise_quality", {"denoise_quality", 3}},
    // pixel filter
    {"cycles:pixel_filter", {"pixel_filter", 3}},
    {"karma:global:pixelfilter", {"pixel_filter", 2}},
    {"cycles:filter_width", {"filter_width", 3}},
    {"karma:global:pixelfiltersize", {"filter_width", 2}},
};

template<typename T> bool cast(VtValue const &value, T *out)
{
  VtValue v = VtValue::Cast<T>(value);
  if (v.IsEmpty()) {
    return false;
  }
  *out = v.UncheckedGet<T>();
  return true;
}

bool castString(VtValue const &value, std::string *out)
{
  if (value.IsHolding<TfToken>()) {
    *out = value.UncheckedGet<TfToken>().GetString();
    return true;
  }
  return cast(value, out);
}

// husk does not print Tf warnings, so this goes straight to stderr
void warn(std::string const &message)
{
  std::fprintf(stderr, "hdHouCycles: warning: %s\n", message.c_str());
}

ccl::FilterType filterType(std::string name)
{
  name = TfStringToLower(name);
  if (name == "gauss" || name == "gaussian") {
    return ccl::FILTER_GAUSSIAN;
  }
  if (name == "blackman_harris" || name == "blackman" || name == "mitchell") {
    return ccl::FILTER_BLACKMAN_HARRIS;  // the names of Karma's filters, if cycles:pixel_filter was given one
  }
  if (name != "box") {
    warn("Unknown pixel filter '" + name + "', using box");
  }
  return ccl::FILTER_BOX;
}

/// Karma's `karma:global:pixelfilter` / `pixelfiltersize` as a Cycles filter. Karma spreads the samples of a pixel with the
/// filter's distribution, as Cycles does, so the edge response of both can be compared (`M08_filter_profile`, measured with
/// Karma 21): Karma's box and Gaussian of size S equal Cycles' of width S; Karma's Blackman of size S is Cycles'
/// Blackman-Harris of width S / 2 (Cycles' width is its radius there); Karma's Mitchell, which has negative lobes Cycles
/// cannot have, is best matched by a Gaussian of width 0.43 S.
struct KarmaFilter {
  ccl::FilterType type;
  float widthPerSize;
};

KarmaFilter karmaFilter(std::string name)
{
  name = TfStringToLower(name);
  if (name == "gauss" || name == "gaussian") {
    return {ccl::FILTER_GAUSSIAN, 1.f};
  }
  if (name == "blackman") {
    return {ccl::FILTER_BLACKMAN_HARRIS, 0.5f};
  }
  if (name == "mitchell") {
    return {ccl::FILTER_GAUSSIAN, 0.43f};
  }
  if (name != "box") {
    warn("Unknown pixel filter '" + name + "', using box");
  }
  return {ccl::FILTER_BOX, 1.f};
}

}  // namespace

template<typename T> bool HdHouCyclesSettings::get(const char *name, T *out) const
{
  const auto it = _values.find(name);
  if (it == _values.end()) {
    return false;
  }
  return cast(it->second.value, out);
}

int HdHouCyclesSettings::skyAtmosphereResolution() const
{
  int rows = 512;
  get("sky_atmosphere_resolution", &rows);
  return std::clamp(rows, 16, 4096);
}

bool HdHouCyclesSettings::set(TfToken const &key, VtValue const &value)
{
  if (key == "karma:global:imagefilter") {
    setImageFilter(value);
    return true;
  }
  const auto it = kSettings.find(key.GetString());
  if (it == kSettings.end()) {
    return false;
  }
  Entry &entry = _values[it->second.name];
  if (it->second.priority >= entry.priority) {
    entry.priority = it->second.priority;
    entry.value = value;
  }
  return true;
}

void HdHouCyclesSettings::makeDefault(TfToken const &key)
{
  const auto it = kSettings.find(key.GetString());
  if (it != kSettings.end()) {
    _values[it->second.name].priority = 0;
  }
}

/// Karma's image filters: a JSON list of [name, options] pairs (or a single pair). Only `denoise` has
/// an equivalent; it is stored like the `cycles:denoise*` settings, at the priority of a Karma alias.
/// husk does not run image filters itself (they belong to Karma's delegate), so there is no double
/// denoising with a filter set on the Render Settings prim.
void HdHouCyclesSettings::setImageFilter(VtValue const &value)
{
  std::string text;
  castString(value, &text);
  auto store = [&](const char *name, VtValue const &v) {
    Entry &entry = _values[name];
    if (entry.priority <= 2) {
      entry.priority = 2;
      entry.value = v;
    }
  };
  store("denoise", VtValue(false));
  if (text.empty()) {
    return;
  }
  JsParseError error;
  const JsValue root = JsParseString(text, &error);
  if (root.IsNull() || !root.IsArray()) {
    warn("Cannot read karma:global:imagefilter: " + error.reason);
    return;
  }
  // [name, {...}] or [[name, {...}], ...]
  JsArray filters = root.GetJsArray();
  if (!filters.empty() && filters[0].IsString()) {
    filters = JsArray{root};
  }
  for (JsValue const &filter : filters) {
    if (!filter.IsArray() || filter.GetJsArray().empty() || !filter.GetJsArray()[0].IsString()) {
      continue;
    }
    JsArray const &pair = filter.GetJsArray();
    if (pair[0].GetString() == "denoise") {
      store("denoise", VtValue(true));
      JsObject options;
      if (pair.size() > 1 && pair[1].IsObject()) {
        options = pair[1].GetJsObject();
      }
      const auto flag = [&](const char *key) {
        const auto it = options.find(key);
        return it == options.end() || !it->second.IsBool() || it->second.GetBool();
      };
      store("denoise_albedo", VtValue(flag("use_albedo_input")));
      store("denoise_normal", VtValue(flag("use_n_input")));
      const auto engine = options.find("engine");
      if (engine != options.end() && engine->second.IsString() && engine->second.GetString() == "optix") {
        warn("The OptiX denoiser is not available in Cycles' CPU build, using OpenImageDenoise");
      }
    }
    else if (pair[0].GetString() != "ocio") {  // husk colour-manages the image itself
      warn("The Karma image filter '" + pair[0].GetString() + "' has no Cycles equivalent");
    }
  }
}

bool HdHouCyclesSettings::causticsEnabled(const char *name) const
{
  bool all = false;
  get("caustics", &all);
  bool enabled = all;
  get(name, &enabled);
  return enabled;
}

bool HdHouCyclesSettings::karmaDefaultSurface() const
{
  bool match = true;
  get("match_karma_default_shader", &match);
  return match;
}

void HdHouCyclesSettings::apply(ccl::Session *session, ccl::Scene *scene) const
{
  ccl::SessionParams &params = session->params;
  ccl::Integrator *integrator = scene->integrator;

  int i;
  double d;
  bool b;
  std::string s;

  if (get("samples", &i)) {
    params.samples = std::max(i, 1);
  }
  params.time_limit = get("time_limit", &d) ? std::max(d, 0.0) : 0.0;

  // Adaptive sampling stays on (Cycles' default) unless switched off, or the threshold is 0 and
  // Karma's convergence mode is not the variance one
  bool adaptive = true;
  if (get("adaptive", &b)) {
    adaptive = b;
  }
  else if (_values.count("convergence_mode") && castString(_values.at("convergence_mode").value, &s)) {
    adaptive = TfStringToLower(s) == "variance";
  }
  integrator->set_use_adaptive_sampling(adaptive);
  integrator->set_adaptive_threshold(get("noise_threshold", &d) ? float(d) : 0.01f);
  integrator->set_adaptive_min_samples(get("min_samples", &i) ? std::max(i, 0) : 0);
  integrator->set_seed(get("seed", &i) ? i : 0);

  // Per-type limits; without an explicit total it is the largest of them so no limit is hidden
  int diffuse = 7, glossy = 7, transmission = 7, volume = 0, transparent = 7;  // volume 0 is Karma's default volume limit
  get("max_diffuse", &diffuse);
  get("max_glossy", &glossy);
  get("max_transmission", &transmission);
  // Karma's refractlimit lets one more through than Cycles' count (measured: 1 passes a ball, 2 surfaces, not 3 panes)
  const auto refract = _values.find("max_transmission");
  if (refract != _values.end() && refract->second.priority == 2 && transmission > 0) {
    transmission++;
  }
  get("max_volume", &volume);
  get("max_transparent", &transparent);
  int total = std::max({diffuse, glossy, transmission, volume});
  get("max_bounces", &total);
  integrator->set_max_bounce(std::max(total, 0));
  integrator->set_max_diffuse_bounce(std::max(diffuse, 0));
  integrator->set_max_glossy_bounce(std::max(glossy, 0));
  integrator->set_max_transmission_bounce(std::max(transmission, 0));
  integrator->set_max_volume_bounce(std::max(volume, 0));
  integrator->set_transparent_max_bounce(std::max(transparent, 0));

  double stepRate = 1.0;
  int maxSteps = 1024;
  get("volume_step_rate", &stepRate);
  get("volume_max_steps", &maxSteps);
  integrator->set_volume_step_rate(float(std::max(stepRate, 1e-3)));
  integrator->set_volume_max_steps(std::max(maxSteps, 1));

  // 0 disables clamping in Cycles, which is also the default for direct light
  double direct = 0.0, indirect = 10.0;
  get("clamp_direct", &direct);
  get("clamp_indirect", &indirect);
  const auto explicitIndirect = _values.find("clamp_indirect");
  const bool cyclesIndirect = explicitIndirect != _values.end() && explicitIndirect->second.priority >= 3;
  if (get("clamp_linked", &b) && b && _values.count("clamp_direct") && !cyclesIndirect) {
    indirect = direct;  // Karma's "indirect limit linked" ties it to the main colour limit
  }
  integrator->set_sample_clamp_direct(float(direct));
  integrator->set_sample_clamp_indirect(float(indirect));

  integrator->set_caustics_reflective(causticsEnabled("caustics_reflective"));
  integrator->set_caustics_refractive(refractiveCaustics());
  integrator->set_filter_glossy(get("filter_glossy", &d) ? float(d) : 0.0f);
  integrator->set_use_light_tree(!get("light_tree", &b) || b);  // Cycles' default: on

  // Denoising (OpenImageDenoise). The albedo and normal guiding passes are on unless switched off
  const bool denoise = get("denoise", &b) && b;
  integrator->set_use_denoise(denoise);
  integrator->set_denoiser_type(ccl::DENOISER_OPENIMAGEDENOISE);
  integrator->set_denoise_start_sample(get("denoise_start", &i) ? std::max(i, 0) : 0);
  integrator->set_use_denoise_pass_albedo(!get("denoise_albedo", &b) || b);
  integrator->set_use_denoise_pass_normal(!get("denoise_normal", &b) || b);
  ccl::DenoiserPrefilter prefilter = ccl::DENOISER_PREFILTER_ACCURATE;
  if (get("denoise_prefilter", &s)) {
    s = TfStringToLower(s);
    prefilter = s == "none" ? ccl::DENOISER_PREFILTER_NONE :
                s == "fast" ? ccl::DENOISER_PREFILTER_FAST :
                              ccl::DENOISER_PREFILTER_ACCURATE;
  }
  integrator->set_denoiser_prefilter(prefilter);
  ccl::DenoiserQuality quality = ccl::DENOISER_QUALITY_HIGH;
  if (get("denoise_quality", &s)) {
    s = TfStringToLower(s);
    quality = s == "fast" ? ccl::DENOISER_QUALITY_FAST :
              s == "balanced" ? ccl::DENOISER_QUALITY_BALANCED :
                                ccl::DENOISER_QUALITY_HIGH;
  }
  integrator->set_denoiser_quality(quality);

  ccl::Film *film = scene->film;
  std::string filter = "box";
  if (_values.count("pixel_filter")) {
    castString(_values.at("pixel_filter").value, &filter);
  }
  film->set_use_approximate_shadow_catcher(get("shadow_catcher_alpha", &b) && b);
  // Karma's names and sizes are converted; Cycles' own are taken as they are
  const auto type = _values.find("pixel_filter");
  const auto size = _values.find("filter_width");
  const bool karmaType = type != _values.end() && type->second.priority == 2;
  const bool karmaSize = size != _values.end() && size->second.priority == 2;
  const KarmaFilter karma = karmaType ? karmaFilter(filter) : KarmaFilter{filterType(filter), 1.f};
  film->set_filter_type(karma.type);
  // Cycles' own default is 1 px, which only a box filter is meant for, but no width was asked for. A Karma filter without a
  // size has Karma's default one, 2. Karma's sizes are converted, a size from `cycles:filter_width` is taken as it is.
  const bool hasSize = get("filter_width", &d);
  const double width = hasSize ? d : (karmaType ? 2.0 : 1.0);
  const float scale = karmaType && (karmaSize || !hasSize) ? karma.widthPerSize : 1.f;
  film->set_filter_width(float(std::max(width * scale, 0.01)));
}

namespace {

/// `cycles:gpus`: "all" (what Karma XPU does), "first", or a comma separated list of indices into the devices.
ccl::vector<ccl::DeviceInfo> pickGpus(ccl::vector<ccl::DeviceInfo> const &devices, std::string const &gpus)
{
  ccl::vector<ccl::DeviceInfo> chosen;
  if (gpus == "all") {
    // A GPU that another program has almost filled would fail the whole render: leave it out, unless it is all there is.
    // Asking for it by index is the way to insist.
    const size_t needed = 512 * 1024 * 1024;
    for (ccl::DeviceInfo const &device : devices) {
      if (device.free_memory == 0 || device.free_memory >= needed) {
        chosen.push_back(device);
      }
      else {
        warn("GPU '" + device.description + "' has only " + std::to_string(device.free_memory / (1024 * 1024)) +
             " MB free, not using it");
      }
    }
    if (chosen.empty()) {
      chosen.push_back(*std::max_element(devices.begin(), devices.end(), [](ccl::DeviceInfo const &a, ccl::DeviceInfo const &b) {
        return a.free_memory < b.free_memory;
      }));
    }
    return chosen;
  }
  if (gpus == "first") {
    chosen.push_back(devices.front());
    return chosen;
  }
  for (std::string const &item : TfStringSplit(gpus, ",")) {
    const size_t index = size_t(std::strtoul(item.c_str(), nullptr, 10));
    if (index < devices.size() && !item.empty() && std::isdigit((unsigned char)item[0])) {
      chosen.push_back(devices[index]);
    }
    else {
      warn("cycles:gpus: no device '" + item + "' (there are " + std::to_string(devices.size()) + ")");
    }
  }
  return chosen;
}

}  // namespace

HdRenderSettingsMap withVariantDefaults(HdRenderSettingsMap const &authored, const char *variant)
{
  // the value a setting feeds, so that aliases count as the same setting
  auto target = [](std::string const &key) -> std::string {
    if (key == "device") {
      return "cycles:device";
    }
    const auto it = kSettings.find(key);
    return it == kSettings.end() ? key : it->second.name;
  };
  std::set<std::string> taken;
  for (auto const &setting : authored) {
    taken.insert(target(setting.first.GetString()));
  }
  HdRenderSettingsMap merged = authored;
  for (HdHouCyclesVariantDefault const &d : kHdHouCyclesVariantDefaults) {
    if (std::string(d.variant) != variant || taken.count(target(d.key))) {
      continue;
    }
    VtValue value;
    switch (d.type) {
      case 'b':
        value = VtValue(d.number != 0.0);
        break;
      case 'i':
        value = VtValue(int(d.number));
        break;
      case 'f':
        value = VtValue(float(d.number));
        break;
      default:
        value = VtValue(std::string(d.text));
        break;
    }
    merged[TfToken(d.key)] = value;
  }
  return merged;
}

void applyCreationSettings(HdRenderSettingsMap const &settings, ccl::SessionParams &params, int *textureLimit)
{
  auto find = [&](const char *name) -> VtValue const * {
    const auto it = settings.find(TfToken(name));
    return it == settings.end() ? nullptr : &it->second;
  };

  int i;
  if (VtValue const *v = find("threads")) {
    if (cast(*v, &i)) {
      params.threads = i;
    }
  }
  if (VtValue const *v = find("cycles:tile_size")) {
    if (cast(*v, &i)) {
      params.use_auto_tile = i > 0;
      params.tile_size = std::max(i, 8);
    }
  }
  if (VtValue const *v = find("cycles:texture_limit")) {
    if (cast(*v, &i)) {
      *textureLimit = std::max(i, 0);
    }
  }

  std::string request = "cpu";
  if (VtValue const *v = find("cycles:device")) {
    castString(*v, &request);
  }
  else if (VtValue const *w = find("device")) {
    castString(*w, &request);
  }
  if (const char *env = std::getenv("CYCLES_DEVICE"); env && *env) {
    request = env;  // beats the scene: run a whole suite on one device without touching it
  }
  request = TfStringToLower(request);

  std::string shading = "svm";
  if (VtValue const *v = find("cycles:shading_system")) {
    castString(*v, &shading);
  }
  if (const char *env = std::getenv("CYCLES_SHADING_SYSTEM"); env && *env) {
    shading = env;  // beats the scene, as CYCLES_DEVICE does
  }
  if (TfStringToLower(shading) == "osl") {
#ifdef WITH_OSL
    params.shadingsystem = ccl::SHADINGSYSTEM_OSL;
    if (request != "cpu") {  // this OSL is built without OptiX (docs/osl.md)
      warn("cycles:shading_system osl runs on the CPU only, not on device '" + request + "'");
      request = "cpu";
    }
#else
    warn("cycles:shading_system osl: this build has no OSL, using SVM");
#endif
  }

  std::string gpus = "all";
  if (VtValue const *v = find("cycles:gpus")) {
    castString(*v, &gpus);
  }
  if (const char *env = std::getenv("CYCLES_GPUS"); env && *env) {
    gpus = env;
  }

  size_t memoryLimit = 0;
  if (VtValue const *v = find("cycles:gpu_memory_limit")) {
    if (cast(*v, &i)) {
      memoryLimit = size_t(std::max(i, 0)) * 1024 * 1024;  // megabytes
    }
  }

  const ccl::vector<ccl::DeviceInfo> cpus = ccl::Device::available_devices(ccl::DEVICE_MASK_CPU);
  if (!cpus.empty()) {
    params.device = cpus.front();
  }
  if (request == "cpu") {
    return;
  }

  // "gpu" and "auto" take the first GPU backend this machine has, in order of preference
  std::vector<ccl::DeviceType> wanted;
  if (request == "gpu" || request == "auto") {
    wanted = {ccl::DEVICE_OPTIX, ccl::DEVICE_CUDA, ccl::DEVICE_HIP, ccl::DEVICE_METAL, ccl::DEVICE_ONEAPI};
  }
  else {
    const ccl::DeviceType type = ccl::Device::type_from_string(TfStringToUpper(request).c_str());
    if (type == ccl::DEVICE_NONE || type == ccl::DEVICE_CPU) {
      warn("Unknown Cycles device '" + request + "', rendering on the CPU");
      return;
    }
    wanted = {type};
  }
  for (ccl::DeviceType type : wanted) {
    const ccl::vector<ccl::DeviceInfo> devices = ccl::Device::available_devices(1u << type);
    if (devices.empty()) {
      continue;
    }
    ccl::vector<ccl::DeviceInfo> chosen = pickGpus(devices, gpus);
    if (!chosen.empty()) {
      for (ccl::DeviceInfo &device : chosen) {
        device.memory_limit = memoryLimit;
      }
      // Cycles makes the multi device itself; with one entry it returns that entry
      params.device = ccl::Device::get_multi_device(chosen, params.threads, params.background);
      return;
    }
  }
  if (request != "auto") {  // "auto" means "the GPU if there is one": the CPU is a valid answer
    warn("Cycles device '" + request + "' is not available (build, driver or cycles:gpus), rendering on the CPU");
  }
}

PXR_NAMESPACE_CLOSE_SCOPE
