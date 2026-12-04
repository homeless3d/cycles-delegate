#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/value.h>
#include <pxr/imaging/hd/sceneDelegate.h>

#include <map>
#include <string>

PXR_NAMESPACE_OPEN_SCOPE

/// Karma's default geometry settings: `karma:object:<name>` on the RenderSettings prim is the value of
/// every object that does not author `primvars:karma:object:<name>` (a fallback), and
/// `karma:global:overrideobject` (a Houdini pattern of short names, `holdoutmode`, `*style`,
/// `*,^holdoutmode`) turns the fallback of the names it matches into an override of every object's own
/// value. Measured with Karma 22: see docs/milestones/M9_notes_settings.md.
class ObjectDefaults {
 public:
  /// Takes `karma:object:*`, `karma:global:overrideobject` and its Cycles alias `cycles:override_object`; returns false for
  /// other names. `*changed` tells whether what objects read changed.
  bool set(TfToken const &key, VtValue const &value, bool *changed);

  /// The render settings' value of a Karma object property (short name, `holdoutmode`), empty if none is
  /// authored. Menus authored as labels (`"Matte"`, `"Flat Ribbons"`) come back as Karma's integer.
  VtValue value(std::string const &name) const;
  /// Whether the settings' value of `name` replaces the objects' own values.
  bool overrides(std::string const &name) const;
  /// Whether the pattern names Karma's render visibility, which resets every object to all ray types. Karma keeps it as
  /// `rendermask` and `visibilitymask`, which the settings' `rendervisibility` never sets (measured: `*`, `r*`, `vis*` and
  /// `*,^rendermask` reset it, `rendervisibility` and `*visibility` do not).
  bool resetsRenderVisibility() const;

 private:
  std::map<std::string, VtValue> _values;
  std::string _karmaPattern, _cyclesPattern;  // karma:global:overrideobject, cycles:override_object
  std::string _pattern;                       // the one in use: the Cycles one unless it is empty
};

/// Whether `name` matches a Houdini name pattern: words separated by spaces or commas, `*` and `?`
/// wildcards, `^` to exclude; the last word that matches decides.
bool matchesNamePattern(std::string const &name, std::string const &pattern);

/// A constant property of the Geometry settings: the prim's primvar `cyclesName` (may be null), else
/// Karma's `karmaName` (`karma:object:<name>`), else the render settings' default for Karma's name. An
/// override of the render settings wins over both primvars. Empty when nothing is authored.
VtValue objectSetting(HdSceneDelegate *delegate, SdfPath const &id, char const *cyclesName, char const *karmaName);

/// The render settings' value of Karma's `karmaName` alone, empty when they do not author it.
VtValue objectDefault(HdSceneDelegate *delegate, char const *karmaName);

/// Whether the render settings override Karma's `karmaName` for every object (per-instance values too).
bool objectSettingOverridden(HdSceneDelegate *delegate, char const *karmaName);

/// Whether `overrideobject` makes every object visible to all rays (see ObjectDefaults::resetsRenderVisibility).
bool renderVisibilityReset(HdSceneDelegate *delegate);

PXR_NAMESPACE_CLOSE_SCOPE
