#pragma once

#include "scene/pass.h"
#include "util/string.h"

#include <pxr/imaging/hd/renderPassState.h>
#include <pxr/pxr.h>

#include <string>
#include <vector>

PXR_NAMESPACE_OPEN_SCOPE

/// What a render buffer binding asks for, resolved to Cycles passes.
///
/// husk binds one buffer per RenderVar, named by `driver:parameters:aov:name` and described by
/// `aovSettings` (`sourceType` raw / lpe / primvar / intrinsic, `sourceName`, `dataType`). Hydra
/// clients that do not go through husk bind the Hydra names (`color`, `depth`, `normal`, `primId`).
struct AovSpec {
  /// Value fixed up after Cycles' pass has been read.
  enum class Post {
    None,
    Depth,     ///< camera-space z in stage units, 0 where nothing was hit
    Position,  ///< world position in stage units
    Id,        ///< Cycles' 1-based id stored 0-based, -1 for "nothing"
    Uv,        ///< (u, v, 0) like Karma; Cycles writes 1 in the third channel
    CryptoPreview,  ///< Cryptomatte preview colour built from the first layer
    Motion,    ///< forward motion in pixels over one frame (x right, y up, 0)
    ShadowCatcher,  ///< 1 - the shadow catcher ratio, as grey (`holdouts;shadow;`)
    Holdout,  ///< the sum of all parts but the last, with the alpha of the last (`holdout;`)
    ShadowRatio,  ///< Karma's `shadow;`: lost / (kept + lost) per channel, `shadowParts` being the parts that are kept
    SampleCount,  ///< Cycles gives the share of the samples taken; this is the count
    Derived,   ///< computed from the passes in `parts` and the camera, see `derived`
    CpuTime,   ///< seconds of CPU time spent on the pixel: the render's total shared out by sample count
    Masked,    ///< the sum of `parts` times the AOV `mask` (SSS and coat are not separate Cycles passes)
    Difference,  ///< the first part minus the others (`CL`: all the emission minus the emission of geometry)
  };
  /// What a `Post::Derived` AOV is: the parts are the inputs (position, depth, a normal), not summed.
  enum class Derived {
    None,
    PCamera,       ///< hit position in camera space (-z in front, like Karma)
    NCamera,       ///< shading normal in camera space
    NgCamera,      ///< geometric normal in camera space
    HitDistance,   ///< distance from the ray origin to the hit
    RayOrigin,     ///< where the camera ray started
    RayDirection,  ///< unit direction of the camera ray
    FacingN,       ///< |shading normal . direction towards the camera|
    FacingNg,      ///< |geometric normal . direction towards the camera|
  };
  /// An AOV Output node that every material gets, writing the pass `shaderPassName()`.
  enum class ShaderKind {
    None,
    Primvar,     ///< the primvar `primvar` (value or colour)
    TrueNormal,  ///< the geometric normal, world space (colour)
    InstanceId,  ///< index of the instance of its instancer, 0 for a prim that is not instanced
    ElementId,   ///< index of the face (or curve, point) inside its prim
    SssMask,     ///< 1 where the material scatters light under the surface (subsurface weight), else 0
    CoatMask,    ///< the coat weight of the material
    Velocity,    ///< how far the object moved over the shutter (world space, the object's origin)
    Material,    ///< a value the materials export themselves (Karma AOV inputs `aov:<name>`, e.g. the pyro shader's)
  };
  /// One Cycles pass. The pixels of all parts are summed (e.g. direct + indirect diffuse).
  struct Part {
    ccl::PassType type;
    bool albedo = false;  ///< light passes: the surface colour is included (Karma's LPEs include it)
    std::string name;     ///< pass name when it is not derived from the type (Cryptomatte layers)
    std::string group;    ///< the light group this part is the pass of, instead of the AOV's `lightgroup`
  };

  bool supported = false;
  bool denoise = true;  ///< `driver:parameters:aov:cycles:denoise` 0 keeps the AOV noisy when the render is denoised
  std::string note;  ///< what could not be mapped (supported == false) or is approximate
  std::vector<Part> parts;
  ccl::ustring lightgroup;  ///< combined pass of one light group (LPE `C.*<L.'name'>`)
  Post post = Post::None;
  Derived derived = Derived::None;
  /// Post::Masked: the AOV Output pass that is the mask.
  std::string maskPass;
  ShaderKind shaderKind = ShaderKind::None;
  size_t shadowParts = 0;  ///< Post::ShadowRatio: the first parts are the light kept, the others the light lost
  /// Cryptomatte: 0 object, 1 material, 2 asset; the layer (a pair of id and coverage per slot, two
  /// ids per layer) or -1 for the preview; the number of ids Karma's `cryptomatterank` asks for.
  int cryptoType = -1, cryptoLayer = -1, cryptoRank = 6;
  /// Primvar AOV: the primvar, written by an AOV Output node that every material gets. `color` for
  /// 3-component data, else a single value.
  std::string primvar;  ///< with shaderKind Primvar
  bool primvarColor = false;
  std::string cryptoSidecar;  ///< `driver:parameters:aov:karma:cryptomattesidecar`: manifest file
  int sourceChannels = 0;  ///< channels Cycles must be asked for; 0 = as many as the buffer has

  /// Name of the Cycles pass that carries one part.
  std::string passName(Part const &part) const;
  /// The Cycles pass the AOV Output node of `shaderKind` writes to.
  static std::string shaderPassName(ShaderKind kind, std::string const &primvar);
};

/// The light group the delegate gives to every object that has none of its own while an AOV needs to tell emissive geometry from lights
/// (`CL`, `C.*O`): Cycles' emission pass can be split by light group.
inline constexpr char kGeometryEmissionGroup[] = "__hc_geometry";

/// Name of the Cycles pass of one Cryptomatte layer, e.g. `CryptoObject00`.
std::string cryptomatteLayerName(int type, int layer);

/// True if the render var's `driver:parameters:aov:format` is an integer one (`int`, `uint`, ...):
/// husk then reads the buffer as integers. Otherwise integer data (ids) must be handed over as floats.
bool wantsIntegerOutput(HdRenderPassAovBinding const &binding);

/// Maps a binding to Cycles passes. Never fails: unsupported requests have `supported == false`.
AovSpec resolveAov(HdRenderPassAovBinding const &binding);

PXR_NAMESPACE_CLOSE_SCOPE
