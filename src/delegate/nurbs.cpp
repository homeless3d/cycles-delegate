#include "delegate/nurbs.h"
#include "delegate/instancer.h"
#include "delegate/motion.h"
#include "delegate/primvars.h"
#include "delegate/session.h"

#include "scene/scene.h"

#include <pxr/imaging/hd/nurbsCurvesSchema.h>
#include <pxr/imaging/hd/nurbsPatchSchema.h>
#include <pxr/imaging/hd/nurbsPatchTrimCurveSchema.h>
#include <pxr/imaging/hd/primvarSchema.h>
#include <pxr/imaging/hd/primvarsSchema.h>
#include <pxr/imaging/hd/sceneIndex.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/imaging/pxOsd/tokens.h>
#include <pxr/usd/usdGeom/tokens.h>

#include <algorithm>
#include <iterator>
#include <cmath>

PXR_NAMESPACE_OPEN_SCOPE

namespace nurbs {

int findSpan(int count, int order, double u, std::vector<double> const &knots)
{
  const int degree = order - 1;
  if (u >= knots[count]) {
    return count - 1;
  }
  if (u <= knots[degree]) {
    return degree;
  }
  int lo = degree, hi = count;
  while (hi - lo > 1) {
    const int mid = (lo + hi) / 2;
    (u < knots[mid] ? hi : lo) = mid;
  }
  return lo;
}

void basis(int span, int order, double u, std::vector<double> const &knots, double *n, double *dn)
{
  // Basis functions of degree p-1 and p, then the derivative from the lower degree (A2.2 / A2.3)
  const int p = order - 1;
  double left[16], right[16], lower[16];
  auto functions = [&](int degree, double *out) {
    out[0] = 1.0;
    for (int j = 1; j <= degree; j++) {
      left[j] = u - knots[span + 1 - j];
      right[j] = knots[span + j] - u;
      double saved = 0.0;
      for (int r = 0; r < j; r++) {
        const double d = right[r + 1] + left[j - r];
        const double temp = d != 0.0 ? out[r] / d : 0.0;
        out[r] = saved + right[r + 1] * temp;
        saved = left[j - r] * temp;
      }
      out[j] = saved;
    }
  };
  functions(p, n);
  if (!dn) {
    return;
  }
  if (p == 0) {
    dn[0] = 0.0;
    return;
  }
  functions(p - 1, lower);  // lower[k] is the degree p-1 function of control point span - (p-1) + k
  for (int k = 0; k <= p; k++) {
    // d/du N_{i,p} = p * (N_{i,p-1} / (U_{i+p} - U_i) - N_{i+1,p-1} / (U_{i+p+1} - U_{i+1})), i = span - p + k
    const int i = span - p + k;
    double a = 0.0, b = 0.0;
    if (k >= 1) {
      const double d = knots[i + p] - knots[i];
      a = d != 0.0 ? lower[k - 1] / d : 0.0;
    }
    if (k <= p - 1) {
      const double d = knots[i + p + 1] - knots[i + 1];
      b = d != 0.0 ? lower[k] / d : 0.0;
    }
    dn[k] = p * (a - b);
  }
}

std::vector<double> breakpoints(std::vector<double> const &knots, double lo, double hi)
{
  std::vector<double> out = {lo};
  for (double k : knots) {
    if (k > lo + 1e-12 && k < hi - 1e-12 && k > out.back() + 1e-12) {
      out.push_back(k);
    }
  }
  out.push_back(hi);
  return out;
}

std::vector<double> samples(std::vector<double> const &knots, double lo, double hi, int perSpan)
{
  const std::vector<double> b = breakpoints(knots, lo, hi);
  std::vector<double> out;
  for (size_t s = 0; s + 1 < b.size(); s++) {
    for (int j = 0; j < perSpan; j++) {
      out.push_back(b[s] + (b[s + 1] - b[s]) * j / perSpan);
    }
  }
  out.push_back(hi);
  return out;
}

std::vector<double> greville(std::vector<double> const &knots, int order, int count)
{
  std::vector<double> out;
  for (int i = 0; i < count; i++) {
    double sum = 0.0;
    for (int k = 1; k < order; k++) {
      sum += knots[i + k];
    }
    const double g = sum / (order - 1);
    if (out.empty() || g > out.back() + 1e-12) {
      out.push_back(g);
    }
  }
  return out;
}

std::vector<double> mergeSamples(std::vector<double> const &samples, std::vector<double> const &extra)
{
  std::vector<double> out = samples;
  for (double value : extra) {
    if (value > samples.front() && value < samples.back()) {
      out.push_back(value);
    }
  }
  std::sort(out.begin(), out.end());
  out.erase(std::unique(out.begin(), out.end(), [](double a, double b) { return b - a < 1e-9; }), out.end());
  return out;
}

void evaluateCurve(std::vector<GfVec3d> const &points,
                   std::vector<double> const &weights,
                   int order,
                   std::vector<double> const &knots,
                   double u,
                   GfVec3d &p,
                   GfVec3d &dp)
{
  const int count = int(points.size());
  const int span = findSpan(count, order, u, knots);
  double n[16], dn[16];
  basis(span, order, u, knots, n, dn);
  GfVec3d a(0), da(0);
  double w = 0, dw = 0;
  for (int k = 0; k < order; k++) {
    const int i = span - (order - 1) + k;
    const double wi = weights.empty() ? 1.0 : weights[i];
    a += points[i] * (n[k] * wi);
    da += points[i] * (dn[k] * wi);
    w += n[k] * wi;
    dw += dn[k] * wi;
  }
  p = a / w;
  dp = (da - p * dw) / w;
}

VtValue primvarValue(HdContainerDataSourceHandle const &prim, TfToken const &name)
{
  const HdPrimvarSchema primvar = HdPrimvarsSchema::GetFromParent(prim).GetPrimvar(name);
  if (HdSampledDataSourceHandle value = primvar.GetPrimvarValue()) {
    return value->GetValue(0.0f);
  }
  return VtValue();
}

std::vector<double> toDoubles(VtValue const &value)
{
  const VtValue cast = VtValue::Cast<VtDoubleArray>(value);
  if (cast.IsHolding<VtDoubleArray>()) {
    VtDoubleArray const &a = cast.UncheckedGet<VtDoubleArray>();
    return std::vector<double>(a.begin(), a.end());
  }
  const VtValue castf = VtValue::Cast<VtFloatArray>(value);
  if (castf.IsHolding<VtFloatArray>()) {
    VtFloatArray const &a = castf.UncheckedGet<VtFloatArray>();
    return std::vector<double>(a.begin(), a.end());
  }
  return {};
}


HdInterpolation toHdInterpolation(TfToken const &t)
{
  return t == HdPrimvarSchemaTokens->vertex      ? HdInterpolationVertex :
         t == HdPrimvarSchemaTokens->varying     ? HdInterpolationVarying :
         t == HdPrimvarSchemaTokens->uniform     ? HdInterpolationUniform :
         t == HdPrimvarSchemaTokens->faceVarying ? HdInterpolationFaceVarying :
                                                   HdInterpolationConstant;
}

std::vector<SourcePrimvar> readSourcePrimvars(HdContainerDataSourceHandle const &prim)
{
  static const TfToken skip[] = {HdTokens->points, HdTokens->normals, HdTokens->widths, HdTokens->velocities,
                                 HdTokens->accelerations, TfToken("nonlinearSampleCount"), TfToken("blurScale"),
                                 TfToken("pointWeights")};
  std::vector<SourcePrimvar> out;
  const HdPrimvarsSchema primvars = HdPrimvarsSchema::GetFromParent(prim);
  for (TfToken const &name : primvars.GetPrimvarNames()) {
    if (std::find(std::begin(skip), std::end(skip), name) != std::end(skip) ||
        name.GetString().rfind("karma:", 0) == 0 || name.GetString().rfind("cycles:", 0) == 0)
    {
      continue;
    }
    const HdPrimvarSchema primvar = primvars.GetPrimvar(name);
    SourcePrimvar entry{name, HdInterpolationConstant, 0, VtVec4fArray()};
    if (HdTokenDataSourceHandle i = primvar.GetInterpolation()) {
      entry.interpolation = toHdInterpolation(i->GetTypedValue(0.0f));
    }
    if (primvarToFloats(primvarValue(prim, name), &entry.values, &entry.components) && !entry.values.empty()) {
      out.push_back(std::move(entry));
    }
  }
  return out;
}


bool tessellateCurves(HdContainerDataSourceHandle const &prim, TessellatedCurves &out, VtVec3fArray const *controls)
{
  const HdNurbsCurvesSchema schema = HdNurbsCurvesSchema::GetFromParent(prim);
  if (!schema || !schema.GetCurveVertexCounts() || !schema.GetOrder() || !schema.GetKnots()) {
    return false;
  }
  const VtIntArray counts = schema.GetCurveVertexCounts()->GetTypedValue(0.0f);
  const VtIntArray orders = schema.GetOrder()->GetTypedValue(0.0f);
  const VtDoubleArray knots = schema.GetKnots()->GetTypedValue(0.0f);
  VtVec2dArray ranges;
  if (schema.GetRanges()) {
    ranges = schema.GetRanges()->GetTypedValue(0.0f);
  }
  const VtValue pointValue = nurbs::primvarValue(prim, HdTokens->points);
  if (!pointValue.IsHolding<VtVec3fArray>()) {
    return false;
  }
  VtVec3fArray const &points = controls ? *controls : pointValue.UncheckedGet<VtVec3fArray>();
  const std::vector<double> weights = nurbs::toDoubles(nurbs::primvarValue(prim, TfToken("pointWeights")));

  // widths and colours as authored, with their interpolation
  HdPrimvarsSchema primvars = HdPrimvarsSchema::GetFromParent(prim);
  auto interpolationOf = [&](TfToken const &name) {
    HdTokenDataSourceHandle i = primvars.GetPrimvar(name).GetInterpolation();
    return i ? i->GetTypedValue(0.0f) : HdPrimvarSchemaTokens->constant;
  };
  VtFloatArray widths;
  const VtValue widthValue = nurbs::primvarValue(prim, HdTokens->widths);
  if (widthValue.IsHolding<VtFloatArray>()) {
    widths = widthValue.UncheckedGet<VtFloatArray>();
  }
  const TfToken widthInterp = interpolationOf(HdTokens->widths);
  const VtVec3fArray colors = displayColorValues(nurbs::primvarValue(prim, HdTokens->displayColor));
  const TfToken colorInterp = interpolationOf(HdTokens->displayColor);

  auto toInterpolation = [](TfToken const &t) {
    return t == HdPrimvarSchemaTokens->vertex  ? HdInterpolationVertex :
           t == HdPrimvarSchemaTokens->varying ? HdInterpolationVarying :
           t == HdPrimvarSchemaTokens->uniform ? HdInterpolationUniform :
                                                 HdInterpolationConstant;
  };
  const bool vertexWidths = !widths.empty() && toInterpolation(widthInterp) == HdInterpolationVertex;
  const bool vertexColors = !colors.empty() && toInterpolation(colorInterp) == HdInterpolationVertex;

  // The other primvars: vertex ones are evaluated along the curve, varying ones interpolated between
  // the knot span corners, the rest is kept as authored
  std::vector<SourcePrimvar> sources;
  for (SourcePrimvar &source : readSourcePrimvars(prim)) {
    if (source.name != HdTokens->displayColor) {
      sources.push_back(std::move(source));
    }
  }
  std::vector<bool> evaluated(sources.size(), false);
  for (size_t m = 0; m < sources.size(); m++) {
    SourcePrimvar &s = sources[m];
    evaluated[m] = (s.interpolation == HdInterpolationVertex && s.values.size() >= points.size()) ||
                   s.interpolation == HdInterpolationVarying;
    out.primvars.push_back({s.name, evaluated[m] ? HdInterpolationVertex : s.interpolation, s.components,
                            evaluated[m] ? VtVec4fArray() : s.values});
  }
  size_t varyingOffset = 0;

  size_t vertex = 0, knot = 0;
  for (size_t c = 0; c < counts.size(); c++) {
    const int n = counts[c], order = c < orders.size() ? orders[c] : 0;
    if (order < 2 || order > 12 || n < order || vertex + n > points.size() || knot + n + order > knots.size()) {
      return false;
    }
    const std::vector<double> k(knots.begin() + knot, knots.begin() + knot + n + order);
    std::vector<GfVec3d> p(points.begin() + vertex, points.begin() + vertex + n);
    std::vector<double> w;
    if (weights.size() >= vertex + n) {
      w.assign(weights.begin() + vertex, weights.begin() + vertex + n);
    }
    std::vector<GfVec3d> width, color;  // the width travels in x, evaluated without weights
    for (int i = 0; i < n; i++) {
      width.push_back(GfVec3d(vertexWidths ? widths[std::min(vertex + i, widths.size() - 1)] : 0.0, 0, 0));
      color.push_back(vertexColors ? GfVec3d(colors[std::min(vertex + i, colors.size() - 1)]) : GfVec3d(0));
    }
    GfVec2d range(k[order - 1], k[n]);
    if (c < ranges.size() && ranges[c][1] > ranges[c][0]) {
      range = ranges[c];
    }
    const int perSpan = order == 2 ? 1 : 16;  // order 2 is a polyline: its control points are all it has
    out.smooth.push_back(order > 2);
    int emitted = 0;
    const std::vector<double> corners = breakpoints(k, range[0], range[1]);
    // vertex primvars travel as two blends (x y z and w), so up to four components
    std::vector<std::vector<GfVec3d>> blendXYZ(sources.size()), blendW(sources.size());
    for (size_t m = 0; m < sources.size(); m++) {
      if (evaluated[m] && sources[m].interpolation == HdInterpolationVertex) {
        for (int i = 0; i < n; i++) {
          GfVec4f const &v = sources[m].values[std::min(vertex + i, sources[m].values.size() - 1)];
          blendXYZ[m].push_back(GfVec3d(v[0], v[1], v[2]));
          blendW[m].push_back(GfVec3d(v[3], 0, 0));
        }
      }
    }
    for (double u : samples(k, range[0], range[1], perSpan)) {
      GfVec3d point, tangent, value, derivative;
      evaluateCurve(p, w, order, k, u, point, tangent);
      out.points.push_back(GfVec3f(point));
      if (vertexWidths) {
        evaluateCurve(width, w, order, k, u, value, derivative);
        out.widths.push_back(float(value[0]));
      }
      if (vertexColors) {
        evaluateCurve(color, w, order, k, u, value, derivative);
        out.colors.push_back(GfVec3f(value));
      }
      for (size_t m = 0; m < sources.size(); m++) {
        if (!evaluated[m]) {
          continue;
        }
        GfVec4f result(0.f);
        if (sources[m].interpolation == HdInterpolationVertex) {
          GfVec3d xyz, w4, d;
          evaluateCurve(blendXYZ[m], w, order, k, u, xyz, d);
          evaluateCurve(blendW[m], w, order, k, u, w4, d);
          result = GfVec4f(float(xyz[0]), float(xyz[1]), float(xyz[2]), float(w4[0]));
        }
        else {  // varying: linear between the span corners
          const size_t s = std::min<size_t>(std::upper_bound(corners.begin(), corners.end(), u) - corners.begin(),
                                            corners.size() - 1);
          const size_t a = s > 0 ? s - 1 : 0;
          const float f = float((u - corners[a]) / (corners[a + 1] - corners[a]));
          VtVec4fArray const &v = sources[m].values;
          GfVec4f const &v0 = v[std::min(varyingOffset + a, v.size() - 1)], &v1 = v[std::min(varyingOffset + a + 1, v.size() - 1)];
          result = v0 * (1 - f) + v1 * f;
        }
        out.primvars[m].values.push_back(result);
      }
      emitted++;
    }
    varyingOffset += corners.size();
    out.counts.push_back(emitted);
    vertex += n;
    knot += n + order;
  }
  if (!widths.empty() && !vertexWidths) {
    out.widths = widths;
    out.widthsInterpolation = toInterpolation(widthInterp);
  }
  else if (vertexWidths) {
    out.widthsInterpolation = HdInterpolationVertex;
  }
  if (!colors.empty() && !vertexColors) {
    out.colors = colors;
    out.colorsInterpolation = toInterpolation(colorInterp);
  }
  else if (vertexColors) {
    out.colorsInterpolation = HdInterpolationVertex;
  }
  return true;
}

}  // namespace nurbs

namespace {

using nurbs::SourcePrimvar;
using nurbs::readSourcePrimvars;

template<typename T, typename Handle> T readValue(Handle const &source, T fallback)
{
  return source ? source->GetTypedValue(0.0f) : fallback;
}


/// Trim loops of a patch as polylines in (u, v). The area to keep is where the loops' winding number
/// is positive: counter-clockwise loops bound it, clockwise ones cut holes.
std::vector<std::vector<GfVec2d>> trimLoops(HdNurbsPatchSchema const &schema)
{
  std::vector<std::vector<GfVec2d>> loops;
  const HdNurbsPatchTrimCurveSchema trim = schema.GetTrimCurve();
  if (!trim || !trim.GetCounts() || !trim.GetOrders() || !trim.GetVertexCounts() || !trim.GetKnots() ||
      !trim.GetRanges() || !trim.GetPoints())
  {
    return loops;
  }
  const VtIntArray counts = trim.GetCounts()->GetTypedValue(0.0f), orders = trim.GetOrders()->GetTypedValue(0.0f),
                   vertexCounts = trim.GetVertexCounts()->GetTypedValue(0.0f);
  const VtDoubleArray knots = trim.GetKnots()->GetTypedValue(0.0f);
  const VtVec2dArray ranges = trim.GetRanges()->GetTypedValue(0.0f);
  const VtVec3dArray points = trim.GetPoints()->GetTypedValue(0.0f);
  size_t curve = 0, vertex = 0, knot = 0;
  for (int count : counts) {
    std::vector<GfVec2d> loop;
    for (int c = 0; c < count; c++, curve++) {
      if (curve >= orders.size() || curve >= vertexCounts.size() || curve >= ranges.size()) {
        return {};
      }
      const int order = orders[curve], n = vertexCounts[curve];
      if (order < 2 || order > 12 || n < order || vertex + n > points.size() || knot + n + order > knots.size()) {
        return {};
      }
      std::vector<double> k(knots.begin() + knot, knots.begin() + knot + n + order);
      std::vector<GfVec3d> p;
      std::vector<double> w;
      for (int i = 0; i < n; i++) {
        p.push_back(GfVec3d(points[vertex + i][0], points[vertex + i][1], 0));
        w.push_back(points[vertex + i][2]);
      }
      GfVec2d range = ranges[curve];
      if (!(range[1] > range[0])) {
        range = GfVec2d(k[order - 1], k[n]);
      }
      for (double u : nurbs::samples(k, range[0], range[1], 16)) {
        GfVec3d point, tangent;
        nurbs::evaluateCurve(p, w, order, k, u, point, tangent);
        loop.push_back(GfVec2d(point[0], point[1]));
      }
      vertex += n;
      knot += n + order;
    }
    loops.push_back(std::move(loop));
  }
  return loops;
}

/// Winding number of the loops around (u, v).
int winding(std::vector<std::vector<GfVec2d>> const &loops, double u, double v)
{
  int sum = 0;
  for (auto const &loop : loops) {
    for (size_t i = 0; i < loop.size(); i++) {
      GfVec2d const &a = loop[i], &b = loop[(i + 1) % loop.size()];
      if ((a[1] <= v) != (b[1] <= v)) {
        const double x = a[0] + (v - a[1]) / (b[1] - a[1]) * (b[0] - a[0]);
        if (x > u) {
          sum += b[1] > a[1] ? 1 : -1;
        }
      }
    }
  }
  return sum;
}

}  // namespace

HdDirtyBits HdHouCyclesNurbsPatch::GetInitialDirtyBitsMask() const
{
  return HdChangeTracker::DirtyTopology | HdChangeTracker::DirtyPoints | HdChangeTracker::DirtyTransform |
         HdChangeTracker::DirtyVisibility | HdChangeTracker::DirtyPrimvar | HdChangeTracker::DirtyInstancer |
         HdChangeTracker::DirtyRenderTag | HdChangeTracker::DirtyMaterialId | HdChangeTracker::DirtyCategories |
         HdChangeTracker::DirtyParams;
}

TfTokenVector const &HdHouCyclesNurbsPatch::GetBuiltinPrimvarNames() const
{
  static const TfTokenVector names;
  return names;
}

void HdHouCyclesNurbsPatch::Sync(HdSceneDelegate *delegate,
                                 HdRenderParam *renderParam,
                                 HdDirtyBits *dirtyBits,
                                 TfToken const &)
{
  if (*dirtyBits == HdChangeTracker::Clean) {
    return;
  }

  const SdfPath &id = GetId();
  const PrimvarScope primvarScope(delegate, id);
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  const double metersPerUnit = session->metersPerUnit();

  // Read and tessellated without the scene lock, which the commit at the end takes (see HdHouCyclesMesh::Sync)
  _geometry.prepare(session);
  _geometry.setRenderTag(GetRenderTag());
  _geometry.setPrimId(GetPrimId());
  if (*dirtyBits & HdChangeTracker::DirtyCategories) {
    _geometry.setCategories(delegate->GetCategories(id));
    _geometry.setSceneName(cryptomatteName(delegate, id));
    session->markLinksDirty();
  }
  _UpdateInstancer(delegate, dirtyBits);
  HdInstancer::_SyncInstancerAndParents(delegate->GetRenderIndex(), GetInstancerId());

  if (*dirtyBits & HdChangeTracker::DirtyMaterialId) {
    SetMaterialId(delegate->GetMaterialId(id));
    _geometry.setMaterial(materialShader(delegate, GetMaterialId()));
  }
  _UpdateVisibility(delegate, dirtyBits);
  if (HdChangeTracker::IsVisibilityDirty(*dirtyBits, id)) {
    _geometry.setVisible(IsVisible());
  }
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id)) {
    _geometry.setTransform(sampleTransform(delegate, id, session), metersPerUnit);
  }
  if (HdChangeTracker::IsTransformDirty(*dirtyBits, id) || HdChangeTracker::IsInstancerDirty(*dirtyBits, id)) {
    _geometry.setInstances(readInstances(*this, delegate));
  }
  if (*dirtyBits & HdChangeTracker::DirtyPrimvar) {
    _geometry.setProps(readObjectProps(*this, delegate));
  }

  const HdDirtyBits shapeBits = HdChangeTracker::DirtyTopology | HdChangeTracker::DirtyPoints |
                                HdChangeTracker::DirtyParams | HdChangeTracker::DirtyPrimvar;
  if (*dirtyBits & shapeBits) {
    const HdSceneIndexBaseRefPtr index = delegate->GetRenderIndex().GetTerminalSceneIndex();
    HdContainerDataSourceHandle prim = index ? index->GetPrim(id).dataSource : nullptr;
    const HdNurbsPatchSchema schema = HdNurbsPatchSchema::GetFromParent(prim);
    bool ok = bool(schema);
    const int uCount = ok ? readValue<int>(schema.GetUVertexCount(), 0) : 0;
    const int vCount = ok ? readValue<int>(schema.GetVVertexCount(), 0) : 0;
    const int uOrder = ok ? readValue<int>(schema.GetUOrder(), 0) : 0;
    const int vOrder = ok ? readValue<int>(schema.GetVOrder(), 0) : 0;
    std::vector<double> uKnots, vKnots;
    if (ok) {
      if (HdDoubleArrayDataSourceHandle k = schema.GetUKnots()) {
        VtDoubleArray a = k->GetTypedValue(0.0f);
        uKnots.assign(a.begin(), a.end());
      }
      if (HdDoubleArrayDataSourceHandle k = schema.GetVKnots()) {
        VtDoubleArray a = k->GetTypedValue(0.0f);
        vKnots.assign(a.begin(), a.end());
      }
    }
    const VtValue pointValue = nurbs::primvarValue(prim, HdTokens->points);
    VtVec3fArray controls = pointValue.IsHolding<VtVec3fArray>() ? pointValue.UncheckedGet<VtVec3fArray>() :
                                                                  VtVec3fArray();
    ok = ok && uOrder >= 2 && vOrder >= 2 && uOrder <= 12 && vOrder <= 12 && uCount >= uOrder &&
         vCount >= vOrder && uKnots.size() == size_t(uCount + uOrder) && vKnots.size() == size_t(vCount + vOrder) &&
         controls.size() >= size_t(uCount) * size_t(vCount);
    if (!ok) {
      TF_WARN("NurbsPatch %s has inconsistent orders, knots or points", id.GetText());
      _geometry.setTopology(HdMeshTopology(), id);
      _geometry.setPoints(VtVec3fArray());
    }
    else {
      std::vector<double> weights = nurbs::toDoubles(nurbs::primvarValue(prim, TfToken("pointWeights")));
      if (weights.size() < size_t(uCount) * size_t(vCount)) {
        weights.clear();
      }
      GfVec2d uRange(uKnots[uOrder - 1], uKnots[uCount]), vRange(vKnots[vOrder - 1], vKnots[vCount]);
      if (HdVec2dDataSourceHandle r = schema.GetURange()) {
        uRange = r->GetTypedValue(0.0f);
      }
      if (HdVec2dDataSourceHandle r = schema.GetVRange()) {
        vRange = r->GetTypedValue(0.0f);
      }
      if (!(uRange[1] > uRange[0])) {
        uRange = GfVec2d(uKnots[uOrder - 1], uKnots[uCount]);
      }
      if (!(vRange[1] > vRange[0])) {
        vRange = GfVec2d(vKnots[vOrder - 1], vKnots[vCount]);
      }
      const bool leftHanded = readValue<TfToken>(schema.GetOrientation(), TfToken()) == UsdGeomTokens->leftHanded;

      // Trimming cuts whole grid cells, so a trimmed patch gets a finer grid to keep its edges smooth
      const std::vector<std::vector<GfVec2d>> loops = trimLoops(schema);
      const bool trimmed = !loops.empty();
      auto perSpan = [trimmed](std::vector<double> const &knots, GfVec2d range) {
        const int spans = int(nurbs::breakpoints(knots, range[0], range[1]).size()) - 1;
        return trimmed ? std::clamp(384 / std::max(spans, 1), 8, 96) : std::clamp(512 / std::max(spans, 1), 4, 32);
      };
      // Karma draws a patch as the plain mesh of its control points and, as on any mesh without `st`, reads the
      // parametric coordinates of the face: the texture repeats on every face of the control mesh (measured, see
      // docs/karma_parity.md). A control point stands for its Greville abscissa, so those are the seams of the
      // tiles of the generated `st`; the grid gets lines there, so that no quad crosses a seam.
      const std::vector<double> uTiles = nurbs::greville(uKnots, uOrder, uCount);
      const std::vector<double> vTiles = nurbs::greville(vKnots, vOrder, vCount);
      const std::vector<double> us = nurbs::mergeSamples(nurbs::samples(uKnots, uRange[0], uRange[1], perSpan(uKnots, uRange)), uTiles);
      const std::vector<double> vs = nurbs::mergeSamples(nurbs::samples(vKnots, vRange[0], vRange[1], perSpan(vKnots, vRange)), vTiles);
      const int nu = int(us.size()), nv = int(vs.size());

      // Surface point and derivatives: S = A / w, Su = (Au - w_u S) / w
      auto evaluate = [&](double u, double v, GfVec3d &s, GfVec3d &su, GfVec3d &sv) {
        const int uSpan = nurbs::findSpan(uCount, uOrder, u, uKnots);
        const int vSpan = nurbs::findSpan(vCount, vOrder, v, vKnots);
        double nu_[16], dnu[16], nv_[16], dnv[16];
        nurbs::basis(uSpan, uOrder, u, uKnots, nu_, dnu);
        nurbs::basis(vSpan, vOrder, v, vKnots, nv_, dnv);
        GfVec3d a(0), au(0), av(0);
        double w = 0, wu = 0, wv = 0;
        for (int j = 0; j < vOrder; j++) {
          const int jj = vSpan - (vOrder - 1) + j;
          for (int i = 0; i < uOrder; i++) {
            const int ii = uSpan - (uOrder - 1) + i;
            const size_t c = size_t(jj) * uCount + ii;
            const double wc = weights.empty() ? 1.0 : weights[c];
            const GfVec3d point(controls[c]);
            a += point * (nu_[i] * nv_[j] * wc);
            au += point * (dnu[i] * nv_[j] * wc);
            av += point * (nu_[i] * dnv[j] * wc);
            w += nu_[i] * nv_[j] * wc;
            wu += dnu[i] * nv_[j] * wc;
            wv += nu_[i] * dnv[j] * wc;
          }
        }
        s = a / w;
        su = (au - s * wu) / w;
        sv = (av - s * wv) / w;
      };

      // The surface's grid for the control points in `controls`
      auto grid = [&](VtVec3fArray &points, VtVec3fArray &normals) {
      points.resize(size_t(nu) * nv);
      normals.resize(size_t(nu) * nv);
      for (int j = 0; j < nv; j++) {
        for (int i = 0; i < nu; i++) {
          GfVec3d s, su, sv;
          evaluate(us[i], vs[j], s, su, sv);
          GfVec3d n = GfCross(su, sv);
          if (n.GetLengthSq() < 1e-24) {
            // Degenerate corner (a collapsed edge): take the normal a hair inside the domain
            const double du = (uRange[1] - uRange[0]) * 1e-4, dv = (vRange[1] - vRange[0]) * 1e-4;
            const double u2 = us[i] + (i == 0 ? du : i == nu - 1 ? -du : 0.0);
            const double v2 = vs[j] + (j == 0 ? dv : j == nv - 1 ? -dv : 0.0);
            GfVec3d s2;
            evaluate(u2, v2, s2, su, sv);
            n = GfCross(su, sv);
          }
          if (n.GetLengthSq() < 1e-24) {
            n = GfVec3d(0, 0, 1);
          }
          n.Normalize();
          const size_t k = size_t(j) * nu + i;
          points[k] = GfVec3f(s);
          normals[k] = GfVec3f(leftHanded ? -n : n);
        }
      }
      };
      // Deformation blur: the control points over the shutter (their samples, or velocity blur), one grid per motion step
      int velocityBlur = 0;
      HdInterpolation interpolation;
      if (findPrimvar(*this, delegate, TfToken("karma:object:vblur"), interpolation)) {
        const VtValue blur = VtValue::Cast<int>(delegate->Get(id, TfToken("karma:object:vblur")));
        velocityBlur = blur.IsHolding<int>() ? blur.UncheckedGet<int>() : 0;
      }
      const TimeSamples<VtVec3fArray> controlSteps = samplePoints(delegate, id, session, controls, velocityBlur);
      TimeSamples<VtVec3fArray> pointSteps;
      std::vector<VtVec3fArray> normalSteps;
      if (controlSteps.moving() && controlSteps.values.size() % 2 == 1) {
        pointSteps.times = controlSteps.times;
        pointSteps.animated = true;
        for (VtVec3fArray const &step : controlSteps.values) {
          controls = step;
          pointSteps.values.emplace_back();
          normalSteps.emplace_back();
          grid(pointSteps.values.back(), normalSteps.back());
        }
      }
      controls = controlSteps.values[controlSteps.values.size() / 2];
      VtVec3fArray points, normals;
      grid(points, normals);
      // Primvars: float2 ones (vertex or varying) are UV maps, the others become attributes. Vertex
      // values sit on the control points and are blended with the surface basis (weights included),
      // varying values on the corners of the knot spans and are interpolated bilinearly.
      const std::vector<double> ub = nurbs::breakpoints(uKnots, uRange[0], uRange[1]);
      const std::vector<double> vb = nurbs::breakpoints(vKnots, vRange[0], vRange[1]);
      std::vector<GenericPrimvar> generic;
      std::vector<std::pair<TfToken, VtVec2fArray>> authoredUVs;
      VtVec3fArray displayColors;
      for (SourcePrimvar const &source : readSourcePrimvars(prim)) {
        const bool isColor = source.name == HdTokens->displayColor;
        const bool vertex = source.interpolation == HdInterpolationVertex &&
                            source.values.size() >= size_t(uCount) * size_t(vCount);
        const bool varying = source.interpolation == HdInterpolationVarying &&
                             source.values.size() >= ub.size() * vb.size();
        if (!vertex && !varying) {
          if (isColor) {
            continue;  // constant colour has its own path below
          }
          if (source.interpolation == HdInterpolationConstant || source.interpolation == HdInterpolationUniform) {
            generic.push_back({source.name, HdInterpolationConstant, source.components,
                               VtVec4fArray{source.values[0]}});
          }
          continue;
        }
        VtVec4fArray values(size_t(nu) * nv);
        for (int j = 0; j < nv; j++) {
          for (int i = 0; i < nu; i++) {
            GfVec4f result(0.f);
            if (vertex) {
              const int uSpan = nurbs::findSpan(uCount, uOrder, us[i], uKnots);
              const int vSpan = nurbs::findSpan(vCount, vOrder, vs[j], vKnots);
              double nu_[16], nv_[16];
              nurbs::basis(uSpan, uOrder, us[i], uKnots, nu_, nullptr);
              nurbs::basis(vSpan, vOrder, vs[j], vKnots, nv_, nullptr);
              GfVec4d sum(0.0);
              double w = 0;
              for (int b = 0; b < vOrder; b++) {
                for (int a = 0; a < uOrder; a++) {
                  const size_t c = size_t(vSpan - (vOrder - 1) + b) * uCount + (uSpan - (uOrder - 1) + a);
                  const double weight = nu_[a] * nv_[b] * (weights.empty() ? 1.0 : weights[c]);
                  sum += GfVec4d(source.values[c]) * weight;
                  w += weight;
                }
              }
              result = GfVec4f(sum / w);
            }
            else {
              auto cell = [](std::vector<double> const &b, double x) {
                const size_t s = std::min<size_t>(std::upper_bound(b.begin(), b.end(), x) - b.begin(), b.size() - 1);
                return s > 0 ? s - 1 : size_t(0);
              };
              const size_t si = cell(ub, us[i]), sj = cell(vb, vs[j]);
              const float fu = float((us[i] - ub[si]) / (ub[si + 1] - ub[si]));
              const float fv = float((vs[j] - vb[sj]) / (vb[sj + 1] - vb[sj]));
              auto at = [&](size_t a, size_t b) { return source.values[b * ub.size() + a]; };
              result = (at(si, sj) * (1 - fu) + at(si + 1, sj) * fu) * (1 - fv) +
                       (at(si, sj + 1) * (1 - fu) + at(si + 1, sj + 1) * fu) * fv;
            }
            values[size_t(j) * nu + i] = result;
          }
        }
        if (isColor) {
          // displayColor per control point (or per knot span corner): one colour per grid point
          displayColors.resize(values.size());
          for (size_t k = 0; k < values.size(); k++) {
            displayColors[k] = GfVec3f(values[k][0], values[k][1], values[k][2]);
          }
          continue;
        }
        if (source.components == 2) {
          VtVec2fArray uv(values.size());
          for (size_t k = 0; k < values.size(); k++) {
            uv[k] = GfVec2f(values[k][0], values[k][1]);
          }
          authoredUVs.emplace_back(source.name, std::move(uv));
        }
        else {
          generic.push_back({source.name, HdInterpolationVertex, source.components, std::move(values)});
        }
      }

      bool ownSt = false;
      for (auto const &[name, uv] : authoredUVs) {
        ownSt |= name == TfToken("st");
      }
      // x inside the tile that holds the middle of its quad, 0..1 across the tile
      auto inTile = [](std::vector<double> const &tiles, double middle, double x) {
        if (tiles.size() < 2) {
          return 0.f;
        }
        const size_t next = std::min<size_t>(std::upper_bound(tiles.begin(), tiles.end(), middle) - tiles.begin(), tiles.size() - 1);
        const size_t tile = next > 0 ? next - 1 : 0;
        return float((x - tiles[tile]) / (tiles[tile + 1] - tiles[tile]));
      };

      VtIntArray counts, indices;
      VtVec2fArray tileUVs;
      indices.reserve(size_t(nu - 1) * (nv - 1) * 4);
      for (int j = 0; j + 1 < nv; j++) {
        for (int i = 0; i + 1 < nu; i++) {
          if (trimmed && winding(loops, 0.5 * (us[i] + us[i + 1]), 0.5 * (vs[j] + vs[j + 1])) <= 0) {
            continue;
          }
          const int a = j * nu + i, b = a + 1, c = b + nu, d = a + nu;
          const int quad[4] = {a, b, c, d};  // counter-clockwise seen from Su x Sv
          counts.push_back(4);
          for (int k = 0; k < 4; k++) {
            const int corner = quad[leftHanded ? 3 - k : k];
            indices.push_back(corner);
            if (!ownSt) {
              tileUVs.push_back(GfVec2f(inTile(uTiles, 0.5 * (us[i] + us[i + 1]), us[corner % nu]),
                                        inTile(vTiles, 0.5 * (vs[j] + vs[j + 1]), vs[corner / nu])));
            }
          }
        }
      }
      _geometry.setTopology(HdMeshTopology(PxOsdOpenSubdivTokens->none, UsdGeomTokens->rightHanded, counts, indices), id);
      if (pointSteps.moving()) {
        _geometry.setPoints(pointSteps);
        _geometry.setMotionNormals(std::move(normalSteps));
      }
      else {
        TimeSamples<VtVec3fArray> still;
        still.times = {0.f};
        still.values = {points};
        still.animated = controlSteps.animated;
        _geometry.setPoints(still);
        _geometry.setMotionNormals({});
      }
      _geometry.setNormals(VtValue(normals), HdInterpolationVertex);
      // The patch's own uv maps, or the tiles above as "st" when it has none by that name
      if (!ownSt) {
        _geometry.setUV(TfToken("st"), tileUVs, HdInterpolationFaceVarying);
      }
      if (ownSt) {
        _geometry.setUV(authoredUVs[0].first, authoredUVs[0].second, HdInterpolationVertex);
        for (auto &entry : authoredUVs) {
          if (&entry != &authoredUVs[0]) {
            _geometry.addUV(entry.first, entry.second, HdInterpolationVertex);
          }
        }
      }
      else {
        for (auto const &[name, uv] : authoredUVs) {
          _geometry.addUV(name, uv, HdInterpolationVertex);
        }
      }
      _geometry.setPrimvars(std::move(generic));

      if (!displayColors.empty()) {
        _geometry.setDisplayColors(displayColors, HdInterpolationVertex, session->displayColorSurface());
      }
      else {
        VtVec3fArray color = displayColorValues(nurbs::primvarValue(prim, HdTokens->displayColor));
        color.resize(std::min<size_t>(color.size(), 1));
        _geometry.setDisplayColors(color, HdInterpolationConstant, session->displayColorSurface());
      }
    }
  }

  const SceneLock lock(renderParam);
  _geometry.create(lock.scene, id, session);
  _geometry.commit(lock.scene);
  *dirtyBits = HdChangeTracker::Clean;
}

void HdHouCyclesNurbsPatch::Finalize(HdRenderParam *renderParam)
{
  const SceneLock lock(renderParam);
  _geometry.destroy(lock.scene);
}

PXR_NAMESPACE_CLOSE_SCOPE
