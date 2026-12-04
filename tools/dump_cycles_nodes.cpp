// Dumps every Cycles shader node type (name, sockets, defaults, enum values) as JSON.
// The generated file (src/houdini/cycles_nodes.json) is the single source for the native Cycles
// nodes: tools/gen_cycles_hda.py builds the Houdini VOP definitions from it and docs/cycles_native_nodes.md
// is generated from it. Built by `ninja -C build/hou-hfsNN cyclesDumpNodes`; see tools/gen_cycles_nodes.sh.
#include "graph/node.h"
#include "graph/node_type.h"
#include "scene/shader_graph.h"

#include <algorithm>
#include <cstdio>
#include <string>
#include <vector>

using namespace ccl;

static std::string esc(std::string const &s)
{
  std::string r;
  for (char c : s) {
    if (c == '"' || c == '\\') {
      r += '\\';
    }
    r += c;
  }
  return r;
}

static std::string defaultValue(SocketType const &s)
{
  char b[160];
  const void *d = s.default_value;
  switch (s.type) {
    case SocketType::BOOLEAN:
      return *(const bool *)d ? "true" : "false";
    case SocketType::FLOAT:
      snprintf(b, sizeof b, "%.9g", *(const float *)d);
      return b;
    case SocketType::INT:
      snprintf(b, sizeof b, "%d", *(const int *)d);
      return b;
    case SocketType::UINT:
      snprintf(b, sizeof b, "%u", *(const unsigned *)d);
      return b;
    case SocketType::ENUM:
      snprintf(b, sizeof b, "%d", *(const int *)d);
      return b;
    case SocketType::COLOR:
    case SocketType::VECTOR:
    case SocketType::POINT:
    case SocketType::NORMAL: {
      const float3 v = *(const float3 *)d;
      snprintf(b, sizeof b, "[%.9g, %.9g, %.9g]", v.x, v.y, v.z);
      return b;
    }
    case SocketType::POINT2: {
      const float2 v = *(const float2 *)d;
      snprintf(b, sizeof b, "[%.9g, %.9g]", v.x, v.y);
      return b;
    }
    case SocketType::STRING:
      return "\"" + esc(((const ustring *)d)->string()) + "\"";
    default:
      return "null";
  }
}

int main(int argc, char **argv)
{
  std::vector<const NodeType *> nodes;
  for (auto const &it : NodeType::types()) {
    if (it.second.type == NodeType::SHADER) {
      nodes.push_back(&it.second);
    }
  }
  std::sort(nodes.begin(), nodes.end(), [](const NodeType *a, const NodeType *b) {
    return a->name.string() < b->name.string();
  });
  FILE *out = argc > 1 ? fopen(argv[1], "w") : stdout;
  fprintf(out, "{\n  \"cycles_version\": \"4.4.0\",\n  \"nodes\": [\n");
  for (size_t n = 0; n < nodes.size(); n++) {
    const NodeType *t = nodes[n];
    fprintf(out, "    {\"name\": \"%s\", \"inputs\": [\n", t->name.c_str());
    for (size_t i = 0; i < t->inputs.size(); i++) {
      SocketType const &s = t->inputs[i];
      fprintf(out,
              "      {\"name\": \"%s\", \"ui_name\": \"%s\", \"type\": \"%s\", \"flags\": %d, \"default\": %s",
              s.name.c_str(),
              esc(s.ui_name.string()).c_str(),
              SocketType::type_name(s.type).c_str(),
              s.flags,
              defaultValue(s).c_str());
      if (s.enum_values) {
        fprintf(out, ", \"enum\": {");
        std::vector<std::pair<int, std::string>> items;
        for (auto const &e : *s.enum_values) {
          items.emplace_back(e.second, e.first.string());
        }
        std::sort(items.begin(), items.end());
        for (size_t k = 0; k < items.size(); k++) {
          fprintf(out, "%s\"%s\": %d", k ? ", " : "", items[k].second.c_str(), items[k].first);
        }
        fprintf(out, "}");
      }
      fprintf(out, "}%s\n", i + 1 < t->inputs.size() ? "," : "");
    }
    fprintf(out, "    ], \"outputs\": [\n");
    for (size_t i = 0; i < t->outputs.size(); i++) {
      SocketType const &s = t->outputs[i];
      fprintf(out,
              "      {\"name\": \"%s\", \"ui_name\": \"%s\", \"type\": \"%s\"}%s\n",
              s.name.c_str(),
              esc(s.ui_name.string()).c_str(),
              SocketType::type_name(s.type).c_str(),
              i + 1 < t->outputs.size() ? "," : "");
    }
    fprintf(out, "    ]}%s\n", n + 1 < nodes.size() ? "," : "");
  }
  fprintf(out, "  ]\n}\n");
  if (out != stdout) {
    fclose(out);
  }
  return 0;
}
