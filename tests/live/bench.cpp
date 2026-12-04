// Live-edit test bench: a ctypes module for hython that renders a USD stage with the delegate
// through an HdRenderIndex, so a script can edit the stage between renders and read pixels back.
// husk only renders one state of a stage; this reaches the Sync paths after the first render.
#include <pxr/base/gf/vec3i.h>
#include <pxr/base/tf/token.h>
#include <pxr/base/work/loops.h>
#include <pxr/imaging/cameraUtil/framing.h>
#include <pxr/imaging/hd/camera.h>
#include <pxr/imaging/hd/engine.h>
#include <pxr/imaging/hd/renderBuffer.h>
#include <pxr/imaging/hd/renderDelegate.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/renderPass.h>
#include <pxr/imaging/hd/renderPassState.h>
#include <pxr/imaging/hd/rendererPluginRegistry.h>
#include <pxr/imaging/hd/pluginRenderDelegateUniqueHandle.h>
#include <pxr/imaging/hd/rprimCollection.h>
#include <pxr/imaging/hd/task.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/usd/usd/stage.h>
#include <pxr/usd/usd/stageCache.h>
#include <pxr/usd/usdUtils/stageCache.h>
#include <pxr/usdImaging/usdImaging/sceneIndices.h>
#include <pxr/usdImaging/usdImaging/stageSceneIndex.h>

#include <chrono>
#include <memory>
#include <thread>

PXR_NAMESPACE_USING_DIRECTIVE

namespace {

class RenderTask final : public HdTask {
 public:
  RenderTask(SdfPath const &id, HdRenderPassSharedPtr pass, HdRenderPassStateSharedPtr state,
             SdfPath const &camera)
      : HdTask(id), _pass(pass), _state(state), _camera(camera)
  {
  }
  void Sync(HdSceneDelegate *, HdTaskContext *, HdDirtyBits *bits) override
  {
    _pass->Sync();
    *bits = HdChangeTracker::Clean;
  }
  void Prepare(HdTaskContext *, HdRenderIndex *index) override
  {
    _state->SetCamera(static_cast<HdCamera const *>(index->GetSprim(HdTokens->camera, _camera)));
  }
  void Execute(HdTaskContext *) override { _pass->Execute(_state, _tags); }
  void setPass(HdRenderPassSharedPtr pass) { _pass = pass; }
  TfTokenVector const &GetRenderTags() const override { return _tags; }

 private:
  HdRenderPassSharedPtr _pass;
  HdRenderPassStateSharedPtr _state;
  SdfPath _camera;
  TfTokenVector _tags{HdRenderTagTokens->geometry, HdRenderTagTokens->render};
};

struct Bench {
  UsdStageRefPtr stage;
  HdPluginRenderDelegateUniqueHandle renderDelegate;
  std::unique_ptr<HdRenderIndex> index;
  UsdImagingSceneIndices scene;
  HdRenderPassSharedPtr pass;
  HdRenderPassStateSharedPtr state;
  HdRenderBuffer *buffer = nullptr;
  HdRenderBuffer *aov = nullptr;  // optional second output
  HdFormat aovFormat = HdFormatInvalid;
  TfToken aovName;
  std::shared_ptr<RenderTask> task;
  HdEngine engine;
  int width = 0, height = 0;

  void frame()
  {
    HdTaskSharedPtrVector tasks{task};
    engine.Execute(index.get(), &tasks);
  }
  ~Bench()
  {
    task.reset();
    pass.reset();
    state.reset();
    if (index && scene.finalSceneIndex) {
      index->RemoveSceneIndex(scene.finalSceneIndex);
    }
    scene = UsdImagingSceneIndices();
    for (HdRenderBuffer *b : {buffer, aov}) {
      if (b) {
        b->Finalize(renderDelegate->GetRenderParam());
        renderDelegate->DestroyBprim(b);
      }
    }
    index.reset();
  }
};

void bindBuffer(Bench *b)
{
  HdRenderPassAovBinding binding;
  binding.aovName = HdAovTokens->color;
  binding.renderBuffer = b->buffer;
  binding.clearValue = VtValue(GfVec4f(0.f));
  HdRenderPassAovBindingVector bindings = {binding};
  if (b->aov) {
    HdRenderPassAovBinding second;
    second.aovName = b->aovName;
    second.renderBuffer = b->aov;
    second.clearValue = VtValue(0);
    bindings.push_back(second);
  }
  b->state->SetAovBindings(bindings);
  b->state->SetFraming(CameraUtilFraming(GfRect2i(GfVec2i(0), b->width, b->height)));
}

}  // namespace

extern "C" {

__attribute__((visibility("default"))) void *bench_create(long stageId, char const *plugin,
                                                          char const *camera, int width, int height,
                                                          int samples, double metersPerUnit)
{
  UsdStageRefPtr stage = UsdUtilsStageCache::Get().Find(UsdStageCache::Id::FromLongInt(stageId));
  if (!stage) {
    return nullptr;
  }
  auto b = std::make_unique<Bench>();
  b->stage = stage;
  b->width = width;
  b->height = height;
  HdRenderSettingsMap settings;
  settings[TfToken("samples")] = VtValue(samples);
  settings[TfToken("stageMetersPerUnit")] = VtValue(metersPerUnit);
  b->renderDelegate = HdRendererPluginRegistry::GetInstance().CreateRenderDelegate(TfToken(plugin), settings);
  if (!b->renderDelegate) {
    return nullptr;
  }
  b->index.reset(HdRenderIndex::New(b->renderDelegate.Get(), {}));
  // The same pipeline husk and usdview run on Houdini 21 and 22
  UsdImagingCreateSceneIndicesInfo info;
  b->scene = UsdImagingCreateSceneIndices(info);
  b->scene.stageSceneIndex->SetStage(stage);
  b->scene.stageSceneIndex->SetTime(UsdTimeCode::Default());
  b->index->InsertSceneIndex(b->scene.finalSceneIndex, SdfPath::AbsoluteRootPath());

  HdRprimCollection collection(HdTokens->geometry, HdReprSelector(HdReprTokens->hull));
  b->pass = b->renderDelegate->CreateRenderPass(b->index.get(), collection);
  b->state = b->renderDelegate->CreateRenderPassState();
  b->buffer = static_cast<HdRenderBuffer *>(
      b->renderDelegate->CreateBprim(HdPrimTypeTokens->renderBuffer, SdfPath("/__benchBuffer")));
  b->buffer->Allocate(GfVec3i(width, height, 1), HdFormatFloat32Vec4, false);
  bindBuffer(b.get());
  b->task = std::make_shared<RenderTask>(SdfPath("/__benchTask"), b->pass, b->state, SdfPath(camera));
  return b.release();
}

/// Applies pending stage edits at `time` (NaN = default time) and renders until the pass converges
/// or `timeout` seconds pass. Returns 1 if it converged.
__attribute__((visibility("default"))) int bench_render(void *handle, double time, double timeout)
{
  auto *b = static_cast<Bench *>(handle);
  b->scene.stageSceneIndex->ApplyPendingUpdates();
  b->scene.stageSceneIndex->SetTime(time != time ? UsdTimeCode::Default() : UsdTimeCode(time));
  const auto start = std::chrono::steady_clock::now();
  bool first = true;
  while (true) {
    b->frame();
    if (!first && b->pass->IsConverged()) {
      return 1;
    }
    first = false;
    if (std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count() > timeout) {
      return 0;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(5));
  }
}

/// One Execute only: stage edits reach a render that is still running.
__attribute__((visibility("default"))) void bench_tick(void *handle, double time)
{
  auto *b = static_cast<Bench *>(handle);
  b->scene.stageSceneIndex->ApplyPendingUpdates();
  b->scene.stageSceneIndex->SetTime(time != time ? UsdTimeCode::Default() : UsdTimeCode(time));
  b->frame();
}

/// Whether the render pass reports the image as converged (what makes a viewport stop refreshing).
__attribute__((visibility("default"))) int bench_converged(void *handle)
{
  return static_cast<Bench *>(handle)->pass->IsConverged() ? 1 : 0;
}

__attribute__((visibility("default"))) void bench_resize(void *handle, int width, int height)
{
  auto *b = static_cast<Bench *>(handle);
  b->width = width;
  b->height = height;
  b->buffer->Allocate(GfVec3i(width, height, 1), HdFormatFloat32Vec4, false);
  bindBuffer(b);
}

__attribute__((visibility("default"))) void bench_setting(void *handle, char const *name, double value)
{
  static_cast<Bench *>(handle)->renderDelegate->SetRenderSetting(TfToken(name), VtValue(value));
}

__attribute__((visibility("default"))) double bench_get_setting(void *handle, char const *name)
{
  const VtValue value = static_cast<Bench *>(handle)->renderDelegate->GetRenderSetting(TfToken(name));
  return VtValue::Cast<double>(value).GetWithDefault(-1.0);
}

/// Replaces the render pass the way a client does: the new one exists before the old one dies.
__attribute__((visibility("default"))) void bench_new_pass(void *handle)
{
  auto *b = static_cast<Bench *>(handle);
  HdRprimCollection collection(HdTokens->geometry, HdReprSelector(HdReprTokens->hull));
  b->pass = b->renderDelegate->CreateRenderPass(b->index.get(), collection);
  b->task->setPass(b->pass);
}

/// Adds a second output: `name` = "primId" (int32) or "depth" (float32).
__attribute__((visibility("default"))) void bench_aov(void *handle, char const *name)
{
  auto *b = static_cast<Bench *>(handle);
  b->aovName = TfToken(name);
  b->aovFormat = b->aovName == HdAovTokens->primId ? HdFormatInt32 : HdFormatFloat32;
  b->aov = static_cast<HdRenderBuffer *>(
      b->renderDelegate->CreateBprim(HdPrimTypeTokens->renderBuffer, SdfPath("/__benchAov")));
  b->aov->Allocate(GfVec3i(b->width, b->height, 1), b->aovFormat, false);
  bindBuffer(b);
}

__attribute__((visibility("default"))) float bench_aov_pixel(void *handle, int x, int y)
{
  auto *b = static_cast<Bench *>(handle);
  void *data = b->aov->Map();
  const size_t i = size_t(y) * b->width + x;
  const float value = b->aovFormat == HdFormatInt32 ? float(static_cast<int32_t const *>(data)[i]) :
                                                      static_cast<float const *>(data)[i];
  b->aov->Unmap();
  return value;
}

__attribute__((visibility("default"))) void bench_pixel(void *handle, int x, int y, float *rgba)
{
  auto *b = static_cast<Bench *>(handle);
  auto const *data = static_cast<float const *>(b->buffer->Map());
  for (int c = 0; c < 4; c++) {
    rgba[c] = data[(size_t(y) * b->width + x) * 4 + c];
  }
  b->buffer->Unmap();
}

__attribute__((visibility("default"))) void bench_destroy(void *handle)
{
  delete static_cast<Bench *>(handle);
}
}
