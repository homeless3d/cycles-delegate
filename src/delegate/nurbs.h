#pragma once

#include "delegate/meshObject.h"
#include "delegate/primvars.h"

#include <pxr/base/gf/vec2d.h>
#include <pxr/base/gf/vec3d.h>
#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/dataSource.h>
#include <pxr/imaging/hd/rprim.h>
#include <pxr/imaging/hd/types.h>

#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

/// NURBS evaluation shared by patches and curves (Piegl & Tiller, "The NURBS Book").
namespace nurbs {

/// Knot span of `u`: index i with knots[i] <= u < knots[i + 1], clamped to the valid range
/// [order - 1, count - 1] (`u` at the end of the domain belongs to the last span).
int findSpan(int count, int order, double u, std::vector<double> const &knots);

/// The `order` non-zero basis functions at `u` (spans from findSpan) and their first derivatives.
void basis(int span, int order, double u, std::vector<double> const &knots, double *n, double *dn);

/// Distinct knot values inside [lo, hi], including both ends.
std::vector<double> breakpoints(std::vector<double> const &knots, double lo, double hi);

/// Parameter samples over [lo, hi]: `perSpan` samples inside every knot span.
std::vector<double> samples(std::vector<double> const &knots, double lo, double hi, int perSpan);

/// Greville abscissae: the parameter each control point stands for (equal values kept once, ascending).
std::vector<double> greville(std::vector<double> const &knots, int order, int count);

/// `samples` with the values of `extra` that lie inside it added, ascending.
std::vector<double> mergeSamples(std::vector<double> const &samples, std::vector<double> const &extra);

/// Point and tangent of a (rational) curve at `u`. `weights` may be empty.
void evaluateCurve(std::vector<GfVec3d> const &points,
                   std::vector<double> const &weights,
                   int order,
                   std::vector<double> const &knots,
                   double u,
                   GfVec3d &p,
                   GfVec3d &dp);

/// Value of the primvar `name` of a prim's scene-index data source (empty if absent). UsdGeomNurbs*
/// have no legacy scene delegate path, so the delegate reads them from the data source.
VtValue primvarValue(HdContainerDataSourceHandle const &prim, TfToken const &name);
std::vector<double> toDoubles(VtValue const &value);

/// A numeric primvar of a NURBS prim read from its scene-index data source.
struct SourcePrimvar {
  TfToken name;
  HdInterpolation interpolation;
  int components;
  VtVec4fArray values;
};
/// The primvars shaders may read by name: everything numeric except what the prim itself uses.
std::vector<SourcePrimvar> readSourcePrimvars(HdContainerDataSourceHandle const &prim);

/// A NurbsCurves prim tessellated into one polyline per curve. Per-point widths and colours
/// (vertex interpolation) are evaluated with the same basis; other interpolations are copied per curve.
struct TessellatedCurves {
  VtIntArray counts;
  VtVec3fArray points;
  VtFloatArray widths;  // empty when the prim has none
  HdInterpolation widthsInterpolation = HdInterpolationConstant;
  VtVec3fArray colors;  // empty when the prim has none
  HdInterpolation colorsInterpolation = HdInterpolationConstant;
  std::vector<SourcePrimvar> primvars;  // vertex ones evaluated per sample, the others as authored
  std::vector<bool> smooth;  // per curve: order above 2 (order 2 keeps only its control points: a true polyline)
};
/// `controls` replaces the prim's `points` (a motion step of them) when given.
bool tessellateCurves(HdContainerDataSourceHandle const &prim, TessellatedCurves &out, VtVec3fArray const *controls = nullptr);

}  // namespace nurbs

/// UsdGeomNurbsPatch tessellated into a quad mesh with analytic normals.
class HdHouCyclesNurbsPatch final : public HdRprim {
 public:
  explicit HdHouCyclesNurbsPatch(SdfPath const &id) : HdRprim(id) {}

  HdDirtyBits GetInitialDirtyBitsMask() const override;
  void Sync(HdSceneDelegate *delegate,
            HdRenderParam *renderParam,
            HdDirtyBits *dirtyBits,
            TfToken const &reprToken) override;
  void Finalize(HdRenderParam *renderParam) override;
  TfTokenVector const &GetBuiltinPrimvarNames() const override;

 protected:
  HdDirtyBits _PropagateDirtyBits(HdDirtyBits bits) const override { return bits; }
  void _InitRepr(TfToken const &, HdDirtyBits *) override {}

 private:
  HdHouCyclesMeshObject _geometry;
};

PXR_NAMESPACE_CLOSE_SCOPE
