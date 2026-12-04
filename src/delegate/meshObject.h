#pragma once

#include "delegate/objectSet.h"
#include "delegate/meshlight.h"
#include "delegate/primvars.h"

#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/gf/vec2f.h>
#include <pxr/base/gf/vec3f.h>
#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/mesh.h>
#include <pxr/imaging/hd/meshUtil.h>
#include <pxr/imaging/pxOsd/subdivTags.h>

#include <array>
#include <memory>
#include <vector>

namespace ccl {
class Mesh;
class Scene;
class Shader;
}  // namespace ccl

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesMaterial;

/// A Cycles mesh plus the single object that instances it. Shared by every Hydra prim that is
/// rendered as a triangle mesh (meshes and implicit surfaces).
class HdHouCyclesMeshObject {
 public:
  HdHouCyclesMeshObject();
  ~HdHouCyclesMeshObject();  // (the staging mesh is an incomplete type here)
  bool created() const { return _mesh != nullptr; }
  /// The session the setters below sample the shutter from. A prim that reads Hydra before it takes the scene lock calls
  /// this first; create() comes once it holds the lock. No setter touches the Cycles mesh (commit() does), bar setEmission
  /// and setMaterialObject, which change the session and the material and so need the lock.
  void prepare(HdHouCyclesSession *session) { _session = session; }
  /// Instances of a diced mesh (subdivision or true displacement) are diced for the one nearest to the camera: such a mesh is
  /// rebuilt when the view changes.
  bool dicingFollowsView() const { return (_subdivide || _dice) && _objects.instanced(); }
  void create(ccl::Scene *scene, SdfPath const &id, HdHouCyclesSession *session);
  void setRenderTag(TfToken const &tag) { _objects.setRenderTag(tag); }
  void setPrimId(int id) { _objects.setPrimId(id); }
  void setCategories(VtArray<TfToken> const &categories) { _objects.setCategories(categories); }
  void setSceneName(std::string const &name) { _objects.setSceneName(name); }
  void setMaterials(SdfPathVector materials) { _objects.setMaterials(std::move(materials)); }
  void destroy(ccl::Scene *scene);

  void setVisible(bool visible);
  void setLightGroup(std::string const &group) { _objects.setLightGroup(group); }
  void setTransform(GfMatrix4d const &local, double metersPerUnit);
  void setTransform(TimeSamples<GfMatrix4d> const &samples, double metersPerUnit);
  /// One Cycles object per instance transform (applied after the local transform), with the per-instance
  /// overrides.
  void setInstances(ObjectInstances const &instances) { _objects.setInstances(instances); }
  void setProps(ObjectProps const &props) { _objects.setProps(props); }
  /// Replaces the topology; call setPoints() afterwards.
  void setTopology(HdMeshTopology const &topology, SdfPath const &id);
  void setPoints(VtVec3fArray const &points);
  /// Positions over the shutter (uniform steps, the middle one being the mesh itself): the mesh
  /// deforms when there is more than one. A deforming Catmull-Clark mesh is refined on the CPU (see
  /// setSubdMotionLevel) because Cycles cannot move the vertices of a subdivision surface.
  void setPoints(TimeSamples<VtVec3fArray> const &samples);
  /// Uniform refinement level of a deforming subdivision surface; 0 picks one from the face count.
  void setSubdMotionLevel(int level)
  {
    if (level != _subdMotionLevel) {
      _subdMotionLevel = level;
      _dirty = true;
    }
  }
  /// Authored normals (vertex or faceVarying interpolation); an empty value removes them.
  void setNormals(VtValue const &normals, HdInterpolation interpolation);
  /// Vertex normals at every motion step of setPoints(samples), middle included; empty lets Cycles compute those of the other steps
  /// from the moved triangles. Only used with vertex normals and points that deform, both of the same size.
  void setMotionNormals(std::vector<VtVec3fArray> normals)
  {
    _motionNormals = std::move(normals);
    _dirty = true;
  }
  /// Shading when no normals are authored: smooth (vertex normals) or flat (per face).
  void setSmoothWithoutNormals(bool smooth);
  /// Ribbons generated from curves: their vertex normals are exact (they are not limited against the faces, which would
  /// unweld every triangle corner), and vertex colours and primvars stay per vertex in Cycles instead of per corner. A ribbon
  /// fur of 5 million segments took 6.5 GB with them per corner.
  void setRibbon(bool ribbon)
  {
    _dirty |= ribbon != _ribbon;
    _ribbon = ribbon;
  }
  /// Renders the mesh as a Catmull-Clark subdivision surface (Cycles dices it at render time).
  void setSubdivision(bool enabled, PxOsdSubdivTags const &tags);
  /// True displacement needs geometry to push around: a mesh that is not a subdivision surface is diced
  /// linearly at render time (its faces keep their shape). `rate` is Cycles' dicing rate in pixels and `maxLevel`
  /// its maximum subdivision level, for subdivision surfaces too.
  void setDisplacement(bool dice, float rate, int maxLevel);
  /// Reads the displayColor primvar of `prim`. Constant colours tint the object; varying ones are
  /// stored as a mesh attribute read by `perElementShader`.
  void syncDisplayColor(HdRprim const &prim, HdSceneDelegate *delegate, ccl::Shader *perElementShader);
  /// Reads the texture-coordinate primvars (float2, vertex or faceVarying) of `prim`. Each becomes
  /// a UV map named like the primvar, so material nodes can find it by name.
  void syncUVs(HdRprim const &prim, HdSceneDelegate *delegate);
  /// Colours and UV map computed by the caller (generated geometry such as NURBS patches, discs and
  /// ribbons) instead of read from a primvar.
  void setDisplayColors(VtVec3fArray const &colors, HdInterpolation interpolation, ccl::Shader *perElementShader);
  void setUV(TfToken const &name, VtVec2fArray const &values, HdInterpolation interpolation);
  /// Another UV map besides the ones set so far (setUV starts a new list).
  void addUV(TfToken const &name, VtVec2fArray const &values, HdInterpolation interpolation);
  /// Generic primvars computed by the caller (vertex, faceVarying, uniform or constant on this mesh).
  void setPrimvars(std::vector<GenericPrimvar> primvars);
  /// The display colours at uniform times over the shutter, in the layout of setDisplayColors (which clears them): read at the
  /// time of the ray (core patch 0034).
  void setDisplayColorSteps(std::vector<VtVec3fArray> steps);
  /// Reads the other numeric primvars of `prim`, which become attributes named like the primvar.
  void syncPrimvars(HdRprim const &prim, HdSceneDelegate *delegate);
  /// Material shader to use instead of the default surface; null unbinds.
  void setMaterial(ccl::Shader *shader)
  {
    _dirty |= shader != _material;
    _material = shader;
  }
  /// Makes the mesh a geometry light (UsdLuxLightAPI): its surface becomes the default diffuse plus an
  /// Emission closure. A bound material is replaced; emission from the material graph itself is how
  /// emissive materials work without LightAPI.
  void setEmission(MeshLightSpec const &spec, double metersPerUnit);
  /// The material bound to a geometry light: the light's emission is added to its shader instead of replacing it.
  void setMaterialObject(HdHouCyclesMaterial *material);
  /// Faces rendered with their own material (UsdGeomSubset). A null shader means the mesh material.
  struct Subset {
    VtIntArray faces;
    ccl::Shader *shader = nullptr;
  };
  void setSubsets(std::vector<Subset> subsets);
  /// Rebuilds the Cycles mesh if anything changed and tags the scene for update (the scene locked): beginCommit(), build() and
  /// finishCommit() in one.
  void commit(ccl::Scene *scene);
  /// commit() in three steps, so that the costly one runs without the scene lock (prims sync in parallel): beginCommit() (locked)
  /// reads what the shaders need and says whether the mesh must be built; build() (not locked, touches no Cycles node of the
  /// scene) builds it aside; finishCommit() (locked) moves it into the scene with its shaders and syncs the objects.
  bool beginCommit(ccl::Scene *scene);
  void build(ccl::Scene *scene);
  void finishCommit(ccl::Scene *scene);

 private:
  void syncPointMove();  ///< the primvar `hc_point_move`, while a velocity AOV is bound
  void rebuild(ccl::Scene *scene);
  void rebuildSubdivision(ccl::Scene *scene);
  void rebuildTriangles(ccl::Scene *scene);
  /// A deforming subdivision surface as a plain mesh refined `_subdMotionLevel` times. False if it
  /// cannot be refined (the caller falls back to Cycles' own subdivision, without deformation blur).
  bool rebuildRefined(ccl::Scene *scene);
  /// Material slot of every face: 0 for the mesh material, i + 1 for subset i.
  std::vector<int> faceSlots() const;
  /// Shader list of the mesh: the base shader followed by the subset shaders.
  void applyShaders(ccl::Scene *scene, ccl::Shader *base);
  ccl::Shader *buildEmissionShader(ccl::Scene *scene);
  /// Whether a shader of the mesh reads the attribute `name` or the standard attribute `std` (every attribute with OSL, which may
  /// look any of them up, and on a mesh light, whose shader is made last)
  bool wantsAttribute(ccl::Scene *scene, std::string const &name, int std) const;  // std: a ccl::AttributeStandard
  /// What the mesh is built with: for each uv map whether it and its tangents are read, then for each primvar whether it is.
  /// A primvar that no shader reads is not copied into the Cycles mesh (Cycles keeps attributes on the host whether a shader
  /// reads them or not), nor are the tangents of a uv map without a normal map (20 bytes a triangle corner and a mikktspace pass)
  std::vector<char> attributeMask(ccl::Scene *scene) const;
  bool uvUsed(size_t m) const { return 2 * m >= _mask.size() || _mask[2 * m]; }
  bool tangentsUsed(size_t m) const { return 2 * m + 1 >= _mask.size() || _mask[2 * m + 1]; }
  bool generatedUsed() const { return _mask.empty() || _mask.back(); }  ///< Cycles' Generated coordinates
  bool primvarUsed(size_t k) const { return 2 * _uvs.size() + k >= _mask.size() || _mask[2 * _uvs.size() + k]; }

  ccl::Mesh *_mesh = nullptr;
  HdHouCyclesObjectSet _objects;

  HdMeshTopology _topology;
  SdfPath _id;
  VtVec3fArray _points;
  TimeSamples<VtVec3fArray> _pointSamples;
  VtVec3fArray _normals;
  std::vector<VtVec3fArray> _motionNormals;  // per motion step, see setMotionNormals
  HdInterpolation _normalsInterpolation = HdInterpolationVertex;
  bool _smoothWithoutNormals = true;
  bool _ribbon = false;  // see setRibbon
  bool _subdivide = false;
  int _subdMotionLevel = 0;
  bool _primvarAnimated = false;  ///< a colour, uv or primvar changes in time (read at the ray's time, or its mean)
  std::vector<int> _slotOverride;  // face material slots of a refined mesh (empty: from the subsets)
  bool _dice = false;
  float _diceRate = 2.f;
  int _diceMaxLevel = 6;
  /// Above this many OpenSubdiv patches (a quad is one, any other face one per corner) a subdivision surface is refined
  /// on the CPU (see rebuild)
  static constexpr size_t kMaxAdaptivePatches = 100000;
  bool _warnedDense = false;
  PxOsdSubdivTags _subdivTags;
  VtVec3fArray _colors;
  std::vector<VtVec3fArray> _colorSteps;  // the colours over the shutter when they change (shutterSteps)
  bool _uvAnimated = false;
  HdInterpolation _colorsInterpolation = HdInterpolationConstant;
  ccl::Shader *_colorShader = nullptr;
  ccl::Shader *_material = nullptr;
  HdHouCyclesSession *_session = nullptr;
  MeshLightSpec _emission;
  double _emissionUnit = 1.0;
  ccl::Shader *_emissionShader = nullptr;  // the default look plus the emission (a light without material)
  HdHouCyclesMaterial *_materialObj = nullptr;
  bool _usesMaterialLight = false;
  struct UVMap {
    TfToken name;
    VtVec2fArray values;
    HdInterpolation interpolation;
    bool generated = false;  ///< the per-face `st` of a mesh with none: no tangents are computed for it
    std::vector<VtVec2fArray> steps;  ///< the values over the shutter when they change (shutterSteps)
  };
  std::vector<UVMap> _uvs;
  std::vector<GenericPrimvar> _primvars;
  std::vector<Subset> _subsets;
  std::vector<char> _mask;  ///< attributeMask() of the last build
  std::unique_ptr<ccl::Mesh> _staging;  ///< built by build(), moved into _mesh by finishCommit()
  ccl::Shader *_base = nullptr;          ///< the shader of the faces outside the subsets, set by the build
  bool _dirty = false;
};

PXR_NAMESPACE_CLOSE_SCOPE
