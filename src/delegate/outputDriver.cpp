#include "delegate/outputDriver.h"
#include "delegate/aov.h"
#include "delegate/renderBuffer.h"
#include "delegate/session.h"

#include "session/session.h"

#include <pxr/imaging/hd/tokens.h>

#include "util/murmurhash.h"
#include "util/transform.h"
#include "util/math.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

/// AOVs computed from the position, depth and normal passes and the camera (P_camera, ray direction,
/// facing ratio, ...). Fills `out` with `channels` values per pixel; misses are 0 like Karma's.
/// The camera ray is the one through the pixel's hit: depth of field and lens shapes are not followed.
bool deriveAov(HdHouCyclesSession &session,
               AovSpec const &spec,
               ccl::OutputDriver::Tile const &tile,
               int channels,
               std::vector<float> &out,
               std::vector<float> &position,
               std::vector<float> &depth,
               std::vector<float> &normal)
{
  const size_t count = size_t(tile.size.x) * tile.size.y;
  position.clear();
  depth.clear();
  normal.clear();
  for (AovSpec::Part const &part : spec.parts) {
    const std::string name = spec.passName(part);
    if (part.type == ccl::PASS_POSITION) {
      position.resize(count * 3);
      if (!tile.get_pass_pixels(name, 3, position.data())) {
        return false;
      }
    }
    else if (part.type == ccl::PASS_DEPTH) {
      depth.resize(count);
      if (!tile.get_pass_pixels(name, 1, depth.data())) {
        return false;
      }
    }
    else if (part.type == ccl::PASS_NORMAL || part.type == ccl::PASS_AOV_COLOR) {
      normal.resize(count * 3);
      if (!tile.get_pass_pixels(name, 3, normal.data())) {
        return false;
      }
    }
  }

  const HdHouCyclesSession::CameraFrame frame = session.cameraFrame();
  const ccl::Transform toWorld = frame.matrix, toCamera = ccl::transform_inverse(frame.matrix);
  const ccl::float3 eye = ccl::make_float3(toWorld.x.w, toWorld.y.w, toWorld.z.w);
  const ccl::float3 forward = ccl::normalize(ccl::transform_direction(&toWorld, ccl::make_float3(0.f, 0.f, 1.f)));
  const float toStage = float(1.0 / session.metersPerUnit());

  out.assign(count * channels, 0.0f);
  for (size_t k = 0; k < count; k++) {
    if (depth.empty() || !(depth[k] > 0.f && depth[k] < 1e9f)) {
      continue;  // nothing was hit
    }
    ccl::float3 value = ccl::zero_float3();
    const ccl::float3 hit = position.empty() ? ccl::zero_float3() :
                                               ccl::make_float3(position[k * 3], position[k * 3 + 1], position[k * 3 + 2]);
    const ccl::float3 n = normal.empty() ? ccl::zero_float3() :
                                           ccl::make_float3(normal[k * 3], normal[k * 3 + 1], normal[k * 3 + 2]);
    // Camera ray through the hit: from the eye, or parallel to the axis for an orthographic camera
    const float along = ccl::dot(hit - eye, forward);
    const ccl::float3 direction = frame.orthographic ? forward : ccl::normalize(hit - eye);
    const ccl::float3 origin = frame.orthographic ? hit - forward * along : eye;
    switch (spec.derived) {
      case AovSpec::Derived::PCamera: {
        const ccl::float3 c = ccl::transform_point(&toCamera, hit);
        value = ccl::make_float3(c.x, c.y, -c.z) * toStage;
        break;
      }
      case AovSpec::Derived::NCamera:
      case AovSpec::Derived::NgCamera: {
        const ccl::float3 c = ccl::transform_direction(&toCamera, n);
        value = ccl::make_float3(c.x, c.y, -c.z);
        break;
      }
      case AovSpec::Derived::HitDistance:
        value.x = (frame.orthographic ? along : ccl::len(hit - eye)) * toStage;
        break;
      case AovSpec::Derived::RayOrigin: value = origin * toStage; break;
      case AovSpec::Derived::RayDirection: value = direction; break;
      case AovSpec::Derived::FacingN:
      case AovSpec::Derived::FacingNg: {
        const float length = ccl::len(n);
        value.x = length > 0.f ? std::fabs(ccl::dot(n, direction)) / length : 0.f;
        break;
      }
      default: break;
    }
    const float v[3] = {value.x, value.y, value.z};
    for (int c = 0; c < channels; c++) {
      out[k * channels + c] = c < 3 ? v[c] : 1.0f;
    }
  }
  return true;
}

/// HD_HOU_CYCLES_TILE_TIMING=1 prints, for every tile update, how long the hand-off to the Hydra buffers took (tools/bench_viewport_copy.py)
bool tileTimingOn()
{
  static const bool on = std::getenv("HD_HOU_CYCLES_TILE_TIMING") != nullptr;
  return on;
}

double millisecondsSince(std::chrono::steady_clock::time_point start)
{
  return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
}

}  // namespace

void HdHouCyclesOutputDriver::write_render_tile(Tile const &tile)
{
  _finalTile = true;  // (never held back, see update_render_tile)
  update_render_tile(tile);  // also notes the result
  _finalTile = false;
  // (the pass writes the Cryptomatte sidecars once the render is finished: here the scene cannot be waited for)
  _session->setTileWritten(true);  // see HdHouCyclesSession::isRenderFinished()
  for (std::vector<float> *scratch : {&_pixels, &_part, &_lost, &_converted, &_stretched, &_mask, &_position, &_depth, &_normal}) {
    std::vector<float>().swap(*scratch);  // a finished render keeps no 4K scratch buffers
  }
}

bool HdHouCyclesOutputDriver::update_render_tile(Tile const &tile)
{
  std::vector<float> &pixels = _pixels, &part = _part, &lost = _lost, &converted = _converted, &stretched = _stretched;
  const auto timingStart = std::chrono::steady_clock::now();
  double writeMs = 0.0;
  _session->noteResult();

  // Cycles zeroes the progress counter when it finishes, so remember the highest value seen
  _session->noteSamples(_session->session()->progress.get_current_sample());

  // husk shows nothing of a render in progress (a snapshot, at most): converting and copying every AOV at each of Cycles' display
  // updates was 13 % of a GPU render (docs/architecture.md). There the unfinished tiles are handed over only as often as keeps that
  // under about 4 % of the time; the final tile always is, and a viewport gets every update.
  const double updateStart = std::chrono::duration<double>(timingStart.time_since_epoch()).count();
  if (!_finalTile && runningInHusk() && updateStart - _lastUpdate < 25.0 * _lastUpdateSeconds) {
    return true;
  }
  const std::lock_guard<std::mutex> lock(_session->aovMutex());
  HdRenderPassAovBindingVector const &bindings = _session->aovBindings();
  std::vector<AovSpec> const &specs = _session->aovSpecs();
  for (size_t i = 0; i < bindings.size() && i < specs.size(); i++) {
    HdRenderPassAovBinding const &binding = bindings[i];
    AovSpec const &spec = specs[i];
    auto *buffer = static_cast<HdHouCyclesRenderBuffer *>(binding.renderBuffer);
    if (!buffer || buffer->GetFormat() == HdFormatInvalid || !spec.supported) {
      continue;
    }

    const int channels = int(HdGetComponentCount(buffer->GetFormat()));
    int read = spec.sourceChannels ? spec.sourceChannels : channels;
    const size_t count = size_t(read) * tile.size.x * tile.size.y;
    // Every pass that is read overwrites it whole; only a mask on its own (nothing summed) relies on the zeros
    const bool filled = spec.post != AovSpec::Post::Derived && spec.parts.size() > (spec.post == AovSpec::Post::Masked || spec.post == AovSpec::Post::Holdout ? 1u : 0u);
    if (filled) {
      pixels.resize(count);
    }
    else {
      pixels.assign(count, 0.0f);
    }
    bool ok = true;
    if (spec.post == AovSpec::Post::Derived) {
      ok = deriveAov(*_session, spec, tile, channels, pixels, _position, _depth, _normal);
      read = channels;
    }
    // Parts that are summed: all of them, but for a mask (the last part) and a light group share
    size_t summed = spec.parts.size();
    if (spec.post == AovSpec::Post::Masked || spec.post == AovSpec::Post::Holdout) {
      summed--;
    }
    for (size_t p = 0; p < summed && spec.post != AovSpec::Post::Derived; p++) {
      std::vector<float> &target = p == 0 ? pixels : part;
      target.resize(count);
      if (!tile.get_pass_pixels(spec.passName(spec.parts[p]), read, target.data())) {
        ok = false;
        break;
      }
      if (spec.post == AovSpec::Post::ShadowRatio && p >= spec.shadowParts) {
        lost.resize(count, 0.0f);
        for (size_t k = 0; k < count; k++) {
          lost[k] += part[k];
        }
      }
      else if (p > 0 && spec.post == AovSpec::Post::Difference) {
        for (size_t k = 0; k < count; k++) {
          if (read != 4 || k % 4 != 3) {
            pixels[k] = std::max(pixels[k] - part[k], 0.f);  // what is left of the lights; no alpha to take off
          }
        }
      }
      else if (p > 0) {
        for (size_t k = 0; k < count; k++) {
          pixels[k] += part[k];
        }
      }
    }
    if (ok && spec.post == AovSpec::Post::Holdout && read == 4) {
      // Coverage of the holdout: pixels without one are 0, not the 1 of a pass with no alpha
      part.resize(count);
      ok = tile.get_pass_pixels(spec.passName(spec.parts.back()), 4, part.data());
      for (size_t k = 3; ok && k < count; k += 4) {
        pixels[k] = part[k];
      }
    }
    if (ok && spec.post == AovSpec::Post::Masked) {
      std::vector<float> &mask = _mask;
      mask.resize(size_t(tile.size.x) * tile.size.y);
      if (tile.get_pass_pixels(spec.passName(spec.parts.back()), 1, mask.data())) {
        for (size_t k = 0; k < mask.size(); k++) {
          for (int c = 0; c < read; c++) {
            pixels[k * read + c] *= std::min(std::max(mask[k], 0.f), 1.f);
          }
        }
      }
      else {
        ok = false;
      }
    }
    if (!ok) {
      continue;  // the pass is not in the film yet (e.g. a reset in progress)
    }

    if (spec.cryptoType >= 0 && spec.cryptoLayer >= 0 && read == 4) {
      // Something with no name hashes the empty string (an object without an asset name, what hides a visible light):
      // Karma has no entry for it, id 0 and coverage 0
      const float emptyId = ccl::util_hash_to_float(ccl::util_murmur_hash3("", 0, 0));
      for (size_t k = 0; k + 3 < count; k += 4) {
        for (int slot = 0; slot < 2; slot++) {
          if (pixels[k + 2 * slot] == emptyId) {
            pixels[k + 2 * slot] = 0.f;
            pixels[k + 2 * slot + 1] = 0.f;
          }
        }
      }
    }

    if (spec.post == AovSpec::Post::ShadowRatio) {
      for (size_t k = 0; k < count; k++) {
        const bool alpha = read == 4 && k % 4 == 3;
        const float total = pixels[k] + (k < lost.size() ? lost[k] : 0.0f);
        pixels[k] = alpha ? 1.0f : total > 0.0f && k < lost.size() ? lost[k] / total : 0.0f;
      }
      lost.clear();
    }

    // Like Karma: stage units, depth along the camera axis, 0 where nothing was hit
    const float toStage = float(1.0 / _session->metersPerUnit());
    if (spec.post == AovSpec::Post::Depth) {
      for (float &v : pixels) {
        v = v >= 1e9f ? 0.f : v * toStage;
      }
    }
    else if (spec.post == AovSpec::Post::Position) {
      for (float &v : pixels) {
        v *= toStage;
      }
    }
    else if (spec.post == AovSpec::Post::Uv && channels >= 3) {
      for (size_t k = 2; k < count; k += channels) {
        pixels[k] = 0.0f;
      }
    }
    else if (spec.post == AovSpec::Post::CryptoPreview) {
      // The colour of the two biggest ids of the pixel, each weighted by its coverage, with the id
      // turned into a colour as the Cryptomatte add-ons do: three bytes of the hash
      converted.resize(size_t(channels) * tile.size.x * tile.size.y);
      auto rgb = [](float id, float *out) {
        uint32_t hash;
        std::memcpy(&hash, &id, sizeof(hash));
        for (int c = 0; c < 3; c++) {
          out[c] = float(uint32_t(hash << (8 * c))) / 4294967295.0f;  // Karma's preview
        }
      };
      for (size_t k = 0, n = size_t(tile.size.x) * tile.size.y; k < n; k++) {
        float color[3] = {0, 0, 0};
        for (int slot = 0; slot < 2; slot++) {
          const float id = pixels[k * 4 + 2 * slot], coverage = pixels[k * 4 + 2 * slot + 1];
          if (coverage > 0.f) {
            float c[3];
            rgb(id, c);
            for (int i = 0; i < 3; i++) {
              color[i] += coverage * c[i];
            }
          }
        }
        for (int c = 0; c < channels; c++) {
          converted[k * channels + c] = c < 3 ? color[c] : 1.0f;
        }
      }
      pixels.swap(converted);
      read = channels;
    }
    else if (spec.post == AovSpec::Post::Motion) {
      // Cycles: (x, y) and (z, w) are the position now minus the position at the start and at the end, in pixels. Karma gives
      // (x, y, 0), the move over the whole shutter (measured). Without blur the ends are a frame away: the move to the next frame
      const bool blur = _session->motionBlurOn();
      converted.resize(size_t(channels) * tile.size.x * tile.size.y);
      for (size_t k = 0, n = size_t(tile.size.x) * tile.size.y; k < n; k++) {
        for (int c = 0; c < channels; c++) {
          const float forward = c < 2 ? -pixels[k * 4 + 2 + c] : 0.0f;
          converted[k * channels + c] = c < 2 && blur ? forward - pixels[k * 4 + c] : forward;
        }
      }
      pixels.swap(converted);
      read = channels;
    }
    else if (spec.post == AovSpec::Post::ShadowCatcher) {
      // Karma's `shadow;` AOV is the fraction of the light a shadow catcher loses (0 unshadowed),
      // as grey. Cycles' pass is the lit over the unshadowed image, coloured by the bounce light
      converted.resize(size_t(channels) * tile.size.x * tile.size.y);
      for (size_t k = 0, n = size_t(tile.size.x) * tile.size.y; k < n; k++) {
        const float ratio = (pixels[k * 4] + pixels[k * 4 + 1] + pixels[k * 4 + 2]) / 3.0f;
        const float shadow = std::min(std::max(1.0f - ratio, 0.0f), 1.0f);
        for (int c = 0; c < channels; c++) {
          converted[k * channels + c] = c < 3 ? shadow : 1.0f;
        }
      }
      pixels.swap(converted);
      read = channels;
    }
    else if (spec.post == AovSpec::Post::CpuTime) {
      // Cycles gives each pixel's share of the samples taken (1 for the busiest): total CPU seconds
      // (wall time x threads) divided over the samples of the image
      double total = 0.0, render = 0.0;
      _session->session()->progress.get_time(total, render);
      const int threads = _session->session()->params.threads;  // 0: every core
      const double cpuSeconds = render * (threads > 0 ? unsigned(threads) : std::max(1u, std::thread::hardware_concurrency()));
      double samples = 0.0;
      const double maxSamples = std::max(_session->session()->params.samples, 1);
      for (float v : pixels) {
        samples += double(v) * maxSamples;
      }
      for (float &v : pixels) {
        v = samples > 0.0 ? float(cpuSeconds * double(v) * maxSamples / samples) : 0.f;
      }
    }
    else if (spec.post == AovSpec::Post::SampleCount) {
      // Cycles divides by the samples of the tile: the busiest pixel reached the maximum
      const float samples = float(std::max(_session->session()->params.samples, 1));
      for (float &v : pixels) {
        v *= samples;
      }
    }

    // A render with fewer pixels while the camera moves: every pixel covers a block of the buffer
    const int width = int(buffer->GetWidth()), height = int(buffer->GetHeight());
    const bool stretch = _session->navigated() && tile.offset.x == 0 && tile.offset.y == 0 &&
                         tile.size.x < width && tile.size.y < height && tile.size.x > 0 && tile.size.y > 0;
    if (stretch) {
      stretched.resize(size_t(read) * width * height);
      _columns.resize(size_t(width));
      for (int x = 0; x < width; x++) {
        _columns[size_t(x)] = std::min(x * tile.size.x / width, tile.size.x - 1) * read;
      }
      for (int y = 0; y < height; y++) {
        const int sy = std::min(y * tile.size.y / height, tile.size.y - 1);
        float const *const source = pixels.data() + size_t(sy) * tile.size.x * read;
        float *target = stretched.data() + size_t(y) * width * read;
        for (int x = 0; x < width; x++, target += read) {
          std::copy_n(source + _columns[size_t(x)], read, target);
        }
      }
    }
    const auto writeStart = std::chrono::steady_clock::now();
    buffer->Map();
    buffer->WritePixels(stretch ? stretched.data() : pixels.data(),
                        stretch ? GfVec2i(0, 0) : GfVec2i(tile.offset.x, tile.offset.y),
                        stretch ? GfVec2i(width, height) : GfVec2i(tile.size.x, tile.size.y),
                        read,
                        spec.post == AovSpec::Post::Id);
    buffer->Unmap();
    writeMs += millisecondsSince(writeStart);
  }

  _lastUpdateSeconds = millisecondsSince(timingStart) * 1e-3;
  _lastUpdate = updateStart + _lastUpdateSeconds;
  if (tileTimingOn()) {
    const double totalMs = millisecondsSince(timingStart);
    std::fprintf(stderr, "[tile-timing] %dx%d aovs=%zu total_ms=%.3f write_ms=%.3f read_ms=%.3f samples=%d t_ms=%.1f\n",
                 tile.size.x, tile.size.y, bindings.size(), totalMs, writeMs, totalMs - writeMs,
                 _session->session()->progress.get_current_sample(),
                 std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count());
  }
  return true;
}

PXR_NAMESPACE_CLOSE_SCOPE
