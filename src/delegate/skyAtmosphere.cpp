#include "delegate/skyAtmosphere.h"
#include "delegate/lightgroup.h"
#include "delegate/primvars.h"
#include "delegate/session.h"

#include "scene/colorspace.h"
#include "util/tbb.h"

#include <pxr/base/gf/matrix4d.h>
#include <pxr/imaging/hd/changeTracker.h>

#include <algorithm>
#include <cmath>

PXR_NAMESPACE_OPEN_SCOPE

namespace {

// The model, checked against Karma 22 on a camera at 100 m looking at the horizon (sun 20 degrees up straight ahead,
// 64 x 64 at 1024 samples, means over rows of the image; M03_sky_atmosphere is the same atmosphere with the sun to the side):
// - single scattering of the distant light along the camera ray, with the Rayleigh and Henyey-Greenstein phase
//   functions and the sun's transmittance to each point, is Karma with `volumelimit` 0 and a black ground (within 5 %)
// - each further scattering event `volumelimit` allows is the radiance of the previous order averaged over all
//   directions (isotropic phase), the first of them with the ground lit by the distant light; that is Karma with
//   `volumelimit` 1 and 4, ground albedo 0 and 0.2, within 5 % (Hillaire 2020 makes the same approximation)
// - a dome light is uniform radiance outside the atmosphere: it scatters as the second order does, and lights the ground

constexpr double kPi = 3.14159265358979323846;

struct RGB {
  float r = 0.f, g = 0.f, b = 0.f;
  RGB() = default;
  RGB(float r, float g, float b) : r(r), g(g), b(b) {}
  explicit RGB(GfVec3f const &v) : r(v[0]), g(v[1]), b(v[2]) {}
  RGB operator+(RGB const &o) const { return {r + o.r, g + o.g, b + o.b}; }
  RGB operator*(RGB const &o) const { return {r * o.r, g * o.g, b * o.b}; }
  RGB operator*(float s) const { return {r * s, g * s, b * s}; }
  RGB &operator+=(RGB const &o)
  {
    r += o.r;
    g += o.g;
    b += o.b;
    return *this;
  }
};

RGB expNeg(RGB const &x)
{
  return {std::exp(-x.r), std::exp(-x.g), std::exp(-x.b)};
}

struct Atmosphere {
  double R0, Rground, Rtop, top;  // sea level (where the air starts), the ground, the top
  RGB rayleigh, mieScatter, mieExtinction, extra, albedo;
  float rayleighDist, mieDist, extraAltitude, extraHalfWidth, g;

  explicit Atmosphere(SkyAtmosphere const &a)
      : R0(std::max(a.seaLevel, 1.0)),
        Rground(std::max(R0 - a.groundOffset, 1.0)),
        rayleigh(a.rayleigh),
        mieScatter(a.mieScatter),
        mieExtinction(a.mieScatter + a.mieAbsorb),
        extra(a.extraAbsorb),
        albedo(a.groundAlbedo),
        rayleighDist(std::max(a.rayleighDist, 1e-6f)),
        mieDist(std::max(a.mieDist, 1e-6f)),
        extraAltitude(a.extraAltitude),
        extraHalfWidth(std::max(0.5f * a.extraWidth, 1e-6f)),
        g(std::clamp(a.miePhase, -0.999f, 0.999f))
  {
    // Where the densities have fallen to nothing: 12 scale heights (6e-6 of sea level), and above the absorbing layer
    top = std::max({12.0 * rayleighDist, 12.0 * mieDist, double(extraAltitude + extraHalfWidth)});
    Rtop = R0 + top;
  }

  void density(double h, float &r, float &m, float &e) const
  {
    if (h < 0.0 && Rground < R0) {  // between a lowered ground and sea level: vacuum
      r = m = e = 0.f;
      return;
    }
    h = std::max(h, 0.0);
    r = float(std::exp(-h / rayleighDist));
    m = float(std::exp(-h / mieDist));
    e = std::max(0.f, 1.f - float(std::abs(h - extraAltitude)) / extraHalfWidth);
  }
  RGB extinction(double h) const
  {
    float r, m, e;
    density(h, r, m, e);
    return rayleigh * r + mieExtinction * m + extra * e;
  }
  RGB scattering(double h) const
  {
    float r, m, e;
    density(h, r, m, e);
    return rayleigh * r + mieScatter * m;
  }
  /// Scattering towards a direction at cosine `nu` from the light's.
  RGB scattering(double h, float nu) const
  {
    float r, m, e;
    density(h, r, m, e);
    const float rayleighPhase = float(3.0 / (16.0 * kPi)) * (1.f + nu * nu);
    const float k = 1.f + g * g - 2.f * g * nu;
    const float miePhase = float((1.0 - g * g) / (4.0 * kPi)) / (k * std::sqrt(k));
    return rayleigh * (r * rayleighPhase) + mieScatter * (m * miePhase);
  }
  /// Length of the ray from radius r with cosine `mu` to the zenith, to the top of the atmosphere or to the ground.
  double length(double r, double mu, bool &ground) const
  {
    const double disc = r * r * (mu * mu - 1.0) + Rground * Rground;
    ground = mu < 0.0 && disc >= 0.0;
    if (ground) {
      return std::max(0.0, -r * mu - std::sqrt(disc));
    }
    return toTop(r, mu);
  }
  double toTop(double r, double mu) const
  {
    return std::max(0.0, -r * mu + std::sqrt(std::max(0.0, r * r * (mu * mu - 1.0) + Rtop * Rtop)));
  }
  /// Where a ray that hits the ground comes out of the planet again.
  double throughGround(double r, double mu) const
  {
    return -r * mu + std::sqrt(std::max(0.0, r * r * (mu * mu - 1.0) + Rground * Rground));
  }
};

/// A table over altitude (square root spacing, dense near the ground) and the cosine of the light's zenith angle.
struct Table {
  int nh = 0, nmu = 0;
  double top = 1.0;
  std::vector<RGB> data;

  Table(int nh, int nmu, double top) : nh(nh), nmu(nmu), top(top), data(size_t(nh) * nmu) {}
  double altitude(int i) const
  {
    const double x = double(i) / (nh - 1);
    return top * x * x;
  }
  float cosine(int j) const { return nmu == 1 ? 0.f : -1.f + 2.f * float(j) / float(nmu - 1); }
  RGB &at(int i, int j) { return data[size_t(i) * nmu + j]; }
  RGB operator()(double h, float mu) const
  {
    const float x = float(std::sqrt(std::clamp(h / top, 0.0, 1.0))) * float(nh - 1);
    const int i = std::min(int(x), nh - 2);
    const float fx = x - float(i);
    if (nmu == 1) {
      return data[i] * (1.f - fx) + data[i + 1] * fx;
    }
    const float y = (std::clamp(mu, -1.f, 1.f) + 1.f) * 0.5f * float(nmu - 1);
    const int j = std::min(int(y), nmu - 2);
    const float fy = y - float(j);
    RGB const *row0 = &data[size_t(i) * nmu + j];
    RGB const *row1 = row0 + nmu;
    return (row0[0] * (1.f - fy) + row0[1] * fy) * (1.f - fx) + (row1[0] * (1.f - fy) + row1[1] * fy) * fx;
  }
};

/// Midpoints and lengths of n steps along a ray of length L, quadratic spacing (short near the start).
inline void step(double L, int i, int n, double &t, double &dt)
{
  const double u0 = double(i) / n, u1 = double(i + 1) / n;
  t = 0.5 * L * (u0 * u0 + u1 * u1);
  dt = L * (u1 * u1 - u0 * u0);
}

/// Transmittance from altitude h along cosine mu to space; 0 if the ground is in the way.
Table transmittanceTable(Atmosphere const &a)
{
  Table table(64, 512, a.top);
  ccl::parallel_for(0, table.nh, [&](int i) {
    const double r = a.R0 + table.altitude(i);
    for (int j = 0; j < table.nmu; j++) {
      const double mu = table.cosine(j);
      bool ground;
      const double L = a.length(r, mu, ground);
      if (ground) {
        table.at(i, j) = RGB();
        continue;
      }
      RGB depth;
      constexpr int n = 64;
      for (int k = 0; k < n; k++) {
        double t, dt;
        step(L, k, n, t, dt);
        const double rr = std::sqrt(r * r + t * t + 2.0 * r * mu * t);
        depth += a.extinction(rr - a.R0) * float(dt);
      }
      table.at(i, j) = expNeg(depth);
    }
  });
  return table;
}

/// Directions over the sphere with equal solid angle: cosines of the zenith angle, azimuths.
constexpr int kZenith = 32, kAzimuth = 16, kSteps = 24;

/// One more scattering event: the radiance from the points of every direction (from `source`, the in-scattered radiance
/// per unit scattering coefficient, and for `first`, single scattering of a light with unit irradiance and the ground it
/// lights) averaged over the sphere. For the dome (`dome`), the radiance arriving from space and from the ground lit by it.
enum class Order { FirstOfLight, FirstOfDome, Next };

Table scatterOnce(Atmosphere const &a, Table const &transmittance, Table const *source, Order order, float domeGround)
{
  const int nmu = order == Order::FirstOfDome || (source && source->nmu == 1) ? 1 : 64;
  Table table(32, nmu, a.top);
  ccl::parallel_for(0, table.nh * table.nmu, [&](int index) {
    const int i = index / table.nmu, j = index % table.nmu;
    const double r = a.R0 + table.altitude(i);
    const float mus = table.cosine(j);
    const float sinS = std::sqrt(std::max(0.f, 1.f - mus * mus));
    RGB sum;
    for (int z = 0; z < kZenith; z++) {
      const float Z = -1.f + (z + 0.5f) * 2.f / kZenith;
      const float sinZ = std::sqrt(std::max(0.f, 1.f - Z * Z));
      bool ground;
      const double L = a.length(r, Z, ground);
      const int azimuths = order == Order::FirstOfDome || nmu == 1 ? 1 : kAzimuth;
      for (int k = 0; k < azimuths; k++) {
        const float A = (k + 0.5f) * float(2.0 * kPi) / azimuths;
        const float nu = sinZ * std::cos(A) * sinS + Z * mus;  // cosine between the direction and the light
        RGB acc, depth;
        for (int s = 0; s < kSteps; s++) {
          double t, dt;
          step(L, s, kSteps, t, dt);
          const double rr = std::sqrt(r * r + t * t + 2.0 * r * Z * t);
          const double h = rr - a.R0;
          const RGB e = a.extinction(h);
          const RGB T = expNeg(depth + e * float(0.5 * dt));
          if (order == Order::FirstOfLight) {
            const float mu = float((r * mus + t * nu) / rr);
            acc += T * a.scattering(h, nu) * transmittance(h, mu) * float(dt);
          }
          else if (order == Order::Next) {
            const float mu = float((r * mus + t * nu) / rr);
            acc += T * a.scattering(h) * (*source)(h, mu) * float(dt);
          }
          depth += e * float(dt);
        }
        const RGB T = expNeg(depth);
        if (order == Order::FirstOfLight && ground) {
          const float mu = float((r * mus + L * nu) / a.Rground);
          acc += T * a.albedo * float(std::max(mu, 0.f) / kPi) * transmittance(0.0, mu);
        }
        else if (order == Order::FirstOfDome) {
          acc += ground ? T * a.albedo * float(domeGround / kPi) : T;
        }
        sum += acc;
      }
    }
    table.at(i, j) = sum * (1.f / float(kZenith * (order == Order::FirstOfDome || nmu == 1 ? 1 : kAzimuth)));
  });
  return table;
}

}  // namespace

SkyAtmosphereImage computeSkyAtmosphere(SkyAtmosphere const &atmosphere,
                                        GfVec3d const &camera,
                                        std::vector<SkyAtmosphereLight> const &lights,
                                        GfVec3f const &dome,
                                        bool domeVisible,
                                        bool domeTextured,
                                        int width,
                                        int height)
{
  const Atmosphere a(atmosphere);
  SkyAtmosphereImage image;
  image.width = width;
  image.height = height;

  // The frame: up from the planet's centre through the camera
  GfVec3d up = camera - atmosphere.planetCenter;
  const double rCamera = std::clamp(up.Normalize(), a.Rground + 1e-3, a.Rtop - 1e-3);
  if (up.GetLength() < 0.5) {
    up = GfVec3d(0, 1, 0);
  }
  image.up = up;
  image.axisX = GfCross(std::abs(up[2]) < 0.9 ? GfVec3d(0, 0, 1) : GfVec3d(1, 0, 0), up).GetNormalized();
  image.axisY = GfCross(up, image.axisX);

  const Table transmittance = transmittanceTable(a);

  // In-scattered radiance per unit scattering coefficient of the second and further events, for a light of unit
  // irradiance (by the cosine of its zenith angle at the point), and for a dome of unit radiance
  const int extraEvents = std::clamp(atmosphere.volumeLimit, 0, 8);
  Table lightSource(32, 64, a.top);
  if (extraEvents > 0 && !lights.empty()) {
    Table order = scatterOnce(a, transmittance, nullptr, Order::FirstOfLight, 0.f);
    lightSource = order;
    for (int k = 1; k < extraEvents; k++) {
      order = scatterOnce(a, transmittance, &order, Order::Next, 0.f);
      for (size_t n = 0; n < lightSource.data.size(); n++) {
        lightSource.data[n] += order.data[n];
      }
    }
  }
  Table domeSource(32, 1, a.top);
  const bool hasDome = dome[0] > 0.f || dome[1] > 0.f || dome[2] > 0.f;
  // Irradiance of the ground from a dome of unit radiance: 2 pi times the integral of T mu over the upper hemisphere
  float domeGround = 0.f;
  if (hasDome) {
    constexpr int n = 256;
    for (int k = 0; k < n; k++) {
      const float mu = (k + 0.5f) / n;
      const RGB T = transmittance(0.0, mu);
      domeGround += (T.r + T.g + T.b) / 3.f * mu / n;
    }
    domeGround *= float(2.0 * kPi);
    Table order = scatterOnce(a, transmittance, nullptr, Order::FirstOfDome, domeGround);
    domeSource = order;
    for (int k = 0; k < extraEvents; k++) {
      order = scatterOnce(a, transmittance, &order, Order::Next, 0.f);
      for (size_t n = 0; n < domeSource.data.size(); n++) {
        domeSource.data[n] += order.data[n];
      }
    }
  }

  struct LocalLight {
    double x, y, z;
    RGB irradiance;
  };
  std::vector<LocalLight> local;
  for (SkyAtmosphereLight const &light : lights) {
    const GfVec3d d = light.towardsLight.GetNormalized();
    local.push_back({GfDot(d, image.axisX), GfDot(d, image.axisY), GfDot(d, up), RGB(light.irradiance)});
    const RGB T = transmittance(rCamera - a.R0, float(GfDot(d, up)));
    image.transmittance.emplace_back(T.r, T.g, T.b);
  }
  const RGB domeRadiance(dome);
  // The dome behind the atmosphere, when the images hold it (a textured one the world adds itself)
  const RGB domeBehind = domeTextured ? RGB() : domeRadiance;

  const size_t pixels = size_t(width) * height * 4;
  image.camera.assign(pixels, 0.f);
  image.lighting.assign(pixels, 0.f);
  if (domeTextured) {
    image.throughCamera.assign(pixels, 0.f);
    image.throughLighting.assign(pixels, 0.f);
  }
  const int interior = std::max(width - 2, 1);
  ccl::parallel_for(0, height, [&](int row) {
    const double s = 2.0 * (row + 0.5) / height - 1.0;
    const double latitude = (s < 0 ? -1.0 : 1.0) * s * s * 0.5 * kPi;
    const double Z = std::sin(latitude), cosLat = std::cos(latitude);
    bool ground;
    const double L = a.length(rCamera, Z, ground);
    for (int column = 0; column < width; column++) {
      const double u = (column - 0.5) / interior;
      const double phi = 2.0 * kPi * (u - 0.5);
      const double x = cosLat * std::cos(phi), y = cosLat * std::sin(phi);
      // The light scattered towards the camera from t0 to t1 along the ray, and the optical depth so far
      auto march = [&](double t0, double t1, RGB &inScatter, RGB &depth) {
        constexpr int n = 96;
        for (int k = 0; k < n; k++) {
          double t, dt;
          step(t1 - t0, k, n, t, dt);
          t += t0;
          const double rr = std::sqrt(rCamera * rCamera + t * t + 2.0 * rCamera * Z * t);
          const double h = rr - a.R0;
          const RGB e = a.extinction(h);
          const RGB T = expNeg(depth + e * float(0.5 * dt));
          RGB source = hasDome ? domeSource(h, 0.f) * domeRadiance : RGB();
          const RGB scatter = a.scattering(h);
          for (LocalLight const &light : local) {
            const float nu = float(x * light.x + y * light.y + Z * light.z);
            const float mu = float((rCamera * light.z + t * nu) / rr);
            inScatter += T * a.scattering(h, nu) * transmittance(h, mu) * light.irradiance * float(dt);
            if (extraEvents > 0) {
              source += lightSource(h, mu) * light.irradiance;
            }
          }
          inScatter += T * scatter * source * float(dt);
          depth += e * float(dt);
        }
      };
      RGB inScatter, depth;
      march(0.0, L, inScatter, depth);
      const RGB T = expNeg(depth);
      RGB lit = inScatter, seen = inScatter;  // lighting and camera rays
      RGB throughLit, throughSeen;
      if (ground) {
        RGB irradiance = domeRadiance * domeGround;
        for (LocalLight const &light : local) {
          const float nu = float(x * light.x + y * light.y + Z * light.z);
          const float mu = float((rCamera * light.z + L * nu) / a.Rground);
          irradiance += light.irradiance * transmittance(0.0, mu) * std::max(mu, 0.f);
        }
        const RGB groundSeen = T * a.albedo * irradiance * float(1.0 / kPi);
        lit += groundSeen;
        if (atmosphere.groundPrimary) {
          seen += groundSeen;
        }
        else {
          // Camera rays go on through the planet (Karma shows the dome beyond it), with `renderbackside` through
          // the atmosphere on its other side
          RGB farDepth = depth;
          if (atmosphere.renderBackside) {
            march(a.throughGround(rCamera, Z), a.toTop(rCamera, Z), seen, farDepth);
          }
          if (domeVisible) {
            throughSeen = expNeg(farDepth);
            seen += throughSeen * domeBehind;
          }
        }
      }
      else {
        throughLit = T;
        lit += T * domeBehind;
        if (domeVisible) {
          throughSeen = T;
          seen += T * domeBehind;
        }
      }
      const size_t index = (size_t(row) * width + column) * 4;
      auto store = [&](std::vector<float> &to, RGB const &value) {
        to[index] = value.r, to[index + 1] = value.g, to[index + 2] = value.b, to[index + 3] = 1.f;
      };
      store(image.camera, seen);
      store(image.lighting, lit);
      if (domeTextured) {
        store(image.throughCamera, throughSeen);
        store(image.throughLighting, throughLit);
      }
    }
  });
  return image;
}

namespace {

template<typename T> T primvar(HdRprim const &prim, HdSceneDelegate *delegate, char const *name, T fallback)
{
  HdInterpolation interpolation;
  if (!findPrimvar(prim, delegate, TfToken(name), interpolation)) {
    return fallback;
  }
  const VtValue value = VtValue::Cast<T>(delegate->Get(prim.GetId(), TfToken(name)));
  return value.IsHolding<T>() ? value.UncheckedGet<T>() : fallback;
}

/// A string or token primvar; empty if there is none.
std::string stringPrimvar(HdRprim const &prim, HdSceneDelegate *delegate, char const *name)
{
  HdInterpolation interpolation;
  return findPrimvar(prim, delegate, TfToken(name), interpolation) ? stringValue(delegate->Get(prim.GetId(), TfToken(name))) :
                                                                     std::string();
}

}  // namespace

TfToken const &HdHouCyclesSkyAtmosphere::type()
{
  static const TfToken token("karmaSkyAtmosphere");
  return token;
}

HdDirtyBits HdHouCyclesSkyAtmosphere::GetInitialDirtyBitsMask() const
{
  return HdChangeTracker::DirtyPrimvar | HdChangeTracker::DirtyTransform | HdChangeTracker::DirtyVisibility;
}

TfTokenVector const &HdHouCyclesSkyAtmosphere::GetBuiltinPrimvarNames() const
{
  static const TfTokenVector names;
  return names;
}

void HdHouCyclesSkyAtmosphere::Sync(HdSceneDelegate *delegate,
                                    HdRenderParam *renderParam,
                                    HdDirtyBits *dirtyBits,
                                    TfToken const &)
{
  if (!(*dirtyBits & GetInitialDirtyBitsMask())) {
    *dirtyBits = HdChangeTracker::Clean;
    return;
  }
  auto *session = static_cast<HdHouCyclesSession *>(renderParam);
  const SdfPath &id = GetId();
  if (!delegate->GetVisible(id) || !primvar<bool>(*this, delegate, "enableatmosphere", true)) {
    session->setSkyAtmosphere(id, nullptr);
    *dirtyBits = HdChangeTracker::Clean;
    return;
  }

  SkyAtmosphere a;
  a.rayleigh = primvar<GfVec3f>(*this, delegate, "rayleighcoeff", a.rayleigh);
  a.rayleighDist = primvar<float>(*this, delegate, "rayleighdist", a.rayleighDist);
  a.mieScatter = primvar<GfVec3f>(*this, delegate, "miescattercoeff", a.mieScatter);
  a.mieAbsorb = primvar<GfVec3f>(*this, delegate, "mieabsorpcoeff", a.mieAbsorb);
  a.mieDist = primvar<float>(*this, delegate, "miedist", a.mieDist);
  a.miePhase = primvar<float>(*this, delegate, "miephase", a.miePhase);
  a.extraAbsorb = primvar<GfVec3f>(*this, delegate, "extraabsorpcoeff", a.extraAbsorb);
  a.extraAltitude = primvar<float>(*this, delegate, "extraaltitude", a.extraAltitude);
  a.extraWidth = primvar<float>(*this, delegate, "extrawidth", a.extraWidth);
  a.groundAlbedo = primvar<GfVec3f>(*this, delegate, "groundalbedo", a.groundAlbedo);
  {
    HdInterpolation interpolation;
    std::string visibility = "-primary";
    if (findPrimvar(*this, delegate, TfToken("groundvisibility"), interpolation)) {
      visibility = stringValue(delegate->Get(id, TfToken("groundvisibility")));
    }
    a.groundPrimary = visibility.find("-primary") == std::string::npos;
  }
  a.seaLevel = primvar<float>(*this, delegate, "sealevel", float(a.seaLevel));
  a.groundOffset = primvar<float>(*this, delegate, "groundoffset", a.groundOffset);
  a.renderBackside = primvar<int>(*this, delegate, "renderbackside", 0) != 0;
  a.volumeLimit = primvar<int>(*this, delegate, "karma:object:volumelimit", a.volumeLimit);
  a.lpeTag = stringPrimvar(*this, delegate, "karma:object:lpetag");
  // The coefficients in another colour space (`ociofrom`): to the scene's linear one
  const std::string colorSpace = stringPrimvar(*this, delegate, "ociofrom");
  if (!colorSpace.empty()) {
    if (ccl::ColorSpaceProcessor *processor = ccl::ColorSpaceManager::get_processor(ccl::ustring(colorSpace))) {
      for (GfVec3f *coefficient : {&a.rayleigh, &a.mieScatter, &a.mieAbsorb, &a.extraAbsorb}) {
        ccl::ColorSpaceManager::to_scene_linear(processor, coefficient->data(), 3);
      }
    }
    else {
      TF_WARN("Karma Sky Atmosphere %s: unknown colour space '%s' (ociofrom), coefficients taken as they are",
              id.GetText(), colorSpace.c_str());
    }
  }
  // The planet's centre is in the prim's space
  const GfVec3f center = primvar<GfVec3f>(*this, delegate, "planetcenter", GfVec3f(a.planetCenter));
  a.planetCenter = delegate->GetTransform(id).Transform(GfVec3d(center));
  session->setSkyAtmosphere(id, &a);
  *dirtyBits = HdChangeTracker::Clean;
}

void HdHouCyclesSkyAtmosphere::Finalize(HdRenderParam *renderParam)
{
  static_cast<HdHouCyclesSession *>(renderParam)->setSkyAtmosphere(GetId(), nullptr);
}

PXR_NAMESPACE_CLOSE_SCOPE
