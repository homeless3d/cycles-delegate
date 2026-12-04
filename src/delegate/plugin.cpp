#include "delegate/renderDelegate.h"

#include "util/path.h"

#include <pxr/base/arch/fileSystem.h>
#include <pxr/base/plug/plugin.h>
#include <pxr/base/plug/thisPlugin.h>
#include <pxr/imaging/hd/rendererPlugin.h>
#include <pxr/imaging/hd/dataSourceTypeDefs.h>
#include <pxr/imaging/hd/overlayContainerDataSource.h>
#include <pxr/imaging/hd/retainedDataSource.h>
#include <pxr/imaging/hd/rendererPluginRegistry.h>
#include <pxr/imaging/hd/sceneIndexPluginRegistry.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/imaging/hdsi/lightLinkingSceneIndex.h>

#include <mutex>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// Hydra 2 does not compute light linking categories on its own: this scene index discovers the
/// collections on lights and assigns the categories the delegate reads through GetCategories().
HdSceneIndexBaseRefPtr appendLightLinking(std::string const &,
                                          HdSceneIndexBaseRefPtr const &input,
                                          HdContainerDataSourceHandle const &)
{
  auto tokens = [](TfTokenVector const &v) {
    return HdRetainedTypedSampledDataSource<VtArray<TfToken>>::New(VtArray<TfToken>(v.begin(), v.end()));
  };
  TfTokenVector lights = {HdPrimTypeTokens->domeLight,
                          HdPrimTypeTokens->distantLight,
                          HdPrimTypeTokens->diskLight,
                          HdPrimTypeTokens->rectLight,
                          HdPrimTypeTokens->sphereLight,
                          HdPrimTypeTokens->cylinderLight,
                          TfToken("light")};
  TfTokenVector geometry = {HdPrimTypeTokens->mesh,
                            HdPrimTypeTokens->basisCurves,
                            HdPrimTypeTokens->points,
                            HdPrimTypeTokens->sphere,
                            HdPrimTypeTokens->cube,
                            HdPrimTypeTokens->cone,
                            HdPrimTypeTokens->cylinder,
                            HdPrimTypeTokens->capsule,
                            HdPrimTypeTokens->plane};
  return HdsiLightLinkingSceneIndex::New(
      input,
      HdRetainedContainerDataSource::New(HdsiLightLinkingSceneIndexTokens->lightPrimTypes,
                                         tokens(lights),
                                         HdsiLightLinkingSceneIndexTokens->geometryPrimTypes,
                                         tokens(geometry)));
}

}  // namespace

/// One library, two entries in the renderer menu (as Karma CPU and XPU): the only difference is which defaults the
/// delegate starts from. The type names below are the renderer ids, and the display names of plugInfo.json name the
/// renderer for the scene index registry.
class HdHouCyclesPluginBase : public HdRendererPlugin {
 public:
  explicit HdHouCyclesPluginBase(const char *variant) : _variant(variant)
  {
    const PlugPluginPtr plugin = PLUG_THIS_PLUGIN;
    ccl::path_init(ArchAbsPath(plugin->GetResourcePath()) + "/cycles");

    static std::once_flag registered;
    std::call_once(registered, [] {
      for (const char *renderer : {"Cycles CPU", "Cycles GPU"}) {
        HdSceneIndexPluginRegistry::GetInstance().RegisterSceneIndexForRenderer(
            renderer, appendLightLinking, nullptr, 0, HdSceneIndexPluginRegistry::InsertionOrderAtEnd);
      }
    });
  }

  HdRenderDelegate *CreateRenderDelegate() override { return CreateRenderDelegate({}); }

  HdRenderDelegate *CreateRenderDelegate(HdRenderSettingsMap const &settings) override
  {
    return new HdHouCyclesDelegate(settings, _variant);
  }

  void DeleteRenderDelegate(HdRenderDelegate *delegate) override { delete delegate; }

#if PXR_VERSION >= 2600
  bool IsSupported(HdRendererCreateArgs const &, std::string *) const override { return true; }
#else
  bool IsSupported(bool /*gpuEnabled*/) const override { return true; }
#endif

 private:
  const char *_variant;
};

class HdHouCyclesPlugin final : public HdHouCyclesPluginBase {
 public:
  HdHouCyclesPlugin() : HdHouCyclesPluginBase("HdHouCyclesPlugin") {}
};

class HdHouCyclesGPUPlugin final : public HdHouCyclesPluginBase {
 public:
  HdHouCyclesGPUPlugin() : HdHouCyclesPluginBase("HdHouCyclesGPUPlugin") {}
};

TF_REGISTRY_FUNCTION(TfType)
{
  HdRendererPluginRegistry::Define<HdHouCyclesPlugin>();
  HdRendererPluginRegistry::Define<HdHouCyclesGPUPlugin>();
}

PXR_NAMESPACE_CLOSE_SCOPE
