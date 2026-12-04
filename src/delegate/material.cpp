#include "delegate/material.h"
#include "delegate/primvars.h"
#include "delegate/session.h"
#include "delegate/cyclesNodes.h"
#include "delegate/mtlxGraph.h"
#include "delegate/volumeSettings.h"

#include "scene/colorspace.h"
#include "scene/scene.h"
#include "scene/shader.h"
#include "scene/shader_graph.h"
#include "scene/shader_nodes.h"

#include <pxr/base/gf/matrix3d.h>
#include <pxr/base/gf/matrix4d.h>
#include <pxr/base/tf/stringUtils.h>
#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/usd/sdf/assetPath.h>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <cstdio>
#include <cstring>
#include <map>
#include <set>
#include <type_traits>
#include <utility>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// kma_tangentrotate: `amount` is in turns, positive clockwise about the axis (Karma 21: 0.25 turns takes (1, 0, 0) about +z to (0, -1, 0), 90 turns is the identity)
constexpr float kTangentRotateUnit = -6.28318530717959f;

/// MaterialX flavours of the USD nodes (and the first version of standard_surface) are the same nodes.
std::string canonicalId(std::string const &id)
{
  if (id == "ND_UsdUVTexture" || id == "ND_UsdUVTexture_23") {
    return "UsdUVTexture";
  }
  if (id == "ND_UsdTransform2d") {
    return "UsdTransform2d";
  }
  if (id == "ND_UsdPreviewSurface_surfaceshader") {
    return "UsdPreviewSurface";
  }
  if (id == "ND_standard_surface_surfaceshader_100") {
    return "ND_standard_surface_surfaceshader";
  }
  if (id == "ND_normalmap_1_38" || id == "ND_normalmap_vector2_1_38") {  // Houdini's 1.38 compatibility definitions
    return "ND_normalmap";
  }
  if (id.rfind("ND_UsdPrimvarReader_", 0) == 0) {
    const std::string type = id.substr(20);
    return "UsdPrimvarReader_" + std::string(type == "vector2" ? "float2" : type == "vector3" ? "float3" :
                                             type == "vector4" ? "float4" : type == "integer" ? "int" : type.c_str());
  }
  return id;
}

/// Texture path of an asset input. UDIM files (`<UDIM>`, Houdini's `%(UDIM)d`, `<UVTILE>`) get their tile
/// numbers from the files that exist next to the pattern, since Cycles loads one image per tile.
void setTextureFile(ccl::ImageTextureNode *texture, SdfAssetPath const &asset)
{
  std::string path = asset.GetResolvedPath().empty() ? asset.GetAssetPath() : asset.GetResolvedPath();
  for (size_t at = path.find("%(UDIM)d"); at != std::string::npos; at = path.find("%(UDIM)d", at)) {
    path.replace(at, 8, "<UDIM>");
  }
  texture->set_filename(ccl::ustring(path));

  const bool udim = path.find("<UDIM>") != std::string::npos;
  const bool uvtile = path.find("<UVTILE>") != std::string::npos;
  if (!udim && !uvtile) {
    return;
  }
  const std::string token = udim ? "<UDIM>" : "<UVTILE>";
  const size_t cut = path.find(token);
  const std::string before = path.substr(0, cut), after = path.substr(cut + token.size());
  const size_t slash = before.rfind('/');
  const std::string dir = slash == std::string::npos ? "." : before.substr(0, slash + 1);
  const std::string prefix = slash == std::string::npos ? before : before.substr(slash + 1);
  ccl::array<int> tiles;
  std::error_code error;
  for (auto const &entry : std::filesystem::directory_iterator(dir, error)) {
    const std::string name = entry.path().filename().string();
    if (name.size() <= prefix.size() + after.size() || name.compare(0, prefix.size(), prefix) != 0 ||
        name.compare(name.size() - after.size(), after.size(), after) != 0)
    {
      continue;
    }
    const std::string id = name.substr(prefix.size(), name.size() - prefix.size() - after.size());
    int tile = 0;
    if (udim && id.size() == 4 && std::all_of(id.begin(), id.end(), ::isdigit)) {
      tile = std::atoi(id.c_str());
    }
    else if (uvtile && id.size() >= 5 && id[0] == 'u' && id.find("_v") != std::string::npos) {
      tile = 1001 + (std::atoi(id.c_str() + 1) - 1) + 10 * (std::atoi(id.c_str() + id.find("_v") + 2) - 1);
    }
    if (tile >= 1001) {
      tiles.push_back_slow(tile);
    }
  }
  if (tiles.empty()) {
    TF_WARN("No UDIM tiles found for '%s'", path.c_str());
    return;
  }
  std::sort(tiles.begin(), tiles.end());
  texture->set_tiles(tiles);
}

/// A UDIM tile is one piece of a texture that covers the uv plane, not a pattern of its own: repeated, its edge texels would
/// be filtered with those of its opposite edge, a seam along every tile border (in colour, and a ridge or a groove in a
/// displacement). Karma does not wrap there; a UDIM texture is clamped at each tile's edge instead.
void clampUdimTiles(ccl::ImageTextureNode *texture)
{
  if (!texture->get_tiles().empty() && texture->get_extension() == ccl::EXTENSION_REPEAT) {
    texture->set_extension(ccl::EXTENSION_EXTEND);
  }
}

/// Builds the Cycles graph for one network. Node ids are matched exactly; anything unknown is
/// reported once and replaced by its default value.
class GraphBuilder {
 public:
  GraphBuilder(HdMaterialNetwork2 const &network, ccl::ShaderGraph *graph, ccl::Scene *scene, oslShader::Sources const &oslSources)
      : _network(network), _graph(graph), _scene(scene), _oslSources(oslSources)
  {
  }

  /// Connects the surface terminal; returns false if the network has none we understand.
  bool buildSurface()
  {
    auto terminal = _network.terminals.find(HdMaterialTerminalTokens->surface);
    if (terminal == _network.terminals.end()) {
      return false;
    }
    ccl::ShaderOutput *out = output(terminal->second.upstreamNode, terminal->second.upstreamOutputName);
    if (!out) {
      return false;
    }
    _graph->connect(out, _graph->output()->input("Surface"));
    if (HdMaterialNode2 const *n = find(terminal->second.upstreamNode)) {
      aovs(*n, false);
    }
    emptyStringsForOsl();
    return true;
  }

  /// Connects the displacement terminal (ND_displacement_*, kma_displacement, UsdPreviewSurface displacement).
  bool buildDisplacement(HdMaterialNode2 const *previewSurface = nullptr)
  {
    auto terminal = _network.terminals.find(HdMaterialTerminalTokens->displacement);
    ccl::ShaderOutput *out = nullptr;
    if (terminal != _network.terminals.end()) {
      out = output(terminal->second.upstreamNode, terminal->second.upstreamOutputName);
    }
    else if (previewSurface && (linked(*previewSurface, "displacement") ||
                                param<float>(*previewSurface, "displacement", 0.f) != 0.f))
    {
      auto *displacement = _graph->create_node<ccl::DisplacementNode>();
      displacement->set_space(ccl::NODE_NORMAL_MAP_OBJECT);
      input(displacement, "Height", *previewSurface, "displacement", VtValue(0.f));
      displacement->input("Midlevel")->set(0.f);
      out = displacement->output("Displacement");
    }
    if (!out) {
      return false;
    }
    _graph->connect(out, _graph->output()->input("Displacement"));
    emptyStringsForOsl();
    return true;
  }

  /// The UsdPreviewSurface node of the surface terminal, if that is what the surface is.
  HdMaterialNode2 const *previewSurfaceNode() const
  {
    auto terminal = _network.terminals.find(HdMaterialTerminalTokens->surface);
    if (terminal == _network.terminals.end()) {
      return nullptr;
    }
    HdMaterialNode2 const *n = find(terminal->second.upstreamNode);
    return n && n->nodeTypeId == TfToken("UsdPreviewSurface") ? n : nullptr;
  }

  /// The volume uses kma_volume's level modifiers: Karma lights such a volume by next event estimation only (core patch 0018).
  bool usesVolumeModifiers() const
  {
    return _volumeModifiers;
  }

  /// Connects the volume terminal (kma_volume, MaterialX volume); false if there is none.
  bool buildVolume()
  {
    auto terminal = _network.terminals.find(HdMaterialTerminalTokens->volume);
    if (terminal == _network.terminals.end()) {
      return false;
    }
    ccl::ShaderOutput *out = output(terminal->second.upstreamNode, terminal->second.upstreamOutputName);
    if (!out) {
      return false;
    }
    _graph->connect(out, _graph->output()->input("Volume"));
    emptyStringsForOsl();
    return true;
  }

 private:
  bool _volumeModifiers = false;
  /// Volume coefficient input as a colour output: the linked node, or a constant vector node.
  /// `complement` returns 1 - value (Cycles' absorption node takes a colour and absorbs 1 - colour).
  ccl::ShaderOutput *coefficient(HdMaterialNode2 const &n, char const *name, bool complement, bool &zero)
  {
    zero = false;
    auto math = [&](ccl::ShaderOutput *in, GfVec3f const &constant) {
      auto *sub = _graph->create_node<ccl::VectorMathNode>();
      sub->set_math_type(ccl::NODE_VECTOR_MATH_SUBTRACT);
      sub->input("Vector1")->set(ccl::make_float3(1.f, 1.f, 1.f));
      if (in) {
        _graph->connect(in, sub->input("Vector2"));
      }
      else {
        sub->input("Vector2")->set(ccl::make_float3(constant[0], constant[1], constant[2]));
      }
      return sub->output("Vector");
    };
    ccl::ShaderOutput *linkedOut = nullptr;
    auto connection = n.inputConnections.find(TfToken(name));
    if (connection != n.inputConnections.end() && !connection->second.empty()) {
      HdMaterialConnection2 const &c = connection->second.front();
      linkedOut = output(c.upstreamNode, c.upstreamOutputName);
    }
    const GfVec3f value = param<GfVec3f>(n, name, GfVec3f(0.f));
    if (!linkedOut && value == GfVec3f(0.f)) {
      zero = true;
      return nullptr;
    }
    if (complement) {
      return math(linkedOut, value);
    }
    if (linkedOut) {
      return linkedOut;
    }
    auto *constant = _graph->create_node<ccl::VectorMathNode>();  // colour -> output socket
    constant->set_math_type(ccl::NODE_VECTOR_MATH_ADD);
    constant->input("Vector1")->set(ccl::make_float3(value[0], value[1], value[2]));
    constant->input("Vector2")->set(ccl::make_float3(0.f, 0.f, 0.f));
    return constant->output("Vector");
  }

  ccl::ShaderOutput *addClosures(ccl::ShaderOutput *a, ccl::ShaderOutput *b)
  {
    if (!a || !b) {
      return a ? a : b;
    }
    auto *add = _graph->create_node<ccl::AddClosureNode>();
    _graph->connect(a, add->input("Closure1"));
    _graph->connect(b, add->input("Closure2"));
    return add->output("Closure");
  }

  /// Value of the float input `name` when it is a constant or a short chain of constant maths (the pyro shader builds
  /// `secondarymix` as a multiply of two interface values); false when it depends on something that varies.
  bool foldFloat(HdMaterialNode2 const &n, char const *name, float *value, int depth = 0) const
  {
    auto connection = n.inputConnections.find(TfToken(name));
    if (connection == n.inputConnections.end() || connection->second.empty()) {
      auto it = n.parameters.find(TfToken(name));
      if (it == n.parameters.end()) {
        return false;
      }
      VtValue f = VtValue::Cast<float>(it->second);
      if (f.IsEmpty()) {
        return false;
      }
      *value = f.UncheckedGet<float>();
      return true;
    }
    HdMaterialNode2 const *up = find(connection->second.front().upstreamNode);
    if (!up || depth > 4) {
      return false;
    }
    const std::string id = up->nodeTypeId.GetString();
    float a = 0.f, b = 0.f;
    if (id == "ND_multiply_float" || id == "ND_add_float") {
      float defA = id == "ND_multiply_float" ? 0.f : 0.f;
      auto get = [&](char const *key, float fallback, float *out) {
        if (up->inputConnections.count(TfToken(key)) || up->parameters.count(TfToken(key))) {
          return foldFloat(*up, key, out, depth + 1);
        }
        *out = fallback;
        return true;
      };
      if (!get("in1", defA, &a) || !get("in2", id == "ND_multiply_float" ? 1.f : 0.f, &b)) {
        return false;
      }
      *value = id == "ND_multiply_float" ? a * b : a + b;
      return true;
    }
    if (id.rfind("ND_convert_", 0) == 0) {
      return foldFloat(*up, "in", value, depth + 1);
    }
    return false;
  }

  /// Absorption / scattering / emission coefficients as Cycles volume closures. Karma's kma_volume
  /// and the MaterialX vdf/volume nodes give absolute coefficients; the volume density comes from
  /// the nodes linked into them (e.g. a geompropvalue of the density field).
  ccl::ShaderOutput *volumeClosures(HdMaterialNode2 const &n,
                                    char const *absorption,
                                    char const *scattering,
                                    char const *emission,
                                    char const *anisotropy,
                                    bool modifiers = false)
  {
    ccl::ShaderOutput *result = nullptr;
    bool zero;
    // kma_volume's modifiers act from the start level on, k = level - start + 1 times (level 0 = the camera ray). Karma
    // counts a shadow ray at the level of the point it leaves, Cycles' Ray Depth one more, hence level = Ray Depth - Is
    // Shadow Ray (a volume-only path counts only its scatterings). Measured against Karma 22 (M05_extinction_modifier):
    // - `extinctionmodifier` m scales the extinction by exp(-m k): a camera ray with start 0 sees 0.60 / 0.37 / 0.14 of the
    //   optical depth at m = 0.5 / 1 / 2, and start 1 leaves the camera ray and its shadow rays alone.
    // - `contributionmodifier` c scales the albedo of every scattering from the start level on by c, so light scattered at
    //   level k carries c^k (an albedo of c^k at each level would compound to c^(k(k+1)/2): measured against Karma 22 at
    //   volume limits 1 to 3, c = 0.5 to 2). The extinction stays what it was: the difference becomes absorption, negative
    //   for c above 1 (Karma 22 brightens a slab 1.5 and 2 times at c = 1.5 and 2, volume limit 2).
    // Both can vary per point (a linked input that is not a constant chain).
    float contribution = 1.f, extinctionModifier = 0.f;
    ccl::ShaderOutput *contributionLinked = nullptr, *extinctionLinked = nullptr;
    if (modifiers && !foldFloat(n, "contributionmodifier", &contribution)) {
      contribution = 1.f;
      contributionLinked = linkedOutput(n, "contributionmodifier");
    }
    if (modifiers && !foldFloat(n, "extinctionmodifier", &extinctionModifier)) {
      extinctionModifier = 0.f;
      extinctionLinked = linkedOutput(n, "extinctionmodifier");
    }
    const int startLevel = modifiers ? std::max(param<int>(n, "modifierstartlevel", 1), 0) : 1;
    ccl::ShaderOutput *extinctionScale = nullptr, *albedoScale = nullptr;
    if (contribution != 1.f || contributionLinked || extinctionModifier != 0.f || extinctionLinked) {
      auto *path = _graph->create_node<ccl::LightPathNode>();
      ccl::ShaderOutput *level = math(ccl::NODE_MATH_SUBTRACT, path->output("Ray Depth"), path->output("Is Shadow Ray"));
      ccl::ShaderOutput *k = math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_SUBTRACT, level, fconst(float(startLevel - 1))), fconst(0.f));
      if (contribution != 1.f || contributionLinked) {
        ccl::ShaderOutput *c = contributionLinked ? math(ccl::NODE_MATH_MAXIMUM, contributionLinked, fconst(0.f))
                                                  : fconst(std::max(contribution, 0.f));
        albedoScale = math(ccl::NODE_MATH_POWER, c, math(ccl::NODE_MATH_MINIMUM, k, fconst(1.f)));
      }
      _volumeModifiers = true;
      if (extinctionModifier != 0.f || extinctionLinked) {
        ccl::ShaderOutput *m = extinctionLinked ? math(ccl::NODE_MATH_MULTIPLY, extinctionLinked, fconst(-1.f))
                                                : fconst(-extinctionModifier);
        extinctionScale = math(ccl::NODE_MATH_EXPONENT, math(ccl::NODE_MATH_MULTIPLY, k, m));
      }
    }
    auto scaleDensity = [&](ccl::ShaderNode *node, ccl::ShaderOutput *by) {
      node->input("Density")->set(1.f);
      if (by) {
        _graph->connect(by, node->input("Density"));
      }
    };
    if (absorption) {
      if (ccl::ShaderOutput *color = coefficient(n, absorption, true, zero)) {
        auto *node = _graph->create_node<ccl::AbsorptionVolumeNode>();
        scaleDensity(node, extinctionScale);
        _graph->connect(color, node->input("Color"));
        result = addClosures(result, node->output("Volume"));
      }
    }
    if (scattering) {
      if (ccl::ShaderOutput *color = coefficient(n, scattering, false, zero)) {
        float mix = 0.f;
        if (modifiers && !foldFloat(n, "secondarymix", &mix)) {
          mix = 0.f;  // something that varies per point: not mapped
        }
        mix = std::min(std::max(mix, 0.f), 1.f);
        // the second lobe of the phase function takes `mix` of the scattering, the first the rest
        for (int lobe = 0; lobe < (mix > 0.f ? 2 : 1); lobe++) {
          if (lobe == 1 && mix >= 1.f) {
            continue;
          }
          const float share = mix > 0.f ? (lobe == 0 ? 1.f - mix : mix) : 1.f;
          ccl::ShaderOutput *lobeColor = color;
          if (share != 1.f) {
            lobeColor = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, color, vconst(GfVec3f(share)));
          }
          ccl::ShaderOutput *scatterColor = albedoScale ? vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, lobeColor, combine(albedoScale, albedoScale, albedoScale)) : lobeColor;
          auto *node = _graph->create_node<ccl::ScatterVolumeNode>();
          scaleDensity(node, extinctionScale);
          _graph->connect(scatterColor, node->input("Color"));
          if (lobe == 0) {
            input(node, "Anisotropy", n, anisotropy, VtValue(0.f));
          }
          else {
            input(node, "Anisotropy", n, "secondaryanisotropy", VtValue(0.f));
          }
          result = addClosures(result, node->output("Volume"));
        }
        if (albedoScale) {  // extinction stays: the scattering lost (or gained, negative) to the albedo factor becomes absorption
          ccl::ShaderOutput *drop = math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), albedoScale);
          ccl::ShaderOutput *lostColor = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, color, combine(drop, drop, drop));
          auto *node = _graph->create_node<ccl::AbsorptionVolumeNode>();
          scaleDensity(node, extinctionScale);
          _graph->connect(vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, vconst(GfVec3f(1.f)), lostColor), node->input("Color"));
          result = addClosures(result, node->output("Volume"));
        }
      }
    }
    if (emission) {
      if (ccl::ShaderOutput *color = coefficient(n, emission, false, zero)) {
        auto *node = _graph->create_node<ccl::EmissionNode>();
        node->input("Strength")->set(1.f);
        _graph->connect(color, node->input("Color"));
        result = addClosures(result, node->output("Emission"));
      }
    }
    return result;
  }

  /// Karma AOV 2.0 nodes arrive as inputs `aov:<name>` of the shader on the terminal (kma_volume for the pyro shader's
  /// aov_fire and aov_scatter, the surface shader of a Karma Material Builder): AOV Output nodes of the volume (core patch
  /// 0014) or surface shader, which write the value composited by opacity along the camera ray, as Karma does (core patch
  /// 0017). Both sockets are linked; Cycles keeps the one that matches the pass (colour or value). Karma reads only these
  /// inputs: the Material's own outputs of the same names (in the universal context) write nothing there.
  void aovs(HdMaterialNode2 const &n, bool volume)
  {
    std::set<std::string> names;
    for (auto const &c : n.inputConnections) {
      names.insert(c.first.GetString());
    }
    for (auto const &p : n.parameters) {
      names.insert(p.first.GetString());
    }
    for (std::string const &name : names) {
      if (name.compare(0, 4, "aov:") != 0 || name.size() == 4) {
        continue;
      }
      auto *aov = _graph->create_node<ccl::OutputAOVNode>();
      aov->set_name(ccl::ustring(AovSpec::shaderPassName(AovSpec::ShaderKind::Material, name.substr(4))));
      aov->set_volume(volume);
      aov->set_composite(true);  // composited by opacity, as Karma (core patch 0017)
      input(aov, "Color", n, name.c_str(), VtValue(GfVec3f(0.f)));
      input(aov, "Value", n, name.c_str(), VtValue(0.f));
    }
  }

  /// Output of the volume-related node `id` (a closure), or null if it is not one.
  ccl::ShaderOutput *volumeNodeOutput(std::string const &id, HdMaterialNode2 const &n)
  {
    if (id == "kma_volume") {
      aovs(n, true);
      return volumeClosures(n, "absorption", "scattering", "emission", "anisotropy", true);
    }
    if (id == "ND_absorption_vdf") {
      return volumeClosures(n, "absorption", nullptr, nullptr, nullptr);
    }
    if (id == "ND_anisotropic_vdf") {
      return volumeClosures(n, "absorption", "scattering", nullptr, "anisotropy");
    }
    if (id == "ND_uniform_edf") {
      return volumeClosures(n, nullptr, nullptr, "color", nullptr);
    }
    if (id == "ND_volume") {
      auto closure = [&](char const *name) -> ccl::ShaderOutput * {
        auto connection = n.inputConnections.find(TfToken(name));
        if (connection == n.inputConnections.end() || connection->second.empty()) {
          return nullptr;
        }
        HdMaterialConnection2 const &c = connection->second.front();
        return output(c.upstreamNode, c.upstreamOutputName);
      };
      return addClosures(closure("vdf"), closure("edf"));
    }
    return nullptr;
  }

  /// Closure nodes are returned through a pass-through node so output() can name their socket.
  ccl::ShaderNode *volumeNode(std::string const &id, HdMaterialNode2 const &n)
  {
    ccl::ShaderOutput *closure = volumeNodeOutput(id, n);
    if (!closure) {
      if (id == "kma_volume" || id == "ND_absorption_vdf" || id == "ND_anisotropic_vdf" ||
          id == "ND_uniform_edf" || id == "ND_volume")
      {
        // Zero coefficients: an empty volume (a zero-density absorption)
        auto *empty = _graph->create_node<ccl::AbsorptionVolumeNode>();
        empty->input("Density")->set(0.f);
        _pendingOutput = "Volume";
        return empty;
      }
      return nullptr;
    }
    _pendingOutput = closure->name().c_str();
    return closure->parent;
  }


  struct ImageOutputs {
    ccl::ShaderOutput *color = nullptr;
    ccl::SeparateColorNode *separate = nullptr;
  };

  HdMaterialNode2 const *find(SdfPath const &path) const
  {
    auto it = _network.nodes.find(path);
    if (it != _network.nodes.end()) {
      return &it->second;
    }
    auto extra = _overlay.find(path);  // inner nodes of expanded MaterialX node graphs
    return extra == _overlay.end() ? nullptr : &extra->second;
  }

  template<typename T> static T param(HdMaterialNode2 const &n, char const *name, T fallback)
  {
    auto it = n.parameters.find(TfToken(name));
    if (it == n.parameters.end()) {
      return fallback;
    }
    return VtValue::Cast<T>(it->second).GetWithDefault(fallback);
  }

  static void set(ccl::ShaderNode *node, char const *socket, VtValue const &value)
  {
    ccl::ShaderInput *in = node->input(socket);  // looked up by display name ("Base Color")
    if (!in) {
      return;
    }
    const ccl::SocketType *type = &in->socket_type;
    // Node::set() writes the C++ type it is given, so it must match the socket: a mismatched
    // authored value (a colour on a float input and so on) would overrun the member
    const bool isFloat = type->type == ccl::SocketType::FLOAT;
    const bool isVector = type->type == ccl::SocketType::COLOR || type->type == ccl::SocketType::VECTOR ||
                          type->type == ccl::SocketType::POINT || type->type == ccl::SocketType::NORMAL;
    if (!isFloat && !isVector) {
      return;
    }
    float v[3];
    if (value.IsHolding<GfVec3f>()) {
      GfVec3f const &a = value.UncheckedGet<GfVec3f>();
      v[0] = a[0], v[1] = a[1], v[2] = a[2];
      if (isFloat) {
        v[0] = (a[0] + a[1] + a[2]) / 3.f;
      }
    }
    else if (value.IsHolding<GfVec2f>()) {
      GfVec2f const &a = value.UncheckedGet<GfVec2f>();
      v[0] = a[0], v[1] = a[1], v[2] = 0.f;
    }
    else if (value.IsHolding<GfVec4f>()) {  // color4 and vector4 inputs
      GfVec4f const &a = value.UncheckedGet<GfVec4f>();
      v[0] = a[0], v[1] = a[1], v[2] = a[2];
    }
    else if (VtValue f = VtValue::Cast<float>(value); !f.IsEmpty()) {
      v[0] = v[1] = v[2] = f.UncheckedGet<float>();
    }
    else {
      return;
    }
    if (isFloat) {
      node->set(*type, v[0]);
    }
    else {
      node->set(*type, ccl::make_float3(v[0], v[1], v[2]));
    }
  }

  /// Sets `socket` from the node parameter, or links it if the parameter is connected.
  bool input(ccl::ShaderNode *dst,
             char const *socket,
             HdMaterialNode2 const &n,
             char const *name,
             VtValue fallback = VtValue())
  {
    auto connection = n.inputConnections.find(TfToken(name));
    if (connection != n.inputConnections.end() && !connection->second.empty()) {
      HdMaterialConnection2 const &c = connection->second.front();
      if (ccl::ShaderOutput *out = output(c.upstreamNode, c.upstreamOutputName)) {
        _graph->connect(out, dst->input(socket));
        return true;
      }
    }
    auto value = n.parameters.find(TfToken(name));
    set(dst, socket, value != n.parameters.end() ? value->second : fallback);
    return false;
  }

  ccl::ShaderOutput *output(SdfPath const &path, TfToken const &outputName)
  {
    HdMaterialNode2 const *n = find(path);
    if (!n) {
      return nullptr;
    }
    auto built = _built.find(path);
    ccl::ShaderNode *node;
    if (built != _built.end()) {
      node = built->second;
    }
    else {
      _built[path] = nullptr;  // a network that loops back on itself ends here instead of recursing
      node = create(path, *n);
      _built[path] = node;
      if (node && _pendingOutput) {
        _outputNames[path] = _pendingOutput;
      }
      if (node && !_curNamed.empty()) {
        _namedOutputs[path] = std::move(_curNamed);
      }
      _curNamed.clear();
      _pendingOutput = nullptr;
    }
    if (!node) {
      return nullptr;
    }

    const std::string name = outputName.GetString();
    auto named = _namedOutputs.find(path);
    if (named != _namedOutputs.end()) {  // nodes with several MaterialX outputs (separate3 ...)
      auto it = named->second.find(name);
      if (it != named->second.end()) {
        return it->second;
      }
    }
    auto fixed = _outputNames.find(path);
    if (fixed != _outputNames.end()) {
      return node->output(fixed->second.c_str());
    }
    if (_oslNodes.count(path)) {
      return oslOutput(node, name);
    }
    if (cyclesNodes::isCyclesId(n->nodeTypeId.GetString())) {  // native Cycles node: the output is the socket of that name
      return cyclesNodes::output(node, outputName);
    }
    const TfToken typeId(canonicalId(n->nodeTypeId.GetString()));
    if (typeId == TfToken("UsdUVTexture")) {
      ImageOutputs &image = _images[path];
      if (name == "rgb" || name == "rgba") {
        return image.color;
      }
      if (name == "a") {
        return node->output("Alpha");
      }
      // Single channels come out of a Separate Color node fed by the image colour
      if (!image.separate) {
        image.separate = _graph->create_node<ccl::SeparateColorNode>();
        _graph->connect(image.color, image.separate->input("Color"));
      }
      return image.separate->output(name == "r" ? "Red" : name == "g" ? "Green" : "Blue");
    }
    if (typeId == TfToken("UsdPreviewSurface") || typeId == TfToken("ND_standard_surface_surfaceshader") ||
        typeId == TfToken("ND_open_pbr_surface_surfaceshader") || typeId == TfToken("ND_gltf_pbr_surfaceshader") ||
        typeId == TfToken("ND_disney_bsdf_2015_surface") || typeId == TfToken("ND_disney_brdf_2012_surface"))
    {
      return node->output("BSDF");
    }
    if (typeId == TfToken("UsdPrimvarReader_float2")) {
      return node->output("UV");
    }
    if (typeId == TfToken("UsdTransform2d")) {
      return node->output("Vector");
    }
    if (typeId == TfToken("UsdPrimvarReader_float")) {
      return node->output("Fac");
    }
    // other primvar readers
    return node->output(name == "result" ? "Vector" : name.c_str());
  }

  ccl::ShaderNode *create(SdfPath const &path, HdMaterialNode2 const &n)
  {
    if (auto source = _oslSources.find(path); source != _oslSources.end()) {
      return oslSource(path, n, source->second);
    }
    const std::string id = canonicalId(n.nodeTypeId.GetString());
    if (cyclesNodes::isCyclesId(id)) {  // info:id "cycles:<node type>": built directly (cyclesNodes.cpp)
      return cyclesNodes::create(id, n, _graph, {[this](HdMaterialConnection2 const &c) { return output(c.upstreamNode, c.upstreamOutputName); },
                                                 setTextureFile});
    }
    if (id == "UsdPreviewSurface") {
      return previewSurface(n);
    }
    if (id == "UsdUVTexture") {
      return uvTexture(path, n);
    }
    if (id == "ND_standard_surface_surfaceshader") {
      return standardSurface(n);
    }
    if (id == "ND_open_pbr_surface_surfaceshader") {
      return openPbr(n);
    }
    if (id == "ND_gltf_pbr_surfaceshader") {
      return gltfPbr(n);
    }
    if (id == "ND_disney_bsdf_2015_surface" || id == "ND_disney_brdf_2012_surface") {
      return disney(n, id == "ND_disney_bsdf_2015_surface");
    }
    if (ccl::ShaderNode *node = hairNode(id, n)) {
      return node;
    }
    if (ccl::ShaderNode *node = volumeNode(id, n)) {
      return node;
    }
    if (id.rfind("kma_", 0) == 0 || id == "ND_kma_camerafalloff") {
      if (ccl::ShaderNode *node = karmaNode(id, n)) {
        return node;
      }
    }
    if (id.rfind("ND_", 0) == 0) {
      if (ccl::ShaderNode *node = materialx(id, n)) {
        return node;
      }
    }
    if (id == "UsdPrimvarReader_float2") {
      auto *uv = _graph->create_node<ccl::UVMapNode>();
      uv->set_attribute(ccl::ustring(param<std::string>(n, "varname", "st")));
      return uv;
    }
    if (id.rfind("UsdPrimvarReader_", 0) == 0) {
      auto *attribute = _graph->create_node<ccl::AttributeNode>();
      attribute->set_attribute(ccl::ustring(param<std::string>(n, "varname", "")));
      return attribute;
    }
    if (id == "UsdTransform2d") {
      auto *mapping = _graph->create_node<ccl::MappingNode>();
      mapping->set_mapping_type(ccl::NODE_MAPPING_TYPE_POINT);
      const float degrees = param<float>(n, "rotation", 0.f);
      const GfVec2f scale = param<GfVec2f>(n, "scale", GfVec2f(1.f));
      const GfVec2f translation = param<GfVec2f>(n, "translation", GfVec2f(0.f));
      mapping->input("Rotation")->set(ccl::make_float3(0.f, 0.f, degrees * float(M_PI) / 180.f));
      mapping->input("Scale")->set(ccl::make_float3(scale[0], scale[1], 1.f));
      mapping->input("Location")->set(ccl::make_float3(translation[0], translation[1], 0.f));
      input(mapping, "Vector", n, "in");
      return mapping;
    }
    if (id.rfind("ND_", 0) == 0) {
      if (ccl::ShaderNode *node = expandNodeGraph(path, id, n)) {
        return node;
      }
      if (ccl::ShaderNode *node = generatedOsl(path, id, n)) {
        return node;
      }
    }
    if (_reported.insert(id).second) {
      TF_WARN("Unsupported material node type '%s' (using defaults)", id.c_str());
    }
    return nullptr;
  }

  /// Cycles' node shaders test `attribute == ""`, which is false for an unset string: ustring() is not ustring(""). An unset UV map
  /// would then read nothing (Blender always sets these sockets). SVM tests empty(), which is true for both.
  void emptyStringsForOsl()
  {
    if (!oslShader::active(_scene)) {
      return;
    }
    for (ccl::ShaderNode *node : _graph->nodes) {
      for (ccl::SocketType const &socket : node->type->inputs) {
        if (socket.type == ccl::SocketType::STRING && node->get_string(socket).c_str() == nullptr) {
          node->set(socket, ccl::ustring(""));
        }
      }
    }
  }

  /// A node for an OSL shader: its parameters are sockets of the same name.
  ccl::ShaderNode *oslSource(SdfPath const &path, HdMaterialNode2 const &n, oslShader::Source const &source)
  {
    const std::string what = source.file.empty() ? path.GetString() : source.file;
    if (!oslShader::active(_scene)) {
      if (_reported.insert(what).second) {
        std::fprintf(stderr, "hdHouCycles: warning: OSL shader '%s' needs cycles:shading_system osl and a build with OSL, using defaults\n", what.c_str());
      }
      return nullptr;
    }
    ccl::ShaderNode *node = oslShader::create(_scene, _graph, source);
    if (!node) {
      std::fprintf(stderr, "hdHouCycles: warning: OSL shader '%s' could not be loaded, using defaults\n", what.c_str());
      return nullptr;
    }
    _oslNodes.insert(path);
    oslInputs(node, n);
    return node;
  }

  /// A MaterialX definition with no Cycles equivalent, through MaterialXGenOsl. Only when the scene already shades with OSL.
  ccl::ShaderNode *generatedOsl(SdfPath const &path, std::string const &id, HdMaterialNode2 const &n)
  {
    if (!oslShader::active(_scene)) {
      return nullptr;
    }
    mtlxGraph::GeneratedOsl const *generated = mtlxGraph::generateOsl(id);
    if (!generated) {
      return nullptr;
    }
    oslShader::Source source;
    source.code = generated->code;
    source.includePath = generated->includePath;
    ccl::ShaderNode *node = oslShader::create(_scene, _graph, source);
    if (!node) {
      return nullptr;
    }
    _oslNodes.insert(path);
    oslInputs(node, n, &generated->sockets);
    return node;
  }

  /// The value of a socket from the parameter of its name. A struct parameter (vector2, color4) has a socket per field,
  /// `in.x`, `in.rgb`, while USD has one input `in`.
  void oslInputs(ccl::ShaderNode *node, HdMaterialNode2 const &n, std::vector<mtlxGraph::GeneratedOsl::Socket> const *generated = nullptr)
  {
    for (ccl::ShaderInput *in : node->inputs) {
      const std::string socket = in->name().string();
      const size_t dot = socket.find('.');
      const std::string base = socket.substr(0, dot);
      std::string name = base, geomProp;
      if (generated) {
        for (mtlxGraph::GeneratedOsl::Socket const &s : *generated) {
          if (s.socket == base) {
            name = s.input;
            geomProp = s.defaultGeomProp;
          }
        }
      }
      auto connection = n.inputConnections.find(TfToken(name));
      const bool connected = connection != n.inputConnections.end() && !connection->second.empty();
      auto value = n.parameters.find(TfToken(name));
      if (dot == std::string::npos) {
        if (!input(node, socket.c_str(), n, name.c_str()) && value != n.parameters.end()) {
          setOther(node, in, value->second);
        }
        continue;
      }
      const std::string field = socket.substr(dot + 1);
      if (connected) {
        HdMaterialConnection2 const &c = connection->second.front();
        if (ccl::ShaderOutput *out = oslField(output(c.upstreamNode, c.upstreamOutputName), c, field)) {
          _graph->connect(out, in);
        }
        else if (field == "a") {  // a native colour is opaque, unless it is a constant whose alpha is there to read
          HdMaterialNode2 const *upstream = find(c.upstreamNode);
          const GfVec4f constant = upstream ? param<GfVec4f>(*upstream, "value", GfVec4f(0.f, 0.f, 0.f, 1.f)) : GfVec4f(0.f, 0.f, 0.f, 1.f);
          node->set(in->socket_type, constant[3]);
        }
        continue;
      }
      if (value == n.parameters.end()) {
        // Unauthored texcoord: OSL's {u, v} are the surface's own parameters in Cycles, not the UV map the input means
        if (geomProp == "UV0") {
          if (!_defaultUv) {
            _defaultUv = _graph->create_node<ccl::UVMapNode>()->output("UV");
          }
          auto *separate = _graph->create_node<ccl::SeparateXYZNode>();
          _graph->connect(_defaultUv, separate->input("Vector"));
          _graph->connect(separate->output(field == "x" ? "X" : "Y"), in);
        }
        continue;
      }
      float v[4] = {0.f, 0.f, 0.f, 1.f};
      if (value->second.IsHolding<GfVec2f>()) {
        GfVec2f const &a = value->second.UncheckedGet<GfVec2f>();
        v[0] = a[0], v[1] = a[1];
      }
      else if (value->second.IsHolding<GfVec3f>()) {
        GfVec3f const &a = value->second.UncheckedGet<GfVec3f>();
        v[0] = a[0], v[1] = a[1], v[2] = a[2];
      }
      else if (value->second.IsHolding<GfVec4f>()) {
        GfVec4f const &a = value->second.UncheckedGet<GfVec4f>();
        v[0] = a[0], v[1] = a[1], v[2] = a[2], v[3] = a[3];
      }
      else {
        continue;
      }
      if (field == "rgb") {
        node->set(in->socket_type, ccl::make_float3(v[0], v[1], v[2]));
      }
      else {
        node->set(in->socket_type, v[field == "x" || field == "r" ? 0 : field == "y" || field == "g" ? 1 : field == "z" || field == "b" ? 2 : 3]);
      }
    }
  }

  /// What feeds the field `field` of a struct socket: the same field of an upstream OSL struct, or a part of a native output.
  /// Most native nodes have no alpha to give (an image does): null for `a` there.
  ccl::ShaderOutput *oslField(ccl::ShaderOutput *whole, HdMaterialConnection2 const &c, std::string const &field)
  {
    auto built = _built.find(c.upstreamNode);
    if (built != _built.end() && built->second) {
      if (_oslNodes.count(c.upstreamNode)) {
        const std::string name = c.upstreamOutputName.GetString() + "." + field;
        if (ccl::ShaderOutput *same = built->second->output(name.c_str())) {
          return same;
        }
      }
      else if (field == "a") {
        return built->second->output("Alpha");
      }
    }
    if (field == "a") {
      return nullptr;
    }
    if (!whole || field == "rgb") {
      return whole;
    }
    if (field != "x" && field != "y" && field != "z") {
      return nullptr;
    }
    auto *separate = _graph->create_node<ccl::SeparateXYZNode>();
    _graph->connect(whole, separate->input("Vector"));
    return separate->output(field == "x" ? "X" : field == "y" ? "Y" : "Z");
  }

  /// An output of an OSL node by name. A terminal asks for `surface` or `out` whatever the shader calls its output, so that means
  /// its first closure output, then its first output. A struct output (vector2, color4) has a socket per field.
  ccl::ShaderOutput *oslOutput(ccl::ShaderNode *node, std::string const &name)
  {
    if (ccl::ShaderOutput *out = node->output(name.c_str())) {
      return out;
    }
    if (ccl::ShaderOutput *rgb = node->output((name + ".rgb").c_str())) {
      return rgb;
    }
    if (ccl::ShaderOutput *x = node->output((name + ".x").c_str())) {
      auto *combine = _graph->create_node<ccl::CombineXYZNode>();
      _graph->connect(x, combine->input("X"));
      if (ccl::ShaderOutput *y = node->output((name + ".y").c_str())) {
        _graph->connect(y, combine->input("Y"));
      }
      if (ccl::ShaderOutput *z = node->output((name + ".z").c_str())) {
        _graph->connect(z, combine->input("Z"));
      }
      return combine->output("Vector");
    }
    for (ccl::ShaderOutput *out : node->outputs) {
      if (out->type() == ccl::SocketType::CLOSURE) {
        return out;
      }
    }
    return node->outputs.empty() ? nullptr : node->outputs[0];
  }

  /// The socket types set() leaves alone, which only OSL shaders have with authored values.
  static void setOther(ccl::ShaderNode *node, ccl::ShaderInput *in, VtValue const &value)
  {
    if (in->type() == ccl::SocketType::INT) {
      if (VtValue i = VtValue::Cast<int>(value); !i.IsEmpty()) {
        node->set(in->socket_type, i.UncheckedGet<int>());
      }
    }
    else if (in->type() == ccl::SocketType::STRING) {
      std::string text;
      if (value.IsHolding<std::string>()) {
        text = value.UncheckedGet<std::string>();
      }
      else if (value.IsHolding<TfToken>()) {
        text = value.UncheckedGet<TfToken>().GetString();
      }
      else if (value.IsHolding<SdfAssetPath>()) {
        SdfAssetPath const &asset = value.UncheckedGet<SdfAssetPath>();
        text = asset.GetResolvedPath().empty() ? asset.GetAssetPath() : asset.GetResolvedPath();
      }
      node->set(in->socket_type, ccl::ustring(text));
    }
  }

  /// weight * colour: folded into the colour socket (a multiply node if either side is linked)
  void weighted(ccl::ShaderNode *dst,
                char const *socket,
                HdMaterialNode2 const &n,
                char const *weight,
                char const *color,
                GfVec3f defaultColor)
  {
    const bool weightLinked = linked(n, weight);
    const bool colorLinked = linked(n, color);
    const float w = param<float>(n, weight, 1.f);
    if (!weightLinked && w == 1.f) {
      input(dst, socket, n, color, VtValue(defaultColor));
      return;
    }
    if (!weightLinked && !colorLinked) {
      set(dst, socket, VtValue(param<GfVec3f>(n, color, defaultColor) * w));
      return;
    }
    auto *math = _graph->create_node<ccl::VectorMathNode>();
    math->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
    if (colorLinked) {
      input(math, "Vector1", n, color);
    }
    else {
      math->input("Vector1")->set(ccl::make_float3(defaultColor[0], defaultColor[1], defaultColor[2]));
      set(math, "Vector1", VtValue(param<GfVec3f>(n, color, defaultColor)));
    }
    auto *scale = _graph->create_node<ccl::MathNode>();
    scale->set_math_type(ccl::NODE_MATH_ADD);
    scale->set_value2(0.f);
    input(scale, "Value1", n, weight, VtValue(1.f));
    auto *combine = _graph->create_node<ccl::CombineColorNode>();  // weight -> grey vector
    _graph->connect(scale->output("Value"), combine->input("Red"));
    _graph->connect(scale->output("Value"), combine->input("Green"));
    _graph->connect(scale->output("Value"), combine->input("Blue"));
    _graph->connect(combine->output("Color"), math->input("Vector2"));
    _graph->connect(math->output("Vector"), dst->input(socket));
  }

  bool linked(HdMaterialNode2 const &n, char const *name) const
  {
    auto it = n.inputConnections.find(TfToken(name));
    return it != n.inputConnections.end() && !it->second.empty();
  }

  /// Cycles' transmission takes its colour from the Base Color. MaterialX has a colour of its own: the
  /// base colour is blended towards it as the transmission grows (exact at 0 and 1).
  void tintTransmission(ccl::PrincipledBsdfNode *bsdf,
                        HdMaterialNode2 const &n,
                        char const *weightName,
                        char const *colorName)
  {
    // also with the default white transmission colour: a dark or coloured base colour must not tint (or blacken) what is
    // seen through the surface, Karma's transmission takes only transmission_color
    if (!linked(n, weightName) && param<float>(n, weightName, 0.f) <= 0.f) {
      return;
    }
    ccl::ShaderInput *in = bsdf->input("Base Color");
    Out base;
    if (in->link) {
      base = in->link;
      _graph->disconnect(in);
    }
    else {
      const ccl::float3 c = bsdf->get_base_color();
      base = vconst(GfVec3f(c.x, c.y, c.z));
    }
    auto *mix = _graph->create_node<ccl::MixColorNode>();
    _graph->connect(source(n, weightName, VtValue(0.f)), mix->input("Factor"));
    _graph->connect(base, mix->input("A"));
    _graph->connect(source(n, colorName, VtValue(GfVec3f(1.f))), mix->input("B"));
    _graph->connect(mix->output("Result"), in);
  }

  ccl::ShaderNode *standardSurface(HdMaterialNode2 const &n)
  {
    auto *bsdf = _graph->create_node<ccl::PrincipledBsdfNode>();
    const GfVec3f white(1.f);

    weighted(bsdf, "Base Color", n, "base", "base_color", GfVec3f(0.8f));
    tintTransmission(bsdf, n, "transmission", "transmission_color");
    input(bsdf, "Diffuse Roughness", n, "diffuse_roughness", VtValue(0.f));
    input(bsdf, "Metallic", n, "metalness", VtValue(0.f));
    input(bsdf, "Roughness", n, "specular_roughness", VtValue(0.2f));
    input(bsdf, "IOR", n, "specular_IOR", VtValue(1.5f));
    input(bsdf, "Specular Tint", n, "specular_color", VtValue(white));
    input(bsdf, "Anisotropic", n, "specular_anisotropy", VtValue(0.f));
    input(bsdf, "Anisotropic Rotation", n, "specular_rotation", VtValue(0.f));
    if (linked(n, "specular")) {
      input(bsdf, "Specular IOR Level", n, "specular");  // weight 1 is level 0.5 in Principled
    }
    else {
      bsdf->input("Specular IOR Level")->set(0.5f * param<float>(n, "specular", 1.f));
    }
    input(bsdf, "Transmission Weight", n, "transmission", VtValue(0.f));
    input(bsdf, "Subsurface Weight", n, "subsurface", VtValue(0.f));
    input(bsdf, "Subsurface Radius", n, "subsurface_radius", VtValue(white));
    input(bsdf, "Subsurface Scale", n, "subsurface_scale", VtValue(1.f));
    input(bsdf, "Subsurface Anisotropy", n, "subsurface_anisotropy", VtValue(0.f));
    input(bsdf, "Sheen Weight", n, "sheen", VtValue(0.f));
    input(bsdf, "Sheen Tint", n, "sheen_color", VtValue(white));
    input(bsdf, "Sheen Roughness", n, "sheen_roughness", VtValue(0.3f));
    input(bsdf, "Coat Weight", n, "coat", VtValue(0.f));
    input(bsdf, "Coat Tint", n, "coat_color", VtValue(white));
    input(bsdf, "Coat Roughness", n, "coat_roughness", VtValue(0.1f));
    input(bsdf, "Coat IOR", n, "coat_IOR", VtValue(1.5f));
    input(bsdf, "Emission Color", n, "emission_color", VtValue(white));
    input(bsdf, "Emission Strength", n, "emission", VtValue(0.f));
    input(bsdf, "Thin Film Thickness", n, "thin_film_thickness", VtValue(0.f));
    input(bsdf, "Thin Film IOR", n, "thin_film_IOR", VtValue(1.5f));

    // opacity is a colour in MaterialX, alpha a float in Cycles: use its luminance
    if (linked(n, "opacity")) {
      auto *bw = _graph->create_node<ccl::RGBToBWNode>();
      input(bw, "Color", n, "opacity");
      _graph->connect(bw->output("Val"), bsdf->input("Alpha"));
    }
    else {
      const GfVec3f o = param<GfVec3f>(n, "opacity", white);
      bsdf->input("Alpha")->set(0.2126f * o[0] + 0.7152f * o[1] + 0.0722f * o[2]);
    }
    input(bsdf, "Normal", n, "normal");
    input(bsdf, "Coat Normal", n, "coat_normal");
    return bsdf;
  }

  /// "ND_multiply_color3FA" -> ("multiply", "color3", true)
  struct NodeDef {
    std::string op, type;
    bool floatArg = false;
  };
  static NodeDef parseNodeDef(std::string const &id)
  {
    NodeDef def;
    std::string rest = id.substr(3);
    const size_t cut = rest.rfind('_');
    if (cut == std::string::npos) {
      def.op = rest;
      return def;
    }
    def.op = rest.substr(0, cut);
    def.type = rest.substr(cut + 1);
    // ND_mix_color3_color3: the type of the mix input follows the operation
    for (char const *known : {"_float", "_color3", "_color4", "_vector2", "_vector3", "_vector4"}) {
      const size_t length = std::strlen(known);
      if (def.op.size() > length && def.op.compare(def.op.size() - length, length, known) == 0 &&
          def.op.rfind("convert_", 0) != 0)
      {
        def.op.resize(def.op.size() - length);
        break;
      }
    }
    if (def.type.size() > 2 && def.type.compare(def.type.size() - 2, 2, "FA") == 0) {
      def.floatArg = true;
      def.type.resize(def.type.size() - 2);
    }
    return def;
  }

  static bool isScalar(std::string const &type)
  {
    return type == "float" || type == "integer" || type == "boolean";
  }

  /// Float (or colour) value turned into a grey colour so it can feed a vector socket.
  ccl::ShaderOutput *greyFrom(HdMaterialNode2 const &n, char const *name, float fallback)
  {
    auto *combine = _graph->create_node<ccl::CombineColorNode>();
    ccl::ShaderNode *value = nullptr;
    char const *socket = "Value";
    if (linked(n, name)) {
      auto *add = _graph->create_node<ccl::MathNode>();
      add->set_math_type(ccl::NODE_MATH_ADD);
      add->set_value2(0.f);
      input(add, "Value1", n, name);
      value = add;
    }
    else {
      auto *constant = _graph->create_node<ccl::ValueNode>();
      constant->set_value(param<float>(n, name, fallback));
      value = constant;
    }
    ccl::ShaderOutput *out = value->output(socket);
    _graph->connect(out, combine->input("Red"));
    _graph->connect(out, combine->input("Green"));
    _graph->connect(out, combine->input("Blue"));
    return combine->output("Color");
  }

  ccl::ShaderNode *mathOp(NodeDef const &def, HdMaterialNode2 const &n, ccl::NodeMathType scalarOp,
                          ccl::NodeVectorMathType vectorOp, float default1, float default2,
                          char const *in1 = "in1")
  {
    if (isScalar(def.type)) {
      auto *math = _graph->create_node<ccl::MathNode>();
      math->set_math_type(scalarOp);
      input(math, "Value1", n, in1, VtValue(default1));
      input(math, "Value2", n, "in2", VtValue(default2));
      _pendingOutput = "Value";
      return math;
    }
    auto *math = _graph->create_node<ccl::VectorMathNode>();
    math->set_math_type(vectorOp);
    input(math, "Vector1", n, in1, VtValue(GfVec3f(default1)));
    if (def.floatArg) {
      _graph->connect(greyFrom(n, "in2", default2), math->input("Vector2"));
    }
    else {
      input(math, "Vector2", n, "in2", VtValue(GfVec3f(default2)));
    }
    _pendingOutput = "Vector";
    return math;
  }

  /// Nodes Cycles only has for floats, on vectors and colours: one node per channel. `build` gets the
  /// channel of every input, in the order of `names`, and returns that channel of the result.
  template<typename Build>
  ccl::ShaderNode *perChannel(HdMaterialNode2 const &n,
                              std::vector<std::pair<char const *, float>> const &names,
                              Build build)
  {
    std::vector<ccl::SeparateXYZNode *> inputs;
    for (auto const &name : names) {
      auto *split = _graph->create_node<ccl::SeparateXYZNode>();
      input(split, "Vector", n, name.first, VtValue(name.second));
      inputs.push_back(split);
    }
    auto *combine = _graph->create_node<ccl::CombineXYZNode>();
    for (char const *channel : {"X", "Y", "Z"}) {
      std::vector<ccl::ShaderOutput *> values;
      for (ccl::SeparateXYZNode *split : inputs) {
        values.push_back(split->output(channel));
      }
      _graph->connect(build(values), combine->input(channel));
    }
    _pendingOutput = "Vector";
    return combine;
  }

  ccl::ShaderOutput *binaryMath(ccl::NodeMathType type, ccl::ShaderOutput *a, ccl::ShaderOutput *b)
  {
    auto *math = _graph->create_node<ccl::MathNode>();
    math->set_math_type(type);
    _graph->connect(a, math->input("Value1"));
    _graph->connect(b, math->input("Value2"));
    return math->output("Value");
  }

  ccl::ShaderOutput *mapRange(bool smooth,
                              ccl::ShaderOutput *value,
                              ccl::ShaderOutput *fromMin,
                              ccl::ShaderOutput *fromMax,
                              ccl::ShaderOutput *toMin = nullptr,
                              ccl::ShaderOutput *toMax = nullptr)
  {
    auto *range = _graph->create_node<ccl::MapRangeNode>();
    range->set_range_type(smooth ? ccl::NODE_MAP_RANGE_SMOOTHSTEP : ccl::NODE_MAP_RANGE_LINEAR);
    _graph->connect(value, range->input("Value"));
    _graph->connect(fromMin, range->input("From Min"));
    _graph->connect(fromMax, range->input("From Max"));
    if (toMin) {
      _graph->connect(toMin, range->input("To Min"));
      _graph->connect(toMax, range->input("To Max"));
    }
    return range->output("Result");
  }

  /// Connects the node's "texcoord" input, or the default UV map when it is not connected.
  void texcoord(ccl::ShaderNode *node, char const *socket, HdMaterialNode2 const &n)
  {
    if (linked(n, "texcoord")) {
      input(node, socket, n, "texcoord");
    }
    else {
      auto *uv = _graph->create_node<ccl::UVMapNode>();
      _graph->connect(uv->output("UV"), node->input(socket));
    }
  }

  ccl::ShaderNode *materialx(std::string const &id, HdMaterialNode2 const &n)
  {
    const NodeDef def = parseNodeDef(id);
    if (ccl::ShaderNode *node = materialxValues(def, n)) {
      return node;
    }
    if (Mat scratch; matrixSize(def.type) && matrixNode(n, id, scratch)) {
      return nullptr;  // a matrix-valued node read as a socket: nothing to build
    }
    if (ccl::ShaderNode *node = materialxMore(id, def, n)) {
      return node;
    }
    if (def.op == "multiply") {
      return mathOp(def, n, ccl::NODE_MATH_MULTIPLY, ccl::NODE_VECTOR_MATH_MULTIPLY, 0.f, 1.f);
    }
    if (def.op == "add") {
      return mathOp(def, n, ccl::NODE_MATH_ADD, ccl::NODE_VECTOR_MATH_ADD, 0.f, 0.f);
    }
    if (def.op == "subtract") {
      return mathOp(def, n, ccl::NODE_MATH_SUBTRACT, ccl::NODE_VECTOR_MATH_SUBTRACT, 0.f, 0.f);
    }
    if (def.op == "divide") {
      return mathOp(def, n, ccl::NODE_MATH_DIVIDE, ccl::NODE_VECTOR_MATH_DIVIDE, 0.f, 1.f);
    }
    if (def.op == "min") {
      return mathOp(def, n, ccl::NODE_MATH_MINIMUM, ccl::NODE_VECTOR_MATH_MINIMUM, 0.f, 0.f);
    }
    if (def.op == "max") {
      return mathOp(def, n, ccl::NODE_MATH_MAXIMUM, ccl::NODE_VECTOR_MATH_MAXIMUM, 0.f, 0.f);
    }
    if (def.op == "modulo") {
      if (!isScalar(def.type)) {  // Cycles' vector modulo truncates, MaterialX floors
        return perChannel(n, {{"in1", 0.f}, {"in2", 1.f}}, [&](auto const &v) {
          return binaryMath(ccl::NODE_MATH_FLOORED_MODULO, v[0], v[1]);
        });
      }
      return mathOp(def, n, ccl::NODE_MATH_FLOORED_MODULO, ccl::NODE_VECTOR_MATH_MODULO, 0.f, 1.f);
    }
    if (def.op == "absval" || def.op == "floor" || def.op == "ceil") {
      const bool absolute = def.op == "absval", down = def.op == "floor";
      return mathOp(def, n,
                    absolute ? ccl::NODE_MATH_ABSOLUTE : down ? ccl::NODE_MATH_FLOOR : ccl::NODE_MATH_CEIL,
                    absolute ? ccl::NODE_VECTOR_MATH_ABSOLUTE :
                    down     ? ccl::NODE_VECTOR_MATH_FLOOR :
                               ccl::NODE_VECTOR_MATH_CEIL,
                    0.f, 0.f, "in");
    }
    if (def.op == "power") {
      if (!isScalar(def.type)) {
        return perChannel(n, {{"in1", 0.f}, {"in2", 1.f}}, [&](auto const &v) {
          return binaryMath(ccl::NODE_MATH_POWER, v[0], v[1]);
        });
      }
      return mathOp(def, n, ccl::NODE_MATH_POWER, ccl::NODE_VECTOR_MATH_ADD, 1.f, 1.f);
    }
    if (def.op == "invert") {
      if (isScalar(def.type)) {
        auto *math = _graph->create_node<ccl::MathNode>();
        math->set_math_type(ccl::NODE_MATH_SUBTRACT);
        input(math, "Value1", n, "amount", VtValue(1.f));
        input(math, "Value2", n, "in", VtValue(0.f));
        _pendingOutput = "Value";
        return math;
      }
      auto *math = _graph->create_node<ccl::VectorMathNode>();
      math->set_math_type(ccl::NODE_VECTOR_MATH_SUBTRACT);
      if (def.floatArg) {
        _graph->connect(greyFrom(n, "amount", 1.f), math->input("Vector1"));
      }
      else {
        input(math, "Vector1", n, "amount", VtValue(GfVec3f(1.f)));
      }
      input(math, "Vector2", n, "in", VtValue(GfVec3f(0.f)));
      _pendingOutput = "Vector";
      return math;
    }
    if (def.op == "clamp" && !isScalar(def.type)) {
      return perChannel(n, {{"in", 0.f}, {"low", 0.f}, {"high", 1.f}}, [&](auto const &v) {
        auto *clamp = _graph->create_node<ccl::ClampNode>();
        _graph->connect(v[0], clamp->input("Value"));
        _graph->connect(v[1], clamp->input("Min"));
        _graph->connect(v[2], clamp->input("Max"));
        return clamp->output("Result");
      });
    }
    if (def.op == "smoothstep" && !isScalar(def.type)) {
      return perChannel(n, {{"in", 0.f}, {"low", 0.f}, {"high", 1.f}}, [&](auto const &v) {
        return mapRange(true, v[0], v[1], v[2]);
      });
    }
    if (def.op == "remap" && !isScalar(def.type)) {
      return perChannel(n,
                        {{"in", 0.f}, {"inlow", 0.f}, {"inhigh", 1.f}, {"outlow", 0.f}, {"outhigh", 1.f}},
                        [&](auto const &v) { return mapRange(false, v[0], v[1], v[2], v[3], v[4]); });
    }
    if (def.op == "clamp" && isScalar(def.type)) {
      auto *clamp = _graph->create_node<ccl::ClampNode>();
      input(clamp, "Value", n, "in", VtValue(0.f));
      input(clamp, "Min", n, "low", VtValue(0.f));
      input(clamp, "Max", n, "high", VtValue(1.f));
      _pendingOutput = "Result";
      return clamp;
    }
    if ((def.op == "smoothstep" || def.op == "remap") && isScalar(def.type)) {
      const bool smooth = def.op == "smoothstep";
      auto *range = _graph->create_node<ccl::MapRangeNode>();
      range->set_range_type(smooth ? ccl::NODE_MAP_RANGE_SMOOTHSTEP : ccl::NODE_MAP_RANGE_LINEAR);
      input(range, "Value", n, "in", VtValue(0.f));
      input(range, "From Min", n, smooth ? "low" : "inlow", VtValue(0.f));
      input(range, "From Max", n, smooth ? "high" : "inhigh", VtValue(1.f));
      if (!smooth) {
        input(range, "To Min", n, "outlow", VtValue(0.f));
        input(range, "To Max", n, "outhigh", VtValue(1.f));
      }
      _pendingOutput = "Result";
      return range;
    }
    if (def.op == "constant") {
      if (isScalar(def.type)) {
        auto *value = _graph->create_node<ccl::ValueNode>();
        value->set_value(param<float>(n, "value", 0.f));
        _pendingOutput = "Value";
        return value;
      }
      auto *color = _graph->create_node<ccl::ColorNode>();
      const GfVec3f rgb = param<GfVec3f>(n, "value", GfVec3f(0.f));
      const GfVec4f v = param<GfVec4f>(n, "value", GfVec4f(rgb[0], rgb[1], rgb[2], 1.f));  // color4, vector4
      color->set_value(ccl::make_float3(v[0], v[1], v[2]));
      _pendingOutput = "Color";
      return color;
    }
    if (def.op == "checkerboard") {
      auto *checker = _graph->create_node<ccl::CheckerTextureNode>();
      input(checker, "Color1", n, "color1", VtValue(GfVec3f(1.f)));
      input(checker, "Color2", n, "color2", VtValue(GfVec3f(0.f)));
      // MaterialX tiles the UV square uvtiling times; Cycles' checker has 1 cell per unit
      auto *scale = _graph->create_node<ccl::VectorMathNode>();
      scale->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
      texcoord(scale, "Vector1", n);
      const GfVec2f tiling = param<GfVec2f>(n, "uvtiling", GfVec2f(8.f, 8.f));
      scale->input("Vector2")->set(ccl::make_float3(tiling[0], tiling[1], 1.f));
      _graph->connect(scale->output("Vector"), checker->input("Vector"));
      checker->input("Scale")->set(1.f);
      _pendingOutput = "Color";
      return checker;
    }
    if (def.op == "ramplr" || def.op == "ramptb") {
      auto *split = _graph->create_node<ccl::SeparateXYZNode>();
      texcoord(split, "Vector", n);
      auto *mix = _graph->create_node<ccl::MixNode>();
      mix->set_mix_type(ccl::NODE_MIX_BLEND);
      mix->set_use_clamp(false);  // the node clamps the factor; the values may lie outside 0..1
      // MaterialX texcoords have their origin at the top left: v = 0 is the top, so the top-bottom
      // ramp starts at valuet (Karma renders it that way; USD's own v runs upwards)
      const bool horizontal = def.op == "ramplr";
      _graph->connect(split->output(horizontal ? "X" : "Y"), mix->input("Fac"));
      input(mix, "Color1", n, horizontal ? "valuel" : "valuet", VtValue(GfVec3f(0.f)));
      input(mix, "Color2", n, horizontal ? "valuer" : "valueb", VtValue(GfVec3f(0.f)));
      _pendingOutput = "Color";
      return mix;
    }
    if (def.op == "ifgreater" || def.op == "ifgreatereq" || def.op == "ifequal") {
      auto *compare = _graph->create_node<ccl::MathNode>();
      const bool equal = def.op == "ifequal", orEqual = def.op == "ifgreatereq";
      compare->set_math_type(equal ? ccl::NODE_MATH_COMPARE : orEqual ? ccl::NODE_MATH_LESS_THAN : ccl::NODE_MATH_GREATER_THAN);
      input(compare, "Value1", n, "value1", VtValue(0.f));
      input(compare, "Value2", n, "value2", VtValue(0.f));
      if (equal) {
        compare->input("Value3")->set(0.f);
      }
      auto *mix = _graph->create_node<ccl::MixNode>();
      mix->set_mix_type(ccl::NODE_MIX_BLEND);
      _graph->connect(compare->output("Value"), mix->input("Fac"));
      // "less than" is the negation of ">=": swap the branches
      for (char const *branch : {"in1", "in2"}) {
        // the "in1" branch is taken when the comparison is true
        char const *socket = (branch[2] == '1') != orEqual ? "Color2" : "Color1";
        if (isScalar(def.type)) {
          _graph->connect(greyFrom(n, branch, 0.f), mix->input(socket));
        }
        else {
          input(mix, socket, n, branch, VtValue(GfVec3f(0.f)));
        }
      }
      _pendingOutput = "Color";
      return mix;
    }
    if (def.op == "mix") {
      auto *mix = _graph->create_node<ccl::MixNode>();
      mix->set_mix_type(ccl::NODE_MIX_BLEND);
      input(mix, "Fac", n, "mix", VtValue(0.f));
      input(mix, "Color1", n, "bg", VtValue(GfVec3f(0.f)));
      input(mix, "Color2", n, "fg", VtValue(GfVec3f(0.f)));
      _pendingOutput = "Color";
      return mix;
    }
    if (def.op == "texcoord") {
      auto *uv = _graph->create_node<ccl::UVMapNode>();
      _pendingOutput = "UV";
      return uv;
    }
    if (def.op == "geompropvalue") {
      auto *attribute = _graph->create_node<ccl::AttributeNode>();
      attribute->set_attribute(ccl::ustring(param<std::string>(n, "geomprop", "")));
      _pendingOutput = isScalar(def.type) ? "Fac" : def.type == "vector3" ? "Vector" : "Color";
      return attribute;
    }
    if (def.op == "geomcolor") {
      // Karma 22: displayColor, white on a prim that has none, `index` ignored. A missing Attribute reads
      // as black, so an object without a colour carries the white as a second attribute (objectSet.cpp).
      auto *color = _graph->create_node<ccl::AttributeNode>();
      color->set_attribute(ccl::ustring(HdTokens->displayColor.GetString()));
      auto *fallback = _graph->create_node<ccl::AttributeNode>();
      fallback->set_attribute(ccl::ustring(geomColorFallbackAttribute));
      Out sum = vmath(ccl::NODE_VECTOR_MATH_ADD, color->output("Color"), fallback->output("Color"));
      return ret(isScalar(def.type) ? channel(sum, "X") : sum);
    }
    if (def.op == "image") {
      return materialxImage(def, n);
    }
    if (def.op == "normalmap") {
      auto *map = _graph->create_node<ccl::NormalMapNode>();
      map->set_space(ccl::NODE_NORMAL_MAP_TANGENT);
      input(map, "Strength", n, "scale", VtValue(1.f));
      input(map, "Color", n, "in");
      _pendingOutput = "Normal";
      return map;
    }
    return nullptr;
  }

  // ---- MaterialX nodes beyond the basic maths (see tools/gen_mtlx_coverage.py) ----

  using Out = ccl::ShaderOutput *;

  /// Result of a node made of several Cycles nodes: the node owning `o`, exposing that socket.
  ccl::ShaderNode *ret(Out o)
  {
    _pendingOutput = o->name().c_str();
    return o->parent;
  }

  Out fconst(float v)
  {
    auto *node = _graph->create_node<ccl::ValueNode>();
    node->set_value(v);
    return node->output("Value");
  }

  Out vconst(GfVec3f const &v)
  {
    auto *node = _graph->create_node<ccl::ColorNode>();
    node->set_value(ccl::make_float3(v[0], v[1], v[2]));
    return node->output("Color");
  }

  /// A value as a socket: the linked output, or a constant node holding the parameter / fallback.
  Out source(HdMaterialNode2 const &n, char const *name, VtValue fallback)
  {
    auto connection = n.inputConnections.find(TfToken(name));
    if (connection != n.inputConnections.end() && !connection->second.empty()) {
      HdMaterialConnection2 const &c = connection->second.front();
      if (Out out = output(c.upstreamNode, c.upstreamOutputName)) {
        return out;
      }
    }
    auto it = n.parameters.find(TfToken(name));
    VtValue const &v = it != n.parameters.end() ? it->second : fallback;
    if (v.IsHolding<GfVec3f>()) {
      return vconst(v.UncheckedGet<GfVec3f>());
    }
    if (v.IsHolding<GfVec2f>()) {
      GfVec2f const &a = v.UncheckedGet<GfVec2f>();
      return vconst(GfVec3f(a[0], a[1], 0.f));
    }
    if (v.IsHolding<GfVec4f>()) {
      GfVec4f const &a = v.UncheckedGet<GfVec4f>();
      return vconst(GfVec3f(a[0], a[1], a[2]));
    }
    VtValue f = VtValue::Cast<float>(v);
    return fconst(f.IsEmpty() ? 0.f : f.UncheckedGet<float>());
  }

  Out linkedOutput(HdMaterialNode2 const &n, char const *name)
  {
    auto connection = n.inputConnections.find(TfToken(name));
    if (connection == n.inputConnections.end() || connection->second.empty()) {
      return nullptr;
    }
    HdMaterialConnection2 const &c = connection->second.front();
    return output(c.upstreamNode, c.upstreamOutputName);
  }

  Out math(ccl::NodeMathType type, Out a, Out b = nullptr, Out c = nullptr)
  {
    auto *node = _graph->create_node<ccl::MathNode>();
    node->set_math_type(type);
    _graph->connect(a, node->input("Value1"));
    if (b) {
      _graph->connect(b, node->input("Value2"));
    }
    if (c) {
      _graph->connect(c, node->input("Value3"));
    }
    return node->output("Value");
  }

  Out vmath(ccl::NodeVectorMathType type, Out a, Out b = nullptr, Out c = nullptr)
  {
    auto *node = _graph->create_node<ccl::VectorMathNode>();
    node->set_math_type(type);
    _graph->connect(a, node->input("Vector1"));
    if (b) {
      _graph->connect(b, node->input("Vector2"));
    }
    if (c) {
      _graph->connect(c, node->input("Vector3"));
    }
    return node->output(type == ccl::NODE_VECTOR_MATH_DOT_PRODUCT || type == ccl::NODE_VECTOR_MATH_LENGTH ||
                                type == ccl::NODE_VECTOR_MATH_DISTANCE ?
                            "Value" :
                            "Vector");
  }

  Out channel(Out vector, char const *xyz)
  {
    auto *split = _graph->create_node<ccl::SeparateXYZNode>();
    _graph->connect(vector, split->input("Vector"));
    return split->output(xyz);
  }

  Out combine(Out x, Out y, Out z)
  {
    auto *node = _graph->create_node<ccl::CombineXYZNode>();
    _graph->connect(x, node->input("X"));
    _graph->connect(y, node->input("Y"));
    _graph->connect(z, node->input("Z"));
    return node->output("Vector");
  }

  /// A float function applied to a scalar input or to every channel of a vector or colour one.
  template<typename Build>
  ccl::ShaderNode *generic(NodeDef const &def,
                           HdMaterialNode2 const &n,
                           std::vector<std::pair<char const *, float>> const &names,
                           Build build)
  {
    if (isScalar(def.type)) {
      std::vector<Out> values;
      for (auto const &name : names) {
        values.push_back(source(n, name.first, VtValue(name.second)));
      }
      return ret(build(values));
    }
    return perChannel(n, names, build);
  }

  static bool is(NodeDef const &def, std::initializer_list<char const *> ops)
  {
    for (char const *op : ops) {
      if (def.op == op) {
        return true;
      }
    }
    return false;
  }

  /// Object space (the default, also "model") or world space.
  static bool worldSpace(std::string const &space) { return space == "world"; }

  Out transform(Out value, ccl::NodeVectorTransformType type, bool toWorld)
  {
    auto *node = _graph->create_node<ccl::VectorTransformNode>();
    node->set_transform_type(type);
    node->set_convert_from(toWorld ? ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT :
                                     ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD);
    node->set_convert_to(toWorld ? ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD :
                                   ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT);
    _graph->connect(value, node->input("Vector"));
    return node->output("Vector");
  }

  /// MaterialX roughness is an alpha (roughness squared in Cycles). Returns Cycles' roughness and the
  /// anisotropy that gives the same alpha ratio (constants only).
  struct Roughness {
    Out roughness = nullptr;
    float anisotropy = 0.f;
  };
  Roughness roughnessOf(HdMaterialNode2 const &n, char const *name, float fallback)
  {
    Roughness r;
    if (Out linkedValue = linkedOutput(n, name)) {
      Out x = channel(linkedValue, "X"), y = channel(linkedValue, "Y");
      r.roughness = math(ccl::NODE_MATH_SQRT, math(ccl::NODE_MATH_SQRT, math(ccl::NODE_MATH_MULTIPLY, x, y)));
      return r;
    }
    float ax = fallback, ay = fallback;
    auto it = n.parameters.find(TfToken(name));
    if (it != n.parameters.end()) {
      if (it->second.IsHolding<GfVec2f>()) {
        ax = it->second.UncheckedGet<GfVec2f>()[0];
        ay = it->second.UncheckedGet<GfVec2f>()[1];
      }
      else if (VtValue f = VtValue::Cast<float>(it->second); !f.IsEmpty()) {
        ax = ay = f.UncheckedGet<float>();
      }
    }
    r.roughness = fconst(std::sqrt(std::sqrt(std::max(ax * ay, 0.f))));
    if (ax > 1e-6f && ay > 1e-6f) {
      r.anisotropy = std::min(std::abs(1.f - std::min(ay, ax) / std::max(ay, ax)) / 0.9f, 0.99f);
    }
    return r;
  }

  Out transparentMix(Out closure, Out opacity)
  {
    auto *clear = _graph->create_node<ccl::TransparentBsdfNode>();
    auto *mix = _graph->create_node<ccl::MixClosureNode>();
    _graph->connect(opacity, mix->input("Fac"));
    _graph->connect(clear->output("BSDF"), mix->input("Closure1"));
    if (closure) {
      _graph->connect(closure, mix->input("Closure2"));
    }
    return mix->output("Closure");
  }

  /// BSDF, EDF and surface nodes. Closures have no weight in Cycles, so `weight` scales the colour.
  ccl::ShaderNode *materialxClosure(std::string const &id, NodeDef const &def, HdMaterialNode2 const &n)
  {
    const GfVec3f white(1.f);
    // Lama (Karma's layered BSDF library, ND_lama_*)
    if (id.rfind("ND_lama_", 0) == 0) {
      const std::string kind = id.substr(8);
      if (kind == "diffuse") {
        auto *bsdf = _graph->create_node<ccl::DiffuseBsdfNode>();
        input(bsdf, "Color", n, "color", VtValue(GfVec3f(0.18f)));
        input(bsdf, "Roughness", n, "roughness", VtValue(0.f));
        input(bsdf, "Normal", n, "normal");
        _pendingOutput = "BSDF";
        return bsdf;
      }
      if (kind == "translucent") {
        auto *bsdf = _graph->create_node<ccl::TranslucentBsdfNode>();
        input(bsdf, "Color", n, "color", VtValue(GfVec3f(0.18f)));
        input(bsdf, "Normal", n, "normal");
        _pendingOutput = "BSDF";
        return bsdf;
      }
      if (kind == "sheen") {
        auto *bsdf = _graph->create_node<ccl::SheenBsdfNode>();
        input(bsdf, "Color", n, "color", VtValue(white));
        input(bsdf, "Roughness", n, "roughness", VtValue(0.1f));
        input(bsdf, "Normal", n, "normal");
        _pendingOutput = "BSDF";
        return bsdf;
      }
      if (kind == "emission") {
        auto *emission = _graph->create_node<ccl::EmissionNode>();
        input(emission, "Color", n, "color", VtValue(GfVec3f(0.f)));
        emission->input("Strength")->set(1.f);
        _pendingOutput = "Emission";
        return emission;
      }
      if (kind == "sss") {
        auto *bsdf = _graph->create_node<ccl::SubsurfaceScatteringNode>();
        bsdf->set_method(ccl::CLOSURE_BSSRDF_RANDOM_WALK_ID);
        input(bsdf, "Color", n, "color", VtValue(GfVec3f(0.18f)));
        weighted(bsdf, "Radius", n, "sssScale", "sssRadius", GfVec3f(0.f));
        bsdf->input("Scale")->set(1.f);
        input(bsdf, "Anisotropy", n, "sssAnisotropy", VtValue(0.f));
        input(bsdf, "Normal", n, "normal");
        _pendingOutput = "BSSRDF";
        return bsdf;
      }
      if (kind == "dielectric" || kind == "generalized_schlick") {
        // fresnelMode 1 gives the reflectivity at normal incidence instead of the IOR
        Out ior;
        if (kind == "dielectric") {
          if (param<int>(n, "fresnelMode", 0) == 1) {
            const float f0 = std::min(param<float>(n, "reflectivity", 0.04f), 0.99f);
            ior = fconst((1.f + std::sqrt(f0)) / (1.f - std::sqrt(f0)));
          }
          else {
            ior = source(n, "IOR", VtValue(1.5f));
          }
        }
        else {
          ior = param<int>(n, "fresnelMode", 0) == 1 ?
                    fconst(1.5f) :
                    math(ccl::NODE_MATH_DIVIDE,
                         vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, source(n, "IOR", VtValue(GfVec3f(1.5f))), vconst(GfVec3f(1.f))),
                         fconst(3.f));
        }
        const GfVec3f transmission = param<GfVec3f>(n, "transmissionTint", white);
        ccl::ShaderNode *bsdf;
        if (transmission == GfVec3f(0.f) && !linked(n, "transmissionTint")) {
          auto *p = _graph->create_node<ccl::PrincipledBsdfNode>();
          p->input("Base Color")->set(ccl::make_float3(0.f, 0.f, 0.f));
          p->input("Specular IOR Level")->set(0.5f);
          input(p, "Specular Tint", n, "reflectionTint", VtValue(white));
          _graph->connect(ior, p->input("IOR"));
          input(p, "Roughness", n, "roughness", VtValue(0.1f));
          input(p, "Normal", n, "normal");
          bsdf = p;
        }
        else {
          auto *g = _graph->create_node<ccl::GlassBsdfNode>();
          input(g, "Color", n, "transmissionTint", VtValue(white));
          _graph->connect(ior, g->input("IOR"));
          input(g, "Roughness", n, "roughness", VtValue(0.1f));
          input(g, "Normal", n, "normal");
          bsdf = g;
        }
        // Lama: without a transmission tint the dielectric lets no light through to the layer below
        _closureIor[bsdf] = bsdf->type->name == "principled_bsdf" ? -1.f : 1.5f;
        _pendingOutput = "BSDF";
        return bsdf;
      }
      if (kind == "conductor") {
        auto *bsdf = _graph->create_node<ccl::MetallicBsdfNode>();
        input(bsdf, "Roughness", n, "roughness", VtValue(0.1f));
        input(bsdf, "Anisotropy", n, "anisotropy", VtValue(0.f));
        input(bsdf, "Normal", n, "normal");
        if (param<int>(n, "fresnelMode", 0) == 1) {
          bsdf->set_fresnel_type(ccl::CLOSURE_BSDF_F82_CONDUCTOR);
          input(bsdf, "Base Color", n, "reflectivity", VtValue(GfVec3f(0.945f, 0.777f, 0.373f)));
          input(bsdf, "Edge Tint", n, "edgeColor", VtValue(GfVec3f(0.714f, 0.737f, 0.4f)));
        }
        else {
          bsdf->set_fresnel_type(ccl::CLOSURE_BSDF_PHYSICAL_CONDUCTOR);
          input(bsdf, "IOR", n, "IOR", VtValue(GfVec3f(0.18f, 0.42f, 1.37f)));
          input(bsdf, "Extinction", n, "extinction", VtValue(GfVec3f(3.42f, 2.35f, 1.77f)));
          input(bsdf, "Base Color", n, "tint", VtValue(white));
        }
        _closureIor[bsdf] = -1.f;
        _pendingOutput = "BSDF";
        return bsdf;
      }
      if (kind == "mix_bsdf" || kind == "mix_edf") {
        auto *mix = _graph->create_node<ccl::MixClosureNode>();
        input(mix, "Fac", n, "mix", VtValue(0.f));
        if (Out a = linkedOutput(n, "material1")) {
          _graph->connect(a, mix->input("Closure1"));
        }
        if (Out b = linkedOutput(n, "material2")) {
          _graph->connect(b, mix->input("Closure2"));
        }
        _pendingOutput = "Closure";
        return mix;
      }
      if (kind == "add_bsdf" || kind == "add_edf") {
        Out a = linkedOutput(n, "material1"), b = linkedOutput(n, "material2");
        if (a && (linked(n, "weight1") || param<float>(n, "weight1", 1.f) != 1.f)) {
          a = scaleClosure(a, source(n, "weight1", VtValue(1.f)));
        }
        if (b && (linked(n, "weight2") || param<float>(n, "weight2", 0.f) != 0.f)) {
          b = scaleClosure(b, source(n, "weight2", VtValue(0.f)));
        }
        else {
          b = nullptr;  // weight2 defaults to 0
        }
        Out sum = addClosures(a, b);
        return sum ? ret(sum) : ret(transparentMix(nullptr, fconst(0.f)));
      }
      if (kind == "layer_bsdf") {
        Out top = linkedOutput(n, "materialTop"), base = linkedOutput(n, "materialBase");
        if (!top || !base) {
          return ret(top ? top : base ? base : transparentMix(nullptr, fconst(0.f)));
        }
        float ior = 1.5f;
        auto known = _closureIor.find(top->parent);
        if (known != _closureIor.end()) {
          ior = known->second;
        }
        Out layered = top;
        if (ior >= 0.f) {
          auto *fresnel = _graph->create_node<ccl::FresnelNode>();
          fresnel->input("IOR")->set(ior);
          auto *attenuated = _graph->create_node<ccl::MixClosureNode>();
          _graph->connect(fresnel->output("Fac"), attenuated->input("Fac"));
          _graph->connect(base, attenuated->input("Closure1"));
          layered = addClosures(top, attenuated->output("Closure"));
        }
        auto *mix = _graph->create_node<ccl::MixClosureNode>();
        input(mix, "Fac", n, "topMix", VtValue(1.f));
        _graph->connect(base, mix->input("Closure1"));
        _graph->connect(layered, mix->input("Closure2"));
        return ret(mix->output("Closure"));
      }
      if (kind == "surface") {
        Out front = linkedOutput(n, "materialFront");
        if (linked(n, "presence") || param<float>(n, "presence", 1.f) < 1.f) {
          front = transparentMix(front, source(n, "presence", VtValue(1.f)));
        }
        return front ? ret(front) : ret(transparentMix(nullptr, fconst(0.f)));
      }
      return nullptr;
    }
    if (id == "ND_multiply_surfaceshaderF" || id == "ND_multiply_volumeshaderF" || id == "ND_multiply_displacementshaderF") {
      if (Out a = linkedOutput(n, "in1")) {
        return ret(id == "ND_multiply_surfaceshaderF" || id == "ND_multiply_volumeshaderF" ?
                       scaleClosure(a, source(n, "in2", VtValue(1.f))) :
                       a);
      }
      return nullptr;
    }
    if (id == "ND_oren_nayar_diffuse_bsdf" || id == "ND_burley_diffuse_bsdf") {
      auto *bsdf = _graph->create_node<ccl::DiffuseBsdfNode>();
      weighted(bsdf, "Color", n, "weight", "color", GfVec3f(0.18f));
      input(bsdf, "Roughness", n, "roughness", VtValue(0.f));
      input(bsdf, "Normal", n, "normal");
      _pendingOutput = "BSDF";
      return bsdf;
    }
    if (id == "ND_translucent_bsdf") {
      auto *bsdf = _graph->create_node<ccl::TranslucentBsdfNode>();
      weighted(bsdf, "Color", n, "weight", "color", white);
      input(bsdf, "Normal", n, "normal");
      _pendingOutput = "BSDF";
      return bsdf;
    }
    if (id == "ND_sheen_bsdf") {
      auto *bsdf = _graph->create_node<ccl::SheenBsdfNode>();
      weighted(bsdf, "Color", n, "weight", "color", white);
      input(bsdf, "Roughness", n, "roughness", VtValue(0.3f));
      input(bsdf, "Normal", n, "normal");
      _pendingOutput = "BSDF";
      return bsdf;
    }
    if (id == "ND_subsurface_bsdf") {
      auto *bsdf = _graph->create_node<ccl::SubsurfaceScatteringNode>();
      bsdf->set_method(ccl::CLOSURE_BSSRDF_RANDOM_WALK_ID);
      weighted(bsdf, "Color", n, "weight", "color", GfVec3f(0.18f));
      input(bsdf, "Radius", n, "radius", VtValue(white));
      bsdf->input("Scale")->set(1.f);
      input(bsdf, "Anisotropy", n, "anisotropy", VtValue(0.f));
      input(bsdf, "Normal", n, "normal");
      _pendingOutput = "BSSRDF";
      return bsdf;
    }
    if (id == "ND_dielectric_bsdf") {
      const std::string mode = param<std::string>(n, "scatter_mode", "R");
      Roughness rough = roughnessOf(n, "roughness", 0.05f);
      ccl::ShaderNode *bsdf;
      if (mode == "R") {  // reflection only: Principled with no base layer
        auto *p = _graph->create_node<ccl::PrincipledBsdfNode>();
        p->input("Base Color")->set(ccl::make_float3(0.f, 0.f, 0.f));
        p->input("Specular IOR Level")->set(0.5f);
        input(p, "Specular Tint", n, "tint", VtValue(white));
        input(p, "IOR", n, "ior", VtValue(1.5f));
        _graph->connect(rough.roughness, p->input("Roughness"));
        p->input("Anisotropic")->set(rough.anisotropy);
        input(p, "Thin Film Thickness", n, "thinfilm_thickness", VtValue(0.f));  // nanometres, as Cycles'
        input(p, "Thin Film IOR", n, "thinfilm_ior", VtValue(1.5f));
        input(p, "Normal", n, "normal");
        bsdf = p;
      }
      else if (mode == "T") {
        auto *g = _graph->create_node<ccl::RefractionBsdfNode>();
        input(g, "Color", n, "tint", VtValue(white));
        input(g, "IOR", n, "ior", VtValue(1.5f));
        _graph->connect(rough.roughness, g->input("Roughness"));
        input(g, "Normal", n, "normal");
        bsdf = g;
      }
      else {
        auto *g = _graph->create_node<ccl::GlassBsdfNode>();
        input(g, "Color", n, "tint", VtValue(white));
        input(g, "IOR", n, "ior", VtValue(1.5f));
        _graph->connect(rough.roughness, g->input("Roughness"));
        input(g, "Normal", n, "normal");
        bsdf = g;
      }
      _closureIor[bsdf] = param<float>(n, "ior", 1.5f);
      _pendingOutput = "BSDF";
      return bsdf;
    }
    if (id == "ND_conductor_bsdf" || id == "ND_generalized_schlick_bsdf") {
      auto *bsdf = _graph->create_node<ccl::MetallicBsdfNode>();
      Roughness rough = roughnessOf(n, "roughness", 0.05f);
      _graph->connect(rough.roughness, bsdf->input("Roughness"));
      bsdf->input("Anisotropy")->set(rough.anisotropy);
      input(bsdf, "Normal", n, "normal");
      if (id == "ND_conductor_bsdf") {
        bsdf->set_fresnel_type(ccl::CLOSURE_BSDF_PHYSICAL_CONDUCTOR);
        input(bsdf, "IOR", n, "ior", VtValue(GfVec3f(0.183f, 0.421f, 1.373f)));
        input(bsdf, "Extinction", n, "extinction", VtValue(GfVec3f(3.424f, 2.346f, 1.770f)));
        weighted(bsdf, "Base Color", n, "weight", "unused", white);
      }
      else {  // F0 / F82 colours: the exponent is not used
        bsdf->set_fresnel_type(ccl::CLOSURE_BSDF_F82_CONDUCTOR);
        weighted(bsdf, "Base Color", n, "weight", "color0", white);
        input(bsdf, "Edge Tint", n, "color82", VtValue(white));
      }
      _closureIor[bsdf] = -1.f;  // opaque top layer
      _pendingOutput = "BSDF";
      return bsdf;
    }
    if (id == "ND_surface") {
      Out closure = addClosures(linkedOutput(n, "bsdf"), linkedOutput(n, "edf"));
      Out opacity = linked(n, "opacity") ? source(n, "opacity", VtValue(1.f)) : nullptr;
      if (opacity || param<float>(n, "opacity", 1.f) < 1.f) {
        closure = transparentMix(closure, opacity ? opacity : source(n, "opacity", VtValue(1.f)));
      }
      return closure ? ret(closure) : ret(transparentMix(nullptr, fconst(0.f)));
    }
    if (id == "ND_thin_surface") {  // the front side shades the front faces, the back side the back faces
      Out front = addClosures(linkedOutput(n, "front_bsdf"), linkedOutput(n, "front_edf"));
      Out back = addClosures(linkedOutput(n, "back_bsdf"), linkedOutput(n, "back_edf"));
      Out closure = front;
      if (front && back) {
        auto *geometry = _graph->create_node<ccl::GeometryNode>();
        auto *mix = _graph->create_node<ccl::MixClosureNode>();
        _graph->connect(geometry->output("Backfacing"), mix->input("Fac"));
        _graph->connect(front, mix->input("Closure1"));
        _graph->connect(back, mix->input("Closure2"));
        closure = mix->output("Closure");
      }
      else if (back) {
        closure = back;
      }
      if (linked(n, "opacity") || param<float>(n, "opacity", 1.f) < 1.f) {
        closure = transparentMix(closure, source(n, "opacity", VtValue(1.f)));
      }
      return closure ? ret(closure) : ret(transparentMix(nullptr, fconst(0.f)));
    }
    if (id == "ND_surface_unlit") {
      auto *emission = _graph->create_node<ccl::EmissionNode>();
      input(emission, "Color", n, "emission_color", VtValue(white));
      input(emission, "Strength", n, "emission", VtValue(1.f));
      Out closure = emission->output("Emission");
      if (linked(n, "opacity") || param<float>(n, "opacity", 1.f) < 1.f) {
        closure = transparentMix(closure, source(n, "opacity", VtValue(1.f)));
      }
      return ret(closure);
    }
    if (id == "ND_layer_bsdf" || id == "ND_layer_vdf") {
      Out top = linkedOutput(n, "top"), base = linkedOutput(n, "base");
      if (!top || !base) {
        return ret(top ? top : base ? base : transparentMix(nullptr, fconst(0.f)));
      }
      float ior = 1.5f;
      auto known = _closureIor.find(top->parent);
      if (known != _closureIor.end()) {
        ior = known->second;
      }
      if (ior < 0.f) {  // a conductor hides what is below it
        return ret(top);
      }
      // Energy left for the base layer: 1 - Fresnel of the top layer (its albedo is not tracked)
      auto *fresnel = _graph->create_node<ccl::FresnelNode>();
      fresnel->input("IOR")->set(ior);
      auto *mix = _graph->create_node<ccl::MixClosureNode>();
      _graph->connect(fresnel->output("Fac"), mix->input("Fac"));
      _graph->connect(base, mix->input("Closure1"));
      return ret(addClosures(top, mix->output("Closure")));
    }
    return nullptr;
  }

  ccl::ShaderNode *materialxMore(std::string const &id, NodeDef const &def, HdMaterialNode2 const &n)
  {
    if (ccl::ShaderNode *closure = materialxClosure(id, def, n)) {
      return closure;
    }
    const std::string &op = def.op;
    const std::string &type = def.type;
    if (ccl::ShaderNode *extra = materialxExtra(id, def, n)) {
      return extra;
    }

    // mix of shaders
    if (op == "mix" && (type == "bsdf" || type == "edf" || type == "vdf" || type == "surfaceshader" ||
                        type == "volumeshader"))
    {
      auto *mix = _graph->create_node<ccl::MixClosureNode>();
      input(mix, "Fac", n, "mix", VtValue(0.f));
      if (Out bg = linkedOutput(n, "bg")) {
        _graph->connect(bg, mix->input("Closure1"));
      }
      if (Out fg = linkedOutput(n, "fg")) {
        _graph->connect(fg, mix->input("Closure2"));
      }
      _pendingOutput = "Closure";
      return mix;
    }
    if (op == "mix" && id.size() > 12 && id.compare(id.size() - type.size() - 1 - type.size(), type.size() * 2 + 1, type + "_" + type) == 0) {
      // ND_mix_color3_color3 and the like: one factor per channel
      Out bg = source(n, "bg", VtValue(GfVec3f(0.f))), fg = source(n, "fg", VtValue(GfVec3f(0.f)));
      Out delta = vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, fg, bg);
      return ret(vmath(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD, delta, source(n, "mix", VtValue(GfVec3f(0.f))), bg));
    }
    if (op == "add" && (type == "bsdf" || type == "edf" || type == "vdf")) {
      Out sum = addClosures(linkedOutput(n, "in1"), linkedOutput(n, "in2"));
      return sum ? ret(sum) : ret(transparentMix(nullptr, fconst(0.f)));
    }

    // Karma's ray import (kma_rayimport) is a dot node whose `note` names the ray property: ray:isshadowray, ray:level (the
    // bounce count, Cycles' Ray Depth). The pyro shader uses the first to give shadow rays their own absorption (shadowint,
    // shadowcolor) and the second to let the anisotropy fall off with the bounces.
    if (op == "dot" && n.parameters.count(TfToken("note")) && !linked(n, "in")) {
      const std::string note = param<std::string>(n, "note", "");
      if (note == "ray:isshadowray" || note == "ray:level") {
        auto *path = _graph->create_node<ccl::LightPathNode>();
        _pendingOutput = note == "ray:level" ? "Ray Depth" : "Is Shadow Ray";
        return path;
      }
    }
    // passes a value on
    if (op == "dot" && type != "string" && type != "filename") {
      if (Out value = source(n, "in", VtValue(0.f))) {
        return ret(value);
      }
    }
    if (op.rfind("convert", 0) == 0) {
      return ret(source(n, "in", VtValue(0.f)));
    }

    // channels
    if (op == "separate2" || op == "separate3" || op == "separate4") {
      Out vector = source(n, "in", VtValue(GfVec3f(0.f)));
      const bool color = type.rfind("color", 0) == 0;
      char const *xyz[] = {"X", "Y", "Z"};
      char const *names[2][4] = {{"outx", "outy", "outz", "outw"}, {"outr", "outg", "outb", "outa"}};
      const int count = op == "separate2" ? 2 : op == "separate3" ? 3 : 4;
      for (int i = 0; i < count; ++i) {
        // the fourth channel survives only for an authored constant (colours here have three channels)
        float fourth = 1.f;
        auto constant = n.parameters.find(TfToken("in"));
        if (i == 3 && !linked(n, "in") && constant != n.parameters.end() && constant->second.IsHolding<GfVec4f>()) {
          fourth = constant->second.UncheckedGet<GfVec4f>()[3];
        }
        _curNamed[names[color][i]] = i < 3 ? channel(vector, xyz[i]) : fconst(fourth);
      }
      return ret(_curNamed.begin()->second);
    }
    if (id == "ND_combine2_color4CF" || id == "ND_combine2_vector4VF") {
      return ret(source(n, "in1", VtValue(GfVec3f(0.f))));  // (colour or vector, one more channel): a fourth channel does not travel
    }
    if (id == "ND_combine2_vector4VV") {  // (x, y) and (z, w)
      Out a = source(n, "in1", VtValue(GfVec2f(0.f))), b = source(n, "in2", VtValue(GfVec2f(0.f)));
      return ret(combine(channel(a, "X"), channel(a, "Y"), channel(b, "X")));
    }
    if (op == "combine2" || op == "combine3" || op == "combine4") {
      return ret(combine(source(n, "in1", VtValue(0.f)), source(n, "in2", VtValue(0.f)),
                         op == "combine2" ? fconst(0.f) : source(n, "in3", VtValue(0.f))));
    }
    if (op == "extract") {
      const int index = std::max(0, std::min(param<int>(n, "index", 0), 3));
      Out vector = source(n, "in", VtValue(GfVec3f(0.f)));
      return ret(index < 3 ? channel(vector, index == 0 ? "X" : index == 1 ? "Y" : "Z") : fconst(1.f));
    }
    if (op == "luminance") {
      Out dot = vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, source(n, "in", VtValue(GfVec3f(0.f))),
                      source(n, "lumacoeffs", VtValue(GfVec3f(0.2722287168f, 0.6740817658f, 0.0536895174f))));
      return ret(dot);
    }

    // geometry
    if (op == "position" || op == "normal" || op == "tangent" || op == "bitangent") {
      const bool world = worldSpace(param<std::string>(n, "space", "object"));
      auto *geometry = _graph->create_node<ccl::GeometryNode>();
      if (op == "position") {
        if (world) {
          return ret(geometry->output("Position"));
        }
        auto *coords = _graph->create_node<ccl::TextureCoordinateNode>();
        return ret(coords->output("Object"));
      }
      // The surface tangent is the UV tangent: Geometry's own Tangent output is a spherical tangent from the Generated
      // coordinates once the mesh has them (Blender's behaviour), not dP/du
      auto uvTangent = [&]() {
        auto *tangent = _graph->create_node<ccl::TangentNode>();
        tangent->set_direction_type(ccl::NODE_TANGENT_UVMAP);
        tangent->set_attribute(ccl::ustring("st"));
        return tangent->output("Tangent");
      };
      Out value;
      if (op == "bitangent") {
        value = vmath(ccl::NODE_VECTOR_MATH_CROSS_PRODUCT, geometry->output("Normal"), uvTangent());
      }
      else {
        value = op == "normal" ? geometry->output("Normal") : uvTangent();
      }
      if (!world) {
        value = transform(value, op == "normal" ? ccl::NODE_VECTOR_TRANSFORM_TYPE_NORMAL :
                                                  ccl::NODE_VECTOR_TRANSFORM_TYPE_VECTOR,
                          false);
      }
      return ret(value);
    }
    if (op == "transformpoint" || op == "transformvector" || op == "transformnormal") {
      const std::string from = param<std::string>(n, "fromspace", "model");
      const std::string to = param<std::string>(n, "tospace", "world");
      Out value = source(n, "in", VtValue(GfVec3f(0.f)));
      if (worldSpace(from) != worldSpace(to)) {
        auto *node = _graph->create_node<ccl::VectorTransformNode>();
        node->set_transform_type(op == "transformpoint"  ? ccl::NODE_VECTOR_TRANSFORM_TYPE_POINT :
                                 op == "transformnormal" ? ccl::NODE_VECTOR_TRANSFORM_TYPE_NORMAL :
                                                           ccl::NODE_VECTOR_TRANSFORM_TYPE_VECTOR);
        node->set_convert_from(worldSpace(from) ? ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD :
                                                  ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT);
        node->set_convert_to(worldSpace(to) ? ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD :
                                              ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT);
        _graph->connect(value, node->input("Vector"));
        value = node->output("Vector");
      }
      return ret(value);
    }

    if (op == "viewdirection" || op == "facingratio") {
      // direction from the camera to the surface (MaterialX), i.e. minus Cycles' Incoming
      auto *geometry = _graph->create_node<ccl::GeometryNode>();
      Out toEye = geometry->output("Incoming");
      if (op == "viewdirection") {
        return ret(vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, toEye, vconst(GfVec3f(-1.f))));
      }
      Out view = linked(n, "viewdirection") ? vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, linkedOutput(n, "viewdirection"), vconst(GfVec3f(-1.f))) :
                                              toEye;
      Out normal = linked(n, "normal") ? linkedOutput(n, "normal") : geometry->output("Normal");
      Out facing = vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, normal, view);
      facing = param<bool>(n, "faceforward", true) ? math(ccl::NODE_MATH_ABSOLUTE, facing) :
                                                      math(ccl::NODE_MATH_MAXIMUM, facing, fconst(0.f));
      return ret(param<bool>(n, "invert", false) ? math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), facing) : facing);
    }

    // unary and binary maths
    struct Unary {
      char const *op;
      ccl::NodeMathType math;
    };
    static const Unary unary[] = {{"sin", ccl::NODE_MATH_SINE},     {"cos", ccl::NODE_MATH_COSINE},
                                  {"tan", ccl::NODE_MATH_TANGENT},  {"asin", ccl::NODE_MATH_ARCSINE},
                                  {"acos", ccl::NODE_MATH_ARCCOSINE}, {"sqrt", ccl::NODE_MATH_SQRT},
                                  {"exp", ccl::NODE_MATH_EXPONENT}, {"sign", ccl::NODE_MATH_SIGN},
                                  {"round", ccl::NODE_MATH_ROUND},  {"fract", ccl::NODE_MATH_FRACTION}};
    for (Unary const &u : unary) {
      if (op == u.op) {
        return generic(def, n, {{"in", 0.f}}, [&](auto const &v) { return math(u.math, v[0]); });
      }
    }
    if (op == "ln") {
      return generic(def, n, {{"in", 1.f}}, [&](auto const &v) {
        return math(ccl::NODE_MATH_LOGARITHM, v[0], fconst(2.7182818f));
      });
    }
    if (op == "atan2") {
      return generic(def, n, {{"iny", 0.f}, {"inx", 1.f}}, [&](auto const &v) {
        return math(ccl::NODE_MATH_ARCTAN2, v[0], v[1]);
      });
    }
    if (op == "safepower") {  // sign(in1) * |in1| ^ in2
      return generic(def, n, {{"in1", 0.f}, {"in2", 1.f}}, [&](auto const &v) {
        Out magnitude = math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_ABSOLUTE, v[0]), v[1]);
        return math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_SIGN, v[0]), magnitude);
      });
    }
    // 2D values travel as 3D vectors whose z may hold anything (a scalar added to a vector2 adds to z too)
    const bool flat2 = type == "vector2";
    auto planar = [&](Out v) { return flat2 ? combine(channel(v, "X"), channel(v, "Y"), fconst(0.f)) : v; };
    if (op == "normalize" || op == "magnitude") {
      Out v = vmath(op == "normalize" ? ccl::NODE_VECTOR_MATH_NORMALIZE : ccl::NODE_VECTOR_MATH_LENGTH,
                    planar(source(n, "in", VtValue(GfVec3f(0.f)))));
      return ret(v);
    }
    if (op == "distance" || op == "dotproduct" || op == "crossproduct" || op == "reflect") {
      const auto kind = op == "distance"     ? ccl::NODE_VECTOR_MATH_DISTANCE :
                        op == "dotproduct"   ? ccl::NODE_VECTOR_MATH_DOT_PRODUCT :
                        op == "crossproduct" ? ccl::NODE_VECTOR_MATH_CROSS_PRODUCT :
                                               ccl::NODE_VECTOR_MATH_REFLECT;
      return ret(vmath(kind, planar(source(n, "in1", VtValue(GfVec3f(0.f)))),
                       planar(source(n, "in2", VtValue(GfVec3f(0.f))))));
    }

    // colour and range adjustments
    if (op == "contrast") {
      return generic(def, n, {{"in", 0.f}, {"amount", 1.f}, {"pivot", 0.5f}}, [&](auto const &v) {
        Out shifted = math(ccl::NODE_MATH_SUBTRACT, v[0], v[2]);
        return math(ccl::NODE_MATH_MULTIPLY_ADD, shifted, v[1], v[2]);
      });
    }
    if (op == "range") {
      const bool gammaOne = !linked(n, "gamma") && param<float>(n, "gamma", 1.f) == 1.f;
      const bool clampOut = !linked(n, "doclamp") && param<bool>(n, "doclamp", false);
      return generic(
          def, n,
          {{"in", 0.f}, {"inlow", 0.f}, {"inhigh", 1.f}, {"gamma", 1.f}, {"outlow", 0.f}, {"outhigh", 1.f}},
          [&](auto const &v) {
            Out t = mapRange(false, v[0], v[1], v[2]);
            if (!gammaOne) {
              Out magnitude = math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_ABSOLUTE, t),
                                   math(ccl::NODE_MATH_DIVIDE, fconst(1.f), v[3]));
              t = math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_SIGN, t), magnitude);
            }
            auto *range = _graph->create_node<ccl::MapRangeNode>();
            range->set_range_type(ccl::NODE_MAP_RANGE_LINEAR);
            range->set_clamp(clampOut);
            _graph->connect(t, range->input("Value"));
            _graph->connect(v[4], range->input("To Min"));
            _graph->connect(v[5], range->input("To Max"));
            return range->output("Result");
          });
    }
    if (op == "saturate") {
      Out in = source(n, "in", VtValue(GfVec3f(0.f)));
      Out gray = vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, in,
                       source(n, "lumacoeffs", VtValue(GfVec3f(0.2722287168f, 0.6740817658f, 0.0536895174f))));
      Out delta = vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, in, gray);
      return ret(vmath(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD, delta, source(n, "amount", VtValue(1.f)), gray));
    }
    if (op == "hsvadjust") {
      auto *split = _graph->create_node<ccl::SeparateColorNode>();
      split->set_color_type(ccl::NODE_COMBSEP_COLOR_HSV);
      _graph->connect(source(n, "in", VtValue(GfVec3f(0.f))), split->input("Color"));
      Out amount = source(n, "amount", VtValue(GfVec3f(0.f, 1.f, 1.f)));
      auto *join = _graph->create_node<ccl::CombineColorNode>();
      join->set_color_type(ccl::NODE_COMBSEP_COLOR_HSV);
      _graph->connect(math(ccl::NODE_MATH_ADD, split->output("Red"), channel(amount, "X")), join->input("Red"));
      _graph->connect(math(ccl::NODE_MATH_MULTIPLY, split->output("Green"), channel(amount, "Y")), join->input("Green"));
      _graph->connect(math(ccl::NODE_MATH_MULTIPLY, split->output("Blue"), channel(amount, "Z")), join->input("Blue"));
      return ret(join->output("Color"));
    }
    if (op == "rgbtohsv") {
      auto *split = _graph->create_node<ccl::SeparateColorNode>();
      split->set_color_type(ccl::NODE_COMBSEP_COLOR_HSV);
      _graph->connect(source(n, "in", VtValue(GfVec3f(0.f))), split->input("Color"));
      return ret(combine(split->output("Red"), split->output("Green"), split->output("Blue")));
    }
    if (op == "hsvtorgb") {
      Out in = source(n, "in", VtValue(GfVec3f(0.f)));
      auto *join = _graph->create_node<ccl::CombineColorNode>();
      join->set_color_type(ccl::NODE_COMBSEP_COLOR_HSV);
      _graph->connect(channel(in, "X"), join->input("Red"));
      _graph->connect(channel(in, "Y"), join->input("Green"));
      _graph->connect(channel(in, "Z"), join->input("Blue"));
      return ret(join->output("Color"));
    }
    if (is(def, {"screen", "dodge", "burn", "overlay"}) && (type == "float" || type == "color3" || type == "color4")) {
      auto *mix = _graph->create_node<ccl::MixColorNode>();
      mix->set_blend_type(op == "screen" ? ccl::NODE_MIX_SCREEN :
                          op == "dodge"  ? ccl::NODE_MIX_DODGE :
                          op == "burn"   ? ccl::NODE_MIX_BURN :
                                           ccl::NODE_MIX_OVERLAY);
      input(mix, "Factor", n, "mix", VtValue(1.f));
      input(mix, "A", n, "bg", VtValue(GfVec3f(0.f)));
      input(mix, "B", n, "fg", VtValue(GfVec3f(0.f)));
      _pendingOutput = "Result";
      return mix;
    }

    // texture coordinates
    if (op == "place2d" || op == "rotate2d") {
      // place2d's texcoord defaults to (0, 0), not to the UV map: stdlib_defs.mtlx declares value "0.0, 0.0", no defaultgeomprop
      Out uv = source(n, op == "place2d" ? "texcoord" : "in", VtValue(GfVec3f(0.f)));
      auto rotate = [&](Out v, Out degrees) {  // MaterialX turns clockwise
        auto *node = _graph->create_node<ccl::VectorRotateNode>();
        node->set_rotate_type(ccl::NODE_VECTOR_ROTATE_TYPE_AXIS_Z);
        _graph->connect(v, node->input("Vector"));
        _graph->connect(math(ccl::NODE_MATH_MULTIPLY, degrees, fconst(-float(M_PI) / 180.f)),
                        node->input("Angle"));
        return node->output("Vector");
      };
      if (op == "rotate2d") {
        return ret(rotate(uv, source(n, "amount", VtValue(0.f))));
      }
      Out pivot = source(n, "pivot", VtValue(GfVec2f(0.f)));
      Out scale = source(n, "scale", VtValue(GfVec2f(1.f)));
      Out offset = source(n, "offset", VtValue(GfVec2f(0.f)));
      Out degrees = source(n, "rotate", VtValue(0.f));
      Out local = vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, uv, pivot);
      Out result;
      if (param<int>(n, "operationorder", 0) == 0) {  // scale, rotate, then offset
        Out scaled = vmath(ccl::NODE_VECTOR_MATH_DIVIDE, local, scale);
        result = vmath(ccl::NODE_VECTOR_MATH_ADD,
                       vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, rotate(scaled, degrees), offset), pivot);
      }
      else {
        Out moved = vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, local, offset);
        result = vmath(ccl::NODE_VECTOR_MATH_ADD,
                       vmath(ccl::NODE_VECTOR_MATH_DIVIDE, rotate(moved, degrees), scale), pivot);
      }
      return ret(result);
    }
    if (op == "ramp4") {
      auto *split = _graph->create_node<ccl::SeparateXYZNode>();
      texcoord(split, "Vector", n);
      auto blend = [&](Out a, Out b, Out fac) {
        auto *mix = _graph->create_node<ccl::MixColorNode>();
        mix->set_use_clamp(true);
        _graph->connect(fac, mix->input("Factor"));
        _graph->connect(a, mix->input("A"));
        _graph->connect(b, mix->input("B"));
        return mix->output("Result");
      };
      Out top = blend(source(n, "valuetl", VtValue(0.f)), source(n, "valuetr", VtValue(0.f)), split->output("X"));
      Out bottom = blend(source(n, "valuebl", VtValue(0.f)), source(n, "valuebr", VtValue(0.f)), split->output("X"));
      // as in the node graph of MaterialX: v = 0 gives the bottom values
      return ret(blend(bottom, top, split->output("Y")));
    }
    if (op == "splitlr" || op == "splittb") {
      auto *split = _graph->create_node<ccl::SeparateXYZNode>();
      texcoord(split, "Vector", n);
      const bool horizontal = op == "splitlr";
      auto *step = _graph->create_node<ccl::MathNode>();
      step->set_math_type(ccl::NODE_MATH_GREATER_THAN);
      _graph->connect(split->output(horizontal ? "X" : "Y"), step->input("Value1"));
      input(step, "Value2", n, "center", VtValue(0.5f));
      auto *mix = _graph->create_node<ccl::MixColorNode>();
      _graph->connect(step->output("Value"), mix->input("Factor"));
      input(mix, "A", n, horizontal ? "valuel" : "valuet", VtValue(0.f));
      input(mix, "B", n, horizontal ? "valuer" : "valueb", VtValue(0.f));
      _pendingOutput = "Result";
      return mix;
    }

    // noise
    if (op == "noise2d" || op == "noise3d" || op == "fractal2d" || op == "fractal3d") {
      const bool flat = op.back() == 'd' && op[op.size() - 2] == '2';
      const bool fractal = op.rfind("fractal", 0) == 0;
      auto *noise = _graph->create_node<ccl::NoiseTextureNode>();
      noise->set_dimensions(flat ? 2 : 3);
      noise->set_use_normalize(false);  // signed sum of octaves, as MaterialX
      noise->input("Scale")->set(1.f);
      noise->input("Detail")->set(fractal ? float(std::max(param<int>(n, "octaves", 3), 1) - 1) : 0.f);
      noise->input("Roughness")->set(fractal ? param<float>(n, "diminish", 0.5f) : 0.5f);
      noise->input("Lacunarity")->set(fractal ? param<float>(n, "lacunarity", 2.f) : 2.f);
      if (flat) {
        texcoord(noise, "Vector", n);
      }
      else if (linked(n, "position")) {
        input(noise, "Vector", n, "position");
      }
      else {
        auto *coords = _graph->create_node<ccl::TextureCoordinateNode>();
        _graph->connect(coords->output("Object"), noise->input("Vector"));
      }
      const bool single = isScalar(type);
      Out value = noise->output(single ? "Fac" : "Color");
      Out amplitude = source(n, "amplitude", VtValue(1.f));
      if (fractal) {
        return ret(single ? math(ccl::NODE_MATH_MULTIPLY, value, amplitude) :
                            vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, value, amplitude));
      }
      Out pivot = source(n, "pivot", VtValue(0.f));
      return ret(single ? math(ccl::NODE_MATH_MULTIPLY_ADD, value, amplitude, pivot) :
                          vmath(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD, value, amplitude, pivot));
    }
    if (op == "cellnoise2d" || op == "cellnoise3d") {
      // MaterialX's hash of the integer cell (core patch 0024: White Noise dimensions MX2D = 5 and MX3D = 6, they floor the position)
      auto *noise = _graph->create_node<ccl::WhiteNoiseTextureNode>();
      noise->set_dimensions(op == "cellnoise2d" ? 5 : 6);
      Out position;
      if (op == "cellnoise2d") {
        auto *split = _graph->create_node<ccl::SeparateXYZNode>();
        if (!linked(n, "texcoord") && n.parameters.count(TfToken("texcoord"))) {  // an authored constant
          input(split, "Vector", n, "texcoord");
        }
        else {
          texcoord(split, "Vector", n);
        }
        position = combine(split->output("X"), split->output("Y"), fconst(0.f));
      }
      else if (linked(n, "position") || n.parameters.count(TfToken("position"))) {
        position = source(n, "position", VtValue(GfVec3f(0.f)));
      }
      else {
        auto *coords = _graph->create_node<ccl::TextureCoordinateNode>();
        position = coords->output("Object");
      }
      _graph->connect(position, noise->input("Vector"));
      _pendingOutput = "Value";
      return noise;
    }
    if (op == "worleynoise2d" || op == "worleynoise3d") {
      const bool flat = op == "worleynoise2d";
      auto make = [&](ccl::NodeVoronoiFeature feature) {
        auto *voronoi = _graph->create_node<ccl::VoronoiTextureNode>();
        voronoi->set_dimensions(flat ? 2 : 3);
        voronoi->set_feature(feature);
        voronoi->set_use_normalize(false);
        voronoi->input("Scale")->set(1.f);
        input(voronoi, "Randomness", n, "jitter", VtValue(1.f));
        if (flat) {
          texcoord(voronoi, "Vector", n);
        }
        else if (linked(n, "position")) {
          input(voronoi, "Vector", n, "position");
        }
        else {
          auto *coords = _graph->create_node<ccl::TextureCoordinateNode>();
          _graph->connect(coords->output("Object"), voronoi->input("Vector"));
        }
        return voronoi;
      };
      ccl::VoronoiTextureNode *first = make(ccl::NODE_VORONOI_F1);
      if (type == "float") {
        _pendingOutput = param<int>(n, "style", 0) == 0 ? "Distance" : "Color";
        return first;
      }
      // F1 and F2 (Cycles has no F3: the third channel repeats F2)
      ccl::VoronoiTextureNode *second = make(ccl::NODE_VORONOI_F2);
      Out f1 = first->output("Distance"), f2 = second->output("Distance");
      return ret(combine(f1, f2, type == "vector3" ? f2 : fconst(0.f)));
    }

    // conditionals
    if (op == "switch") {
      Out result = nullptr;
      Out which = source(n, "which", VtValue(0.f));
      for (int i = 1; i <= 10; ++i) {
        const std::string name = "in" + std::to_string(i);
        if (!linked(n, name.c_str()) && n.parameters.find(TfToken(name)) == n.parameters.end() && i > 1) {
          continue;
        }
        Out value = source(n, name.c_str(), VtValue(0.f));
        if (!result) {
          result = value;
          continue;
        }
        // which < 1 selects in1; in2 for 1 <= which < 2 ...
        auto *above = _graph->create_node<ccl::MathNode>();
        above->set_math_type(ccl::NODE_MATH_GREATER_THAN);
        _graph->connect(which, above->input("Value1"));
        above->input("Value2")->set(float(i - 1) - 0.5f);
        auto *mix = _graph->create_node<ccl::MixColorNode>();
        _graph->connect(above->output("Value"), mix->input("Factor"));
        _graph->connect(result, mix->input("A"));
        _graph->connect(value, mix->input("B"));
        result = mix->output("Result");
      }
      return ret(result);
    }

    if (op == "tiledimage") {  // (texcoord * uvtiling - uvoffset) / realworldimagesize * realworldtilesize
      Out uv = linked(n, "texcoord") ? linkedOutput(n, "texcoord") : _graph->create_node<ccl::UVMapNode>()->output("UV");
      uv = vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, uv, source(n, "uvtiling", VtValue(GfVec2f(1.f)))),
                 source(n, "uvoffset", VtValue(GfVec2f(0.f))));
      if (param<GfVec2f>(n, "realworldimagesize", GfVec2f(1.f)) != GfVec2f(1.f) ||
          param<GfVec2f>(n, "realworldtilesize", GfVec2f(1.f)) != GfVec2f(1.f))
      {
        uv = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY,
                   vmath(ccl::NODE_VECTOR_MATH_DIVIDE, uv, source(n, "realworldimagesize", VtValue(GfVec2f(1.f)))),
                   source(n, "realworldtilesize", VtValue(GfVec2f(1.f))));
      }
      return materialxImage(def, n, uv);
    }
    if (op == "triplanarprojection") {  // one image box-projected along the object axes
      if (_reported.insert(id + ":planes").second) {
        auto path = [&](char const *name) {
          auto it = n.parameters.find(TfToken(name));
          return it != n.parameters.end() && it->second.IsHolding<SdfAssetPath>() ?
                     it->second.UncheckedGet<SdfAssetPath>().GetAssetPath() :
                     std::string();
        };
        if (path("filex") != path("filey") || path("filex") != path("filez")) {
          TF_WARN("triplanarprojection: only the image of 'filex' is used for the three planes");
        }
      }
      ccl::ShaderNode *texture = materialxImage(def, n, nullptr, "filex", true);
      if (linked(n, "position")) {
        input(texture, "Vector", n, "position");
      }
      else {
        auto *coords = _graph->create_node<ccl::TextureCoordinateNode>();
        _graph->connect(coords->output("Object"), texture->input("Vector"));
      }
      return texture;
    }

    if (op == "swizzle") {  // ND_swizzle_<from>_<to>: channels such as "bgr", "rrr", "xy", "rgb1"
      Out in = source(n, "in", VtValue(GfVec3f(0.f)));
      const std::string channels = param<std::string>(n, "channels", "rgb");
      Out picked[3] = {nullptr, nullptr, nullptr};
      for (size_t i = 0; i < channels.size() && i < 3; i++) {
        const char c = channels[i];
        picked[i] = (c == 'r' || c == 'x') ? channel(in, "X") :
                    (c == 'g' || c == 'y') ? channel(in, "Y") :
                    (c == 'b' || c == 'z') ? channel(in, "Z") :
                                             fconst(c == '1' || c == 'a' || c == 'w' ? 1.f : 0.f);
      }
      for (Out &o : picked) {
        o = o ? o : fconst(0.f);
      }
      return ret(channels.size() == 1 ? picked[0] : combine(picked[0], picked[1], picked[2]));
    }
    if (id == "ND_ambientocclusion_float") {
      auto *ao = _graph->create_node<ccl::AmbientOcclusionNode>();
      ao->input("Distance")->set(std::min(param<float>(n, "maxdistance", 1e4f), 1e4f));
      _pendingOutput = "AO";
      return ao;
    }
    if (id == "ND_hmtlxcomplementcolor_vector3") {
      // Houdini's complement colour: reflects the chromaticity (xy) of the colour through the D65
      // white point and keeps its luminance Y, so a white smoke stays white
      Out rgb = source(n, "in", VtValue(GfVec3f(0.f)));
      auto dot = [&](float a, float b, float c) {
        return vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, rgb, vconst(GfVec3f(a, b, c)));
      };
      Out X = dot(0.412391f, 0.357584f, 0.180481f);
      Out Y = dot(0.212639f, 0.715169f, 0.0721923f);
      Out Z = dot(0.0193308f, 0.119195f, 0.950532f);
      Out sum = math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_ADD, X, Y), Z);
      Out x = math(ccl::NODE_MATH_SUBTRACT, fconst(2.f * 0.3127f), math(ccl::NODE_MATH_DIVIDE, X, sum));
      Out y = math(ccl::NODE_MATH_SUBTRACT, fconst(2.f * 0.329f), math(ccl::NODE_MATH_DIVIDE, Y, sum));
      Out scale = math(ccl::NODE_MATH_DIVIDE, Y, y);  // Y / y' (zero if y' is zero)
      Out X2 = math(ccl::NODE_MATH_MULTIPLY, scale, x);
      Out Z2 = math(ccl::NODE_MATH_MULTIPLY, scale, math(ccl::NODE_MATH_SUBTRACT, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), x), y));
      Out xyz = combine(X2, Y, Z2);
      auto dotInv = [&](float a, float b, float c) {
        return vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, xyz, vconst(GfVec3f(a, b, c)));
      };
      Out result = combine(dotInv(3.24097f, -1.53738f, -0.498611f), dotInv(-0.969244f, 1.87597f, 0.0415551f),
                           dotInv(0.0556301f, -0.203977f, 1.05697f));
      return ret(result);
    }
    if (id == "ND_hmtlxbias_float") {  // x ^ (log(bias) / log(0.5))
      return ret(math(ccl::NODE_MATH_POWER, source(n, "in", VtValue(0.f)),
                      math(ccl::NODE_MATH_LOGARITHM, source(n, "bias", VtValue(0.5f)), fconst(0.5f))));
    }
    if (id == "ND_hmtlxgain_float") {
      Out x = source(n, "in", VtValue(0.f));
      Out inv = math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), source(n, "gain", VtValue(0.5f)));
      auto bias = [&](Out v) {
        return math(ccl::NODE_MATH_POWER, v, math(ccl::NODE_MATH_LOGARITHM, inv, fconst(0.5f)));
      };
      Out low = math(ccl::NODE_MATH_DIVIDE, bias(math(ccl::NODE_MATH_MULTIPLY, x, fconst(2.f))), fconst(2.f));
      Out high = math(ccl::NODE_MATH_SUBTRACT, fconst(1.f),
                      math(ccl::NODE_MATH_DIVIDE,
                           bias(math(ccl::NODE_MATH_SUBTRACT, fconst(2.f), math(ccl::NODE_MATH_MULTIPLY, x, fconst(2.f)))),
                           fconst(2.f)));
      auto *mix = _graph->create_node<ccl::MixColorNode>();
      _graph->connect(math(ccl::NODE_MATH_GREATER_THAN, x, fconst(0.5f)), mix->input("Factor"));
      _graph->connect(low, mix->input("A"));
      _graph->connect(high, mix->input("B"));
      return ret(mix->output("Result"));
    }

    // logic on 0/1 values
    if (id == "ND_logical_and" || id == "ND_logical_or" || id == "ND_logical_xor" || id == "ND_logical_not") {
      Out a = source(n, "in1", VtValue(0.f));
      if (id == "ND_logical_not") {
        return ret(math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), a));
      }
      Out b = source(n, "in2", VtValue(0.f));
      if (id == "ND_logical_and") {
        return ret(math(ccl::NODE_MATH_MINIMUM, a, b));
      }
      if (id == "ND_logical_or") {
        return ret(math(ccl::NODE_MATH_MAXIMUM, a, b));
      }
      return ret(math(ccl::NODE_MATH_ABSOLUTE, math(ccl::NODE_MATH_SUBTRACT, a, b)));
    }

    // colour space transforms between common encodings and linear Rec.709
    if (op == "srgb_texture_to_lin_rec709") {
      return generic(def, n, {{"in", 0.f}}, [&](auto const &v) {
        Out low = math(ccl::NODE_MATH_DIVIDE, v[0], fconst(12.92f));
        Out shifted = math(ccl::NODE_MATH_DIVIDE, math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_ADD, v[0], fconst(0.055f)), fconst(0.f)), fconst(1.055f));
        Out high = math(ccl::NODE_MATH_POWER, shifted, fconst(2.4f));
        auto *mix = _graph->create_node<ccl::MixColorNode>();
        _graph->connect(math(ccl::NODE_MATH_GREATER_THAN, v[0], fconst(0.04045f)), mix->input("Factor"));
        _graph->connect(low, mix->input("A"));
        _graph->connect(high, mix->input("B"));
        return mix->output("Result");
      });
    }
    if (op == "g22_rec709_to_lin_rec709" || op == "g18_rec709_to_lin_rec709" ||
        op == "rec709_display_to_lin_rec709")
    {
      const float gamma = op[1] == '2' ? 2.2f : op[1] == '1' ? 1.8f : 2.4f;
      return generic(def, n, {{"in", 0.f}}, [&](auto const &v) {
        return math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_MAXIMUM, v[0], fconst(0.f)), fconst(gamma));
      });
    }

    if (op == "plus" || op == "difference") {
      auto *mix = _graph->create_node<ccl::MixColorNode>();
      mix->set_blend_type(op == "plus" ? ccl::NODE_MIX_ADD : ccl::NODE_MIX_DIFF);
      input(mix, "Factor", n, "mix", VtValue(1.f));
      input(mix, "A", n, "bg", VtValue(GfVec3f(0.f)));
      input(mix, "B", n, "fg", VtValue(GfVec3f(0.f)));
      _pendingOutput = "Result";
      return mix;
    }
    if (op == "rotate3d") {
      auto *node = _graph->create_node<ccl::VectorRotateNode>();
      node->set_rotate_type(ccl::NODE_VECTOR_ROTATE_TYPE_AXIS);
      input(node, "Vector", n, "in", VtValue(GfVec3f(0.f)));
      input(node, "Axis", n, "axis", VtValue(GfVec3f(0.f, 1.f, 0.f)));
      // MaterialX rotates the other way round (v' = v * M)
      _graph->connect(math(ccl::NODE_MATH_MULTIPLY, source(n, "amount", VtValue(0.f)), fconst(-float(M_PI) / 180.f)),
                      node->input("Angle"));
      _pendingOutput = "Vector";
      return node;
    }
    if (id == "ND_roughness_anisotropy") {
      Out r = source(n, "roughness", VtValue(0.f));
      Out a = source(n, "anisotropy", VtValue(0.f));
      Out sq = math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_MULTIPLY, r, r), fconst(1e-4f));
      auto *clamp = _graph->create_node<ccl::ClampNode>();
      _graph->connect(a, clamp->input("Value"));
      clamp->input("Min")->set(0.f);
      clamp->input("Max")->set(0.98f);
      Out aspect = math(ccl::NODE_MATH_SQRT, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), clamp->output("Result")));
      Out x = math(ccl::NODE_MATH_MINIMUM, math(ccl::NODE_MATH_DIVIDE, sq, aspect), fconst(1.f));
      Out y = math(ccl::NODE_MATH_MULTIPLY, sq, aspect);
      return ret(combine(x, y, fconst(0.f)));
    }
    if (id == "ND_artistic_ior") {
      // ior and extinction coefficient of a conductor from its reflectivity and edge colour (MaterialX)
      Out reflectivity = source(n, "reflectivity", VtValue(GfVec3f(0.947f, 0.776f, 0.371f)));
      Out edge = source(n, "edge_color", VtValue(GfVec3f(1.f, 0.982f, 0.753f)));
      Out iorOut = nullptr, kOut = nullptr;
      std::vector<Out> iors, ks;
      for (char const *c : {"X", "Y", "Z"}) {
        Out r = math(ccl::NODE_MATH_MINIMUM, channel(reflectivity, c), fconst(0.99f)), e = channel(edge, c);
        Out rs = math(ccl::NODE_MATH_SQRT, r);
        Out nmin = math(ccl::NODE_MATH_DIVIDE, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), r), math(ccl::NODE_MATH_ADD, fconst(1.f), r));
        Out nmax = math(ccl::NODE_MATH_DIVIDE, math(ccl::NODE_MATH_ADD, fconst(1.f), rs), math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), rs));
        Out ior = math(ccl::NODE_MATH_ADD, nmax, math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_SUBTRACT, nmin, nmax), e));
        Out np1 = math(ccl::NODE_MATH_ADD, ior, fconst(1.f)), nm1 = math(ccl::NODE_MATH_SUBTRACT, ior, fconst(1.f));
        Out top = math(ccl::NODE_MATH_SUBTRACT, math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_MULTIPLY, np1, np1), r),
                       math(ccl::NODE_MATH_MULTIPLY, nm1, nm1));
        Out k2 = math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_DIVIDE, top, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), r)), fconst(0.f));
        iors.push_back(ior);
        ks.push_back(math(ccl::NODE_MATH_SQRT, k2));
      }
      iorOut = combine(iors[0], iors[1], iors[2]);
      kOut = combine(ks[0], ks[1], ks[2]);
      _curNamed["ior"] = iorOut;
      _curNamed["extinction"] = kOut;
      return ret(iorOut);
    }
    if (id == "ND_blackbody") {
      // Cycles' node is the colour at unit luminance. Karma's is scaled by the temperature: measured
      // against Karma 21, the luminance is 33.9 * (T / 6500)^4 up to 6500 K and constant above
      Out temperature = source(n, "temperature", VtValue(5000.f));
      auto *blackbody = _graph->create_node<ccl::BlackbodyNode>();
      _graph->connect(temperature, blackbody->input("Temperature"));
      Out ratio = math(ccl::NODE_MATH_MINIMUM, math(ccl::NODE_MATH_DIVIDE, temperature, fconst(6500.f)), fconst(1.f));
      Out scale = math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_POWER, ratio, fconst(4.f)), fconst(33.9f));
      return ret(vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, blackbody->output("Color"), combine(scale, scale, scale)));
    }

    // displacement of the surface
    if (op == "displacement" && (type == "float" || type == "vector3")) {
      if (type == "float") {
        auto *displacement = _graph->create_node<ccl::DisplacementNode>();
        displacement->set_space(ccl::NODE_NORMAL_MAP_OBJECT);
        input(displacement, "Height", n, "displacement", VtValue(0.f));
        displacement->input("Midlevel")->set(0.f);
        input(displacement, "Scale", n, "scale", VtValue(1.f));
        _pendingOutput = "Displacement";
        return displacement;
      }
      // MaterialX's vector is in (dPdu, dPdv, N) tangent space, as Karma reads it: along the uv tangent, the bitangent and the
      // normal. Cycles' tangent space is (tangent, normal, bitangent): y and z swap
      auto *displacement = _graph->create_node<ccl::VectorDisplacementNode>();
      displacement->set_space(ccl::NODE_NORMAL_MAP_TANGENT);
      Out vector = source(n, "displacement", VtValue(GfVec3f(0.f)));
      _graph->connect(combine(channel(vector, "X"), channel(vector, "Z"), channel(vector, "Y")), displacement->input("Vector"));
      displacement->input("Midlevel")->set(0.f);
      input(displacement, "Scale", n, "scale", VtValue(1.f));
      _pendingOutput = "Displacement";
      return displacement;
    }
    if (op == "bump") {
      auto *bump = _graph->create_node<ccl::BumpNode>();
      input(bump, "Height", n, "height", VtValue(0.f));
      input(bump, "Distance", n, "scale", VtValue(1.f));
      input(bump, "Normal", n, "normal");
      _pendingOutput = "Normal";
      return bump;
    }
    return nullptr;
  }


  // ---- values folded on the host: matrices and arrays ----
  // Cycles has no matrix or array sockets. In a material network they are authored constants or results of other
  // matrix nodes of constants (creatematrix, multiply, invertmatrix ...), so they are evaluated here and the nodes that
  // read them (transformmatrix, determinant, extract, curveadjust) get the folded value.

  /// Row-major 3x3 or 4x4 matrix.
  struct Mat {
    int size = 0;
    double m[16] = {};
  };

  /// "matrix33", "matrix44I" (the integer-selector variants) -> 3 or 4, 0 for any other type.
  static int matrixSize(std::string const &type)
  {
    return type.rfind("matrix33", 0) == 0 ? 3 : type.rfind("matrix44", 0) == 0 ? 4 : 0;
  }

  static Mat matrixFill(int size, bool identity)
  {
    Mat r;
    r.size = size;
    for (int i = 0; identity && i < size; i++) {
      r.m[i * size + i] = 1.0;
    }
    return r;
  }

  static GfMatrix3d toGf3(Mat const &a)
  {
    GfMatrix3d g;
    for (int i = 0; i < 9; i++) {
      g[i / 3][i % 3] = a.m[i];
    }
    return g;
  }

  static GfMatrix4d toGf4(Mat const &a)
  {
    GfMatrix4d g;
    for (int i = 0; i < 16; i++) {
      g[i / 4][i % 4] = a.m[i];
    }
    return g;
  }

  static Mat fromGf(GfMatrix3d const &g)
  {
    Mat r = matrixFill(3, false);
    for (int i = 0; i < 9; i++) {
      r.m[i] = g[i / 3][i % 3];
    }
    return r;
  }

  static Mat fromGf(GfMatrix4d const &g)
  {
    Mat r = matrixFill(4, false);
    for (int i = 0; i < 16; i++) {
      r.m[i] = g[i / 4][i % 4];
    }
    return r;
  }

  /// The authored value of an input, following connections through constant and dot nodes.
  bool constantValue(HdMaterialNode2 const &n, char const *name, VtValue &out, int depth = 0) const
  {
    auto connection = n.inputConnections.find(TfToken(name));
    if (connection != n.inputConnections.end() && !connection->second.empty()) {
      HdMaterialNode2 const *up = find(connection->second.front().upstreamNode);
      if (!up || depth > 16) {
        return false;
      }
      const std::string id = canonicalId(up->nodeTypeId.GetString());
      if (id.rfind("ND_constant_", 0) == 0) {
        return constantValue(*up, "value", out, depth + 1);
      }
      if (id.rfind("ND_dot_", 0) == 0) {
        return constantValue(*up, "in", out, depth + 1);
      }
      return false;
    }
    auto it = n.parameters.find(TfToken(name));
    if (it == n.parameters.end()) {
      return false;
    }
    out = it->second;
    return true;
  }

  float constantFloat(HdMaterialNode2 const &n, char const *name, float fallback) const
  {
    VtValue v;
    if (constantValue(n, name, v)) {
      if (VtValue f = VtValue::Cast<float>(v); !f.IsEmpty()) {
        return f.UncheckedGet<float>();
      }
    }
    return fallback;
  }

  /// A vector input as four components (missing ones 0), from a constant.
  void constantVector(HdMaterialNode2 const &n, char const *name, double v[4]) const
  {
    VtValue value;
    v[0] = v[1] = v[2] = v[3] = 0.0;
    if (!constantValue(n, name, value)) {
      return;
    }
    if (value.IsHolding<GfVec3f>()) {
      for (int i = 0; i < 3; i++) {
        v[i] = value.UncheckedGet<GfVec3f>()[i];
      }
    }
    else if (value.IsHolding<GfVec4f>()) {
      for (int i = 0; i < 4; i++) {
        v[i] = value.UncheckedGet<GfVec4f>()[i];
      }
    }
    else if (value.IsHolding<GfVec2f>()) {
      v[0] = value.UncheckedGet<GfVec2f>()[0];
      v[1] = value.UncheckedGet<GfVec2f>()[1];
    }
  }

  /// A matrix input: the constant it holds, or the matrix a connected matrix node evaluates to. Missing: the identity
  /// (the default of the definitions) or zeros for the selector nodes' inputs.
  bool matrixValue(HdMaterialNode2 const &n, char const *name, int size, Mat &out, bool zeroDefault = false, int depth = 0) const
  {
    out = matrixFill(size, !zeroDefault);
    auto connection = n.inputConnections.find(TfToken(name));
    if (connection != n.inputConnections.end() && !connection->second.empty()) {
      HdMaterialNode2 const *up = find(connection->second.front().upstreamNode);
      if (!up || depth > 16) {
        return false;
      }
      Mat r;
      if (matrixNode(*up, canonicalId(up->nodeTypeId.GetString()), r, depth + 1) && r.size == size) {
        out = r;
        return true;
      }
      return false;
    }
    auto it = n.parameters.find(TfToken(name));
    if (it == n.parameters.end()) {
      return true;
    }
    if (size == 3 && it->second.IsHolding<GfMatrix3d>()) {
      out = fromGf(it->second.UncheckedGet<GfMatrix3d>());
    }
    else if (size == 4 && it->second.IsHolding<GfMatrix4d>()) {
      out = fromGf(it->second.UncheckedGet<GfMatrix4d>());
    }
    return true;
  }

  /// The matrix a node with a matrix output evaluates to (constant, dot, add, subtract, multiply, divide, transpose,
  /// invertmatrix, creatematrix, switch, ifequal, ifgreater, ifgreatereq); false for anything else.
  bool matrixNode(HdMaterialNode2 const &n, std::string const &id, Mat &out, int depth = 0) const
  {
    if (id.rfind("ND_", 0) != 0 || depth > 16) {
      return false;
    }
    const NodeDef def = parseNodeDef(id);
    const int size = matrixSize(def.type);
    if (!size) {
      return false;
    }
    const std::string &op = def.op;
    Mat a, b;
    if (op == "constant") {
      return matrixValue(n, "value", size, out, false, depth);
    }
    if (op == "dot") {
      return matrixValue(n, "in", size, out, false, depth);
    }
    if (op == "add" || op == "subtract" || op == "multiply" || op == "divide") {
      if (!matrixValue(n, "in1", size, a, false, depth)) {
        return false;
      }
      out = matrixFill(size, false);
      if (def.floatArg) {
        const float f = constantFloat(n, "in2", op == "multiply" || op == "divide" ? 1.f : 0.f);
        for (int i = 0; i < size * size; i++) {
          out.m[i] = op == "add" ? a.m[i] + f : op == "subtract" ? a.m[i] - f : op == "multiply" ? a.m[i] * f : a.m[i] / f;
        }
        return true;
      }
      if (!matrixValue(n, "in2", size, b, false, depth)) {
        return false;
      }
      if (op == "add" || op == "subtract") {
        for (int i = 0; i < size * size; i++) {
          out.m[i] = op == "add" ? a.m[i] + b.m[i] : a.m[i] - b.m[i];
        }
        return true;
      }
      if (op == "divide") {  // in1 * inverse(in2)
        b = size == 3 ? fromGf(toGf3(b).GetInverse()) : fromGf(toGf4(b).GetInverse());
      }
      out = size == 3 ? fromGf(toGf3(a) * toGf3(b)) : fromGf(toGf4(a) * toGf4(b));
      return true;
    }
    if (op == "transpose" || op == "invertmatrix") {
      if (!matrixValue(n, "in", size, a, false, depth)) {
        return false;
      }
      if (op == "transpose") {
        out = size == 3 ? fromGf(toGf3(a).GetTranspose()) : fromGf(toGf4(a).GetTranspose());
      }
      else {
        out = size == 3 ? fromGf(toGf3(a).GetInverse()) : fromGf(toGf4(a).GetInverse());
      }
      return true;
    }
    if (op == "creatematrix") {  // rows from vectors; the vector3 form of a 4x4 has w = 0 and a last row with w = 1
      const bool four = id.find("vector4") != std::string::npos;
      out = matrixFill(size, false);
      for (int r = 0; r < size; r++) {
        double v[4];
        constantVector(n, ("in" + std::to_string(r + 1)).c_str(), v);
        VtValue present;
        if (!constantValue(n, ("in" + std::to_string(r + 1)).c_str(), present)) {  // definition defaults: identity rows
          v[0] = r == 0; v[1] = r == 1; v[2] = r == 2; v[3] = r == 3 && four;
        }
        for (int c = 0; c < size; c++) {
          out.m[r * size + c] = v[c];
        }
        if (size == 4 && !four) {
          out.m[r * 4 + 3] = r == 3 ? 1.0 : 0.0;
        }
      }
      return true;
    }
    if (op == "switch") {
      const int which = std::clamp(int(std::floor(constantFloat(n, "which", 0.f))), 0, 9);
      return matrixValue(n, ("in" + std::to_string(which + 1)).c_str(), size, out, true, depth);
    }
    if (op == "ifequal" || op == "ifgreater" || op == "ifgreatereq") {
      const float v1 = constantFloat(n, "value1", 1.f), v2 = constantFloat(n, "value2", 0.f);
      const bool yes = op == "ifequal" ? v1 == v2 : op == "ifgreater" ? v1 > v2 : v1 >= v2;
      return matrixValue(n, yes ? "in1" : "in2", size, out, true, depth);
    }
    return false;
  }

  /// A float / vector array input (vector2array, floatarray ...) as flat floats, with the components per element; the
  /// arrayappend nodes in front of it are evaluated.
  bool arrayValue(HdMaterialNode2 const &n, char const *name, std::vector<float> &flat, int &comps, int depth = 0) const
  {
    auto append = [&](VtValue const &v) {
      auto add = [&](auto const &arr, int c) {
        comps = c;
        for (auto const &e : arr) {
          if constexpr (std::is_arithmetic_v<std::decay_t<decltype(e)>>) {
            flat.push_back(float(e));
          }
          else {
            for (int i = 0; i < c; i++) {
              flat.push_back(float(e[i]));
            }
          }
        }
      };
      if (v.IsHolding<VtArray<float>>()) { add(v.UncheckedGet<VtArray<float>>(), 1); }
      else if (v.IsHolding<VtArray<int>>()) { add(v.UncheckedGet<VtArray<int>>(), 1); }
      else if (v.IsHolding<VtArray<GfVec2f>>()) { add(v.UncheckedGet<VtArray<GfVec2f>>(), 2); }
      else if (v.IsHolding<VtArray<GfVec3f>>()) { add(v.UncheckedGet<VtArray<GfVec3f>>(), 3); }
      else if (v.IsHolding<VtArray<GfVec4f>>()) { add(v.UncheckedGet<VtArray<GfVec4f>>(), 4); }
      else if (v.IsHolding<float>()) { comps = 1; flat.push_back(v.UncheckedGet<float>()); }
      else if (v.IsHolding<int>()) { comps = 1; flat.push_back(float(v.UncheckedGet<int>())); }
      else if (v.IsHolding<GfVec2f>()) { comps = 2; flat.push_back(v.UncheckedGet<GfVec2f>()[0]); flat.push_back(v.UncheckedGet<GfVec2f>()[1]); }
      else if (v.IsHolding<GfVec3f>()) { add(std::vector<GfVec3f>{v.UncheckedGet<GfVec3f>()}, 3); }
      else if (v.IsHolding<GfVec4f>()) { add(std::vector<GfVec4f>{v.UncheckedGet<GfVec4f>()}, 4); }
    };
    auto connection = n.inputConnections.find(TfToken(name));
    if (connection != n.inputConnections.end() && !connection->second.empty()) {
      HdMaterialNode2 const *up = find(connection->second.front().upstreamNode);
      if (!up || depth > 16) {
        return false;
      }
      const std::string id = canonicalId(up->nodeTypeId.GetString());
      if (id.rfind("ND_arrayappend_", 0) == 0) {
        return arrayValue(*up, "in1", flat, comps, depth + 1) && arrayValue(*up, "in2", flat, comps, depth + 1);
      }
      if (id.rfind("ND_constant_", 0) == 0 || id.rfind("ND_dot_", 0) == 0) {
        return arrayValue(*up, id.rfind("ND_constant_", 0) == 0 ? "value" : "in", flat, comps, depth + 1);
      }
      return false;
    }
    auto it = n.parameters.find(TfToken(name));
    if (it != n.parameters.end()) {
      append(it->second);
    }
    return true;
  }

  /// Nodes whose operands are matrices or arrays, folded to constants. The matrix-valued nodes themselves produce no
  /// Cycles node: whatever reads them evaluates them (matrixValue).
  ccl::ShaderNode *materialxValues(NodeDef const &def, HdMaterialNode2 const &n)
  {
    const std::string &op = def.op;
    const int size = matrixSize(def.type);
    if (op == "determinant" && size) {
      Mat a;
      matrixValue(n, "in", size, a);
      return ret(fconst(float(size == 3 ? toGf3(a).GetDeterminant() : toGf4(a).GetDeterminant())));
    }
    if (op == "extract" && size) {  // row `index` of the matrix
      Mat a;
      matrixValue(n, "in", size, a);
      const int row = std::clamp(int(constantFloat(n, "index", 0.f)), 0, size - 1);
      return ret(vconst(GfVec3f(float(a.m[row * size]), float(a.m[row * size + 1]), float(a.m[row * size + 2]))));
    }
    return nullptr;
  }

  /// Nodes that have no mapping in materialx() and no graph to expand (see expandNodeGraph): matrix transforms,
  /// compositing on colours without alpha, the surfaces' helper nodes.
  ccl::ShaderNode *materialxExtra(std::string const &id, NodeDef const &def, HdMaterialNode2 const &n)
  {
    const std::string &op = def.op;
    if (op == "transformmatrix") {
      // MaterialX matrices act on row vectors: out_j = sum_i v_i * M[i][j] (a point gets w = 1 with a 4x4 / 2D 3x3)
      const bool four = id == "ND_transformmatrix_vector3M4" || id == "ND_transformmatrix_vector4";
      const bool flat = id == "ND_transformmatrix_vector2M3";
      const int size = four ? 4 : 3;
      Mat matrix;
      matrixValue(n, "mat", size, matrix);
      std::vector<float> m(matrix.m, matrix.m + size * size);
      Out in = source(n, "in", VtValue(GfVec3f(0.f)));
      Out x[3] = {channel(in, "X"), channel(in, "Y"), channel(in, "Z")};
      Out result[3];
      for (int j = 0; j < 3; j++) {
        // translation row for the point forms
        Out sum = nullptr;
        for (int i = 0; i < (flat ? 2 : 3); i++) {
          const float c = m[i * size + j];
          Out term = math(ccl::NODE_MATH_MULTIPLY, x[i], fconst(c));
          sum = sum ? math(ccl::NODE_MATH_ADD, sum, term) : term;
        }
        if (flat || id == "ND_transformmatrix_vector3M4") {
          const float t = m[(flat ? 2 : 3) * size + j];
          sum = math(ccl::NODE_MATH_ADD, sum, fconst(t));
        }
        result[j] = sum;
      }
      return ret(combine(result[0], result[1], flat ? fconst(0.f) : result[2]));
    }
    if (op == "mix" && def.type == "displacementshader") {  // the displacement vectors mixed
      Out bg = linkedOutput(n, "bg"), fg = linkedOutput(n, "fg");
      if (!bg || !fg) {
        return ret(bg ? bg : fg ? fg : vconst(GfVec3f(0.f)));
      }
      Out m = source(n, "mix", VtValue(0.f));
      return ret(vmath(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD, vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, fg, bg), combine(m, m, m), bg));
    }
    if (op == "curveadjust") {
      // Houdini keeps the deprecated definition (a vector2 array of knots, MaterialX 1.39.2 rolled the node back to a proposal) but
      // no generator implements it (Karma renders it black, MDL returns the input): the curve through the knots is linear between
      // them and constant outside, per channel
      std::vector<float> flat;
      int comps = 2;
      arrayValue(n, "knots", flat, comps);
      std::vector<std::pair<float, float>> knots;
      for (size_t i = 0; comps == 2 && i + 1 < flat.size(); i += 2) {
        knots.emplace_back(flat[i], flat[i + 1]);
      }
      std::sort(knots.begin(), knots.end());
      if (knots.size() < 2) {
        return ret(source(n, "in", VtValue(isScalar(def.type) ? VtValue(0.f) : VtValue(GfVec3f(0.f)))));
      }
      auto at = [&](float x) {
        if (x <= knots.front().first) {
          return knots.front().second;
        }
        for (size_t i = 1; i < knots.size(); i++) {
          if (x <= knots[i].first) {
            const float span = knots[i].first - knots[i - 1].first;
            const float t = span > 0.f ? (x - knots[i - 1].first) / span : 1.f;
            return knots[i - 1].second + t * (knots[i].second - knots[i - 1].second);
          }
        }
        return knots.back().second;
      };
      auto curve = [&](Out value) {
        ccl::array<float> table;  // set_curve() takes the data away: one table per node
        table.resize(256);
        for (int i = 0; i < 256; i++) {
          table[i] = at(i / 255.f);
        }
        auto *node = _graph->create_node<ccl::FloatCurveNode>();
        node->set_min_x(0.f);
        node->set_max_x(1.f);
        node->set_extrapolate(false);
        node->set_curve(table);
        node->input("Factor")->set(1.f);
        _graph->connect(value, node->input("Value"));
        return node->output("Value");
      };
      return generic(def, n, {{"in", 0.f}}, [&](auto const &v) { return curve(v[0]); });
    }
    if (op == "minus" && def.type != "color4") {  // as Houdini's definition: mix * (bg - fg) + (1 - mix) * bg
      return generic(def, n, {{"fg", 0.f}, {"bg", 0.f}, {"mix", 1.f}}, [&](auto const &v) {
        Out diff = math(ccl::NODE_MATH_SUBTRACT, v[1], v[0]);
        Out m = math(ccl::NODE_MATH_MULTIPLY, v[2], diff);
        return math(ccl::NODE_MATH_ADD, m, math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), v[2]), v[1]));
      });
    }
    if ((op == "inside" || op == "outside") && def.type != "color4") {
      return generic(def, n, {{"in", 0.f}, {"mask", 1.f}}, [&](auto const &v) {
        return math(ccl::NODE_MATH_MULTIPLY, v[0],
                    op == "inside" ? v[1] : math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), v[1]));
      });
    }
    if (id.rfind("ND_atan2_", 0) == 0 && id.size() > 5 && id.compare(id.size() - 5, 5, "_1_38") == 0) {
      // ND_atan2_float_1_38: the 1.38 names (in1 = y, in2 = x)
      NodeDef newer = parseNodeDef(id.substr(0, id.size() - 5));
      return generic(newer, n, {{"in1", 0.f}, {"in2", 1.f}}, [&](auto const &v) {
        return math(ccl::NODE_MATH_ARCTAN2, v[0], v[1]);
      });
    }
    if (id == "ND_roughness_dual") {  // alpha of each direction from the artist's roughness
      Out r = source(n, "roughness", VtValue(GfVec2f(0.f)));
      return ret(vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, r, r));
    }
    return nullptr;
  }

  // ---- MaterialX node graphs: definitions implemented as a graph of other nodes ----

  /// Value of a MaterialX attribute string ("0.5, 0.2, 0.1" for a color3 ...) as a USD value.
  static VtValue mtlxValue(std::string const &type, std::string const &text)
  {
    std::vector<double> v;
    {
      std::string item;
      for (char c : text + ",") {
        if (c == ',') {
          if (!item.empty()) {
            v.push_back(std::atof(item.c_str()));
          }
          item.clear();
        }
        else {
          item += c;
        }
      }
    }
    auto at = [&](size_t i) { return i < v.size() ? float(v[i]) : 0.f; };
    if (type == "float") {
      return VtValue(at(0));
    }
    if (type == "integer") {
      return VtValue(int(at(0)));
    }
    if (type == "boolean") {
      return VtValue(text == "true");
    }
    if (type == "color3" || type == "vector3") {
      return VtValue(GfVec3f(at(0), at(1), at(2)));
    }
    if (type == "vector2") {
      return VtValue(GfVec2f(at(0), at(1)));
    }
    if (type == "color4" || type == "vector4") {
      return VtValue(GfVec4f(at(0), at(1), at(2), at(3)));
    }
    if (type == "matrix33" && v.size() >= 9) {
      return VtValue(GfMatrix3d(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8]));
    }
    if (type == "matrix44" && v.size() >= 16) {
      return VtValue(GfMatrix4d(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], v[9], v[10], v[11], v[12],
                                v[13], v[14], v[15]));
    }
    if (type == "string" || type == "filename") {
      return VtValue(text);
    }
    return VtValue();
  }

  /// A node whose definition is a MaterialX node graph (ND_circle_float ...) is replaced by the nodes of the graph:
  /// they are added to the overlay as ordinary network nodes and built with the same mapping. The inputs of the
  /// definition are wired to what the node has (connections, authored values) or to the definition's default.
  ccl::ShaderNode *expandNodeGraph(SdfPath const &path, std::string const &id, HdMaterialNode2 const &n)
  {
    mtlxGraph::Graph const *graph = mtlxGraph::find(id);
    if (!graph || graph->outputs.empty()) {
      return nullptr;
    }
    auto innerPath = [&](std::string const &name) {
      return path.AppendChild(TfToken("ng_" + TfMakeValidIdentifier(name)));
    };
    auto port = [&](std::string const &name) -> mtlxGraph::Port const * {
      for (mtlxGraph::Port const &p : graph->ports) {
        if (p.name == name) {
          return &p;
        }
      }
      return nullptr;
    };
    // The geometry a definition input reads when nothing is connected (defaultgeomprop)
    auto geometry = [&](std::string const &prop) -> HdMaterialConnection2 {
      HdMaterialNode2 reader;
      std::string key = prop;
      if (prop == "UV0") {
        reader.nodeTypeId = TfToken("ND_texcoord_vector2");
      }
      else if (prop == "Pobject" || prop == "Pworld") {
        reader.nodeTypeId = TfToken("ND_position_vector3");
        reader.parameters[TfToken("space")] = VtValue(std::string(prop == "Pworld" ? "world" : "object"));
      }
      else if (prop == "Nobject" || prop == "Nworld") {
        reader.nodeTypeId = TfToken("ND_normal_vector3");
        reader.parameters[TfToken("space")] = VtValue(std::string(prop == "Nworld" ? "world" : "object"));
      }
      else if (prop == "Tobject" || prop == "Tworld") {
        reader.nodeTypeId = TfToken("ND_tangent_vector3");
        reader.parameters[TfToken("space")] = VtValue(std::string(prop == "Tworld" ? "world" : "object"));
      }
      else {
        return HdMaterialConnection2();
      }
      const SdfPath p = path.AppendChild(TfToken("geom_" + key));
      _overlay[p] = reader;
      HdMaterialConnection2 c;
      c.upstreamNode = p;
      c.upstreamOutputName = TfToken("out");
      return c;
    };
    // Binds input `key` of an inner node to the input `portName` of the definition
    auto bindPort = [&](HdMaterialNode2 &node, TfToken const &key, std::string const &portName) {
      auto connection = n.inputConnections.find(TfToken(portName));
      if (connection != n.inputConnections.end() && !connection->second.empty()) {
        node.inputConnections[key] = connection->second;
        return;
      }
      auto value = n.parameters.find(TfToken(portName));
      if (value != n.parameters.end()) {
        node.parameters[key] = value->second;
        return;
      }
      if (mtlxGraph::Port const *p = port(portName)) {
        if (!p->defaultGeomProp.empty()) {
          HdMaterialConnection2 c = geometry(p->defaultGeomProp);
          if (!c.upstreamNode.IsEmpty()) {
            node.inputConnections[key] = {c};
            return;
          }
        }
        if (!p->value.empty()) {
          VtValue v = mtlxValue(p->type, p->value);
          if (!v.IsEmpty()) {
            node.parameters[key] = v;
          }
        }
      }
    };
    std::map<std::string, mtlxGraph::Node const *> siblings;
    for (mtlxGraph::Node const &inner : graph->nodes) {
      siblings[inner.name] = &inner;
    }
    for (mtlxGraph::Node const &inner : graph->nodes) {
      HdMaterialNode2 node;
      node.nodeTypeId = TfToken(inner.nodeDef);
      for (mtlxGraph::Input const &in : inner.inputs) {
        const TfToken key(in.name);
        if (!in.nodeName.empty()) {
          auto sibling = siblings.find(in.nodeName);
          if (sibling != siblings.end() && sibling->second->category == "constant" &&
              sibling->second->type.rfind("matrix", 0) == 0)
          {
            for (mtlxGraph::Input const &c : sibling->second->inputs) {  // matrices travel as values
              if (c.name == "value") {
                node.parameters[key] = mtlxValue(c.type, c.value);
              }
            }
            continue;
          }
          HdMaterialConnection2 c;
          c.upstreamNode = innerPath(in.nodeName);
          c.upstreamOutputName = TfToken(in.output.empty() ? "out" : in.output);
          node.inputConnections[key] = {c};
        }
        else if (!in.interfaceName.empty()) {
          bindPort(node, key, in.interfaceName);
        }
        else if (!in.defaultGeomProp.empty()) {
          HdMaterialConnection2 c = geometry(in.defaultGeomProp);
          if (!c.upstreamNode.IsEmpty()) {
            node.inputConnections[key] = {c};
          }
        }
        else if (!in.value.empty()) {
          VtValue v = mtlxValue(in.type, in.value);
          if (!v.IsEmpty()) {
            node.parameters[key] = v;
          }
        }
      }
      _overlay[innerPath(inner.name)] = std::move(node);
    }
    std::map<std::string, Out> results;
    Out first = nullptr;
    for (mtlxGraph::Output const &out : graph->outputs) {
      Out o = nullptr;
      if (!out.nodeName.empty()) {
        o = output(innerPath(out.nodeName), TfToken(out.output.empty() ? "out" : out.output));
      }
      else if (!out.interfaceName.empty()) {
        HdMaterialNode2 carrier;
        bindPort(carrier, TfToken("v"), out.interfaceName);
        o = source(carrier, "v", VtValue(0.f));
      }
      if (o) {
        results[out.name] = o;
        first = first ? first : o;
      }
    }
    if (!first) {
      return nullptr;
    }
    for (auto const &r : results) {
      _curNamed[r.first] = r.second;
    }
    return ret(first);
  }

  // ---- Karma nodes (kma_*), Lama and other Houdini additions ----

  /// closure * weight, for a weight in 0..1: a mix with nothing (an unconnected closure is black)
  Out scaleClosure(Out closure, Out weight)
  {
    auto *mix = _graph->create_node<ccl::MixClosureNode>();
    _graph->connect(weight, mix->input("Fac"));
    _graph->connect(closure, mix->input("Closure2"));
    return mix->output("Closure");
  }

  /// Keys and values of a ramp parameter as a 256 entry table (Cycles' colour ramp). `constant` makes
  /// the steps hold their value; other bases are linear.
  ccl::ShaderNode *rampNode(HdMaterialNode2 const &n, char const *keysName, char const *valuesName, char const *basisName,
                            bool isColor, bool allConstant)
  {
    auto *ramp = _graph->create_node<ccl::RGBRampNode>();
    VtFloatArray keys;
    auto k = n.parameters.find(TfToken(keysName));
    if (k != n.parameters.end()) {
      VtValue v = VtValue::Cast<VtFloatArray>(k->second);
      if (v.IsHolding<VtFloatArray>()) {
        keys = v.UncheckedGet<VtFloatArray>();
      }
    }
    std::vector<GfVec3f> values;
    auto vv = n.parameters.find(TfToken(valuesName));
    if (vv != n.parameters.end()) {
      if (isColor && vv->second.IsHolding<VtVec3fArray>()) {
        for (GfVec3f const &c : vv->second.UncheckedGet<VtVec3fArray>()) {
          values.push_back(c);
        }
      }
      else if (VtValue f = VtValue::Cast<VtFloatArray>(vv->second); f.IsHolding<VtFloatArray>()) {
        for (float c : f.UncheckedGet<VtFloatArray>()) {
          values.push_back(GfVec3f(c));
        }
      }
    }
    std::vector<std::string> basis;
    auto b = n.parameters.find(TfToken(basisName));
    if (b != n.parameters.end()) {
      if (b->second.IsHolding<VtStringArray>()) {
        for (std::string const &s : b->second.UncheckedGet<VtStringArray>()) {
          basis.push_back(s);
        }
      }
      else if (b->second.IsHolding<VtArray<TfToken>>()) {
        for (TfToken const &s : b->second.UncheckedGet<VtArray<TfToken>>()) {
          basis.push_back(s.GetString());
        }
      }
    }
    if (keys.size() < 1 || values.size() < keys.size()) {
      keys = VtFloatArray{0.f, 1.f};
      values = {GfVec3f(0.f), GfVec3f(1.f)};
    }
    bool constant = allConstant;
    for (std::string const &s : basis) {
      constant |= s == "constant";
    }
    constexpr int size = 256;
    ccl::array<ccl::float3> table;
    ccl::array<float> alpha;
    for (int i = 0; i < size; i++) {
      const float t = float(i) / float(size - 1);
      size_t at = 0;
      while (at + 1 < keys.size() && keys[at + 1] <= t) {
        at++;
      }
      GfVec3f c = values[at];
      if (!constant && at + 1 < keys.size() && t > keys[at] && keys[at + 1] > keys[at]) {
        const float w = (t - keys[at]) / (keys[at + 1] - keys[at]);
        c = values[at] * (1.f - w) + values[at + 1] * w;
      }
      table.push_back_slow(ccl::make_float3(c[0], c[1], c[2]));
      alpha.push_back_slow(1.f);
    }
    ramp->set_ramp(table);
    ramp->set_ramp_alpha(alpha);
    ramp->set_interpolate(!constant);
    input(ramp, "Fac", n, "t", VtValue(0.f));
    _pendingOutput = "Color";
    return ramp;
  }


  // ---- Hair: Karma's kma_hair / kma_fur / kma_melanin and MaterialX's Chiang hair nodes ----

  Out mul(Out a, Out b) { return math(ccl::NODE_MATH_MULTIPLY, a, b); }
  Out add(Out a, Out b) { return math(ccl::NODE_MATH_ADD, a, b); }
  Out grey(Out x) { return combine(x, x, x); }

  /// Absorption of Deon's melanin model (MaterialX deon_hair_absorption_from_melanin): the concentration
  /// is a fraction of light absorbed, split between eumelanin and pheomelanin by the redness
  Out melaninAbsorption(Out concentration, Out redness, GfVec3f eumelanin, GfVec3f pheomelanin)
  {
    Out remaining = math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), concentration), fconst(1e-4f));
    Out total = math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_LOGARITHM, remaining, fconst(float(M_E))), fconst(-1.f));
    Out pheo = mul(total, redness);
    Out eu = mul(total, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), redness));
    auto sigma = [](GfVec3f const &c) {
      return GfVec3f(-std::log(c[0]), -std::log(c[1]), -std::log(c[2]));
    };
    Out sum = vmath(ccl::NODE_VECTOR_MATH_ADD, vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, grey(eu), vconst(sigma(eumelanin))),
                    vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, grey(pheo), vconst(sigma(pheomelanin))));
    return vmath(ccl::NODE_VECTOR_MATH_MAXIMUM, sum, vconst(GfVec3f(0.f)));
  }

  /// The denominator of Chiang's colour to absorption conversion for an azimuthal roughness `betaN`
  Out betaFactor(Out betaN)
  {
    Out b2 = mul(betaN, betaN), b3 = mul(b2, betaN), b4 = mul(b2, b2), b5 = mul(b4, betaN);
    Out factor = fconst(5.969f);
    factor = math(ccl::NODE_MATH_SUBTRACT, factor, mul(fconst(0.215f), betaN));
    factor = add(factor, mul(fconst(2.532f), b2));
    factor = math(ccl::NODE_MATH_SUBTRACT, factor, mul(fconst(10.73f), b3));
    factor = add(factor, mul(fconst(5.574f), b4));
    factor = add(factor, mul(fconst(0.245f), b5));
    return factor;
  }

  /// Applies `f` to each channel of a colour or vector
  template<typename F> Out eachChannel(Out v, F f)
  {
    return combine(f(channel(v, "X")), f(channel(v, "Y")), f(channel(v, "Z")));
  }

  /// Absorption that gives `color` after one pass through a hair of azimuthal roughness `betaN`
  /// (MaterialX chiang_hair_absorption_from_color, from Chiang et al.)
  Out colorAbsorption(Out color, Out betaN, Out factor = nullptr)
  {
    if (!factor) {
      factor = betaFactor(betaN);
    }
    Out clamped = vmath(ccl::NODE_VECTOR_MATH_MINIMUM, vmath(ccl::NODE_VECTOR_MATH_MAXIMUM, color, vconst(GfVec3f(0.001f))),
                        vconst(GfVec3f(1.f)));
    Out sigma = eachChannel(clamped, [&](Out c) {
      return math(ccl::NODE_MATH_DIVIDE, math(ccl::NODE_MATH_LOGARITHM, c, fconst(float(M_E))), factor);
    });
    return vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, sigma, sigma);
  }

  /// The colour for Cycles' Tint socket that adds the absorption `sigma`
  Out tintFromAbsorption(Out sigma, Out factor)
  {
    return eachChannel(sigma, [&](Out s) {
      return math(ccl::NODE_MATH_EXPONENT, mul(math(ccl::NODE_MATH_SQRT, s), mul(factor, fconst(-1.f))));
    });
  }

  /// Artist roughness (0..1) whose variance is `v`: MaterialX's chiang_hair_roughness curve, inverted
  static float roughnessFromVariance(float v, bool longitudinal)
  {
    auto curve = [&](float r) {
      if (longitudinal) {
        const float x = 0.726f * r + 0.812f * r * r + 3.7f * std::pow(r, 20.f);
        return x * x;
      }
      return 0.265f * r + 1.194f * r * r + 5.372f * std::pow(r, 22.f);
    };
    float lo = 0.001f, hi = 1.f;
    for (int i = 0; i < 40; i++) {
      const float mid = 0.5f * (lo + hi);
      (curve(mid) < v ? lo : hi) = mid;
    }
    return 0.5f * (lo + hi);
  }

  /// kma_fur's medulla, the core of a fur fibre (Karma: Chiang extended with Yan et al.'s medulla). Cycles' Chiang has no
  /// medulla lobe, so the fibre is a fit built from closures, measured against Karma 22 (M09_fur_medulla):
  /// - the light refracted into the cortex meets the medulla on a share a = opacity min(1, radius ior)^1.3 of the fibre (the
  ///   refracted chord passes within `radius` of the axis; the power fits thin medullas), so that share keeps only the
  ///   cuticle's reflection: mix(Chiang, Chiang R only, a);
  /// - the medulla sends that light back (a Diffuse BSDF) and on (a Translucent BSDF), the shares set by its phase g and
  ///   medulla_diffuse (the tables, fitted on the strand patch lit from the front and from behind), coloured by the cortex
  ///   and medulla pigment it crosses, c = exp(-sigma (1.51 + 0.64 pigment)), taken as c (1.247 - 0.275 c): bright fur
  ///   passes more of that light on between strands in Cycles than in Karma (fitted from melanin 0.1 to 0.8; refitted when hair stopped
  ///   lighting diffuse surfaces without caustics, addHairCaustics).
  /// The inputs of the medulla are read as constants (a connection is reported once and its default used).
  Out furMedulla(std::string const &id, HdMaterialNode2 const &n, Out chiang, Out cuticle, Out sigma)
  {
    auto constant = [&](char const *name, float fallback) {
      if (linked(n, name) && _reported.insert(id + ":" + name).second) {
        TF_WARN("%s: a connected %s is not read, its default is used (the medulla is built from constants)", id.c_str(), name);
      }
      return linked(n, name) ? fallback : param<float>(n, name, fallback);
    };
    const float radius = std::clamp(constant("medulla_radius", 0.5f), 0.f, 1.f);
    const float opacity = std::clamp(constant("medulla_opacity", 1.f), 0.f, 1.f);
    const float ior = constant("ior", 1.55f);
    const float share = opacity * std::pow(std::min(1.f, radius * ior), 1.3f);
    if (share <= 0.f) {
      return chiang;  // radius 0 is kma_hair exactly, in Karma too
    }
    const float g = std::clamp(constant("medulla_phase", 0.f), -1.f, 1.f);
    const float diffuse = std::clamp(constant("medulla_diffuse", 0.f), 0.f, 1.f);
    const float pigment = std::max(constant("medulla_pigment", 1.f), 0.f);
    // back and forward scattering of the medulla against its phase (weights of a white Diffuse and Translucent BSDF before the
    // pigment's colour), and the back scattering of a fully diffuse medulla
    static const float kPhase[] = {-1.f, -0.9f, -0.5f, -0.25f, 0.f, 0.25f, 0.5f, 0.75f, 0.9f, 1.f};
    static const float kBack[] = {0.98f, 1.f, 1.38f, 1.07f, 0.65f, 0.306f, 0.119f, 0.064f, 0.082f, 0.082f};
    static const float kForward[] = {0.46f, 0.42f, 0.f, 0.022f, 0.212f, 0.525f, 0.592f, 0.536f, 0.365f, 0.309f};
    constexpr float kDiffuseBack = 0.431f;
    const size_t k = std::min<size_t>(std::upper_bound(std::begin(kPhase), std::end(kPhase), g) - std::begin(kPhase), 9) - 1;
    const float t = (g - kPhase[k]) / (kPhase[k + 1] - kPhase[k]);
    const float back = (1.f - diffuse) * (kBack[k] + t * (kBack[k + 1] - kBack[k])) + diffuse * kDiffuseBack;
    const float forward = (1.f - diffuse) * (kForward[k] + t * (kForward[k + 1] - kForward[k]));

    auto *mix = _graph->create_node<ccl::MixClosureNode>();
    mix->set_fac(share);
    _graph->connect(chiang, mix->input("Closure1"));
    _graph->connect(cuticle, mix->input("Closure2"));
    Out colour = eachChannel(sigma, [&](Out s) {
      Out c = math(ccl::NODE_MATH_EXPONENT, mul(s, fconst(-(1.51f + 0.64f * pigment))));
      return mul(c, math(ccl::NODE_MATH_SUBTRACT, fconst(1.247f), mul(c, fconst(0.275f))));
    });
    Out result = mix->output("Closure");
    for (int lobe = 0; lobe < 2; lobe++) {
      const float weight = share * (lobe == 0 ? back : forward);
      if (weight <= 0.f) {
        continue;
      }
      ccl::ShaderNode *bsdf = lobe == 0 ? static_cast<ccl::ShaderNode *>(_graph->create_node<ccl::DiffuseBsdfNode>()) :
                                          static_cast<ccl::ShaderNode *>(_graph->create_node<ccl::TranslucentBsdfNode>());
      _graph->connect(vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, colour, vconst(GfVec3f(weight))), bsdf->input("Color"));
      auto *sum = _graph->create_node<ccl::AddClosureNode>();
      _graph->connect(result, sum->input("Closure1"));
      _graph->connect(bsdf->output("BSDF"), sum->input("Closure2"));
      result = sum->output("Closure");
    }
    return result;
  }

  /// The longitudinal and azimuthal roughness of a Chiang hair, from the artist's roughness nodes or
  /// from the variance and logistic scale the BSDF takes
  void chiangRoughness(ccl::PrincipledHairBsdfNode *hair, HdMaterialNode2 const &n)
  {
    auto connection = n.inputConnections.find(TfToken("roughness_R"));
    if (connection != n.inputConnections.end() && !connection->second.empty()) {
      HdMaterialNode2 const *upstream = find(connection->second.front().upstreamNode);
      if (upstream && canonicalId(upstream->nodeTypeId.GetString()) == "ND_chiang_hair_roughness") {
        _graph->connect(source(*upstream, "longitudinal", VtValue(0.1f)), hair->input("Roughness"));
        _graph->connect(source(*upstream, "azimuthal", VtValue(0.2f)), hair->input("Radial Roughness"));
        return;
      }
    }
    const GfVec2f variance = param<GfVec2f>(n, "roughness_R", GfVec2f(0.1f, 0.1f));
    hair->input("Roughness")->set(roughnessFromVariance(variance[0], true));
    hair->input("Radial Roughness")->set(roughnessFromVariance(variance[1], false));
  }

  ccl::ShaderNode *hairNode(std::string const &id, HdMaterialNode2 const &n)
  {
    const GfVec3f white(1.f);
    if (id == "kma_hair" || id == "kma_fur" || id == "kma_fur_2") {
      auto *hair = _graph->create_node<ccl::PrincipledHairBsdfNode>();
      hair->set_model(ccl::NODE_PRINCIPLED_HAIR_CHIANG);
      // Karma's own absorption adds to the melanin's; Cycles takes either, so the melanin becomes an
      // absorption (and loses its random colour) when one is given
      const bool absorbs = linked(n, "absorption") || param<GfVec3f>(n, "absorption", GfVec3f(0.f)) != GfVec3f(0.f);

      // Thickness scales the absorption path: 1 - (1 - m)^t scales -log(1 - m) by t, which is Cycles' melanin scale
      Out melanin = source(n, "melanin", VtValue(0.4f));
      if (linked(n, "thicknessScale") || param<float>(n, "thicknessScale", 1.f) != 1.f) {
        melanin = math(ccl::NODE_MATH_SUBTRACT, fconst(1.f),
                       math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), melanin),
                            source(n, "thicknessScale", VtValue(1.f))));
      }
      Out redness = source(n, "melaninRedness", VtValue(0.1f));
      // The azimuthal roughness colours are converted with, and what drives it
      const bool anisotropic = param<int>(n, "roughnessAnisotropic", 0) != 0 || linked(n, "roughnessAnisotropic");
      Out radial = source(n, anisotropic ? "roughnessAzimuthal" : "roughness", VtValue(0.3f));
      Out factor = betaFactor(radial);
      // baseColor is a colour the strands reach (Cycles' Tint); Karma's tint multiplies the light that has passed
      // through the strand, so it is an absorption of its own
      // Karma's base weighs the strand's coloured lobes against the white reflection, and it saturates quickly (0.3
      // keeps 90 percent of the colour). Cycles' Chiang model has no lobe weights, so it is one more absorption:
      // -ln(w) / 2 leaves the light that went through the strand once with a fraction w
      const bool tinted = linked(n, "tint") || param<GfVec3f>(n, "tint", white) != white;
      const bool based = linked(n, "base") || param<float>(n, "base", 1.f) < 1.f;
      Out tintSigma = nullptr;
      if (tinted) {
        // -ln(tint) per channel: Karma's tint multiplies the colour lobes about as tint squared (measured), which is this
        // absorption through the strand once going in and once out
        constexpr float k = 1.f;
        tintSigma = eachChannel(vmath(ccl::NODE_VECTOR_MATH_MAXIMUM, source(n, "tint", VtValue(white)), vconst(GfVec3f(0.001f))),
                                [&](Out c) { return math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_LOGARITHM, c, fconst(float(M_E))), fconst(-k)); });
      }
      if (based) {
        constexpr float k = 7.5f;  // 1 - (1 - base)^7.5: 0.3 gives 0.93, 0.6 gives 0.999
        Out weight = math(ccl::NODE_MATH_MAXIMUM,
                          math(ccl::NODE_MATH_SUBTRACT, fconst(1.f),
                               math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), math(ccl::NODE_MATH_MINIMUM, source(n, "base", VtValue(1.f)), fconst(1.f))),
                                    fconst(k))),
                          fconst(0.001f));
        Out sigma = grey(math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_LOGARITHM, weight, fconst(float(M_E))), fconst(-0.5f)));
        tintSigma = tintSigma ? vmath(ccl::NODE_VECTOR_MATH_ADD, tintSigma, sigma) : sigma;
      }
      if (absorbs) {
        hair->set_parametrization(ccl::NODE_PRINCIPLED_HAIR_DIRECT_ABSORPTION);
        Out sum = vmath(ccl::NODE_VECTOR_MATH_ADD,
                        // the coefficients Cycles' own melanin parametrization uses, as exp(-c)
                        melaninAbsorption(melanin, redness, GfVec3f(std::exp(-0.506f), std::exp(-0.841f), std::exp(-1.653f)),
                                          GfVec3f(std::exp(-0.343f), std::exp(-0.733f), std::exp(-1.924f))),
                        source(n, "absorption", VtValue(GfVec3f(0.f))));
        sum = vmath(ccl::NODE_VECTOR_MATH_ADD, sum, colorAbsorption(source(n, "baseColor", VtValue(white)), radial, factor));
        if (tintSigma) {
          sum = vmath(ccl::NODE_VECTOR_MATH_ADD, sum, tintSigma);
        }
        _graph->connect(sum, hair->input("Absorption Coefficient"));
      }
      else {
        hair->set_parametrization(ccl::NODE_PRINCIPLED_HAIR_PIGMENT_CONCENTRATION);
        _graph->connect(melanin, hair->input("Melanin"));
        _graph->connect(redness, hair->input("Melanin Redness"));
        if (tintSigma) {
          Out sigma = vmath(ccl::NODE_VECTOR_MATH_ADD, colorAbsorption(source(n, "baseColor", VtValue(white)), radial, factor), tintSigma);
          _graph->connect(tintFromAbsorption(sigma, factor), hair->input("Tint"));
        }
        else {
          input(hair, "Tint", n, "baseColor", VtValue(white));
        }
      }
      // the cuticle and lobe shapes, shared with the medulla's reflection-only strand below
      auto surfaceInputs = [&](ccl::PrincipledHairBsdfNode *node) {
        input(node, "Offset", n, "shift", VtValue(0.03f));
        input(node, "IOR", n, "ior", VtValue(1.55f));
        input(node, "Coat", n, "coat", VtValue(0.f));
        input(node, "Roughness", n, "roughness", VtValue(0.3f));
        // roughnessAnisotropic splits the roughness; otherwise one value drives both directions
        input(node, "Radial Roughness", n, anisotropic ? "roughnessAzimuthal" : "roughness", VtValue(0.3f));
        input(node, "Random Roughness", n, "roughnessRandomize", VtValue(0.f));
      };
      surfaceInputs(hair);
      input(hair, "Random Color", n, "melaninRandomize", VtValue(0.f));

      // Karma's hairID (with customHairID) and randSeed pick the strand's random number
      const int seed = param<int>(n, "randSeed", 0);
      if (param<int>(n, "customHairID", 0) != 0 || linked(n, "customHairID")) {
        auto *noise = _graph->create_node<ccl::WhiteNoiseTextureNode>();
        noise->set_dimensions(1);
        _graph->connect(add(source(n, "hairID", VtValue(0.f)), fconst(float(seed))), noise->input("W"));
        _graph->connect(noise->output("Value"), hair->input("Random"));
      }
      else if (seed != 0) {
        auto *info = _graph->create_node<ccl::HairInfoNode>();
        auto *noise = _graph->create_node<ccl::WhiteNoiseTextureNode>();
        noise->set_dimensions(1);
        _graph->connect(add(info->output("Random"), fconst(float(seed))), noise->input("W"));
        _graph->connect(noise->output("Value"), hair->input("Random"));
      }

      Out closure = hair->output("BSDF");
      if (id != "kma_hair") {
        // the pigment the light crosses in the cortex and the medulla
        Out sigma = melaninAbsorption(melanin, redness, GfVec3f(std::exp(-0.506f), std::exp(-0.841f), std::exp(-1.653f)),
                                      GfVec3f(std::exp(-0.343f), std::exp(-0.733f), std::exp(-1.924f)));
        if (absorbs) {
          sigma = vmath(ccl::NODE_VECTOR_MATH_ADD, sigma, source(n, "absorption", VtValue(GfVec3f(0.f))));
        }
        auto *cuticle = _graph->create_node<ccl::PrincipledHairBsdfNode>();
        cuticle->set_model(ccl::NODE_PRINCIPLED_HAIR_CHIANG);
        cuticle->set_parametrization(ccl::NODE_PRINCIPLED_HAIR_DIRECT_ABSORPTION);
        cuticle->set_absorption_coefficient(ccl::make_float3(60.f, 60.f, 60.f));  // nothing comes back through the fibre: R only
        surfaceInputs(cuticle);
        closure = furMedulla(id, n, closure, cuticle->output("BSDF"), sigma);
      }
      // diffuse blends a Lambertian lobe of diffuseColor into the strands
      if (linked(n, "diffuse") || param<float>(n, "diffuse", 0.f) > 0.f) {
        auto *lambert = _graph->create_node<ccl::DiffuseBsdfNode>();
        // Karma's diffuse lobe is about 8 percent dimmer than Cycles' Diffuse BSDF in the same light
        _graph->connect(vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, source(n, "diffuseColor", VtValue(white)), vconst(GfVec3f(0.92f))),
                        lambert->input("Color"));
        auto *mix = _graph->create_node<ccl::MixClosureNode>();
        _graph->connect(source(n, "diffuse", VtValue(0.f)), mix->input("Fac"));
        _graph->connect(closure, mix->input("Closure1"));
        _graph->connect(lambert->output("BSDF"), mix->input("Closure2"));
        closure = mix->output("Closure");
      }
      _pendingOutput = nullptr;
      return ret(closure);
    }
    if (id == "kma_melanin") {
      // The amount of melanin is linear in the absorption, 12.5 times Cycles' pigment coefficients (fitted to Karma: the
      // result of melanin 0.05 here is that of melanin 0.5 in kma_hair, 0.1 that of 0.75). `redness` splits it between
      // the two pigments (pheomelanin coefficients are halfway to the eumelanin ones, Karma tells the two apart less than Cycles); mode 1 reads the eumelanin only, Karma renders the same with any pheomelanin
      Out melanin = source(n, "melanin", VtValue(0.f));
      Out redness = param<int>(n, "mode", 0) == 1 ? fconst(0.f) : source(n, "redness", VtValue(0.f));
      auto coefficient = [&](GfVec3f const &c) { return vconst(c * 12.5f); };
      Out absorption = vmath(
          ccl::NODE_VECTOR_MATH_ADD,
          vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, grey(mul(melanin, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), redness))),
                coefficient(GfVec3f(0.506f, 0.841f, 1.653f))),
          vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, grey(mul(melanin, redness)), coefficient(GfVec3f(0.42f, 0.79f, 1.79f))));
      absorption = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, absorption, grey(source(n, "scale", VtValue(1.f))));
      _curNamed["absorp"] = absorption;
      // the colour that one unit of path through the hair leaves: exp(-absorption)
      Out channels[3];
      char const *names[3] = {"X", "Y", "Z"};
      for (int i = 0; i < 3; i++) {
        channels[i] = math(ccl::NODE_MATH_EXPONENT, math(ccl::NODE_MATH_MULTIPLY, channel(absorption, names[i]), fconst(-1.f)));
      }
      _curNamed["color"] = combine(channels[0], channels[1], channels[2]);
      return ret(absorption);
    }
    // MaterialX: Chiang's hair BSDF and its helper nodes
    if (id == "ND_chiang_hair_bsdf") {
      auto *hair = _graph->create_node<ccl::PrincipledHairBsdfNode>();
      hair->set_model(ccl::NODE_PRINCIPLED_HAIR_CHIANG);
      hair->set_parametrization(ccl::NODE_PRINCIPLED_HAIR_DIRECT_ABSORPTION);
      // Karma renders this node's body several times dimmer than Cycles' Chiang model does at the same coefficient (0.10
      // against 0.35 without absorption). Fitted to Karma 22 per channel: max(3 a, 0.6 + 1.8 a), within 3 % up to a = 0.4
      // (M09_hair_mtlx), three times the absorption above 0.5
      Out coefficient = source(n, "absorption_coefficient", VtValue(GfVec3f(0.f)));
      Out absorption = vmath(ccl::NODE_VECTOR_MATH_MAXIMUM, vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, coefficient, vconst(GfVec3f(3.f))),
                             vmath(ccl::NODE_VECTOR_MATH_ADD, vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, coefficient, vconst(GfVec3f(1.8f))),
                                   vconst(GfVec3f(0.6f))));
      input(hair, "IOR", n, "ior", VtValue(1.55f));
      chiangRoughness(hair, n);
      // cuticle_angle 0..1 is a tilt of -90..+90 degrees, 0.5 none
      _graph->connect(math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_SUBTRACT, source(n, "cuticle_angle", VtValue(0.5f)), fconst(0.5f)),
                           fconst(float(M_PI))),
                      hair->input("Offset"));
      // MaterialX tints each lobe; Cycles' Chiang model has none, its R lobe is white. tint_TT becomes an absorption of the
      // light that went through the strand (tint_R and tint_TRT are not read)
      if (linked(n, "tint_TT") || param<GfVec3f>(n, "tint_TT", white) != white) {
        Out sigma = eachChannel(vmath(ccl::NODE_VECTOR_MATH_MAXIMUM, source(n, "tint_TT", VtValue(white)), vconst(GfVec3f(0.001f))),
                                [&](Out c) { return math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_LOGARITHM, c, fconst(float(M_E))), fconst(-0.5f)); });
        absorption = vmath(ccl::NODE_VECTOR_MATH_ADD, absorption, sigma);
      }
      _graph->connect(absorption, hair->input("Absorption Coefficient"));
      _pendingOutput = "BSDF";
      return hair;
    }
    if (id == "ND_chiang_hair_roughness") {
      // Artist roughness values: the BSDF reads them through its connections, this is for any other use
      Out longitudinal = source(n, "longitudinal", VtValue(0.1f)), azimuthal = source(n, "azimuthal", VtValue(0.2f));
      _curNamed["roughness_R"] = combine(longitudinal, azimuthal, fconst(0.f));
      _curNamed["roughness_TT"] = combine(mul(longitudinal, source(n, "scale_TT", VtValue(0.5f))), azimuthal, fconst(0.f));
      _curNamed["roughness_TRT"] = combine(mul(longitudinal, source(n, "scale_TRT", VtValue(2.f))), azimuthal, fconst(0.f));
      return ret(_curNamed["roughness_R"]);
    }
    if (id == "ND_chiang_hair_absorption_from_color") {
      return ret(colorAbsorption(source(n, "color", VtValue(white)), source(n, "azimuthal_roughness", VtValue(0.2f))));
    }
    if (id == "ND_deon_hair_absorption_from_melanin") {
      return ret(melaninAbsorption(source(n, "melanin_concentration", VtValue(0.25f)), source(n, "melanin_redness", VtValue(0.5f)),
                                   param<GfVec3f>(n, "eumelanin_color", GfVec3f(0.657704f, 0.498077f, 0.254107f)),
                                   param<GfVec3f>(n, "pheomelanin_color", GfVec3f(0.829444f, 0.67032f, 0.349938f))));
    }
    return nullptr;
  }

  ccl::ShaderNode *karmaNode(std::string const &id, HdMaterialNode2 const &n)
  {
    if (id == "kma_ao") {
      auto *ao = _graph->create_node<ccl::AmbientOcclusionNode>();
      ao->set_samples(std::max(param<int>(n, "samples", 4), 1));
      ao->set_inside(false);
      ao->input("Distance")->set(std::min(param<float>(n, "maxdistance", 1e4f), 1e4f));
      input(ao, "Normal", n, "nN");
      _pendingOutput = "AO";
      return ao;
    }
    if (id == "kma_roundededge") {
      auto *bevel = _graph->create_node<ccl::BevelNode>();
      bevel->set_samples(std::max(param<int>(n, "samples", 4), 1));
      input(bevel, "Radius", n, "radius", VtValue(0.01f));
      input(bevel, "Normal", n, "nN");
      _curNamed["roundN"] = bevel->output("Normal");
      _curNamed["roundMask"] = fconst(0.f);  // no mask in Cycles
      _pendingOutput = "Normal";
      return bevel;
    }
    if (id == "kma_ramp_float" || id == "kma_ramp_color") {
      return rampNode(n, "keys", "values", "basis", id == "kma_ramp_color", false);
    }
    if (id == "kma_rampconst_float") {
      return rampNode(n, "fkeys", "fvalues", "fbasis", false, true);
    }
    if (id == "kma_rampconst_color") {
      return rampNode(n, "vkeys", "vvalues", "vbasis", true, true);
    }
    if (id.rfind("kma_voronoinoise", 0) == 0) {
      const bool flat = id.compare(16, 2, "2d") == 0;
      auto *voronoi = _graph->create_node<ccl::VoronoiTextureNode>();
      voronoi->set_dimensions(flat ? 2 : 3);
      voronoi->set_use_normalize(false);
      voronoi->set_metric(param<int>(n, "metric", 0) == 1 ? ccl::NODE_VORONOI_MANHATTAN :
                          param<int>(n, "metric", 0) == 2 ? ccl::NODE_VORONOI_CHEBYCHEV :
                                                             ccl::NODE_VORONOI_EUCLIDEAN);
      voronoi->input("Scale")->set(1.f);
      input(voronoi, "Randomness", n, "jitter", VtValue(1.f));
      Out position = linked(n, "position") ? linkedOutput(n, "position") :
                     flat                  ? _graph->create_node<ccl::UVMapNode>()->output("UV") :
                                             _graph->create_node<ccl::TextureCoordinateNode>()->output("Object");
      Out moved = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD, position, source(n, "freq", VtValue(GfVec3f(1.f))),
                        source(n, "offset", VtValue(GfVec3f(0.f))));
      _graph->connect(moved, voronoi->input("Vector"));
      ccl::VoronoiTextureNode *second = nullptr;
      if (id.find("_float") == std::string::npos) {  // vector2 / vector3: F1 and F2 (no F3 in Cycles)
        second = _graph->create_node<ccl::VoronoiTextureNode>();
        second->set_dimensions(flat ? 2 : 3);
        second->set_feature(ccl::NODE_VORONOI_F2);
        second->set_use_normalize(false);
        second->input("Scale")->set(1.f);
        input(second, "Randomness", n, "jitter", VtValue(1.f));
        _graph->connect(moved, second->input("Vector"));
        Out f1 = voronoi->output("Distance"), f2 = second->output("Distance");
        _curNamed["p1"] = voronoi->output("Position");
        _curNamed["p2"] = second->output("Position");
        _curNamed["p3"] = second->output("Position");
        _curNamed["distance"] = id.find("vector2") != std::string::npos ? combine(f1, f2, fconst(0.f)) : combine(f1, f2, f2);
        return ret(_curNamed["distance"]);
      }
      _curNamed["p1"] = voronoi->output("Position");
      _curNamed["p2"] = voronoi->output("Position");
      _curNamed["p3"] = voronoi->output("Position");
      _pendingOutput = "Distance";
      return voronoi;
    }
    if (id == "kma_rayswitch_color" || id == "kma_rayswitch_float") {
      auto *path = _graph->create_node<ccl::LightPathNode>();
      const bool isFloat = id == "kma_rayswitch_float";
      auto value = [&](char const *name) { return source(n, name, isFloat ? VtValue(1.f) : VtValue(GfVec3f(1.f))); };
      auto pick = [&](Out when, Out then, Out otherwise) {
        auto *mix = _graph->create_node<ccl::MixColorNode>();
        mix->set_use_clamp(true);
        _graph->connect(when, mix->input("Factor"));
        _graph->connect(otherwise, mix->input("A"));
        _graph->connect(then, mix->input("B"));
        return mix->output("Result");
      };
      Out result = value("diffuse");
      result = pick(path->output("Is Diffuse Ray"), value("diffuse"), result);
      result = pick(path->output("Is Glossy Ray"), value("glossy_reflection"), result);
      result = pick(path->output("Is Transmission Ray"), value("glossy_transmission"), result);
      result = pick(path->output("Is Volume Scatter Ray"), value("volume"), result);
      result = pick(path->output("Is Shadow Ray"), value("shadow"), result);
      result = pick(path->output("Is Camera Ray"), value("camera"), result);
      _curNamed["result"] = result;
      return ret(result);
    }
    if (id == "kma_color_hextiling") {
      return hexTiledColor(n);
    }
    if (id == "kma_normalmap_hextiling") {
      return hexTiledNormalMap(n);
    }
    if (id == "kma_hextiled_triplanar_color") {
      return hexTiledTriplanarColor(n);
    }
    if (id.rfind("kma_rayimport_", 0) == 0) {
      // Karma's ray import reads a value the ray carries by name; the shaders in Houdini's libraries use ray:level (the bounce count,
      // Cycles' Ray Depth) and ray:isshadowray. Any other name has nothing to read here and gives the node's own `in` (vec, mat: its
      // default).
      const std::string name = param<std::string>(n, "name", "");
      if (name == "ray:level" || name == "ray:isshadowray") {
        auto *path = _graph->create_node<ccl::LightPathNode>();
        _pendingOutput = name == "ray:level" ? "Ray Depth" : "Is Shadow Ray";
        return path;
      }
      const std::string kind = id.substr(14);
      if (kind == "float" || kind == "int" || kind == "bool") {
        return ret(source(n, "in", VtValue(0.f)));
      }
      if (kind.rfind("vec", 0) == 0) {
        return ret(source(n, "in", VtValue(GfVec3f(0.f))));
      }
      return nullptr;  // mat2 / mat3 / mat4: matrices are not sockets
    }
    if (id == "kma_tangentrotate") {
      // the tangent turned about the axis by `amount`; unconnected, the tangent is the UV tangent and the axis the normal, both in
      // world space (the definition's defaults, Tworld and Nworld)
      auto *rotate = _graph->create_node<ccl::VectorRotateNode>();
      rotate->set_rotate_type(ccl::NODE_VECTOR_ROTATE_TYPE_AXIS);
      Out tangent, axis;
      if (linked(n, "tangent") || n.parameters.count(TfToken("tangent"))) {
        tangent = source(n, "tangent", VtValue(GfVec3f(0.f)));
      }
      else {
        auto *node = _graph->create_node<ccl::TangentNode>();
        node->set_direction_type(ccl::NODE_TANGENT_UVMAP);
        node->set_attribute(ccl::ustring("st"));
        tangent = node->output("Tangent");
      }
      if (linked(n, "axis") || n.parameters.count(TfToken("axis"))) {
        axis = source(n, "axis", VtValue(GfVec3f(0.f)));
      }
      else {
        axis = _graph->create_node<ccl::GeometryNode>()->output("Normal");
      }
      _graph->connect(tangent, rotate->input("Vector"));
      _graph->connect(axis, rotate->input("Axis"));
      _graph->connect(math(ccl::NODE_MATH_MULTIPLY, source(n, "amount", VtValue(0.f)), fconst(kTangentRotateUnit)), rotate->input("Angle"));
      _pendingOutput = "Vector";
      return rotate;
    }
    if (id == "ND_kma_camerafalloff") {
      // facing ratio of the surface to the camera; bias and gain are not applied
      auto *geometry = _graph->create_node<ccl::GeometryNode>();
      Out facing = math(ccl::NODE_MATH_MAXIMUM,
                        vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, geometry->output("Normal"), geometry->output("Incoming")),
                        fconst(0.f));
      if (!param<int>(n, "forward", 1)) {
        facing = math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), facing);
      }
      Out falloff = param<int>(n, "invert", 0) ? math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), facing) : facing;
      auto *mix = _graph->create_node<ccl::MixColorNode>();
      _graph->connect(falloff, mix->input("Factor"));
      input(mix, "A", n, "edgecolor", VtValue(GfVec3f(1.f, 0.f, 0.f)));
      input(mix, "B", n, "basecolor", VtValue(GfVec3f(0.f, 1.f, 0.f)));
      _curNamed["falloff"] = falloff;
      _curNamed["color"] = mix->output("Result");
      return ret(falloff);
    }
    return nullptr;
  }

  // ---- Hex tiling (Karma's kma_color_hextiling / kma_normalmap_hextiling, MaterialX 1.39's hextiledimage) ----

  /// One hex-tiled lookup: the three tiles around a point, each with its own random rotation, scale and offset, blended by weights
  /// that favour the tile the point is nearest and the brighter texels. The algorithm is Morten Mikkelsen's "Practical Real-Time
  /// Hex-Tiling" (hextile-demo, MIT licence, see THIRD_PARTY_NOTICES.md); the random numbers are MaterialX's cell noise, as in Karma
  /// (core patch 0024: White Noise MX3D).
  struct HexTiles {
    Out weights[3];   ///< blended weights, they add up to 1
    Out cos[3], sin[3];  ///< rotation of each tile
    Out st[3];        ///< texture coordinates of each tile (vectors, z = 0)
  };

  struct HexSettings {
    Out size, scale, randScale, rot, randRot, contrast, falloff, weightExp;
    int seed = 0;
  };

  HexSettings hexSettings(HdMaterialNode2 const &n)
  {
    HexSettings h;
    h.size = source(n, "size", VtValue(1.f));
    h.scale = source(n, "scale", VtValue(1.f));
    h.randScale = source(n, "rand_scale", VtValue(0.f));
    h.rot = source(n, "rot", VtValue(0.f));
    h.randRot = source(n, "rand_rot", VtValue(0.5f));
    h.contrast = source(n, "contrast", VtValue(0.5f));
    h.falloff = source(n, "contrast_falloff", VtValue(0.6f));
    h.weightExp = source(n, "weightexp", VtValue(7.f));
    h.seed = param<int>(n, "seed", 0);
    return h;
  }

  HexTiles hexTiling(Out stVector, HexSettings const &h)
  {
    constexpr float pi = 3.14159265358979f, twoPi = 6.28318530717959f;
    auto add = [&](Out a, Out b) { return math(ccl::NODE_MATH_ADD, a, b); };
    auto sub = [&](Out a, Out b) { return math(ccl::NODE_MATH_SUBTRACT, a, b); };
    auto mul = [&](Out a, Out b) { return math(ccl::NODE_MATH_MULTIPLY, a, b); };
    auto k = [&](float v) { return fconst(v); };

    // st = the coordinate over the tile size; the hex grid has a period of 2 sqrt(3) in it
    Out sx = mul(channel(stVector, "X"), k(3.46410161513775f)), sy = mul(channel(stVector, "Y"), k(3.46410161513775f));
    Out skewX = sx;
    Out skewY = add(mul(sx, k(-0.57735027f)), mul(sy, k(1.15470054f)));
    Out baseX = math(ccl::NODE_MATH_FLOOR, skewX), baseY = math(ccl::NODE_MATH_FLOOR, skewY);
    Out fx = sub(skewX, baseX), fy = sub(skewY, baseY);
    Out tz = sub(sub(k(1.f), fx), fy);
    Out upper = math(ccl::NODE_MATH_LESS_THAN, tz, k(1e-7f));  // step(0, -tz): the upper triangle of the cell
    Out s2 = sub(mul(k(2.f), upper), k(1.f));
    Out w[3] = {mul(math(ccl::NODE_MATH_MULTIPLY, tz, k(-1.f)), s2), sub(upper, mul(fy, s2)), sub(upper, mul(fx, s2))};
    Out lower = sub(k(1.f), upper);
    Out vx[3] = {add(baseX, upper), add(baseX, upper), add(baseX, lower)};
    Out vy[3] = {add(baseY, upper), add(baseY, lower), add(baseY, upper)};

    // MaterialX cell noise at (vertex, seed): Value is the scalar, Color the three-channel one (patch 0024)
    auto cell = [&](Out x, Out y, int seed, bool vector) {
      auto *noise = _graph->create_node<ccl::WhiteNoiseTextureNode>();
      noise->set_dimensions(6);
      _graph->connect(combine(x, y, k(float(seed & 0x007FFFFF))), noise->input("Vector"));
      return noise->output(vector ? "Color" : "Value");
    };

    HexTiles t;
    Out globScale = math(ccl::NODE_MATH_DIVIDE, k(1.f), math(ccl::NODE_MATH_MAXIMUM, h.scale, k(1e-4f)));
    Out baseAngle = mul(h.rot, k(pi / 180.f));
    for (int i = 0; i < 3; i++) {
      // random angle, remapped to -pi..pi and scaled by rand_rot
      Out a = add(add(math(ccl::NODE_MATH_ABSOLUTE, mul(vx[i], vy[i])), math(ccl::NODE_MATH_ABSOLUTE, add(vx[i], vy[i]))), k(pi));
      a = add(a, mul(cell(vx[i], vy[i], h.seed, false), k(twoPi)));
      a = sub(a, mul(k(twoPi), math(ccl::NODE_MATH_FLOOR, math(ccl::NODE_MATH_DIVIDE, a, k(twoPi)))));
      a = sub(a, mul(k(twoPi), math(ccl::NODE_MATH_GREATER_THAN, a, k(pi))));
      Out angle = add(baseAngle, mul(a, h.randRot));
      t.cos[i] = math(ccl::NODE_MATH_COSINE, angle);
      t.sin[i] = math(ccl::NODE_MATH_SINE, angle);
      // centre of the tile in st space and the tile's random scale and offset
      Out cenX = mul(vx[i], k(0.28867513f));
      Out cenY = mul(add(mul(vx[i], k(0.5f)), mul(vy[i], k(0.866025403f))), k(0.28867513f));
      Out rnd = cell(vx[i], vy[i], h.seed + 1, false);
      Out scale = mul(add(k(1.f), mul(rnd, h.randScale)), globScale);  // lerp(1, rnd + 1, rand_scale)
      Out offset = cell(vx[i], vy[i], h.seed + 2, true);
      Out px = sub(channel(stVector, "X"), cenX), py = sub(channel(stVector, "Y"), cenY);
      Out qx = mul(add(mul(t.cos[i], px), mul(t.sin[i], py)), scale);
      Out qy = mul(sub(mul(t.cos[i], py), mul(t.sin[i], px)), scale);
      t.st[i] = combine(add(add(qx, cenX), channel(offset, "X")), add(add(qy, cenY), channel(offset, "Y")), k(0.f));
    }
    // the weights are set once the texels are known (contrast depends on them): keep the raw ones
    for (int i = 0; i < 3; i++) {
      t.weights[i] = w[i];
    }
    return t;
  }

  /// Blends the three samples: the weights of the hex grid raised to weightexp, scaled by how bright (or, for normals, how tilted) each
  /// texel is, normalised and given the S-curve of `contrast`; `measure` is each texel's brightness / tilt.
  void hexBlend(HexTiles &t, HexSettings const &h, Out measure[3])
  {
    auto k = [&](float v) { return fconst(v); };
    Out wn[3], sum = nullptr;
    for (int i = 0; i < 3; i++) {
      Out falloff = math(ccl::NODE_MATH_ADD, k(1.f), math(ccl::NODE_MATH_MULTIPLY, math(ccl::NODE_MATH_SUBTRACT, measure[i], k(1.f)), h.falloff));
      Out base = math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_MAXIMUM, t.weights[i], k(0.f)), h.weightExp);
      wn[i] = math(ccl::NODE_MATH_MULTIPLY, falloff, base);
      sum = sum ? math(ccl::NODE_MATH_ADD, sum, wn[i]) : wn[i];
    }
    sum = math(ccl::NODE_MATH_MAXIMUM, sum, k(1e-8f));
    // gain3: 0.5 (2x)^e for x < 0.5 and 1 - 0.5 (2 - 2x)^e above, e = -log2(1 - contrast); contrast 0.5 leaves the weights alone
    Out e = math(ccl::NODE_MATH_MULTIPLY, k(-1.f),
                 math(ccl::NODE_MATH_LOGARITHM, math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_SUBTRACT, k(1.f), h.contrast), k(1e-4f)), k(2.f)));
    Out g[3], gsum = nullptr;
    for (int i = 0; i < 3; i++) {
      Out x = math(ccl::NODE_MATH_DIVIDE, wn[i], sum);
      Out up = math(ccl::NODE_MATH_GREATER_THAN, x, k(0.4999999f));
      Out lo = math(ccl::NODE_MATH_MULTIPLY, k(0.5f), math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_MULTIPLY, x, k(2.f)), k(0.f)), e));
      Out hi = math(ccl::NODE_MATH_SUBTRACT, k(1.f),
                    math(ccl::NODE_MATH_MULTIPLY, k(0.5f),
                         math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_SUBTRACT, k(2.f), math(ccl::NODE_MATH_MULTIPLY, x, k(2.f))), k(0.f)), e)));
      g[i] = math(ccl::NODE_MATH_ADD, lo, math(ccl::NODE_MATH_MULTIPLY, up, math(ccl::NODE_MATH_SUBTRACT, hi, lo)));
      gsum = gsum ? math(ccl::NODE_MATH_ADD, gsum, g[i]) : g[i];
    }
    gsum = math(ccl::NODE_MATH_MAXIMUM, gsum, k(1e-8f));
    for (int i = 0; i < 3; i++) {
      t.weights[i] = math(ccl::NODE_MATH_DIVIDE, g[i], gsum);
    }
  }

  Out hexImage(HdMaterialNode2 const &n, Out stCoords, bool normalMap)
  {
    auto *texture = _graph->create_node<ccl::ImageTextureNode>();
    auto file = n.parameters.find(TfToken("file"));
    if (file != n.parameters.end() && file->second.IsHolding<SdfAssetPath>()) {
      setTextureFile(texture, file->second.UncheckedGet<SdfAssetPath>());
    }
    std::string space = param<TfToken>(n, "sourceColorSpace", TfToken("auto")).GetString();
    if (space == "auto") {  // Houdini 22: the metadata of the file input
      space = param<TfToken>(n, "colorSpace:file", TfToken("auto")).GetString();
    }
    texture->set_colorspace(normalMap || space == "raw" ? ccl::u_colorspace_raw :
                            space == "sRGB"             ? ccl::u_colorspace_srgb :
                                                          ccl::u_colorspace_auto);
    texture->set_extension(ccl::EXTENSION_REPEAT);
    clampUdimTiles(texture);
    _graph->connect(stCoords, texture->input("Vector"));
    return texture->output("Color");
  }

  /// The image read through the hex tiling at `uv` (a vector, before the tile size): the colour, and the weights of the three tiles.
  void hexColorAt(HdMaterialNode2 const &n, HexSettings const &h, Out uv, Out &color, Out &weights)
  {
    Out size = math(ccl::NODE_MATH_MAXIMUM, h.size, fconst(1e-4f));
    Out scaled = combine(math(ccl::NODE_MATH_DIVIDE, channel(uv, "X"), size), math(ccl::NODE_MATH_DIVIDE, channel(uv, "Y"), size), fconst(0.f));
    HexTiles t = hexTiling(scaled, h);
    Out c[3], luma[3];
    for (int i = 0; i < 3; i++) {
      c[i] = hexImage(n, t.st[i], false);
      luma[i] = vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, c[i], vconst(GfVec3f(0.299f, 0.587f, 0.114f)));
    }
    hexBlend(t, h, luma);
    Out sum = nullptr;
    for (int i = 0; i < 3; i++) {
      Out term = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, c[i], combine(t.weights[i], t.weights[i], t.weights[i]));
      sum = sum ? vmath(ccl::NODE_VECTOR_MATH_ADD, sum, term) : term;
    }
    color = sum;
    weights = combine(t.weights[0], t.weights[1], t.weights[2]);
  }

  /// kma_color_hextiling: the image read through the hex tiling.
  ccl::ShaderNode *hexTiledColor(HdMaterialNode2 const &n)
  {
    HexSettings h = hexSettings(n);
    auto *uvSplit = _graph->create_node<ccl::SeparateXYZNode>();
    texcoord(uvSplit, "Vector", n);
    Out color, weights;
    hexColorAt(n, h, combine(uvSplit->output("X"), uvSplit->output("Y"), fconst(0.f)), color, weights);
    _curNamed["out"] = color;
    _curNamed["weights"] = weights;
    return ret(color);
  }

  /// kma_hextiled_triplanar_color: the hex-tiled image projected along the three axes of the object (X: (z, 1 - y), Y: (x, 1 - z),
  /// Z: (x, y)), the planes weighted by the normal's components raised to 1 / blend (blend clamped to 0.02 .. 1) and normalised.
  ccl::ShaderNode *hexTiledTriplanarColor(HdMaterialNode2 const &n)
  {
    HexSettings h = hexSettings(n);
    Out position, normal;
    if (linked(n, "position") || n.parameters.count(TfToken("position"))) {
      position = source(n, "position", VtValue(GfVec3f(0.f)));
    }
    else {
      position = _graph->create_node<ccl::TextureCoordinateNode>()->output("Object");
    }
    if (linked(n, "normal") || n.parameters.count(TfToken("normal"))) {
      normal = source(n, "normal", VtValue(GfVec3f(0.f)));
    }
    else {
      normal = transform(_graph->create_node<ccl::GeometryNode>()->output("Normal"), ccl::NODE_VECTOR_TRANSFORM_TYPE_NORMAL, false);
    }
    Out px = channel(position, "X"), py = channel(position, "Y"), pz = channel(position, "Z");
    Out one = fconst(1.f);
    Out planes[3] = {combine(pz, math(ccl::NODE_MATH_SUBTRACT, one, py), fconst(0.f)), combine(px, math(ccl::NODE_MATH_SUBTRACT, one, pz), fconst(0.f)),
                     combine(px, py, fconst(0.f))};
    // weights of the planes
    Out absN = vmath(ccl::NODE_VECTOR_MATH_ABSOLUTE, vmath(ccl::NODE_VECTOR_MATH_NORMALIZE, normal));
    Out total = math(ccl::NODE_MATH_MAXIMUM, vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, absN, vconst(GfVec3f(1.f))), fconst(1e-8f));
    Out blend = math(ccl::NODE_MATH_MAXIMUM, math(ccl::NODE_MATH_MINIMUM, source(n, "blend", VtValue(0.02f)), one), fconst(0.02f));
    Out inv = math(ccl::NODE_MATH_DIVIDE, one, blend);
    Out w[3], wsum = nullptr;
    for (int i = 0; i < 3; i++) {
      Out comp = math(ccl::NODE_MATH_DIVIDE, channel(absN, i == 0 ? "X" : i == 1 ? "Y" : "Z"), total);
      w[i] = math(ccl::NODE_MATH_POWER, math(ccl::NODE_MATH_MAXIMUM, comp, fconst(0.f)), inv);
      wsum = wsum ? math(ccl::NODE_MATH_ADD, wsum, w[i]) : w[i];
    }
    wsum = math(ccl::NODE_MATH_MAXIMUM, wsum, fconst(1e-8f));
    Out color = nullptr, weights = nullptr;
    for (int i = 0; i < 3; i++) {
      Out wn = math(ccl::NODE_MATH_DIVIDE, w[i], wsum);
      Out c, hexWeights;
      hexColorAt(n, h, planes[i], c, hexWeights);
      Out cw = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, c, combine(wn, wn, wn)), ww = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, hexWeights, combine(wn, wn, wn));
      color = color ? vmath(ccl::NODE_VECTOR_MATH_ADD, color, cw) : cw;
      weights = weights ? vmath(ccl::NODE_VECTOR_MATH_ADD, weights, ww) : ww;
    }
    _curNamed["out"] = color;
    _curNamed["weights"] = weights;
    return ret(color);
  }

  /// kma_normalmap_hextiling: a normal map read through the hex tiling. Each tile's normal is rotated back by the tile's rotation
  /// (the texture was turned to fill it), lerped from the surface normal by `height`, and the tiles are blended by weights that favour
  /// the less tilted ones.
  ccl::ShaderNode *hexTiledNormalMap(HdMaterialNode2 const &n)
  {
    HexSettings h = hexSettings(n);
    auto *uvSplit = _graph->create_node<ccl::SeparateXYZNode>();
    texcoord(uvSplit, "Vector", n);
    Out size = math(ccl::NODE_MATH_MAXIMUM, h.size, fconst(1e-4f));
    Out uv = combine(math(ccl::NODE_MATH_DIVIDE, uvSplit->output("X"), size), math(ccl::NODE_MATH_DIVIDE, uvSplit->output("Y"), size), fconst(0.f));
    HexTiles t = hexTiling(uv, h);
    const bool objectSpace = param<std::string>(n, "space", "tangent") == "object";
    const float flip = param<int>(n, "invert", 0) == 1 ? -1.f : 1.f;
    Out height = source(n, "height", VtValue(0.1f));
    Out normal = _graph->create_node<ccl::GeometryNode>()->output("Normal");
    Out d[3], measure[3];
    for (int i = 0; i < 3; i++) {
      Out c = hexImage(n, t.st[i], true);  // the encoded normal
      Out encoded = c;
      if (!objectSpace) {
        // v = c * 2 - 1, its xy turned by the tile's rotation and flipped for `invert`, back to 0..1 for the normal map node
        Out v = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD, c, vconst(GfVec3f(2.f, 2.f, 2.f)), vconst(GfVec3f(-1.f, -1.f, -1.f)));
        Out vx = channel(v, "X"), vy = channel(v, "Y"), vz = channel(v, "Z");
        Out rx = math(ccl::NODE_MATH_SUBTRACT, math(ccl::NODE_MATH_MULTIPLY, t.cos[i], vx), math(ccl::NODE_MATH_MULTIPLY, t.sin[i], vy));
        Out ry = math(ccl::NODE_MATH_ADD, math(ccl::NODE_MATH_MULTIPLY, t.sin[i], vx), math(ccl::NODE_MATH_MULTIPLY, t.cos[i], vy));
        Out scaled = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD, combine(math(ccl::NODE_MATH_MULTIPLY, rx, fconst(flip)), math(ccl::NODE_MATH_MULTIPLY, ry, fconst(flip)), vz),
                           vconst(GfVec3f(0.5f, 0.5f, 0.5f)), vconst(GfVec3f(0.5f, 0.5f, 0.5f)));
        encoded = scaled;
      }
      auto *map = _graph->create_node<ccl::NormalMapNode>();
      map->set_space(objectSpace ? ccl::NODE_NORMAL_MAP_OBJECT : ccl::NODE_NORMAL_MAP_TANGENT);
      map->set_attribute(ccl::ustring("st"));
      map->input("Strength")->set(1.f);
      _graph->connect(encoded, map->input("Color"));
      Out mapped = map->output("Normal");
      // lerp(N, mapped, height)
      d[i] = vmath(ccl::NODE_VECTOR_MATH_ADD, normal,
                   vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, mapped, normal), combine(height, height, height)));
      Out dd = vmath(ccl::NODE_VECTOR_MATH_DOT_PRODUCT, d[i], d[i]);
      // sqrt(D / (1 + D)): the sine of the angle between the tile's normal and the surface's
      measure[i] = math(ccl::NODE_MATH_SQRT, math(ccl::NODE_MATH_DIVIDE, dd, math(ccl::NODE_MATH_ADD, fconst(1.f), dd)));
    }
    hexBlend(t, h, measure);
    Out sum = nullptr;
    for (int i = 0; i < 3; i++) {
      Out term = vmath(ccl::NODE_VECTOR_MATH_MULTIPLY, d[i], combine(t.weights[i], t.weights[i], t.weights[i]));
      sum = sum ? vmath(ccl::NODE_VECTOR_MATH_ADD, sum, term) : term;
    }
    _curNamed["out"] = sum;
    _curNamed["weights"] = combine(t.weights[0], t.weights[1], t.weights[2]);
    return ret(sum);
  }

  ccl::ShaderNode *materialxImage(NodeDef const &def,
                                  HdMaterialNode2 const &n,
                                  Out coords = nullptr,
                                  char const *fileName = "file",
                                  bool box = false)
  {
    auto *texture = _graph->create_node<ccl::ImageTextureNode>();
    auto file = n.parameters.find(TfToken(fileName));
    if (file != n.parameters.end() && file->second.IsHolding<SdfAssetPath>()) {
      setTextureFile(texture, file->second.UncheckedGet<SdfAssetPath>());
    }
    const std::string filter = param<std::string>(n, "filtertype", "linear");
    texture->set_interpolation(filter == "closest" ? ccl::INTERPOLATION_CLOSEST :
                               filter == "cubic"   ? ccl::INTERPOLATION_CUBIC :
                                                     ccl::INTERPOLATION_LINEAR);
    if (box) {
      texture->set_projection(ccl::NODE_IMAGE_PROJ_BOX);
      texture->set_projection_blend(std::min(std::max(param<float>(n, "blend", 1.f), 0.f), 1.f));
    }
    // Colour images follow the file's colour space; scalar and vector data is not colour
    texture->set_colorspace(def.type == "color3" || def.type == "color4" ? ccl::u_colorspace_auto :
                                                                           ccl::u_colorspace_raw);
    const std::string mode = param<std::string>(n, "uaddressmode", "periodic");
    texture->set_extension(mode == "clamp"    ? ccl::EXTENSION_EXTEND :
                           mode == "mirror"   ? ccl::EXTENSION_MIRROR :
                           mode == "constant" ? ccl::EXTENSION_CLIP :
                                                ccl::EXTENSION_REPEAT);
    clampUdimTiles(texture);
    if (coords) {
      _graph->connect(coords, texture->input("Vector"));
    }
    else if (!box) {
      input(texture, "Vector", n, "texcoord");
    }
    _pendingOutput = "Color";
    return texture;
  }

  ccl::ShaderNode *openPbr(HdMaterialNode2 const &n)
  {
    auto *bsdf = _graph->create_node<ccl::PrincipledBsdfNode>();
    const GfVec3f white(1.f);

    weighted(bsdf, "Base Color", n, "base_weight", "base_color", GfVec3f(0.8f));
    tintTransmission(bsdf, n, "transmission_weight", "transmission_color");
    input(bsdf, "Diffuse Roughness", n, "base_diffuse_roughness", VtValue(0.f));
    input(bsdf, "Metallic", n, "base_metalness", VtValue(0.f));
    input(bsdf, "Roughness", n, "specular_roughness", VtValue(0.3f));
    input(bsdf, "IOR", n, "specular_ior", VtValue(1.5f));
    input(bsdf, "Specular Tint", n, "specular_color", VtValue(white));
    input(bsdf, "Anisotropic", n, "specular_roughness_anisotropy", VtValue(0.f));
    if (linked(n, "specular_weight")) {
      input(bsdf, "Specular IOR Level", n, "specular_weight");
    }
    else {
      bsdf->input("Specular IOR Level")->set(0.5f * param<float>(n, "specular_weight", 1.f));
    }
    input(bsdf, "Transmission Weight", n, "transmission_weight", VtValue(0.f));
    input(bsdf, "Subsurface Weight", n, "subsurface_weight", VtValue(0.f));
    input(bsdf, "Subsurface Anisotropy", n, "subsurface_scatter_anisotropy", VtValue(0.f));
    {
      const float radius = param<float>(n, "subsurface_radius", 1.f);
      const GfVec3f scale = param<GfVec3f>(n, "subsurface_radius_scale", GfVec3f(1.f, 0.5f, 0.25f));
      bsdf->input("Subsurface Radius")->set(ccl::make_float3(radius * scale[0], radius * scale[1], radius * scale[2]));
    }
    input(bsdf, "Sheen Weight", n, "fuzz_weight", VtValue(0.f));
    input(bsdf, "Sheen Tint", n, "fuzz_color", VtValue(white));
    input(bsdf, "Sheen Roughness", n, "fuzz_roughness", VtValue(0.5f));
    input(bsdf, "Coat Weight", n, "coat_weight", VtValue(0.f));
    input(bsdf, "Coat Tint", n, "coat_color", VtValue(white));
    input(bsdf, "Coat Roughness", n, "coat_roughness", VtValue(0.f));
    input(bsdf, "Coat IOR", n, "coat_ior", VtValue(1.6f));
    input(bsdf, "Emission Color", n, "emission_color", VtValue(white));
    input(bsdf, "Emission Strength", n, "emission_luminance", VtValue(0.f));
    input(bsdf, "Thin Film IOR", n, "thin_film_ior", VtValue(1.4f));
    // OpenPBR thickness is in micrometres and only applies with a non-zero weight; Cycles uses nm
    bsdf->input("Thin Film Thickness")->set(
        param<float>(n, "thin_film_weight", 0.f) > 0.f ? 1000.f * param<float>(n, "thin_film_thickness", 0.5f) : 0.f);
    input(bsdf, "Alpha", n, "geometry_opacity", VtValue(1.f));
    input(bsdf, "Normal", n, "geometry_normal");
    input(bsdf, "Coat Normal", n, "geometry_coat_normal");
    return bsdf;
  }

  /// glTF PBR metallic-roughness (ND_gltf_pbr_surfaceshader) as Principled BSDF, which follows the same model.
  ccl::ShaderNode *gltfPbr(HdMaterialNode2 const &n)
  {
    auto *bsdf = _graph->create_node<ccl::PrincipledBsdfNode>();
    const GfVec3f white(1.f);
    input(bsdf, "Base Color", n, "base_color", VtValue(white));
    input(bsdf, "Metallic", n, "metallic", VtValue(1.f));
    input(bsdf, "Roughness", n, "roughness", VtValue(1.f));
    input(bsdf, "IOR", n, "ior", VtValue(1.5f));
    input(bsdf, "Specular Tint", n, "specular_color", VtValue(white));
    if (linked(n, "specular")) {
      input(bsdf, "Specular IOR Level", n, "specular");
    }
    else {
      bsdf->input("Specular IOR Level")->set(0.5f * param<float>(n, "specular", 1.f));
    }
    input(bsdf, "Transmission Weight", n, "transmission", VtValue(0.f));
    input(bsdf, "Coat Weight", n, "clearcoat", VtValue(0.f));
    input(bsdf, "Coat Roughness", n, "clearcoat_roughness", VtValue(0.f));
    input(bsdf, "Coat Normal", n, "clearcoat_normal");
    // sheen: the colour is the strength (black = none)
    input(bsdf, "Sheen Tint", n, "sheen_color", VtValue(GfVec3f(0.f)));
    input(bsdf, "Sheen Roughness", n, "sheen_roughness", VtValue(0.f));
    const GfVec3f sheen = param<GfVec3f>(n, "sheen_color", GfVec3f(0.f));
    bsdf->input("Sheen Weight")->set(linked(n, "sheen_color") || sheen != GfVec3f(0.f) ? 1.f : 0.f);
    // iridescence is a thin film (thickness in nm)
    if (linked(n, "iridescence") || param<float>(n, "iridescence", 0.f) > 0.f) {
      input(bsdf, "Thin Film Thickness", n, "iridescence_thickness", VtValue(100.f));
      input(bsdf, "Thin Film IOR", n, "iridescence_ior", VtValue(1.3f));
    }
    // emissive colour times strength
    const bool emissiveConnected = input(bsdf, "Emission Color", n, "emissive", VtValue(GfVec3f(0.f)));
    if (emissiveConnected || param<GfVec3f>(n, "emissive", GfVec3f(0.f)) != GfVec3f(0.f)) {
      input(bsdf, "Emission Strength", n, "emissive_strength", VtValue(1.f));
    }
    // alpha_mode: 0 opaque, 1 mask (cut at alpha_cutoff), 2 blend
    const int mode = param<int>(n, "alpha_mode", 0);
    if (mode == 2) {
      input(bsdf, "Alpha", n, "alpha", VtValue(1.f));
    }
    else if (mode == 1) {
      Out below = math(ccl::NODE_MATH_LESS_THAN, source(n, "alpha", VtValue(1.f)), source(n, "alpha_cutoff", VtValue(0.5f)));
      _graph->connect(math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), below), bsdf->input("Alpha"));
    }
    input(bsdf, "Normal", n, "normal");
    return bsdf;
  }

  /// Disney principled (2015 BSDF and 2012 BRDF) as Principled BSDF. The tints are the base colour blended in,
  /// the clear coat is the 0.25 strength of Disney's lobe.
  ccl::ShaderNode *disney(HdMaterialNode2 const &n, bool bsdf2015)
  {
    auto *bsdf = _graph->create_node<ccl::PrincipledBsdfNode>();
    const GfVec3f white(1.f);
    input(bsdf, "Base Color", n, "baseColor", VtValue(GfVec3f(0.16f)));
    input(bsdf, "Metallic", n, "metallic", VtValue(0.f));
    input(bsdf, "Roughness", n, "roughness", VtValue(0.5f));
    input(bsdf, "Anisotropic", n, "anisotropic", VtValue(0.f));
    auto tinted = [&](char const *amount) {  // mix(white, baseColor, amount)
      Out base = source(n, "baseColor", VtValue(GfVec3f(0.16f)));
      Out delta = vmath(ccl::NODE_VECTOR_MATH_SUBTRACT, base, vconst(white));
      return vmath(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD, delta, source(n, amount, VtValue(0.f)), vconst(white));
    };
    _graph->connect(tinted("specularTint"), bsdf->input("Specular Tint"));
    input(bsdf, "Sheen Weight", n, "sheen", VtValue(0.f));
    _graph->connect(tinted("sheenTint"), bsdf->input("Sheen Tint"));
    _graph->connect(math(ccl::NODE_MATH_MULTIPLY, source(n, "clearcoat", VtValue(0.f)), fconst(0.25f)),
                    bsdf->input("Coat Weight"));
    // clearcoatGloss 1 is a sharp coat, 0 a rough one (roughness 0.1)
    _graph->connect(math(ccl::NODE_MATH_MULTIPLY_ADD, math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), source(n, "clearcoatGloss", VtValue(1.f))),
                         fconst(0.099f), fconst(0.001f)),
                    bsdf->input("Coat Roughness"));
    if (bsdf2015) {
      input(bsdf, "Transmission Weight", n, "specTrans", VtValue(0.f));
      input(bsdf, "IOR", n, "ior", VtValue(1.5f));
    }
    else {
      input(bsdf, "Subsurface Weight", n, "subsurface", VtValue(0.f));
      // Disney's specular 0.5 is the 4 % reflectance Principled has at level 0.5
      input(bsdf, "Specular IOR Level", n, "specular", VtValue(0.5f));
    }
    return bsdf;
  }

  ccl::ShaderNode *previewSurface(HdMaterialNode2 const &n)
  {
    auto *bsdf = _graph->create_node<ccl::PrincipledBsdfNode>();
    bsdf->input("Specular IOR Level")->set(0.5f);
    // UsdPreviewSurface is a single-scattering GGX lobe (the USD specification, MaterialX's reference graph and Karma): Cycles'
    // default multiple-scattering GGX adds the light a rough lobe loses, 3 percent on a metal of roughness 0.4, 38 at 0.7
    bsdf->set_distribution(ccl::CLOSURE_BSDF_MICROFACET_GGX_GLASS_ID);

    input(bsdf, "Base Color", n, "diffuseColor", VtValue(GfVec3f(0.18f)));
    input(bsdf, "Roughness", n, "roughness", VtValue(0.5f));
    input(bsdf, "Metallic", n, "metallic", VtValue(0.f));
    input(bsdf, "Coat Weight", n, "clearcoat", VtValue(0.f));
    input(bsdf, "Coat Roughness", n, "clearcoatRoughness", VtValue(0.01f));
    input(bsdf, "IOR", n, "ior", VtValue(1.5f));
    const float threshold = param<float>(n, "opacityThreshold", 0.f);
    if (threshold <= 0.f) {
      input(bsdf, "Alpha", n, "opacity", VtValue(1.f));
    }
    else {  // cutout: a mask of opacity >= threshold instead of a fraction
      Out below = math(ccl::NODE_MATH_LESS_THAN, source(n, "opacity", VtValue(1.f)), fconst(threshold));
      _graph->connect(math(ccl::NODE_MATH_SUBTRACT, fconst(1.f), below), bsdf->input("Alpha"));
    }
    if (param<int>(n, "useSpecularWorkflow", 0)) {
      input(bsdf, "Specular Tint", n, "specularColor", VtValue(GfVec3f(1.f)));
    }

    const bool emissiveConnected = input(bsdf, "Emission Color", n, "emissiveColor", VtValue(GfVec3f(0.f)));
    const GfVec3f emissive = param<GfVec3f>(n, "emissiveColor", GfVec3f(0.f));
    if (emissiveConnected || emissive != GfVec3f(0.f)) {
      bsdf->input("Emission Strength")->set(1.f);
    }

    auto normal = n.inputConnections.find(TfToken("normal"));
    if (normal != n.inputConnections.end() && !normal->second.empty()) {
      _normalMapUV = ccl::ustring();
      auto *map = _graph->create_node<ccl::NormalMapNode>();
      map->set_space(ccl::NODE_NORMAL_MAP_TANGENT);
      HdMaterialConnection2 const &c = normal->second.front();
      _rawNormal = true;  // tell uvTexture to hand over the [0, 1] colour untouched
      if (ccl::ShaderOutput *out = output(c.upstreamNode, c.upstreamOutputName)) {
        _graph->connect(out, map->input("Color"));
        map->set_attribute(_normalMapUV);
        _graph->connect(map->output("Normal"), bsdf->input("Normal"));
      }
      _rawNormal = false;
    }
    return bsdf;
  }

  ccl::ShaderNode *uvTexture(SdfPath const &path, HdMaterialNode2 const &n)
  {
    auto *texture = _graph->create_node<ccl::ImageTextureNode>();
    auto file = n.parameters.find(TfToken("file"));
    if (file != n.parameters.end() && file->second.IsHolding<SdfAssetPath>()) {
      setTextureFile(texture, file->second.UncheckedGet<SdfAssetPath>());
    }

    // Houdini 22 hands the colour space over as the metadata of the file input instead
    std::string space = param<TfToken>(n, "sourceColorSpace", TfToken("auto")).GetString();
    if (space == "auto") {
      space = param<TfToken>(n, "colorSpace:file", TfToken("auto")).GetString();
    }
    texture->set_colorspace(space == "raw"  ? ccl::u_colorspace_raw :
                            space == "sRGB" ? ccl::u_colorspace_srgb :
                                              ccl::u_colorspace_auto);

    const std::string wrap = param<TfToken>(n, "wrapS", TfToken("useMetadata")).GetString();
    texture->set_extension(wrap == "clamp"  ? ccl::EXTENSION_EXTEND :
                           wrap == "mirror" ? ccl::EXTENSION_MIRROR :
                           wrap == "black"  ? ccl::EXTENSION_CLIP :
                                              ccl::EXTENSION_REPEAT);
    clampUdimTiles(texture);

    // Remember which UV map feeds a normal map so its tangents use the same one
    auto st = n.inputConnections.find(TfToken("st"));
    if (st != n.inputConnections.end() && !st->second.empty()) {
      if (HdMaterialNode2 const *reader = find(st->second.front().upstreamNode)) {
        if (_rawNormal) {
          _normalMapUV = ccl::ustring(param<std::string>(*reader, "varname", "st"));
        }
      }
    }
    input(texture, "Vector", n, "st");

    ccl::ShaderOutput *color = texture->output("Color");
    const GfVec4f scale = param<GfVec4f>(n, "scale", GfVec4f(1.f));
    const GfVec4f bias = param<GfVec4f>(n, "bias", GfVec4f(0.f));
    const bool identity = scale == GfVec4f(1.f) && bias == GfVec4f(0.f);
    if (!identity && !_rawNormal) {
      auto *math = _graph->create_node<ccl::VectorMathNode>();
      math->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY_ADD);
      _graph->connect(color, math->input("Vector1"));
      math->input("Vector2")->set(ccl::make_float3(scale[0], scale[1], scale[2]));
      math->input("Vector3")->set(ccl::make_float3(bias[0], bias[1], bias[2]));
      color = math->output("Vector");
    }
    _images[path].color = color;
    return texture;
  }

  HdMaterialNetwork2 const &_network;
  std::map<SdfPath, HdMaterialNode2> _overlay;
  ccl::ShaderGraph *_graph;
  ccl::Scene *_scene;
  oslShader::Sources const &_oslSources;
  std::set<SdfPath> _oslNodes;
  ccl::ShaderOutput *_defaultUv = nullptr;
  std::map<SdfPath, ccl::ShaderNode *> _built;
  std::map<SdfPath, ImageOutputs> _images;
  std::map<SdfPath, std::string> _outputNames;
  std::set<std::string> _reported;
  std::map<ccl::ShaderNode *, float> _closureIor;  // dielectric tops of layer nodes (-1: opaque)
  std::map<SdfPath, std::map<std::string, ccl::ShaderOutput *>> _namedOutputs;
  std::map<std::string, ccl::ShaderOutput *> _curNamed;  // outputs of the node being created
  ccl::ustring _normalMapUV;
  bool _rawNormal = false;
  char const *_pendingOutput = nullptr;  // output socket name chosen by create() for MaterialX nodes
};

}  // namespace

void HdHouCyclesMaterial::Sync(HdSceneDelegate *delegate,
                               HdRenderParam *renderParam,
                               HdDirtyBits *dirtyBits)
{
  if (*dirtyBits & (HdMaterial::DirtyResource | HdMaterial::DirtyParams)) {
    const SceneLock lock(renderParam);

    _haveNetwork = false;
    const VtValue resource = delegate->GetMaterialResource(GetId());
    if (resource.IsHolding<HdMaterialNetworkMap>()) {
      bool isVolume = false;
      _network = HdConvertToHdMaterialNetwork2(resource.UncheckedGet<HdMaterialNetworkMap>(), &isVolume);
      _haveNetwork = true;
      _oslSources = oslShader::findSources(delegate, GetId());
    }
    build(static_cast<HdHouCyclesSession *>(renderParam), lock.scene);
  }
  *dirtyBits = HdMaterial::Clean;
}

/// Without refractive caustics Karma lets the light through transmissive surfaces untouched (measured: no shadow under a clear ball, on the floor
/// under three panes as much light as beside them), tinted by their colour. Cycles would block it: shadow rays see the transparency added here.
/// Whether an object casts caustics is the render settings' switch (`causticsOn`) unless the object has its own (Enable Caustics, the object
/// attributes hc_caustics_on / hc_caustics_off of objectSet.cpp), so the transparency is weighted per object.
/// `rays` (1 for the rays a caustics switch concerns) for the objects that have no caustics: with caustics on only those that switch them off,
/// with caustics off every object but those that switch them on
static ccl::ShaderOutput *causticsGate(ccl::ShaderGraph *graph, ccl::ShaderOutput *rays, bool causticsOn)
{
  auto *own = graph->create_node<ccl::AttributeNode>();
  own->set_attribute(ccl::ustring(causticsOn ? "hc_caustics_off" : "hc_caustics_on"));
  auto *gate = graph->create_node<ccl::MathNode>();
  gate->set_math_type(causticsOn ? ccl::NODE_MATH_MULTIPLY : ccl::NODE_MATH_SUBTRACT);
  gate->set_use_clamp(true);
  graph->connect(rays, gate->input("Value1"));
  graph->connect(own->output("Fac"), gate->input("Value2"));
  return gate->output("Value");
}

static void addTransmissionShadows(ccl::ShaderGraph *graph, bool causticsOn)
{
  ccl::ShaderInput *surface = graph->output()->input("Surface");
  if (!surface->link) {
    return;
  }
  ccl::ShaderInput *colorIn = nullptr, *weightIn = nullptr;
  ccl::float3 color = ccl::one_float3();
  float weight = 0.f;
  for (ccl::ShaderNode *node : graph->nodes) {
    if (auto *principled = dynamic_cast<ccl::PrincipledBsdfNode *>(node)) {
      if (principled->input("Transmission Weight")->link || principled->get_transmission_weight() > 0.f) {
        colorIn = principled->input("Base Color");
        color = principled->get_base_color();
        weightIn = principled->input("Transmission Weight");
        weight = principled->get_transmission_weight();
        break;
      }
    }
    else if (auto *glass = dynamic_cast<ccl::GlassBsdfNode *>(node)) {
      colorIn = glass->input("Color");
      color = glass->get_color();
      weight = 1.f;
      break;
    }
    else if (auto *refraction = dynamic_cast<ccl::RefractionBsdfNode *>(node)) {
      colorIn = refraction->input("Color");
      color = refraction->get_color();
      weight = 1.f;
      break;
    }
  }
  if (!colorIn) {
    return;
  }
  auto *scaled = graph->create_node<ccl::VectorMathNode>();
  scaled->set_math_type(ccl::NODE_VECTOR_MATH_SCALE);
  if (colorIn->link) {
    graph->connect(colorIn->link, scaled->input("Vector1"));
  }
  else {
    scaled->set_vector1(color);
  }
  if (weightIn && weightIn->link) {
    graph->connect(weightIn->link, scaled->input("Scale"));
  }
  else {
    scaled->set_scale(weight);
  }
  auto *transparent = graph->create_node<ccl::TransparentBsdfNode>();
  graph->connect(scaled->output("Vector"), transparent->input("Color"));
  auto *path = graph->create_node<ccl::LightPathNode>();
  auto *mix = graph->create_node<ccl::MixClosureNode>();
  ccl::ShaderOutput *original = surface->link;
  graph->disconnect(surface);
  graph->connect(original, mix->input("Closure1"));
  graph->connect(transparent->output("BSDF"), mix->input("Closure2"));
  // Rays from diffuse surfaces too: they are the other half of the light sampling (MIS), and without caustics Cycles would end them here
  auto *either = graph->create_node<ccl::MathNode>();
  either->set_math_type(ccl::NODE_MATH_MAXIMUM);
  graph->connect(path->output("Is Shadow Ray"), either->input("Value1"));
  graph->connect(path->output("Is Diffuse Ray"), either->input("Value2"));
  graph->connect(causticsGate(graph, either->output("Value"), causticsOn), mix->input("Fac"));
  graph->connect(mix->output("Closure"), surface);
}

/// Without reflective caustics Karma's hair gives nothing to a ray that left a diffuse surface (measured: the floor under strands hidden
/// from the camera is as bright under kma_hair as under black strands, with any diffuse limit), as Cycles does for glossy closures; Cycles'
/// hair closures ignore the switch, so the light the fur scatters onto the skin under it was counted. Each hair BSDF is weighted down to
/// nothing for diffuse rays, per object as the transmission shadows above; the strand still blocks those rays.
static void addHairCaustics(ccl::ShaderGraph *graph, bool causticsOn)
{
  std::vector<ccl::ShaderOutput *> hairs;
  for (ccl::ShaderNode *node : graph->nodes) {
    if (dynamic_cast<ccl::PrincipledHairBsdfNode *>(node)) {
      hairs.push_back(node->output("BSDF"));
    }
  }
  for (ccl::ShaderOutput *hair : hairs) {
    const std::vector<ccl::ShaderInput *> users = hair->links;
    if (users.empty()) {
      continue;
    }
    auto *path = graph->create_node<ccl::LightPathNode>();
    auto *fade = graph->create_node<ccl::MixClosureNode>();  // Closure2 left empty: nothing
    graph->connect(causticsGate(graph, path->output("Is Diffuse Ray"), causticsOn), fade->input("Fac"));
    for (ccl::ShaderInput *user : users) {
      graph->disconnect(user);
      graph->connect(fade->output("Closure"), user);
    }
    graph->connect(hair, fade->input("Closure1"));
  }
}

void HdHouCyclesMaterial::build(HdHouCyclesSession *session, ccl::Scene *scene)
{
  // Prims hold on to the shader and to hasVolume(), and Hydra syncs them after the sprims
  bool created = !_shader;
  const bool hadVolume = _hasVolume;
  const bool hadDisplacement = _hasDisplacement;
  // what the meshes build for the shader (the tangents of a normal map are only computed when a shader reads them)
  const ccl::AttributeRequestSet hadAttributes = _shader ? _shader->attributes : ccl::AttributeRequestSet();
  if (!_shader) {
    _shader = scene->create_node<ccl::Shader>();
    _shader->name = GetId().GetString();
    // An emissive material is not a light in Karma: volumes see it only through the rays they scatter (core patch 0018)
    _shader->set_emission_is_light(false);
  }

  auto graph = std::make_unique<ccl::ShaderGraph>();
  bool built = false, surfaceBuilt = false;
  _hasVolume = false;
  _hasDisplacement = false;
  if (_haveNetwork) {
    GraphBuilder builder(_network, graph.get(), scene, _oslSources);
    const bool surface = builder.buildSurface();
    surfaceBuilt = surface;
    if (surface) {
      addTransmissionShadows(graph.get(), session->settings().refractiveCaustics());
      addHairCaustics(graph.get(), session->settings().reflectiveCaustics());
    }
    _hasVolume = builder.buildVolume();
    _volumeNeeOnly = _hasVolume && builder.usesVolumeModifiers();
    _hasDisplacement = surface && builder.buildDisplacement(builder.previewSurfaceNode());
    // A volume-only material has no surface: the geometry is transparent and only holds the medium
    built = surface || _hasVolume;
    if (surface && _hasVolume) {
      if (!_volumeShader) {
        _volumeShader = scene->create_node<ccl::Shader>();
        _volumeShader->name = GetId().GetString() + ":volume";
        created = true;
      }
      auto volumeGraph = std::make_unique<ccl::ShaderGraph>();
      GraphBuilder(_network, volumeGraph.get(), scene, _oslSources).buildVolume();
      _volumeShader->set_graph(std::move(volumeGraph));
      _volumeShader->tag_update(scene);
    }
  }
  if (_volumeShader && (!built || !_hasVolume || !surfaceBuilt)) {
    session->retireShader(_volumeShader, GetId());
    _volumeShader = nullptr;
  }
  if (!built) {
    // The default surface (cycles:match_karma_default_shader), tinted by the object colour. Typical causes: the surface is a
    // node type the delegate does not translate (OSL / VEX / unknown shaders: Cycles is built without OSL)
    if (_haveNetwork) {
      TF_WARN("Material %s: no surface the delegate can translate, using the default surface",
              GetId().GetText());
    }
    // (the unsupported node itself is named by an earlier warning)
    graph = std::make_unique<ccl::ShaderGraph>();
    auto *info = graph->create_node<ccl::ObjectInfoNode>();
    graph->connect(session->defaultSurface(graph.get(), info->output("Color")), graph->output()->input("Surface"));
  }
  session->addAovOutputs(graph.get());
  _shader->set_graph(std::move(graph));
  _shader->set_displacement_method(ccl::DISPLACE_TRUE);
  _shader->set_volume_nee_only(_volumeNeeOnly);
  _shader->tag_update(scene);
  if (_volumeShader) {
    _volumeShader->set_volume_nee_only(_volumeNeeOnly);
  }
  for (auto &variant : _variants) {  // copies for objects with another displacement method or volume settings follow the edit
    variant.second.shader->set_graph(variant.second.volumeOnly ? volumeVariantGraph(session) : variantGraph(session));
    variant.second.shader->set_volume_nee_only(_volumeNeeOnly);
    variant.second.shader->tag_update(scene);
  }
  for (auto &copy : _lightCopies) {  // and so do the geometry lights' copies
    copy.second.shader->set_graph(lightGraph(session, copy.second.overlay));
    copy.second.shader->tag_update(scene);
  }

  if (created || hadVolume != _hasVolume || hadDisplacement != _hasDisplacement || _shader->attributes.modified(hadAttributes)) {
    session->markMaterialsChanged(GetId());
  }
}

std::unique_ptr<ccl::ShaderGraph> HdHouCyclesMaterial::variantGraph(HdHouCyclesSession *session)
{
  auto graph = std::make_unique<ccl::ShaderGraph>();
  bool built = false;
  if (_haveNetwork) {
    GraphBuilder builder(_network, graph.get(), session->scene(), _oslSources);
    const bool surface = builder.buildSurface();
    if (surface) {
      addTransmissionShadows(graph.get(), session->settings().refractiveCaustics());
      addHairCaustics(graph.get(), session->settings().reflectiveCaustics());
    }
    const bool volume = builder.buildVolume();
    if (surface) {
      builder.buildDisplacement(builder.previewSurfaceNode());
    }
    built = surface || volume;
  }
  if (!built) {  // as build(): the default surface
    graph = std::make_unique<ccl::ShaderGraph>();
    auto *info = graph->create_node<ccl::ObjectInfoNode>();
    graph->connect(session->defaultSurface(graph.get(), info->output("Color")), graph->output()->input("Surface"));
  }
  session->addAovOutputs(graph.get());
  return graph;
}

namespace {

/// Emission of a geometry light added next to the closure that leads to the Surface output.
void addSurfaceEmission(ccl::ShaderGraph *graph, LightOverlay const &overlay)
{
  ccl::ShaderInput *surface = graph->output()->input("Surface");
  ccl::ShaderOutput *from = surface->link;
  const ccl::float3 radiance = ccl::make_float3(overlay.radiance[0], overlay.radiance[1], overlay.radiance[2]);
  auto *emission = graph->create_node<ccl::EmissionNode>();
  emission->set_color(radiance);
  emission->set_strength(1.f);
  if (overlay.temperature) {
    auto *blackbody = graph->create_node<ccl::BlackbodyNode>();
    blackbody->set_temperature(overlay.kelvin);
    auto *tint = graph->create_node<ccl::VectorMathNode>();
    tint->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
    tint->set_vector2(radiance);
    graph->connect(blackbody->output("Color"), tint->input("Vector1"));
    graph->connect(tint->output("Vector"), emission->input("Color"));
  }
  if (!from) {
    graph->connect(emission->output("Emission"), surface);
    return;
  }
  auto *add = graph->create_node<ccl::AddClosureNode>();
  graph->disconnect(surface);
  graph->connect(from, add->input("Closure1"));
  graph->connect(emission->output("Emission"), add->input("Closure2"));
  graph->connect(add->output("Closure"), surface);
}

/// Every Emission node of a volume graph is multiplied by the light's colour, except for camera rays.
void scaleVolumeEmission(ccl::ShaderGraph *graph, LightOverlay const &overlay)
{
  std::vector<ccl::EmissionNode *> emissions;
  for (ccl::ShaderNode *node : graph->nodes) {
    if (node->is_a(ccl::EmissionNode::get_node_type())) {
      emissions.push_back(static_cast<ccl::EmissionNode *>(node));
    }
  }
  if (emissions.empty()) {
    return;
  }
  auto *path = graph->create_node<ccl::LightPathNode>();
  auto *factor = graph->create_node<ccl::MixNode>();
  factor->set_mix_type(ccl::NODE_MIX_BLEND);
  factor->set_color1(ccl::make_float3(overlay.radiance[0], overlay.radiance[1], overlay.radiance[2]));
  factor->set_color2(ccl::make_float3(1.f, 1.f, 1.f));
  graph->connect(path->output("Is Camera Ray"), factor->input("Fac"));
  for (ccl::EmissionNode *emission : emissions) {
    auto *scaled = graph->create_node<ccl::VectorMathNode>();
    scaled->set_math_type(ccl::NODE_VECTOR_MATH_MULTIPLY);
    ccl::ShaderInput *color = emission->input("Color");
    if (color->link) {
      ccl::ShaderOutput *source = color->link;
      graph->disconnect(color);
      graph->connect(source, scaled->input("Vector1"));
    }
    else {
      scaled->set_vector1(emission->get_color());
    }
    graph->connect(factor->output("Color"), scaled->input("Vector2"));
    graph->connect(scaled->output("Vector"), color);
  }
}

}  // namespace

std::unique_ptr<ccl::ShaderGraph> HdHouCyclesMaterial::lightGraph(HdHouCyclesSession *session, LightOverlay const &overlay)
{
  if (overlay.volume) {
    auto graph = std::make_unique<ccl::ShaderGraph>();
    if (_haveNetwork && GraphBuilder(_network, graph.get(), session->scene(), _oslSources).buildVolume()) {
      scaleVolumeEmission(graph.get(), overlay);
      session->addAovOutputs(graph.get());
      return graph;
    }
  }
  auto graph = variantGraph(session);
  if (!overlay.volume) {
    addSurfaceEmission(graph.get(), overlay);
  }
  return graph;
}

ccl::Shader *HdHouCyclesMaterial::lightShader(void *owner, LightOverlay const &overlay, HdHouCyclesSession *session, ccl::Scene *scene)
{
  auto it = _lightCopies.find(owner);
  if (it == _lightCopies.end()) {
    auto *shader = scene->create_node<ccl::Shader>();
    shader->name = GetId().GetString() + ":light";
    shader->set_displacement_method(_shader ? _shader->get_displacement_method() : ccl::DISPLACE_TRUE);
    // A geometry light is sampled as a light however dim it is (Cycles' automatic choice skips emission under 0.5)
    shader->set_emission_sampling_method(ccl::EMISSION_SAMPLING_FRONT_BACK);
    shader->set_graph(lightGraph(session, overlay));
    shader->tag_update(scene);
    session->markMaterialsChanged(GetId());
    it = _lightCopies.emplace(owner, LightCopy{shader, overlay}).first;
  }
  else if (!(it->second.overlay == overlay)) {
    it->second.overlay = overlay;
    it->second.shader->set_graph(lightGraph(session, overlay));
    it->second.shader->tag_update(scene);
  }
  return it->second.shader;
}

void HdHouCyclesMaterial::releaseLightShader(void *owner, HdHouCyclesSession *session)
{
  const auto it = _lightCopies.find(owner);
  if (it != _lightCopies.end()) {
    session->retireShader(it->second.shader, GetId());
    _lightCopies.erase(it);
  }
}

ccl::Shader *HdHouCyclesMaterial::shaderForDisplacement(int method, HdHouCyclesSession *session, ccl::Scene *scene)
{
  if (method == 1 || !_shader) {
    return _shader;
  }
  const std::string key = std::to_string(method);
  auto it = _variants.find(key);
  if (it == _variants.end()) {
    auto *shader = scene->create_node<ccl::Shader>();
    shader->name = GetId().GetString() + (method == 0 ? ":bump" : ":displace_both");
    shader->set_emission_is_light(false);
    shader->set_displacement_method(method == 0 ? ccl::DISPLACE_BUMP : ccl::DISPLACE_BOTH);
    shader->set_graph(variantGraph(session));
    shader->tag_update(scene);
    session->markMaterialsChanged(GetId());
    it = _variants.emplace(key, Variant{shader, false}).first;
  }
  return it->second.shader;
}

std::unique_ptr<ccl::ShaderGraph> HdHouCyclesMaterial::volumeVariantGraph(HdHouCyclesSession *session)
{
  if (_volumeShader && _haveNetwork) {
    auto graph = std::make_unique<ccl::ShaderGraph>();
    if (GraphBuilder(_network, graph.get(), session->scene(), _oslSources).buildVolume()) {
      return graph;
    }
  }
  return variantGraph(session);
}

ccl::Shader *HdHouCyclesMaterial::shaderForVolume(VolumeSettings const &settings,
                                                  bool volumeOnly,
                                                  HdHouCyclesSession *session,
                                                  ccl::Scene *scene)
{
  ccl::Shader *base = volumeOnly ? volumeShader() : _shader;
  VolumeSettings shaderSide;  // what ends up on the shader (closest is an image setting; velocity blur is the object's)
  shaderSide.stepRate = settings.stepRate;
  shaderSide.sampling = settings.sampling;
  shaderSide.interpolation = settings.interpolation == "cubic" ? "cubic" : "linear";
  shaderSide.homogeneous = settings.homogeneous;
  if (!base || shaderSide == VolumeSettings()) {
    if (base) {  // the defaults: the shader itself, with the flags a variant may have changed back
      applyVolumeSettings(scene, base, shaderSide);
    }
    return base;
  }
  const std::string key = "v" + std::string(volumeOnly ? "1" : "0") + shaderSide.shaderKey();
  auto it = _variants.find(key);
  if (it == _variants.end()) {
    auto *shader = scene->create_node<ccl::Shader>();
    shader->name = GetId().GetString() + ":volume" + shaderSide.shaderKey();
    shader->set_displacement_method(_shader->get_displacement_method());
    shader->set_graph(volumeOnly ? volumeVariantGraph(session) : variantGraph(session));
    shader->set_emission_is_light(false);
    shader->set_volume_nee_only(_volumeNeeOnly);
    applyVolumeSettings(scene, shader, shaderSide);
    shader->set_volume_step_rate(1.f / shaderSide.stepRate);
    shader->tag_update(scene);
    session->markMaterialsChanged(GetId());
    it = _variants.emplace(key, Variant{shader, volumeOnly}).first;
  }
  return it->second.shader;
}

void HdHouCyclesMaterial::Finalize(HdRenderParam *renderParam)
{
  for (auto &variant : _variants) {
    static_cast<HdHouCyclesSession *>(renderParam)->retireShader(variant.second.shader, GetId());
  }
  _variants.clear();
  for (auto &copy : _lightCopies) {
    static_cast<HdHouCyclesSession *>(renderParam)->retireShader(copy.second.shader, GetId());
  }
  _lightCopies.clear();
  if (_shader) {
    const SceneLock lock(renderParam);
    auto *session = static_cast<HdHouCyclesSession *>(renderParam);
    session->retireShader(_shader, GetId());
    _shader = nullptr;
    if (_volumeShader) {
      session->retireShader(_volumeShader, GetId());
      _volumeShader = nullptr;
    }
  }
}

PXR_NAMESPACE_CLOSE_SCOPE
