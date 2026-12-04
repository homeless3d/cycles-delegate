// SPDX-License-Identifier: Apache-2.0
#include "hdk/houVolume.h"

#include <GA/GA_Handle.h>
#include <GA/GA_Iterator.h>
#include <GEO/GEO_ConvertParms.h>
#include <GEO/GEO_Face.h>
#include <GEO/GEO_PrimTypeCompat.h>
#include <GEO/GEO_PrimVDB.h>
#include <GEO/GEO_PrimVolume.h>
#include <GU/GU_Detail.h>
#include <GU/GU_DetailHandle.h>
#include <GU/GU_PrimPacked.h>
#include <HUSD/XUSD_LockedGeoRegistry.h>
#include <UT/UT_VoxelArray.h>

#include <openvdb/openvdb.h>
#include <openvdb/tools/Interpolation.h>
#include <openvdb/tools/VolumeToMesh.h>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace {

void fail(HouVolume *out, std::string const &message)
{
  std::snprintf(out->error, sizeof(out->error), "%s", message.c_str());
}

/// Geometry of a SOP that lives in this Houdini session: Solaris names it op:<node>.sop.volumes:SDF_FORMAT_ARGS:<key>=<value>&...
/// and keeps the cook alive in its registry for as long as a stage refers to it.
GU_ConstDetailHandle sessionGeometry(std::string const &path)
{
  static const std::string marker = ":SDF_FORMAT_ARGS:";
  const size_t at = path.find(marker);
  PXR_NS::XUSD_LockedGeoArgs args;
  if (at != std::string::npos) {
    std::string rest = path.substr(at + marker.size());
    while (!rest.empty()) {
      const size_t amp = rest.find('&');
      const std::string pair = rest.substr(0, amp);
      const size_t eq = pair.find('=');
      if (eq != std::string::npos) {
        args[pair.substr(0, eq)] = pair.substr(eq + 1);
      }
      rest = amp == std::string::npos ? std::string() : rest.substr(amp + 1);
    }
  }
  return PXR_NS::XUSD_LockedGeoRegistry::getGeometry(path.substr(0, at), args);
}

bool isVolume(GEO_Primitive const *prim)
{
  return prim && (prim->getTypeId() == GEO_PRIMVOLUME || prim->getTypeId() == GEO_PRIMVDB);
}

GEO_Primitive const *choose(GU_Detail const &gdp, std::string const &name, int index)
{
  GA_ROHandleS names(&gdp, GA_ATTRIB_PRIMITIVE, "name");
  auto nameOf = [&](GEO_Primitive const *prim) -> std::string {
    if (names.isValid()) {
      UT_StringHolder value = names.get(prim->getMapOffset());
      return value.isstring() ? value.toStdString() : std::string();
    }
    return prim->getTypeId() == GEO_PRIMVDB ? std::string(static_cast<GEO_PrimVDB const *>(prim)->getGridName()) : std::string();
  };
  GEO_Primitive const *numbered = nullptr;
  if (index >= 0 && exint(index) < gdp.getNumPrimitives()) {
    numbered = gdp.getGEOPrimitive(gdp.primitiveOffset(GA_Index(index)));
  }
  if (!isVolume(numbered)) {
    numbered = nullptr;
  }
  if (numbered && (name.empty() || nameOf(numbered) == name)) {
    return numbered;
  }
  if (!name.empty()) {
    std::vector<GEO_Primitive const *> same;
    for (GA_Iterator it(gdp.getPrimitiveRange()); !it.atEnd(); ++it) {
      GEO_Primitive const *prim = gdp.getGEOPrimitive(*it);
      if (isVolume(prim) && nameOf(prim) == name) {
        same.push_back(prim);
      }
    }
    if (!same.empty()) {
      return same[index >= 0 && size_t(index) < same.size() ? index : 0];
    }
  }
  return numbered;
}

/// index -> position: the affine map through the centres of voxels (0,0,0), (1,0,0), (0,1,0), (0,0,1).
void setXform(HouVolume *out, UT_Vector3D const &p0, UT_Vector3D const &px, UT_Vector3D const &py, UT_Vector3D const &pz)
{
  const UT_Vector3D axes[3] = {px - p0, py - p0, pz - p0};
  for (int r = 0; r < 3; r++) {
    for (int c = 0; c < 3; c++) {
      out->xform[r * 4 + c] = axes[r][c];
    }
    out->xform[r * 4 + 3] = 0.0;
  }
  for (int c = 0; c < 3; c++) {
    out->xform[12 + c] = p0[c];
  }
  out->xform[15] = 1.0;
}

bool allocate(HouVolume *out, int nx, int ny, int nz, int components)
{
  out->res[0] = nx;
  out->res[1] = ny;
  out->res[2] = nz;
  out->components = components;
  out->data = static_cast<float *>(std::malloc(size_t(nx) * size_t(ny) * size_t(nz) * size_t(components) * sizeof(float)));
  if (!out->data) {
    fail(out, "out of memory");
    return false;
  }
  return true;
}

/// Cycles' volume textures have an affine transform: a tapered volume or a frustum OpenVDB is sampled onto a regular box around
/// it, with the voxel count of the primitive. `value(position, result)` writes `components` floats.
template<typename Sample>
bool resample(HouVolume *out, GEO_Primitive const *prim, int nx, int ny, int nz, int components, Sample const &value)
{
  if (!allocate(out, nx, ny, nz, components)) {
    return false;
  }
  UT_BoundingBox box;
  prim->getBBox(&box);
  const UT_Vector3D lo(box.xmin(), box.ymin(), box.zmin());
  const UT_Vector3D step(box.xsize() / nx, box.ysize() / ny, box.zsize() / nz);
  const UT_Vector3D p0 = lo + step * 0.5;
  setXform(out, p0, p0 + UT_Vector3D(step.x(), 0, 0), p0 + UT_Vector3D(0, step.y(), 0), p0 + UT_Vector3D(0, 0, step.z()));
  float *data = out->data;
  for (int z = 0; z < nz; z++) {
    for (int y = 0; y < ny; y++) {
      for (int x = 0; x < nx; x++, data += components) {
        value(UT_Vector3(p0.x() + x * step.x(), p0.y() + y * step.y(), p0.z() + z * step.z()), data);
      }
    }
  }
  return true;
}

bool readVolume(HouVolume *out, GEO_PrimVolume const *volume)
{
  UT_VoxelArrayHandleF handle = volume->getVoxelHandle();
  UT_VoxelArrayReadHandleF read(handle);
  const UT_VoxelArrayF *array = read.get();
  const int nx = array->getXRes(), ny = array->getYRes(), nz = array->getZRes();
  if (volume->getTaperX() != 1.f || volume->getTaperY() != 1.f) {
    return resample(out, volume, nx, ny, nz, 1, [&](UT_Vector3 const &p, float *v) { *v = float(volume->getValue(p, read)); });
  }
  if (!allocate(out, nx, ny, nz, 1)) {
    return false;
  }
  array->flatten(out->data, nx, size_t(nx) * size_t(ny));
  UT_Vector3 p0, px, py, pz;
  volume->indexToPos(0, 0, 0, p0);
  volume->indexToPos(1, 0, 0, px);
  volume->indexToPos(0, 1, 0, py);
  volume->indexToPos(0, 0, 1, pz);
  setXform(out, p0, px, py, pz);
  return true;
}

template<typename V> void toFloats(V const &value, float *result)
{
  result[0] = float(value);
}
template<typename T> void toFloats(openvdb::math::Vec3<T> const &value, float *result)
{
  result[0] = float(value[0]);
  result[1] = float(value[1]);
  result[2] = float(value[2]);
}

/// The active voxels and tiles of a grid, without making it dense.
template<typename GridT> void visit(HouVolume *out, openvdb::GridBase const &base, HouVoxelSink sink, void *user)
{
  GridT const &grid = static_cast<GridT const &>(base);
  toFloats(grid.background(), out->background);
  float value[3] = {0.f, 0.f, 0.f};
  for (auto it = grid.cbeginValueOn(); it; ++it) {
    openvdb::CoordBBox box;
    it.getBoundingBox(box);
    toFloats(typename GridT::ValueType(it.getValue()), value);
    const int lo[3] = {box.min().x(), box.min().y(), box.min().z()}, hi[3] = {box.max().x(), box.max().y(), box.max().z()};
    sink(user, lo, hi, value);
  }
}

bool readVdb(HouVolume *out, GEO_PrimVDB const *vdb, HouVoxelSink sink, void *user)
{
  openvdb::GridBase const &grid = vdb->getConstGrid();
  const int components = vdb->getTupleSize() == 3 ? 3 : 1;
  out->components = components;
  out->levelSet = grid.getGridClass() == openvdb::GRID_LEVEL_SET;
  if (!grid.transform().isLinear()) {
    int nx, ny, nz;
    vdb->getRes(nx, ny, nz);
    if (components == 3) {
      return resample(out, vdb, nx, ny, nz, 3, [&](UT_Vector3 const &p, float *v) {
        const UT_Vector3D value = vdb->getValueV3(p);
        v[0] = float(value.x());
        v[1] = float(value.y());
        v[2] = float(value.z());
      });
    }
    return resample(out, vdb, nx, ny, nz, 1, [&](UT_Vector3 const &p, float *v) { *v = float(vdb->getValueF(p)); });
  }
  UT_Vector3D p0, px, py, pz;
  vdb->indexToPos(exint(0), exint(0), exint(0), p0);
  vdb->indexToPos(exint(1), exint(0), exint(0), px);
  vdb->indexToPos(exint(0), exint(1), exint(0), py);
  vdb->indexToPos(exint(0), exint(0), exint(1), pz);
  setXform(out, p0, px, py, pz);
  switch (vdb->getStorageType()) {
    case UT_VDB_FLOAT:
      visit<openvdb::FloatGrid>(out, grid, sink, user);
      return true;
    case UT_VDB_DOUBLE:
      visit<openvdb::DoubleGrid>(out, grid, sink, user);
      return true;
    case UT_VDB_INT32:
      visit<openvdb::Int32Grid>(out, grid, sink, user);
      return true;
    case UT_VDB_INT64:
      visit<openvdb::Int64Grid>(out, grid, sink, user);
      return true;
    case UT_VDB_BOOL:
      visit<openvdb::BoolGrid>(out, grid, sink, user);
      return true;
    case UT_VDB_VEC3F:
      visit<openvdb::Vec3SGrid>(out, grid, sink, user);
      return true;
    case UT_VDB_VEC3D:
      visit<openvdb::Vec3DGrid>(out, grid, sink, user);
      return true;
    case UT_VDB_VEC3I:
      visit<openvdb::Vec3IGrid>(out, grid, sink, user);
      return true;
    default:
      fail(out, "the OpenVDB primitive holds no voxel values (points?)");
      return false;
  }
}

/// The helper's file loading: op: paths of this session or files Houdini can read.
bool loadGeometry(std::string const &file, GU_ConstDetailHandle &geometry, std::string &error)
{
  if (file.compare(0, 3, "op:") == 0) {
    geometry = sessionGeometry(file);
    if (!geometry.isValid()) {
      error = "no cooked geometry in this session for that op: path";
      return false;
    }
    return true;
  }
  auto *loaded = new GU_Detail;
  GU_DetailHandle handle;
  handle.allocateAndSet(loaded);
  if (!loaded->load(file.c_str()).success()) {
    error = "cannot read the geometry file";
    return false;
  }
  geometry = handle;
  return true;
}

struct MeshBuilder {
  std::vector<float> points, normals;
  std::vector<int> counts, indices;
};

/// The iso-surface at 0 of a level set, as OpenVDB's volumeToMesh makes it (no adaptivity). Normals are the gradient of the
/// distance (smooth, as Karma's ray intersection of the level set shades it) and each face is wound to agree with them.
void addLevelSet(MeshBuilder &mesh, openvdb::FloatGrid const &grid)
{
  std::vector<openvdb::Vec3s> points;
  std::vector<openvdb::Vec3I> triangles;
  std::vector<openvdb::Vec4I> quads;
  openvdb::tools::volumeToMesh(grid, points, triangles, quads, 0.0, 0.0);
  const int base = int(mesh.points.size() / 3);
  openvdb::tools::GridSampler<openvdb::FloatGrid, openvdb::tools::BoxSampler> sample(grid);
  const double h = grid.voxelSize()[0] * 0.5;
  std::vector<openvdb::Vec3s> gradients(points.size());
  for (size_t i = 0; i < points.size(); i++) {
    const openvdb::Vec3d p = points[i];
    openvdb::Vec3s g(float(sample.wsSample(p + openvdb::Vec3d(h, 0, 0)) - sample.wsSample(p - openvdb::Vec3d(h, 0, 0))),
                     float(sample.wsSample(p + openvdb::Vec3d(0, h, 0)) - sample.wsSample(p - openvdb::Vec3d(0, h, 0))),
                     float(sample.wsSample(p + openvdb::Vec3d(0, 0, h)) - sample.wsSample(p - openvdb::Vec3d(0, 0, h))));
    const float length = g.length();
    gradients[i] = length > 0.f ? g / length : openvdb::Vec3s(0, 0, 1);
    mesh.points.insert(mesh.points.end(), {points[i][0], points[i][1], points[i][2]});
  }
  auto addFace = [&](unsigned const *corners, int n) {
    // wound counter-clockwise around the outward gradient
    const openvdb::Vec3s e1 = points[corners[1]] - points[corners[0]], e2 = points[corners[n - 1]] - points[corners[0]];
    openvdb::Vec3s average(0.f);
    for (int c = 0; c < n; c++) {
      average += gradients[corners[c]];
    }
    const bool flip = e1.cross(e2).dot(average) < 0.f;
    mesh.counts.push_back(n);
    for (int c = 0; c < n; c++) {
      const unsigned v = corners[flip ? n - 1 - c : c];
      mesh.indices.push_back(base + int(v));
      mesh.normals.insert(mesh.normals.end(), {gradients[v][0], gradients[v][1], gradients[v][2]});
    }
  };
  for (openvdb::Vec3I const &t : triangles) {
    const unsigned corners[3] = {t[0], t[1], t[2]};
    addFace(corners, 3);
  }
  for (openvdb::Vec4I const &q : quads) {
    const unsigned corners[4] = {q[0], q[1], q[2], q[3]};
    addFace(corners, 4);
  }
}

bool addVdb(MeshBuilder &mesh, GEO_PrimVDB const *vdb, std::string &error)
{
  openvdb::GridBase const &grid = vdb->getConstGrid();
  if (grid.getGridClass() != openvdb::GRID_LEVEL_SET || vdb->getStorageType() != UT_VDB_FLOAT) {
    error = "the OpenVDB primitive is not a float level set";
    return false;
  }
  addLevelSet(mesh, static_cast<openvdb::FloatGrid const &>(grid));
  return true;
}

/// Closed polygons, reversed to counter-clockwise (Houdini winds them clockwise), with their N or flat normals.
void addPolygons(MeshBuilder &mesh, GU_Detail const &gdp)
{
  const int base = int(mesh.points.size() / 3);
  for (GA_Iterator it(gdp.getPointRange()); !it.atEnd(); ++it) {
    const UT_Vector3 p = gdp.getPos3(*it);
    mesh.points.insert(mesh.points.end(), {p.x(), p.y(), p.z()});
  }
  GA_ROHandleV3 vertexN(&gdp, GA_ATTRIB_VERTEX, "N"), pointN(&gdp, GA_ATTRIB_POINT, "N");
  for (GA_Iterator it(gdp.getPrimitiveRange()); !it.atEnd(); ++it) {
    GEO_Primitive const *prim = gdp.getGEOPrimitive(*it);
    if (prim->getTypeId() != GA_PRIMPOLY || !static_cast<GEO_Face const *>(prim)->isClosed() || prim->getVertexCount() < 3) {
      continue;
    }
    const GA_Size n = prim->getVertexCount();
    UT_Vector3 flat(0.f, 0.f, 0.f);  // Newell's normal of the reversed (counter-clockwise) corners
    for (GA_Size c = 0; c < n; c++) {
      const UT_Vector3 a = prim->getPos3(n - 1 - c), b = prim->getPos3((2 * n - 2 - c) % n);
      flat += UT_Vector3((a.y() - b.y()) * (a.z() + b.z()), (a.z() - b.z()) * (a.x() + b.x()), (a.x() - b.x()) * (a.y() + b.y()));
    }
    flat.normalize();
    mesh.counts.push_back(int(n));
    for (GA_Size c = n - 1; c >= 0; c--) {
      mesh.indices.push_back(base + int(gdp.pointIndex(prim->getPointOffset(c))));
      UT_Vector3 normal = vertexN.isValid() ? vertexN.get(prim->getVertexOffset(c)) :
                          pointN.isValid()  ? pointN.get(prim->getPointOffset(c)) :
                                              flat;
      mesh.normals.insert(mesh.normals.end(), {normal.x(), normal.y(), normal.z()});
    }
  }
}

template<typename T> T *copyOut(std::vector<T> const &values)
{
  T *data = static_cast<T *>(std::malloc(std::max<size_t>(values.size(), 1) * sizeof(T)));
  if (data && !values.empty()) {
    std::memcpy(data, values.data(), values.size() * sizeof(T));
  }
  return data;
}

}  // namespace

extern "C" {

__attribute__((visibility("default"))) int hou_mesh_read(char const *path, int isoSurface, HouMesh *out)
{
  std::memset(out, 0, sizeof(*out));
  std::string error;
  GU_ConstDetailHandle geometry;
  if (!loadGeometry(path, geometry, error)) {
    std::snprintf(out->error, sizeof(out->error), "%s", error.c_str());
    return 0;
  }
  GU_DetailHandleAutoReadLock lock(geometry);
  GU_Detail gdp;
  gdp.copy(*lock.getGdp());
  MeshBuilder mesh;
  if (isoSurface) {
    for (GA_Iterator it(gdp.getPrimitiveRange()); !it.atEnd(); ++it) {
      GEO_Primitive const *prim = gdp.getGEOPrimitive(*it);
      if (prim->getTypeId() == GEO_PRIMVDB) {
        if (!addVdb(mesh, static_cast<GEO_PrimVDB const *>(prim), error)) {
          std::snprintf(out->error, sizeof(out->error), "%s", error.c_str());
          return 0;
        }
        break;
      }
    }
    if (mesh.counts.empty() && error.empty()) {
      std::snprintf(out->error, sizeof(out->error), "no OpenVDB primitive in the file");
      return 0;
    }
  }
  else {
    // packed primitives (nested ones too) become their polygons
    for (int depth = 0; depth < 8; depth++) {
      GA_PrimitiveGroup *packed = gdp.newInternalPrimitiveGroup();
      GU_Detail unpacked;
      for (GA_Iterator it(gdp.getPrimitiveRange()); !it.atEnd(); ++it) {
        GA_Primitive const *prim = gdp.getPrimitive(*it);
        if (GU_PrimPacked::isPackedPrimitive(*prim)) {
          static_cast<GU_PrimPacked const *>(prim)->unpack(unpacked);
          packed->add(prim);
        }
      }
      const bool any = !packed->isEmpty();
      if (any) {
        gdp.deletePrimitives(*packed, true);
        gdp.copy(unpacked, GEO_COPY_ADD);
      }
      gdp.destroyGroup(packed);
      if (!any) {
        break;
      }
    }
    // level sets become their iso-surface; other volumes are left out
    GA_PrimitiveGroup *volumes = gdp.newInternalPrimitiveGroup();
    for (GA_Iterator it(gdp.getPrimitiveRange()); !it.atEnd(); ++it) {
      GEO_Primitive const *prim = gdp.getGEOPrimitive(*it);
      if (prim->getTypeId() == GEO_PRIMVDB || prim->getTypeId() == GEO_PRIMVOLUME) {
        if (prim->getTypeId() == GEO_PRIMVDB) {
          std::string ignored;
          addVdb(mesh, static_cast<GEO_PrimVDB const *>(prim), ignored);
        }
        volumes->add(prim);
      }
    }
    gdp.deletePrimitives(*volumes, true);
    gdp.destroyGroup(volumes);
    GEO_ConvertParms parms;
    parms.setFromType(GEO_PrimTypeCompat::GEOPRIMPOLYSOUP | GEO_PrimTypeCompat::GEOPRIMMESH | GEO_PrimTypeCompat::GEOPRIMNURBSURF |
                      GEO_PrimTypeCompat::GEOPRIMBEZSURF | GEO_PrimTypeCompat::GEOPRIMSPHERE | GEO_PrimTypeCompat::GEOPRIMTUBE);
    parms.setToType(GEO_PrimTypeCompat::GEOPRIMPOLY);
    gdp.convert(parms);
    addPolygons(mesh, gdp);
  }
  out->numPoints = int(mesh.points.size() / 3);
  out->points = copyOut(mesh.points);
  out->numFaces = int(mesh.counts.size());
  out->counts = copyOut(mesh.counts);
  out->numCorners = int(mesh.indices.size());
  out->indices = copyOut(mesh.indices);
  out->normals = copyOut(mesh.normals);
  return 1;
}

__attribute__((visibility("default"))) void hou_mesh_free(HouMesh *mesh)
{
  std::free(mesh->points);
  std::free(mesh->counts);
  std::free(mesh->indices);
  std::free(mesh->normals);
  std::memset(mesh, 0, sizeof(*mesh));
}

__attribute__((visibility("default"))) int hou_volume_read(char const *path, char const *name, int index, HouVolume *out,
                                                           HouVoxelSink sink, void *user)
{
  std::memset(out, 0, sizeof(*out));
  out->components = 1;
  GU_ConstDetailHandle geometry;
  std::string error;
  if (!loadGeometry(path, geometry, error)) {
    fail(out, error);
    return 0;
  }
  GU_DetailHandleAutoReadLock lock(geometry);
  GU_Detail const *gdp = lock.getGdp();
  GEO_Primitive const *chosen = gdp ? choose(*gdp, name ? name : "", index) : nullptr;
  if (!chosen) {
    fail(out, "no volume primitive with that name or number");
    return 0;
  }
  if (chosen->getTypeId() == GEO_PRIMVDB) {
    return readVdb(out, static_cast<GEO_PrimVDB const *>(chosen), sink, user) ? 1 : 0;
  }
  return readVolume(out, static_cast<GEO_PrimVolume const *>(chosen)) ? 1 : 0;
}

__attribute__((visibility("default"))) void hou_volume_free(HouVolume *volume)
{
  std::free(volume->data);
  volume->data = nullptr;
}

}
