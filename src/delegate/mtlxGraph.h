// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <string>
#include <vector>

/// MaterialX node definitions implemented as node graphs (circle, grid, hexagon, colorcorrect, unifiednoise, the colour
/// space transforms ...). Houdini ships the MaterialX libraries ($HFS/houdini/materialx/libraries); this reads the graph of
/// a definition once so material.cpp can expand a node whose definition it has no direct mapping for into the nodes it
/// does map. MaterialX headers stay in the .cpp.
namespace mtlxGraph {

struct Input {
  std::string name, type;
  std::string value;          // authored value (MaterialX string form), empty if none
  std::string nodeName;       // connected sibling node
  std::string output;         // output of that sibling (multi output nodes)
  std::string interfaceName;  // bound to an input of the definition
  std::string defaultGeomProp;  // not authored: the node reads this geometry (UV0, Pworld ...) by default
};

struct Node {
  std::string name, nodeDef, category, type;
  std::vector<Input> inputs;
};

struct Output {
  std::string name, type, nodeName, output, interfaceName, value;
};

/// An input of the definition itself.
struct Port {
  std::string name, type, value, defaultGeomProp;
};

struct Graph {
  std::vector<Node> nodes;
  std::vector<Output> outputs;
  std::vector<Port> ports;
};

/// The graph implementing `nodeDefId` (ND_circle_float ...), or null when it is not a node graph or the libraries
/// cannot be found.
Graph const *find(std::string const &nodeDefId);

/// The OSL MaterialXGenOsl writes for a definition, for those with no Cycles equivalent (docs/osl.md).
struct GeneratedOsl {
  std::string code;
  std::string includePath;  // the genosl headers the code includes
  struct Socket {
    std::string socket, input, defaultGeomProp;  // the generator renames some inputs: `mix` is the variable `mix1`
  };
  std::vector<Socket> sockets;
};

/// Null if the definition has no OSL implementation, or passes a type Cycles' OSL sockets cannot carry (matrices, arrays, a string
/// output), or in a build without OSL. The result lives until the process ends.
GeneratedOsl const *generateOsl(std::string const &nodeDefId);

}  // namespace mtlxGraph
