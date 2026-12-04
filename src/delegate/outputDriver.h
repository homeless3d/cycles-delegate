#pragma once

#include "session/output_driver.h"

#include <pxr/pxr.h>

#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;

/// Receives Cycles' render tiles and copies each bound AOV into its Hydra render buffer.
class HdHouCyclesOutputDriver final : public ccl::OutputDriver {
 public:
  explicit HdHouCyclesOutputDriver(HdHouCyclesSession *session) : _session(session) {}

  void write_render_tile(Tile const &tile) override;
  bool update_render_tile(Tile const &tile) override;

 private:
  HdHouCyclesSession *_session;
  /// Scratch pixels of update_render_tile (it runs on Cycles' render thread only). Kept between updates: allocating and zeroing a
  /// 4K float buffer for every refresh was a third of the hand-off (tools/bench_viewport_copy.py); released when a render ends.
  std::vector<float> _pixels, _part, _lost, _converted, _stretched, _mask, _position, _depth, _normal;
  std::vector<int> _columns;  // the source column of each buffer column, while a navigation render is stretched
  /// In husk nobody watches a render in progress, so the hand-off of unfinished tiles is held to a few per cent of the render
  /// time: when and how long the last one was (seconds).
  bool _finalTile = false;
  double _lastUpdate = 0.0, _lastUpdateSeconds = 0.0;
};

PXR_NAMESPACE_CLOSE_SCOPE
