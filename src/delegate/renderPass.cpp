#include "delegate/renderPass.h"
#include "delegate/camera.h"
#include "delegate/light.h"
#include "delegate/outputDriver.h"
#include "delegate/renderBuffer.h"
#include "delegate/session.h"

#include "scene/camera.h"
#include "scene/integrator.h"
#include "scene/scene.h"
#include "session/buffers.h"
#include "session/session.h"

#include <pxr/imaging/hd/changeTracker.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/tokens.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <pxr/imaging/hd/renderPassState.h>

PXR_NAMESPACE_OPEN_SCOPE

HdHouCyclesRenderPass::HdHouCyclesRenderPass(HdRenderIndex *index,
                                             HdRprimCollection const &collection,
                                             HdHouCyclesSession *session)
    : HdRenderPass(index, collection), _session(session)
{
  _session->addRenderPass(std::make_unique<HdHouCyclesOutputDriver>(_session));
}

HdHouCyclesRenderPass::~HdHouCyclesRenderPass()
{
  _session->removeRenderPass();
}

bool HdHouCyclesRenderPass::IsConverged() const
{
  for (HdRenderPassAovBinding const &binding : _session->aovBindings()) {
    if (binding.renderBuffer && !binding.renderBuffer->IsConverged()) {
      return false;
    }
  }
  return true;
}

void HdHouCyclesRenderPass::_resetConverged()
{
  _session->setTileWritten(false);
  for (HdRenderPassAovBinding const &binding : _session->aovBindings()) {
    if (auto *buffer = static_cast<HdHouCyclesRenderBuffer *>(binding.renderBuffer)) {
      buffer->SetConverged(false);
    }
  }
}

void HdHouCyclesRenderPass::_Execute(HdRenderPassStateSharedPtr const &renderPassState,
                                     TfTokenVector const &renderTags)
{
  ccl::Session *session = _session->session();
  ccl::Scene *scene = _session->scene();
  const unsigned settingsVersion = GetRenderIndex()->GetRenderDelegate()->GetRenderSettingsVersion();

  if (session->progress.get_cancel()) {
    if (_session->isRenderFinished()) {  // a device error: the render is over, say so or husk waits for ever
      for (HdRenderPassAovBinding const &binding : _session->aovBindings()) {
        if (auto *buffer = static_cast<HdHouCyclesRenderBuffer *>(binding.renderBuffer)) {
          buffer->SetConverged(true);
        }
      }
    }
    return;  // cannot continue without recreating the session
  }

  if (auto const *camera = dynamic_cast<HdHouCyclesCamera const *>(renderPassState->GetCamera())) {
    _session->setCameraShutter(camera->GetShutterOpen(), camera->GetShutterClose());
  }

  // Prims keep what they read from these
  HdRenderIndex *const index = GetRenderIndex();
  bool unitsChanged = false;
  if (_session->takeSampledSettingsChanged(&unitsChanged)) {
    _session->resyncGeometry(*index, HdChangeTracker::DirtyTransform | HdChangeTracker::DirtyPoints | HdChangeTracker::DirtyPrimvar,
                             !unitsChanged);
    for (TfToken const &type : HdHouCyclesLight::supportedTypes()) {
      for (SdfPath const &id : index->GetSprimSubtree(type, SdfPath::AbsoluteRootPath())) {
        static_cast<HdHouCyclesLight *>(index->GetSprim(type, id))->resync(_session);
      }
    }
    for (SdfPath const &id : index->GetSprimSubtree(HdPrimTypeTokens->camera, SdfPath::AbsoluteRootPath())) {
      static_cast<HdHouCyclesCamera *>(index->GetSprim(HdPrimTypeTokens->camera, id))->resync(_session);
    }
  }
  if (_session->takeObjectDefaultsChanged()) {
    _session->resyncGeometry(*index, HdChangeTracker::DirtyPrimvar | HdChangeTracker::DirtyMaterialId |
                                         HdChangeTracker::DirtyInstancer | HdChangeTracker::DirtyPoints);
  }
  // Lights in instances: Hydra synced them before the instancers, so their copies are placed now
  for (TfToken const &type : HdHouCyclesLight::supportedTypes()) {
    for (SdfPath const &id : index->GetSprimSubtree(type, SdfPath::AbsoluteRootPath())) {
      static_cast<HdHouCyclesLight *>(index->GetSprim(type, id))->syncInstances(_session);
    }
  }
  std::set<SdfPath> changedMaterials;
  if (_session->takeMaterialsChanged(&changedMaterials)) {
    _session->resyncGeometry(*index, HdChangeTracker::DirtyMaterialId, false, changedMaterials.empty() ? nullptr : &changedMaterials);
  }

  const GfMatrix4d view = renderPassState->GetWorldToViewMatrix();
  const GfMatrix4d projection = renderPassState->GetProjectionMatrix();
  // A camera dragged in a viewport moves on every frame. Restarting each time would cancel every render before
  // its first samples (the image would freeze until the camera stops), so a move waits for the image of
  // the previous one, and the drag renders with fewer pixels so that those images come often
  _viewMoves = view != _lastView || projection != _lastProjection ? _viewMoves + 1 : 0;
  _lastView = view;
  _lastProjection = projection;
  const bool viewPending = view != _appliedView || projection != _appliedProjection;
  const bool waiting = viewPending && _session->waitingForResult();

  // Geometry that faces the camera (point discs, flat ribbons) is rebuilt when the view moves
  if (!waiting && _session->setView(view, projection)) {
    _session->resyncViewDependent(*index);
  }
  _session->resyncFields(*index);

  bool restarted = false;
  bool geometryAovsChanged = false;

  // Prims sync with the scene locked; skip this round if they are still at it
  if (scene->mutex.try_lock()) {
    bool tagsChanged = _session->setRenderTags(renderTags);
    // Karma's Sky Atmosphere depends on the camera's altitude, known only now
    tagsChanged |= _session->updateSkyAtmosphere();
    const unsigned renderTagVersion = GetRenderIndex()->GetChangeTracker().GetRenderTagVersion();
    if (renderTagVersion != _lastRenderTagVersion) {
      _lastRenderTagVersion = renderTagVersion;
      tagsChanged |= _session->refreshRenderTags(*GetRenderIndex());
    }
    _tagsPending |= tagsChanged;

    HdRenderPassAovBindingVector const &bindings = renderPassState->GetAovBindings();
    if (_session->aovBindings() != bindings) {
      _session->syncAovBindings(bindings);
      if (_session->takePrimvarAovsChanged()) {
        _session->rebuildMaterialsForAovs(*index);
      }
      geometryAovsChanged = _session->takeGeometryAovsChanged();
    }
    const bool defaultSurfaceChanged = _session->takeDefaultSurfaceChanged();
    if (_session->takeCausticsChanged() || defaultSurfaceChanged) {
      _session->rebuildMaterialsForAovs(*index);
    }

    CameraUtilFraming framing = renderPassState->GetFraming();
    if (!framing.IsValid()) {
      const GfVec4f vp = renderPassState->GetViewport();
      framing = CameraUtilFraming(GfRect2i(GfVec2i(0), int(vp[2]), int(vp[3])));
    }

    const GfVec4d ndc = _session->cameraSettings().dataWindowNDC;
    const GfVec2i size(framing.dataWindow.GetWidth(), framing.dataWindow.GetHeight());
    // Anything else that needs a restart does not wait for the image of the last one
    const bool hold = waiting && !_tagsPending && size == _appliedSize && settingsVersion == _lastSettingsVersion;
    if (!hold) {
      // Fewer pixels while the view keeps moving, as many as give an image about every 50 ms. Not for a crop
      // window, and not for a single move: husk moves the camera once a frame
      int scale = 1;
      if (_viewMoves >= 2 && ndc == GfVec4d(0, 0, 1, 1)) {
        scale = _session->navigationScale();
        const double seconds = _session->firstResultSeconds();
        if (seconds > 0.0) {
          const double wanted = scale * std::sqrt(seconds / 0.05);
          if (wanted > 1.4 * scale || wanted < 0.7 * scale) {
            scale = std::clamp(int(std::lround(wanted)), 1, 16);
          }
        }
      }
      if (scale != _session->navigationScale()) {
        _session->setNavigationScale(scale);
      }
      scene->camera->set_full_width(std::max(int(std::lround(size[0] / std::max(ndc[2] - ndc[0], 1e-6))) / scale, 1));
      scene->camera->set_full_height(std::max(int(std::lround(size[1] / std::max(ndc[3] - ndc[1], 1e-6))) / scale, 1));
      scene->integrator->set_motion_blur(_session->motionBlurOn());
      applyCamera(*_session,
                  dynamic_cast<HdHouCyclesCamera const *>(renderPassState->GetCamera()),
                  view,
                  projection,
                  scene->camera);
      // Cycles dices subdivision surfaces against its dicing camera, which otherwise stays at the origin with the
      // default projection (every face close to it reaches the maximum level). The render camera at full
      // resolution: a mesh diced while the view moves keeps that detail. copy_value, not set_value: set_value moves
      // array sockets (the motion transforms) out of the render camera, which then changes on every pass
      for (const ccl::SocketType &socket : scene->camera->type->inputs) {
        scene->dicing_camera->copy_value(socket, *scene->camera, socket);
      }
      scene->dicing_camera->tag_modified();
      scene->dicing_camera->set_full_width(std::max(int(std::lround(size[0] / std::max(ndc[2] - ndc[0], 1e-6))), 1));
      scene->dicing_camera->set_full_height(std::max(int(std::lround(size[1] / std::max(ndc[3] - ndc[1], 1e-6))), 1));
      _appliedView = view;
      _appliedProjection = projection;
      _appliedSize = size;

      if (_tagsPending || scene->need_reset() || settingsVersion != _lastSettingsVersion) {
        _tagsPending = false;
        _lastSettingsVersion = settingsVersion;
        _resetConverged();
        _session->settings().apply(session, scene);

        ccl::BufferParams buffer;
        // A crop window (dataWindowNDC render setting) is not in the framing: husk hands over a
        // buffer of the cropped size and the projection of the whole frame, so the full frame is
        // the buffer size divided by the window's NDC extent (negative or beyond 1 for overscan)
        const double width = std::max(ndc[2] - ndc[0], 1e-6), height = std::max(ndc[3] - ndc[1], 1e-6);
        buffer.full_width = std::max(int(std::lround(size[0] / width)) / scale, 1);
        buffer.full_height = std::max(int(std::lround(size[1] / height)) / scale, 1);
        buffer.full_x = int(std::lround(ndc[0] * buffer.full_width));
        buffer.full_y = int(std::lround(ndc[1] * buffer.full_height));
        buffer.window_x = 0;
        buffer.window_y = 0;
        buffer.window_width = std::max(size[0] / scale, 1);
        buffer.window_height = std::max(size[1] / scale, 1);
        buffer.width = buffer.window_width;
        buffer.height = buffer.window_height;

        // HD_HOU_CYCLES_SYNC_TIMING=1: how long the prims took to sync before this restart (docs/benchmark.md)
        static const bool syncTiming = std::getenv("HD_HOU_CYCLES_SYNC_TIMING") != nullptr;
        _session->countGeometry(scene);
        if (syncTiming) {
          const HdHouCyclesSession::GeometryCounts counts = _session->geometryCounts();
          std::fprintf(stderr,
                       "[sync-timing] locked_sync_s=%.3f since_creation_s=%.3f objects=%.0f meshes=%.0f triangles=%.0f "
                       "vertices=%.0f subd_faces=%.0f attribute_mb=%.1f\n",
                       _session->syncSeconds(), _session->secondsSinceCreation(), counts.objects, counts.meshes,
                       counts.triangles, counts.vertices, counts.subdFaces, counts.attributeBytes / 1048576.0);
        }
        _session->noteMotionStats(*scene);
        _session->noteRestart();
        session->reset(session->params, buffer);
        restarted = true;
      }
    }

    scene->mutex.unlock();

    if (geometryAovsChanged) {
      // Face and instance ids are written while the prims are built: build them again (they lock the scene)
      _session->resyncGeometry(*index, HdChangeTracker::DirtyPrimvar | HdChangeTracker::DirtyInstancer, false);
      _tagsPending = true;  // restart with the new data
    }

    // start() on a finished session would rerun the session thread and zero its sample counter
    if (restarted || !_session->isRenderFinished()) {
      session->start();  // no-op if the render thread is already running
    }
  }

  if (!restarted && _session->navigationScale() == 1 && _session->isRenderFinished()) {
    if (_session->takeSidecarsPending()) {
      _session->writeCryptomatteSidecars();  // before the buffers say converged: husk writes its image then
    }
    for (HdRenderPassAovBinding const &binding : _session->aovBindings()) {
      if (auto *buffer = static_cast<HdHouCyclesRenderBuffer *>(binding.renderBuffer)) {
        buffer->SetConverged(true);
      }
    }
  }

  session->draw();
}

PXR_NAMESPACE_CLOSE_SCOPE
