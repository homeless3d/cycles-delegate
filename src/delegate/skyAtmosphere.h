#pragma once

#include <pxr/base/gf/vec3d.h>
#include <pxr/base/gf/vec3f.h>
#include <pxr/imaging/hd/rprim.h>

#include <string>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

/// Karma's Sky Atmosphere (`KarmaSkyAtmosphere` prim, Hydra rprim `karmaSkyAtmosphere`, made by the Karma Physical Sky LOP
/// in its Atmospheric mode or by the Karma Sky Atmosphere LOP). Karma ray marches it as a volume shell around a planet:
/// Rayleigh and Mie scattering with exponential density, an absorbing layer (ozone) with a tent profile, a diffuse ground
/// that camera rays do not see, lit by the scene's distant lights and dome light. The delegate computes the same thing on
/// the CPU into a lat-long image seen from the camera's altitude and makes it the world (see HdHouCyclesSession::
/// updateSkyAtmosphere()). Distances and coefficients are in stage units, as the primvars hold them.
struct SkyAtmosphere {
  GfVec3f rayleigh{6e-6f, 12e-6f, 27e-6f};  // scattering coefficient at sea level, per unit
  float rayleighDist = 8000.f;               // scale height
  GfVec3f mieScatter{4e-6f, 4e-6f, 4e-6f};
  GfVec3f mieAbsorb{4.5e-6f, 4.5e-6f, 4.5e-6f};
  float mieDist = 1200.f;
  float miePhase = 0.8f;  // Henyey-Greenstein g
  GfVec3f extraAbsorb{6.5e-7f, 1.88e-6f, 8.6e-8f};  // absorption at the peak of the layer
  float extraAltitude = 25000.f;
  float extraWidth = 30000.f;  // full width of the tent
  GfVec3f groundAlbedo{0.2f, 0.2f, 0.2f};
  bool groundPrimary = false;  // `groundvisibility` without -primary: camera rays see the ground
  GfVec3d planetCenter{0.0, -6371000.0, 0.0};  // world space
  double seaLevel = 6370900.0;  // where the atmosphere starts
  float groundOffset = 0.f;     // the ground is the sphere of radius seaLevel - groundOffset (vacuum in between)
  bool renderBackside = false;  // camera rays that do not see the ground go on through the planet
  int volumeLimit = 1;  // `karma:object:volumelimit`: scattering events after the first
  std::string lpeTag;   // `karma:object:lpetag`: the light group of the world

  bool operator==(SkyAtmosphere const &o) const
  {
    return rayleigh == o.rayleigh && rayleighDist == o.rayleighDist && mieScatter == o.mieScatter &&
           mieAbsorb == o.mieAbsorb && mieDist == o.mieDist && miePhase == o.miePhase &&
           extraAbsorb == o.extraAbsorb && extraAltitude == o.extraAltitude && extraWidth == o.extraWidth &&
           groundAlbedo == o.groundAlbedo && groundPrimary == o.groundPrimary && planetCenter == o.planetCenter &&
           seaLevel == o.seaLevel && groundOffset == o.groundOffset && renderBackside == o.renderBackside &&
           volumeLimit == o.volumeLimit && lpeTag == o.lpeTag;
  }
  bool operator!=(SkyAtmosphere const &o) const { return !(*this == o); }
};

/// A distant light as the atmosphere sees it.
struct SkyAtmosphereLight {
  GfVec3d towardsLight;  // unit vector, world space
  GfVec3f irradiance;
};

/// What computeSkyAtmosphere() returns. The images are RGBA rows from the bottom up, `width` columns of which the first
/// and last repeat the other end (so linear interpolation wraps around). Column i looks towards azimuth
/// u = (i - 0.5) / (width - 2) (atan2 in the frame (axisX, axisY) is 2 pi (u - 0.5)); row j at
/// v = (j + 0.5) / height, latitude sign(s) s^2 pi / 2 with s = 2 v - 1 (rows are dense at the horizon).
struct SkyAtmosphereImage {
  int width = 0, height = 0;
  std::vector<float> camera;    // what camera rays see
  std::vector<float> lighting;  // what every other ray sees: the ground as well, and a dome through the atmosphere
  // With a textured dome (left out of the two above): the transmittance of each direction to space, 0 where the
  // ground hides the dome, for camera rays (0 if they do not see the dome) and for the others
  std::vector<float> throughCamera, throughLighting;
  GfVec3d axisX, axisY, up;     // the frame of the images, world space
  std::vector<GfVec3f> transmittance;  // per light: the share of its light that reaches the camera's altitude
};

/// `dome` is a dome light's mean radiance, taken as uniform for the light it scatters and sheds on the ground;
/// `domeVisible` if camera rays see it; `domeTextured` if the world adds the dome itself through `through*`.
SkyAtmosphereImage computeSkyAtmosphere(SkyAtmosphere const &atmosphere,
                                        GfVec3d const &camera,
                                        std::vector<SkyAtmosphereLight> const &lights,
                                        GfVec3f const &dome,
                                        bool domeVisible,
                                        bool domeTextured,
                                        int width,
                                        int height);

/// The prim: reads the primvars and hands them to the session, which builds the world from them.
class HdHouCyclesSkyAtmosphere final : public HdRprim {
 public:
  explicit HdHouCyclesSkyAtmosphere(SdfPath const &id) : HdRprim(id) {}

  static TfToken const &type();

  HdDirtyBits GetInitialDirtyBitsMask() const override;
  void Sync(HdSceneDelegate *delegate,
            HdRenderParam *renderParam,
            HdDirtyBits *dirtyBits,
            TfToken const &reprToken) override;
  void Finalize(HdRenderParam *renderParam) override;
  TfTokenVector const &GetBuiltinPrimvarNames() const override;

 protected:
  HdDirtyBits _PropagateDirtyBits(HdDirtyBits bits) const override { return bits; }
  void _InitRepr(TfToken const &, HdDirtyBits *) override {}
};

PXR_NAMESPACE_CLOSE_SCOPE
