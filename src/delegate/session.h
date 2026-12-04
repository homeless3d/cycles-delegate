#pragma once

#include "delegate/aov.h"
#include "delegate/objectDefaults.h"
#include "delegate/renderSettings.h"
#include "delegate/skyAtmosphere.h"

#include "util/thread.h"
#include "util/transform.h"

#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/gf/vec3d.h>
#include <pxr/base/gf/vec4d.h>
#include <pxr/imaging/hd/renderDelegate.h>
#include <pxr/imaging/hd/renderPassState.h>

#include <atomic>
#include <chrono>
#include <memory>
#include <map>
#include <mutex>
#include <set>
#include <vector>

namespace ccl {
class Geometry;
class Light;
class Object;
class OutputDriver;
class Scene;
class Session;
class Shader;
class ShaderGraph;
class ShaderOutput;
struct SessionParams;
}  // namespace ccl

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesObjectSet;
class HdRenderIndex;

/// Owns the Cycles session and is handed to every prim through HdRenderParam.
class HdHouCyclesSession final : public HdRenderParam {
 public:
  HdHouCyclesSession(ccl::SessionParams const &params, int textureLimit);
  ~HdHouCyclesSession() override;

  ccl::Session *session() const { return _session.get(); }
  ccl::Scene *scene() const;
  /// Default surface tinted by the per-vertex/face "displayColor" attribute.
  ccl::Shader *displayColorSurface() const { return _displayColorSurface; }

  /// Called after each prim sync (HdRenderDelegate::CommitResources).
  void updateScene();

  /// Sampling, light path and filter settings (applied on every restart).
  HdHouCyclesSettings &settings() { return _settings; }
  HdHouCyclesSettings const &settings() const { return _settings; }
  /// Karma's default geometry settings (`karma:object:*` on the RenderSettings prim, `overrideobject`).
  ObjectDefaults &objectDefaults() { return _objectDefaults; }
  ObjectDefaults const &objectDefaults() const { return _objectDefaults; }
  /// The defaults changed: every object reads its properties again (the pass re-syncs the geometry).
  void markObjectDefaultsChanged() { _objectDefaultsChanged = true; }
  bool takeObjectDefaultsChanged()
  {
    const bool changed = _objectDefaultsChanged;
    _objectDefaultsChanged = false;
    return changed;
  }

  /// Render passes share the Cycles session: it runs from the first one until the last one goes.
  void addRenderPass(std::unique_ptr<ccl::OutputDriver> driver);
  void removeRenderPass();

  /// Stage unit to Cycles' meters. Light and camera parameters are not rescaled by Hydra.
  double metersPerUnit() const { return _metersPerUnit; }
  void setMetersPerUnit(double v);

  /// Prims keep what they sampled from the units and the shutter, so a change of those settings
  /// after a render has started must re-sync them. True once per change; the pass re-syncs them.
  /// `units`: the stage units changed, which every prim has baked in; otherwise only the shutter (or the
  /// frame rate, or the motion blur switch) did and prims whose transform and points do not vary in time
  /// keep what they have.
  void markSampledSettingsChanged(bool units = false)
  {
    // Before any prim has synced there is nothing to sample again (husk sends its settings first)
    if (_rendered || !_objectSets.empty()) {
      _sampledSettingsChanged = true;
      _unitsChanged |= units;
    }
  }
  bool takeSampledSettingsChanged(bool *units = nullptr)
  {
    const bool changed = _sampledSettingsChanged;
    if (units) {
      *units = _unitsChanged;
    }
    _sampledSettingsChanged = false;
    _unitsChanged = false;
    _rendered = true;
    return changed;
  }
  /// Time the prims have spent in Sync with the scene locked, and since the session was made (diagnostics:
  /// HD_HOU_CYCLES_SYNC_TIMING prints both at every restart).
  void addSyncTime(std::chrono::steady_clock::duration time) const { _syncTicks += time.count(); }
  double syncSeconds() const { return std::chrono::duration<double>(std::chrono::steady_clock::duration(_syncTicks.load())).count(); }
  double secondsSinceCreation() const { return std::chrono::duration<double>(std::chrono::steady_clock::now() - _created).count(); }
  /// Prims re-synced because of a change of units or shutter (diagnostics: `cycles:stats:motion_resyncs`).
  size_t motionResyncs() const { return _motionResyncs; }
  /// What the scene holds at the last render start (the scene locked): the render statistics `cycles:geometry:*`, also printed by
  /// HD_HOU_CYCLES_SYNC_TIMING (production QA, the internal QA notes)
  void countGeometry(ccl::Scene *scene);
  struct GeometryCounts {
    double objects = 0, meshes = 0, triangles = 0, vertices = 0, subdFaces = 0, attributeBytes = 0;
  };
  GeometryCounts geometryCounts() const
  {
    const std::lock_guard<std::mutex> lock(_countsMutex);
    return _counts;
  }

  /// A removed material may still be bound to geometry Hydra syncs later in the same round, so its
  /// shader is deleted by updateScene() once no geometry uses it.
  void retireShader(ccl::Shader *shader, SdfPath const &material = SdfPath());
  /// A material appeared, went away or changed what a prim needs from it. Hydra does not re-sync
  /// the prims bound to it, and they hold a pointer to its shader; the pass re-syncs them.
  /// `material` names it, so that only the prims that say they use it are synced again (HdHouCyclesObjectSet::setMaterials);
  /// without a name every prim is.
  void markMaterialsChanged(SdfPath const &material = SdfPath())
  {
    _materialsChanged = _rendered;
    if (_rendered) {
      if (material.IsEmpty()) {
        _allMaterialsChanged = true;
      }
      else {
        _changedMaterials.insert(material);
      }
    }
  }
  /// True if any changed; `materials` are their paths, or empty when every prim must sync again.
  bool takeMaterialsChanged(std::set<SdfPath> *materials)
  {
    const bool changed = _materialsChanged;
    *materials = _allMaterialsChanged ? std::set<SdfPath>() : std::move(_changedMaterials);
    _changedMaterials.clear();
    _allMaterialsChanged = false;
    _materialsChanged = false;
    return changed;
  }
  /// Re-syncs the geometry prims with `bits`. Hydra offers no way to dirty prims that come from
  /// scene indices (the change tracker's marks do not reach them), so this calls their Sync().
  /// With `onlyMoving` the prims that nothing animates are left alone.
  /// With `materials` the prims that are known to use none of them are left alone too.
  void resyncGeometry(HdRenderIndex &index, HdDirtyBits bits, bool onlyMoving = false, std::set<SdfPath> const *materials = nullptr);

  /// The camera, for geometry that faces it (point discs, flat ribbons). Prims that build such
  /// geometry register; when the view changes the pass re-syncs them.
  struct View {
    GfVec3d position{0, 0, 1};   // world space, stage units
    GfVec3d towardsEye{0, 0, 1};  // unit vector from the scene to the camera (orthographic: the same everywhere)
    bool orthographic = true;
  };
  View const &view() const { return _view; }
  /// Returns true if the view changed and view-dependent prims exist.
  bool setView(GfMatrix4d const &worldToView, GfMatrix4d const &projection);
  void setViewDependent(SdfPath const &id, bool dependent)
  {
    const std::lock_guard<std::mutex> lock(_viewDependentMutex);  // prims sync in parallel, and say so before they lock the scene
    if (dependent) {
      _viewDependent.insert(id);
    }
    else {
      _viewDependent.erase(id);
    }
  }
  void resyncViewDependent(HdRenderIndex &index);
  /// Calls the Sync of those prims with `bits`, in parallel.
  void syncPrims(HdRenderIndex &index, SdfPathVector const &ids, HdDirtyBits bits);
  /// A field loaded another file. Hydra does not sync the volumes for it (a mark in the field's own sync comes too late for this
  /// frame), so the render pass does: resyncFields rebuilds the volumes that use the fields noted here.
  void noteFieldChanged(SdfPath const &field) { _changedFields.insert(field); }
  void resyncFields(HdRenderIndex &index);

  /// The render camera as the AOVs derived from it need it (P_camera, ray direction, facing ratio).
  struct CameraFrame {
    ccl::Transform matrix = ccl::transform_identity();  ///< Cycles' camera to world (looks along +z)
    bool orthographic = false;
  };
  void setCameraFrame(ccl::Transform const &matrix, bool orthographic) const
  {
    const std::lock_guard<std::mutex> lock(_cameraMutex);
    _cameraFrame = {matrix, orthographic};
  }
  CameraFrame cameraFrame() const
  {
    const std::lock_guard<std::mutex> lock(_cameraMutex);
    return _cameraFrame;
  }

  /// Motion blur and depth of field switches and the shutter, as husk sends them. Settings of the
  /// `cycles:camera:` family (panoramic lenses) are kept by name.
  struct CameraSettings {
    bool motionBlur = true;
    bool depthOfField = true;
    bool instantaneousShutter = false;
    double shutterOpen = 0, shutterClose = 0;  // frames relative to the current one
    bool shutterFromSettings = false;  // they came as render settings, not from the camera
    double fps = 24;
    /// `cycles:motion_blur_karma`: motion blur made as Karma makes it, where Karma and Cycles' own way differ (velocity
    /// blur wins over `points` samples, accelerations interpolated linearly between `geosamples`, two instance samples
    /// unless authored, `motion:blurScale` leaves velocity blur alone)
    bool karmaMotion = true;
    GfVec4d dataWindowNDC{0, 0, 1, 1};  // crop (or overscan) window: xmin, ymin, xmax, ymax
    TfToken conformPolicy{"expandAperture"};  // UsdRender's aspectRatioConformPolicy
    std::map<TfToken, VtValue> lens;
  };
  CameraSettings &cameraSettings() { return _cameraSettings; }
  CameraSettings const &cameraSettings() const { return _cameraSettings; }
  double fps() const { return _cameraSettings.fps; }
  bool karmaMotion() const { return _cameraSettings.karmaMotion; }
  /// The shutter of the render camera. husk sends it as settings, which win; a client that does not (a
  /// Hydra client looking through a USD camera) still gets the camera's own.
  void setCameraShutter(double open, double close)
  {
    if (!_cameraSettings.shutterFromSettings &&
        (open != _cameraSettings.shutterOpen || close != _cameraSettings.shutterClose))
    {
      _cameraSettings.shutterOpen = open;
      _cameraSettings.shutterClose = close;
      markSampledSettingsChanged();
    }
  }
  /// The shutter interval to sample motion over; false when motion blur is off or the shutter closed.
  bool shutterInterval(float *open, float *close) const
  {
    if (motionBlurOn()) {
      *open = float(_cameraSettings.shutterOpen);
      *close = float(_cameraSettings.shutterClose);
      return true;
    }
    if (_motionPass) {
      // Without blur Cycles' motion vector pass reads the steps a frame before and after
      *open = -1.f;
      *close = 1.f;
      return true;
    }
    *open = float(_cameraSettings.shutterOpen);
    *close = float(_cameraSettings.shutterClose);
    return false;
  }
  bool motionBlurOn() const
  {
    CameraSettings const &c = _cameraSettings;
    return c.motionBlur && !c.instantaneousShutter && c.shutterClose > c.shutterOpen;
  }

  /// A motion vector AOV is bound. With motion blur (core patch 0007) the vectors come from the ends of the shutter;
  /// without it transforms are sampled a frame either side. Changing it re-samples the prims.
  bool motionPass() const { return _motionPass; }
  void setMotionPass(bool on)
  {
    if (on != _motionPass) {
      _motionPass = on;
      _sampledSettingsChanged = true;
    }
  }

  /// Cycles writes the final tile, but also the unfinished one on every reset, so a write alone
  /// does not mean the render is done: that needs a written tile *and* the session thread idle.
  /// A restart cancels the render, so restarting faster than the first samples take would never show
  /// anything: the pass holds camera moves until the render thread has delivered an image since the last
  /// restart, or a second went by. `noteResult` is called from the render thread.
  void noteRestart()
  {
    _restartTime = std::chrono::steady_clock::now().time_since_epoch().count();
    _resultPending = true;
  }
  void noteResult()
  {
    if (_resultPending.exchange(false)) {
      _firstResultSeconds = secondsSinceRestart();
    }
  }
  bool waitingForResult() const { return _resultPending && secondsSinceRestart() < 1.0; }
  /// Seconds from the last restart to its first image; 0 when none has arrived.
  double firstResultSeconds() const { return _firstResultSeconds; }
  /// While the camera moves the pass renders with fewer pixels; the output driver stretches them over the buffers.
  int navigationScale() const { return _navigationScale; }
  void setNavigationScale(int scale)
  {
    _navigationScale = scale;
    _navigated = _navigated || scale > 1;
  }
  bool navigated() const { return _navigated; }

  void setTileWritten(bool written)
  {
    _tileWritten = written;
    _sidecarsPending = written;
    if (!written) {
      _samplesDone = 0;  // a restart
    }
  }
  /// True once per render that wrote a tile: the pass writes the Cryptomatte sidecars when that render is finished.
  bool takeSidecarsPending() { return _sidecarsPending.exchange(false); }
  bool isRenderFinished() const;

  /// Counts the motion the scene carries (objects with motion transforms, geometry with motion steps), for the render
  /// statistics. Called with the scene locked, before a restart.
  void noteMotionStats(ccl::Scene const &scene);

  /// Statistics for Solaris' render HUD (HdRenderDelegate::GetRenderStats): progress, samples,
  /// elapsed render time, status and device.
  VtDictionary renderStats() const;
  /// Called by the output driver on every tile update with Cycles' sample counter.
  void noteSamples(int samples)
  {
    int seen = _samplesDone;
    while (samples > seen && !_samplesDone.compare_exchange_weak(seen, samples)) {
    }
  }

  /// Prims whose render tag (purpose) is not among the pass' tags are hidden. No tags = all shown.
  bool renderTagVisible(TfToken const &tag) const;
  /// Returns true if the tags changed (the object sets are then re-synced; scene must be locked).
  bool setRenderTags(TfTokenVector const &tags);
  /// Hydra does not sync a prim whose render tag left the pass' tags, so the prim cannot hide
  /// itself: reads the tags of the object sets from the index (scene must be locked).
  bool refreshRenderTags(HdRenderIndex const &index);
  void registerObjectSet(HdHouCyclesObjectSet *set) { _objectSets.insert(set); }
  void unregisterObjectSet(HdHouCyclesObjectSet *set) { _objectSets.erase(set); }
  /// The point clouds that round the ends of curves. They stay last in the scene, see updateScene().
  void addCaps(ccl::Geometry *caps) { _caps.insert(caps); }
  void removeCaps(ccl::Geometry *caps) { _caps.erase(caps); }

  /// Light and shadow linking: lights register with the collection tokens they use.
  struct LinkedLight {
    ccl::Light *light;
    ccl::Object *emitter;  // the tube of a cylinder light, or null
    TfToken lightLink, shadowLink;
    std::vector<ccl::Light *> extra;  // helper lights of the same light (back side, shadow colour)
  };
  void markLinksDirty() { _linksDirty = true; }
  void setLinkedLight(void *key, LinkedLight const &light);
  void removeLinkedLight(void *key);
  /// Geometry lights are not ccl::Lights, yet they count as lights for the grey world that turns
  /// black as soon as the scene has one.
  void setGeometryLight(void *key, bool on)
  {
    if (on ? _geometryLights.insert(key).second : _geometryLights.erase(key) > 0) {
      _backgroundReady = false;
    }
  }

  /// Karma's Sky Atmosphere prims (null: gone or disabled). Only the first one in path order is rendered.
  void setSkyAtmosphere(SdfPath const &id, SkyAtmosphere const *atmosphere);
  /// A distant light whose inputs:cycles:light:sky_model is "Nishita": the atmosphere is drawn with Cycles' Nishita
  /// sky instead of Karma's model, that light being the sun (the brightest one if several).
  void setNishitaSun(ccl::Light const *light, bool on);
  /// Called by the render pass with the scene locked, once the view is known: computes the atmosphere seen from the
  /// camera when it, the camera's altitude or the lights changed, makes it the world and dims the distant lights by
  /// the atmosphere they cross. Returns true if the scene changed.
  bool updateSkyAtmosphere();

  /// The render thread reads the bindings while tiles are written; changes wait for it.
  std::mutex &aovMutex() { return _aovMutex; }
  HdRenderPassAovBindingVector const &aovBindings() const { return _aovBindings; }
  /// What each binding was resolved to (same order as aovBindings()).
  std::vector<AovSpec> const &aovSpecs() const { return _aovSpecs; }
  void syncAovBindings(HdRenderPassAovBindingVector const &bindings);
  void removeAovBinding(HdRenderBuffer *buffer);

  /// Primvar AOVs: every material graph ends with an AOV Output node per primvar. Called with the
  /// graph a material is built into.
  void addAovOutputs(ccl::ShaderGraph *graph) const;
  /// True once after the set of primvar AOVs changed: the materials must be rebuilt.
  /// Materials were built for these settings of refractive and reflective caustics, which change them (transmission shadows,
  /// hair after a diffuse bounce)
  bool takeCausticsChanged()
  {
    const bool caustics = _settings.refractiveCaustics();
    const bool reflective = _settings.reflectiveCaustics();
    const bool changed = caustics != _materialCaustics || reflective != _materialReflectiveCaustics;
    _materialCaustics = caustics;
    _materialReflectiveCaustics = reflective;
    return changed;
  }
  /// The default surfaces were built for this setting of `cycles:match_karma_default_shader`
  bool takeDefaultSurfaceChanged()
  {
    const bool karma = _settings.karmaDefaultSurface();
    const bool changed = karma != _karmaDefaultSurface;
    _karmaDefaultSurface = karma;
    return changed;
  }
  bool takePrimvarAovsChanged()
  {
    const bool changed = _primvarAovsChanged;
    _primvarAovsChanged = false;
    return changed;
  }
  /// Element and instance ids need data on the geometry (a face index per face, an index per object): true
  /// once after the AOVs asking for them were added or removed, then the prims must be synced again.
  bool takeGeometryAovsChanged()
  {
    const bool changed = _geometryAovsChanged;
    _geometryAovsChanged = false;
    return changed;
  }
  bool wantsElementIds() const { return _elementIds; }
  bool wantsInstanceIds() const { return _instanceIds; }
  bool wantsVelocity() const { return _velocity; }
  /// Objects without a light group of their own get kGeometryEmissionGroup (`CL` and `C.*O` tell geometry from lights by it)
  bool wantsGeometryEmission() const { return _geometryEmission; }
  /// A shadow AOV (`holdouts;shadow;...`) is bound: mattes become shadow catchers too, so that it has their shadow
  bool wantsShadowCatcherAov() const { return _shadowCatcherAov; }
  /// Builds the materials (and the default surfaces) again with the current outputs.
  void rebuildMaterialsForAovs(HdRenderIndex &index);
  void buildDefaultSurfaces();
  /// Adds the surface of a prim without a material to `graph`, tinted by `color` (the object colour), as
  /// `cycles:match_karma_default_shader` asks; returns its closure.
  ccl::ShaderOutput *defaultSurface(ccl::ShaderGraph *graph, ccl::ShaderOutput *color) const;

  /// Cryptomatte manifest of the scene: JSON `{"name": "hash", ...}`, the hashes written as the
  /// ids in the layers (MurmurHash3, 8 hex digits). Type 0 objects, 1 materials. While the scene is
  /// changing the last manifest stands, unless `wait`: then it waits for the scene. Never `wait` on the
  /// render thread: a reset holds the scene while it waits for that thread to stop.
  std::string cryptomatteManifest(int type, bool wait = false) const;
  /// Writes the manifest of every Cryptomatte AOV that names a `cryptomattesidecar` file. Called by the
  /// pass once the render is finished (it waits for the scene, see cryptomatteManifest).
  void writeCryptomatteSidecars();

 private:
  std::unique_ptr<ccl::Session> _session;
  ccl::Shader *_displayColorSurface = nullptr;
  int _renderPasses = 0;
  double _metersPerUnit = 1.0;
  HdHouCyclesSettings _settings;
  ObjectDefaults _objectDefaults;
  bool _objectDefaultsChanged = false;
  std::atomic<int> _samplesDone{0};
  std::atomic<bool> _resultPending{false};
  std::atomic<double> _firstResultSeconds{0.0};
  std::atomic<std::chrono::steady_clock::rep> _restartTime{0};  // steady_clock ticks; the render thread reads it
  double secondsSinceRestart() const
  {
    const std::chrono::steady_clock::duration since =
        std::chrono::steady_clock::now().time_since_epoch() - std::chrono::steady_clock::duration(_restartTime.load());
    return std::chrono::duration<double>(since).count();
  }
  std::atomic<bool> _sidecarsPending{false};
  struct MotionStats {
    int objects = 0;          ///< objects with motion transforms
    int geometry = 0;         ///< geometry with motion steps (vertex positions)
    int maxSteps = 0;         ///< the most motion steps of any geometry or object
    double vertexSteps = 0;   ///< vertex positions stored for the steps other than the frame's, over all geometry
  };
  MotionStats _motionStats;  // under _aovMutex
  std::atomic<int> _navigationScale{1};
  std::atomic<bool> _navigated{false};
  bool _sampledSettingsChanged = false;
  bool _unitsChanged = false;
  size_t _motionResyncs = 0;
  GeometryCounts _counts;
  mutable std::mutex _countsMutex;
  mutable std::atomic<std::chrono::steady_clock::rep> _syncTicks{0};
  const std::chrono::steady_clock::time_point _created = std::chrono::steady_clock::now();
  bool _motionPass = false;
  struct PrimvarAov {
    AovSpec::ShaderKind kind;
    std::string primvar, pass;
    bool color;
  };
  bool _geometryAovsChanged = false;
  bool _elementIds = false, _instanceIds = false, _velocity = false, _geometryEmission = false, _shadowCatcherAov = false;
  mutable std::mutex _cameraMutex;
  mutable CameraFrame _cameraFrame;
  std::vector<PrimvarAov> _primvarAovs;
  bool _primvarAovsChanged = false;
  bool _materialCaustics = false;
  bool _materialReflectiveCaustics = false;
  bool _karmaDefaultSurface = true;
  bool _rendered = false;
  std::vector<ccl::Shader *> _retiredShaders;
  bool _materialsChanged = false;
  bool _allMaterialsChanged = false;
  std::set<SdfPath> _changedMaterials;
  CameraSettings _cameraSettings;
  bool _backgroundReady = false;
  std::atomic<bool> _tileWritten{false};
  mutable std::atomic<bool> _errorReported{false};
  mutable std::mutex _aovMutex;
  mutable std::string _manifestCache[3];
  HdRenderPassAovBindingVector _aovBindings;
  std::vector<AovSpec> _aovSpecs;
  TfTokenVector _renderTags;
  std::map<void *, LinkedLight> _linkedLights;
  std::atomic<bool> _linksDirty{false};  // prims mark it while they sync in parallel
  std::set<void *> _geometryLights;
  void updateLinks();
  std::set<HdHouCyclesObjectSet *> _objectSets;
  std::set<ccl::Geometry *> _caps;
  std::vector<size_t> _pointOffsets;  // where each point cloud starts in the scene's array of points
  View _view;
  std::mutex _viewDependentMutex;
  std::set<SdfPath> _viewDependent;
  std::set<SdfPath> _changedFields;

  /// The world: the dome light's shader, the grey default, or the sky atmosphere.
  void selectBackground(ccl::Scene *scene);
  std::mutex _atmosphereMutex;  // prims sync in parallel
  std::map<SdfPath, SkyAtmosphere> _atmospheres;
  std::set<ccl::Light const *> _nishitaSuns;
  bool _atmosphereActive = false;
  ccl::Shader *_atmosphereShader = nullptr;
  struct AtmosphereInputs {
    SkyAtmosphere atmosphere;
    GfVec3d camera{0.0};
    std::vector<SkyAtmosphereLight> lights;
    GfVec3f dome{0.f};    // the dome light's colour x intensity
    bool domeVisible = false;
    std::string domeTexture;  // the dome light's image, seen through the atmosphere
    std::string domeColorSpace;
    ccl::Transform domeTfm = ccl::transform_identity();  // its texture coordinates' transform
    int rows = 512;      // cycles:sky_atmosphere_resolution
    int nishitaSun = -1;  // the light drawn with Cycles' Nishita sky, or -1 for Karma's model
  };
  std::unique_ptr<AtmosphereInputs> _atmosphereInputs;  // what the world was computed from
  std::vector<GfVec3f> _atmosphereTransmittance;          // per distant light, in the order of _atmosphereInputs
  std::map<ccl::Light *, std::pair<GfVec3f, GfVec3f>> _dimmedLights;  // strength as synced, as set
};

/// True in husk (a batch render: nobody watches it and a failed device can end the process), false in Houdini.
bool runningInHusk();

/// Holds the Cycles scene mutex while prims are synced.
struct SceneLock {
  explicit SceneLock(HdRenderParam const *renderParam);
  ~SceneLock();

  ccl::Scene *scene;

 private:
  ccl::thread_scoped_lock _lock;
  HdHouCyclesSession const *_session;
  std::chrono::steady_clock::time_point _locked;
};

PXR_NAMESPACE_CLOSE_SCOPE
