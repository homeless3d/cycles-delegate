// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/usd/sdf/path.h>

#include <map>
#include <string>

namespace ccl {
class Scene;
class ShaderGraph;
class ShaderNode;
}  // namespace ccl

PXR_NAMESPACE_OPEN_SCOPE

/// OSL shaders in a material (docs/osl.md). OSL headers stay in the .cpp: the rest of the delegate builds with or without OSL.
namespace oslShader {

/// A shader authored as a file (info:osl:sourceAsset, .osl or .oso) or inline (info:osl:sourceCode).
struct Source {
  std::string file, code;
  std::string includePath;  // besides Cycles' shaders and the directory of the file
};
using Sources = std::map<SdfPath, Source>;

/// The OSL source shaders of a material, by node. Hydra's network has an empty node type for them and only the scene index
/// says where they are.
Sources findSources(HdSceneDelegate *delegate, SdfPath const &material);

/// True if this scene shades with OSL: the build has it and cycles:shading_system asks for it, on the CPU.
bool active(ccl::Scene const *scene);

/// A Cycles node for the shader, with a socket per parameter; null if it cannot be loaded or compiled (OSL's errors go to stderr).
ccl::ShaderNode *create(ccl::Scene *scene, ccl::ShaderGraph *graph, Source const &source);

/// A shader that only writes Ci gets an output with that value: Cycles only reads closure outputs (the name is Ci_out). Text of
/// an .oso goes in and out. Unchanged if the shader has a closure output or does not write Ci. Exposed for its test.
std::string exposeCi(std::string const &oso);

}  // namespace oslShader

PXR_NAMESPACE_CLOSE_SCOPE
