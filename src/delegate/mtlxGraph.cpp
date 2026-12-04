// SPDX-License-Identifier: Apache-2.0
#include "delegate/mtlxGraph.h"

#include <MaterialXCore/Document.h>
#include <MaterialXFormat/Util.h>
#ifdef WITH_OSL
#  include <cstdint>
#  include <MaterialXGenOsl/OslShaderGenerator.h>
#  include <MaterialXGenShader/GenContext.h>
#  include <MaterialXGenShader/Shader.h>
#endif
#include <MaterialXFormat/XmlIo.h>

#include <cstdlib>
#include <map>
#include <memory>
#include <mutex>

namespace mx = MaterialX;

namespace mtlxGraph {

namespace {

struct Library {
  mx::DocumentPtr doc;
  std::map<std::string, std::unique_ptr<Graph>> graphs;
  std::mutex lock;
};

Library &library()
{
  static Library *lib = [] {
    auto *l = new Library;  // lives until the process ends (graphs are handed out by pointer)
    char const *hfs = std::getenv("HFS");
    if (!hfs || !*hfs) {
      return l;
    }
    try {
      l->doc = mx::createDocument();
      mx::FileSearchPath path;
      path.append(mx::FilePath(hfs) / "houdini" / "materialx" / "libraries");
      mx::loadLibraries({"stdlib", "pbrlib", "bxdf", "cmlib", "houdini", "nprlib"}, path, l->doc);
    }
    catch (std::exception const &) {
      l->doc.reset();
    }
    return l;
  }();
  return *lib;
}

#ifdef WITH_OSL
/// Cycles' sockets are float, int, string, colour, vector and closure (scene/osl.cpp, osl_node).
bool socketsCanCarry(mx::NodeDefPtr const &def)
{
  auto unsupported = [](std::string const &type) { return type == "matrix33" || type == "matrix44" || type.find("array") != std::string::npos; };
  for (mx::InputPtr const &in : def->getActiveInputs()) {
    if (unsupported(in->getType())) {
      return false;
    }
  }
  for (mx::OutputPtr const &out : def->getActiveOutputs()) {
    if (unsupported(out->getType()) || out->getType() == "string" || out->getType() == "filename") {
      return false;
    }
  }
  return true;
}

std::unique_ptr<GeneratedOsl> generate(mx::DocumentPtr const &library, std::string const &id, mx::FilePath const &libraries)
{
  mx::NodeDefPtr def = library->getNodeDef(id);
  if (!def || !socketsCanCarry(def)) {
    return nullptr;
  }
  if (def->getNodeString() == "time" || def->getNodeString() == "frame") {
    return nullptr;  // they ask getattribute, and Cycles' OSL has neither: a wrong constant (1 for the frame) is worse than the warning
  }
  if (def->getNodeString() == "heighttonormal" && !def->getActiveInput("texcoord")) {
    return nullptr;  // Houdini 21's reads Dx and Dy alone, which in Cycles run along a diagonal of the surface (docs/osl.md): the normal leans the wrong way
  }
  mx::DocumentPtr doc = mx::createDocument();
  doc->importLibrary(library);
  mx::FileSearchPath path;
  path.append(libraries);
  mx::loadLibraries({"targets"}, path, doc);  // what says "genosl" is a target
  mx::NodePtr node = doc->addNodeInstance(def, "n");
  node->addInputsFromNodeDef();
  mx::GenContext context(mx::OslShaderGenerator::create());
  context.registerSourceCodeSearchPath(libraries);
  mx::ShaderPtr shader = context.getShaderGenerator().generate("mtlx_" + id, node, context);

  auto result = std::make_unique<GeneratedOsl>();
  result->code = shader->getSourceCode(mx::Stage::PIXEL);
  result->includePath = (libraries / "stdlib" / "genosl" / "include").asString();
  for (auto const &block : shader->getStage(mx::Stage::PIXEL).getUniformBlocks()) {
    for (mx::ShaderPort *port : block.second->getVariableOrder()) {
      std::string const &portPath = port->getPath();
      const std::string input = portPath.substr(portPath.rfind('/') + 1);
      mx::InputPtr in = def->getActiveInput(input);
      result->sockets.push_back({port->getVariable(), input, in ? in->getDefaultGeomPropString() : std::string()});
    }
  }
  return result;
}
#endif

std::unique_ptr<Graph> read(mx::DocumentPtr const &doc, std::string const &id)
{
  mx::NodeDefPtr def = doc->getNodeDef(id);
  if (!def) {
    return nullptr;
  }
  mx::InterfaceElementPtr impl = def->getImplementation();
  mx::NodeGraphPtr graph = impl ? impl->asA<mx::NodeGraph>() : nullptr;
  if (!graph) {
    return nullptr;
  }
  auto result = std::make_unique<Graph>();
  for (mx::InputPtr const &port : def->getInputs()) {
    result->ports.push_back({port->getName(), port->getType(), port->getValueString(), port->getDefaultGeomPropString()});
  }
  for (mx::NodePtr const &node : graph->getNodes()) {
    mx::NodeDefPtr inner = node->getNodeDef();
    if (!inner) {
      return nullptr;  // a node the library cannot resolve: leave the whole definition unmapped
    }
    Node out;
    out.name = node->getName();
    out.nodeDef = inner->getName();
    out.category = node->getCategory();
    out.type = node->getType();
    for (mx::InputPtr const &input : node->getInputs()) {
      Input in;
      in.name = input->getName();
      in.type = input->getType();
      in.value = input->getValueString();
      in.nodeName = input->getNodeName();
      in.output = input->getOutputString();
      in.interfaceName = input->getInterfaceName();
      if (!input->getNodeGraphString().empty()) {
        return nullptr;
      }
      out.inputs.push_back(std::move(in));
    }
    // inputs the graph leaves alone take the defaults of the inner node's own definition
    for (mx::InputPtr const &declared : inner->getInputs()) {
      bool authored = false;
      for (Input const &have : out.inputs) {
        authored |= have.name == declared->getName();
      }
      if (authored) {
        continue;
      }
      Input in;
      in.name = declared->getName();
      in.type = declared->getType();
      in.value = declared->getValueString();
      in.defaultGeomProp = declared->getDefaultGeomPropString();
      if (!in.value.empty() || !in.defaultGeomProp.empty()) {
        out.inputs.push_back(std::move(in));
      }
    }
    result->nodes.push_back(std::move(out));
  }
  for (mx::OutputPtr const &output : graph->getOutputs()) {
    Output out;
    out.name = output->getName();
    out.type = output->getType();
    out.nodeName = output->getNodeName();
    out.output = output->getOutputString();
    out.interfaceName = output->getInterfaceName();
    out.value = output->getValueString();
    result->outputs.push_back(std::move(out));
  }
  return result;
}

}  // namespace

Graph const *find(std::string const &nodeDefId)
{
  Library &lib = library();
  if (!lib.doc) {
    return nullptr;
  }
  std::lock_guard<std::mutex> guard(lib.lock);
  auto it = lib.graphs.find(nodeDefId);
  if (it == lib.graphs.end()) {
    std::unique_ptr<Graph> graph;
    try {
      graph = read(lib.doc, nodeDefId);
    }
    catch (std::exception const &) {
    }
    it = lib.graphs.emplace(nodeDefId, std::move(graph)).first;
  }
  return it->second.get();
}

GeneratedOsl const *generateOsl(std::string const &nodeDefId)
{
#ifdef WITH_OSL
  static std::map<std::string, std::unique_ptr<GeneratedOsl>> generated;
  Library &l = library();
  const std::lock_guard<std::mutex> guard(l.lock);
  auto it = generated.find(nodeDefId);
  if (it == generated.end()) {
    std::unique_ptr<GeneratedOsl> result;
    if (l.doc) {
      try {
        result = generate(l.doc, nodeDefId, mx::FilePath(std::getenv("HFS")) / "houdini" / "materialx" / "libraries");
      }
      catch (std::exception const &) {
        // no OSL implementation (arrayappend, thin_film_bsdf, ...): the node stays untranslated
      }
    }
    it = generated.emplace(nodeDefId, std::move(result)).first;
  }
  return it->second.get();
#else
  (void)nodeDefId;
  return nullptr;
#endif
}

}  // namespace mtlxGraph
