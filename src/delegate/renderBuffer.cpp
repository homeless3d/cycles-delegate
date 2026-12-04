#include "delegate/renderBuffer.h"
#include "delegate/session.h"

#include <pxr/base/gf/half.h>
#include <pxr/base/gf/vec3i.h>

#include <algorithm>
#include <cstring>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

HdFormat floatFormatOf(HdFormat format)
{
  switch (format) {
    case HdFormatInt32: return HdFormatFloat32;
    case HdFormatInt32Vec2: return HdFormatFloat32Vec2;
    case HdFormatInt32Vec3: return HdFormatFloat32Vec3;
    case HdFormatInt32Vec4: return HdFormatFloat32Vec4;
    default: return format;
  }
}

}  // namespace

void HdHouCyclesRenderBuffer::Finalize(HdRenderParam *renderParam)
{
  static_cast<HdHouCyclesSession *>(renderParam)->removeAovBinding(this);
  HdRenderBuffer::Finalize(renderParam);
}

bool HdHouCyclesRenderBuffer::Allocate(GfVec3i const &dimensions, HdFormat format, bool)
{
  const std::lock_guard<std::mutex> lock(_mutex);
  _width = dimensions[0];
  _height = dimensions[1];
  _format = _intAsFloat ? floatFormatOf(format) : format;
  _data.assign(size_t(_width) * _height * HdDataSizeOfFormat(format), 0);
  _converged = false;
  return !_data.empty();
}

void HdHouCyclesRenderBuffer::ConvertIntToFloat()
{
  const std::lock_guard<std::mutex> lock(_mutex);
  _intAsFloat = true;
  _format = floatFormatOf(_format);  // same element size: the allocation stays valid
}

void *HdHouCyclesRenderBuffer::Map()
{
  _mapCount++;
  return _data.data();
}

void HdHouCyclesRenderBuffer::_Deallocate()
{
  const std::lock_guard<std::mutex> lock(_mutex);
  _width = _height = 0;
  _format = HdFormatInvalid;
  _data.clear();
  _data.shrink_to_fit();
}

namespace {

template<typename T, typename Convert>
void copyTile(float const *src,
              GfVec2i size,
              int srcChannels,
              uint8_t *dstBytes,
              unsigned dstWidth,
              unsigned dstHeight,
              GfVec2i offset,
              int dstChannels,
              Convert convert)
{
  const int channels = std::min(srcChannels, dstChannels);
  T *dst = reinterpret_cast<T *>(dstBytes);
  for (int y = 0; y < size[1] && offset[1] + y < int(dstHeight); y++) {
    for (int x = 0; x < size[0] && offset[0] + x < int(dstWidth); x++) {
      float const *s = src + (size_t(y) * size[0] + x) * srcChannels;
      T *d = dst + (size_t(offset[1] + y) * dstWidth + offset[0] + x) * dstChannels;
      for (int c = 0; c < channels; c++) {
        d[c] = convert(s[c]);
      }
    }
  }
}

}  // namespace

void HdHouCyclesRenderBuffer::WritePixels(
    float const *src, GfVec2i offset, GfVec2i size, int srcChannels, bool isId)
{
  const std::lock_guard<std::mutex> lock(_mutex);
  const int dstChannels = int(HdGetComponentCount(_format));
  uint8_t *dst = _data.data();

  switch (HdGetComponentFormat(_format)) {
    case HdFormatFloat32:
      if (!isId && srcChannels == dstChannels && offset[0] >= 0 && offset[1] >= 0) {
        // floats to floats, the usual case (beauty and most AOVs): whole rows at a time
        const int columns = std::min(size[0], int(_width) - offset[0]);
        for (int y = 0; columns > 0 && y < size[1] && offset[1] + y < int(_height); y++) {
          std::memcpy(dst + (size_t(offset[1] + y) * _width + offset[0]) * dstChannels * sizeof(float),
                      src + size_t(y) * size[0] * srcChannels, size_t(columns) * dstChannels * sizeof(float));
        }
        break;
      }
      copyTile<float>(src, size, srcChannels, dst, _width, _height, offset, dstChannels,
                      [isId](float v) { return isId ? v - 1.0f : v; });
      break;
    case HdFormatFloat16:
      copyTile<GfHalf>(src, size, srcChannels, dst, _width, _height, offset, dstChannels,
                       [](float v) { return GfHalf(v); });
      break;
    case HdFormatUNorm8:
      copyTile<uint8_t>(src, size, srcChannels, dst, _width, _height, offset, dstChannels,
                        [](float v) { return uint8_t(std::clamp(v, 0.0f, 1.0f) * 255.0f + 0.5f); });
      break;
    case HdFormatInt32:
      copyTile<int32_t>(src, size, srcChannels, dst, _width, _height, offset, dstChannels,
                        [isId](float v) {
                          // (a NaN or a value beyond int32 has no defined conversion)
                          const float safe = v == v ? std::clamp(v, -2147483520.0f, 2147483520.0f) : 0.0f;
                          return int32_t(safe) - (isId ? 1 : 0);
                        });
      break;
    default:
      break;
  }
}

PXR_NAMESPACE_CLOSE_SCOPE
