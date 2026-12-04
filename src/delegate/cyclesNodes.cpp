#include "delegate/cyclesNodes.h"

#include "graph/node_type.h"
#include "scene/shader_graph.h"
#include "scene/shader_nodes.h"

#include <pxr/base/gf/vec2f.h>
#include <pxr/base/gf/vec3f.h>
#include <pxr/base/gf/vec4f.h>
#include <pxr/base/vt/array.h>
#include <pxr/usd/sdf/assetPath.h>

#include <algorithm>
#include <set>
#include <string>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace cyclesNodes {
namespace {

bool vec3(VtValue const &v, ccl::float3 &out)
{
  if (v.IsHolding<GfVec3f>()) {
    GfVec3f const &a = v.UncheckedGet<GfVec3f>();
    out = ccl::make_float3(a[0], a[1], a[2]);
    return true;
  }
  if (v.IsHolding<GfVec4f>()) {
    GfVec4f const &a = v.UncheckedGet<GfVec4f>();
    out = ccl::make_float3(a[0], a[1], a[2]);
    return true;
  }
  if (VtValue f = VtValue::Cast<float>(v); !f.IsEmpty()) {
    const float x = f.UncheckedGet<float>();
    out = ccl::make_float3(x, x, x);
    return true;
  }
  return false;
}

std::string text(VtValue const &v)
{
  if (v.IsHolding<TfToken>()) {
    return v.UncheckedGet<TfToken>().GetString();
  }
  if (v.IsHolding<std::string>()) {
    return v.UncheckedGet<std::string>();
  }
  if (v.IsHolding<SdfAssetPath>()) {
    SdfAssetPath const &a = v.UncheckedGet<SdfAssetPath>();
    return a.GetResolvedPath().empty() ? a.GetAssetPath() : a.GetResolvedPath();
  }
  return std::string();
}

/// Writes an authored value into the socket, converting the USD type to the one the socket stores
/// (Node::set() writes the C++ type it is given: a mismatch would overrun the member).
void setSocket(ccl::ShaderNode *node, ccl::SocketType const &socket, VtValue const &v)
{
  using T = ccl::SocketType;
  switch (socket.type) {
    case T::BOOLEAN:
      if (VtValue b = VtValue::Cast<int>(v); !b.IsEmpty()) {
        node->set(socket, b.UncheckedGet<int>() != 0);
      }
      break;
    case T::FLOAT:
      if (VtValue f = VtValue::Cast<float>(v); !f.IsEmpty()) {
        node->set(socket, f.UncheckedGet<float>());
      }
      break;
    case T::INT:
      if (VtValue i = VtValue::Cast<int>(v); !i.IsEmpty()) {
        node->set(socket, i.UncheckedGet<int>());
      }
      break;
    case T::UINT:
      if (VtValue i = VtValue::Cast<int>(v); !i.IsEmpty()) {
        node->set(socket, uint(i.UncheckedGet<int>()));
      }
      break;
    case T::COLOR:
    case T::VECTOR:
    case T::POINT:
    case T::NORMAL:
      if (ccl::float3 c; vec3(v, c)) {
        node->set(socket, c);
      }
      break;
    case T::POINT2:
      if (v.IsHolding<GfVec2f>()) {
        GfVec2f const &a = v.UncheckedGet<GfVec2f>();
        node->set(socket, ccl::make_float2(a[0], a[1]));
      }
      break;
    case T::STRING: {
      std::string value = text(v);
      if (socket.name == "colorspace") {  // menu auto / raw / sRGB, else the name of an OCIO colour space
        value = value == "" || value == "auto" ? "" : value == "raw" ? "__builtin_raw" : value == "sRGB" ? "__builtin_srgb" : value;
      }
      node->set(socket, ccl::ustring(value));
      break;
    }
    case T::ENUM: {
      if (VtValue i = VtValue::Cast<int>(v); !i.IsEmpty() && !v.IsHolding<TfToken>() && !v.IsHolding<std::string>()) {
        node->set(socket, i.UncheckedGet<int>());
        break;
      }
      const ccl::ustring name(text(v));
      if (socket.enum_values && socket.enum_values->exists(name)) {
        node->set(socket, name);
      }
      else {
        static std::set<std::string> reported;
        if (reported.insert(node->type->name.string() + "." + socket.name.string() + "=" + name.string()).second) {
          TF_WARN("Cycles node '%s': '%s' is not a value of '%s' (using the default)", node->type->name.c_str(), name.c_str(),
                  socket.name.c_str());
        }
      }
      break;
    }
    default:
      break;  // arrays and transforms: node specific (rampArrays below)
  }
}

/// A Houdini ramp parameter as it reaches USD: `<name>_keys`, `<name>_values` (float or colour arrays) and `<name>_basis`
/// (one token, or one per key). Missing: the default ramp, 0 to 1 linear.
struct Ramp {
  std::vector<float> keys;
  std::vector<GfVec3f> values;
  std::vector<std::string> basis;

  Ramp(HdMaterialNode2 const &n, std::string const &name, bool color)
  {
    auto k = n.parameters.find(TfToken(name + "_keys"));
    if (k != n.parameters.end() && k->second.IsHolding<VtFloatArray>()) {
      for (float x : k->second.UncheckedGet<VtFloatArray>()) {
        keys.push_back(x);
      }
    }
    auto v = n.parameters.find(TfToken(name + "_values"));
    if (v != n.parameters.end()) {
      if (color && v->second.IsHolding<VtVec3fArray>()) {
        for (GfVec3f const &c : v->second.UncheckedGet<VtVec3fArray>()) {
          values.push_back(c);
        }
      }
      else if (!color && v->second.IsHolding<VtFloatArray>()) {
        for (float c : v->second.UncheckedGet<VtFloatArray>()) {
          values.push_back(GfVec3f(c));
        }
      }
    }
    auto b = n.parameters.find(TfToken(name + "_basis"));
    if (b != n.parameters.end()) {
      if (b->second.IsHolding<VtArray<TfToken>>()) {
        for (TfToken const &t : b->second.UncheckedGet<VtArray<TfToken>>()) {
          basis.push_back(t.GetString());
        }
      }
      else {
        basis.push_back(text(b->second));
      }
    }
    if (keys.empty() || values.size() < keys.size()) {
      keys = {0.f, 1.f};
      values = {GfVec3f(0.f), GfVec3f(1.f)};
    }
  }

  /// Linear and constant as authored; the smooth bases (catmull-rom, bspline, hermite, monotone) as a Catmull-Rom spline,
  /// bezier as linear (its handles are not authored).
  GfVec3f eval(float t) const
  {
    const size_t n = keys.size();
    if (t <= keys[0]) {
      return values[0];
    }
    if (t >= keys[n - 1]) {
      return values[n - 1];
    }
    size_t at = 0;
    while (at + 2 < n && keys[at + 1] <= t) {
      at++;
    }
    const std::string &mode = basis.empty() ? std::string("linear") : basis[std::min(at, basis.size() - 1)];
    if (mode == "constant") {
      return values[at];
    }
    const float w = (t - keys[at]) / std::max(keys[at + 1] - keys[at], 1e-8f);
    if (mode == "linear" || mode == "bezier") {
      return values[at] * (1.f - w) + values[at + 1] * w;
    }
    const GfVec3f p0 = values[at > 0 ? at - 1 : at], p1 = values[at], p2 = values[at + 1], p3 = values[at + 2 < n ? at + 2 : at + 1];
    const float w2 = w * w, w3 = w2 * w;
    GfVec3f c = 0.5f * ((2.f * p1) + (p2 - p0) * w + (2.f * p0 - 5.f * p1 + 4.f * p2 - p3) * w2 + (3.f * p1 - p0 - 3.f * p2 + p3) * w3);
    return GfVec3f(std::max(c[0], 0.f), std::max(c[1], 0.f), std::max(c[2], 0.f));
  }
  bool constant() const
  {
    return !basis.empty() && std::all_of(basis.begin(), basis.end(), [](std::string const &b) { return b == "constant"; });
  }
};

constexpr int tableSize = 256;  // what Blender bakes ramps and curves to

/// Color Ramp: the Houdini ramp as a 256 entry table (Cycles interpolates linearly between entries unless constant).
void rampArrays(ccl::RGBRampNode *ramp, HdMaterialNode2 const &n)
{
  const Ramp r(n, "ramp", true);
  ccl::array<ccl::float3> table;
  ccl::array<float> alpha;
  for (int i = 0; i < tableSize; i++) {
    const GfVec3f c = r.eval(float(i) / float(tableSize - 1));
    table.push_back_slow(ccl::make_float3(c[0], c[1], c[2]));
    alpha.push_back_slow(1.f);
  }
  ramp->set_ramp(table);
  ramp->set_ramp_alpha(alpha);
  ramp->set_interpolate(!r.constant());
}

/// RGB Curves (combined, then red / green / blue), Vector Curves (x / y / z) and Float Curve: tables over min_x..max_x.
void curveArrays(ccl::ShaderNode *node, HdMaterialNode2 const &n)
{
  auto scalar = [&](Ramp const &r, float t) { return r.eval(std::min(std::max(t, 0.f), 1.f))[0]; };
  if (auto *rgb = dynamic_cast<ccl::RGBCurvesNode *>(node)) {
    const Ramp c(n, "curve_c", false), r(n, "curve_r", false), g(n, "curve_g", false), b(n, "curve_b", false);
    ccl::array<ccl::float3> table;
    for (int i = 0; i < tableSize; i++) {
      const float t = float(i) / float(tableSize - 1);
      table.push_back_slow(ccl::make_float3(scalar(r, scalar(c, t)), scalar(g, scalar(c, t)), scalar(b, scalar(c, t))));
    }
    rgb->set_curves(table);
  }
  else if (auto *vec = dynamic_cast<ccl::VectorCurvesNode *>(node)) {
    const Ramp x(n, "curve_x", false), y(n, "curve_y", false), z(n, "curve_z", false);
    ccl::array<ccl::float3> table;
    for (int i = 0; i < tableSize; i++) {
      const float t = float(i) / float(tableSize - 1);
      table.push_back_slow(ccl::make_float3(scalar(x, t), scalar(y, t), scalar(z, t)));
    }
    vec->set_curves(table);
  }
  else if (auto *fc = dynamic_cast<ccl::FloatCurveNode *>(node)) {
    const Ramp c(n, "curve", false);
    ccl::array<float> table;
    for (int i = 0; i < tableSize; i++) {
      table.push_back_slow(scalar(c, float(i) / float(tableSize - 1)));
    }
    fc->set_curve(table);
  }
}

}  // namespace

ccl::ShaderNode *create(std::string const &id, HdMaterialNode2 const &n, ccl::ShaderGraph *graph, Hooks const &hooks)
{
  static std::set<std::string> reported;
  const ccl::NodeType *type = ccl::NodeType::find(ccl::ustring(id.substr(7)));
  if (!type || type->type != ccl::NodeType::SHADER) {
    if (reported.insert(id).second) {
      TF_WARN("Unknown Cycles node type '%s' (using defaults)", id.c_str());
    }
    return nullptr;
  }
  ccl::ShaderNode *node = graph->create_node(type);

  for (ccl::SocketType const &socket : type->inputs) {
    if (socket.flags & ccl::SocketType::SVM_INTERNAL) {  // (OSL_INTERNAL sockets, like Fresnel's Normal, are fine in SVM)
      continue;
    }
    const TfToken name(socket.name.string());
    auto connection = n.inputConnections.find(name);
    if (connection != n.inputConnections.end() && !connection->second.empty()) {
      ccl::ShaderInput *to = nullptr;
      for (ccl::ShaderInput *in : node->inputs) {
        if (in->socket_type.name == socket.name) {
          to = in;
        }
      }
      ccl::ShaderOutput *from = to ? hooks.resolve(connection->second.front()) : nullptr;
      if (from) {
        graph->connect(from, to);
        continue;
      }
    }
    auto value = n.parameters.find(name);
    if (value != n.parameters.end()) {
      if (auto *image = dynamic_cast<ccl::ImageTextureNode *>(node); image && socket.name == "filename" && hooks.textureFile &&
                                                                       value->second.IsHolding<SdfAssetPath>())
      {
        hooks.textureFile(image, value->second.UncheckedGet<SdfAssetPath>());  // finds the UDIM tiles
        continue;
      }
      setSocket(node, socket, value->second);
    }
  }

  if (auto *ramp = dynamic_cast<ccl::RGBRampNode *>(node)) {
    rampArrays(ramp, n);
  }
  else {
    curveArrays(node, n);
  }
  return node;
}

ccl::ShaderOutput *output(ccl::ShaderNode *node, TfToken const &usdOutput)
{
  std::string name = usdOutput.GetString();
  if (name.compare(0, 8, "outputs:") == 0) {
    name = name.substr(8);
  }
  for (ccl::ShaderOutput *out : node->outputs) {
    if (out->socket_type.name == name) {
      return out;
    }
  }
  return node->outputs.empty() ? nullptr : node->outputs[0];
}

}  // namespace cyclesNodes

PXR_NAMESPACE_CLOSE_SCOPE
