#pragma once

#include <pxr/imaging/hd/renderDelegate.h>

#include <memory>

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;

class HdHouCyclesDelegate final : public HdRenderDelegate {
 public:
  /// `variant` is the id of the renderer plugin: its defaults fill in the settings that were not authored
  HdHouCyclesDelegate(HdRenderSettingsMap const &authored, const char *variant);
  ~HdHouCyclesDelegate() override;

  const TfTokenVector &GetSupportedRprimTypes() const override;
  const TfTokenVector &GetSupportedSprimTypes() const override;
  const TfTokenVector &GetSupportedBprimTypes() const override;
  TfTokenVector GetMaterialRenderContexts() const override;
  HdResourceRegistrySharedPtr GetResourceRegistry() const override;
  HdRenderParam *GetRenderParam() const override;

  HdRenderPassSharedPtr CreateRenderPass(HdRenderIndex *index,
                                         HdRprimCollection const &collection) override;

  HdInstancer *CreateInstancer(HdSceneDelegate *delegate, SdfPath const &id) override;
  void DestroyInstancer(HdInstancer *instancer) override;

  HdRprim *CreateRprim(TfToken const &typeId, SdfPath const &rprimId) override;
  void DestroyRprim(HdRprim *rPrim) override;
  HdSprim *CreateSprim(TfToken const &typeId, SdfPath const &sprimId) override;
  HdSprim *CreateFallbackSprim(TfToken const &typeId) override;
  void DestroySprim(HdSprim *sprim) override;
  HdBprim *CreateBprim(TfToken const &typeId, SdfPath const &bprimId) override;
  HdBprim *CreateFallbackBprim(TfToken const &typeId) override;
  void DestroyBprim(HdBprim *bprim) override;

  void CommitResources(HdChangeTracker *tracker) override;
  HdAovDescriptor GetDefaultAovDescriptor(TfToken const &name) const override;

  void SetRenderSetting(TfToken const &key, VtValue const &value) override;
  VtValue GetRenderSetting(TfToken const &key) const override;
  VtDictionary GetRenderStats() const override;

 private:
  HdHouCyclesDelegate(HdRenderSettingsMap const &authored, HdRenderSettingsMap const &settings);

  std::unique_ptr<HdHouCyclesSession> _session;
  HdResourceRegistrySharedPtr _resourceRegistry;
};

PXR_NAMESPACE_CLOSE_SCOPE
