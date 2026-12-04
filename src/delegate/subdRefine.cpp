#include "delegate/subdRefine.h"

#include <pxr/imaging/pxOsd/meshTopology.h>
#include <pxr/imaging/pxOsd/tokens.h>

#include <opensubdiv/far/primvarRefiner.h>
#include <opensubdiv/far/topologyLevel.h>
#include <opensubdiv/far/topologyRefiner.h>

#include <algorithm>

PXR_NAMESPACE_OPEN_SCOPE

namespace {
/// Four floats the OpenSubdiv primvar refiner can blend; shorter vectors are padded with zeros.
struct Elem {
  float v[4] = {0.f, 0.f, 0.f, 0.f};
  void Clear(void * = nullptr) { v[0] = v[1] = v[2] = v[3] = 0.f; }
  void AddWithWeight(Elem const &src, float weight)
  {
    for (int i = 0; i < 4; i++) {
      v[i] += weight * src.v[i];
    }
  }
};

template<class Vec> Elem toElem(Vec const &value)
{
  Elem e;
  for (size_t i = 0; i < Vec::dimension; i++) {
    e.v[i] = value[i];
  }
  return e;
}

template<class Vec> Vec fromElem(Elem const &e)
{
  Vec value;
  for (size_t i = 0; i < Vec::dimension; i++) {
    value[i] = e.v[i];
  }
  return value;
}
}  // namespace

SubdRefiner::SubdRefiner(HdMeshTopology const &topology, PxOsdSubdivTags const &tags, int level)
    : _level(std::max(level, 1))
{
  VtIntArray const &counts = topology.GetFaceVertexCounts();
  VtIntArray const &indices = topology.GetFaceVertexIndices();

  // One face-varying channel in which every corner is its own value: the primvars the delegate
  // refines that way (UVs, colours) arrive expanded, one value per corner
  VtIntArray identity(indices.size());
  for (size_t i = 0; i < identity.size(); i++) {
    identity[i] = int(i);
  }
  const PxOsdMeshTopology osdTopology(PxOsdOpenSubdivTokens->catmullClark, topology.GetOrientation(), counts,
                                      indices, topology.GetHoleIndices(), tags);
  _refiner = PxOsdRefinerFactory::Create(osdTopology, {identity});
  if (!_refiner) {
    return;
  }
  OpenSubdiv::Far::TopologyRefiner::UniformOptions options(_level);
  options.fullTopologyInLastLevel = true;  // the limit masks need every vertex' faces and edges
  _refiner->RefineUniform(options);
  if (_refiner->GetNumLevels() <= _level) {
    _refiner.reset();
    return;
  }

  // Refined faces: the children of a face are consecutive. The first level has as many as the face
  // has corners, every later one four
  const OpenSubdiv::Far::TopologyLevel &last = _refiner->GetLevel(_level);
  const size_t numFaces = size_t(last.GetNumFaces());
  size_t perParent = 1;
  for (int l = 1; l < _level; l++) {
    perParent *= 4;
  }
  _parentFace.resize(numFaces);
  size_t child = 0;
  for (size_t f = 0; f < counts.size(); f++) {
    const size_t children = size_t(std::max(counts[f], 0)) * perParent;
    for (size_t c = 0; c < children && child < numFaces; c++) {
      _parentFace[child++] = int(f);
    }
  }
  if (child != numFaces) {
    _refiner.reset();  // not the layout assumed above
    return;
  }

  VtIntArray refinedCounts(numFaces, 4), refinedIndices(numFaces * 4), holes;
  std::vector<bool> isHole(counts.size(), false);
  for (int h : topology.GetHoleIndices()) {
    if (h >= 0 && size_t(h) < isHole.size()) {
      isHole[size_t(h)] = true;
    }
  }
  for (size_t f = 0; f < numFaces; f++) {
    OpenSubdiv::Far::ConstIndexArray verts = last.GetFaceVertices(int(f));
    if (verts.size() != 4) {
      _refiner.reset();
      return;
    }
    for (int c = 0; c < 4; c++) {
      refinedIndices[f * 4 + size_t(c)] = verts[c];
    }
    if (isHole[size_t(_parentFace[f])]) {
      holes.push_back(int(f));
    }
  }
  _refined = HdMeshTopology(PxOsdOpenSubdivTokens->none, topology.GetOrientation(), refinedCounts,
                            refinedIndices, holes);
}

SubdRefiner::~SubdRefiner() = default;

int SubdRefiner::automaticLevel(size_t faces, int maxLevel, size_t maxFaces)
{
  int level = 1;
  size_t count = std::max<size_t>(faces, 1) * 4;
  while (level < maxLevel && count * 4 <= maxFaces) {
    level++;
    count *= 4;
  }
  return level;
}

template<class Vec> VtArray<Vec> SubdRefiner::refine(VtArray<Vec> const &values, bool faceVarying) const
{
  if (!_refiner) {
    return {};
  }
  OpenSubdiv::Far::PrimvarRefiner primvars(*_refiner);
  std::vector<Elem> src(values.size());
  for (size_t i = 0; i < values.size(); i++) {
    src[i] = toElem(values[i]);
  }
  for (int l = 1; l <= _level; l++) {
    OpenSubdiv::Far::TopologyLevel const &level = _refiner->GetLevel(l);
    std::vector<Elem> dst(size_t(faceVarying ? level.GetNumFVarValues(0) : level.GetNumVertices()));
    Elem *to = dst.data();
    if (faceVarying) {
      primvars.InterpolateFaceVarying(l, src.data(), to, 0);
    }
    else {
      primvars.Interpolate(l, src.data(), to);
    }
    src.swap(dst);
  }
  if (!faceVarying) {
    VtArray<Vec> out(src.size());
    for (size_t i = 0; i < src.size(); i++) {
      out[i] = fromElem<Vec>(src[i]);
    }
    return out;
  }
  // One value per corner of the refined faces, in the order of the faces
  OpenSubdiv::Far::TopologyLevel const &last = _refiner->GetLevel(_level);
  VtArray<Vec> out(size_t(last.GetNumFaces()) * 4);
  for (int f = 0; f < last.GetNumFaces(); f++) {
    OpenSubdiv::Far::ConstIndexArray fv = last.GetFaceFVarValues(f, 0);
    for (int c = 0; c < 4; c++) {
      out[size_t(f) * 4 + size_t(c)] = fromElem<Vec>(src[size_t(fv[c])]);
    }
  }
  return out;
}

bool SubdRefiner::limit(VtVec3fArray const &values,
                        VtVec3fArray *positions,
                        VtVec3fArray *normals,
                        bool leftHanded,
                        bool *cornerNormals) const
{
  if (!_refiner) {
    return false;
  }
  OpenSubdiv::Far::PrimvarRefiner primvars(*_refiner);
  std::vector<Elem> src(values.size());
  for (size_t i = 0; i < values.size(); i++) {
    src[i] = toElem(values[i]);
  }
  for (int l = 1; l <= _level; l++) {
    std::vector<Elem> dst(size_t(_refiner->GetLevel(l).GetNumVertices()));
    Elem *to = dst.data();
    primvars.Interpolate(l, src.data(), to);
    src.swap(dst);
  }
  const size_t n = src.size();
  std::vector<Elem> pos(n), tan1(n), tan2(n);
  primvars.Limit(src, pos, tan1, tan2);
  positions->resize(n);
  for (size_t i = 0; i < n; i++) {
    (*positions)[i] = fromElem<GfVec3f>(pos[i]);
  }
  if (!normals) {
    return true;
  }

  // Face normals of the refined limit mesh, in the sense the winding gives (a left handed mesh turns them round)
  OpenSubdiv::Far::TopologyLevel const &last = _refiner->GetLevel(_level);
  const int numFaces = last.GetNumFaces();
  std::vector<GfVec3f> faceNormal(size_t(numFaces), GfVec3f(0.f));
  for (int f = 0; f < numFaces; f++) {
    OpenSubdiv::Far::ConstIndexArray v = last.GetFaceVertices(f);
    GfVec3f c = GfCross((*positions)[size_t(v[2])] - (*positions)[size_t(v[0])], (*positions)[size_t(v[3])] - (*positions)[size_t(v[1])]);
    c.Normalize();
    faceNormal[size_t(f)] = leftHanded ? -c : c;
  }
  // The limit normal, turned to the side of the faces around the vertex
  VtVec3fArray vertexNormals(n);
  for (size_t v = 0; v < n; v++) {
    GfVec3f normal = GfCross(fromElem<GfVec3f>(tan1[v]), fromElem<GfVec3f>(tan2[v]));
    GfVec3f around(0.f);
    for (int f : last.GetVertexFaces(int(v))) {
      around += faceNormal[size_t(f)];
    }
    if (normal.Normalize() < 1e-12f) {
      normal = GfVec3f(0.f);
    }
    else if (GfDot(normal, around) < 0.f) {
      normal = -normal;
    }
    if (GfDot(normal, normal) < 0.5f) {  // the mask gave no tangents (a corner): the faces' own
      normal = around.GetLength() > 1e-12f ? around.GetNormalized() : GfVec3f(0.f, 0.f, 1.f);
    }
    vertexNormals[v] = normal;
  }

  // A crease that is still sharp at the last level stays one on the limit surface: each side has its own normal
  std::vector<bool> sharpVertex(n, false);
  bool anySharp = false;
  for (int e = 0; e < last.GetNumEdges(); e++) {
    if (last.GetEdgeSharpness(e) > 0.f) {
      OpenSubdiv::Far::ConstIndexArray ev = last.GetEdgeVertices(e);
      sharpVertex[size_t(ev[0])] = sharpVertex[size_t(ev[1])] = true;
      anySharp = true;
    }
  }
  if (!anySharp) {
    *normals = std::move(vertexNormals);
    *cornerNormals = false;
    return true;
  }
  VtVec3fArray corner(size_t(numFaces) * 4);
  for (int f = 0; f < numFaces; f++) {
    OpenSubdiv::Far::ConstIndexArray fv = last.GetFaceVertices(f);
    for (int c = 0; c < 4; c++) {
      const int v = fv[c];
      if (!sharpVertex[size_t(v)]) {
        corner[size_t(f) * 4 + size_t(c)] = vertexNormals[size_t(v)];
        continue;
      }
      // The faces around the vertex that this face reaches without crossing a sharp edge: it is a quad mesh, the
      // faces around v are in order and each pair shares an edge through v
      std::vector<int> group{f};
      std::vector<int> pending{f};
      OpenSubdiv::Far::ConstIndexArray vFaces = last.GetVertexFaces(v);
      OpenSubdiv::Far::ConstIndexArray vEdges = last.GetVertexEdges(v);
      while (!pending.empty()) {
        const int g = pending.back();
        pending.pop_back();
        OpenSubdiv::Far::ConstIndexArray ge = last.GetFaceEdges(g);
        for (int edge : vEdges) {
          bool inG = false;
          for (int k = 0; k < ge.size(); k++) {
            inG |= ge[k] == edge;
          }
          if (!inG || last.GetEdgeSharpness(edge) > 0.f) {
            continue;
          }
          for (int other : last.GetEdgeFaces(edge)) {
            if (std::find(group.begin(), group.end(), other) == group.end()) {
              bool atV = false;
              for (int k = 0; k < vFaces.size(); k++) {
                atV |= vFaces[k] == other;
              }
              if (atV) {
                group.push_back(other);
                pending.push_back(other);
              }
            }
          }
        }
      }
      GfVec3f sum(0.f);
      for (int g : group) {
        sum += faceNormal[size_t(g)];
      }
      corner[size_t(f) * 4 + size_t(c)] = sum.GetLength() > 1e-12f ? sum.GetNormalized() : vertexNormals[size_t(v)];
    }
  }
  *normals = std::move(corner);
  *cornerNormals = true;
  return true;
}

VtVec3fArray SubdRefiner::vertex(VtVec3fArray const &v) const { return refine(v, false); }
VtVec2fArray SubdRefiner::vertex(VtVec2fArray const &v) const { return refine(v, false); }
VtVec4fArray SubdRefiner::vertex(VtVec4fArray const &v) const { return refine(v, false); }
VtVec3fArray SubdRefiner::faceVarying(VtVec3fArray const &v) const { return refine(v, true); }
VtVec2fArray SubdRefiner::faceVarying(VtVec2fArray const &v) const { return refine(v, true); }
VtVec4fArray SubdRefiner::faceVarying(VtVec4fArray const &v) const { return refine(v, true); }

PXR_NAMESPACE_CLOSE_SCOPE
