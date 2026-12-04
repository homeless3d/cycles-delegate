// SPDX-License-Identifier: Apache-2.0
#include "delegate/oslShader.h"

#include "scene/osl.h"
#include "scene/scene.h"
#include "scene/shader.h"
#include "scene/shader_graph.h"
#include "scene/shader_nodes.h"
#include "util/md5.h"
#include "util/path.h"

#ifdef WITH_OSL
#  include <OSL/oslcomp.h>
#endif

#include <pxr/base/tf/stringUtils.h>
#include <pxr/imaging/hd/dataSource.h>
#include <pxr/imaging/hd/materialNetworkSchema.h>
#include <pxr/imaging/hd/materialNodeSchema.h>
#include <pxr/imaging/hd/materialSchema.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/sceneIndex.h>
#include <pxr/usd/sdf/assetPath.h>

#include <algorithm>
#include <cstdio>
#include <fstream>
#include <mutex>
#include <sstream>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace oslShader {

Sources findSources(HdSceneDelegate *delegate, SdfPath const &material)
{
  Sources sources;
  HdSceneIndexBaseRefPtr const index = delegate->GetRenderIndex().GetTerminalSceneIndex();
  if (!index) {
    return sources;
  }
  HdContainerDataSourceHandle const networks =
      HdMaterialSchema::GetFromParent(index->GetPrim(material).dataSource).GetContainer();
  if (!networks) {
    return sources;
  }
  for (TfToken const &context : networks->GetNames()) {
    HdContainerDataSourceHandle const network = HdContainerDataSource::Cast(networks->Get(context));
    HdContainerDataSourceHandle const nodes =
        network ? HdContainerDataSource::Cast(network->Get(HdMaterialNetworkSchemaTokens->nodes)) : nullptr;
    if (!nodes) {
      continue;
    }
    for (TfToken const &name : nodes->GetNames()) {
      HdContainerDataSourceHandle const node = HdContainerDataSource::Cast(nodes->Get(name));
      HdContainerDataSourceHandle const info =
          node ? HdContainerDataSource::Cast(node->Get(HdMaterialNodeSchemaTokens->nodeTypeInfo)) : nullptr;
      if (!info) {
        continue;
      }
      Source source;
      for (TfToken const &key : info->GetNames()) {  // osl: or OSL:, USD does not settle on one (docs/osl.md)
        const std::string lower = TfStringToLower(key.GetString());
        if (lower != "osl:sourceasset" && lower != "osl:sourcecode") {
          continue;
        }
        HdSampledDataSourceHandle const sampled = HdSampledDataSource::Cast(info->Get(key));
        const VtValue value = sampled ? sampled->GetValue(0.f) : VtValue();
        if (value.IsHolding<SdfAssetPath>()) {
          SdfAssetPath const &asset = value.UncheckedGet<SdfAssetPath>();
          source.file = asset.GetResolvedPath().empty() ? asset.GetAssetPath() : asset.GetResolvedPath();
        }
        else if (value.IsHolding<std::string>()) {
          source.code = value.UncheckedGet<std::string>();
        }
        else if (value.IsHolding<TfToken>()) {
          source.code = value.UncheckedGet<TfToken>().GetString();
        }
      }
      if (!source.file.empty() || !source.code.empty()) {
        sources[SdfPath(name.GetString())] = std::move(source);
      }
    }
  }
  return sources;
}

std::string exposeCi(std::string const &oso)
{
  std::vector<std::string> lines;
  {
    std::istringstream stream(oso);
    for (std::string line; std::getline(stream, line);) {
      lines.push_back(line);
    }
  }
  static const std::string globalCi = "global\tclosure color\tCi\t";
  int ci = -1, end = -1, opCount = 0;
  bool inCode = false;
  std::vector<std::pair<int, int>> exits;  // line, instruction
  for (int i = 0; i < int(lines.size()); i++) {
    std::string const &line = lines[i];
    if (line.rfind("oparam\tclosure color\t", 0) == 0) {
      return oso;  // it has a closure output of its own
    }
    if (line.rfind(globalCi, 0) == 0) {
      ci = i;
    }
    else if (line.rfind("code ", 0) == 0) {
      inCode = true;
    }
    else if (inCode && !line.empty() && line[0] == '\t') {
      if (line.rfind("\tend", 0) == 0) {
        end = i;
        break;
      }
      if (line.rfind("\texit", 0) == 0) {
        exits.emplace_back(i, opCount);
      }
      opCount++;
    }
  }
  // %write{first,last} is an empty range (first > last) if the shader never writes Ci
  if (ci < 0 || end < 0) {
    return oso;
  }
  int firstRead = 0, lastRead = 0, firstWrite = 0, lastWrite = 0;
  if (std::sscanf(lines[ci].c_str() + globalCi.size(), "%%read{%d,%d} %%write{%d,%d}", &firstRead, &lastRead, &firstWrite, &lastWrite) != 4 ||
      firstWrite > lastWrite)
  {
    return oso;
  }
  const std::string op = std::to_string(opCount);  // the index of the new instruction, where the old "end" was

  // exit() leaves the layer before the copy: jump to the copy instead (an "if" on a constant 0, the same number of instructions)
  static const std::string zero = "$Ci_out_false";
  for (auto const &[line, instruction] : exits) {
    lines[line] = "\tif\t\t" + zero + " " + op + " " + op + " \t%argrw{\"r\"}";
  }
  lines[end] = "\tassign\t\tCi_out Ci \t%argrw{\"wr\"}\n" + lines[end];

  std::string symbols = "oparam\tclosure color\tCi_out\t\t%read{2147483647,-1} %write{" + op + "," + op + "}\n";
  symbols += globalCi + "%read{" + std::to_string(std::min(firstRead, opCount)) + "," + std::to_string(std::max(lastRead, opCount)) + "} %write{" +
             std::to_string(firstWrite) + "," + std::to_string(lastWrite) + "}";
  if (!exits.empty()) {
    symbols += "\nconst\tint\t" + zero + "\t0\t\t%read{" + std::to_string(exits.front().second) + "," + std::to_string(exits.back().second) +
               "} %write{2147483647,-1}";
  }
  lines[ci] = symbols;

  std::string result;
  for (std::string const &line : lines) {
    result += line;
    result += '\n';
  }
  return result;
}

#ifdef WITH_OSL

bool active(ccl::Scene const *scene)
{
  return scene->shader_manager->use_osl();
}

namespace {

bool readFile(std::string const &path, std::string *text)
{
  std::ifstream file(path, std::ios::binary);
  if (!file) {
    return false;
  }
  std::ostringstream stream;
  stream << file.rdbuf();
  *text = stream.str();
  return true;
}

/// .osl source to .oso text. Cycles' own OSLShaderManager::osl_compile would write the .oso beside the source, which may not be
/// writable and is not ours to touch. The compiler is not thread safe (Cycles has the same lock) and materials sync in parallel.
bool compile(std::string const &code, Source const &source, std::string *oso)
{
  static std::mutex mutex;
  static std::map<std::string, std::string> compiled;  // a material edit rebuilds every node of its graph
  const std::lock_guard<std::mutex> lock(mutex);
  const std::string shaderPath = ccl::path_get("shader");
  std::vector<std::string> options = {"-I" + shaderPath};
  if (!source.file.empty()) {
    options.push_back("-I" + ccl::path_dirname(source.file));
  }
  if (!source.includePath.empty()) {
    options.push_back("-I" + source.includePath);
  }
  const std::string key = source.file + "\n" + ccl::util_md5_string(code);
  auto it = compiled.find(key);
  if (it != compiled.end()) {
    *oso = it->second;
    return true;
  }
  OSL::OSLCompiler compiler(&OSL::ErrorHandler::default_handler());
  if (!compiler.compile_buffer(code, *oso, options, ccl::path_join(shaderPath, "stdcycles.h"), source.file.empty() ? "inline.osl" : source.file)) {
    return false;
  }
  compiled[key] = *oso;
  return true;
}

}  // namespace

ccl::ShaderNode *create(ccl::Scene *scene, ccl::ShaderGraph *graph, Source const &source)
{
  std::string oso;
  if (!source.code.empty()) {
    if (!compile(source.code, source, &oso)) {
      return nullptr;
    }
  }
  else {
    std::string text;
    if (!readFile(source.file, &text)) {
      std::fprintf(stderr, "hdHouCycles: warning: cannot read OSL shader '%s'\n", source.file.c_str());
      return nullptr;
    }
    if (TfStringEndsWith(source.file, ".oso")) {
      oso = std::move(text);
    }
    else if (!compile(text, source, &oso)) {
      return nullptr;
    }
  }
  oso = exposeCi(oso);
  return ccl::OSLShaderManager::osl_node(graph, scene->shader_manager.get(), "", ccl::util_md5_string(oso), oso);
}

#else

bool active(ccl::Scene const *)
{
  return false;
}

ccl::ShaderNode *create(ccl::Scene *, ccl::ShaderGraph *, Source const &)
{
  return nullptr;
}

#endif

}  // namespace oslShader

PXR_NAMESPACE_CLOSE_SCOPE
