#include "delegate/meshObject.h"
#include "delegate/subdRefine.h"
#include "delegate/material.h"
#include "delegate/motion.h"
#include "delegate/session.h"
#include "delegate/util.h"

#include "scene/attribute.h"
#include "scene/mesh.h"
#include "scene/object.h"
#include "scene/scene.h"
#include "scene/shader.h"
#include "scene/shader_graph.h"
#include "scene/shader_nodes.h"
#include "util/hash.h"

#include "mikktspace.hh"

#include <algorithm>
#include <cmath>
#include <map>
#include <memory>
#include <tuple>

#include <pxr/imaging/hd/tokens.h>

#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace {
using Vec3 = ccl::float3;

/// Karma limits how far a shading normal may lean away from the face normal (measured with Karma 22, see
/// docs/lessons.md): up to 45 degrees it is used as authored, between 45 and 90 degrees it is clamped to 45 and from
/// 90 degrees on (it points into the surface) the face normal replaces it. doubleSided plays no part. `ng` is the unit
/// normal of the authored winding; Karma limits against the face normal turned towards the viewer (see insideOut()).
GfVec3f limitShadingNormal(GfVec3f n, GfVec3f const &ng)
{
  const float length = n.Normalize();
  if (length < 1e-8f) {
    return ng;
  }
  constexpr float cos45 = 0.70710678f;
  const float c = GfDot(n, ng);
  if (c >= cos45) {
    return n;
  }
  if (c <= 0.f) {
    return ng;
  }
  GfVec3f lean = n - c * ng;
  lean.Normalize();
  return (ng + lean) * cos45;
}

/// Whether a mesh is wound inside out: most of its normals point against the winding (`reversed` corners outnumber
/// `agreeing` ones) and it is closed, every edge shared by two triangles once points at the same position are one. Karma
/// limits a normal against the face normal turned towards the viewer, so it shades such a mesh, seen from outside, as if
/// it were wound the other way (measured with Karma 22, docs/lessons.md). An open mesh may be seen from either side and
/// keeps the front side's rule.
bool insideOut(VtVec3fArray const &points, VtVec3iArray const &triangles, size_t reversed, size_t agreeing)
{
  if (reversed <= agreeing) {
    return false;
  }
  std::map<std::tuple<float, float, float>, int> welded;
  std::vector<int> id(points.size());
  for (size_t i = 0; i < points.size(); i++) {
    id[i] = welded.emplace(std::make_tuple(points[i][0], points[i][1], points[i][2]), int(welded.size())).first->second;
  }
  std::map<std::pair<int, int>, int> edges;
  for (GfVec3i const &t : triangles) {
    for (int c = 0; c < 3; c++) {
      const int a = id[t[c]], b = id[t[(c + 1) % 3]];
      if (a != b) {
        edges[std::minmax(a, b)]++;
      }
    }
  }
  return std::all_of(edges.begin(), edges.end(), [](auto const &e) { return e.second >= 2; });
}

/// Coarse face of each triangle.
std::vector<int> primvarFaceParams(VtIntArray const &primitiveParams)
{
  std::vector<int> faces;
  faces.reserve(primitiveParams.size());
  for (int param : primitiveParams) {
    faces.push_back(HdMeshUtil::DecodeFaceIndexFromCoarseFaceParam(param));
  }
  return faces;
}

/// The triangles of addTangents() as mikktspace sees them.
struct TangentMesh {
  std::vector<Vec3> const &positions;
  std::vector<GfVec2f> const &uvs;
  std::vector<Vec3> const &normals;  // per corner
  std::vector<int> const &tris;
  Vec3 *tangents;
  float *signs;

  int corner(int face, int vertex) const { return tris[size_t(face) * 3 + vertex]; }
  int GetNumFaces() const { return int(tris.size() / 3); }
  int GetNumVerticesOfFace(int) const { return 3; }
  mikk::float3 GetPosition(int face, int vertex) const
  {
    Vec3 const &p = positions[corner(face, vertex)];
    return mikk::float3(p.x, p.y, p.z);
  }
  mikk::float3 GetTexCoord(int face, int vertex) const
  {
    GfVec2f const &uv = uvs[corner(face, vertex)];
    return mikk::float3(uv[0], uv[1], 1.f);
  }
  mikk::float3 GetNormal(int face, int vertex) const
  {
    Vec3 const &n = normals[corner(face, vertex)];
    return mikk::float3(n.x, n.y, n.z);
  }
  void SetTangentSpace(int face, int vertex, mikk::float3 tangent, bool orientation)
  {
    const int c = corner(face, vertex);
    // Where the UVs are mirrored (orientation false) Karma keeps the bitangent along +v and reverses the
    // tangent so that (tangent, bitangent, normal) stays right-handed; Cycles builds
    // bitangent = sign * (normal x tangent), so a reversed tangent with sign +1 is the same frame.
    const float flip = orientation ? 1.f : -1.f;
    tangents[c] = ccl::make_float3(flip * tangent.x, flip * tangent.y, flip * tangent.z);
    signs[c] = 1.f;
  }
};

/// Adds "<uvName>.tangent" / "<uvName>.tangent_sign" corner attributes, which Cycles' tangent-space
/// normal maps read (Cycles itself does not generate them), computed with mikktspace as baking tools
/// do. `normals` are per corner or, when empty, the geometric normals (smoothed across corners that
/// share a point if `smooth`). `tris` lists corner triples.
void addTangents(ccl::AttributeSet &attributes,
                 bool subdivided,
                 std::string const &uvName,
                 std::vector<Vec3> const &positions,
                 std::vector<GfVec2f> const &uvs,
                 std::vector<Vec3> const &normals,
                 std::vector<int> const &points,
                 std::vector<int> const &tris,
                 bool smooth)
{
  const size_t n = positions.size();
  std::vector<Vec3> cornerNormals = normals;
  if (cornerNormals.empty()) {
    cornerNormals.assign(n, ccl::zero_float3());
    // the sum of the face normals around each point (indexed by point: a map here cost more than mikktspace itself)
    std::vector<Vec3> pointNormals;
    if (smooth && !points.empty()) {
      pointNormals.assign(size_t(*std::max_element(points.begin(), points.end())) + 1, ccl::zero_float3());
    }
    for (size_t t = 0; t + 2 < tris.size(); t += 3) {
      const int c0 = tris[t], c1 = tris[t + 1], c2 = tris[t + 2];
      const Vec3 ng = ccl::safe_normalize(
          ccl::cross(positions[c1] - positions[c0], positions[c2] - positions[c0]));
      for (int c : {c0, c1, c2}) {
        cornerNormals[c] = ng;
        if (smooth) {
          pointNormals[points[c]] += ng;
        }
      }
    }
    if (smooth) {
      for (size_t c = 0; c < n; c++) {
        cornerNormals[c] = pointNormals[points[c]];
      }
    }
  }
  for (Vec3 &normal : cornerNormals) {
    normal = ccl::safe_normalize(normal);
  }

  ccl::Attribute *tangentAttr = attributes.add(
      ccl::ATTR_STD_UV_TANGENT, ccl::ustring(uvName + ".tangent"));
  ccl::Attribute *signAttr = attributes.add(
      ccl::ATTR_STD_UV_TANGENT_SIGN, ccl::ustring(uvName + ".tangent_sign"));
  if (subdivided) {
    tangentAttr->flags |= ccl::ATTR_SUBDIVIDED;
    signAttr->flags |= ccl::ATTR_SUBDIVIDED;
  }
  Vec3 *tangentData = tangentAttr->data_float3();
  float *signData = signAttr->data_float();
  std::fill(tangentData, tangentData + n, ccl::make_float3(1.f, 0.f, 0.f));
  std::fill(signData, signData + n, 1.f);

  TangentMesh mesh{positions, uvs, cornerNormals, tris, tangentData, signData};
  mikk::Mikktspace<TangentMesh>(mesh).genTangSpace();
}
}  // namespace

HdHouCyclesMeshObject::HdHouCyclesMeshObject() = default;
HdHouCyclesMeshObject::~HdHouCyclesMeshObject() = default;

void HdHouCyclesMeshObject::create(ccl::Scene *scene, SdfPath const &id, HdHouCyclesSession *session)
{
  if (_mesh) {
    return;
  }

  _mesh = scene->create_node<ccl::Mesh>();
  _mesh->name = id.GetString();

  ccl::array<ccl::Node *> shaders(1);
  shaders[0] = scene->default_surface;
  scene->default_surface->tag_used(scene);
  _mesh->set_used_shaders(shaders);
  _objects.attach(session, _mesh, id);
  _session = session;
}

void HdHouCyclesMeshObject::destroy(ccl::Scene *scene)
{
  if (!_mesh) {
    return;
  }
  _session->setGeometryLight(this, false);
  if (_materialObj && _usesMaterialLight) {
    _materialObj->releaseLightShader(this, _session);
  }
  _objects.destroy(scene);
  scene->delete_node(_mesh);
  _mesh = nullptr;
  if (_emissionShader) {
    scene->delete_node(_emissionShader);
    _emissionShader = nullptr;
  }
}

void HdHouCyclesMeshObject::setVisible(bool visible)
{
  _objects.setVisible(visible);
}

void HdHouCyclesMeshObject::setTransform(GfMatrix4d const &local, double metersPerUnit)
{
  _objects.setTransform(local, metersPerUnit);
  _dirty |= _subdivide || _dice;  // dicing depends on the object transform
}

void HdHouCyclesMeshObject::setTransform(TimeSamples<GfMatrix4d> const &samples, double metersPerUnit)
{
  _objects.setTransform(samples, metersPerUnit);
  _dirty |= _subdivide || _dice;
}

void HdHouCyclesMeshObject::setTopology(HdMeshTopology const &topology, SdfPath const &id)
{
  _topology = topology;
  _id = id;
  _dirty = true;
}

void HdHouCyclesMeshObject::setPoints(VtVec3fArray const &points)
{
  _points = points;
  _pointSamples = {};
  _objects.setDeformAnimated(false);
  syncPointMove();
  _dirty = true;
}

void HdHouCyclesMeshObject::setPoints(TimeSamples<VtVec3fArray> const &samples)
{
  _points = samples.values[samples.values.size() / 2];
  _pointSamples = samples;
  _objects.setDeformAnimated(samples.animated || _primvarAnimated);
  syncPointMove();
  _dirty = true;
}

void HdHouCyclesMeshObject::syncPointMove()
{
  // Karma's `velocity` of a deforming mesh: how far each point moves over the shutter (the steps span it). In the prim's space:
  // the materials' AOV Output node takes it to world space and adds it to the move of the object
  syncPointMovePrimvar(_primvars, _pointSamples, _session && _session->wantsVelocity());
}

void HdHouCyclesMeshObject::setNormals(VtValue const &normals, HdInterpolation interpolation)
{
  _normals = normals.IsHolding<VtVec3fArray>() ? normals.UncheckedGet<VtVec3fArray>() :
                                                  VtVec3fArray();
  _normalsInterpolation = interpolation;
  _dirty = true;
}

void HdHouCyclesMeshObject::setSmoothWithoutNormals(bool smooth)
{
  if (smooth != _smoothWithoutNormals) {
    _smoothWithoutNormals = smooth;
    _dirty = true;
  }
}

void HdHouCyclesMeshObject::syncDisplayColor(HdRprim const &prim,
                                             HdSceneDelegate *delegate,
                                             ccl::Shader *perElementShader)
{
  static const HdInterpolation interpolations[] = {HdInterpolationConstant,
                                                   HdInterpolationUniform,
                                                   HdInterpolationVertex,
                                                   HdInterpolationFaceVarying};
  VtVec3fArray colors;
  HdInterpolation found = HdInterpolationConstant;
  const PrimvarScope::Use scope(delegate, prim.GetId());
  for (HdInterpolation interpolation : interpolations) {
    for (HdPrimvarDescriptor const &desc : scope->descriptors(interpolation)) {
      if (desc.name != HdTokens->displayColor) {
        continue;
      }
      const VtVec3fArray values = displayColorValues(delegate->Get(prim.GetId(), desc.name));
      if (!values.empty()) {
        colors = values;
        found = interpolation;
      }
    }
  }

  // A colour that changes over the shutter is read at the time of the ray, as Karma blurs it (core patch 0034); its mean
  // where the mesh is diced or refined
  _colorSteps.clear();
  if (!colors.empty() && _session) {
    const TimeSamples<VtVec3fArray> samples = sampleVec3Primvar(delegate, prim.GetId(), _session, HdTokens->displayColor, colors);
    _primvarAnimated |= samples.animated;
    float open, close;
    if (samples.moving() && _session->shutterInterval(&open, &close) && samples.values.size() > 1 &&
        std::all_of(samples.values.begin(), samples.values.end(), [&](VtVec3fArray const &v) { return v.size() == colors.size(); }))
    {
      _colorSteps = shutterSteps(samples, open, close);
      colors = averageOverShutter(samples, open, close);
    }
    _objects.setDeformAnimated(_pointSamples.animated || _primvarAnimated);
  }

  _colors = colors;
  _colorsInterpolation = found;
  _colorShader = perElementShader;
  const GfVec3f constant = (found == HdInterpolationConstant && !colors.empty()) ?
                               colors[0] :
                               GfVec3f(0.8f);
  _objects.setColor(constant, !colors.empty());
  _dirty = true;
}

void HdHouCyclesMeshObject::setSubdivision(bool enabled, PxOsdSubdivTags const &tags)
{
  _subdivide = enabled;
  _subdivTags = tags;
  _dirty = true;
}

void HdHouCyclesMeshObject::setDisplacement(bool dice, float rate, int maxLevel)
{
  if (dice != _dice || rate != _diceRate || maxLevel != _diceMaxLevel) {
    _dice = dice;
    _diceRate = rate;
    _diceMaxLevel = maxLevel;
    _dirty = true;
  }
}

static void addGeneratedCoordinates(ccl::AttributeSet &attributes, ccl::array<ccl::float3> const &verts);

void HdHouCyclesMeshObject::rebuildSubdivision(ccl::Scene *scene)
{
  const size_t numPoints = size_t(_topology.GetNumPoints());
  if (_points.size() < numPoints) {
    TF_WARN("%s: %zu points for a topology with %zu", _id.GetText(), _points.size(), numPoints);
    return;
  }

  VtIntArray const &counts = _topology.GetFaceVertexCounts();
  VtIntArray const &indices = _topology.GetFaceVertexIndices();
  const bool flip = _topology.GetOrientation() == PxOsdOpenSubdivTokens->leftHanded;
  std::vector<bool> hole(counts.size(), false);
  for (int h : _topology.GetHoleIndices()) {
    if (size_t(h) < hole.size()) {
      hole[h] = true;
    }
  }

  size_t numFaces = 0, numNgons = 0, numCorners = 0;
  for (size_t f = 0; f < counts.size(); f++) {
    if (!hole[f]) {
      numFaces++;
      numNgons += counts[f] == 4 ? 0 : 1;
      numCorners += counts[f];
    }
  }
  _mesh->set_subdivision_type(_subdivide ? ccl::Mesh::SUBDIVISION_CATMULL_CLARK : ccl::Mesh::SUBDIVISION_LINEAR);
  _mesh->reserve_subd_faces(int(numFaces), int(numNgons), int(numCorners));

  // displayColor per face corner, in the order the faces are added
  const bool varyingColor = !_colors.empty() && (_colorsInterpolation != HdInterpolationConstant || !_colorSteps.empty()) &&
                            _colorShader;
  std::vector<GfVec3f> cornerColors;
  std::vector<std::vector<GfVec2f>> cornerUVs(_uvs.size());
  std::vector<std::vector<GfVec4f>> cornerPrimvars(_primvars.size());
  // where each corner's value comes from, for the values over the shutter (core patch 0034)
  std::vector<size_t> colorSources;
  std::vector<std::vector<size_t>> primvarSources(_primvars.size()), uvSources(_uvs.size());
  std::vector<int> corners;
  const std::vector<int> slots = faceSlots();
  std::vector<Vec3> cornerPositions;
  std::vector<int> cornerPoints, cornerTris;
  cornerPositions.reserve(numCorners);
  cornerPoints.reserve(numCorners);
  cornerTris.reserve(3 * numCorners);
  if (varyingColor) {
    cornerColors.reserve(numCorners);
    colorSources.reserve(numCorners);
  }
  for (size_t m = 0; m < _primvars.size(); m++) {
    cornerPrimvars[m].reserve(numCorners);
    primvarSources[m].reserve(numCorners);
  }
  for (size_t m = 0; m < _uvs.size(); m++) {
    cornerUVs[m].reserve(numCorners);
    uvSources[m].reserve(numCorners);
  }
  size_t offset = 0;
  for (size_t f = 0; f < counts.size(); f++) {
    const int n = counts[f];
    if (!hole[f] && offset + n <= indices.size()) {
      corners.assign(indices.begin() + offset, indices.begin() + offset + n);
      if (flip) {
        std::reverse(corners.begin(), corners.end());
      }
      _mesh->add_subd_face(corners.data(), n, slots[f], true);
      for (int c = 0; c < n; c++) {
        if (c >= 2) {
          cornerTris.insert(cornerTris.end(), {int(cornerPoints.size()), int(cornerPoints.size()) + c - 1,
                                               int(cornerPoints.size()) + c});
        }
      }
      for (int c = 0; c < n; c++) {
        GfVec3f const &p = _points[corners[c]];
        cornerPositions.push_back(ccl::make_float3(p[0], p[1], p[2]));
        cornerPoints.push_back(corners[c]);
      }
      for (int c = 0; varyingColor && c < n; c++) {
        const size_t k = flip ? n - 1 - c : c;
        const size_t source = _colorsInterpolation == HdInterpolationConstant ? 0 :
                              _colorsInterpolation == HdInterpolationUniform ? f :
                              _colorsInterpolation == HdInterpolationVertex  ? size_t(indices[offset + k]) :
                                                                               offset + k;
        cornerColors.push_back(source < _colors.size() ? _colors[source] : GfVec3f(0.f));
        colorSources.push_back(source);
      }
      for (size_t m = 0; m < _primvars.size(); m++) {
        GenericPrimvar const &primvar = _primvars[m];
        for (int c = 0; c < n; c++) {
          const size_t k = flip ? n - 1 - c : c;
          const size_t source = primvar.interpolation == HdInterpolationConstant ? 0 :
                                primvar.interpolation == HdInterpolationUniform  ? f :
                                primvar.interpolation == HdInterpolationFaceVarying ?
                                                                                  offset + k :
                                                                                  size_t(indices[offset + k]);
          cornerPrimvars[m].push_back(source < primvar.values.size() ? primvar.values[source] : GfVec4f(0.f));
          primvarSources[m].push_back(source);
        }
      }
      for (size_t m = 0; m < _uvs.size(); m++) {
        for (int c = 0; c < n; c++) {
          const size_t k = flip ? n - 1 - c : c;
          const size_t source = _uvs[m].interpolation == HdInterpolationVertex ?
                                    size_t(indices[offset + k]) :
                                    offset + k;
          cornerUVs[m].push_back(source < _uvs[m].values.size() ? _uvs[m].values[source] :
                                                                  GfVec2f(0.f));
          uvSources[m].push_back(source);
        }
      }
    }
    offset += n;
  }

  ccl::array<ccl::float3> verts;
  verts.reserve(numPoints);
  for (size_t i = 0; i < numPoints; i++) {
    verts.push_back_reserved(ccl::make_float3(_points[i][0], _points[i][1], _points[i][2]));
  }
  _mesh->set_verts(verts);
  if (generatedUsed()) {  // the control cage's box; Cycles interpolates it over the patches
    addGeneratedCoordinates(_mesh->subd_attributes, _mesh->get_verts());
  }

  // Deformation blur: every step but the middle one (the vertices above) of the control points, `verts + ngons` values apart;
  // Cycles evaluates the patches of each step at the vertices it dices (core patch 0026). Catmull-Clark only: linear dicing
  // has no patches to move
  const bool deform = _subdivide && _pointSamples.moving() && _pointSamples.values.size() % 2 == 1;
  _mesh->set_motion_steps(deform ? uint(_pointSamples.values.size()) : 0);
  _mesh->set_use_motion_blur(deform);
  if (deform) {
    ccl::Attribute *attr = _mesh->subd_attributes.add(ccl::ATTR_STD_MOTION_VERTEX_POSITION);
    const size_t stride = attr->buffer.size() / sizeof(ccl::float3) / (_pointSamples.values.size() - 1);
    ccl::float3 *data = attr->data_float3();
    for (size_t s = 0, step = 0; s < _pointSamples.values.size(); s++) {
      if (s == _pointSamples.values.size() / 2) {
        continue;
      }
      VtVec3fArray const &p = _pointSamples.values[s];
      for (size_t i = 0; i < numPoints && i < p.size(); i++) {
        data[step * stride + i] = ccl::make_float3(p[i][0], p[i][1], p[i][2]);
      }
      step++;
    }
  }

  const PxOsdSubdivTags noTags;  // linear dicing (displacement) has no creases
  PxOsdSubdivTags const &tags = _subdivide ? _subdivTags : noTags;

  // Crease chains: `lengths` vertices per chain, one sharpness per chain or per edge. Cycles'
  // weights are USD's sharpness (0..10, 10 = infinite) divided by 10.
  VtIntArray const &creaseIndices = tags.GetCreaseIndices();
  VtIntArray const &creaseLengths = tags.GetCreaseLengths();
  VtFloatArray const &creaseWeights = tags.GetCreaseWeights();
  ccl::array<int> creaseEdges;
  ccl::array<float> creaseValues;
  size_t first = 0, edge = 0;
  for (size_t c = 0; c < creaseLengths.size(); c++) {
    const int length = creaseLengths[c];
    for (int e = 0; e + 1 < length && first + e + 1 < creaseIndices.size(); e++, edge++) {
      const size_t w = creaseWeights.size() == creaseLengths.size() ? c : edge;
      if (w >= creaseWeights.size() || size_t(creaseIndices[first + e]) >= numPoints ||
          size_t(creaseIndices[first + e + 1]) >= numPoints)
      {
        continue;
      }
      creaseEdges.push_back_slow(creaseIndices[first + e]);
      creaseEdges.push_back_slow(creaseIndices[first + e + 1]);
      creaseValues.push_back_slow(std::min(creaseWeights[w] / 10.f, 1.f));
    }
    first += length;
    if (creaseWeights.size() == creaseLengths.size()) {
      edge = 0;
    }
  }
  _mesh->set_subd_creases_edge(creaseEdges);
  _mesh->set_subd_creases_weight(creaseValues);

  VtIntArray const &cornerIndices = tags.GetCornerIndices();
  VtFloatArray const &cornerWeights = tags.GetCornerWeights();
  ccl::array<int> cornerVerts;
  ccl::array<float> cornerValues;
  for (size_t i = 0; i < cornerIndices.size() && i < cornerWeights.size(); i++) {
    if (size_t(cornerIndices[i]) >= numPoints) {
      continue;
    }
    cornerVerts.push_back_slow(cornerIndices[i]);
    cornerValues.push_back_slow(std::min(cornerWeights[i] / 10.f, 1.f));
  }
  // USD's default boundary rule (edgeAndCorner) keeps the corners of an open surface where they are;
  // Cycles always rounds them off, so pin vertices that belong to a single face with an infinite crease.
  if (tags.GetVertexInterpolationRule() == PxOsdOpenSubdivTokens->edgeAndCorner) {
    std::vector<int> facesOfVertex(numPoints, 0);
    size_t at = 0;
    for (size_t f = 0; f < counts.size(); f++) {
      for (int c = 0; c < counts[f] && at + c < indices.size(); c++) {
        if (!hole[f] && size_t(indices[at + c]) < numPoints) {
          facesOfVertex[indices[at + c]]++;
        }
      }
      at += counts[f];
    }
    std::vector<bool> pinned(numPoints, false);
    for (int v : cornerVerts) {
      pinned[size_t(v)] = true;
    }
    for (size_t v = 0; v < numPoints; v++) {
      if (facesOfVertex[v] == 1 && !pinned[v]) {
        cornerVerts.push_back_slow(int(v));
        cornerValues.push_back_slow(1.f);
      }
    }
  }
  _mesh->set_subd_vert_creases(cornerVerts);
  _mesh->set_subd_vert_creases_weight(cornerValues);

  _mesh->set_subd_dicing_rate(_diceRate);
  _mesh->set_subd_max_level(_diceMaxLevel);
  // Instances share this mesh and Cycles dices it once: with the transform of the instance nearest to the camera (the
  // prototype's own transform can be far from all of them, and the near ones then came out faceted)
  const double unit = _objects.metersPerUnit();
  const GfVec3d eye = _session ? _session->view().position : GfVec3d(0.0);
  _mesh->set_subd_objecttoworld(ccl::transform_scale(ccl::make_float3(float(unit))) *
                                convertTransform(_objects.diceTransform(eye)));

  for (size_t m = 0; m < _uvs.size(); m++) {
    if (cornerUVs[m].size() != numCorners) {
      continue;
    }
    if (tangentsUsed(m) && !_uvs[m].generated) {
      addTangents(_mesh->subd_attributes, true, _uvs[m].name.GetString(), cornerPositions, cornerUVs[m],
                  {}, cornerPoints, cornerTris, true);
    }
    if (!uvUsed(m)) {
      continue;
    }
    ccl::Attribute *attr = _mesh->subd_attributes.add(ccl::ATTR_STD_UV,
                                                       ccl::ustring(_uvs[m].name.GetString()));
    // a uv map that changes over the shutter: every step, one after the other (core patch 0034)
    const size_t uvSteps = _uvs[m].steps.size();
    if (uvSteps > 1) {
      attr->motion_steps = int(uvSteps);
      attr->resize(_mesh, ccl::ATTR_PRIM_SUBD, false);
    }
    ccl::float2 *data = attr->data_float2();
    const size_t perStep = attr->element_size(_mesh, ccl::ATTR_PRIM_SUBD) / std::max<size_t>(uvSteps, 1);
    for (size_t s = 0; s < std::max<size_t>(uvSteps, 1); s++) {
      for (size_t i = 0; i < numCorners; i++) {
        const GfVec2f v = uvSteps > 1 ? (uvSources[m][i] < _uvs[m].steps[s].size() ? _uvs[m].steps[s][uvSources[m][i]] : GfVec2f(0.f)) :
                                        cornerUVs[m][i];
        data[s * perStep + i] = ccl::make_float2(v[0], v[1]);
      }
    }
  }

  // Primvars and colours that change over the shutter: every step, one after the other, each step as many values as the corners
  // and the n-gons' centres Cycles adds after them (core patch 0034)
  // Whether the cage is closed (every edge between two faces). Cycles refines a vertex attribute without the corners the
  // delegate pins on an open boundary (Karma keeps them: M02_displaycolor), so only a closed cage's are refined smoothly
  int closedCage = -1;  // not known yet
  auto isClosed = [&]() {
    if (closedCage < 0) {
      std::vector<uint64_t> edges;
      edges.reserve(numCorners);
      size_t at = 0;
      for (size_t f = 0; f < counts.size(); f++) {
        for (int c = 0; !hole[f] && c < counts[f] && at + counts[f] <= indices.size(); c++) {
          const uint32_t a = uint32_t(indices[at + c]), b = uint32_t(indices[at + (c + 1) % counts[f]]);
          edges.push_back(uint64_t(std::min(a, b)) << 32 | std::max(a, b));
        }
        at += counts[f];
      }
      std::sort(edges.begin(), edges.end());
      bool closed = !edges.empty() && edges.size() % 2 == 0;
      for (size_t e = 0; closed && e < edges.size(); e += 2) {
        closed = edges[e] == edges[e + 1] && (e + 2 >= edges.size() || edges[e + 2] != edges[e]);
      }
      closedCage = closed ? 1 : 0;
    }
    return closedCage == 1;
  };
  for (size_t m = 0; m < _primvars.size(); m++) {
    if (!primvarUsed(m)) {
      continue;
    }
    const int motionSteps = int(_primvars[m].steps.size());
    // A vertex primvar of a Catmull-Clark surface is refined as the points are (OpenSubdiv's vertex interpolation, what Karma
    // does): per corner, Cycles would only interpolate it linearly across each face of the cage
    if (_subdivide && _primvars[m].interpolation == HdInterpolationVertex && motionSteps <= 1 &&
        _primvars[m].values.size() >= numPoints && isClosed())
    {
      // (float4, not RGBA: Cycles evaluates a subdivided RGBA attribute as bytes)
      const int components = _primvars[m].components;
      ccl::Attribute *a = _mesh->subd_attributes.add(ccl::ustring(_primvars[m].name.GetString()),
                                                     components == 1 ? ccl::TypeFloat : components == 2 ? ccl::TypeFloat2 : ccl::TypeFloat4,
                                                     ccl::ATTR_ELEMENT_VERTEX);
      a->flags |= ccl::ATTR_SUBDIVIDED;
      GenericAttribute const vertex{components, a->data()};
      for (size_t i = 0; i < numPoints; i++) {
        vertex.set(i, _primvars[m].values[i]);
      }
      continue;
    }
    GenericAttribute const attr = addGenericAttribute(
        _mesh->subd_attributes, _primvars[m], ccl::ATTR_ELEMENT_CORNER, true, motionSteps);
    const size_t perStep = _mesh->subd_attributes.find(ccl::ustring(_primvars[m].name.GetString()))
                               ->element_size(_mesh, ccl::ATTR_PRIM_SUBD) / std::max(motionSteps, 1);
    for (int s = 0; s < std::max(motionSteps, 1); s++) {
      for (size_t i = 0; i < cornerPrimvars[m].size(); i++) {
        VtVec4fArray const *step = motionSteps ? &_primvars[m].steps[s] : nullptr;
        attr.set(s * perStep + i, step ? (primvarSources[m][i] < step->size() ? (*step)[primvarSources[m][i]] : GfVec4f(0.f)) :
                                         cornerPrimvars[m][i]);
      }
    }
  }

  ccl::Shader *base = scene->default_surface;
  if (varyingColor && _subdivide && _colorsInterpolation == HdInterpolationVertex && _colorSteps.size() <= 1 &&
      _colors.size() >= numPoints && isClosed())
  {
    // a vertex colour is refined as the points are (see the primvars above; float4, not RGBA)
    ccl::Attribute *attr = _mesh->subd_attributes.add(ccl::ustring("displayColor"), ccl::TypeFloat4, ccl::ATTR_ELEMENT_VERTEX);
    attr->flags |= ccl::ATTR_SUBDIVIDED;
    ccl::float4 *data = attr->data_float4();
    for (size_t i = 0; i < numPoints; i++) {
      data[i] = ccl::make_float4(_colors[i][0], _colors[i][1], _colors[i][2], 1.f);
    }
    base = _colorShader;
  }
  else if (varyingColor && cornerColors.size() == numCorners) {
    ccl::Attribute *attr = _mesh->subd_attributes.add(
        ccl::ustring("displayColor"), ccl::TypeRGBA, ccl::ATTR_ELEMENT_CORNER);
    attr->flags |= ccl::ATTR_SUBDIVIDED;
    const size_t colorSteps = _colorSteps.size();
    if (colorSteps > 1) {
      attr->motion_steps = int(colorSteps);
      attr->resize(_mesh, ccl::ATTR_PRIM_SUBD, false);
    }
    const size_t perStep = attr->element_size(_mesh, ccl::ATTR_PRIM_SUBD) / std::max<size_t>(colorSteps, 1);
    ccl::float4 *data = attr->data_float4();
    for (size_t s = 0; s < std::max<size_t>(colorSteps, 1); s++) {
      for (size_t i = 0; i < cornerColors.size(); i++) {
        const GfVec3f c = colorSteps > 1 ? (colorSources[i] < _colorSteps[s].size() ? _colorSteps[s][colorSources[i]] : GfVec3f(0.f)) :
                                           cornerColors[i];
        data[s * perStep + i] = ccl::make_float4(c[0], c[1], c[2], 1.f);
      }
    }
    base = _colorShader;
  }
  if (_material) {
    base = _material;
  }
  _base = base;  // applied by finishCommit(), under the scene lock
}

void HdHouCyclesMeshObject::setSubsets(std::vector<Subset> subsets)
{
  bool same = subsets.size() == _subsets.size();
  for (size_t i = 0; same && i < subsets.size(); i++) {
    same = subsets[i].shader == _subsets[i].shader && subsets[i].faces == _subsets[i].faces;
  }
  if (!same) {
    _subsets = std::move(subsets);
    _dirty = true;
  }
}

std::vector<int> HdHouCyclesMeshObject::faceSlots() const
{
  if (!_slotOverride.empty()) {
    return _slotOverride;
  }
  std::vector<int> slots(size_t(_topology.GetNumFaces()), 0);
  for (size_t i = 0; i < _subsets.size(); i++) {
    for (int face : _subsets[i].faces) {
      if (face >= 0 && size_t(face) < slots.size()) {
        slots[size_t(face)] = int(i) + 1;
      }
    }
  }
  return slots;
}

void HdHouCyclesMeshObject::setEmission(MeshLightSpec const &spec, double metersPerUnit)
{
  const bool same = spec.isLight == _emission.isLight && spec.radiance == _emission.radiance &&
                    spec.normalize == _emission.normalize && spec.temperature == _emission.temperature &&
                    spec.kelvin == _emission.kelvin &&
                    metersPerUnit == _emissionUnit;
  if (!same) {
    _emission = spec;
    _session->setGeometryLight(this, spec.isLight);
    _emissionUnit = metersPerUnit;
    _dirty = true;
  }
}

void HdHouCyclesMeshObject::setMaterialObject(HdHouCyclesMaterial *material)
{
  if (material != _materialObj) {
    if (_materialObj && _usesMaterialLight) {
      _materialObj->releaseLightShader(this, _session);
      _usesMaterialLight = false;
    }
    _materialObj = material;
    _dirty |= _emission.isLight;
  }
}

ccl::Shader *HdHouCyclesMeshObject::buildEmissionShader(ccl::Scene *scene)
{
  GfVec3f radiance = _emission.radiance;
  if (_emission.normalize) {
    // UsdLux: the intensity is spread over the surface
    double area = 0.0;
    for (size_t i = 0; i < _mesh->num_triangles(); i++) {
      const ccl::Mesh::Triangle t = _mesh->get_triangle(i);
      const ccl::float3 *p = _mesh->get_verts().data();
      area += 0.5 * double(ccl::len(ccl::cross(p[t.v[1]] - p[t.v[0]], p[t.v[2]] - p[t.v[0]])));
    }
    area *= _emissionUnit * _emissionUnit;
    if (area > 0.0) {
      radiance /= float(area);
    }
  }

  if (_materialObj && _materialObj->shader()) {
    // The bound material keeps its look; the light's emission is added to its shader
    LightOverlay overlay;
    overlay.radiance = radiance;
    overlay.temperature = _emission.temperature;
    overlay.kelvin = _emission.kelvin;
    _usesMaterialLight = true;
    return _materialObj->lightShader(this, overlay, _session, scene);
  }
  if (_usesMaterialLight && _materialObj) {
    _materialObj->releaseLightShader(this, _session);
  }
  _usesMaterialLight = false;
  if (!_emissionShader) {
    _emissionShader = scene->create_node<ccl::Shader>();
    _emissionShader->name = _id.GetString() + ":light";
    // A geometry light is a light: sampled as one however dim it is (Cycles' automatic choice skips emission under 0.5)
    _emissionShader->set_emission_sampling_method(ccl::EMISSION_SAMPLING_FRONT_BACK);
  }
  auto graph = std::make_unique<ccl::ShaderGraph>();
  // Without a material the surface has the default look
  auto *info = graph->create_node<ccl::ObjectInfoNode>();
  ccl::ShaderOutput *surface = _session->defaultSurface(graph.get(), info->output("Color"));
  auto *emission = graph->create_node<ccl::EmissionNode>();
  emission->set_color(ccl::make_float3(radiance[0], radiance[1], radiance[2]));
  emission->set_strength(1.f);
  if (_emission.temperature) {
    auto *blackbody = graph->create_node<ccl::BlackbodyNode>();
    blackbody->set_temperature(_emission.kelvin);
    auto *tint = graph->create_node<ccl::VectorMathNode>();
    tint->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
    tint->set_vector2(ccl::make_float3(radiance[0], radiance[1], radiance[2]));
    graph->connect(blackbody->output("Color"), tint->input("Vector1"));
    graph->connect(tint->output("Vector"), emission->input("Color"));
  }
  auto *add = graph->create_node<ccl::AddClosureNode>();
  graph->connect(surface, add->input("Closure1"));
  graph->connect(emission->output("Emission"), add->input("Closure2"));
  graph->connect(add->output("Closure"), graph->output()->input("Surface"));
  _emissionShader->set_graph(std::move(graph));
  _emissionShader->tag_update(scene);
  return _emissionShader;
}

void HdHouCyclesMeshObject::applyShaders(ccl::Scene *scene, ccl::Shader *base)
{
  if (_emission.isLight) {
    base = buildEmissionShader(scene);
  }
  else if (_usesMaterialLight && _materialObj) {
    _materialObj->releaseLightShader(this, _session);
    _usesMaterialLight = false;
  }
  ccl::array<ccl::Node *> shaders(1 + _subsets.size());
  shaders[0] = base;
  for (size_t i = 0; i < _subsets.size(); i++) {
    shaders[i + 1] = _subsets[i].shader && (!_emission.isLight || _usesMaterialLight) ? _subsets[i].shader : base;
  }
  for (ccl::Node *shader : shaders) {
    static_cast<ccl::Shader *>(shader)->tag_used(scene);
  }
  _mesh->set_used_shaders(shaders);
}

void HdHouCyclesMeshObject::syncUVs(HdRprim const &prim, HdSceneDelegate *delegate)
{
  _uvs.clear();
  const PrimvarScope::Use scope(delegate, prim.GetId());
  for (HdInterpolation interpolation : {HdInterpolationVertex, HdInterpolationFaceVarying}) {
    for (HdPrimvarDescriptor const &desc : scope->descriptors(interpolation)) {
      // Not only the texture coordinate role: UsdPrimvarReader_float2 reads any float2 as a UV map
      const VtValue value = delegate->Get(prim.GetId(), desc.name);
      if (value.IsHolding<VtVec2fArray>()) {
        _uvs.push_back({desc.name, value.UncheckedGet<VtVec2fArray>(), interpolation});
      }
    }
  }
  // A uv map that changes over the shutter is read at the time of the ray (core patch 0034)
  _uvAnimated = false;
  float open, close;
  if (_session) {
    const bool shutter = _session->shutterInterval(&open, &close);
    for (UVMap &uv : _uvs) {
      const TimeSamples<VtVec2fArray> samples = sampleVec2Primvar(delegate, prim.GetId(), _session, uv.name, uv.values);
      _uvAnimated |= samples.animated;
      if (shutter) {
        uv.steps = shutterSteps(samples, open, close);
      }
    }
  }
  // Karma 22 gives a mesh with no `st` the parametric coordinates of each face (the whole 0..1 square on a quad); Karma 21 and
  // a mesh with other uv maps but no `st` read (0, 0), which is what a missing map gives here too
  const TfToken st("st");
  if (std::none_of(_uvs.begin(), _uvs.end(), [&](UVMap const &uv) { return uv.name == st; })) {
    VtIntArray const &counts = _topology.GetFaceVertexCounts();
    VtVec2fArray tiles;
    tiles.reserve(_topology.GetFaceVertexIndices().size());
    for (int n : counts) {
      for (int c = 0; c < n; c++) {
        // quad: (0,0) (1,0) (1,1) (0,1), measured. Triangle: (0,0) (1,0) (0,1), not measured. Other faces: no tile
        static const GfVec2f quad[4] = {GfVec2f(0, 0), GfVec2f(1, 0), GfVec2f(1, 1), GfVec2f(0, 1)};
        tiles.push_back(n == 4 ? quad[c] : n == 3 ? (c == 0 ? GfVec2f(0, 0) : c == 1 ? GfVec2f(1, 0) : GfVec2f(0, 1)) : GfVec2f(0, 0));
      }
    }
    if (!tiles.empty()) {
      _uvs.push_back({st, std::move(tiles), HdInterpolationFaceVarying, true});
    }
  }
  _dirty = true;
}

void HdHouCyclesMeshObject::setDisplayColors(VtVec3fArray const &colors,
                                             HdInterpolation interpolation,
                                             ccl::Shader *perElementShader)
{
  _colors = colors;
  _colorSteps.clear();
  _colorsInterpolation = interpolation;
  _colorShader = perElementShader;
  _objects.setColor(interpolation == HdInterpolationConstant && !colors.empty() ? colors[0] : GfVec3f(0.8f),
                    !colors.empty());
  _dirty = true;
}

void HdHouCyclesMeshObject::setUV(TfToken const &name, VtVec2fArray const &values, HdInterpolation interpolation)
{
  _uvs.clear();
  _uvs.push_back({name, values, interpolation});
  _dirty = true;
}

void HdHouCyclesMeshObject::addUV(TfToken const &name, VtVec2fArray const &values, HdInterpolation interpolation)
{
  _uvs.push_back({name, values, interpolation});
  _dirty = true;
}

void HdHouCyclesMeshObject::setDisplayColorSteps(std::vector<VtVec3fArray> steps)
{
  _colorSteps = std::move(steps);
  _dirty = true;
}

void HdHouCyclesMeshObject::setPrimvars(std::vector<GenericPrimvar> primvars)
{
  _primvars = std::move(primvars);
  _dirty = true;
}

void HdHouCyclesMeshObject::syncPrimvars(HdRprim const &prim, HdSceneDelegate *delegate)
{
  _primvars = readGenericPrimvars(prim, delegate, true);
  _primvarAnimated = _uvAnimated;
  // Primvars that change over the shutter are read at the time of the ray (core patch 0034); those of one or three floats
  // are given their mean where the mesh is diced or refined
  if (_session) {
    _primvarAnimated |= samplePrimvarSteps(_primvars, delegate, prim.GetId(), _session, true);
    _objects.setDeformAnimated(_pointSamples.animated || _primvarAnimated);
  }
  if (_session && _session->wantsElementIds()) {
    // Karma's `element` / `primid` AOV: the face a hit is on. The materials read this attribute
    GenericPrimvar element{TfToken("hc_element"), HdInterpolationUniform, 1, VtVec4fArray(size_t(_topology.GetNumFaces()))};
    for (size_t f = 0; f < element.values.size(); f++) {
      element.values[f] = GfVec4f(float(f), 0.f, 0.f, 1.f);
    }
    _primvars.push_back(std::move(element));
  }
  syncPointMove();
  _dirty = true;
}

void HdHouCyclesMeshObject::rebuild(ccl::Scene *scene)
{
  _mesh->clear(true);
  _mesh->set_subdivision_type(ccl::Mesh::SUBDIVISION_NONE);
  _mesh->set_motion_steps(0);
  _mesh->set_use_motion_blur(false);
  // Cycles' OpenSubdiv has no "none" boundary rule (which drops the faces along an open boundary, as Karma does): refine
  // those meshes here. A subdivision surface that moves is diced by Cycles, every motion step with it (core patch 0026),
  // unless `primvars:cycles:object:subd_motion_level` asks for a fixed level
  const bool moving = _pointSamples.moving() && _pointSamples.values.size() % 2 == 1;
  const bool noBoundary = _subdivide && _subdivTags.GetVertexInterpolationRule() == PxOsdOpenSubdivTokens->none;
  // A dense cage (a triangulated one above all: OpenSubdiv makes 3 irregular patches of each triangle) costs Cycles'
  // adaptive subdivision several GB in patch tables before any dicing. Karma's memory follows the diced polygons alone:
  // refine those meshes once here, on the limit surface
  size_t patches = 0, triangles = 0;
  if (_subdivide) {
    for (int count : _topology.GetFaceVertexCounts()) {
      patches += count == 4 ? 1 : size_t(std::max(count, 0));
      triangles += count == 3;
    }
  }
  const bool dense = patches > kMaxAdaptivePatches;
  if (dense && !_warnedDense) {
    _warnedDense = true;
    std::fprintf(stderr,
                 "hdHouCycles: warning: %s: Catmull-Clark over %d faces (%d%% triangles, %zu patches): refined once "
                 "instead of adaptive subdivision, which would need several GB\n",
                 _id.GetText(), _topology.GetNumFaces(),
                 int(100 * triangles / std::max<size_t>(size_t(_topology.GetNumFaces()), 1)), patches);
  }
  if (_subdivide && ((moving && _subdMotionLevel > 0) || noBoundary || dense) && rebuildRefined(scene)) {
    return;
  }
  if (_subdivide || _dice) {
    rebuildSubdivision(scene);
    return;
  }
  rebuildTriangles(scene);
}

bool HdHouCyclesMeshObject::rebuildRefined(ccl::Scene *scene)
{
  const size_t numPoints = size_t(_topology.GetNumPoints());
  if (_points.size() < numPoints) {
    return false;
  }
  for (VtVec3fArray const &step : _pointSamples.values) {
    if (step.size() != _points.size()) {
      return false;
    }
  }
  // True displacement on a surface that does not move: the refined mesh is diced by Cycles (linear patches between the limit
  // points), so the displacement is evaluated at the micropolygons as Karma does, not at the refined vertices alone. On a
  // moving one (Cycles cannot dice a surface that moves) it pushes the refined vertices around, so that mesh gets denser
  const bool diceRefined = _dice && !_pointSamples.moving();
  const int level = _subdMotionLevel > 0 ? _subdMotionLevel :
                    _dice && !diceRefined ? SubdRefiner::automaticLevel(size_t(_topology.GetNumFaces()), 5, 1200000) :
                                            SubdRefiner::automaticLevel(size_t(_topology.GetNumFaces()));
  // The "none" boundary rule leaves no limit surface along an open boundary: the faces that touch it vanish
  HdMeshTopology source = _topology;
  if (_subdivTags.GetVertexInterpolationRule() == PxOsdOpenSubdivTokens->none) {
    VtIntArray const &counts = _topology.GetFaceVertexCounts(), &indices = _topology.GetFaceVertexIndices();
    std::map<std::pair<int, int>, int> edgeUses;
    size_t at = 0;
    for (int count : counts) {
      for (int c = 0; c < count && at + count <= indices.size(); c++) {
        const int a = indices[at + c], b = indices[at + (c + 1) % count];
        edgeUses[{std::min(a, b), std::max(a, b)}]++;
      }
      at += count;
    }
    std::set<int> boundary;
    for (auto const &[edge, uses] : edgeUses) {
      if (uses == 1) {
        boundary.insert(edge.first);
        boundary.insert(edge.second);
      }
    }
    VtIntArray holes = _topology.GetHoleIndices();
    at = 0;
    for (size_t f = 0; f < counts.size(); f++) {
      bool touches = false;
      for (int c = 0; c < counts[f] && at + c < indices.size(); c++) {
        touches |= boundary.count(indices[at + c]) > 0;
      }
      at += counts[f];
      if (touches && std::find(holes.begin(), holes.end(), int(f)) == holes.end()) {
        holes.push_back(int(f));
      }
    }
    source.SetHoleIndices(holes);
  }
  const SubdRefiner refiner(source, _subdivTags, level);
  if (!refiner.valid()) {
    return false;
  }

  // The plain mesh code runs on the refined mesh: swap the inputs, build, swap them back
  const size_t corners = _topology.GetFaceVertexIndices().size();
  auto mapColors = [&](VtVec3fArray &values, HdInterpolation &interpolation) {
    if (values.empty()) {
      return;
    }
    if (interpolation == HdInterpolationVertex && values.size() >= numPoints) {
      values = refiner.vertex(values);
    }
    else if (interpolation == HdInterpolationFaceVarying && values.size() == corners) {
      values = refiner.faceVarying(values);
    }
    else if (interpolation == HdInterpolationUniform) {
      values = refiner.uniform(values);
    }
    else if (interpolation != HdInterpolationConstant) {
      values.clear();
      interpolation = HdInterpolationConstant;
    }
  };

  TimeSamples<VtVec3fArray> samples = _pointSamples;
  if (samples.values.empty()) {
    samples.times = {0.f};
    samples.values = {_points};
  }
  // The refined vertices go onto the limit surface, and its normals shade the mesh (split along the creases that are still
  // sharp): what Cycles' own dicing and Karma give a static subdivision surface
  const bool leftHanded = _topology.GetOrientation() == PxOsdOpenSubdivTokens->leftHanded;
  VtVec3fArray normals;
  bool cornerNormals = false;
  bool onLimit = true;
  for (size_t s = 0; s < samples.values.size() && onLimit; s++) {
    VtVec3fArray limited;
    VtVec3fArray stepNormals;
    const bool frame = s == samples.values.size() / 2;
    onLimit = refiner.limit(samples.values[s], &limited, frame ? &stepNormals : nullptr, leftHanded, &cornerNormals);
    if (onLimit) {
      samples.values[s] = std::move(limited);
      if (frame) {
        normals = std::move(stepNormals);
      }
    }
  }
  if (!onLimit) {  // the refined control points, shaded smooth from the mesh itself
    for (VtVec3fArray &step : samples.values) {
      step = refiner.vertex(step);
    }
    normals.clear();
  }
  HdMeshTopology topology = refiner.topology();
  VtVec3fArray points = samples.values[samples.values.size() / 2];
  VtVec3fArray colors = _colors;
  HdInterpolation colorsInterpolation = _colorsInterpolation;
  mapColors(colors, colorsInterpolation);
  // the values over the shutter (core patch 0034) are refined as the frame's
  std::vector<VtVec3fArray> colorSteps = _colorSteps;
  for (VtVec3fArray &step : colorSteps) {
    HdInterpolation interpolation = _colorsInterpolation;
    mapColors(step, interpolation);
  }
  std::vector<UVMap> uvs = _uvs;
  for (UVMap &uv : uvs) {
    const size_t m = size_t(&uv - uvs.data());
    if (!uvUsed(m) && !tangentsUsed(m)) {
      uv.values.clear();  // nothing reads it: not refined
      uv.steps.clear();
      continue;
    }
    auto refineUV = [&](VtVec2fArray &values) {
      if (uv.interpolation == HdInterpolationVertex && values.size() >= numPoints) {
        values = refiner.vertex(values);
      }
      else if (uv.interpolation == HdInterpolationFaceVarying && values.size() == corners) {
        values = refiner.faceVarying(values);
      }
      else {
        values.clear();
      }
    };
    refineUV(uv.values);
    for (VtVec2fArray &step : uv.steps) {
      refineUV(step);
    }
  }
  std::vector<GenericPrimvar> primvars = _primvars;
  for (GenericPrimvar &primvar : primvars) {
    if (!primvarUsed(size_t(&primvar - primvars.data()))) {
      primvar.values.clear();  // nothing reads it: not refined
      primvar.steps.clear();
      continue;
    }
    auto refinePrimvar = [&](VtVec4fArray &values) {
      if (primvar.interpolation == HdInterpolationVertex && values.size() >= numPoints) {
        values = refiner.vertex(values);
      }
      else if (primvar.interpolation == HdInterpolationFaceVarying && values.size() == corners) {
        values = refiner.faceVarying(values);
      }
      else if (primvar.interpolation == HdInterpolationUniform) {
        values = refiner.uniform(values);
      }
      else if (primvar.interpolation != HdInterpolationConstant) {
        values.clear();
      }
    };
    refinePrimvar(primvar.values);
    for (VtVec4fArray &step : primvar.steps) {
      refinePrimvar(step);
    }
  }
  std::vector<int> slots = faceSlots();
  std::vector<int> refinedSlots(refiner.parentFace().size());
  for (size_t f = 0; f < refinedSlots.size(); f++) {
    refinedSlots[f] = slots[size_t(refiner.parentFace()[f])];
  }

  HdInterpolation normalsInterpolation = cornerNormals ? HdInterpolationFaceVarying : HdInterpolationVertex;
  std::swap(_normalsInterpolation, normalsInterpolation);
  std::swap(_topology, topology);
  std::swap(_points, points);
  std::swap(_pointSamples, samples);
  std::swap(_normals, normals);
  std::swap(_colors, colors);
  std::swap(_colorSteps, colorSteps);
  std::swap(_colorsInterpolation, colorsInterpolation);
  std::swap(_uvs, uvs);
  std::swap(_primvars, primvars);
  std::swap(_slotOverride, refinedSlots);
  const bool smooth = _smoothWithoutNormals, subdivide = _subdivide;
  _smoothWithoutNormals = true;
  if (diceRefined) {
    _subdivide = false;  // linear dicing of the refined mesh
    rebuildSubdivision(scene);
  }
  else {
    rebuildTriangles(scene);
  }
  _smoothWithoutNormals = smooth;
  _subdivide = subdivide;
  std::swap(_normalsInterpolation, normalsInterpolation);
  std::swap(_topology, topology);
  std::swap(_points, points);
  std::swap(_pointSamples, samples);
  std::swap(_normals, normals);
  std::swap(_colors, colors);
  std::swap(_colorSteps, colorSteps);
  std::swap(_colorsInterpolation, colorsInterpolation);
  std::swap(_uvs, uvs);
  std::swap(_primvars, primvars);
  std::swap(_slotOverride, refinedSlots);
  return true;
}

/// Cycles' "Generated" texture coordinates (Blender's texture space): the position inside the bounding box, 0..1 on each
/// axis (0.5 on a flat one). The default of the texture nodes' Vector input, native Cycles nodes included.
static void addGeneratedCoordinates(ccl::AttributeSet &attributes, ccl::array<ccl::float3> const &verts)
{
  if (verts.size() == 0) {
    return;
  }
  ccl::float3 lo = verts[0], hi = verts[0];
  for (size_t i = 1; i < verts.size(); i++) {
    lo = ccl::min(lo, verts[i]);
    hi = ccl::max(hi, verts[i]);
  }
  const ccl::float3 center = (lo + hi) * 0.5f, size = hi - lo;
  ccl::Attribute *attribute = attributes.add(ccl::ATTR_STD_GENERATED);
  attribute->flags |= ccl::ATTR_SUBDIVIDED;  // interpolated over the patches of a subdivision surface (ignored otherwise)
  ccl::float3 *data = attribute->data_float3();
  for (size_t i = 0; i < verts.size(); i++) {
    const ccl::float3 d = verts[i] - center;
    data[i] = ccl::make_float3(size.x > 1e-8f ? d.x / size.x + 0.5f : 0.5f,
                               size.y > 1e-8f ? d.y / size.y + 0.5f : 0.5f,
                               size.z > 1e-8f ? d.z / size.z + 0.5f : 0.5f);
  }
}

void HdHouCyclesMeshObject::rebuildTriangles(ccl::Scene *scene)
{
  HdMeshUtil util(&_topology, _id);
  VtVec3iArray triangles;
  VtIntArray primitiveParams;
  util.ComputeTriangleIndices(&triangles, &primitiveParams);

  const size_t numPoints = size_t(_topology.GetNumPoints());
  if (_points.size() < numPoints) {
    TF_WARN("%s: %zu points for a topology with %zu", _id.GetText(), _points.size(), numPoints);
    return;
  }

  const bool vertexNormals = !_normals.empty() && _normalsInterpolation == HdInterpolationVertex &&
                             _normals.size() >= numPoints;
  VtValue expandedNormals;
  if (!_normals.empty() && _normalsInterpolation == HdInterpolationFaceVarying) {
    util.ComputeTriangulatedFaceVaryingPrimvar(
        _normals.cdata(), int(_normals.size()), HdTypeFloatVec3, &expandedNormals);
  }
  VtVec3fArray cornerNormals;  // per triangle corner; empty when the vertex normals can stay welded
  if (expandedNormals.IsHolding<VtVec3fArray>()) {
    cornerNormals = expandedNormals.UncheckedGet<VtVec3fArray>();
  }
  else if (!_normals.empty() && _normalsInterpolation == HdInterpolationFaceVarying && _normals.size() == triangles.size() * 3) {
    cornerNormals = _normals;  // Houdini 22: a mesh of triangles only comes back unexpanded, already per corner
  }
  else if (vertexNormals && !_ribbon) {
    cornerNormals.resize(triangles.size() * 3);
    for (size_t i = 0; i < triangles.size(); i++) {
      for (int c = 0; c < 3; c++) {
        cornerNormals[3 * i + c] = _normals[triangles[i][c]];
      }
    }
  }
  // The limits depend on the face, so a vertex normal that gets limited in any face needs its corners unwelded
  const bool leftHanded = _topology.GetOrientation() == PxOsdOpenSubdivTokens->leftHanded;
  std::vector<GfVec3f> faceNormals(cornerNormals.size() / 3);
  size_t reversed = 0, agreeing = 0;
  for (size_t i = 0; i < faceNormals.size(); i++) {
    GfVec3f &ng = faceNormals[i];
    ng = GfCross(_points[triangles[i][1]] - _points[triangles[i][0]], _points[triangles[i][2]] - _points[triangles[i][0]]);
    if (ng.Normalize() < 1e-12f) {
      ng = GfVec3f(0.f);
      continue;
    }
    if (leftHanded) {
      ng = -ng;  // Hydra reverses left handed triangles; Karma takes the normal of the winding as authored, as if right handed
    }
    for (int c = 0; c < 3; c++) {
      const float d = GfDot(cornerNormals[3 * i + c], ng);
      reversed += d < 0.f;
      agreeing += d > 0.f;
    }
  }
  // Seen from outside, an inside-out mesh shows the back of its faces: Cycles turns the normal round there, so it gets the
  // authored normal reversed and limited against the winding, which Cycles then shades as Karma does
  const bool flip = !_ribbon && insideOut(_points, triangles, reversed, agreeing);
  bool limited = flip;
  for (size_t i = 0; i < faceNormals.size(); i++) {
    GfVec3f const &ng = faceNormals[i];
    if (ng == GfVec3f(0.f)) {
      continue;
    }
    for (int c = 0; c < 3; c++) {
      GfVec3f &n = cornerNormals[3 * i + c];
      if (flip) {
        n = -n;
      }
      const GfVec3f result = limitShadingNormal(n, ng);
      limited |= leftHanded || (result - n.GetNormalized()).GetLengthSq() > 1e-8f;
      // the reversed triangles of a left handed mesh see the normals the other way round
      n = leftHanded ? -result : result;
    }
  }
  // Cycles only has vertex normals, so face-varying (or limited) ones need every triangle corner unwelded
  const bool unweld = !cornerNormals.empty() && (!vertexNormals || limited);
  const bool smooth = vertexNormals || unweld || _smoothWithoutNormals;

  // displayColor values per triangle corner (the only layout that covers every interpolation), and at every step over the
  // shutter when they change (a constant colour too: it is then a per-corner attribute)
  auto toCornerColors = [&](VtVec3fArray const &colors) {
    std::vector<GfVec3f> cornerColors;
    const size_t numValues = colors.size();
    cornerColors.reserve(triangles.size() * 3);
    if (_colorsInterpolation == HdInterpolationConstant) {
      cornerColors.assign(triangles.size() * 3, numValues ? colors[0] : GfVec3f(0.f));
    }
    else if (_colorsInterpolation == HdInterpolationVertex && numValues >= numPoints) {
      for (GfVec3i const &t : triangles) {
        for (int c = 0; c < 3; c++) {
          cornerColors.push_back(colors[t[c]]);
        }
      }
    }
    else if (_colorsInterpolation == HdInterpolationUniform) {
      for (int param : primitiveParams) {
        const int face = HdMeshUtil::DecodeFaceIndexFromCoarseFaceParam(param);
        for (int c = 0; c < 3; c++) {
          cornerColors.push_back(size_t(face) < numValues ? colors[face] : GfVec3f(0.f));
        }
      }
    }
    else if (_colorsInterpolation == HdInterpolationFaceVarying) {
      VtValue expanded;
      util.ComputeTriangulatedFaceVaryingPrimvar(
          colors.cdata(), int(numValues), HdTypeFloatVec3, &expanded);
      if (expanded.IsHolding<VtVec3fArray>()) {
        VtVec3fArray const &a = expanded.UncheckedGet<VtVec3fArray>();
        cornerColors.assign(a.begin(), a.end());
      }
      else if (numValues == triangles.size() * 3) {  // Houdini 22: triangles only, already per corner
        cornerColors.assign(colors.begin(), colors.end());
      }
    }
    return cornerColors;
  };
  std::vector<std::vector<GfVec3f>> cornerColorSteps;
  for (VtVec3fArray const &colors : _colorSteps) {
    cornerColorSteps.push_back(toCornerColors(colors));
  }
  // A ribbon's vertex colours stay per vertex (it is welded: see setRibbon)
  const bool vertexColors = _ribbon && !unweld && cornerColorSteps.empty() && _colorsInterpolation == HdInterpolationVertex &&
                            _colors.size() >= numPoints;
  std::vector<GfVec3f> cornerColors;
  if (!cornerColorSteps.empty()) {
    cornerColors = cornerColorSteps[cornerColorSteps.size() / 2];
  }
  else if (!_colors.empty() && _colorsInterpolation != HdInterpolationConstant && !vertexColors) {
    cornerColors = toCornerColors(_colors);
  }

  const std::vector<int> slots = faceSlots();
  auto triangleSlot = [&](size_t t) {
    const int face = HdMeshUtil::DecodeFaceIndexFromCoarseFaceParam(primitiveParams[t]);
    return size_t(face) < slots.size() ? slots[size_t(face)] : 0;
  };

  // Cycles only has vertex normals: a point gets one vertex per distinct normal of its corners. Corners that share a normal
  // share the vertex (a face-varying normal is mostly smooth and splits only along hard edges), so the mesh keeps about as many
  // vertices as points instead of three per triangle
  std::vector<int> cornerVertex;  // the vertex of each triangle corner (unwelded)
  std::vector<int> vertexPoint;   // the point of each vertex (unwelded)
  VtVec3fArray weldedNormals;
  if (unweld) {
    cornerVertex.resize(triangles.size() * 3);
    std::vector<int> first(numPoints, -1), next;  // the vertices made of each point, as a list
    vertexPoint.reserve(numPoints);
    weldedNormals.reserve(numPoints);
    next.reserve(numPoints);
    for (size_t k = 0; k < cornerVertex.size(); k++) {
      const int p = triangles[k / 3][int(k % 3)];
      GfVec3f const &n = cornerNormals[k];
      int v = first[size_t(p)];
      while (v >= 0 && weldedNormals[size_t(v)] != n) {
        v = next[size_t(v)];
      }
      if (v < 0) {
        v = int(vertexPoint.size());
        vertexPoint.push_back(p);
        weldedNormals.push_back(n);
        next.push_back(first[size_t(p)]);
        first[size_t(p)] = v;
      }
      cornerVertex[k] = v;
    }
  }
  const size_t numVerts = unweld ? vertexPoint.size() : numPoints;
  _mesh->reserve_mesh(int(numVerts), int(triangles.size()));

  ccl::array<ccl::float3> verts;
  verts.reserve(numVerts);
  if (unweld) {
    for (int p : vertexPoint) {
      verts.push_back_reserved(ccl::make_float3(_points[p][0], _points[p][1], _points[p][2]));
    }
    for (size_t i = 0; i < triangles.size(); i++) {
      _mesh->add_triangle(cornerVertex[3 * i], cornerVertex[3 * i + 1], cornerVertex[3 * i + 2], triangleSlot(i), true);
    }
  }
  else {
    for (size_t i = 0; i < numPoints; i++) {
      verts.push_back_reserved(ccl::make_float3(_points[i][0], _points[i][1], _points[i][2]));
    }
    for (GfVec3i const &t : triangles) {
      _mesh->add_triangle(t[0], t[1], t[2], triangleSlot(size_t(&t - triangles.data())), smooth);
    }
  }
  _mesh->set_verts(verts);
  if (generatedUsed()) {  // only for a shader that reads them (set_verts took the array)
    addGeneratedCoordinates(_mesh->attributes, _mesh->get_verts());
  }

  // Deformation blur: every step but the middle one (the vertices above) is a motion attribute
  const bool deform = _pointSamples.moving() && _pointSamples.values.size() % 2 == 1;
  _mesh->set_motion_steps(deform ? uint(_pointSamples.values.size()) : 0);
  _mesh->set_use_motion_blur(deform);
  if (deform) {
    ccl::Attribute *attr = _mesh->attributes.add(ccl::ATTR_STD_MOTION_VERTEX_POSITION);
    ccl::float3 *data = attr->data_float3();
    for (size_t s = 0; s < _pointSamples.values.size(); s++) {
      if (s == _pointSamples.values.size() / 2) {
        continue;
      }
      VtVec3fArray const &p = _pointSamples.values[s];
      if (unweld) {
        for (int i : vertexPoint) {
          *data++ = ccl::make_float3(p[i][0], p[i][1], p[i][2]);
        }
      }
      else {
        for (size_t i = 0; i < numPoints; i++) {
          *data++ = ccl::make_float3(p[i][0], p[i][1], p[i][2]);
        }
      }
    }
  }

  for (UVMap const &uv : _uvs) {
    const size_t m = size_t(&uv - _uvs.data());
    if (!uvUsed(m) && !tangentsUsed(m)) {
      continue;
    }
    auto toCorners = [&](VtVec2fArray const &values) {
      std::vector<GfVec2f> corner;
      corner.reserve(triangles.size() * 3);
      if (uv.interpolation == HdInterpolationVertex && values.size() >= numPoints) {
        for (GfVec3i const &t : triangles) {
          for (int c = 0; c < 3; c++) {
            corner.push_back(values[t[c]]);
          }
        }
      }
      else if (uv.interpolation == HdInterpolationFaceVarying) {
        VtValue expanded;
        util.ComputeTriangulatedFaceVaryingPrimvar(
            values.cdata(), int(values.size()), HdTypeFloatVec2, &expanded);
        if (expanded.IsHolding<VtVec2fArray>()) {
          corner.assign(expanded.UncheckedGet<VtVec2fArray>().begin(),
                        expanded.UncheckedGet<VtVec2fArray>().end());
        }
        else if (values.size() == triangles.size() * 3) {  // Houdini 22: a mesh of triangles only comes back unexpanded, already per corner
          corner.assign(values.begin(), values.end());
        }
      }
      return corner;
    };
    const std::vector<GfVec2f> corner = toCorners(uv.values);
    if (corner.size() != triangles.size() * 3) {
      continue;
    }
    if (uvUsed(m)) {
      ccl::Attribute *attr = _mesh->attributes.add(ccl::ATTR_STD_UV, ccl::ustring(uv.name.GetString()));
      // a uv map that changes over the shutter: its corners at every step, one step after the other (core patch 0034)
      std::vector<GfVec2f> steps;
      for (VtVec2fArray const &values : uv.steps) {
        const std::vector<GfVec2f> stepCorners = toCorners(values);
        if (stepCorners.size() != corner.size()) {
          steps.clear();
          break;
        }
        steps.insert(steps.end(), stepCorners.begin(), stepCorners.end());
      }
      if (!steps.empty()) {
        attr->motion_steps = int(uv.steps.size());
        attr->resize(_mesh, ccl::ATTR_PRIM_GEOMETRY, false);
      }
      std::vector<GfVec2f> const &written = steps.empty() ? corner : steps;
      ccl::float2 *data = attr->data_float2();
      for (size_t i = 0; i < written.size(); i++) {
        data[i] = ccl::make_float2(written[i][0], written[i][1]);
      }
    }
    if (uv.generated || !tangentsUsed(m)) {
      continue;
    }
    std::vector<Vec3> positions, normals;
    std::vector<int> points, tris;
    for (GfVec3i const &t : triangles) {
      for (int c = 0; c < 3; c++) {
        GfVec3f const &p = _points[t[c]];
        tris.push_back(int(positions.size()));
        positions.push_back(ccl::make_float3(p[0], p[1], p[2]));
        points.push_back(t[c]);
        if (unweld || vertexNormals) {
          GfVec3f const &nrm = unweld ? cornerNormals[positions.size() - 1] :
                                        _normals[t[c]];
          normals.push_back(ccl::make_float3(nrm[0], nrm[1], nrm[2]));
        }
      }
    }
    addTangents(_mesh->attributes, false, uv.name.GetString(), positions, corner, normals, points, tris, smooth);
  }

  std::vector<int> faceParams;  // coarse face of each triangle
  for (GenericPrimvar const &primvar : _primvars) {
    if (!primvarUsed(size_t(&primvar - _primvars.data()))) {
      continue;
    }
    // a primvar that changes over the shutter: its values at every step, one step after the other (core patch 0034)
    const int motionSteps = int(primvar.steps.size());
    if (primvar.interpolation == HdInterpolationConstant) {
      GenericAttribute const attr = addGenericAttribute(_mesh->attributes, primvar, ccl::ATTR_ELEMENT_MESH, false, motionSteps);
      attr.set(0, primvar.values[0]);
      for (int s = 0; s < motionSteps; s++) {
        attr.set(size_t(s), primvar.steps[s][0]);
      }
      continue;
    }
    if (_ribbon && !unweld && motionSteps <= 1 && primvar.interpolation == HdInterpolationVertex &&
        primvar.values.size() >= numPoints)
    {
      GenericAttribute const attr = addGenericAttribute(_mesh->attributes, primvar, ccl::ATTR_ELEMENT_VERTEX, false, 0);
      for (size_t i = 0; i < numPoints; i++) {
        attr.set(i, primvar.values[i]);
      }
      continue;
    }
    auto toCorners = [&](VtVec4fArray const &values) {
      std::vector<GfVec4f> corner;
      corner.reserve(triangles.size() * 3);
      if (primvar.interpolation == HdInterpolationUniform) {
        if (faceParams.empty()) {
          faceParams = primvarFaceParams(primitiveParams);  // once for every uniform primvar and motion step
        }
        for (int param : faceParams) {
          const size_t face = size_t(param);
          corner.insert(corner.end(), 3, face < values.size() ? values[face] : GfVec4f(0.f));
        }
      }
      else if (primvar.interpolation == HdInterpolationFaceVarying) {
        VtValue expanded;
        util.ComputeTriangulatedFaceVaryingPrimvar(
            values.cdata(), int(values.size()), HdTypeFloatVec4, &expanded);
        if (expanded.IsHolding<VtVec4fArray>()) {
          corner.assign(expanded.UncheckedGet<VtVec4fArray>().begin(),
                        expanded.UncheckedGet<VtVec4fArray>().end());
        }
        else if (values.size() == triangles.size() * 3) {  // Houdini 22: triangles only, already per corner
          corner.assign(values.begin(), values.end());
        }
      }
      else if (values.size() >= numPoints) {
        for (GfVec3i const &t : triangles) {
          for (int c = 0; c < 3; c++) {
            corner.push_back(values[t[c]]);
          }
        }
      }
      return corner;
    };
    const std::vector<GfVec4f> corner = toCorners(primvar.values);
    if (corner.size() == triangles.size() * 3) {
      GenericAttribute const attr = addGenericAttribute(
          _mesh->attributes, primvar, ccl::ATTR_ELEMENT_CORNER, false, motionSteps);
      if (motionSteps > 1) {
        for (int s = 0; s < motionSteps; s++) {
          const std::vector<GfVec4f> step = toCorners(primvar.steps[s]);
          for (size_t i = 0; i < corner.size(); i++) {
            attr.set(s * corner.size() + i, i < step.size() ? step[i] : corner[i]);
          }
        }
      }
      else {
        for (size_t i = 0; i < corner.size(); i++) {
          attr.set(i, corner[i]);
        }
      }
    }
  }

  ccl::Shader *base = scene->default_surface;
  if (vertexColors && _colorShader) {
    ccl::float4 *data = _mesh->attributes.add(ccl::ustring("displayColor"), ccl::TypeRGBA, ccl::ATTR_ELEMENT_VERTEX)->data_float4();
    for (size_t i = 0; i < numPoints; i++) {
      data[i] = ccl::make_float4(_colors[i][0], _colors[i][1], _colors[i][2], 1.f);
    }
    base = _colorShader;
  }
  else if (cornerColors.size() == triangles.size() * 3 && _colorShader) {
    ccl::Attribute *attr = _mesh->attributes.add(
        ccl::ustring("displayColor"), ccl::TypeRGBA, ccl::ATTR_ELEMENT_CORNER);
    const bool steps = cornerColorSteps.size() > 1 &&
                       std::all_of(cornerColorSteps.begin(), cornerColorSteps.end(),
                                   [&](std::vector<GfVec3f> const &c) { return c.size() == cornerColors.size(); });
    if (steps) {  // a colour that changes over the shutter: every step, one after the other (core patch 0034)
      attr->motion_steps = int(cornerColorSteps.size());
      attr->resize(_mesh, ccl::ATTR_PRIM_GEOMETRY, false);
    }
    ccl::float4 *data = attr->data_float4();
    for (size_t s = 0; s < (steps ? cornerColorSteps.size() : 1); s++) {
      std::vector<GfVec3f> const &colors = steps ? cornerColorSteps[s] : cornerColors;
      for (size_t i = 0; i < colors.size(); i++) {
        data[s * colors.size() + i] = ccl::make_float4(colors[i][0], colors[i][1], colors[i][2], 1.f);
      }
    }
    base = _colorShader;
  }
  if (_material) {
    base = _material;
  }
  _base = base;  // applied by finishCommit(), under the scene lock

  if (unweld || vertexNormals) {
    VtVec3fArray const &source = unweld ? weldedNormals : _normals;
    ccl::Attribute *attr = _mesh->attributes.add(ccl::ATTR_STD_VERTEX_NORMAL);
    ccl::float3 *data = attr->data_float3();
    for (size_t i = 0; i < numVerts; i++) {
      data[i] = ccl::make_float3(source[i][0], source[i][1], source[i][2]);
    }
  }
  // The normals of the other motion steps, when the caller knows them (ribbons, whose degenerate triangles would skew the ones
  // Cycles computes)
  if (deform && vertexNormals && !unweld && _motionNormals.size() == _pointSamples.values.size() &&
      std::all_of(_motionNormals.begin(), _motionNormals.end(), [&](VtVec3fArray const &n) { return n.size() == numVerts; }))
  {
    ccl::float3 *data = _mesh->attributes.add(ccl::ATTR_STD_MOTION_VERTEX_NORMAL)->data_float3();
    for (size_t s = 0; s < _motionNormals.size(); s++) {
      if (s == _motionNormals.size() / 2) {
        continue;
      }
      for (GfVec3f const &n : _motionNormals[s]) {
        *data++ = ccl::make_float3(n[0], n[1], n[2]);
      }
    }
  }
}

bool HdHouCyclesMeshObject::wantsAttribute(ccl::Scene *scene, std::string const &name, int std) const
{
  if (scene->params.shadingsystem == ccl::SHADINGSYSTEM_OSL || _emission.isLight) {
    return true;
  }
  // the UV pass reads the standard uv map in the kernel with no shader asking for it, and the passes are set after the prims
  // are synced: the uv maps are always kept (their tangents, and the other attributes, are what costs)
  if (std == ccl::ATTR_STD_UV) {
    return true;
  }
  const ccl::ustring attribute(name);
  auto reads = [&](ccl::Shader *shader) {  // (AttributeRequestSet::find is not const)
    return shader && (shader->attributes.find(attribute) ||
                      (std != ccl::ATTR_STD_NONE && shader->attributes.find(ccl::AttributeStandard(std))));
  };
  // the default surfaces too, whether the mesh uses them or not: their AOV outputs read the attributes of the AOVs
  if (reads(_material) || reads(_materialObj ? _materialObj->shader() : nullptr) || reads(_colorShader) ||
      reads(scene->default_surface))
  {
    return true;
  }
  return std::any_of(_subsets.begin(), _subsets.end(), [&](Subset const &subset) { return reads(subset.shader); });
}

std::vector<char> HdHouCyclesMeshObject::attributeMask(ccl::Scene *scene) const
{
  std::vector<char> mask;
  for (UVMap const &uv : _uvs) {
    mask.push_back(wantsAttribute(scene, uv.name.GetString(), ccl::ATTR_STD_UV));
    mask.push_back(!uv.generated && wantsAttribute(scene, uv.name.GetString() + ".tangent", ccl::ATTR_STD_UV_TANGENT));
  }
  for (GenericPrimvar const &primvar : _primvars) {
    mask.push_back(wantsAttribute(scene, primvar.name.GetString(), ccl::ATTR_STD_NONE));
  }
  mask.push_back(wantsAttribute(scene, std::string(), ccl::ATTR_STD_GENERATED));  // last: generatedUsed()
  return mask;
}

void HdHouCyclesMeshObject::commit(ccl::Scene *scene)
{
  if (beginCommit(scene)) {
    build(scene);
  }
  finishCommit(scene);
}

bool HdHouCyclesMeshObject::beginCommit(ccl::Scene *scene)
{
  // A material that starts or stops reading an attribute (a normal map or a primvar reader connected in a live edit) keeps its
  // shader: the mesh is built again for it
  std::vector<char> mask = attributeMask(scene);
  _dirty |= mask != _mask;
  _mask = std::move(mask);
  return _dirty;
}

namespace {
/// Moves what `from` holds into `to` (a mesh of the scene): the arrays are stolen, not copied, so a big mesh is not held twice.
/// The shaders are left to the caller.
void moveMesh(ccl::Mesh &from, ccl::Mesh *to)
{
  to->clear(true);
  for (const ccl::SocketType &socket : from.type->inputs) {
    if (socket.name == "used_shaders") {
      continue;
    }
    switch (socket.type) {
      case ccl::SocketType::BOOLEAN_ARRAY:
        to->set(socket, const_cast<ccl::array<bool> &>(from.get_bool_array(socket)));
        break;
      case ccl::SocketType::INT_ARRAY:
        to->set(socket, const_cast<ccl::array<int> &>(from.get_int_array(socket)));
        break;
      case ccl::SocketType::FLOAT_ARRAY:
        to->set(socket, const_cast<ccl::array<float> &>(from.get_float_array(socket)));
        break;
      case ccl::SocketType::COLOR_ARRAY:
      case ccl::SocketType::VECTOR_ARRAY:
      case ccl::SocketType::POINT_ARRAY:
      case ccl::SocketType::NORMAL_ARRAY:
        to->set(socket, const_cast<ccl::array<ccl::float3> &>(from.get_float3_array(socket)));
        break;
      default:
        to->set_value(socket, from, socket);
        break;
    }
  }
  to->set_num_subd_faces(from.get_num_subd_faces());  // not a socket (the subdivision attributes are sized by it)
  to->attributes.update(std::move(from.attributes));
  to->subd_attributes.update(std::move(from.subd_attributes));
}
}  // namespace

void HdHouCyclesMeshObject::build(ccl::Scene *scene)
{
  // The mesh is built aside and moved into the scene's by finishCommit(): Cycles' own mesh may be in use by the render thread
  // until then (Embree shares its arrays), and the prims of a stage build theirs in parallel
  _staging = std::make_unique<ccl::Mesh>();
  ccl::Mesh *const mesh = _mesh;
  _mesh = _staging.get();
  rebuild(scene);
  _mesh = mesh;
  _dirty = false;
}

void HdHouCyclesMeshObject::finishCommit(ccl::Scene *scene)
{
  if (_staging) {
    moveMesh(*_staging, _mesh);
    _staging.reset();
    applyShaders(scene, _base);
  }
  if (_mesh->is_modified()) {
    _mesh->tag_update(scene, true);
  }
  _objects.sync(scene);
}

PXR_NAMESPACE_CLOSE_SCOPE
