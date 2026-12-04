#include "delegate/field.h"
#include <cstdio>
#include "delegate/session.h"

#include "scene/image_vdb.h"
#include "scene/scene.h"
#include "util/log.h"

#include "hdk/houVolume.h"

#include <openvdb/openvdb.h>
#include <openvdb/tools/ChangeBackground.h>
#include <openvdb/tools/Composite.h>
#include <openvdb/tools/Dense.h>
#include <openvdb/tools/Interpolation.h>
#include <openvdb/tools/SignedFloodFill.h>

#include <dlfcn.h>

#include <tbb/blocked_range.h>
#include <tbb/parallel_reduce.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <functional>
#include <memory>

#include <pxr/base/tf/stringUtils.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/usd/sdf/assetPath.h>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// Cycles maps the dense texture of a grid onto the index-space box [min, min + dim], but voxel i of OpenVDB is centred on the
/// index i, so the volume would land half a voxel too far along every axis (a box of density 1 and voxel 0.1 is 0.05 off, which
/// shows with the coarse voxels of pyro caches). Moving the transform back by half a voxel puts the data where the grid has it.
void shiftHalfVoxel(openvdb::GridBase &grid)
{
  grid.transform().preTranslate(openvdb::Vec3d(-0.5, -0.5, -0.5));
}

/// VDBImageLoader that reads one grid of a .vdb file (Cycles itself only loads from Blender data).
class FileVolumeLoader : public ccl::VDBImageLoader {
 public:
  FileVolumeLoader(std::string const &filePath, std::string const &gridName, int index)
      : ccl::VDBImageLoader(gridName)
  {
    try {
      openvdb::io::File file(filePath);
      file.setCopyMaxBytes(0);
      if (file.open(false)) {
        // fieldIndex tells apart grids of the same name, which OpenVDB calls name[1], name[2]... (UsdVol schema, and Karma)
        openvdb::GridBase::Ptr read = file.readGrid(index > 0 ? TfStringPrintf("%s[%d]", gridName.c_str(), index) : gridName);
        shiftHalfVoxel(*read);
        grid = read;
      }
    }
    catch (std::exception const &e) {
      TF_WARN("Cannot load grid '%s' from %s: %s", gridName.c_str(), filePath.c_str(), e.what());
    }
  }
};

/// The HDK helper (hdHouCyclesGeo.so, next to the plugin): reads the volumes of Houdini geometry files.
struct GeoHelper {
  int (*read)(char const *, char const *, int, HouVolume *, HouVoxelSink, void *) = nullptr;
  void (*release)(HouVolume *) = nullptr;
  int (*readMesh)(char const *, int, HouMesh *) = nullptr;  // newer entry points: their absence only stops the meshes
  void (*releaseMesh)(HouMesh *) = nullptr;
  std::string problem;
};

GeoHelper const &geoHelper()
{
  static const GeoHelper helper = [] {
    GeoHelper h;
    Dl_info info;
    if (!dladdr(reinterpret_cast<void *>(&geoHelper), &info) || !info.dli_fname) {
      h.problem = "cannot locate the plugin";
      return h;
    }
    std::string dir = info.dli_fname;
    dir.resize(dir.rfind('/') == std::string::npos ? 0 : dir.rfind('/'));
    void *lib = dlopen((dir + "/hdHouCyclesGeo.so").c_str(), RTLD_NOW | RTLD_LOCAL);
    if (!lib) {
      h.problem = std::string("cannot load hdHouCyclesGeo.so: ") + (dlerror() ? dlerror() : "?");
      return h;
    }
    h.read = reinterpret_cast<decltype(h.read)>(dlsym(lib, "hou_volume_read"));
    h.release = reinterpret_cast<decltype(h.release)>(dlsym(lib, "hou_volume_free"));
    h.readMesh = reinterpret_cast<decltype(h.readMesh)>(dlsym(lib, "hou_mesh_read"));
    h.releaseMesh = reinterpret_cast<decltype(h.releaseMesh)>(dlsym(lib, "hou_mesh_free"));
    if (!h.read || !h.release) {
      h.problem = "hdHouCyclesGeo.so lacks hou_volume_read";
    }
    return h;
  }();
  return helper;
}

/// An OpenVDB grid being filled with what the helper reads.
template<typename GridT> struct GridBuilder {
  typename GridT::Ptr grid = GridT::create();
  typename GridT::Accessor accessor = grid->getAccessor();

  void add(int const *min, int const *max, typename GridT::ValueType const &value)
  {
    if (min[0] == max[0] && min[1] == max[1] && min[2] == max[2]) {
      accessor.setValue(openvdb::Coord(min[0], min[1], min[2]), value);
    }
    else {
      grid->sparseFill(openvdb::CoordBBox(min[0], min[1], min[2], max[0], max[1], max[2]), value, true);
      accessor.clear();
    }
  }
};

struct GeoGrids {
  GridBuilder<openvdb::FloatGrid> scalar;
  GridBuilder<openvdb::Vec3SGrid> vector;
  HouVolume volume;

  void add(int const *min, int const *max, float const *value)
  {
    if (volume.components == 3) {
      vector.add(min, max, openvdb::Vec3f(value[0], value[1], value[2]));
    }
    else {
      scalar.add(min, max, value[0]);
    }
  }
  static void sink(void *user, int const *min, int const *max, float const *value)
  {
    static_cast<GeoGrids *>(user)->add(min, max, value);
  }
};

/// VDBImageLoader for a volume or OpenVDB primitive of Houdini geometry (HoudiniFieldAsset .bgeo / .bgeo.sc / .vdb, op: path):
/// a sparse FloatGrid or Vec3SGrid with the voxel-to-object transform of the primitive.
class GeoVolumeLoader : public ccl::VDBImageLoader {
 public:
  GeoVolumeLoader(std::string const &filePath, std::string const &gridName, int index)
      : ccl::VDBImageLoader(gridName)
  {
    GeoHelper const &helper = geoHelper();
    if (!helper.read || !helper.release) {
      TF_WARN("Cannot read %s: %s", filePath.c_str(), helper.problem.c_str());
      return;
    }
    GeoGrids grids;
    HouVolume &volume = grids.volume;
    if (!helper.read(filePath.c_str(), gridName.c_str(), index, &volume, &GeoGrids::sink, &grids)) {
      TF_WARN("Cannot read volume '%s' (number %d) of %s: %s", gridName.c_str(), index, filePath.c_str(), volume.error);
      return;
    }
    if (float const *data = volume.data) {
      const int nx = volume.res[0], ny = volume.res[1], nz = volume.res[2];
      for (int z = 0; z < nz; z++) {
        for (int y = 0; y < ny; y++) {
          for (int x = 0; x < nx; x++, data += volume.components) {
            if (data[0] != 0.f || (volume.components == 3 && (data[1] != 0.f || data[2] != 0.f))) {
              const int at[3] = {x, y, z};
              grids.add(at, at, data);
            }
          }
        }
      }
      helper.release(&volume);
    }
    openvdb::math::Mat4d m = openvdb::math::Mat4d::identity();
    for (int r = 0; r < 4; r++) {
      for (int c = 0; c < 4; c++) {
        m(r, c) = volume.xform[r * 4 + c];
      }
    }
    openvdb::GridBase::Ptr built;
    if (volume.components == 3) {
      openvdb::tools::changeBackground(grids.vector.grid->tree(),
                                       openvdb::Vec3f(volume.background[0], volume.background[1], volume.background[2]));
      built = grids.vector.grid;
    }
    else {
      auto &tree = grids.scalar.grid->tree();
      openvdb::tools::changeBackground(tree, volume.background[0]);
      if (volume.levelSet) {
        openvdb::tools::signedFloodFill(tree);  // the inside: only the narrow band came through the sink
      }
      built = grids.scalar.grid;
    }
    built->setName(gridName);
    built->setTransform(openvdb::math::Transform::createLinearTransform(m));
    built->setGridClass(volume.levelSet ? openvdb::GRID_LEVEL_SET : openvdb::GRID_FOG_VOLUME);
    shiftHalfVoxel(*built);
    grid = built;
  }
};

bool isVdbFile(std::string const &path)
{
  const std::string lower = TfStringToLower(path);
  return lower.size() >= 4 && lower.compare(lower.size() - 4, 4, ".vdb") == 0;
}

/// OpenVDBAsset reads a .vdb by grid name. HoudiniFieldAsset numbers the primitives (see houVolume.h), .vdb included, like any
/// other Houdini geometry, and the helper knows how; so do the op: paths, and an OpenVDBAsset pointing at a .bgeo.
std::unique_ptr<ccl::VDBImageLoader> makeLoader(std::string const &path, std::string const &grid, int index, bool houdiniAsset)
{
  if (isVdbFile(path) && !houdiniAsset) {
    return std::make_unique<FileVolumeLoader>(path, grid, index);
  }
  return std::make_unique<GeoVolumeLoader>(path, grid, index);
}

}  // namespace

bool readHoudiniMesh(std::string const &path, bool isoSurface, HoudiniMesh &mesh, std::string &error)
{
  GeoHelper const &helper = geoHelper();
  if (!helper.readMesh || !helper.releaseMesh) {
    error = helper.problem.empty() ? "hdHouCyclesGeo.so lacks hou_mesh_read" : helper.problem;
    return false;
  }
  HouMesh read;
  if (!helper.readMesh(path.c_str(), isoSurface ? 1 : 0, &read)) {
    error = read.error;
    return false;
  }
  mesh.points.assign(reinterpret_cast<GfVec3f const *>(read.points),
                     reinterpret_cast<GfVec3f const *>(read.points) + read.numPoints);
  mesh.counts.assign(read.counts, read.counts + read.numFaces);
  mesh.indices.assign(read.indices, read.indices + read.numCorners);
  mesh.normals.assign(reinterpret_cast<GfVec3f const *>(read.normals),
                      reinterpret_cast<GfVec3f const *>(read.normals) + read.numCorners);
  helper.releaseMesh(&read);
  return true;
}

void HdHouCyclesField::Sync(HdSceneDelegate *delegate, HdRenderParam *renderParam, HdDirtyBits *dirtyBits)
{
  if (*dirtyBits & DirtyParams) {
    const SdfPath &id = GetId();
    const VtValue path = delegate->Get(id, HdFieldTokens->filePath);
    const VtValue name = delegate->Get(id, HdFieldTokens->fieldName);
    if (path.IsHolding<SdfAssetPath>() && name.IsHolding<TfToken>()) {
      SdfAssetPath const &asset = path.UncheckedGet<SdfAssetPath>();
      _filePath = asset.GetResolvedPath().empty() ? asset.GetAssetPath() : asset.GetResolvedPath();
      _gridName = name.UncheckedGet<TfToken>().GetString();

      const VtValue indexValue = delegate->Get(id, TfToken("fieldIndex"));
      _fieldIndex = indexValue.IsHolding<int>() ? indexValue.UncheckedGet<int>() : 0;
      auto loader = makeLoader(_filePath, _gridName, _fieldIndex, _houdiniAsset);
      auto grid = loader->get_grid();
      _grid = grid;
      _levelSet = grid && grid->getGridClass() == openvdb::GRID_LEVEL_SET;
      _voxelSize = grid ? grid->voxelSize()[0] : 0.0;
      _closest = ccl::ImageHandle();

      // The volumes hold this field's image, so a new file (a time-sampled path, frame after frame) must reach them
      if (_synced) {
        static_cast<HdHouCyclesSession *>(renderParam)->noteFieldChanged(id);
      }
      _synced = true;

      const SceneLock lock(renderParam);
      _handle = ccl::ImageHandle();
      if (grid) {  // a field that did not load has no image: Cycles' volume mesh crashes on an image without voxels
        ccl::ImageParams params;
        params.frame = 0.0f;
        _handle = lock.scene->image_manager->add_image(std::move(loader), params, false);
      }
    }
    else {
      TF_WARN("Field %s has no file path or field name", id.GetText());
    }
  }
  *dirtyBits = Clean;
}

ccl::ImageHandle HdHouCyclesField::vectorHandle(HdHouCyclesField const &x,
                                                HdHouCyclesField const &y,
                                                HdHouCyclesField const &z,
                                                std::string const &name,
                                                ccl::Scene *scene)
{
  using Scalar = openvdb::FloatGrid;
  const openvdb::GridBase::ConstPtr parts[3] = {x._grid, y._grid, z._grid};
  Scalar::ConstPtr scalars[3];
  for (int c = 0; c < 3; c++) {
    scalars[c] = parts[c] ? openvdb::gridConstPtrCast<Scalar>(parts[c]) : nullptr;
    if (!scalars[c]) {
      return ccl::ImageHandle();
    }
  }
  auto vector = openvdb::Vec3SGrid::create(openvdb::Vec3f(0.f));
  vector->setName(name);
  vector->setTransform(scalars[0]->transform().copy());  // the half voxel shift is already in it
  auto accessor = vector->getAccessor();
  for (int c = 0; c < 3; c++) {
    for (auto it = scalars[c]->cbeginValueOn(); it; ++it) {
      openvdb::CoordBBox box;
      it.getBoundingBox(box);  // a voxel, or a tile of a .vdb file
      for (auto coord = box.begin(); coord != box.end(); ++coord) {
        openvdb::Vec3f value = accessor.getValue(*coord);
        value[c] = it.getValue();
        accessor.setValue(*coord, value);
      }
    }
  }
  ccl::ImageParams params;
  params.frame = 0.0f;
  return scene->image_manager->add_image(std::make_unique<ccl::VDBImageLoader>(vector, name), params, false);
}

ccl::ImageHandle HdHouCyclesField::sweptHandle(std::vector<HdHouCyclesField const *> const &velocity,
                                               float open,
                                               float close,
                                               bool closest,
                                               ccl::Scene *scene) const
{
  using Scalar = openvdb::FloatGrid;
  using Sampler = openvdb::tools::BoxSampler;
  Scalar::ConstPtr source = _grid ? openvdb::gridConstPtrCast<Scalar>(_grid) : nullptr;
  if (!source || (velocity.size() != 1 && velocity.size() != 3)) {
    return ccl::ImageHandle();
  }
  // The velocity at a point of the world: a vector grid, or Houdini's three scalar ones. Each thread of the sweep makes its own
  // (an accessor remembers the nodes of its last lookup, and neighbouring voxels share them: it is not shared between threads)
  using VelocityAt = std::function<openvdb::Vec3d(openvdb::Vec3d const &)>;
  std::function<VelocityAt()> makeVelocityAt;
  if (velocity.size() == 1) {
    auto grid = velocity[0]->_grid ? openvdb::gridConstPtrCast<openvdb::Vec3SGrid>(velocity[0]->_grid) : nullptr;
    if (!grid) {
      return ccl::ImageHandle();
    }
    struct Lookup {
      explicit Lookup(openvdb::Vec3SGrid::ConstPtr const &g) : grid(g), accessor(g->getConstAccessor()), sampler(accessor, g->transform()) {}
      openvdb::Vec3SGrid::ConstPtr grid;
      openvdb::Vec3SGrid::ConstAccessor accessor;
      openvdb::tools::GridSampler<openvdb::Vec3SGrid::ConstAccessor, Sampler> sampler;
    };
    makeVelocityAt = [grid]() -> VelocityAt {
      return [lookup = std::make_shared<Lookup>(grid)](openvdb::Vec3d const &p) {
        return openvdb::Vec3d(lookup->sampler.wsSample(p));
      };
    };
  }
  else {
    std::array<Scalar::ConstPtr, 3> parts;
    for (int c = 0; c < 3; c++) {
      parts[c] = velocity[c]->_grid ? openvdb::gridConstPtrCast<Scalar>(velocity[c]->_grid) : nullptr;
      if (!parts[c]) {
        return ccl::ImageHandle();
      }
    }
    struct Lookup {
      explicit Lookup(Scalar::ConstPtr const &g) : grid(g), accessor(g->getConstAccessor()), sampler(accessor, g->transform()) {}
      Scalar::ConstPtr grid;
      Scalar::ConstAccessor accessor;
      openvdb::tools::GridSampler<Scalar::ConstAccessor, Sampler> sampler;
    };
    makeVelocityAt = [parts]() -> VelocityAt {
      std::array<std::shared_ptr<Lookup>, 3> lookups;
      for (int c = 0; c < 3; c++) {
        lookups[c] = std::make_shared<Lookup>(parts[c]);
      }
      return [lookups](openvdb::Vec3d const &p) {
        openvdb::Vec3d v;
        for (int c = 0; c < 3; c++) {
          v[c] = lookups[c]->sampler.wsSample(p);
        }
        return v;
      };
    };
  }

  // Each voxel's value is written along its path in steps of at most half a voxel, each step weighted by the time it stands for;
  // a voxel of the swept grid keeps the mean of the values that pass it over the times they are there (measured on Karma 22: a
  // box swept as dense as the still one, a ramp of density between its densest side and its mean)
  openvdb::math::Transform const &xform = source->transform();
  auto sweep = [&](openvdb::Coord const &coord, float value, VelocityAt const &velocityAt, Scalar::Accessor &sums,
                   Scalar::Accessor &weights) {
    const openvdb::Vec3d p = xform.indexToWorld(coord);
    const openvdb::Vec3d v = velocityAt(p);
    openvdb::Vec3d a = xform.worldToIndex(p + v * double(open)), b = xform.worldToIndex(p + v * double(close));
    double span = std::max({std::abs(b[0] - a[0]), std::abs(b[1] - a[1]), std::abs(b[2] - a[2])});
    // A stray velocity (one bad voxel of a cache) would sweep for ever: no voxel travels further than this
    constexpr double kMaxSpan = 1024.0;  // voxels over the shutter
    if (!(span <= kMaxSpan)) {
      const openvdb::Vec3d at = coord.asVec3d();
      const double k = std::isfinite(span) ? kMaxSpan / span : 0.0;
      a = at + (a - at) * k;
      b = at + (b - at) * k;
      span = k > 0.0 ? kMaxSpan : 0.0;
    }
    const int steps = std::max(1, int(std::ceil(2.0 * span)));
    const float w = 1.f / float(steps + 1);
    for (int k = 0; k <= steps; k++) {
      const openvdb::Vec3d q = a + (b - a) * (double(k) / steps);
      const openvdb::Coord at(int(std::lround(q[0])), int(std::lround(q[1])), int(std::lround(q[2])));
      sums.setValue(at, sums.getValue(at) + value * w);
      weights.setValue(at, weights.getValue(at) + w);
    }
  };
  // The voxels of the leaves on every thread, each into grids of its own, summed at the end (a pyro cache has tens of millions of
  // voxels that move several voxels each: one thread took minutes); then the tiles of a .vdb file, on one
  struct Partial {
    Scalar::Ptr sum, weight;
    void make()
    {
      if (!sum) {
        sum = Scalar::create(0.f);
        weight = Scalar::create(0.f);
      }
    }
  };
  std::vector<Scalar::TreeType::LeafNodeType const *> leaves;
  source->tree().getNodes(leaves);
  Partial total = tbb::parallel_reduce(
      tbb::blocked_range<size_t>(0, leaves.size(), 16),
      Partial(),
      [&](tbb::blocked_range<size_t> const &range, Partial part) {
        part.make();
        const VelocityAt velocityAt = makeVelocityAt();
        auto sums = part.sum->getAccessor(), weights = part.weight->getAccessor();
        for (size_t i = range.begin(); i != range.end(); ++i) {
          for (auto it = leaves[i]->cbeginValueOn(); it; ++it) {
            if (it.getValue() != 0.f) {
              sweep(it.getCoord(), it.getValue(), velocityAt, sums, weights);
            }
          }
        }
        return part;
      },
      [](Partial a, Partial b) {
        if (!a.sum) {
          return b;
        }
        if (b.sum) {
          openvdb::tools::compSum(*a.sum, *b.sum);
          openvdb::tools::compSum(*a.weight, *b.weight);
        }
        return a;
      });
  total.make();
  {
    const VelocityAt velocityAt = makeVelocityAt();
    auto sums = total.sum->getAccessor(), weights = total.weight->getAccessor();
    auto it = source->tree().cbeginValueOn();
    it.setMaxDepth(Scalar::TreeType::ValueOnCIter::LEAF_DEPTH - 1);  // tiles only: the leaves' voxels are done
    for (; it; ++it) {
      if (it.getValue() == 0.f) {
        continue;
      }
      openvdb::CoordBBox box;
      it.getBoundingBox(box);
      for (auto coord = box.begin(); coord != box.end(); ++coord) {
        sweep(*coord, it.getValue(), velocityAt, sums, weights);
      }
    }
  }
  auto &sum = total.sum;
  auto weights = total.weight->getAccessor();
  auto swept = Scalar::create(0.f);
  swept->setName(source->getName());
  swept->setTransform(source->transform().copy());  // the half voxel shift is already in it
  swept->setGridClass(openvdb::GRID_FOG_VOLUME);
  auto out = swept->getAccessor();
  for (auto it = sum->cbeginValueOn(); it; ++it) {
    const float w = weights.getValue(it.getCoord());
    if (w > 0.f) {
      out.setValue(it.getCoord(), it.getValue() / w);
    }
  }
  ccl::ImageParams params;
  params.frame = 0.0f;
  if (closest) {
    params.interpolation = ccl::INTERPOLATION_CLOSEST;
  }
  return scene->image_manager->add_image(std::make_unique<ccl::VDBImageLoader>(swept, source->getName()), params, false);
}

ccl::ImageHandle const &HdHouCyclesField::closestHandle(ccl::Scene *scene)
{
  if (_closest.empty() && _grid) {
    ccl::ImageParams params;
    params.frame = 0.0f;
    params.interpolation = ccl::INTERPOLATION_CLOSEST;
    // the grid this field already holds: reading the file again would cost the read and a second copy in memory
    _closest = scene->image_manager->add_image(std::make_unique<ccl::VDBImageLoader>(_grid, _gridName), params, false);
  }
  return _closest;
}

PXR_NAMESPACE_CLOSE_SCOPE
