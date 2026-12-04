#include "delegate/volume.h"
#include "delegate/field.h"
#include "delegate/instancer.h"
#include "delegate/meshlight.h"
#include "delegate/primvars.h"
#include "delegate/session.h"

#include "scene/attribute.h"
#include "scene/mesh.h"
#include "scene/scene.h"
#include "scene/shader.h"
#include "scene/shader_graph.h"
#include "scene/shader_nodes.h"
#include "scene/volume.h"

#include <openvdb/openvdb.h>

#include <algorithm>
#include <cmath>
#include <set>
#include <openvdb/tools/VolumeToMesh.h>

#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/sceneDelegate.h>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// Shader used when the volume has no volume material: a medium of albedo 1 whose extinction is the
/// "density" field (times 1 per unit). Karma 21's default volume extinguishes like exp(-1.03 * density * length)
/// (measured on thin slabs of a density-1 box). Karma 22 under a dome of 1 is 1.5 to 1.6 times brighter than the former multiple-scattering
/// albedo 0.5 on the two thickest slabs (M05_default_volume_dome): Karma lights volumes by direct light only (volume limit 0), so a white medium with 0 volume bounces (the delegate default) matches it.
ccl::Shader *defaultVolumeShader(ccl::Scene *scene, VolumeSettings const &settings)
{
  const ccl::ustring name("hou_default_volume" + settings.shaderKey());
  for (ccl::Shader *shader : scene->shaders) {
    if (shader->name == name) {
      return shader;
    }
  }
  auto *shader = scene->create_node<ccl::Shader>();
  shader->name = name;
  auto graph = std::make_unique<ccl::ShaderGraph>();
  auto *density = graph->create_node<ccl::AttributeNode>();
  density->set_attribute(ccl::ustring("density"));
  auto *scatter = graph->create_node<ccl::ScatterVolumeNode>();
  constexpr float albedo = 1.0f;
  scatter->input("Color")->set(ccl::make_float3(albedo, albedo, albedo));
  graph->connect(density->output("Fac"), scatter->input("Density"));
  auto *absorb = graph->create_node<ccl::AbsorptionVolumeNode>();
  absorb->input("Color")->set(ccl::make_float3(albedo, albedo, albedo));  // absorbs 1 - colour
  graph->connect(density->output("Fac"), absorb->input("Density"));
  auto *sum = graph->create_node<ccl::AddClosureNode>();
  graph->connect(scatter->output("Volume"), sum->input("Closure1"));
  graph->connect(absorb->output("Volume"), sum->input("Closure2"));
  graph->connect(sum->output("Closure"), graph->output()->input("Volume"));
  shader->set_graph(std::move(graph));
  applyVolumeSettings(scene, shader, settings);
  return shader;
}

/// Fills `mesh` with the zero-isosurface of a level-set grid (volumeToMesh returns world space).
bool meshLevelSet(openvdb::GridBase::ConstPtr const &base, ccl::Mesh *mesh)
{
  auto grid = openvdb::GridBase::constGrid<openvdb::FloatGrid>(base);
  if (!grid) {
    return false;
  }
  std::vector<openvdb::Vec3s> points;
  std::vector<openvdb::Vec3I> triangles;
  std::vector<openvdb::Vec4I> quads;
  openvdb::tools::volumeToMesh(*grid, points, triangles, quads, 0.0, 0.0);

  mesh->clear(true);
  mesh->reserve_mesh(int(points.size()), int(triangles.size() + 2 * quads.size()));
  // The field's transform is half a voxel back for Cycles' volume textures (field.cpp): a mesh has none of that
  const openvdb::Vec3d back = grid->transform().indexToWorld(openvdb::Vec3d(0.5)) - grid->transform().indexToWorld(openvdb::Vec3d(0.0));
  for (auto const &p : points) {
    mesh->add_vertex(ccl::make_float3(float(p[0] + back[0]), float(p[1] + back[1]), float(p[2] + back[2])));
  }
  // volumeToMesh winds faces so the normals point to the outside for positive-inside level sets
  // (negative inside); Cycles uses the opposite handedness to USD, hence the swap.
  for (auto const &t : triangles) {
    mesh->add_triangle(int(t[0]), int(t[2]), int(t[1]), 0, true);
  }
  for (auto const &q : quads) {
    mesh->add_triangle(int(q[0]), int(q[2]), int(q[1]), 0, true);
    mesh->add_triangle(int(q[0]), int(q[3]), int(q[2]), 0, true);
  }
  return true;
}

}  // namespace

HdDirtyBits HdHouCyclesVolume::GetInitialDirtyBitsMask() const
{
  return HdChangeTracker::DirtyVolumeField | HdChangeTracker::DirtyTransform |
         HdChangeTracker::DirtyVisibility | HdChangeTracker::DirtyInstancer |
         HdChangeTracker::DirtyRenderTag | HdChangeTracker::DirtyMaterialId |
         HdChangeTracker::DirtyCategories | HdChangeTracker::DirtyPrimvar;
}

void HdHouCyclesVolume::Sync(HdSceneDelegate *delegate,
                             HdRenderParam *renderParam,
                             HdDirtyBits *dirtyBits,
                             TfToken const &)
{
  if (*dirtyBits == HdChangeTracker::Clean) {
    return;
  }

  const SdfPath &id = GetId();
  const SceneLock lock(renderParam);
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  const double metersPerUnit = session->metersPerUnit();
  // A volume with LightAPI is a volume light: its emission lights the scene (Cycles finds it by
  // path tracing); here it only has to count as a light for the grey default world
  const MeshLightSpec lightSpec = readMeshLight(delegate, id);
  session->setGeometryLight(this, lightSpec.isLight);
  // Karma's volume light casts the volume's emission (within 5 %, M03_volume_light) times the light's colour, intensity and
  // exposure; what the camera sees is not scaled
  LightOverlay overlay;
  overlay.radiance = lightSpec.radiance;
  overlay.temperature = false;
  overlay.volume = true;

  // The fields decide whether the prim is a volume or a surface, so read them first
  std::vector<std::pair<TfToken, HdHouCyclesField *>> fields;
  bool settingsChanged = false;
  if (!_settingsRead || (*dirtyBits & HdChangeTracker::DirtyPrimvar)) {
    const VolumeSettings settings = readVolumeSettings(*this, delegate);
    settingsChanged = !_settingsRead || !(settings == _settings);
    _settings = settings;
    _settingsRead = true;
  }
  // The velocity blur follows the shutter and Match Karma Motion Blur: a change of either loads the fields again
  float open = 0.f, close = 0.f;
  const bool velocityBlur = _settings.velocityBlur >= 1 && session->shutterInterval(&open, &close);
  const float blurSeconds = float(_settings.velocityBlurScale / session->fps());
  const GfVec3f blurState = velocityBlur ? GfVec3f(open * blurSeconds, close * blurSeconds, session->karmaMotion() ? 1.f : 0.f) :
                                           GfVec3f(0.f);
  const bool fieldsChanged = (*dirtyBits & HdChangeTracker::DirtyVolumeField) != 0 || settingsChanged ||
                             (_geometry && blurState != _blurState);
  _blurState = blurState;
  if (fieldsChanged || !_geometry) {
    for (HdVolumeFieldDescriptor const &desc : delegate->GetVolumeFieldDescriptors(id)) {
      auto *field = static_cast<HdHouCyclesField *>(
          delegate->GetRenderIndex().GetBprim(desc.fieldPrimType, desc.fieldId));
      if (field) {
        fields.emplace_back(desc.fieldName, field);
      }
    }
    bool levelSet = !fields.empty();
    for (auto const &f : fields) {
      levelSet = levelSet && f.second->isLevelSet();
    }
    if (_geometry && levelSet != _isSurface) {
      _objects.destroy(lock.scene);
      lock.scene->delete_node(_geometry);
      _geometry = nullptr;
    }
    if (!_geometry) {
      _isSurface = levelSet;
      if (_isSurface) {
        _geometry = lock.scene->create_node<ccl::Mesh>();
      }
      else {
        _geometry = lock.scene->create_node<ccl::Volume>();
      }
      _geometry->name = id.GetString();
      _objects.attach(session, _geometry, id);
      *dirtyBits |= HdChangeTracker::DirtyMaterialId | HdChangeTracker::DirtyTransform |
                    HdChangeTracker::DirtyVisibility | HdChangeTracker::DirtyInstancer;
    }
  }

  _objects.setRenderTag(GetRenderTag());
  _objects.setPrimId(GetPrimId());
  if (*dirtyBits & HdChangeTracker::DirtyCategories) {
    _objects.setCategories(delegate->GetCategories(id));
    _objects.setSceneName(cryptomatteName(delegate, id));
    session->markLinksDirty();
  }
  _UpdateInstancer(delegate, dirtyBits);
  HdInstancer::_SyncInstancerAndParents(delegate->GetRenderIndex(), GetInstancerId());

  bool shaderChanged = fieldsChanged;
  if (*dirtyBits & HdChangeTracker::DirtyMaterialId) {
    SetMaterialId(delegate->GetMaterialId(id));
    auto *material = static_cast<HdHouCyclesMaterial *>(
        delegate->GetRenderIndex().GetSprim(HdPrimTypeTokens->material, GetMaterialId()));
    ccl::Shader *shader = !material ? nullptr : _isSurface ? material->shader() : material->volumeShader();
    const bool hasVolume = material && material->hasVolume();
    if (_materialObj && _usesLightShader && (_materialObj != material || !lightSpec.isLight)) {
      _materialObj->releaseLightShader(this, session);
      _usesLightShader = false;
    }
    _materialObj = material;
    if (shader && lightSpec.isLight && !_isSurface && hasVolume) {
      shader = material->lightShader(this, overlay, session, lock.scene);
      _usesLightShader = true;
      _lightOverlay = overlay;
    }
    shaderChanged |= settingsChanged || !_geometry->get_used_shaders().size() || shader != _material || hasVolume != _materialHasVolume;
    _material = shader;
    _materialHasVolume = hasVolume;
  }

  if (_usesLightShader && _materialObj && !(overlay == _lightOverlay)) {  // the light's colour or intensity changed
    _material = _materialObj->lightShader(this, overlay, session, lock.scene);
    _lightOverlay = overlay;
  }

  _UpdateVisibility(delegate, dirtyBits);
  if (HdChangeTracker::IsVisibilityDirty(*dirtyBits, id)) {
    _objects.setVisible(IsVisible());
  }
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id)) {
    _xform = delegate->GetTransform(id);
    _metersPerUnit = metersPerUnit;
    _objects.setTransform(_xform, metersPerUnit);
    if (!_isSurface && _geometry && _objectStep > 0.f && !fieldsChanged) {
      static_cast<ccl::Volume *>(_geometry)->set_step_size(worldStep());
      _geometry->tag_update(lock.scene, false);
    }
  }
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id) ||
      HdChangeTracker::IsInstancerDirty(*dirtyBits, id))
  {
    _objects.setInstances(readInstances(*this, delegate));
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _objects.setProps(readObjectProps(*this, delegate));
  }

  if (fieldsChanged) {
    if (_isSurface) {
      if (!fields.empty() && fields.front().second->grid() &&
          !meshLevelSet(fields.front().second->grid(), static_cast<ccl::Mesh *>(_geometry)))
      {
        TF_WARN("%s: the level set '%s' is not a float grid and is not drawn", id.GetText(), fields.front().first.GetText());
      }
    }
    else {
      auto *volume = static_cast<ccl::Volume *>(_geometry);
      volume->clear(true);
      // Houdini stores a vector volume as three scalar ones (`vel.x`, `vel.y`, `vel.z`; the field relationships are vel_x ...):
      // they are attached as one three-channel grid under the name without the suffix
      std::vector<std::pair<std::string, ccl::ImageHandle>> vectors;
      std::set<TfToken> inVector;
      for (auto const &f : fields) {
        const std::string full = f.first.GetString();
        if (full.size() > 2 && full.compare(full.size() - 2, 2, "_x") == 0) {
          const std::string base = full.substr(0, full.size() - 2);
          HdHouCyclesField *y = nullptr, *z = nullptr;
          for (auto const &g : fields) {
            y = g.first.GetString() == base + "_y" ? g.second : y;
            z = g.first.GetString() == base + "_z" ? g.second : z;
          }
          if (y && z) {
            ccl::ImageHandle handle = HdHouCyclesField::vectorHandle(*f.second, *y, *z, base, lock.scene);
            if (!handle.empty()) {
              vectors.emplace_back(base, handle);
              for (char axis : {'x', 'y', 'z'}) {
                inVector.insert(TfToken(base + "_" + axis));
              }
            }
          }
        }
      }
      auto attach = [&](std::string const &name, ccl::ImageHandle const &handle) {
        ccl::AttributeStandard std = ccl::ATTR_STD_NONE;
        for (ccl::AttributeStandard candidate :
             {ccl::ATTR_STD_VOLUME_DENSITY, ccl::ATTR_STD_VOLUME_COLOR, ccl::ATTR_STD_VOLUME_FLAME,
              ccl::ATTR_STD_VOLUME_HEAT, ccl::ATTR_STD_VOLUME_TEMPERATURE,
              ccl::ATTR_STD_VOLUME_VELOCITY})
        {
          if (name == ccl::Attribute::standard_name(candidate)) {
            std = candidate;
          }
          if (candidate == ccl::ATTR_STD_VOLUME_VELOCITY && name == "vel") {
            std = candidate;  // Houdini's name for the velocity grid
          }
        }
        // Not asked for through need_attribute(): the shader's attribute requests are only known
        // after its first update, so every grid is attached
        ccl::Attribute *attr = std != ccl::ATTR_STD_NONE ?
                                   volume->attributes.add(std) :
                                   volume->attributes.add(ccl::ustring(name), ccl::TypeFloat,
                                                          ccl::ATTR_ELEMENT_VOXEL);
        attr->data_voxel() = handle;
      };
      for (auto const &v : vectors) {
        attach(v.first, v.second);
      }
      // Karma's velocity blur (Match Karma Motion Blur): each scalar grid swept along the velocity over the shutter at full
      // density (measured on Karma 22: the box of M05_vdb_velocity keeps its transmittance over the whole sweep, a ramp of
      // density keeps the mean of the values that pass; HdHouCyclesField::sweptHandle). The velocity is `vel` or `velocity`, as a
      // vector grid or Houdini's three scalar ones
      std::vector<HdHouCyclesField const *> velocity;
      std::set<TfToken> velocityFields;
      for (char const *base : {"vel", "velocity"}) {
        std::vector<HdHouCyclesField const *> parts(3, nullptr);
        for (auto const &f : fields) {
          if (f.first.GetString() == base && velocity.empty()) {
            velocity = {f.second};
            velocityFields.insert(f.first);
          }
          for (int c = 0; c < 3; c++) {
            if (f.first.GetString() == std::string(base) + "_" + "xyz"[c]) {
              parts[c] = f.second;
              velocityFields.insert(f.first);
            }
          }
        }
        if (velocity.empty() && parts[0] && parts[1] && parts[2]) {
          velocity = parts;
        }
      }
      const bool sweep = velocityBlur && session->karmaMotion() && !velocity.empty();
      bool swept = false;
      for (auto const &f : fields) {
        if (f.second->imageHandle().empty() || inVector.count(f.first)) {
          continue;  // a field that did not load (a .bgeo HoudiniFieldAsset): nothing to attach
        }
        const std::string name = f.first.GetString();
        const bool closest = _settings.interpolation == "closest";
        if (sweep && !velocityFields.count(f.first)) {
          ccl::ImageHandle handle = f.second->sweptHandle(velocity, blurState[0], blurState[1], closest, lock.scene);
          if (!handle.empty()) {
            attach(name, handle);
            swept = true;
            continue;
          }
        }
        attach(name, closest ? f.second->closestHandle(lock.scene) : f.second->imageHandle());
      }
      // user step size in object space: a voxel divided by the step rate (0 lets Cycles pick the voxel)
      double voxel = 0.0;
      for (auto const &f : fields) {
        const double size = f.second->voxelSize();
        voxel = voxel == 0.0 ? size : std::min(voxel, size);
      }
      _objectStep = _settings.stepRate != 1.f && voxel > 0.0 ? float(voxel / _settings.stepRate) : 0.f;
      volume->set_step_size(worldStep());
      // not object space: Cycles would divide the density by the object's scale along (1, 1, 1) / sqrt(3), which Karma does
      // not do; the density is per scene unit, so the scaling of the scene to metres divides it (core patch 0019)
      volume->set_object_space(false);
      volume->set_density_scale(float(1.0 / metersPerUnit));
      // Velocity blur (Karma: primvars:karma:object:vblur >= 1), Cycles' own way: Cycles displaces the lookups by velocity *
      // velocity_scale across the whole shutter, so the scale is the shutter length in seconds (the grid is in units per
      // second). Swept grids are not displaced again
      volume->set_velocity_scale(velocityBlur && !swept ? blurState[1] - blurState[0] : 0.f);
    }
  }

  if (shaderChanged || fieldsChanged) {
    ccl::Shader *shader;
    if (_isSurface) {
      shader = _material ? _material : lock.scene->default_surface;
    }
    else {
      if (_material && _materialHasVolume && _materialObj && !_usesLightShader) {
        // the flags are per shader in Cycles, and objects with other settings may share the material
        VolumeSettings own = _settings;
        own.stepRate = 1.f;  // a Volume's step goes to the geometry (set_step_size above), not the shader
        shader = _materialObj->shaderForVolume(own, true, session, lock.scene);
      }
      else {
        shader = _material && _materialHasVolume ? _material : defaultVolumeShader(lock.scene, _settings);
        if (_material && _materialHasVolume) {
          applyVolumeSettings(lock.scene, shader, _settings);
        }
      }
    }
    ccl::array<ccl::Node *> shaders(1);
    shaders[0] = shader;
    shader->tag_used(lock.scene);
    _geometry->set_used_shaders(shaders);
    _geometry->tag_update(lock.scene, true);
  }

  _objects.sync(lock.scene);
  *dirtyBits = HdChangeTracker::Clean;
}

void HdHouCyclesVolume::Finalize(HdRenderParam *renderParam)
{
  static_cast<HdHouCyclesSession *>(renderParam)->setGeometryLight(this, false);
  if (_materialObj && _usesLightShader) {
    _materialObj->releaseLightShader(this, static_cast<HdHouCyclesSession *>(renderParam));
    _usesLightShader = false;
  }
  if (!_geometry) {
    return;
  }
  const SceneLock lock(renderParam);
  _objects.destroy(lock.scene);
  lock.scene->delete_node(_geometry);
  _geometry = nullptr;
}

/// The user step in world space, as Cycles computes it for an object-space step: the smallest component of the step
/// vector (step, step, step) through the prim's transform (instances share the prim's step).
float HdHouCyclesVolume::worldStep() const
{
  if (_objectStep <= 0.f) {
    return 0.f;
  }
  const GfVec3d d = _xform.TransformDir(GfVec3d(_objectStep)) * _metersPerUnit;
  return float(std::min({std::abs(d[0]), std::abs(d[1]), std::abs(d[2])}));
}

PXR_NAMESPACE_CLOSE_SCOPE
