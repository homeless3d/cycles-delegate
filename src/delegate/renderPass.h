#pragma once

#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/gf/vec2i.h>
#include <pxr/imaging/hd/renderPass.h>

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;

class HdHouCyclesRenderPass final : public HdRenderPass {
 public:
  HdHouCyclesRenderPass(HdRenderIndex *index,
                        HdRprimCollection const &collection,
                        HdHouCyclesSession *session);
  ~HdHouCyclesRenderPass() override;

  bool IsConverged() const override;

 protected:
  void _Execute(HdRenderPassStateSharedPtr const &renderPassState,
                TfTokenVector const &renderTags) override;
  void _MarkCollectionDirty() override {}

 private:
  void _resetConverged();

  HdHouCyclesSession *_session;
  unsigned _lastSettingsVersion = ~0u;
  unsigned _lastRenderTagVersion = ~0u;
  /// Number of Execute calls in a row in which the view moved (two or more is a drag, not a new frame).
  int _viewMoves = 0;
  GfMatrix4d _lastView{0.0}, _lastProjection{0.0};  // of the last Execute
  GfMatrix4d _appliedView{0.0}, _appliedProjection{0.0};  // of the last camera given to Cycles
  GfVec2i _appliedSize{0, 0};
  bool _tagsPending = false;
};

PXR_NAMESPACE_CLOSE_SCOPE
