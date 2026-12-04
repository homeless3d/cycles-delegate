#pragma once

#include <pxr/imaging/hd/rprim.h>
#include <pxr/imaging/hd/sceneDelegate.h>

#include <string>

PXR_NAMESPACE_OPEN_SCOPE
class HdHouCyclesMeshObject;
class HdHouCyclesSession;
PXR_NAMESPACE_CLOSE_SCOPE

namespace ccl {
class Scene;
class Shader;
}

PXR_NAMESPACE_OPEN_SCOPE

/// Per-object volume quality settings. Cycles' own `primvars:cycles:object:volume_step_rate`,
/// `volume_sampling_method`, `volume_interpolation_method` and `homogeneous_volume` win over Karma's
/// `karma:object:volumesteprate` (0.25 is Karma's default and maps to 1), `volumequality`, `volumefilter`
/// and `volumeuniform`.
struct VolumeSettings {
  float stepRate = 1.f;                         // marching steps per voxel
  std::string sampling = "multiple_importance";  // distance, equiangular, multiple_importance
  std::string interpolation = "linear";         // linear, cubic, closest
  bool homogeneous = false;
  bool uniform = false;  // karma:object:volumeuniform: a closed mesh is a uniform medium
  int velocityBlur = 0;         // karma:object:vblur: the velocity grid blurs the volume when 1 or 2
  float velocityBlurScale = 1;  // karma:object:volumevblurscale

  bool operator==(VolumeSettings const &o) const
  {
    return stepRate == o.stepRate && sampling == o.sampling && interpolation == o.interpolation &&
           homogeneous == o.homogeneous && uniform == o.uniform && velocityBlur == o.velocityBlur &&
           velocityBlurScale == o.velocityBlurScale;
  }
  /// Suffix for shaders that only differ by these settings ("" for the defaults).
  std::string shaderKey() const;
};

VolumeSettings readVolumeSettings(HdRprim const &prim, HdSceneDelegate *delegate);

/// Sets the volume flags on the shader (they are per shader in Cycles, shared by every object using it: the material
/// hands out copies, see HdHouCyclesMaterial::shaderForVolume).
void applyVolumeSettings(ccl::Scene *scene, ccl::Shader *shader, VolumeSettings const &settings);

/// A closed mesh with a volume material is a uniform medium (Karma's fog box): the object-level volume
/// settings go to a copy of the shader of its material (they are per shader in Cycles) that the mesh takes.
void syncMeshVolumeSettings(HdRprim const &prim,
                            HdSceneDelegate *delegate,
                            HdHouCyclesMeshObject &geometry,
                            HdHouCyclesSession *session,
                            ccl::Scene *scene);

PXR_NAMESPACE_CLOSE_SCOPE
