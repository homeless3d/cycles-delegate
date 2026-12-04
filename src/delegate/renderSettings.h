#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/value.h>
#include <pxr/imaging/hd/renderDelegate.h>

#include <map>
#include <string>

namespace ccl {
class Scene;
class Session;
struct SessionParams;
}  // namespace ccl

PXR_NAMESPACE_OPEN_SCOPE

/// Render settings that map onto Cycles' integrator, film and session. Settings arrive by name from
/// husk / Solaris: plain or `cycles:*` names win over the `karma:*` equivalents, which are accepted
/// so a scene authored for Karma renders with similar parameters. See docs/render_settings.md.
class HdHouCyclesSettings {
 public:
  /// Stores a recognised setting; returns false for names this class does not handle.
  bool set(TfToken const &key, VtValue const &value);

  /// The value stored for `key` is a default: any later setting of the same value replaces it, a Karma alias too.
  void makeDefault(TfToken const &key);

  /// Writes the stored values into the session parameters, integrator and film. The scene must be
  /// locked. Settings that were never given keep the Cycles defaults.
  void apply(ccl::Session *session, ccl::Scene *scene) const;

  /// Off unless asked for, as in Karma. Materials depend on this one: see materials' transmission shadows
  bool refractiveCaustics() const { return causticsEnabled("caustics_refractive"); }
  /// Off unless asked for, as in Karma. Hair materials depend on this one: see materials' hair caustics
  bool reflectiveCaustics() const { return causticsEnabled("caustics_reflective"); }
  /// Rows of the image Karma's Sky Atmosphere is computed into (HdHouCyclesSession::updateSkyAtmosphere()).
  int skyAtmosphereResolution() const;

  /// `cycles:match_karma_default_shader` (on by default): prims without a material get Karma's default surface,
  /// otherwise Cycles' plain diffuse.
  bool karmaDefaultSurface() const;

 private:
  void setImageFilter(VtValue const &value);
  bool causticsEnabled(const char *name) const;

  struct Entry {
    int priority = -1;
    VtValue value;
  };
  std::map<std::string, Entry> _values;

  template<typename T> bool get(const char *name, T *out) const;
};

/// `authored` plus the defaults of a renderer plugin (settings.json, "variants"). What was authored always wins, under
/// any of its names: a Karma alias or `device` keeps the variant from setting the same value.
HdRenderSettingsMap withVariantDefaults(HdRenderSettingsMap const &authored, const char *variant);

/// Creation-time options: the device, threads, tile size and texture limit cannot change once the
/// Cycles session exists. Unknown device names and missing devices fall back to the CPU.
void applyCreationSettings(HdRenderSettingsMap const &settings, ccl::SessionParams &params, int *textureLimit);

PXR_NAMESPACE_CLOSE_SCOPE
