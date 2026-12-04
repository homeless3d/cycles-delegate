#pragma once

#include <pxr/imaging/hd/material.h>

#include <pxr/usd/sdf/assetPath.h>

#include <functional>

namespace ccl {
class ImageTextureNode;
class ShaderGraph;
class ShaderNode;
class ShaderOutput;
}  // namespace ccl

PXR_NAMESPACE_OPEN_SCOPE

/// Native Cycles shader nodes: a UsdShade shader whose `info:id` is `cycles:<node type>` (the type name of the
/// ccl::NodeType, e.g. `cycles:principled_bsdf`) is built directly as that Cycles node. Inputs are the Cycles socket
/// names (`inputs:base_color`), outputs likewise (`outputs:BSDF`), enum sockets are the Cycles enum names as tokens.
/// The Houdini VOP types are generated from the same registry (tools/gen_cycles_hda.py), see docs/milestones/M4b.
namespace cyclesNodes {

constexpr char const *prefix = "cycles:";

inline bool isCyclesId(std::string const &id) { return id.compare(0, 7, prefix) == 0; }

/// Resolves one connection of the network to the Cycles output it feeds from (null if its node is not translatable).
using Resolver = std::function<ccl::ShaderOutput *(HdMaterialConnection2 const &)>;

/// What the material builder lends to the native nodes.
struct Hooks {
  Resolver resolve;
  /// Sets the file of an Image Texture node (UDIM tiles are found next to the pattern); plain `filename` if empty.
  std::function<void(ccl::ImageTextureNode *, SdfAssetPath const &)> textureFile;
};

/// Creates the node for `id` in `graph` and sets or connects its sockets; null (after one warning) for an unknown id.
ccl::ShaderNode *create(std::string const &id, HdMaterialNode2 const &node, ccl::ShaderGraph *graph, Hooks const &hooks);

/// The output socket named `usdOutput` (the Cycles socket name; a leading `outputs:` is accepted), or the first one.
ccl::ShaderOutput *output(ccl::ShaderNode *node, TfToken const &usdOutput);

}  // namespace cyclesNodes

PXR_NAMESPACE_CLOSE_SCOPE
