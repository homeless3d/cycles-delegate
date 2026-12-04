#include "delegate/renderDelegate.h"
#include "delegate/camera.h"
#include "delegate/curves.h"
#include "delegate/field.h"
#include "delegate/implicit.h"
#include "delegate/instancer.h"
#include "delegate/light.h"
#include "delegate/material.h"
#include "delegate/mesh.h"
#include "delegate/nurbs.h"
#include "delegate/points.h"
#include "delegate/renderBuffer.h"
#include "delegate/renderPass.h"
#include "delegate/renderSettings.h"
#include "delegate/session.h"
#include "delegate/volume.h"

#include "device/device.h"
#include "scene/integrator.h"
#include "session/session.h"

#include <pxr/base/tf/stringUtils.h>
#include <pxr/imaging/hd/camera.h>
#include <pxr/imaging/hd/extComputation.h>
#include <pxr/imaging/hd/resourceRegistry.h>
#include <pxr/imaging/hd/tokens.h>

#include <cstdio>
#include <cstdlib>
#include <set>

PXR_NAMESPACE_OPEN_SCOPE

// Setting names follow the official Cycles Hydra delegate so scenes stay portable.
TF_DEFINE_PRIVATE_TOKENS(_tokens, (samples)((cyclesSamples, "cycles:samples"))(stageMetersPerUnit)
                       (disableMotionBlur)(disableDepthOfField)(instantaneousShutter)
                       ((shutterOpen, "shutter:open"))((shutterClose, "shutter:close"))
                       ((fps, "houdini:fps"))(dataWindowNDC)(aspectRatioConformPolicy)((motionResyncs, "cycles:stats:motion_resyncs"))((karmaImageBlur, "karma:global:image_blur"))((karmaMotion, "cycles:motion_blur_karma")));

namespace {

std::unique_ptr<HdHouCyclesSession> makeSession(HdRenderSettingsMap const &settings)
{
  ccl::SessionParams params;
  params.threads = 0;
  params.background = false;
  params.use_resolution_divider = false;
  // The default subset length (1024) otherwise caps the samples a render can reach
  params.sample_subset_length = ccl::Integrator::MAX_SAMPLES;

  int textureLimit = 0;
  applyCreationSettings(settings, params, &textureLimit);  // device, threads, tiles, texture cache
  auto session = std::make_unique<HdHouCyclesSession>(params, textureLimit);

  // A GPU that is listed can still refuse (no context, driver mismatch): nothing depends on the session yet, so retry
  if (session->session()->progress.get_error() && params.device.type != ccl::DEVICE_CPU) {
    std::fprintf(stderr, "hdHouCycles: warning: Cycles device '%s' failed (%s), rendering on the CPU\n",
                 params.device.description.c_str(), session->session()->progress.get_error_message().c_str());
    session.reset();
    const ccl::vector<ccl::DeviceInfo> cpus = ccl::Device::available_devices(ccl::DEVICE_MASK_CPU);
    if (!cpus.empty()) {
      params.device = cpus.front();
    }
    session = std::make_unique<HdHouCyclesSession>(params, textureLimit);
  }
  return session;
}

bool isCreationSetting(TfToken const &key)
{
  static const std::set<TfToken> keys = {TfToken("threads"), TfToken("device"), TfToken("cycles:device"), TfToken("cycles:gpus"), TfToken("cycles:gpu_memory_limit"),
                                         TfToken("cycles:tile_size"), TfToken("cycles:texture_limit"), TfToken("cycles:shading_system")};
  return keys.count(key) != 0;
}

}  // namespace

HdHouCyclesDelegate::HdHouCyclesDelegate(HdRenderSettingsMap const &authored, const char *variant)
    : HdHouCyclesDelegate(authored, withVariantDefaults(authored, variant))
{
}

HdHouCyclesDelegate::HdHouCyclesDelegate(HdRenderSettingsMap const &authored, HdRenderSettingsMap const &settings)
    : HdRenderDelegate(settings),
      _session(makeSession(settings)),
      _resourceRegistry(std::make_shared<HdResourceRegistry>())
{
  for (auto const &setting : settings) {
    if (!isCreationSetting(setting.first)) {  // those are only read when the session is created
      SetRenderSetting(setting.first, setting.second);
      // A variant's default gives way to whatever comes later, under any name: settings also arrive after creation
      if (authored.count(setting.first) == 0) {
        _session->settings().makeDefault(setting.first);
      }
    }
  }
}

HdHouCyclesDelegate::~HdHouCyclesDelegate() = default;

const TfTokenVector &HdHouCyclesDelegate::GetSupportedRprimTypes() const
{
  static const TfTokenVector types = [] {
    TfTokenVector t = {HdPrimTypeTokens->mesh, HdPrimTypeTokens->basisCurves,
                     HdPrimTypeTokens->points, HdPrimTypeTokens->volume,
                     HdPrimTypeTokens->nurbsPatch, HdPrimTypeTokens->nurbsCurves};
    t.insert(t.end(), HdHouCyclesImplicit::supportedTypes().begin(), HdHouCyclesImplicit::supportedTypes().end());
    t.push_back(HdHouCyclesSkyAtmosphere::type());  // Karma's Sky Atmosphere: no geometry, it becomes the world
    return t;
  }();
  return types;
}

const TfTokenVector &HdHouCyclesDelegate::GetSupportedSprimTypes() const
{
  static const TfTokenVector types = [] {
    // extComputation: UsdSkel skinning in Hydra (mesh.cpp evaluates the computed points on the CPU)
    TfTokenVector t = {HdPrimTypeTokens->camera, HdPrimTypeTokens->material, HdPrimTypeTokens->extComputation};
    t.insert(t.end(), HdHouCyclesLight::supportedTypes().begin(), HdHouCyclesLight::supportedTypes().end());
    return t;
  }();
  return types;
}

const TfTokenVector &HdHouCyclesDelegate::GetSupportedBprimTypes() const
{
  static const TfTokenVector types = [] {
    TfTokenVector t = {HdPrimTypeTokens->renderBuffer};
    t.insert(t.end(), HdHouCyclesField::supportedTypes().begin(), HdHouCyclesField::supportedTypes().end());
    return t;
  }();
  return types;
}

TfTokenVector HdHouCyclesDelegate::GetMaterialRenderContexts() const
{
  // Native Cycles networks first (outputs:cycles:surface, M4b), then Karma's, MaterialX and the universal (UsdPreviewSurface)
  // one: Karma prefers kma over mtlx and universal (measured, a material with all three). Hydra hands over the first context
  // with any output, so universal outputs that are only AOVs (the Material Library's `outputs:pyro_fire` beside
  // `outputs:kma:volume`) must not come before kma
  return {TfToken("cycles"), TfToken("kma"), TfToken("mtlx"), TfToken()};
}

HdResourceRegistrySharedPtr HdHouCyclesDelegate::GetResourceRegistry() const
{
  return _resourceRegistry;
}

HdRenderParam *HdHouCyclesDelegate::GetRenderParam() const
{
  return _session.get();
}

HdRenderPassSharedPtr HdHouCyclesDelegate::CreateRenderPass(HdRenderIndex *index,
                                                            HdRprimCollection const &collection)
{
  return HdRenderPassSharedPtr(new HdHouCyclesRenderPass(index, collection, _session.get()));
}

HdInstancer *HdHouCyclesDelegate::CreateInstancer(HdSceneDelegate *delegate, SdfPath const &id)
{
  return new HdHouCyclesInstancer(delegate, id);
}

void HdHouCyclesDelegate::DestroyInstancer(HdInstancer *instancer)
{
  delete instancer;
}

HdRprim *HdHouCyclesDelegate::CreateRprim(TfToken const &typeId, SdfPath const &rprimId)
{
  if (typeId == HdPrimTypeTokens->mesh) {
    return new HdHouCyclesMesh(rprimId);
  }
  if (typeId == HdPrimTypeTokens->basisCurves) {
    return new HdHouCyclesCurves(rprimId);
  }
  if (typeId == HdPrimTypeTokens->nurbsCurves) {
    return new HdHouCyclesCurves(rprimId, true);
  }
  if (typeId == HdPrimTypeTokens->nurbsPatch) {
    return new HdHouCyclesNurbsPatch(rprimId);
  }
  if (typeId == HdPrimTypeTokens->points) {
    return new HdHouCyclesPoints(rprimId);
  }
  if (typeId == HdPrimTypeTokens->volume) {
    return new HdHouCyclesVolume(rprimId);
  }
  if (HdHouCyclesImplicit::isImplicitType(typeId)) {
    return new HdHouCyclesImplicit(rprimId, typeId);
  }
  if (typeId == HdHouCyclesSkyAtmosphere::type()) {
    return new HdHouCyclesSkyAtmosphere(rprimId);
  }
  TF_CODING_ERROR("Unsupported rprim type %s", typeId.GetText());
  return nullptr;
}

void HdHouCyclesDelegate::DestroyRprim(HdRprim *rPrim)
{
  delete rPrim;
}

HdSprim *HdHouCyclesDelegate::CreateSprim(TfToken const &typeId, SdfPath const &sprimId)
{
  if (typeId == HdPrimTypeTokens->camera) {
    return new HdHouCyclesCamera(sprimId);
  }
  if (typeId == HdPrimTypeTokens->material) {
    return new HdHouCyclesMaterial(sprimId);
  }
  if (typeId == HdPrimTypeTokens->extComputation) {
    return new HdExtComputation(sprimId);
  }
  for (TfToken const &light : HdHouCyclesLight::supportedTypes()) {
    if (typeId == light) {
      return new HdHouCyclesLight(sprimId, typeId);
    }
  }
  TF_CODING_ERROR("Unsupported sprim type %s", typeId.GetText());
  return nullptr;
}

HdSprim *HdHouCyclesDelegate::CreateFallbackSprim(TfToken const &typeId)
{
  return CreateSprim(typeId, SdfPath::EmptyPath());
}

void HdHouCyclesDelegate::DestroySprim(HdSprim *sprim)
{
  delete sprim;
}

HdBprim *HdHouCyclesDelegate::CreateBprim(TfToken const &typeId, SdfPath const &bprimId)
{
  if (typeId == HdPrimTypeTokens->renderBuffer) {
    return new HdHouCyclesRenderBuffer(bprimId);
  }
  for (TfToken const &field : HdHouCyclesField::supportedTypes()) {
    if (typeId == field) {
      return new HdHouCyclesField(bprimId, typeId);
    }
  }
  TF_CODING_ERROR("Unsupported bprim type %s", typeId.GetText());
  return nullptr;
}

HdBprim *HdHouCyclesDelegate::CreateFallbackBprim(TfToken const &typeId)
{
  return CreateBprim(typeId, SdfPath::EmptyPath());
}

void HdHouCyclesDelegate::DestroyBprim(HdBprim *bprim)
{
  delete bprim;
}

void HdHouCyclesDelegate::CommitResources(HdChangeTracker *)
{
  _session->updateScene();
}

HdAovDescriptor HdHouCyclesDelegate::GetDefaultAovDescriptor(TfToken const &name) const
{
  if (name == HdAovTokens->color) {
    return HdAovDescriptor(HdFormatFloat32Vec4, false, VtValue(GfVec4f(0.0f)));
  }
  if (name == HdAovTokens->depth) {
    return HdAovDescriptor(HdFormatFloat32, false, VtValue(1.0f));
  }
  if (name == HdAovTokens->normal) {
    return HdAovDescriptor(HdFormatFloat32Vec3, false, VtValue(GfVec3f(0.0f)));
  }
  if (name == HdAovTokens->primId) {
    return HdAovDescriptor(HdFormatInt32, false, VtValue(-1));
  }
  return HdAovDescriptor();
}

void HdHouCyclesDelegate::SetRenderSetting(TfToken const &key, VtValue const &value)
{
  static const bool logSettings = std::getenv("HD_HOUCYCLES_LOG_SETTINGS") != nullptr;
  if (logSettings) {
    fprintf(stderr, "[hdHouCycles] render setting %s = %s\n", key.GetText(), TfStringify(value).c_str());
  }

  // Karma's default geometry settings: objects read them (the global ones among them are also settings below)
  bool defaultsChanged = false;
  _session->objectDefaults().set(key, value, &defaultsChanged);
  if (defaultsChanged) {
    _session->markObjectDefaultsChanged();
  }

  if (key == _tokens->stageMetersPerUnit) {
    _session->setMetersPerUnit(
        VtValue::Cast<double>(value).GetWithDefault(_session->metersPerUnit()));
  }
  else if (key == _tokens->disableMotionBlur || key == _tokens->karmaImageBlur ||
           key == _tokens->instantaneousShutter || key == _tokens->shutterOpen ||
           key == _tokens->shutterClose || key == _tokens->fps || key == _tokens->karmaMotion)
  {
    HdHouCyclesSession::CameraSettings &camera = _session->cameraSettings();
    const HdHouCyclesSession::CameraSettings before = camera;
    if (key == _tokens->disableMotionBlur) {
      camera.motionBlur = !VtValue::Cast<bool>(value).GetWithDefault(false);
    }
    else if (key == _tokens->karmaImageBlur) {
      camera.motionBlur = VtValue::Cast<bool>(value).GetWithDefault(true);
    }
    else if (key == _tokens->instantaneousShutter) {
      camera.instantaneousShutter = VtValue::Cast<bool>(value).GetWithDefault(false);
    }
    else if (key == _tokens->shutterOpen) {
      camera.shutterOpen = VtValue::Cast<double>(value).GetWithDefault(0.0);
      camera.shutterFromSettings = true;
    }
    else if (key == _tokens->shutterClose) {
      camera.shutterClose = VtValue::Cast<double>(value).GetWithDefault(0.0);
      camera.shutterFromSettings = true;
    }
    else if (key == _tokens->karmaMotion) {
      camera.karmaMotion = VtValue::Cast<bool>(value).GetWithDefault(true);
    }
    else {
      camera.fps = VtValue::Cast<double>(value).GetWithDefault(24.0);
    }
    if (camera.motionBlur != before.motionBlur || camera.fps != before.fps || camera.karmaMotion != before.karmaMotion ||
        camera.instantaneousShutter != before.instantaneousShutter ||
        camera.shutterOpen != before.shutterOpen || camera.shutterClose != before.shutterClose)
    {
      _session->markSampledSettingsChanged();
    }
  }
  else if (key == _tokens->disableDepthOfField) {
    _session->cameraSettings().depthOfField = !VtValue::Cast<bool>(value).GetWithDefault(false);
  }
  else if (key == _tokens->aspectRatioConformPolicy) {
    // husk hands over a projection already conformed with the default policy: the camera conforms its own
    const VtValue name = VtValue::Cast<TfToken>(value);
    _session->cameraSettings().conformPolicy = name.IsHolding<TfToken>() ? name.UncheckedGet<TfToken>() :
                                                                           TfToken("expandAperture");
  }
  else if (key == _tokens->dataWindowNDC) {
    _session->cameraSettings().dataWindowNDC =
        VtValue::Cast<GfVec4d>(value).GetWithDefault(GfVec4d(0, 0, 1, 1));
  }
  else if (TfStringStartsWith(key.GetString(), "cycles:camera:")) {
    _session->cameraSettings().lens[key] = value;
  }
  else if (isCreationSetting(key)) {
    return;  // device, threads, tiles and texture cache cannot change under a running session
  }
  else if (!_session->settings().set(key, value) && !defaultsChanged) {
    return;  // unknown settings are ignored (and do not restart the render)
  }

  HdRenderDelegate::SetRenderSetting(key, value);
}

VtDictionary HdHouCyclesDelegate::GetRenderStats() const
{
  return _session->renderStats();
}

VtValue HdHouCyclesDelegate::GetRenderSetting(TfToken const &key) const
{
  if (key == _tokens->stageMetersPerUnit) {
    return VtValue(_session->metersPerUnit());
  }
  if (key == _tokens->motionResyncs) {
    return VtValue(double(_session->motionResyncs()));
  }
  // A sample count that was set reaches the session at the next restart, so the session is only
  // the answer when none was
  const VtValue stored = HdRenderDelegate::GetRenderSetting(key);
  if (stored.IsEmpty() && (key == _tokens->samples || key == _tokens->cyclesSamples)) {
    return VtValue(_session->session()->params.samples);
  }
  return stored;
}

PXR_NAMESPACE_CLOSE_SCOPE
