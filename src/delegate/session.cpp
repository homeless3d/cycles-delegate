#include "delegate/session.h"
#include "delegate/aov.h"
#include "delegate/material.h"
#include "delegate/renderBuffer.h"
#include "delegate/objectSet.h"
#include "delegate/primvars.h"
#include "delegate/volume.h"

#include "scene/film.h"
#include "util/murmurhash.h"
#include "scene/geometry.h"
#include "scene/mesh.h"
#include "scene/pointcloud.h"
#include "scene/light.h"
#include "scene/object.h"
#include "scene/pass.h"
#include "scene/scene.h"
#include "scene/shader.h"
// shader.h must precede background.h, or set_shader() picks the bool overload
#include "scene/background.h"
#include "scene/colorspace.h"
#include "scene/image.h"
#include "scene/shader_graph.h"
#include "scene/shader_nodes.h"
#include "scene/stats.h"
#include "session/output_driver.h"
#include "session/session.h"
#include "device/device.h"
#include "sky_model.h"

#include <OpenImageIO/imageio.h>

#include <pxr/imaging/hd/changeTracker.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/rprim.h>
#include <pxr/imaging/hd/tokens.h>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>

#include <pxr/base/tf/pathUtils.h>
#include <pxr/base/work/loops.h>
#include <unistd.h>
#include <unordered_map>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// A multi device only says "Multi Device"; the names of its GPUs are what a user wants to read
std::string deviceDescription(ccl::DeviceInfo const &info)
{
  std::string description = info.description;
  if (!info.multi_devices.empty()) {
    description += ":";
    for (ccl::DeviceInfo const &device : info.multi_devices) {
      description += " [" + device.description + "]";
    }
  }
  return description;
}

/// A render whose device failed cannot go on: every Hydra prim points into a Cycles scene on that device. In husk there is a way out that
/// needs nothing from them: run the same command line again on the CPU, or end with an error so that a farm sees it. Nothing happens in Solaris,
/// where the message is all there is. CYCLES_DEVICE_FALLBACK=off goes straight to the error.
void endHuskAfterError(bool mayRetryOnCpu)
{
  if (!runningInHusk()) {
    return;
  }
  std::fflush(nullptr);
  const char *fallback = std::getenv("CYCLES_DEVICE_FALLBACK");
  if (mayRetryOnCpu && !(fallback && std::string(fallback) == "off")) {
    std::ifstream file("/proc/self/cmdline", std::ios::binary);
    const std::string line((std::istreambuf_iterator<char>(file)), std::istreambuf_iterator<char>());
    std::vector<char *> argv;
    for (size_t start = 0; start < line.size(); start += std::strlen(line.data() + start) + 1) {
      argv.push_back(const_cast<char *>(line.data() + start));
    }
    argv.push_back(nullptr);
    if (argv.size() > 1) {
      std::fprintf(stderr, "hdHouCycles: warning: starting the render again on the CPU\n");
      std::fflush(nullptr);
      setenv("CYCLES_DEVICE", "cpu", 1);
      execv("/proc/self/exe", argv.data());
    }
  }
  std::_Exit(1);
}

ccl::SceneParams sceneParams(ccl::SessionParams const &session, int textureLimit)
{
  ccl::SceneParams params;
  params.shadingsystem = session.shadingsystem;
  params.texture_limit = textureLimit;
  params.hair_shape = ccl::CURVE_THICK;  // round tubes, as UsdGeomBasisCurves describes them
  // A render that is not edited while it runs (husk) gets the static BVH, as Blender's final renders do: Embree builds it at
  // medium quality instead of low, which traces faster; an interactive session keeps the
  // dynamic one, which refits when objects move. HD_HOU_CYCLES_BVH=static|dynamic|spatial picks one (spatial: static with
  // Embree's high quality build) for measurements.
  params.bvh_type = runningInHusk() ? ccl::BVH_TYPE_STATIC : ccl::BVH_TYPE_DYNAMIC;
  if (const char *bvh = std::getenv("HD_HOU_CYCLES_BVH")) {
    const std::string b = bvh;
    params.bvh_type = b == "dynamic" ? ccl::BVH_TYPE_DYNAMIC : ccl::BVH_TYPE_STATIC;
    params.use_bvh_spatial_split = b == "spatial";
  }
  return params;
}

}  // namespace

bool runningInHusk()
{
  static const bool husk = [] {
    char path[4096];
    const ssize_t length = readlink("/proc/self/exe", path, sizeof(path) - 1);
    if (length <= 0) {
      return false;
    }
    path[length] = '\0';
    const std::string name = TfGetBaseName(path);
    return name == "husk" || name == "husk-bin";
  }();
  return husk;
}

HdHouCyclesSession::HdHouCyclesSession(ccl::SessionParams const &params, int textureLimit)
    : _session(std::make_unique<ccl::Session>(params, sceneParams(params, textureLimit)))
{
  ccl::Scene *const scene = _session->scene.get();
  // HD_HOU_CYCLES_UPDATE_STATS=1 or HD_HOU_CYCLES_SYNC_TIMING: Cycles prints the time of every step of each scene update (BVH, meshes,
  // attributes, images), the production QA's breakdown of a render start
  if (std::getenv("HD_HOU_CYCLES_UPDATE_STATS") || std::getenv("HD_HOU_CYCLES_SYNC_TIMING")) {
    scene->enable_update_stats();
  }

  // Neutral grey environment until lights define one (matches other Hydra renderers)
  {
    auto graph = std::make_unique<ccl::ShaderGraph>();
    auto *background = graph->create_node<ccl::BackgroundNode>();
    background->set_color(ccl::make_float3(0.5f));
    graph->connect(background->output("Background"), graph->output()->input("Surface"));
    scene->default_background->set_graph(std::move(graph));
    scene->default_background->tag_update(scene);
  }

  buildDefaultSurfaces();
}

namespace {

/// The surface of a prim without a material, tinted by `color`. Karma's (measured against Karma 22, see docs/karma_parity.md):
/// a Lambert diffuse of 0.4 times the colour plus a colourless glossy lobe, white on a prim with no displayColor. Cycles':
/// a diffuse of the colour.
ccl::ShaderOutput *buildDefaultSurface(ccl::ShaderGraph *graph, ccl::ShaderOutput *color, bool karma, bool fallbackWhite)
{
  auto *diffuse = graph->create_node<ccl::DiffuseBsdfNode>();
  if (!karma) {
    graph->connect(color, diffuse->input("Color"));
    return diffuse->output("BSDF");
  }
  if (fallbackWhite) {
    // white where the object has no displayColor (the attribute exists only there)
    auto *fallback = graph->create_node<ccl::AttributeNode>();
    fallback->set_attribute(ccl::ustring(geomColorFallbackAttribute));
    auto *mix = graph->create_node<ccl::MixColorNode>();
    mix->set_blend_type(ccl::NODE_MIX_BLEND);
    mix->set_b(ccl::one_float3());
    graph->connect(color, mix->input("A"));
    graph->connect(fallback->output("Fac"), mix->input("Factor"));
    color = mix->output("Result");
  }
  auto *scale = graph->create_node<ccl::MixColorNode>();
  scale->set_blend_type(ccl::NODE_MIX_MUL);
  scale->set_fac(1.f);
  scale->set_b(ccl::make_float3(0.4f));
  graph->connect(color, scale->input("A"));
  graph->connect(scale->output("Result"), diffuse->input("Color"));
  // Karma's gloss, measured with Karma 22: a Phong lobe of exponent 5 about the mirror direction of
  // the view vector, colourless, without Fresnel and without the cosine of the light, normalised to an albedo of 1/30
  // (rms 3e-6 against the lobe measured under distant lights from 0 to 160 degrees); Cycles patch 0020
  auto *glossy = graph->create_node<ccl::PhongBsdfNode>();
  glossy->set_exponent(5.f);
  glossy->set_cosine(0.f);
  glossy->set_color(ccl::make_float3(1.f / 30.f));
  auto *add = graph->create_node<ccl::AddClosureNode>();
  graph->connect(diffuse->output("BSDF"), add->input("Closure1"));
  graph->connect(glossy->output("BSDF"), add->input("Closure2"));
  return add->output("Closure");
}

}  // namespace

ccl::ShaderOutput *HdHouCyclesSession::defaultSurface(ccl::ShaderGraph *graph, ccl::ShaderOutput *color) const
{
  return buildDefaultSurface(graph, color, _karmaDefaultSurface, true);
}

void HdHouCyclesSession::buildDefaultSurfaces()
{
  ccl::Scene *const scene = _session->scene.get();

  // Default surface, tinted by the object colour
  {
    auto graph = std::make_unique<ccl::ShaderGraph>();
    auto *objectInfo = graph->create_node<ccl::ObjectInfoNode>();
    graph->connect(defaultSurface(graph.get(), objectInfo->output("Color")),
                   graph->output()->input("Surface"));
    addAovOutputs(graph.get());
    scene->default_surface->set_graph(std::move(graph));
    scene->default_surface->tag_update(scene);
  }

  // Same, but tinted by the displayColor primvar when it varies over the surface
  {
    auto graph = std::make_unique<ccl::ShaderGraph>();
    auto *attribute = graph->create_node<ccl::AttributeNode>();
    attribute->set_attribute(ccl::ustring("displayColor"));
    graph->connect(buildDefaultSurface(graph.get(), attribute->output("Color"), _karmaDefaultSurface, false),
                   graph->output()->input("Surface"));
    if (!_displayColorSurface) {
      _displayColorSurface = scene->create_node<ccl::Shader>();
      _displayColorSurface->name = "displayColorSurface";
    }
    addAovOutputs(graph.get());
    _displayColorSurface->set_graph(std::move(graph));
    _displayColorSurface->tag_update(scene);
  }
}

HdHouCyclesSession::~HdHouCyclesSession()
{
  // The render thread uses members declared after the session (AOV bindings): stop it first
  _session->cancel(true);
  // HD_HOU_CYCLES_UPDATE_STATS=1: where Cycles' scene updates spent their time (tessellation, displacement, images, BVH)
  if (_session->scene->update_stats) {
    std::fprintf(stderr, "[update-stats]\n%s\n", _session->scene->update_stats->full_report().c_str());
  }
}

void HdHouCyclesSession::addRenderPass(std::unique_ptr<ccl::OutputDriver> driver)
{
  if (_renderPasses++ == 0) {
    _session->progress.reset();  // un-cancel so the session thread can render again
    _session->set_output_driver(std::move(driver));
  }
}

void HdHouCyclesSession::removeRenderPass()
{
  if (--_renderPasses == 0) {
    _session->cancel(true);
  }
}

void HdHouCyclesSession::setMetersPerUnit(double v)
{
  if (v != _metersPerUnit) {
    _metersPerUnit = v;
    markSampledSettingsChanged(true);
  }
}

void HdHouCyclesSession::retireShader(ccl::Shader *shader, SdfPath const &material)
{
  _retiredShaders.push_back(shader);
  markMaterialsChanged(material);
}

void HdHouCyclesSession::resyncGeometry(HdRenderIndex &index, HdDirtyBits bits, bool onlyMoving, std::set<SdfPath> const *materials)
{
  SdfPathVector ids;  // a sync can replace the prim's object set
  for (HdHouCyclesObjectSet *set : _objectSets) {
    if ((!onlyMoving || set->mayMove()) && (!materials || set->mayUse(*materials))) {
      ids.push_back(set->id());
    }
  }
  // A prim may have several sets (the hair of a Curves prim and the caps of its ends): it syncs once
  std::sort(ids.begin(), ids.end());
  ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
  _motionResyncs += ids.size();
  syncPrims(index, ids, bits);
}

void HdHouCyclesSession::syncPrims(HdRenderIndex &index, SdfPathVector const &ids, HdDirtyBits bits)
{
  // In parallel, as Hydra syncs them itself: a Sync reads Hydra without the scene lock (HdHouCyclesMesh::Sync)
  WorkParallelForN(ids.size(), [&](size_t begin, size_t end) {
    for (size_t i = begin; i < end; i++) {
      if (HdRprim *rprim = const_cast<HdRprim *>(index.GetRprim(ids[i]))) {
        HdDirtyBits dirty = bits;
        rprim->Sync(index.GetSceneDelegateForRprim(ids[i]), this, &dirty, TfToken());
      }
    }
  });
}

bool HdHouCyclesSession::setView(GfMatrix4d const &worldToView, GfMatrix4d const &projection)
{
  const GfMatrix4d viewToWorld = worldToView.GetInverse();
  View view;
  view.position = viewToWorld.ExtractTranslation();
  view.towardsEye = viewToWorld.TransformDir(GfVec3d(0, 0, 1)).GetNormalized();
  view.orthographic = projection[3][3] == 1.0;
  const bool changed = view.position != _view.position || view.towardsEye != _view.towardsEye ||
                       view.orthographic != _view.orthographic;
  _view = view;
  const std::lock_guard<std::mutex> lock(_viewDependentMutex);
  return changed && !_viewDependent.empty();
}

void HdHouCyclesSession::resyncViewDependent(HdRenderIndex &index)
{
  SdfPathVector ids;  // a sync can change the registration
  {
    const std::lock_guard<std::mutex> lock(_viewDependentMutex);
    ids.assign(_viewDependent.begin(), _viewDependent.end());
  }
  syncPrims(index, ids, HdChangeTracker::DirtyPoints);
}

void HdHouCyclesSession::resyncFields(HdRenderIndex &index)
{
  if (_changedFields.empty()) {
    return;
  }
  const std::set<SdfPath> changed = std::move(_changedFields);
  _changedFields.clear();
  for (SdfPath const &id : index.GetRprimIds()) {
    auto *volume = dynamic_cast<HdHouCyclesVolume *>(const_cast<HdRprim *>(index.GetRprim(id)));
    if (!volume) {
      continue;
    }
    HdSceneDelegate *delegate = index.GetSceneDelegateForRprim(id);
    for (HdVolumeFieldDescriptor const &desc : delegate->GetVolumeFieldDescriptors(id)) {
      if (changed.count(desc.fieldId)) {
        HdDirtyBits dirty = HdChangeTracker::DirtyVolumeField;
        volume->Sync(delegate, this, &dirty, TfToken());
        break;
      }
    }
  }
}

bool HdHouCyclesSession::renderTagVisible(TfToken const &tag) const
{
  return _renderTags.empty() ||
         std::find(_renderTags.begin(), _renderTags.end(), tag) != _renderTags.end();
}

bool HdHouCyclesSession::setRenderTags(TfTokenVector const &tags)
{
  if (tags == _renderTags) {
    return false;
  }
  _renderTags = tags;
  for (HdHouCyclesObjectSet *set : _objectSets) {
    set->sync(scene());
  }
  return true;
}

bool HdHouCyclesSession::refreshRenderTags(HdRenderIndex const &index)
{
  bool changed = false;
  for (HdHouCyclesObjectSet *set : _objectSets) {
    const TfToken tag = index.GetRenderTag(set->id());
    if (tag != set->renderTag()) {
      set->setRenderTag(tag);
      set->sync(scene());
      changed = true;
    }
  }
  return changed;
}

void HdHouCyclesSession::setLinkedLight(void *key, LinkedLight const &light)
{
  _linkedLights[key] = light;
  _linksDirty = true;
}

void HdHouCyclesSession::removeLinkedLight(void *key)
{
  _linkedLights.erase(key);
  _linksDirty = true;
}

/// Hydra describes linking as collections: a light names its collection and every prim lists the
/// collections it belongs to. Cycles wants small set indices instead, so prims with the same
/// membership share a set and each light gets the bits of the sets that contain its collection.
void HdHouCyclesSession::updateLinks()
{
  _linksDirty = false;

  // The sets as they are: only the objects whose set changes are synced again, once
  std::map<HdHouCyclesObjectSet *, std::pair<unsigned, unsigned>> before;
  for (HdHouCyclesObjectSet *object : _objectSets) {
    before[object] = {object->lightSet(), object->shadowSet()};
  }

  for (int pass = 0; pass < 2; pass++) {  // 0 = light linking, 1 = shadow linking
    std::set<TfToken> collections;
    for (auto const &entry : _linkedLights) {
      TfToken const &token = pass == 0 ? entry.second.lightLink : entry.second.shadowLink;
      if (!token.IsEmpty()) {
        collections.insert(token);
      }
    }

    std::map<TfTokenVector, unsigned> sets;
    std::map<HdHouCyclesObjectSet *, unsigned> assignment;
    for (HdHouCyclesObjectSet *object : _objectSets) {
      TfTokenVector membership;
      for (TfToken const &category : object->categories()) {
        if (collections.count(category)) {
          membership.push_back(category);
        }
      }
      std::sort(membership.begin(), membership.end());
      auto it = sets.emplace(membership, unsigned(sets.size())).first;
      assignment[object] = it->second;
    }
    const bool usable = !collections.empty() && sets.size() < 64;

    for (auto const &entry : assignment) {
      const unsigned set = usable ? entry.second : 0;
      entry.first->setLinkSets(pass == 0 ? set : entry.first->lightSet(),
                               pass == 1 ? set : entry.first->shadowSet());
    }
    for (auto const &entry : _linkedLights) {
      TfToken const &token = pass == 0 ? entry.second.lightLink : entry.second.shadowLink;
      uint64_t bits = ~uint64_t(0);
      if (usable && !token.IsEmpty()) {
        bits = 0;
        for (auto const &set : sets) {
          if (std::find(set.first.begin(), set.first.end(), token) != set.first.end()) {
            bits |= uint64_t(1) << set.second;
          }
        }
      }
      if (pass == 0) {
        entry.second.light->set_light_set_membership(bits);
      }
      else {
        entry.second.light->set_shadow_set_membership(bits);
      }
      entry.second.light->tag_update(scene());
      for (ccl::Light *extra : entry.second.extra) {
        if (pass == 0) {
          extra->set_light_set_membership(bits);
        }
        else {
          extra->set_shadow_set_membership(bits);
        }
        extra->tag_update(scene());
      }
      if (ccl::Object *emitter = entry.second.emitter) {
        if (pass == 0) {
          emitter->set_light_set_membership(bits);
        }
        else {
          emitter->set_shadow_set_membership(bits);
        }
        emitter->tag_update(scene());
      }
    }
  }
  for (auto const &entry : before) {
    if (entry.second != std::make_pair(entry.first->lightSet(), entry.first->shadowSet())) {
      entry.first->sync(scene());
    }
  }
}

void HdHouCyclesSession::updateScene()
{
  if (_linksDirty) {
    const ccl::thread_scoped_lock lock(scene()->mutex);
    updateLinks();
  }

  ccl::Scene *scene = _session->scene.get();
  const ccl::thread_scoped_lock lock(scene->mutex);
  // A point cloud's attributes are found at (their offset - the points of the clouds before it), and Cycles takes a result
  // of -1 for "no attribute": a prim whose primvars are read would go black by chance. The clouds of a Points prim keep
  // the offsets they would have without those of curves, which come after them.
  // (they usually are last already: only geometry made since the last time can have come after them)
  size_t capsAtTheEnd = 0;
  for (size_t i = scene->geometry.size(); i > 0 && _caps.count(scene->geometry[i - 1]); i--) {
    capsAtTheEnd++;
  }
  std::vector<ccl::unique_ptr<ccl::Geometry>> caps;
  for (size_t i = 0; i < scene->geometry.size() && capsAtTheEnd != _caps.size(); i++) {
    if (_caps.count(scene->geometry[i])) {
      caps.push_back(scene->geometry.steal(i));
    }
  }
  for (ccl::unique_ptr<ccl::Geometry> &geometry : caps) {
    scene->geometry.erase(nullptr);
    scene->geometry.push_back(std::move(geometry));
  }
  // Embree's BVH of a point cloud keeps the cloud's offset in the array of points and Cycles' refit does not update it:
  // the clouds after one that changed size would read the wrong points, or crash. They have to be rebuilt.
  std::vector<size_t> pointOffsets;
  size_t pointCount = 0;
  for (ccl::Geometry *geometry : scene->geometry) {
    if (geometry->is_pointcloud()) {
      pointOffsets.push_back(pointCount);
      pointCount += static_cast<ccl::PointCloud *>(geometry)->num_points();
    }
  }
  if (pointOffsets != _pointOffsets) {
    for (ccl::Geometry *geometry : scene->geometry) {
      if (geometry->is_pointcloud()) {
        geometry->tag_update(scene, true);
      }
    }
    _pointOffsets = std::move(pointOffsets);
  }

  if (!_retiredShaders.empty()) {
    std::set<ccl::Node const *> used;
    for (ccl::Geometry *geometry : scene->geometry) {
      for (ccl::Node const *shader : geometry->get_used_shaders()) {
        used.insert(shader);
      }
    }
    auto unused = [&](ccl::Shader *shader) {
      if (used.count(shader)) {
        return false;
      }
      scene->delete_node(shader);
      return true;
    };
    _retiredShaders.erase(std::remove_if(_retiredShaders.begin(), _retiredShaders.end(), unused),
                          _retiredShaders.end());
  }

  // The world is the dome light's shader if there is one; otherwise a neutral grey that goes
  // black as soon as any other light exists (as Karma does)
  if (_backgroundReady && !scene->light_manager->need_update()) {
    return;
  }
  _backgroundReady = true;
  selectBackground(scene);
}

void HdHouCyclesSession::selectBackground(ccl::Scene *scene)
{
  if (_atmosphereActive && _atmosphereShader) {
    // Karma's atmosphere hides the dome behind it and covers the whole sky (its alpha is the atmosphere's opacity,
    // here 1: a Cycles background is opaque or not there at all)
    scene->background->set_shader(_atmosphereShader);
    scene->background->set_transparent(false);
    scene->background->set_portal_block(false);
    // Its `karma:object:lpetag` names the light group of the world (sky and dome alike)
    scene->background->set_lightgroup(ccl::ustring(_atmosphereInputs ? _atmosphereInputs->atmosphere.lpeTag : ""));
    scene->background->tag_update(scene);
    return;
  }

  ccl::Light *dome = nullptr;
  for (ccl::Light *light : scene->lights) {
    if (light->get_light_type() == ccl::LIGHT_BACKGROUND) {
      dome = light;
      break;
    }
  }

  scene->background->set_lightgroup(dome ? dome->get_lightgroup() : ccl::ustring());
  if (dome) {
    // Karma does not show the dome to the camera (transparent black behind the geometry), it
    // only lights the scene; do the same unless the light asks to be visible
    scene->background->set_shader(dome->get_shader());
    scene->background->set_transparent(!dome->get_use_camera());
    // Karma's portals also stop the dome light entering anywhere but through them (measured; core patch 0008)
    bool portals = false;
    for (ccl::Light *light : scene->lights) {
      portals |= light->get_is_portal();
    }
    scene->background->set_portal_block(portals);
  }
  else {
    scene->background->set_shader(scene->default_background);
    scene->background->set_portal_block(false);
    scene->background->set_transparent(true);
    for (ccl::ShaderNode *node : scene->default_background->graph->nodes) {
      if (node->is_a(ccl::BackgroundNode::get_node_type())) {
        static_cast<ccl::BackgroundNode *>(node)->set_color(
            ccl::make_float3(scene->lights.empty() && _geometryLights.empty() ? 0.5f : 0.f));
      }
    }
    scene->default_background->tag_update(scene);
  }
  scene->background->tag_update(scene);
}

namespace {

/// Hands an image computed in memory to Cycles' image manager.
class MemoryImageLoader final : public ccl::ImageLoader {
 public:
  MemoryImageLoader(std::vector<float> pixels, int width, int height)
      : _pixels(std::move(pixels)), _width(width), _height(height), _id(++_count)
  {
  }
  bool load_metadata(const ccl::ImageDeviceFeatures &, ccl::ImageMetaData &metadata) override
  {
    metadata.width = _width;
    metadata.height = _height;
    metadata.depth = 1;
    metadata.channels = 4;
    metadata.type = ccl::IMAGE_DATA_TYPE_FLOAT4;
    metadata.colorspace = ccl::u_colorspace_raw;
    return true;
  }
  bool load_pixels(const ccl::ImageMetaData &, void *pixels, const size_t size, const bool) override
  {
    std::memcpy(pixels, _pixels.data(), std::min(size, _pixels.size()) * sizeof(float));
    return true;
  }
  std::string name() const override { return "hdHouCycles sky atmosphere " + std::to_string(_id); }
  bool equals(const ccl::ImageLoader &other) const override
  {
    return _id == static_cast<MemoryImageLoader const &>(other)._id;
  }

 private:
  std::vector<float> _pixels;
  int _width, _height, _id;
  static inline std::atomic<int> _count{0};
};

/// A dome light's image as the world shows it through the atmosphere: its file, colour space, the transform of its
/// coordinates and the light's colour x intensity.
struct DomeTexture {
  std::string file;
  ccl::ustring colorSpace;
  ccl::Transform tfm;
  GfVec3f strength;
};

/// The world of the sky atmosphere: the ray's direction in the images' frame, then the camera image for camera rays
/// and the lighting image for the others, plus a textured dome through the atmosphere's transmittance. See
/// SkyAtmosphereImage for the mapping.
std::unique_ptr<ccl::ShaderGraph> atmosphereGraph(ccl::Scene *scene, SkyAtmosphereImage &image, DomeTexture const *dome)
{
  auto graph = std::make_unique<ccl::ShaderGraph>();
  auto math = [&](ccl::NodeMathType type, ccl::ShaderOutput *a, ccl::ShaderOutput *b, float vb = 0.f, float vc = 0.f) {
    auto *node = graph->create_node<ccl::MathNode>();
    node->set_math_type(type);
    node->set_value2(vb);
    node->set_value3(vc);
    graph->connect(a, node->input("Value1"));
    if (b) {
      graph->connect(b, node->input("Value2"));
    }
    return node->output("Value");
  };
  auto *coords = graph->create_node<ccl::TextureCoordinateNode>();
  auto *direction = graph->create_node<ccl::VectorMathNode>();
  direction->set_math_type(ccl::NODE_VECTOR_MATH_NORMALIZE);
  graph->connect(coords->output("Object"), direction->input("Vector1"));  // a background's Object is the direction
  auto dot = [&](GfVec3d const &axis) {
    auto *node = graph->create_node<ccl::VectorMathNode>();
    node->set_math_type(ccl::NODE_VECTOR_MATH_DOT_PRODUCT);
    node->set_vector2(ccl::make_float3(float(axis[0]), float(axis[1]), float(axis[2])));
    graph->connect(direction->output("Vector"), node->input("Vector1"));
    return node->output("Value");
  };
  ccl::ShaderOutput *x = dot(image.axisX), *y = dot(image.axisY), *z = dot(image.up);
  // u: the azimuth, into the columns between the two of padding
  const float interior = float(image.width - 2);
  ccl::ShaderOutput *u = math(ccl::NODE_MATH_MULTIPLY_ADD,
                              math(ccl::NODE_MATH_ARCTAN2, y, x),
                              nullptr,
                              interior / (float(image.width) * 2.f * float(M_PI)),
                              (0.5f * interior + 1.f) / float(image.width));
  // v = 0.5 + 0.5 sign(lat) sqrt(|lat| / (pi / 2))
  ccl::ShaderOutput *latitude = math(ccl::NODE_MATH_ARCSINE, z, nullptr);
  ccl::ShaderOutput *s = math(ccl::NODE_MATH_SQRT,
                              math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_ABSOLUTE, latitude, nullptr), nullptr, float(2.0 / M_PI)),
                              nullptr);
  ccl::ShaderOutput *v = math(ccl::NODE_MATH_MULTIPLY_ADD,
                              math(ccl::NODE_MATH_MULTIPLY, s, math(ccl::NODE_MATH_SIGN, latitude, nullptr)),
                              nullptr,
                              0.5f,
                              0.5f);
  auto *uv = graph->create_node<ccl::CombineXYZNode>();
  graph->connect(u, uv->input("X"));
  graph->connect(v, uv->input("Y"));
  auto texture = [&](std::vector<float> &pixels) {
    auto *node = graph->create_node<ccl::ImageTextureNode>();
    node->set_interpolation(ccl::INTERPOLATION_LINEAR);
    node->set_extension(ccl::EXTENSION_EXTEND);
    node->set_colorspace(ccl::u_colorspace_raw);
    node->set_alpha_type(ccl::IMAGE_ALPHA_IGNORE);
    node->handle = scene->image_manager->add_image(
        std::make_unique<MemoryImageLoader>(std::move(pixels), image.width, image.height), node->image_params());
    graph->connect(uv->output("Vector"), node->input("Vector"));
    return node->output("Color");
  };
  auto *path = graph->create_node<ccl::LightPathNode>();
  auto cameraOrNot = [&](ccl::ShaderOutput *lighting, ccl::ShaderOutput *camera) {
    auto *mix = graph->create_node<ccl::MixNode>();
    mix->set_mix_type(ccl::NODE_MIX_BLEND);
    graph->connect(path->output("Is Camera Ray"), mix->input("Fac"));
    graph->connect(lighting, mix->input("Color1"));
    graph->connect(camera, mix->input("Color2"));
    return mix->output("Color");
  };
  auto vectorMath = [&](ccl::NodeVectorMathType type, ccl::ShaderOutput *a, ccl::ShaderOutput *b) {
    auto *node = graph->create_node<ccl::VectorMathNode>();
    node->set_math_type(type);
    graph->connect(a, node->input("Vector1"));
    graph->connect(b, node->input("Vector2"));
    return node->output("Vector");
  };
  ccl::ShaderOutput *color = cameraOrNot(texture(image.lighting), texture(image.camera));
  if (dome) {
    // The dome's own texture, as its light maps it, times what the atmosphere lets through
    auto *domeCoords = graph->create_node<ccl::TextureCoordinateNode>();
    domeCoords->set_ob_tfm(dome->tfm);
    domeCoords->set_use_transform(true);
    auto *env = graph->create_node<ccl::EnvironmentTextureNode>();
    env->set_filename(ccl::ustring(dome->file));
    env->set_colorspace(dome->colorSpace);
    graph->connect(domeCoords->output("Object"), env->input("Vector"));
    auto *scaled = graph->create_node<ccl::VectorMathNode>();
    scaled->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
    scaled->set_vector2(ccl::make_float3(dome->strength[0], dome->strength[1], dome->strength[2]));
    graph->connect(env->output("Color"), scaled->input("Vector1"));
    ccl::ShaderOutput *through = cameraOrNot(texture(image.throughLighting), texture(image.throughCamera));
    color = vectorMath(ccl::NODE_VECTOR_MATH_ADD, color, vectorMath(ccl::NODE_VECTOR_MATH_MULTIPLY, through, scaled->output("Vector")));
  }
  auto *background = graph->create_node<ccl::BackgroundNode>();
  background->set_strength(1.f);
  graph->connect(color, background->input("Color"));
  graph->connect(background->output("Background"), graph->output()->input("Surface"));
  return graph;
}

GfVec3f toGf(ccl::float3 const &v)
{
  return GfVec3f(v.x, v.y, v.z);
}

/// The mean of a lat-long image over the sphere (rows weighted by the cosine of their latitude), in the scene's
/// linear colour space: what a dome with that texture sheds on average. Read once per file, from a MIP level about
/// 256 wide if it has some, and every few rows of a big one.
GfVec3f latLongMean(std::string const &file, ccl::ustring colorSpace)
{
  static std::mutex mutex;
  static std::map<std::pair<std::string, std::string>, GfVec3f> cache;
  const std::lock_guard<std::mutex> lock(mutex);
  const auto key = std::make_pair(file, colorSpace.string());
  if (auto it = cache.find(key); it != cache.end()) {
    return it->second;
  }
  GfVec3f mean(1.f);
  if (auto input = OIIO::ImageInput::open(file)) {
    int level = 0;
    OIIO::ImageSpec spec = input->spec(0, 0);
    for (int l = 1; spec.width > 256; l++) {
      const OIIO::ImageSpec next = input->spec(0, l);
      if (next.width <= 0 || next.width < 64) {
        break;
      }
      level = l;
      spec = next;
    }
    const int channels = std::min(spec.nchannels, 3);
    const int band = std::max(spec.tile_height, 1);  // rows read at once
    const int stride = std::max(band, (spec.height / 256) / band * band);
    std::vector<float> rows(size_t(spec.width) * band * channels);
    double sum[3] = {0.0, 0.0, 0.0}, weight = 0.0;
    for (int y = 0; y < spec.height; y += stride) {
      const int end = std::min(y + band, spec.height);
      const bool ok = spec.tile_width > 0 ?
                          input->read_tiles(0, level, spec.x, spec.x + spec.width, spec.y + y, spec.y + end, 0, 1, 0,
                                            channels, OIIO::TypeDesc::FLOAT, rows.data()) :
                          input->read_scanlines(0, level, spec.y + y, spec.y + end, 0, 0, channels,
                                                OIIO::TypeDesc::FLOAT, rows.data());
      if (!ok) {
        break;
      }
      for (int j = 0; j < end - y; j++) {
        const double w = std::cos(M_PI * ((y + j + 0.5) / spec.height - 0.5));
        for (int i = 0; i < spec.width; i++) {
          float const *p = &rows[(size_t(j) * spec.width + i) * channels];
          for (int c = 0; c < 3; c++) {
            sum[c] += w * p[std::min(c, channels - 1)];
          }
        }
        weight += w * spec.width;
      }
    }
    if (weight > 0.0) {
      mean = GfVec3f(float(sum[0] / weight), float(sum[1] / weight), float(sum[2] / weight));
      // A mean of the encoded values: close enough for the light the atmosphere scatters
      const bool srgb = colorSpace == ccl::u_colorspace_srgb ||
                        (colorSpace == ccl::u_colorspace_auto && spec.format.basetype != OIIO::TypeDesc::FLOAT &&
                         spec.format.basetype != OIIO::TypeDesc::HALF);
      if (srgb) {
        for (int c = 0; c < 3; c++) {
          mean[c] = mean[c] <= 0.04045f ? mean[c] / 12.92f : std::pow((mean[c] + 0.055f) / 1.055f, 2.4f);
        }
      }
      else if (colorSpace != ccl::u_colorspace_auto) {
        if (ccl::ColorSpaceProcessor *processor = ccl::ColorSpaceManager::get_processor(colorSpace)) {
          ccl::ColorSpaceManager::to_scene_linear(processor, mean.data(), 3);
        }
      }
    }
  }
  cache[key] = mean;
  return mean;
}

/// Cycles' Nishita sky in the place of Karma's model. Its constants are fixed (scale heights 8000 m and 1200 m, a
/// Mie anisotropy of 0.76, the ozone tent of 10 to 40 km), so the atmosphere is taken by its optical depths, which
/// do not depend on the scene's unit: Nishita's coefficients at 560 nm against the green ones of the prim.
struct NishitaSky {
  float elevation = 0.f;  // of the sun above the camera's horizon
  float altitude = 0.f;   // of the camera, in Nishita's metres
  float air = 1.f, dust = 1.f, ozone = 1.f;
  ccl::Transform frame;  // world direction -> the sky's (Z up, the sun towards +Y)

  NishitaSky(SkyAtmosphere const &a, GfVec3d const &camera, GfVec3d const &towardsSun)
  {
    const GfVec3d up = (camera - a.planetCenter).GetNormalized();
    elevation = float(std::asin(GfClamp(GfDot(towardsSun, up), -1.0, 1.0)));
    const double metres = 8000.0 / std::max(double(a.rayleighDist), 1e-9);
    altitude = float(std::max(((camera - a.planetCenter).GetLength() - a.seaLevel) * metres, 0.0));
    air = a.rayleigh[1] * a.rayleighDist / (1.150e-5f * 8000.f);
    dust = a.mieScatter[1] * a.mieDist / (2e-5f * 1200.f);
    ozone = a.extraAbsorb[1] * a.extraWidth / (2.090e-6f * 30000.f);
    GfVec3d x = towardsSun - GfDot(towardsSun, up) * up;
    if (x.GetLength() < 1e-9) {  // the sun at the zenith: any horizontal axis
      x = std::abs(up[0]) < 0.9 ? GfVec3d(1, 0, 0) : GfVec3d(0, 1, 0);
      x -= GfDot(x, up) * up;
    }
    // Nishita's sun at rotation 0 is towards +Y (texture and disc alike)
    const GfVec3d y = x.GetNormalized();
    x = GfCross(y, up);
    frame.x = ccl::make_float4(float(x[0]), float(x[1]), float(x[2]), 0.f);
    frame.y = ccl::make_float4(float(y[0]), float(y[1]), float(y[2]), 0.f);
    frame.z = ccl::make_float4(float(up[0]), float(up[1]), float(up[2]), 0.f);
  }

  /// The irradiance of a sun at `sunElevation` reaching the camera (top: as it enters the atmosphere), in the
  /// scene's linear RGB: Nishita's sun disc radiance times its solid angle.
  GfVec3f sun(ccl::Scene *scene, float sunElevation, float angle, bool top) const
  {
    const float diameter = std::max(angle, 0.0005f);
    float bottomXyz[3], topXyz[3];
    SKY_nishita_skymodel_precompute_sun(
        sunElevation, diameter, GfClamp(altitude, 1.f, 59999.f), top ? 0.f : air, top ? 0.f : dust, bottomXyz, topXyz);
    const float solidAngle = 2.f * float(M_PI) * (1.f - std::cos(0.5f * diameter));
    const float x = 0.5f * (bottomXyz[0] + topXyz[0]) * solidAngle, y = 0.5f * (bottomXyz[1] + topXyz[1]) * solidAngle,
                z = 0.5f * (bottomXyz[2] + topXyz[2]) * solidAngle;
    const ccl::float3 rec709 = ccl::make_float3(3.2404542f * x - 1.5371385f * y - 0.4985314f * z,
                                                -0.9692660f * x + 1.8760108f * y + 0.0415560f * z,
                                                0.0556434f * x - 0.2040259f * y + 1.0572252f * z);
    return toGf(scene->shader_manager->rec709_to_scene_linear(rec709));
  }

  /// What reaches the camera of a sun at `sunElevation`: 0 below the horizon (Nishita's ground is opaque)
  GfVec3f transmittance(ccl::Scene *scene, float sunElevation, float angle) const
  {
    if (sunElevation < -0.5f * angle) {
      return GfVec3f(0.f);
    }
    const GfVec3f top = sun(scene, sunElevation, angle, true), down = sun(scene, sunElevation, angle, false);
    return GfVec3f(top[0] > 0.f ? down[0] / top[0] : 0.f, top[1] > 0.f ? down[1] / top[1] : 0.f,
                   top[2] > 0.f ? down[2] / top[2] : 0.f);
  }
};

/// The world of the sky atmosphere drawn by Nishita, scaled so that its sun entering the atmosphere has the light's
/// irradiance (and colour). No sun disc: the distant light is the visible sun, as with Karma's model.
std::unique_ptr<ccl::ShaderGraph> nishitaGraph(NishitaSky const &sky, GfVec3f const &scale)
{
  auto graph = std::make_unique<ccl::ShaderGraph>();
  auto *coords = graph->create_node<ccl::TextureCoordinateNode>();
  coords->set_ob_tfm(ccl::transform_inverse(sky.frame));  // the node applies the inverse
  coords->set_use_transform(true);
  auto *node = graph->create_node<ccl::SkyTextureNode>();
  node->set_sky_type(ccl::NODE_SKY_NISHITA);
  node->set_sun_disc(false);
  node->set_sun_elevation(sky.elevation);
  node->set_sun_rotation(0.f);
  node->set_altitude(sky.altitude);
  node->set_air_density(sky.air);
  node->set_dust_density(sky.dust);
  node->set_ozone_density(sky.ozone);
  graph->connect(coords->output("Object"), node->input("Vector"));
  auto *scaled = graph->create_node<ccl::VectorMathNode>();
  scaled->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
  scaled->set_vector2(ccl::make_float3(scale[0], scale[1], scale[2]));
  graph->connect(node->output("Color"), scaled->input("Vector1"));
  auto *background = graph->create_node<ccl::BackgroundNode>();
  background->set_strength(1.f);
  graph->connect(scaled->output("Vector"), background->input("Color"));
  graph->connect(background->output("Background"), graph->output()->input("Surface"));
  return graph;
}

}  // namespace

void HdHouCyclesSession::setSkyAtmosphere(SdfPath const &id, SkyAtmosphere const *atmosphere)
{
  const std::lock_guard<std::mutex> lock(_atmosphereMutex);
  if (atmosphere) {
    _atmospheres[id] = *atmosphere;
  }
  else {
    _atmospheres.erase(id);
  }
}

void HdHouCyclesSession::setNishitaSun(ccl::Light const *light, bool on)
{
  const std::lock_guard<std::mutex> lock(_atmosphereMutex);
  if (on) {
    _nishitaSuns.insert(light);
  }
  else {
    _nishitaSuns.erase(light);
  }
}

bool HdHouCyclesSession::updateSkyAtmosphere()
{
  ccl::Scene *scene = _session->scene.get();
  std::unique_ptr<AtmosphereInputs> inputs;
  std::set<ccl::Light const *> nishitaSuns;
  {
    const std::lock_guard<std::mutex> lock(_atmosphereMutex);
    if (!_atmospheres.empty()) {
      inputs = std::make_unique<AtmosphereInputs>();
      inputs->atmosphere = _atmospheres.begin()->second;
      nishitaSuns = _nishitaSuns;
      static std::once_flag warned;
      if (_atmospheres.size() > 1) {
        std::call_once(warned, [&] {
          TF_WARN("%zu Karma Sky Atmospheres: only %s is rendered", _atmospheres.size(),
                  _atmospheres.begin()->first.GetText());
        });
      }
    }
  }

  // The distant lights at the strength their prims gave them (not the dimmed one set here before)
  std::vector<ccl::Light *> distant;
  std::map<ccl::Light *, std::pair<GfVec3f, GfVec3f>> dimmed;
  for (ccl::Light *light : scene->lights) {
    if (light->get_light_type() != ccl::LIGHT_DISTANT) {
      if (inputs && light->get_light_type() == ccl::LIGHT_BACKGROUND && light->get_is_enabled()) {
        inputs->dome = toGf(light->get_strength());
        inputs->domeVisible = light->get_use_camera();
        // A textured dome (see HdHouCyclesLight::populateShader): its image and the transform of its coordinates
        ccl::Shader const *shader = light->get_shader();
        const size_t count = shader && shader->graph ? shader->graph->nodes.size() : 0;
        for (size_t n = 0; n < count; n++) {
          ccl::ShaderNode *node = shader->graph->nodes[n];
          if (!node->is_a(ccl::EnvironmentTextureNode::get_node_type())) {
            continue;
          }
          auto *env = static_cast<ccl::EnvironmentTextureNode *>(node);
          ccl::ShaderInput *vector = env->input("Vector");
          if (env->get_filename().empty() || !vector->link ||
              !vector->link->parent->is_a(ccl::TextureCoordinateNode::get_node_type()))
          {
            continue;
          }
          inputs->domeTexture = env->get_filename().string();
          inputs->domeColorSpace = env->get_colorspace().string();
          inputs->domeTfm = static_cast<ccl::TextureCoordinateNode *>(vector->link->parent)->get_ob_tfm();
          break;
        }
      }
      continue;
    }
    const GfVec3f current = toGf(light->get_strength());
    auto it = _dimmedLights.find(light);
    const GfVec3f synced = it != _dimmedLights.end() && it->second.second == current ? it->second.first : current;
    dimmed[light] = {synced, current};
    if (inputs) {
      const ccl::float3 towards = -ccl::normalize(light->get_dir());
      // Nishita's sun: the brightest distant light that asks for it
      if (nishitaSuns.count(light) &&
          (inputs->nishitaSun < 0 || GfDot(synced, GfVec3f(1.f)) > GfDot(inputs->lights[inputs->nishitaSun].irradiance, GfVec3f(1.f))))
      {
        inputs->nishitaSun = int(inputs->lights.size());
      }
      distant.push_back(light);
      inputs->lights.push_back({GfVec3d(towards.x, towards.y, towards.z), synced});
    }
  }

  bool changed = false;
  if (!inputs) {
    // Gone: the lights get their own strength back and the world is chosen again
    for (auto &entry : dimmed) {
      if (entry.second.first != entry.second.second) {
        GfVec3f const &s = entry.second.first;
        entry.first->set_strength(ccl::make_float3(s[0], s[1], s[2]));
        entry.first->tag_update(scene);
        changed = true;
      }
    }
    _dimmedLights.clear();
    if (_atmosphereActive) {
      _atmosphereActive = false;
      _atmosphereInputs.reset();
      _retiredShaders.push_back(_atmosphereShader);
      _atmosphereShader = nullptr;
      selectBackground(scene);
      changed = true;
    }
    return changed;
  }

  inputs->camera = _view.position;
  inputs->rows = _settings.skyAtmosphereResolution();
  SkyAtmosphere const &a = inputs->atmosphere;
  auto altitude = [&](GfVec3d const &p) { return (p - a.planetCenter).GetLength() - a.seaLevel; };
  bool recompute = !_atmosphereInputs || _atmosphereInputs->atmosphere != a ||
                   _atmosphereInputs->dome != inputs->dome || _atmosphereInputs->domeVisible != inputs->domeVisible ||
                   _atmosphereInputs->domeTexture != inputs->domeTexture ||
                   _atmosphereInputs->domeColorSpace != inputs->domeColorSpace ||
                   std::memcmp(&_atmosphereInputs->domeTfm, &inputs->domeTfm, sizeof(ccl::Transform)) != 0 ||
                   _atmosphereInputs->rows != inputs->rows || _atmosphereInputs->nishitaSun != inputs->nishitaSun ||
                   _atmosphereInputs->lights.size() != inputs->lights.size();
  for (size_t i = 0; !recompute && i < inputs->lights.size(); i++) {
    recompute = _atmosphereInputs->lights[i].irradiance != inputs->lights[i].irradiance ||
                (_atmosphereInputs->lights[i].towardsLight - inputs->lights[i].towardsLight).GetLength() > 1e-6;
  }
  if (!recompute) {
    // The camera: a change of altitude above 1 % (and a hundredth of the Rayleigh scale height), or of the local up
    const double before = altitude(_atmosphereInputs->camera), now = altitude(inputs->camera);
    const GfVec3d upBefore = (_atmosphereInputs->camera - a.planetCenter).GetNormalized();
    const GfVec3d upNow = (inputs->camera - a.planetCenter).GetNormalized();
    recompute = std::abs(now - before) > 0.01 * std::abs(before) + 0.01 * a.rayleighDist ||
                (upBefore - upNow).GetLength() > 1e-4;  // 640 m sideways on the Earth
  }

  if (recompute) {
    if (!_atmosphereShader) {
      _atmosphereShader = scene->create_node<ccl::Shader>();
      _atmosphereShader->name = "hdHouCycles_sky_atmosphere";
    }
    if (inputs->nishitaSun >= 0) {
      // Cycles' Nishita sky: the sun's direction and irradiance from the light, each light dimmed by Nishita's air
      SkyAtmosphereLight const &sun = inputs->lights[inputs->nishitaSun];
      const NishitaSky sky(a, inputs->camera, sun.towardsLight);
      const GfVec3f top = sky.sun(scene, sky.elevation, distant[inputs->nishitaSun]->get_angle(), true);
      const GfVec3f scale(top[0] > 0.f ? sun.irradiance[0] / top[0] : 0.f, top[1] > 0.f ? sun.irradiance[1] / top[1] : 0.f,
                          top[2] > 0.f ? sun.irradiance[2] / top[2] : 0.f);
      _atmosphereShader->set_graph(nishitaGraph(sky, scale));
      _atmosphereTransmittance.clear();
      const GfVec3d up = (inputs->camera - a.planetCenter).GetNormalized();
      for (size_t i = 0; i < inputs->lights.size(); i++) {
        const float elevation = float(std::asin(GfClamp(GfDot(inputs->lights[i].towardsLight, up), -1.0, 1.0)));
        _atmosphereTransmittance.push_back(sky.transmittance(scene, elevation, distant[i]->get_angle()));
      }
    }
    else {
      // A textured dome scatters and lights the ground with its mean; the world shows the image itself
      const bool textured = !inputs->domeTexture.empty();
      const DomeTexture domeTexture{inputs->domeTexture, ccl::ustring(inputs->domeColorSpace), inputs->domeTfm, inputs->dome};
      const GfVec3f domeMean =
          textured ? GfCompMult(inputs->dome, latLongMean(domeTexture.file, domeTexture.colorSpace)) : inputs->dome;
      SkyAtmosphereImage image = computeSkyAtmosphere(
          a, inputs->camera, inputs->lights, domeMean, inputs->domeVisible, textured, inputs->rows + 2, inputs->rows);
      _atmosphereShader->set_graph(atmosphereGraph(scene, image, textured ? &domeTexture : nullptr));
      _atmosphereTransmittance = image.transmittance;
    }
    _atmosphereShader->tag_update(scene);
    _atmosphereInputs = std::move(inputs);
    _atmosphereActive = true;
    selectBackground(scene);
    changed = true;
  }

  // Each distant light loses what the atmosphere takes on its way down to the camera's altitude
  _dimmedLights.clear();
  for (size_t i = 0; i < distant.size(); i++) {
    ccl::Light *light = distant[i];
    auto const &strengths = dimmed[light];
    GfVec3f want = strengths.first;
    if (i < _atmosphereTransmittance.size()) {
      want = GfCompMult(want, _atmosphereTransmittance[i]);
    }
    if (want != strengths.second) {
      light->set_strength(ccl::make_float3(want[0], want[1], want[2]));
      light->tag_update(scene);
      changed = true;
    }
    _dimmedLights[light] = {strengths.first, want};
  }
  return changed;
}

ccl::Scene *HdHouCyclesSession::scene() const
{
  return _session->scene.get();
}

bool HdHouCyclesSession::isRenderFinished() const
{
  // A device error ends the render (out of GPU memory, kernels that do not load): no tile will ever come, and husk
  // would wait for ever. The image stays as it is, the message says why.
  if (_session->progress.get_error()) {
    if (!_errorReported.exchange(true)) {
      std::fprintf(stderr, "hdHouCycles: error: rendering on '%s' failed: %s\n",
                   _session->params.device.description.c_str(), _session->progress.get_error_message().c_str());
      endHuskAfterError(_session->params.device.type != ccl::DEVICE_CPU);
    }
    return true;
  }
  if (!_tileWritten) {
    return false;
  }

  // The session thread reports "Rendering Done" once the scheduler has no more work, which also
  // covers adaptive sampling stopping before the requested number of samples
  std::string status, substatus;
  _session->progress.get_status(status, substatus);
  return status == "Rendering Done";
}

void HdHouCyclesSession::countGeometry(ccl::Scene *scene)
{
  GeometryCounts counts;
  counts.objects = double(scene->objects.size());
  for (ccl::Geometry const *geometry : scene->geometry) {
    if (!geometry->is_mesh()) {
      continue;
    }
    auto const *mesh = static_cast<ccl::Mesh const *>(geometry);
    counts.meshes++;
    counts.triangles += double(mesh->num_triangles());
    counts.vertices += double(mesh->get_verts().size());
    counts.subdFaces += double(mesh->get_num_subd_faces());
    for (ccl::AttributeSet const *set : {&mesh->attributes, &mesh->subd_attributes}) {
      for (ccl::Attribute const &attribute : set->attributes) {
        counts.attributeBytes += double(attribute.buffer.size());
      }
    }
  }
  const std::lock_guard<std::mutex> lock(_countsMutex);
  _counts = counts;
}

void HdHouCyclesSession::noteMotionStats(ccl::Scene const &scene)
{
  MotionStats stats;
  for (ccl::Object const *object : scene.objects) {
    if (object->get_motion().size() > 1) {
      stats.objects++;
      stats.maxSteps = std::max(stats.maxSteps, int(object->get_motion().size()));
    }
  }
  for (ccl::Geometry const *geom : scene.geometry) {
    ccl::Attribute const *attr = geom->attributes.find(ccl::ATTR_STD_MOTION_VERTEX_POSITION);
    if (!attr && geom->is_mesh()) {  // a subdivision surface before it is diced: the steps of its control points
      attr = static_cast<ccl::Mesh const *>(geom)->subd_attributes.find(ccl::ATTR_STD_MOTION_VERTEX_POSITION);
    }
    if (!geom->get_use_motion_blur() || !attr) {
      continue;
    }
    stats.geometry++;
    stats.maxSteps = std::max(stats.maxSteps, int(geom->get_motion_steps()));
    stats.vertexSteps += double(attr->buffer.size() / std::max<size_t>(attr->data_sizeof(), 1));
  }
  const std::lock_guard<std::mutex> lock(_aovMutex);
  _motionStats = stats;
}

VtDictionary HdHouCyclesSession::renderStats() const
{
  double totalTime = 0.0, renderTime = 0.0;
  _session->progress.get_time(totalTime, renderTime);
  std::string status, substatus;
  _session->progress.get_status(status, substatus);

  const bool finished = isRenderFinished();
  const int target = std::max(_session->params.samples, 1);
  // Adaptive sampling and the time limit can end a render before the requested samples, and
  // Cycles zeroes its own counter when the render ends: use the per-pixel count of the tiles
  int done = std::max(_session->progress.get_current_sample(), _samplesDone.load());
  done = std::min(done, target);

  VtDictionary stats;
  stats["percentDone"] = finished ? 100.0 : 100.0 * done / target;
  stats["numCompletedSamples"] = done;
  stats["totalSamples"] = target;
  stats["renderTime"] = renderTime;  // seconds
  stats["totalTime"] = totalTime;
  stats["renderStatus"] = status;
  stats["converged"] = finished;
  stats["device"] = deviceDescription(_session->params.device);
  if (_session->params.device.multi_devices.empty()) {  // a multi device does not add up the memory of its GPUs
    stats["peakMemory"] = double(_session->stats.mem_peak);  // bytes on the device, as Cycles counts them
    stats["totalMemory"] = double(_session->stats.mem_used);
  }

  // The keys Houdini's own statistics read (the viewport's render stats, the Render Stats panel: HUSD_RENDERSTATS_TOKENS, which
  // also has percentDone and peakMemory above): elapsed time, progress and the two lines of text it shows
  stats["fractionDone"] = finished ? 1.0 : double(done) / target;
  stats["totalClockTime"] = renderTime;
  stats["rendererStage"] = std::string(finished ? "Done" : "Rendering");
  char line[160];
  std::snprintf(line, sizeof(line), "Sample %d of %d", done, target);
  stats["renderProgressAnnotation"] = std::string(line);
  stats["renderStatsAnnotation"] = deviceDescription(_session->params.device);
  // what the scene held at the last render start (countGeometry)
  const GeometryCounts counts = geometryCounts();
  stats["cycles:geometry:objects"] = counts.objects;
  stats["cycles:geometry:meshes"] = counts.meshes;
  stats["cycles:geometry:triangles"] = counts.triangles;
  stats["cycles:geometry:vertices"] = counts.vertices;
  stats["cycles:geometry:subd_faces"] = counts.subdFaces;
  stats["cycles:geometry:attribute_bytes"] = counts.attributeBytes;
  // threads that diced the subdivision surfaces in the last scene update that diced any (core patch 0050)
  stats["cycles:geometry:dicing_threads"] = _session->scene->dicing_threads.load();
  // entries of the stitching maps the diced meshes keep after the last scene update (core patch 0051: none once displaced, none
  // without true displacement)
  stats["cycles:geometry:stitching_map_entries"] = double(_session->scene->stitching_map_entries.load());
  // the lights the kernel holds and the nodes of the hierarchy rays find them through (core patch 0052; 0: every light is tested)
  stats["cycles:lights:count"] = _session->scene->dscene.data.integrator.num_lights;
  stats["cycles:lights:hierarchy_nodes"] = _session->scene->dscene.data.integrator.num_light_bvh_nodes;

  const std::lock_guard<std::mutex> aovLock(_aovMutex);
  // The motion the scene carries (husk writes these into the EXR header, as every statistic)
  stats["motionObjects"] = _motionStats.objects;
  stats["motionGeometry"] = _motionStats.geometry;
  stats["motionStepsMax"] = _motionStats.maxSteps;
  stats["motionVertexSteps"] = _motionStats.vertexSteps;
  // Cryptomatte manifests. husk writes every statistic as an EXR header attribute, so these arrive
  // as the `cryptomatte/<key>/{name,hash,conversion,manifest}` attributes Cryptomatte readers look
  // for (the key is the first 7 hex digits of the hash of the layer name). Karma's own delegate
  // gets them written by husk; for other delegates this is the only way in.
  for (AovSpec const &spec : _aovSpecs) {
    if (spec.cryptoType < 0 || spec.cryptoType > 2 || spec.cryptoLayer >= 0) {
      continue;
    }
    const std::string name = spec.cryptoType == 0 ? "CryptoObject" : spec.cryptoType == 1 ? "CryptoMaterial" : "CryptoAsset";
    char key[16];
    std::snprintf(key, sizeof(key), "%08x", ccl::util_murmur_hash3(name.c_str(), name.length(), 0));
    const std::string prefix = std::string("cryptomatte/") + std::string(key, 7) + "/";
    stats[prefix + "name"] = name;
    stats[prefix + "hash"] = std::string("MurmurHash3_32");
    stats[prefix + "conversion"] = std::string("uint32_to_float32");
    stats[prefix + "manifest"] = cryptomatteManifest(spec.cryptoType);
  }
  return stats;
}

void HdHouCyclesSession::addAovOutputs(ccl::ShaderGraph *graph) const
{
  for (PrimvarAov const &aov : _primvarAovs) {
    if (aov.kind == AovSpec::ShaderKind::Material) {
      continue;  // the material translation writes these where the material exports them
    }
    bool exists = false;
    for (ccl::ShaderNode *node : graph->nodes) {
      auto *existing = dynamic_cast<ccl::OutputAOVNode *>(node);
      exists |= existing && existing->get_name() == ccl::ustring(aov.pass);
    }
    if (exists) {
      continue;
    }
    ccl::ShaderOutput *source = nullptr;
    switch (aov.kind) {
      case AovSpec::ShaderKind::TrueNormal: {
        auto *geometry = graph->create_node<ccl::GeometryNode>();
        source = geometry->output("True Normal");
        break;
      }
      case AovSpec::ShaderKind::InstanceId:
      case AovSpec::ShaderKind::ElementId: {
        // Both are attributes the delegate writes: `hc_instance` on every object, `hc_element` per face
        auto *attribute = graph->create_node<ccl::AttributeNode>();
        attribute->set_attribute(ccl::ustring(aov.kind == AovSpec::ShaderKind::InstanceId ? "hc_instance" : "hc_element"));
        source = attribute->output("Fac");
        break;
      }
      case AovSpec::ShaderKind::Velocity: {
        // The object attributes hold the rows of (Dlast - Dfirst), see HdHouCyclesObjectSet::sync: velocity = rows . P + translation.
        // Every object has them while the AOV is bound: a missing attribute reads 1 in its alpha
        auto *position = graph->create_node<ccl::GeometryNode>();
        auto *combine = graph->create_node<ccl::CombineXYZNode>();
        static const char *const names[3] = {"hc_velocity_x", "hc_velocity_y", "hc_velocity_z"};
        static const char *const axes[3] = {"X", "Y", "Z"};
        for (int r = 0; r < 3; r++) {
          auto *attribute = graph->create_node<ccl::AttributeNode>();
          attribute->set_attribute(ccl::ustring(names[r]));
          auto *dot = graph->create_node<ccl::VectorMathNode>();
          dot->set_math_type(ccl::NODE_VECTOR_MATH_DOT_PRODUCT);
          graph->connect(attribute->output("Color"), dot->input("Vector1"));
          graph->connect(position->output("Position"), dot->input("Vector2"));
          auto *add = graph->create_node<ccl::MathNode>();
          add->set_math_type(ccl::NODE_MATH_ADD);
          graph->connect(dot->output("Value"), add->input("Value1"));
          graph->connect(attribute->output("Alpha"), add->input("Value2"));
          graph->connect(add->output("Value"), combine->input(axes[r]));
        }
        // A deforming mesh adds the move of its points, from the prim's space. Anything else has no such attribute and reads 0
        auto *points = graph->create_node<ccl::AttributeNode>();
        points->set_attribute(ccl::ustring("hc_point_move"));
        auto *toWorld = graph->create_node<ccl::VectorTransformNode>();
        toWorld->set_transform_type(ccl::NODE_VECTOR_TRANSFORM_TYPE_VECTOR);
        toWorld->set_convert_from(ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT);
        toWorld->set_convert_to(ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD);
        graph->connect(points->output("Vector"), toWorld->input("Vector"));
        auto *sum = graph->create_node<ccl::VectorMathNode>();
        sum->set_math_type(ccl::NODE_VECTOR_MATH_ADD);
        graph->connect(combine->output("Vector"), sum->input("Vector1"));
        graph->connect(toWorld->output("Vector"), sum->input("Vector2"));
        source = sum->output("Vector");
        break;
      }
      case AovSpec::ShaderKind::SssMask:
      case AovSpec::ShaderKind::CoatMask: {
        // The weight of the closure in this material: the input of the Principled BSDF (a link or a value),
        // 1 for a Subsurface Scattering node. Written below, once the output node exists
        break;
      }
      default: {
        auto *attribute = graph->create_node<ccl::AttributeNode>();
        attribute->set_attribute(ccl::ustring(aov.primvar));
        source = attribute->output(aov.color ? "Color" : "Fac");
        break;
      }
    }
    auto *output = graph->create_node<ccl::OutputAOVNode>();
    output->set_name(ccl::ustring(aov.pass));
    if (aov.kind == AovSpec::ShaderKind::SssMask || aov.kind == AovSpec::ShaderKind::CoatMask) {
      const bool sss = aov.kind == AovSpec::ShaderKind::SssMask;
      for (ccl::ShaderNode *node : graph->nodes) {
        if (auto *principled = dynamic_cast<ccl::PrincipledBsdfNode *>(node)) {
          ccl::ShaderInput *weight = principled->input(sss ? "Subsurface Weight" : "Coat Weight");
          if (weight->link) {
            graph->connect(weight->link, output->input("Value"));
            break;
          }
          const float value = principled->get_float(weight->socket_type);
          if (value > 0.f) {
            output->input("Value")->set(value);
            break;
          }
        }
        else if (sss && dynamic_cast<ccl::SubsurfaceScatteringNode *>(node)) {
          output->input("Value")->set(1.f);
          break;
        }
      }
      continue;
    }
    graph->connect(source, output->input(aov.color ? "Color" : "Value"));
  }
}

void HdHouCyclesSession::rebuildMaterialsForAovs(HdRenderIndex &index)
{
  // A shader graph is finalised in place the first time it is used and cannot take more nodes, so the
  // materials are built again. Outputs of AOVs that are gone are dropped with the old graph
  buildDefaultSurfaces();
  for (SdfPath const &id : index.GetSprimSubtree(HdPrimTypeTokens->material, SdfPath::AbsoluteRootPath())) {
    if (auto *material = dynamic_cast<HdHouCyclesMaterial *>(index.GetSprim(HdPrimTypeTokens->material, id))) {
      material->rebuild(this, scene());
    }
  }
}

void HdHouCyclesSession::syncAovBindings(HdRenderPassAovBindingVector const &bindings)
{
  ccl::Scene *const scene = _session->scene.get();

  const ccl::vector<ccl::Pass *> &passes = scene->passes;
  scene->delete_nodes(ccl::set<ccl::Pass *>(passes.begin(), passes.end()));

  std::vector<AovSpec> specs;
  std::set<std::string> created;
  for (HdRenderPassAovBinding const &binding : bindings) {
    specs.push_back(resolveAov(binding));
    if (auto *buffer = static_cast<HdHouCyclesRenderBuffer *>(binding.renderBuffer);
        buffer && binding.aovSettings.count(TfToken("sourceType")) && !wantsIntegerOutput(binding))
    {
      buffer->ConvertIntToFloat();
    }
    AovSpec const &spec = specs.back();
    if (!spec.supported) {
      // husk does not print Tf warnings
      std::fprintf(stderr, "hdHouCycles: warning: AOV '%s' is left empty: %s\n",
                   binding.aovName.GetText(), spec.note.c_str());
    }
    else if (!spec.note.empty()) {
      std::fprintf(stderr, "hdHouCycles: warning: AOV '%s' is approximate: %s\n",
                   binding.aovName.GetText(), spec.note.c_str());
    }
    for (AovSpec::Part const &part : spec.parts) {
      if (part.type == ccl::PASS_CRYPTOMATTE) {
        continue;  // created below, they depend on the other Cryptomatte AOVs
      }
      const std::string name = spec.passName(part);
      if (!created.insert(name).second) {
        continue;
      }
      ccl::Pass *pass = scene->create_node<ccl::Pass>();
      pass->set_type(part.type);
      pass->set_mode(spec.denoise ? ccl::PassMode::DENOISED : ccl::PassMode::NOISY);
      pass->set_include_albedo(part.albedo);
      pass->set_lightgroup(part.group.empty() ? spec.lightgroup : ccl::ustring(part.group));
      pass->set_name(ccl::ustring(name));
    }
  }

  // Cryptomatte: every enabled type gets the same number of layers, in the order the kernel expects
  int layers[3] = {0, 0, 0};
  for (AovSpec const &spec : specs) {
    if (spec.supported && spec.cryptoType >= 0) {
      const int needed = spec.cryptoLayer < 0 ? spec.cryptoRank / 2 : spec.cryptoLayer + 1;
      layers[spec.cryptoType] = std::max(layers[spec.cryptoType], needed);
    }
  }
  const int cryptoLayers = std::max({layers[0], layers[1], layers[2]});
  int cryptoTypes = ccl::CRYPT_NONE;
  for (int type = 0; type < 3 && cryptoLayers > 0; type++) {
    if (layers[type] == 0) {
      continue;
    }
    cryptoTypes |= type == 0 ? ccl::CRYPT_OBJECT : type == 1 ? ccl::CRYPT_MATERIAL : ccl::CRYPT_ASSET;
    for (int layer = 0; layer < cryptoLayers; layer++) {
      ccl::Pass *pass = scene->create_node<ccl::Pass>();
      pass->set_type(ccl::PASS_CRYPTOMATTE);
      pass->set_mode(ccl::PassMode::NOISY);
      pass->set_name(ccl::ustring(cryptomatteLayerName(type, layer)));
    }
  }
  scene->film->set_cryptomatte_passes(ccl::CryptomatteType(cryptoTypes | (cryptoTypes ? ccl::CRYPT_ACCURATE : 0)));
  scene->film->set_cryptomatte_depth(cryptoLayers);  // the kernel counts layers (4 floats), not ids

  std::vector<PrimvarAov> primvarAovs;
  bool elementIds = false, instanceIds = false, velocity = false, geometryEmission = false, shadowCatcher = false;
  for (AovSpec const &spec : specs) {
    for (AovSpec::Part const &part : spec.parts) {
      geometryEmission |= spec.supported && part.group == kGeometryEmissionGroup;
    }
    shadowCatcher |= spec.supported && spec.post == AovSpec::Post::ShadowCatcher;
    if (spec.supported && spec.shaderKind != AovSpec::ShaderKind::None) {
      const bool color = spec.shaderKind == AovSpec::ShaderKind::TrueNormal ||
                         spec.shaderKind == AovSpec::ShaderKind::Velocity ||
                         ((spec.shaderKind == AovSpec::ShaderKind::Primvar || spec.shaderKind == AovSpec::ShaderKind::Material) &&
                          spec.primvarColor);
      PrimvarAov aov{spec.shaderKind, spec.primvar, AovSpec::shaderPassName(spec.shaderKind, spec.primvar), color};
      if (std::none_of(primvarAovs.begin(), primvarAovs.end(), [&](PrimvarAov const &a) { return a.pass == aov.pass; })) {
        primvarAovs.push_back(aov);
      }
      elementIds |= spec.shaderKind == AovSpec::ShaderKind::ElementId;
      instanceIds |= spec.shaderKind == AovSpec::ShaderKind::InstanceId;
      velocity |= spec.shaderKind == AovSpec::ShaderKind::Velocity;
    }
  }
  if (primvarAovs.size() != _primvarAovs.size() ||
      !std::equal(primvarAovs.begin(), primvarAovs.end(), _primvarAovs.begin(),
                  [](PrimvarAov const &a, PrimvarAov const &b) { return a.pass == b.pass && a.color == b.color; }))
  {
    _primvarAovs = std::move(primvarAovs);
    _primvarAovsChanged = true;
  }
  if (elementIds != _elementIds || instanceIds != _instanceIds || velocity != _velocity || geometryEmission != _geometryEmission ||
      shadowCatcher != _shadowCatcherAov)
  {
    _shadowCatcherAov = shadowCatcher;
    _geometryEmission = geometryEmission;
    _elementIds = elementIds;
    _instanceIds = instanceIds;
    _velocity = velocity;
    _geometryAovsChanged = true;
  }

  bool motionPass = false;
  for (AovSpec const &spec : specs) {
    motionPass |= spec.supported && spec.post == AovSpec::Post::Motion;
  }
  setMotionPass(motionPass);

  const std::lock_guard<std::mutex> lock(_aovMutex);
  _aovBindings = bindings;
  _aovSpecs = std::move(specs);
}

std::string HdHouCyclesSession::cryptomatteManifest(int type, bool wait) const
{
  if (type < 0 || type > 2) {
    return "{}";
  }
  ccl::Scene *const scene = _session->scene.get();
  // The scene may be changing (prims syncing, a live edit): then the last manifest stands
  if (wait) {
    scene->mutex.lock();
  }
  else if (!scene->mutex.try_lock()) {
    return _manifestCache[type].empty() ? std::string("{}") : _manifestCache[type];
  }
  std::set<std::string> names;
  if (type == 0 || type == 2) {
    for (ccl::Object *object : scene->objects) {
      ccl::ustring const &name = type == 0 ? object->name : object->get_asset_name();
      if (!name.empty()) {
        names.insert(name.string());
      }
    }
  }
  else {
    for (ccl::Object *object : scene->objects) {
      ccl::Geometry *geometry = object->get_geometry();
      if (!geometry) {
        continue;
      }
      for (ccl::Node *node : geometry->get_used_shaders()) {
        if (!static_cast<ccl::Shader *>(node)->name.empty()) {
          names.insert(static_cast<ccl::Shader *>(node)->name.string());
        }
      }
    }
  }
  std::string manifest = "{";
  for (std::string const &name : names) {
    char hash[16];
    std::snprintf(hash, sizeof(hash), "%08x", ccl::util_murmur_hash3(name.c_str(), name.length(), 0));
    manifest += (manifest.size() > 1 ? ",\"" : "\"") + name + "\":\"" + hash + "\"";
  }
  scene->mutex.unlock();
  return _manifestCache[type] = manifest + "}";
}

void HdHouCyclesSession::writeCryptomatteSidecars()
{
  const std::lock_guard<std::mutex> lock(_aovMutex);
  for (AovSpec const &spec : _aovSpecs) {
    if (spec.cryptoType < 0 || spec.cryptoLayer >= 0 || spec.cryptoSidecar.empty()) {
      continue;
    }
    if (FILE *file = std::fopen(spec.cryptoSidecar.c_str(), "w")) {
      const std::string manifest = cryptomatteManifest(spec.cryptoType, true);
      std::fwrite(manifest.data(), 1, manifest.size(), file);
      std::fclose(file);
    }
    else {
      std::fprintf(stderr, "hdHouCycles: warning: cannot write the Cryptomatte manifest '%s'\n",
                   spec.cryptoSidecar.c_str());
    }
  }
}

void HdHouCyclesSession::removeAovBinding(HdRenderBuffer *buffer)
{
  const std::lock_guard<std::mutex> lock(_aovMutex);
  for (HdRenderPassAovBinding &binding : _aovBindings) {
    if (binding.renderBuffer == buffer) {
      binding.renderBuffer = nullptr;
      break;
    }
  }
}

SceneLock::SceneLock(HdRenderParam const *renderParam)
    : scene(static_cast<HdHouCyclesSession const *>(renderParam)->scene()),
      _lock(scene->mutex),
      _session(static_cast<HdHouCyclesSession const *>(renderParam)),
      _locked(std::chrono::steady_clock::now())
{
}

SceneLock::~SceneLock()
{
  _session->addSyncTime(std::chrono::steady_clock::now() - _locked);
}

PXR_NAMESPACE_CLOSE_SCOPE
