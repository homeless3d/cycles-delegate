#pragma once

#include <pxr/base/gf/vec2i.h>
#include <pxr/imaging/hd/renderBuffer.h>

#include <atomic>
#include <mutex>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

/// CPU-side AOV buffer handed to Hydra clients (husk, Solaris viewport).
class HdHouCyclesRenderBuffer final : public HdRenderBuffer {
 public:
  explicit HdHouCyclesRenderBuffer(SdfPath const &id) : HdRenderBuffer(id) {}

  void Finalize(HdRenderParam *renderParam) override;

  bool Allocate(GfVec3i const &dimensions, HdFormat format, bool multiSampled) override;
  unsigned int GetWidth() const override { return _width; }
  unsigned int GetHeight() const override { return _height; }
  unsigned int GetDepth() const override { return 1; }
  HdFormat GetFormat() const override { return _format; }
  bool IsMultiSampled() const override { return false; }
  void *Map() override;
  void Unmap() override { _mapCount--; }
  bool IsMapped() const override { return _mapCount > 0; }
  void Resolve() override {}
  bool IsConverged() const override { return _converged; }
  void SetConverged(bool converged) { _converged = converged; }

  /// husk reads an integer buffer as if it held floats, so render vars of an integer type
  /// (Karma's `primid`, `element`) are stored as floats holding the same values.
  void ConvertIntToFloat();

  /// Copies a tile of float pixels (Cycles' layout) into the buffer, converting to its format.
  /// `isId` pixels hold 1-based ids and are stored as 0-based with -1 meaning "no prim".
  void WritePixels(float const *src, GfVec2i offset, GfVec2i size, int channels, bool isId);

 private:
  void _Deallocate() override;

  unsigned int _width = 0, _height = 0;
  HdFormat _format = HdFormatInvalid;
  std::mutex _mutex;  // the render thread writes tiles while Hydra may resize the buffer
  std::vector<uint8_t> _data;
  std::atomic<int> _mapCount{0};
  bool _converged = false;
  bool _intAsFloat = false;  // see ConvertIntToFloat
};

PXR_NAMESPACE_CLOSE_SCOPE
