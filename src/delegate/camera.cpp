#include "delegate/camera.h"
#include "delegate/session.h"
#include "delegate/util.h"

#include "scene/camera.h"

#include <pxr/base/gf/camera.h>
#include <pxr/base/gf/frustum.h>
#include <pxr/base/gf/math.h>
#include <pxr/imaging/cameraUtil/conformWindow.h>
#include <pxr/imaging/hd/cameraSchema.h>
#include <pxr/imaging/hd/material.h>
#include <pxr/imaging/hd/sceneIndex.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/usd/sdf/assetPath.h>

#include <OpenImageIO/imagebuf.h>
#include <OpenImageIO/imagebufalgo.h>

#include <algorithm>
#include <array>
#include <functional>
#include <cmath>

#include <filesystem>
#include <map>
#include <mutex>
#include <string>
#include <system_error>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

std::string token(VtValue const &value)
{
  return value.IsHolding<TfToken>() ? value.UncheckedGet<TfToken>().GetString() : value.GetWithDefault<std::string>("");
}

std::string assetPath(VtValue const &value)
{
  if (value.IsHolding<SdfAssetPath>()) {
    SdfAssetPath const &path = value.UncheckedGet<SdfAssetPath>();
    return path.GetResolvedPath().empty() ? path.GetAssetPath() : path.GetResolvedPath();
  }
  return token(value);
}

/// When `file` was last written (0 if it cannot be told): the lens maps are kept by file and time, so that a camera whose other
/// parameters change (an animated focus, frame after frame) does not read and resize its images again.
long long fileTime(std::string const &file)
{
  std::error_code error;
  const auto time = std::filesystem::last_write_time(file, error);
  return error ? 0 : (long long)time.time_since_epoch().count();
}

std::mutex g_lensMapMutex;

/// Karma's bokeh map (lens.h: importance_remap with "maxres" 32): the luminance of the image at most 32 texels a side
void loadBokehMap(std::string const &file, HdHouCyclesCamera::LensRolling *lens)
{
  struct Kept {
    long long time;
    std::vector<float> values;
    int width, height;
  };
  static std::map<std::string, Kept> kept;
  const long long time = fileTime(file);
  {
    const std::lock_guard<std::mutex> lock(g_lensMapMutex);
    const auto it = kept.find(file);
    if (it != kept.end() && time != 0 && it->second.time == time) {
      lens->bokehMap = it->second.values;
      lens->bokehMapWidth = it->second.width;
      lens->bokehMapHeight = it->second.height;
      return;
    }
  }
  OIIO::ImageBuf image(file);
  if (file.empty() || !image.read(0, 0, true, OIIO::TypeDesc::FLOAT)) {
    TF_WARN("kma_physicallens: cannot read bokeh_map '%s'", file.c_str());
    return;
  }
  const OIIO::ROI roi = image.roi();
  const double scale = std::min(1.0, 32.0 / std::max(roi.width(), roi.height()));
  const int width = std::max(1, int(std::lround(roi.width() * scale))), height = std::max(1, int(std::lround(roi.height() * scale)));
  OIIO::ImageBuf small = scale < 1.0 ? OIIO::ImageBufAlgo::resize(image, "box", 0.f, OIIO::ROI(0, width, 0, height, 0, 1, 0, roi.nchannels())) :
                                       image;
  const int channels = small.nchannels();
  std::vector<float> pixels(size_t(width) * height * channels);
  small.get_pixels(OIIO::ROI(0, width, 0, height, 0, 1, 0, channels), OIIO::TypeDesc::FLOAT, pixels.data());
  lens->bokehMap.resize(size_t(width) * height);
  for (size_t i = 0; i < lens->bokehMap.size(); i++) {
    float const *p = &pixels[i * channels];
    lens->bokehMap[i] = channels >= 3 ? 0.2126f * p[0] + 0.7152f * p[1] + 0.0722f * p[2] : p[0];
  }
  lens->bokehMapWidth = width;
  lens->bokehMapHeight = height;
  const std::lock_guard<std::mutex> lock(g_lensMapMutex);
  kept[file] = {time, lens->bokehMap, width, height};
}

/// What a lens map gives (as the lens code Karma generates for the node reads them): the red channel, the Rec. 709
/// luminance (luminance_rec709, for every luminance map) or the colour
enum class MapChannels { Red, Luminance709, Rgb };

/// One of Karma's lens maps (colormap in the lens shader), at most 512 texels a side: Cycles reads it bilinearly
void loadLensMap(std::string const &file, int kind, MapChannels channels, HdHouCyclesCamera::LensRolling *lens)
{
  struct Kept {
    long long time;
    HdHouCyclesCamera::LensRolling::Map map;
  };
  static std::map<std::string, Kept> kept;
  const std::string key = file + '\n' + std::to_string(kind) + '\n' + std::to_string(int(channels));
  const long long time = fileTime(file);
  {
    const std::lock_guard<std::mutex> lock(g_lensMapMutex);
    const auto it = kept.find(key);
    if (it != kept.end() && time != 0 && it->second.time == time) {
      lens->maps.push_back(it->second.map);
      return;
    }
  }
  OIIO::ImageBuf image(file);
  if (!image.read(0, 0, true, OIIO::TypeDesc::FLOAT)) {
    TF_WARN("kma_physicallens: cannot read the lens map '%s'", file.c_str());
    return;
  }
  const OIIO::ROI roi = image.roi();
  const double scale = std::min(1.0, 512.0 / std::max(roi.width(), roi.height()));
  const int width = std::max(1, int(std::lround(roi.width() * scale))), height = std::max(1, int(std::lround(roi.height() * scale)));
  OIIO::ImageBuf small = scale < 1.0 ? OIIO::ImageBufAlgo::resize(image, "box", 0.f, OIIO::ROI(0, width, 0, height, 0, 1, 0, roi.nchannels())) :
                                       image;
  const int n = small.nchannels();
  std::vector<float> pixels(size_t(width) * height * n);
  small.get_pixels(OIIO::ROI(0, width, 0, height, 0, 1, 0, n), OIIO::TypeDesc::FLOAT, pixels.data());
  HdHouCyclesCamera::LensRolling::Map map;
  map.kind = kind;
  map.width = width;
  map.height = height;
  map.channels = channels == MapChannels::Rgb ? 3 : 1;
  for (size_t i = 0; i < size_t(width) * height; i++) {
    float const *p = &pixels[i * n];
    const GfVec3f rgb = n >= 3 ? GfVec3f(p[0], p[1], p[2]) : GfVec3f(p[0]);
    switch (channels) {
      case MapChannels::Red: map.values.push_back(rgb[0]); break;
      case MapChannels::Luminance709: map.values.push_back(0.21263901f * rgb[0] + 0.71516868f * rgb[1] + 0.07219232f * rgb[2]); break;
      case MapChannels::Rgb: map.values.insert(map.values.end(), {rgb[0], rgb[1], rgb[2]}); break;
    }
  }
  {
    const std::lock_guard<std::mutex> lock(g_lensMapMutex);
    kept[key] = {time, map};
  }
  lens->maps.push_back(std::move(map));
}

/// CIE 1964 10 degree standard observer (x, y, z) from 380 to 780 nm every 5 nm (CVRL, ciexyz64), the colour matching functions
/// that Karma's chromatic aberration uses
constexpr float kCie1964[81][3] = {
    {0.000159952f, 0.000017364f, 0.000704776f}, {0.00066244f, 0.00007156f, 0.0029278f}, {0.0023616f, 0.0002534f, 0.0104822f},
    {0.0072423f, 0.0007685f, 0.032344f}, {0.0191097f, 0.0020044f, 0.0860109f}, {0.0434f, 0.004509f, 0.19712f},
    {0.084736f, 0.008756f, 0.389366f}, {0.140638f, 0.014456f, 0.65676f}, {0.204492f, 0.021391f, 0.972542f},
    {0.264737f, 0.029497f, 1.2825f}, {0.314679f, 0.038676f, 1.55348f}, {0.357719f, 0.049602f, 1.7985f},
    {0.383734f, 0.062077f, 1.96728f}, {0.386726f, 0.074704f, 2.0273f}, {0.370702f, 0.089456f, 1.9948f},
    {0.342957f, 0.106256f, 1.9007f}, {0.302273f, 0.128201f, 1.74537f}, {0.254085f, 0.152761f, 1.5549f},
    {0.195618f, 0.18519f, 1.31756f}, {0.132349f, 0.21994f, 1.0302f}, {0.080507f, 0.253589f, 0.772125f},
    {0.041072f, 0.297665f, 0.57006f}, {0.016172f, 0.339133f, 0.415254f}, {0.005132f, 0.395379f, 0.302356f},
    {0.003816f, 0.460777f, 0.218502f}, {0.015444f, 0.53136f, 0.159249f}, {0.037465f, 0.606741f, 0.112044f},
    {0.071358f, 0.68566f, 0.082248f}, {0.117749f, 0.761757f, 0.060709f}, {0.172953f, 0.82333f, 0.04305f},
    {0.236491f, 0.875211f, 0.030451f}, {0.304213f, 0.92381f, 0.020584f}, {0.376772f, 0.961988f, 0.013676f},
    {0.451584f, 0.9822f, 0.007918f}, {0.529826f, 0.991761f, 0.003988f}, {0.616053f, 0.99911f, 0.001091f},
    {0.705224f, 0.99734f, 0.f}, {0.793832f, 0.98238f, 0.f}, {0.878655f, 0.955552f, 0.f},
    {0.951162f, 0.915175f, 0.f}, {1.01416f, 0.868934f, 0.f}, {1.0743f, 0.825623f, 0.f},
    {1.11852f, 0.777405f, 0.f}, {1.1343f, 0.720353f, 0.f}, {1.12399f, 0.658341f, 0.f},
    {1.0891f, 0.593878f, 0.f}, {1.03048f, 0.527963f, 0.f}, {0.95074f, 0.461834f, 0.f},
    {0.856297f, 0.398057f, 0.f}, {0.75493f, 0.339554f, 0.f}, {0.647467f, 0.283493f, 0.f},
    {0.53511f, 0.228254f, 0.f}, {0.431567f, 0.179828f, 0.f}, {0.34369f, 0.140211f, 0.f},
    {0.268329f, 0.107633f, 0.f}, {0.2043f, 0.081187f, 0.f}, {0.152568f, 0.060281f, 0.f},
    {0.11221f, 0.044096f, 0.f}, {0.0812606f, 0.0318004f, 0.f}, {0.05793f, 0.0226017f, 0.f},
    {0.0408508f, 0.0159051f, 0.f}, {0.028623f, 0.0111303f, 0.f}, {0.0199413f, 0.0077488f, 0.f},
    {0.013842f, 0.0053751f, 0.f}, {0.00957688f, 0.00371774f, 0.f}, {0.0066052f, 0.00256456f, 0.f},
    {0.00455263f, 0.00176847f, 0.f}, {0.0031447f, 0.00122239f, 0.f}, {0.00217496f, 0.00084619f, 0.f},
    {0.0015057f, 0.00058644f, 0.f}, {0.00104476f, 0.00040741f, 0.f}, {0.00072745f, 0.000284041f, 0.f},
    {0.000508258f, 0.00019873f, 0.f}, {0.00035638f, 0.00013955f, 0.f}, {0.000250969f, 0.000098428f, 0.f},
    {0.00017773f, 0.000069819f, 0.f}, {0.00012639f, 0.000049737f, 0.f}, {0.000090151f, 0.0000355405f, 0.f},
    {0.0000645258f, 0.000025486f, 0.f}, {0.000046339f, 0.0000183384f, 0.f}, {0.0000334117f, 0.000013249f, 0.f}};

/// The colour of each of those wavelengths in linear Rec. 709 (clamped at 0, as VEX's cmf_wavelength_to_color), divided by the
/// mean over the spectrum (the kernel interpolates linearly between them), so a ray of a random wavelength weighs white on average
ccl::array<float> spectrumColours()
{
  std::array<GfVec3f, 81> rgb;
  GfVec3f mean(0.f);
  for (int i = 0; i < 81; i++) {
    const float x = kCie1964[i][0], y = kCie1964[i][1], z = kCie1964[i][2];
    rgb[i] = GfVec3f(std::max(0.f, 3.2406f * x - 1.5372f * y - 0.4986f * z), std::max(0.f, -0.9689f * x + 1.8758f * y + 0.0415f * z),
                     std::max(0.f, 0.0557f * x - 0.2040f * y + 1.0570f * z));
    mean += rgb[i] * ((i == 0 || i == 80) ? 0.5f : 1.f) / 80.f;
  }
  ccl::array<float> out;
  for (GfVec3f const &c : rgb) {
    for (int j = 0; j < 3; j++) {
      out.push_back_slow(mean[j] > 0.f ? c[j] / mean[j] : 0.f);
    }
  }
  return out;
}

}  // namespace

void HdHouCyclesCamera::Sync(HdSceneDelegate *delegate,
                             HdRenderParam *renderParam,
                             HdDirtyBits *dirtyBits)
{
  const bool transformDirty = *dirtyBits & DirtyTransform;
  const bool paramsDirty = *dirtyBits & DirtyParams;
  _delegate = delegate;
  HdCamera::Sync(delegate, renderParam, dirtyBits);
  if (paramsDirty) {
    // Karma's panoramic lenses are the `lens_projection` of a kma_physicallens material bound to
    // the camera (karma:camera:use_lensshader on)
    _lensProjection.clear();
    _lensRolling = LensRolling();
    const VtValue use = delegate->GetCameraParamValue(GetId(), TfToken("karma:camera:use_lensshader"));
    if (use.GetWithDefault<bool>(false)) {
      const VtValue resource = delegate->GetMaterialResource(delegate->GetMaterialId(GetId()));
      if (resource.IsHolding<HdMaterialNetworkMap>()) {
        for (auto const &entry : resource.UncheckedGet<HdMaterialNetworkMap>().map) {
          for (HdMaterialNode const &node : entry.second.nodes) {
            const auto param = node.parameters.find(TfToken("lens_projection"));
            if (node.identifier == TfToken("kma_physicallens") && param != node.parameters.end()) {
              _lensProjection = param->second.GetWithDefault<std::string>("");
            }
            if (node.identifier == TfToken("kma_physicallens")) {
              auto read = [&node](char const *name) {
                const auto it = node.parameters.find(TfToken(name));
                return it == node.parameters.end() ? VtValue() : it->second;
              };
              const VtValue mode = read("rollingshutter");
              _lensRolling.mode = mode.IsHolding<TfToken>() ? mode.UncheckedGet<TfToken>().GetString() : mode.GetWithDefault<std::string>("");
              _lensRolling.rotation = read("rolling_rotation").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.scale = read("tscale").Cast<double>().GetWithDefault<double>(1.0);
              _lensRolling.positions = read("toffset_ramp_the_key_positions").GetWithDefault<VtFloatArray>();
              _lensRolling.values = read("toffset_ramp_the_key_values").GetWithDefault<VtFloatArray>();
              _lensRolling.shutterCurve = read("scurve_enabled").Cast<int>().GetWithDefault<int>(0) != 0;
              _lensRolling.curvePositions = read("shutter_curve_the_key_positions").GetWithDefault<VtFloatArray>();
              _lensRolling.curveValues = read("shutter_curve_the_key_values").GetWithDefault<VtFloatArray>();
              const std::string bokeh = token(read("bokeh_shape"));
              _lensRolling.numSides = bokeh == "poly" ? std::max(3, read("numsides").Cast<int>().GetWithDefault<int>(6)) : 0;
              _lensRolling.bokehRotation = read("bokeh_rot").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.anisotropy = std::clamp(read("anisotropy").Cast<double>().GetWithDefault<double>(0.0), -0.99, 0.99);
              if (bokeh == "map") {
                loadBokehMap(assetPath(read("bokeh_map")), &_lensRolling);
              }
              _lensRolling.tiltX = read("tiltx").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.tiltY = read("tilty").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.shiftX = read("shiftx").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.shiftY = read("shifty").Cast<double>().GetWithDefault<double>(0.0);
              const std::string curvature = token(read("curv_type"));
              _lensRolling.curvatureType = curvature == "quadratic" ? 1 : curvature == "cubic" ? 2 : 0;
              _lensRolling.curvature = read("curvature").Cast<double>().GetWithDefault<double>(0.0);
              if (read("opencv_enabled").Cast<int>().GetWithDefault<int>(0)) {
                for (char const *k : {"opencv_k1", "opencv_k2", "opencv_k3", "opencv_k4", "opencv_k5", "opencv_k6", "opencv_p1", "opencv_p2"}) {
                  _lensRolling.distortion.push_back(read(k).Cast<float>().GetWithDefault<float>(0.f));
                }
              }
              // Tint and exposure, vignetting, chromatic aberration (core patch 0033)
              auto colour = [&](char const *name) {
                const VtValue v = read(name);
                return v.IsHolding<GfVec3f>() ? v.UncheckedGet<GfVec3f>() : v.IsHolding<GfVec3d>() ? GfVec3f(v.UncheckedGet<GfVec3d>()) : GfVec3f(1.f);
              };
              const double exposure = read("lens_exposure").Cast<double>().GetWithDefault<double>(0.0) +
                                      read("exposure").Cast<double>().GetWithDefault<double>(0.0);
              const GfVec3f a = colour("lens_addtint"), b = colour("addtint");
              _lensRolling.tint = GfCompMult(a, b) * float(read("intensity").Cast<double>().GetWithDefault<double>(1.0) * std::exp2(exposure));
              _lensRolling.vignetting = read("vignetting").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.aberration = read("aberration").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.aberrationPositions = read("aramp_the_key_positions").GetWithDefault<VtFloatArray>(VtFloatArray{0.f, 1.f});
              _lensRolling.aberrationValues = read("aramp_the_key_values").GetWithDefault<VtFloatArray>(VtFloatArray{0.f, 1.f});
              // The lens maps, read where the lens shader reads them (a few only behind their "show" toggle)
              auto map = [&](char const *name, int kind, MapChannels channels, char const *toggle = nullptr) {
                const std::string file = assetPath(read(name));
                if (!file.empty() && (!toggle || read(toggle).Cast<int>().GetWithDefault<int>(0))) {
                  loadLensMap(file, kind, channels, &_lensRolling);
                }
              };
              map("tint_map", ccl::LENS_MAP_TINT, MapChannels::Rgb, "showtintmap");
              map("focus_map", ccl::LENS_MAP_FOCUS, MapChannels::Red);
              map("fstop_map", ccl::LENS_MAP_APERTURE, MapChannels::Red);
              if (curvature == "map") {
                map("curv_map", ccl::LENS_MAP_CURVATURE, MapChannels::Luminance709);
              }
              map("anisotropy_map", ccl::LENS_MAP_ANISOTROPY, MapChannels::Luminance709, "showanisotropy");
              map("toffset_map", ccl::LENS_MAP_TIME_OFFSET, MapChannels::Luminance709);
              map("tscale_map", ccl::LENS_MAP_TIME_SCALE, MapChannels::Luminance709, "showtscalemap");
              _lensRolling.focusNear = read("focus_near").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.focusFar = read("focus_far").Cast<double>().GetWithDefault<double>(20.0);
              _lensRolling.fstopNear = read("fstop_near").Cast<double>().GetWithDefault<double>(0.0);
              _lensRolling.fstopFar = read("fstop_far").Cast<double>().GetWithDefault<double>(10.0);
            }
          }
        }
      }
    }
  }
  if (transformDirty) {
    resync(static_cast<HdHouCyclesSession *>(renderParam));
  }
}

void HdHouCyclesCamera::resync(HdHouCyclesSession const *session)
{
  if (_delegate) {
    _samples = sampleTransform(_delegate, GetId(), session);
    // Zoom blur: the focal length and vertical aperture at the shutter's ends (the stage's values interpolated there)
    _zoom = GfVec2f(1.f);
    float open, close;
    const HdSceneIndexBaseRefPtr index = _delegate->GetRenderIndex().GetTerminalSceneIndex();
    if (index && session->motionBlurOn() && session->shutterInterval(&open, &close)) {
      const HdCameraSchema schema = HdCameraSchema::GetFromParent(index->GetPrim(GetId()).dataSource);
      const HdFloatDataSourceHandle focal = schema.GetFocalLength();
      const HdFloatDataSourceHandle aperture = schema.GetVerticalAperture();
      auto tangent = [&](float t) {  // proportional to tan(fov / 2)
        const float f = focal ? focal->GetTypedValue(t) : 1.f, a = aperture ? aperture->GetTypedValue(t) : 1.f;
        return f > 0.f ? a / f : 0.f;
      };
      const float frame = tangent(0.f);
      if (frame > 0.f && tangent(open) > 0.f && tangent(close) > 0.f) {
        _zoom = GfVec2f(tangent(open) / frame, tangent(close) / frame);
      }
    }
  }
}

namespace {

template<class T> T lensSetting(HdHouCyclesSession::CameraSettings const &settings,
                                char const *name,
                                T fallback)
{
  const auto it = settings.lens.find(TfToken(std::string("cycles:camera:") + name));
  return it == settings.lens.end() ? fallback : VtValue::Cast<T>(it->second).GetWithDefault(fallback);
}

/// A ramp of Karma's lens as a table of 256 values, its keys read as linear whatever their basis
ccl::array<float> rampTable(VtFloatArray const &positions, VtFloatArray const &values)
{
  ccl::array<float> table;
  if (positions.size() != values.size() || positions.empty()) {
    return table;
  }
  constexpr int kSize = 256;
  table.resize(kSize);
  for (int i = 0; i < kSize; i++) {
    const float x = float(i) / float(kSize - 1);
    size_t next = 0;
    while (next < positions.size() && positions[next] < x) {
      next++;
    }
    if (next == 0 || next == positions.size()) {
      table[i] = values[next == 0 ? 0 : next - 1];
    }
    else {
      const float span = positions[next] - positions[next - 1];
      const float t = span > 0.f ? (x - positions[next - 1]) / span : 1.f;
      table[i] = values[next - 1] * (1.f - t) + values[next] * t;
    }
  }
  return table;
}

/// Cycles' shutter curve: how much light the shutter lets in across the open interval, 256 values from
/// open to close. A preset by name, or the authored `cycles:camera:shutter_curve_values` array.
ccl::array<float> shutterCurve(HdHouCyclesSession::CameraSettings const &settings)
{
  ccl::array<float> curve;
  const auto values = settings.lens.find(TfToken("cycles:camera:shutter_curve_values"));
  if (values != settings.lens.end() && values->second.IsHolding<VtFloatArray>() &&
      values->second.UncheckedGet<VtFloatArray>().size() >= 2)
  {
    for (float v : values->second.UncheckedGet<VtFloatArray>()) {
      curve.push_back_slow(std::max(v, 0.f));
    }
    return curve;
  }
  const std::string preset = lensSetting<std::string>(settings, "shutter_curve", "box");
  constexpr int kSize = 256;
  for (int i = 0; i < kSize; i++) {
    const float x = (float(i) + 0.5f) / float(kSize);
    float w = 1.f;
    if (preset == "triangle") {
      w = 1.f - std::abs(2.f * x - 1.f);
    }
    else if (preset == "smooth") {
      w = 0.5f - 0.5f * std::cos(2.f * float(M_PI) * x);
    }
    else if (preset == "fade_in") {
      w = x;
    }
    else if (preset == "fade_out") {
      w = 1.f - x;
    }
    curve.push_back_slow(w);
  }
  return curve;
}

ccl::PanoramaType panoramaType(std::string const &name, bool *valid)
{
  static const std::pair<const char *, ccl::PanoramaType> types[] = {
      {"equirectangular", ccl::PANORAMA_EQUIRECTANGULAR},
      {"fisheye_equidistant", ccl::PANORAMA_FISHEYE_EQUIDISTANT},
      {"fisheye_equisolid", ccl::PANORAMA_FISHEYE_EQUISOLID},
      {"mirrorball", ccl::PANORAMA_MIRRORBALL},
      {"cylindrical", ccl::PANORAMA_CENTRAL_CYLINDRICAL},
  };
  for (auto const &type : types) {
    if (name == type.first) {
      *valid = true;
      return type.second;
    }
  }
  *valid = false;
  return ccl::PANORAMA_EQUIRECTANGULAR;
}

/// Karma lens projections that Cycles' radial fisheye polynomial can imitate: angle from the axis
/// as a function of the radius on the sensor (both in the same unit), with `f` the focal length.
double lensAngle(std::string const &projection, double r, double f)
{
  if (projection == "polar_stereographic") {
    return 2.0 * std::atan(r / (2.0 * f));
  }
  return r / f;  // polar_equidistant
}

/// Least-squares fit of theta(r) = c1 r + c2 r^2 + c3 r^3 + c4 r^4 over [0, rMax]; returns Cycles'
/// coefficients, which are the negated ones.
std::array<float, 4> fitLensPolynomial(std::string const &projection, double f, double rMax)
{
  constexpr int n = 4, samples = 64;
  double a[n][n + 1] = {};
  for (int i = 0; i < samples; i++) {
    const double r = rMax * (i + 1) / samples, theta = lensAngle(projection, r, f);
    double power[n], p = 1.0;
    for (int j = 0; j < n; j++) {
      p *= r / rMax;  // normalised radius keeps the system well conditioned
      power[j] = p;
    }
    for (int j = 0; j < n; j++) {
      for (int k = 0; k < n; k++) {
        a[j][k] += power[j] * power[k];
      }
      a[j][n] += power[j] * theta;
    }
  }
  for (int j = 0; j < n; j++) {  // Gaussian elimination
    for (int k = j + 1; k < n; k++) {
      const double m = a[k][j] / a[j][j];
      for (int l = j; l <= n; l++) {
        a[k][l] -= m * a[j][l];
      }
    }
  }
  std::array<float, 4> k{};
  double c[n];
  for (int j = n - 1; j >= 0; j--) {
    double v = a[j][n];
    for (int l = j + 1; l < n; l++) {
      v -= a[j][l] * c[l];
    }
    c[j] = v / a[j][j];
    k[j] = float(-c[j] / std::pow(rMax, j + 1));
  }
  return k;
}

/// USD cameras look down -Z, Cycles' along +Z; panoramas look along +X in Cycles, rotated as
/// Blender does it so a camera pointing down -Z sees the centre of an equirectangular image.
/// A mirror ball looks along +Y of its own space and its centre pixel sees what is behind the
/// camera, so it needs another rotation.
ccl::Transform cameraTransform(GfMatrix4d const &world,
                               double metersPerUnit,
                               bool panoramic,
                               bool mirrorball)
{
  ccl::Transform t = convertTransform(world);
  t.x.w *= float(metersPerUnit);
  t.y.w *= float(metersPerUnit);
  t.z.w *= float(metersPerUnit);
  if (mirrorball) {
    return t * ccl::make_transform(1.f, 0.f, 0.f, 0.f, 0.f, 0.f, 1.f, 0.f, 0.f, -1.f, 0.f, 0.f);
  }
  if (panoramic) {
    return t * ccl::make_transform(0.f, -1.f, 0.f, 0.f, 0.f, 0.f, 1.f, 0.f, -1.f, 0.f, 0.f, 0.f);
  }
  t.x.z = -t.x.z;
  t.y.z = -t.y.z;
  t.z.z = -t.z.z;
  return t;
}

}  // namespace

void applyCamera(HdHouCyclesSession const &session,
                 HdHouCyclesCamera const *hdCamera,
                 GfMatrix4d const &worldToView,
                 GfMatrix4d const &projection,
                 ccl::Camera *camera)
{
  const double metersPerUnit = session.metersPerUnit();
  HdHouCyclesSession::CameraSettings const &settings = session.cameraSettings();

  GfCamera data;
  data.SetFromViewAndProjectionMatrix(worldToView, projection);

  const bool ortho = data.GetProjection() == GfCamera::Orthographic;

  bool panoramic = false;
  std::string lens = lensSetting<std::string>(settings, "panorama_type", "");
  std::string karmaLens;  // Karma lens material projection, used when no cycles:camera one is set
  if (lens.empty() && hdCamera) {
    karmaLens = hdCamera->lensProjection();
  }
  const double width = std::max(camera->get_full_width(), 1), height = std::max(camera->get_full_height(), 1);
  // Cycles' fisheye lenses work on the unit disk of the whole image; Karma's keep a circle on the
  // sensor, so non-square images need sensor dimensions with the image's aspect
  const double sensorWidth = data.GetHorizontalAperture() * GfCamera::APERTURE_UNIT * metersPerUnit;
  const double focal = data.GetFocalLength() * GfCamera::APERTURE_UNIT * metersPerUnit;
  bool fullImageLens = false;
  static const char *const karmaPanoramas[] = {"polar", "cylindrical", "polar_equisolid",
                                               "polar_equidistant", "polar_stereographic", "polar_orthographic"};
  const bool karmaPanorama = std::find(std::begin(karmaPanoramas), std::end(karmaPanoramas), karmaLens) !=
                             std::end(karmaPanoramas);
  if (!ortho && !karmaLens.empty() && !karmaPanorama && karmaLens != "perspective" &&
      karmaLens != "polar_rectilinear")
  {
    TF_WARN("Unsupported Karma lens projection '%s'", karmaLens.c_str());
  }
  bool valid = true;
  if (!lens.empty()) {
    panoramaType(lens, &valid);
    if (!valid) {
      TF_WARN("Unknown cycles:camera:panorama_type '%s'", lens.c_str());
    }
  }
  if (!ortho && ((!lens.empty() && valid) || karmaPanorama)) {
    panoramic = true;
    // Every socket is set exactly once: a value that flips within a call would mark the camera
    // modified (and reset the render) on every pass
    ccl::PanoramaType type = ccl::PANORAMA_EQUIRECTANGULAR;
    double fov = GfDegreesToRadians(lensSetting<double>(settings, "fisheye_fov", 180.0));
    double fisheyeLens = lensSetting<double>(settings, "fisheye_lens", 10.5);
    double latMin = GfDegreesToRadians(lensSetting<double>(settings, "latitude_min", -90.0));
    double latMax = GfDegreesToRadians(lensSetting<double>(settings, "latitude_max", 90.0));
    double lonMin = GfDegreesToRadians(lensSetting<double>(settings, "longitude_min", -180.0));
    double lonMax = GfDegreesToRadians(lensSetting<double>(settings, "longitude_max", 180.0));
    double cylinderUMin = -M_PI, cylinderUMax = M_PI, cylinderVMin = -1.0, cylinderVMax = 1.0;
    std::array<float, 4> k{};
    if (!lens.empty()) {
      type = panoramaType(lens, &valid);
    }
    else if (karmaLens == "polar") {
      // Latitude-longitude over the whole frame with the camera's direction at the left edge
      type = ccl::PANORAMA_EQUIRECTANGULAR;
      lonMin = 0.0;
      lonMax = 2.0 * M_PI;
      latMin = -M_PI_2;
      latMax = M_PI_2;
    }
    else if (karmaLens == "cylindrical") {
      // Karma 22 (measured): longitude grows to the right with the camera's direction a quarter of the
      // width in, and y = 5 * width * tan(latitude) pixels, whatever the focal length and apertures.
      // (Karma 21 mirrored it and spanned tan(latitude) = -1..1 over the height.)
      type = ccl::PANORAMA_CENTRAL_CYLINDRICAL;
      cylinderUMin = -M_PI_2;
      cylinderUMax = 3.0 * M_PI_2;
      cylinderVMax = height / (10.0 * width);
      cylinderVMin = -cylinderVMax;
    }
    else if (karmaLens == "polar_equisolid") {
      type = ccl::PANORAMA_FISHEYE_EQUISOLID;
      fisheyeLens = focal;
      fov = 2.0 * M_PI;
      fullImageLens = true;
    }
    else if (karmaLens == "polar_orthographic") {  // r = f sin(theta), up to 90 degrees (core patch 0025)
      type = ccl::PANORAMA_FISHEYE_ORTHOGRAPHIC;
      fisheyeLens = focal;
      fov = M_PI;
      fullImageLens = true;
    }
    else {  // polar_equidistant, polar_stereographic
      const double rMax = 0.5 * sensorWidth * std::sqrt(1.0 + (height / width) * (height / width));
      k = fitLensPolynomial(karmaLens, focal, rMax);
      type = ccl::PANORAMA_FISHEYE_LENS_POLYNOMIAL;
      fov = 2.0 * M_PI;
      fullImageLens = true;
    }
    camera->set_camera_type(ccl::CAMERA_PANORAMA);
    camera->set_panorama_type(type);
    camera->set_fisheye_fov(float(fov));
    camera->set_fisheye_lens(float(fisheyeLens));
    camera->set_latitude_min(float(latMin));
    camera->set_latitude_max(float(latMax));
    camera->set_longitude_min(float(lonMin));
    camera->set_longitude_max(float(lonMax));
    camera->set_central_cylindrical_range_u_min(float(cylinderUMin));
    camera->set_central_cylindrical_range_u_max(float(cylinderUMax));
    camera->set_central_cylindrical_range_v_min(float(cylinderVMin));
    camera->set_central_cylindrical_range_v_max(float(cylinderVMax));
    camera->set_fisheye_polynomial_k0(0.f);
    camera->set_fisheye_polynomial_k1(k[0]);
    camera->set_fisheye_polynomial_k2(k[1]);
    camera->set_fisheye_polynomial_k3(k[2]);
    camera->set_fisheye_polynomial_k4(k[3]);
  }
  if (!panoramic) {
    camera->set_camera_type(ortho ? ccl::CAMERA_ORTHOGRAPHIC : ccl::CAMERA_PERSPECTIVE);
  }

  GfRange2d viewplane = data.GetFrustum().GetWindow();
  double fov = GfDegreesToRadians(data.GetFieldOfView(GfCamera::FOVVertical));
  if (hdCamera && hdCamera->GetVerticalAperture() > 0.f && hdCamera->GetHorizontalAperture() > 0.f &&
      settings.conformPolicy != TfToken("expandAperture"))
  {
    // The projection husk hands over is conformed with the default policy (expand). Take the camera's own
    // window back (the side expand left alone fixes its size) and conform it with the requested policy.
    const double cameraAspect = double(hdCamera->GetHorizontalAperture()) / hdCamera->GetVerticalAperture();
    const double imageAspect = double(std::max(camera->get_full_width(), 1)) / std::max(camera->get_full_height(), 1);
    const GfVec2d size = viewplane.GetSize();
    const GfVec2d own = cameraAspect > imageAspect ? GfVec2d(size[0], size[0] / cameraAspect) :
                                                     GfVec2d(size[1] * cameraAspect, size[1]);
    const GfVec2d mid = viewplane.GetMidpoint();
    static const std::pair<const char *, CameraUtilConformWindowPolicy> policies[] = {
        {"adjustApertureWidth", CameraUtilMatchVertically},
        {"adjustApertureHeight", CameraUtilMatchHorizontally},
        {"expandAperture", CameraUtilFit},
        {"cropAperture", CameraUtilCrop},
        {"adjustPixelAspectRatio", CameraUtilDontConform}};
    for (auto const &policy : policies) {
      if (settings.conformPolicy == TfToken(policy.first)) {
        const GfRange2d conformed = CameraUtilConformedWindow(
            GfRange2d(mid - own * 0.5, mid + own * 0.5), policy.second, imageAspect);
        if (!ortho) {
          fov = 2.0 * std::atan(std::tan(fov / 2.0) * conformed.GetSize()[1] / size[1]);
        }
        viewplane = conformed;
      }
    }
  }
  // kma_physicallens' shift (lens.h): in scene units on the film of a perspective lens, so shift / focal length on the window (the
  // camera's own focal length: the one of `data` is rebuilt from the matrices); the polar lenses add it to the frame's coordinates
  // (-1 to 1, applied with the panorama below). An orthographic camera through the lens renders black in Karma 22 (its orthowidth
  // stays 0), so it is not shifted
  const HdHouCyclesCamera::LensRolling physicalLens = hdCamera ? hdCamera->lensRolling() : HdHouCyclesCamera::LensRolling();
  const GfVec2d shift(physicalLens.shiftX, physicalLens.shiftY);
  if (!panoramic && !ortho && hdCamera && hdCamera->GetFocalLength() > 0.f) {
    const GfVec2d offset = shift / double(hdCamera->GetFocalLength());
    viewplane = GfRange2d(viewplane.GetMin() + offset, viewplane.GetMax() + offset);
  }
  if (!ortho) {
    viewplane *= 2.0 / viewplane.GetSize()[1];  // Cycles expects a window of height 2
    camera->set_fov(float(fov));
    // The motion vector pass compares with the field of view a frame before and after; left at the
    // default they differ and Cycles reads the (empty) motion steps of a camera that does not move
    // Zoom blur: Cycles moves the projected point linearly from the field of view at the shutter's open to the frame's
    // and on to the close's. Each value is set once: setting it twice would leave the camera modified at every sync.
    const GfVec2f zoom = hdCamera && session.motionBlurOn() ? hdCamera->zoom() : GfVec2f(1.f);
    const bool zooming = zoom != GfVec2f(1.f);
    camera->set_fov_pre(zooming ? float(2.0 * std::atan(std::tan(fov / 2.0) * zoom[0])) : float(fov));
    camera->set_fov_post(zooming ? float(2.0 * std::atan(std::tan(fov / 2.0) * zoom[1])) : float(fov));
    camera->set_use_perspective_motion(zooming);
  }
  else {
    viewplane *= metersPerUnit;  // the orthographic window is a size in world units
  }
  if (panoramic) {
    viewplane = GfRange2d(shift * 0.5, GfVec2d(1.0) + shift * 0.5);  // lens coordinates are the image's 0..1
  }

  camera->set_sensorwidth(float(data.GetHorizontalAperture() * GfCamera::APERTURE_UNIT * metersPerUnit));
  camera->set_sensorheight(float(fullImageLens ? sensorWidth * height / width :
                                                 data.GetVerticalAperture() * GfCamera::APERTURE_UNIT * metersPerUnit));
  camera->set_nearclip(float(data.GetClippingRange().GetMin() * metersPerUnit));
  camera->set_farclip(float(data.GetClippingRange().GetMax() * metersPerUnit));

  camera->set_viewplane_left(float(viewplane.GetMin()[0]));
  camera->set_viewplane_right(float(viewplane.GetMax()[0]));
  camera->set_viewplane_bottom(float(viewplane.GetMin()[1]));
  camera->set_viewplane_top(float(viewplane.GetMax()[1]));

  // Depth of field. Hydra's HdCamera already has the focal length and focus distance in stage
  // units (USD's tenths of a unit are converted), and the f-stop is the ratio between the focal
  // length and the lens diameter; fStop 0 means a pinhole
  float aperture = 0.f, focus = 0.f;
  const float fStop = hdCamera ? hdCamera->GetFStop() : 0.f;
  if (settings.depthOfField && fStop > 0.f && !ortho && hdCamera->GetFocusDistance() > 0.f) {
    const double focalLength = hdCamera->GetFocalLength() * metersPerUnit;
    aperture = float(focalLength / (2.0 * fStop));
  }
  if (settings.depthOfField && !ortho && hdCamera && hdCamera->GetFocusDistance() > 0.f) {
    focus = float(hdCamera->GetFocusDistance() * metersPerUnit);  // also for a lens whose fstop_map opens it (fStop 0)
  }
  // Karma's physical lens (lens.h: karma_lens_polybokeh and karma_lens_bokehdistort): a regular polygon with a vertex on the
  // aperture circle, its flat side up, or the image of bokeh_map; its y (anisotropy > 0) or x (< 0) is squeezed and then it is
  // turned by bokeh_rot. Cycles' polygon has a flat side at +x and its anamorphic ratio squeezes x only, so the squeeze is made
  // with the ratio and a smaller aperture, and core patch 0025 turns the aperture after it. The Cycles settings win
  HdHouCyclesCamera::LensRolling const &bokeh = physicalLens;
  const bool anisotropyMap = std::any_of(bokeh.maps.begin(), bokeh.maps.end(),
                                         [](auto const &m) { return m.kind == ccl::LENS_MAP_ANISOTROPY; });
  double apertureScale = 1.0, ratio = 1.0;
  if (anisotropyMap) {
    // the kernel squeezes each ray's aperture by the map's anisotropy (core patch 0033)
  }
  else if (bokeh.anisotropy > 0.0) {
    apertureScale = 1.0 - bokeh.anisotropy;
    ratio = 1.0 - bokeh.anisotropy;
  }
  else if (bokeh.anisotropy < 0.0) {
    ratio = 1.0 / (1.0 + bokeh.anisotropy);
  }
  camera->set_aperturesize(aperture * float(apertureScale));
  camera->set_focaldistance(focus);
  camera->set_blades(uint(lensSetting<int>(settings, "blades", bokeh.numSides)));
  camera->set_bladesrotation(float(GfDegreesToRadians(
      lensSetting<double>(settings, "blades_rotation", bokeh.numSides > 0 ? 90.0 : 0.0))));
  camera->set_aperture_ratio(float(lensSetting<double>(settings, "aperture_ratio", ratio)));
  camera->set_aperture_rotation(float(GfDegreesToRadians(bokeh.bokehRotation)));
  ccl::array<float> map;
  for (float v : bokeh.bokehMap) {
    map.push_back_slow(v);
  }
  camera->set_bokeh_map(map);
  camera->set_bokeh_map_width(bokeh.bokehMapWidth);
  camera->set_bokeh_map_height(bokeh.bokehMapHeight);
  // Tilt, curvature and OpenCV distortion of kma_physicallens (lens.h; core patch 0025): curvature and tilt on perspective lenses
  camera->set_lens_tilt_x(float(GfDegreesToRadians(physicalLens.tiltX)));
  camera->set_lens_tilt_y(float(GfDegreesToRadians(physicalLens.tiltY)));
  camera->set_lens_curvature_type(panoramic || ortho ? 0 : physicalLens.curvatureType);
  camera->set_lens_curvature(float(physicalLens.curvature));
  ccl::array<float> distortion;
  for (float v : physicalLens.distortion) {
    distortion.push_back_slow(v);
  }
  camera->set_lens_distortion(distortion);
  // kma_physicallens' tint and exposure, vignetting, chromatic aberration and lens maps (lens.h and the shader's VFL; core patch
  // 0033): the weight of each camera ray (light, not alpha), its wavelength and index of refraction, and per point of the frame
  // the focus distance, the aperture of an f-stop, the curvature, the anisotropy and the rolling shutter's offset and scale
  camera->set_lens_tint(ccl::make_float3(physicalLens.tint[0], physicalLens.tint[1], physicalLens.tint[2]));
  camera->set_lens_vignetting(float(std::max(0.0, physicalLens.vignetting)));
  const bool aberration = physicalLens.aberration > 0.0;
  camera->set_lens_aberration(aberration ? float(physicalLens.aberration) : 0.f);
  ccl::array<float> aberrationRamp, spectrum;
  if (aberration) {
    aberrationRamp = rampTable(physicalLens.aberrationPositions, physicalLens.aberrationValues);
    spectrum = spectrumColours();
  }
  camera->set_lens_aberration_ramp(aberrationRamp);
  camera->set_lens_spectrum(spectrum);
  const bool lensDof = settings.depthOfField && !ortho && !panoramic && hdCamera;
  ccl::array<float> lensMaps;
  for (HdHouCyclesCamera::LensRolling::Map const &map : physicalLens.maps) {
    std::function<float(float)> value = [](float v) { return v; };
    auto fit = [](float v, double lo, double hi) { return float(lo + (hi - lo) * std::clamp(v, 0.f, 1.f)); };
    switch (map.kind) {
      case ccl::LENS_MAP_FOCUS:  // fit(red, 0, 1, focus_near, focus_far), scene units
        if (!lensDof) {
          continue;
        }
        value = [&](float v) { return fit(v, physicalLens.focusNear, physicalLens.focusFar) * float(metersPerUnit); };
        break;
      case ccl::LENS_MAP_APERTURE: {  // fit(red, 0, 1, fstop_near, fstop_far): the radius of that f-stop, none at 0
        if (!lensDof) {
          continue;
        }
        const double focal = hdCamera->GetFocalLength() * metersPerUnit * apertureScale;
        value = [&, focal](float v) {
          const float fstop = fit(v, physicalLens.fstopNear, physicalLens.fstopFar);
          return fstop > 0.f ? float(focal / (2.0 * fstop)) : 0.f;
        };
        break;
      }
      case ccl::LENS_MAP_CURVATURE:  // (2 lum - 1) * curvature, perspective lenses
        if (panoramic || ortho) {
          continue;
        }
        value = [&](float v) { return float((2.0 * v - 1.0) * physicalLens.curvature); };
        break;
      case ccl::LENS_MAP_ANISOTROPY:  // fit(lum, 0, 1, -1, 1) * anisotropy
        value = [&](float v) { return std::clamp(fit(v, -1.0, 1.0) * float(physicalLens.anisotropy), -0.99f, 0.99f); };
        break;
      default:
        break;
    }
    lensMaps.push_back_slow(float(map.kind));
    lensMaps.push_back_slow(float(map.width));
    lensMaps.push_back_slow(float(map.height));
    lensMaps.push_back_slow(float(map.channels));
    for (int c = 0; c < map.channels; c++) {
      lensMaps.push_back_slow(value(0.f));  // outside the frame: colormap's black border
    }
    for (float v : map.values) {
      lensMaps.push_back_slow(map.channels == 1 ? value(v) : v);
    }
  }
  camera->set_lens_maps(lensMaps);

  const bool mirrorball = panoramic && lens == "mirrorball";

  // Motion blur: the shutter interval spans the whole range of motion steps
  float open, close;
  ccl::array<ccl::Transform> motion;
  ccl::Transform centre = cameraTransform(data.GetTransform(), metersPerUnit, panoramic, mirrorball);
  if (session.shutterInterval(&open, &close) && hdCamera && hdCamera->transformSamples().moving()) {
    TimeSamples<GfMatrix4d> const &samples = hdCamera->transformSamples();
    std::vector<ccl::Transform> transforms;
    for (GfMatrix4d const &m : samples.values) {
      transforms.push_back(cameraTransform(m, metersPerUnit, panoramic, mirrorball));
    }
    motion = resampleTransforms(samples.times, transforms, open, close,
                                motionStepCount(samples.values.size()));
    centre = motion[motion.size() / 2];
  }
  if (motion.empty() && session.motionPass()) {
    motion = ccl::array<ccl::Transform>();
    motion.resize(3, centre);  // Cycles reads the first and last step of the pass
  }
  camera->set_matrix(centre);
  // The derived AOVs (P_camera, ray directions) read the camera as a perspective one: x right, y up, looking along +z. A panoramic
  // camera has its own axes (cameraTransform), which are undone here
  ccl::Transform frame = centre;
  if (panoramic) {
    const ccl::Transform axes = mirrorball ? ccl::make_transform(1.f, 0.f, 0.f, 0.f, 0.f, 0.f, 1.f, 0.f, 0.f, -1.f, 0.f, 0.f) :
                                             ccl::make_transform(0.f, -1.f, 0.f, 0.f, 0.f, 0.f, 1.f, 0.f, -1.f, 0.f, 0.f, 0.f);
    frame = centre * ccl::transform_inverse(axes) * ccl::make_transform(1.f, 0.f, 0.f, 0.f, 0.f, 1.f, 0.f, 0.f, 0.f, 0.f, -1.f, 0.f);
  }
  session.setCameraFrame(frame, !panoramic && ortho);
  camera->set_motion(motion);
  camera->set_shuttertime(1.0f);
  camera->set_motion_position(ccl::MOTION_POSITION_CENTER);

  // Shutter efficiency over the open interval (the density of the sampled times) and rolling shutter
  // (every row of the image is exposed at its own time across the interval, top first)
  ccl::array<float> curve = shutterCurve(settings);
  // kma_physicallens' shutter curve is the same thing (lens.h: time sampled from its CDF), unless a setting asks for another
  if (hdCamera && hdCamera->lensRolling().shutterCurve && !settings.lens.count(TfToken("cycles:camera:shutter_curve")) &&
      !settings.lens.count(TfToken("cycles:camera:shutter_curve_values")))
  {
    ccl::array<float> lensCurve = rampTable(hdCamera->lensRolling().curvePositions, hdCamera->lensRolling().curveValues);
    if (lensCurve.size() > 0) {
      curve = lensCurve;
    }
  }
  camera->set_shutter_curve(curve);
  // Karma's model (lens.h: Time = clamp(Time * tscale + toffset, 0, 1)) from the settings or from the bound kma_physicallens
  HdHouCyclesCamera::LensRolling rollingLens;
  if (hdCamera) {
    rollingLens = hdCamera->lensRolling();
  }
  const std::string rolling = lensSetting<std::string>(settings, "rolling_shutter", rollingLens.mode.empty() ? "none" : rollingLens.mode);
  float dirX = 0.f, dirY = 0.f;
  bool direction = true;
  if (rolling == "top_first") {
    dirY = -1.f;
  }
  else if (rolling == "bottom_first") {
    dirY = 1.f;
  }
  else if (rolling == "left_first") {
    dirX = 1.f;
  }
  else if (rolling == "right_first") {
    dirX = -1.f;
  }
  else if (rolling == "custom") {
    const double angle = GfDegreesToRadians(lensSetting<double>(settings, "rolling_shutter_rotation", rollingLens.rotation)) + M_PI / 2;
    dirX = float(std::cos(angle));
    dirY = float(std::sin(angle));
  }
  else {
    // No rolling shutter: Karma still scales the time by tscale (or its map), with no offset (core patch 0033: no direction)
    const bool timeMap = std::any_of(rollingLens.maps.begin(), rollingLens.maps.end(),
                                     [](auto const &m) { return m.kind == ccl::LENS_MAP_TIME_SCALE; });
    direction = rolling == "none" && (rollingLens.scale != 1.0 || timeMap);
  }
  if (direction) {
    camera->set_rolling_shutter_type(ccl::Camera::ROLLING_SHUTTER_DIRECTION);
    camera->set_rolling_shutter_dir_x(dirX);
    camera->set_rolling_shutter_dir_y(dirY);
    camera->set_rolling_shutter_duration(float(lensSetting<double>(settings, "rolling_shutter_scale", rollingLens.scale)));
    ccl::array<float> ramp;
    if (rolling == "custom") {
      ramp = rampTable(rollingLens.positions, rollingLens.values);
    }
    camera->set_rolling_shutter_ramp(ramp);
  }
  else {
    camera->set_rolling_shutter_type(rolling == "top" ? ccl::Camera::ROLLING_SHUTTER_TOP :
                                                        ccl::Camera::ROLLING_SHUTTER_NONE);
    camera->set_rolling_shutter_duration(
        std::clamp(float(lensSetting<double>(settings, "rolling_shutter_duration", 0.1)), 0.f, 1.f));
  }
}

PXR_NAMESPACE_CLOSE_SCOPE
