#pragma once

#include "delegate/motion.h"
#include "delegate/objectProps.h"

#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/gf/vec3f.h>
#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>

#include <optional>
#include <string>
#include <vector>

namespace ccl {
class Geometry;
class Object;
class Scene;
}  // namespace ccl


#include <set>

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;

/// A value a shader reads as an object attribute (Attribute node, geometry type Object): 1 to 4 floats.
struct InstanceAttribute {
  std::string name;
  int components = 1;
  float value[4] = {};
};

/// What differs between the instances of one prototype. Anything left empty is the prim's own value.
struct InstanceOverride {
  std::optional<unsigned> rayVisibility;  ///< ccl::Object visibility bits
  std::optional<HoldoutMode> holdout;
  std::optional<std::string> lightGroup;
  std::optional<GfVec3f> color;
  std::vector<InstanceAttribute> attributes;
  std::string name;  ///< what Cryptomatte hashes; empty keeps the prim's path
};

/// The instances of a prim, as the instancer reports them.
struct ObjectInstances {
  bool instanced = false;  ///< false for a prim without an instancer (`transforms` is then unused)
  VtMatrix4dArray transforms;
  /// The transforms over the shutter (several samples when the instances move); each array has the
  /// size of `transforms`, which stay the matrices at the frame itself.
  TimeSamples<VtMatrix4dArray> motion;
  std::vector<InstanceOverride> overrides;  ///< empty, or one per transform
  MotionProps motionProps;                  ///< the instancer's own Motion Blur primvars (mblur, instance_samples)
};

/// The Cycles objects that place one geometry in the scene: a single one, or one per instance.
/// The name Cryptomatte hashes for a prim: its path in the scene, as Karma has it, not the path Hydra gives it. All instances of a prototype share
/// one: the prototype of a point instancer, or the first instance of a native one.
std::string cryptomatteName(HdSceneDelegate *delegate, SdfPath const &id);

class HdHouCyclesObjectSet {
 public:
  /// Registers with the session, which re-syncs every set when the included render tags change.
  void attach(HdHouCyclesSession *session, ccl::Geometry *geometry, SdfPath const &id);
  void destroy(ccl::Scene *scene);

  void setVisible(bool visible) { _visible = visible; }
  void setRenderTag(TfToken const &tag) { _renderTag = tag; }
  TfToken const &renderTag() const { return _renderTag; }
  SdfPath const &id() const { return _id; }
  /// The object colour; `authored` says that the prim has a displayColor, of any interpolation.
  void setColor(GfVec3f const &color, bool authored)
  {
    _color = color;
    _colorAuthored = authored;
  }
  /// Light group the object's emission is collected in (see lightgroup.h); empty for none.
  void setLightGroup(std::string const &group) { _lightGroup = group; }
  /// Hydra's id for the prim, what the primId AOV shows.
  void setPrimId(int id) { _primId = id; }
  void setTransform(GfMatrix4d const &local, double metersPerUnit);
  /// Transform samples over the shutter; the objects blur when there is more than one.
  void setTransform(TimeSamples<GfMatrix4d> const &samples, double metersPerUnit);
  /// Tells the set whether the geometry's vertices vary in time (TimeSamples::animated). A set whose
  /// geometry never says so is assumed to need new samples when the shutter changes.
  void setDeformAnimated(bool animated)
  {
    _deformKnown = true;
    _deformAnimated = animated;
  }
  /// The materials the prim uses (the one bound to it, those of its subsets). A prim that says so is not synced again when
  /// another material changes; one that never does is assumed to use any.
  void setMaterials(SdfPathVector materials)
  {
    _materials = std::move(materials);
    _materialsKnown = true;
  }
  bool mayUse(std::set<SdfPath> const &materials) const
  {
    if (!_materialsKnown) {
      return true;
    }
    for (SdfPath const &material : _materials) {
      if (materials.count(material)) {
        return true;
      }
    }
    return false;
  }
  /// True when the prim is drawn by an instancer, at one or more places.
  bool instanced() const { return _instanced && !_instanceTransforms.empty(); }
  /// False when nothing of this prim depends on the shutter: static transform, static geometry, no instances.
  bool mayMove() const { return _instanced || _xformAnimated || !_deformKnown || _deformAnimated; }
  /// One object per transform (applied after the local transform), with the per-instance overrides.
  void setInstances(ObjectInstances const &instances);
  /// Object properties of the prim; an instance override replaces them for that instance.
  void setProps(ObjectProps const &props) { _props = props; }

  /// Hydra categories (light/shadow link collections this prim belongs to).
  /// What Cryptomatte hashes, see cryptomatteName()
  void setSceneName(std::string const &name) { _sceneName = name; }
  void setCategories(VtArray<TfToken> const &categories)
  {
    _categories.assign(categories.begin(), categories.end());
  }
  TfTokenVector const &categories() const { return _categories; }
  /// Light and shadow sets the prim receives light from / blocks light in (0 = default).
  void setLinkSets(unsigned lightSet, unsigned shadowSet)
  {
    _lightSet = lightSet;
    _shadowSet = shadowSet;
  }

  unsigned lightSet() const { return _lightSet; }
  unsigned shadowSet() const { return _shadowSet; }
  GfMatrix4d const &localToWorld() const { return _localToWorld; }
  /// The transform a shared mesh is diced with: the prim's own, or for instances the one whose origin is nearest to `eye`
  /// (world units), so the instance closest to the camera gets the detail it needs.
  GfMatrix4d diceTransform(GfVec3d const &eye) const;
  double metersPerUnit() const { return _metersPerUnit; }

  /// Creates or deletes objects to match the instance count and pushes the state to them.
  void sync(ccl::Scene *scene);

 private:
  HdHouCyclesSession *_session = nullptr;
  ccl::Geometry *_geometry = nullptr;
  SdfPath _id;
  std::string _sceneName;
  TfToken _renderTag;
  TfTokenVector _categories;
  unsigned _lightSet = 0;
  unsigned _shadowSet = 0;
  std::vector<ccl::Object *> _objects;
  bool _visible = true;
  bool _instanced = false;
  VtMatrix4dArray _instanceTransforms;
  TimeSamples<VtMatrix4dArray> _instanceMotion;
  MotionProps _instanceMotionProps;
  std::vector<InstanceOverride> _overrides;
  ObjectProps _props;
  GfVec3f _color{0.8f};
  bool _colorAuthored = false;
  std::string _lightGroup;
  int _primId = -1;
  GfMatrix4d _localToWorld{1.0};
  TimeSamples<GfMatrix4d> _motion;
  double _metersPerUnit = 1.0;
  bool _xformAnimated = true;  // unknown until the samples say otherwise
  bool _deformKnown = false;
  SdfPathVector _materials;
  bool _materialsKnown = false;
  bool _deformAnimated = false;
};

PXR_NAMESPACE_CLOSE_SCOPE
