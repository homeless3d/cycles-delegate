#include "delegate/objectSet.h"
#include "delegate/aov.h"

#include <pxr/imaging/hd/instancerTopologySchema.h>
#include <pxr/imaging/hd/renderIndex.h>
#include <pxr/imaging/hd/sceneDelegate.h>
#include <pxr/imaging/hd/sceneIndex.h>
#include "delegate/primvars.h"
#include "delegate/session.h"
#include "delegate/util.h"

#include "scene/geometry.h"
#include "scene/object.h"
#include "scene/scene.h"
#include "util/hash.h"

#include <pxr/base/gf/math.h>

#include <algorithm>

PXR_NAMESPACE_OPEN_SCOPE

std::string cryptomatteName(HdSceneDelegate *delegate, SdfPath const &id)
{
  std::string name = id.GetString();
  // Prototypes of a point instancer: <prototype>/ForInstancer<hash>
  const size_t forInstancer = name.rfind("/ForInstancer");
  if (forInstancer != std::string::npos) {
    name.erase(forInstancer);
  }
  // Native instances: /UsdNiPropagatedPrototypes/.../UsdNiInstancer/UsdNiPrototype/<path in the prototype>
  static const std::string marker = "/UsdNiPrototype";
  const size_t prototype = name.find(marker);
  if (prototype != std::string::npos) {
    HdSceneIndexPrim const instancer = delegate->GetRenderIndex().GetTerminalSceneIndex()->GetPrim(delegate->GetInstancerId(id));
    if (HdPathArrayDataSourceHandle const locations = HdInstancerTopologySchema::GetFromParent(instancer.dataSource).GetInstanceLocations()) {
      const VtArray<SdfPath> paths = locations->GetTypedValue(0.0f);
      if (!paths.empty()) {
        name = paths[0].GetString() + name.substr(prototype + marker.size());
      }
    }
  }
  return name;
}


void HdHouCyclesObjectSet::attach(HdHouCyclesSession *session, ccl::Geometry *geometry, SdfPath const &id)
{
  _session = session;
  _geometry = geometry;
  _id = id;
  _session->registerObjectSet(this);
}

void HdHouCyclesObjectSet::destroy(ccl::Scene *scene)
{
  if (_session) {
    _session->unregisterObjectSet(this);
    _session = nullptr;
  }
  // In one go: Cycles looks each node up in the scene's list, so deleting a million instances one by one took about a minute
  //
  scene->delete_nodes(ccl::set<ccl::Object *>(_objects.begin(), _objects.end()));
  _objects.clear();
  _geometry = nullptr;
}

void HdHouCyclesObjectSet::setTransform(GfMatrix4d const &local, double metersPerUnit)
{
  _localToWorld = local;
  _metersPerUnit = metersPerUnit;
  _motion = {};
  _xformAnimated = true;  // a lone matrix says nothing about animation
}

void HdHouCyclesObjectSet::setTransform(TimeSamples<GfMatrix4d> const &samples, double metersPerUnit)
{
  const SampleLerp frame = sampleLerp(samples.times, 0.f);  // the matrix at the frame itself
  setTransform(GfLerp(frame.weight, samples.values[frame.a], samples.values[frame.b]), metersPerUnit);
  if (samples.moving()) {
    _motion = samples;
  }
  _xformAnimated = samples.animated;
}

GfMatrix4d HdHouCyclesObjectSet::diceTransform(GfVec3d const &eye) const
{
  if (!_instanced || _instanceTransforms.empty()) {
    return _localToWorld;
  }
  GfMatrix4d nearest = _localToWorld * _instanceTransforms[0];
  double best = (nearest.ExtractTranslation() - eye).GetLengthSq();
  for (size_t i = 1; i < _instanceTransforms.size(); i++) {
    const GfMatrix4d m = _localToWorld * _instanceTransforms[i];
    const double d = (m.ExtractTranslation() - eye).GetLengthSq();
    if (d < best) {
      best = d;
      nearest = m;
    }
  }
  return nearest;
}

void HdHouCyclesObjectSet::setInstances(ObjectInstances const &instances)
{
  _instanced = instances.instanced;
  _instanceTransforms = instances.instanced ? instances.transforms : VtMatrix4dArray();
  _overrides = instances.instanced ? instances.overrides : std::vector<InstanceOverride>();
  _instanceMotion = instances.instanced ? instances.motion : TimeSamples<VtMatrix4dArray>();
  _instanceMotionProps = instances.instanced ? instances.motionProps : MotionProps();
}

void HdHouCyclesObjectSet::sync(ccl::Scene *scene)
{
  const size_t count = _instanced ? _instanceTransforms.size() : 1;
  if (_objects.size() > count) {
    scene->delete_nodes(ccl::set<ccl::Object *>(_objects.begin() + count, _objects.end()));
    _objects.resize(count);
  }
  while (_objects.size() < count) {
    ccl::Object *object = scene->create_node<ccl::Object>();
    object->set_geometry(_geometry);
    object->set_random_id(ccl::hash_uint2(ccl::hash_string(_geometry->name.c_str()),
                                           uint32_t(_objects.size())));
    _objects.push_back(object);
  }

  const ccl::Transform unit = ccl::transform_scale(ccl::make_float3(float(_metersPerUnit)));
  float open, close;
  const bool shutter = _session->shutterInterval(&open, &close);
  // What blurs: the prim's own transform (its mblur, and xformsamples when the stage's samples are not used)
  // and its instances' (the instancer's mblur and instance_samples). Karma's rules, measured on Karma 22.
  const MotionProps &motion = _props.motion;
  const MotionProps &instanceProps = _instanceMotionProps;
  std::vector<float> primKnots = motion.samplesFromStage || !shutter ? _motion.times :
                                                                       uniformTimes(open, close, size_t(motion.xformSamples));
  // Unauthored, Karma takes two instance samples (open and close); Cycles' own way, the instancer's samples
  const int instanceSamples = instanceProps.instanceSamples > 0 ? instanceProps.instanceSamples :
                              _session->karmaMotion()          ? 2 :
                                                                 0;
  std::vector<float> instanceKnots = instanceSamples > 0 && shutter ? uniformTimes(open, close, size_t(instanceSamples)) :
                                                                      _instanceMotion.times;
  const bool primBlur = shutter && _motion.moving() && motion.blur && primKnots.size() > 1;
  // The prim's transform samples and their times. Karma takes the transforms at the shutter's ends and the samples inside
  // it and spreads them evenly over the shutter, whatever their times (measured on Karma 22)
  std::vector<float> primTimes = _motion.times;
  std::vector<ccl::Transform> primTransforms;
  if (primBlur) {
    for (GfMatrix4d const &m : _motion.values) {
      primTransforms.push_back(convertTransform(m));
    }
    if (motion.samplesFromStage && _session->karmaMotion()) {
      std::vector<float> at{open};
      for (const float t : _motion.times) {
        if (t > open + 1e-4f && t < close - 1e-4f) {
          at.push_back(t);
        }
      }
      at.push_back(close);
      // The ends are the stage's transform there, rigidly interpolated also with Linear Blur (which lerps between the
      // samples only, M06_motionblur_style)
      std::vector<ccl::Transform> even;
      for (const float t : at) {
        even.push_back(interpolateTransform(_motion.times, primTransforms, t));
      }
      primTimes = uniformTimes(open, close, at.size());
      primTransforms = std::move(even);
      primKnots = primTimes;
    }
  }
  const bool instanceBlur = shutter && _instanced && _instanceMotion.moving() && instanceProps.blur &&
                            instanceKnots.size() > 1 &&
                            _instanceMotion.values.back().size() == _instanceTransforms.size();
  // The times the motion steps are made from: where either the prim or its instances were sampled
  std::vector<float> times;
  if (primBlur || instanceBlur) {
    times = instanceBlur ? instanceKnots : primKnots;
    if (primBlur && instanceBlur) {
      times.insert(times.end(), primKnots.begin(), primKnots.end());
      std::sort(times.begin(), times.end());
      times.erase(std::unique(times.begin(), times.end()), times.end());
    }
    if (motion.linear) {
      // Linear Blur interpolates the matrices at the shutter's ends and the samples inside it (each of them a proper
      // rigid transform), so the stage's samples around the shutter are left out
      std::vector<float> inside{open};
      for (float t : times) {
        if (t > open + 1e-4f && t < close - 1e-4f) {
          inside.push_back(t);
        }
      }
      inside.push_back(close);
      times = inside;
    }
  }
  const ccl::Transform primFrame = convertTransform(_localToWorld);
  std::vector<ccl::Transform> instanceTransforms;
  // What every instance without an override of its own shares (a million instances would each look the same strings up)
  static const ccl::ustring kCausticsOn("hc_caustics_on"), kCausticsOff("hc_caustics_off"), kInstance("hc_instance"),
      kFallback(geomColorFallbackAttribute);
  static const ccl::ustring kVelocity[3] = {ccl::ustring("hc_velocity_x"), ccl::ustring("hc_velocity_y"), ccl::ustring("hc_velocity_z")};
  const ccl::ustring ownName(_sceneName.empty() ? _id.GetString() : _sceneName);
  const ccl::ustring assetName(_props.assetName);
  const ccl::ustring ownGroup(_lightGroup.empty() && _session->wantsGeometryEmission() ? std::string(kGeometryEmissionGroup) : _lightGroup);
  const bool wantsInstanceIds = _session->wantsInstanceIds(), wantsVelocity = _session->wantsVelocity();
  const bool visible = _visible && _session->renderTagVisible(_renderTag);
  for (size_t i = 0; i < _objects.size(); i++) {
    ccl::Object *object = _objects[i];
    const InstanceOverride *over = i < _overrides.size() ? &_overrides[i] : nullptr;
    const unsigned rayVisibility = over && over->rayVisibility ? *over->rayVisibility : _props.rayVisibility;
    const HoldoutMode holdout = over && over->holdout ? *over->holdout : _props.holdout;
    const GfVec3f &color = over && over->color ? *over->color : _color;
    object->set_visibility(visible ? rayVisibility : 0u);
    // Karma 22 gives a matte the beauty and the shadow AOV of a Background holdout (measured, M09_holdout_matte): with a shadow
    // AOV bound a matte is a shadow catcher, otherwise the cheaper holdout (the same beauty, no path split)
    const bool matteCatcher = holdout == HoldoutMode::Matte && _session->wantsShadowCatcherAov();
    object->set_use_holdout(holdout == HoldoutMode::Matte && !matteCatcher);
    object->set_max_diffuse_bounce(_props.maxDiffuse);
    object->set_max_glossy_bounce(_props.maxGlossy);
    object->set_max_transmission_bounce(_props.maxTransmission);
    object->set_shadow_terminator_geometry_offset(_props.terminatorOffset);
    object->set_face_culling(_props.faceCulling);
    object->set_is_light_source(_props.lightSource);
    object->set_caustics(_props.caustics);
    object->set_is_shadow_catcher(holdout == HoldoutMode::ShadowCatcher || matteCatcher);
    // Karma's Background holdout is the plate: indirect rays see its albedo and the lights that illuminate holdouts (core patch 0040)
    object->set_is_background_holdout(holdout == HoldoutMode::ShadowCatcher);
    object->set_color(ccl::make_float3(color[0], color[1], color[2]));
    object->set_pass_id(_primId + 1);  // 0 is the background
    // what Cryptomatte hashes, as Karma does
    object->name = over && !over->name.empty() ? ccl::ustring(over->name) : ownName;
    object->set_asset_name(assetName);
    object->attributes.clear();
    if (over) {
      for (InstanceAttribute const &a : over->attributes) {
        const ccl::TypeDesc type = a.components == 1 ? ccl::TypeFloat :
                                   a.components == 2 ? ccl::TypeFloat2 :
                                   a.components == 3 ? ccl::TypeColor :
                                                       ccl::TypeFloat4;
        object->attributes.emplace_back(ccl::ustring(a.name), type, 1, a.value);
      }
    }
    if (_props.caustics == 1 || _props.caustics == 2) {
      // the object's own caustics switch, also for the materials' "light through without caustics" (material.cpp)
      static const float one = 1.f;
      object->attributes.emplace_back(_props.caustics == 1 ? kCausticsOn : kCausticsOff, ccl::TypeFloat, 1, &one);
    }
    if (wantsInstanceIds) {
      const float index = float(i);  // Karma's `instanceId` / `ray:hdinst`
      object->attributes.emplace_back(kInstance, ccl::TypeFloat, 1, &index);
    }
    if (!_colorAuthored && !(over && over->color)) {
      static const float white[3] = {1.f, 1.f, 1.f};
      object->attributes.emplace_back(kFallback, ccl::TypeColor, 1, white);
    }
    if (over && over->lightGroup) {
      object->set_lightgroup(ccl::ustring(over->lightGroup->empty() && _session->wantsGeometryEmission() ? std::string(kGeometryEmissionGroup) :
                                                                                                        *over->lightGroup));
    }
    else {
      object->set_lightgroup(ownGroup);
    }
    if (primBlur || instanceBlur) {
      // The motion steps span the shutter; the middle one is the object's own transform
      instanceTransforms.clear();
      if (instanceBlur) {
        for (VtMatrix4dArray const &sample : _instanceMotion.values) {
          instanceTransforms.push_back(convertTransform(sample[i]));
        }
      }
      std::vector<ccl::Transform> transforms;
      for (float t : times) {
        const ccl::Transform prim = primBlur ? interpolateTransform(primTimes, primTransforms, t) : primFrame;
        ccl::Transform instance = ccl::transform_identity();
        if (instanceBlur) {
          instance = interpolateTransform(_instanceMotion.times, instanceTransforms, t);
        }
        else if (_instanced) {
          instance = convertTransform(_instanceTransforms[i]);
        }
        transforms.push_back(unit * instance * prim);
      }
      ccl::array<ccl::Transform> steps = resampleTransforms(
          times, transforms, open, close, alignedStepCount(times, open, close, motionStepCount(transforms.size())),
          motion.linear);
      if (wantsVelocity && steps.size() > 1) {
        // Karma's `velocity`: how far the point under the pixel moves over the shutter (world space; Cycles' units are
        // metres, the AOV is read in stage units). For a rigid object that is (Dlast - Dfirst) * P, D being the map from
        // the pose at the frame to the pose at a step: the three rows (matrix, translation) are object attributes and the
        // material's AOV Output node applies them to the hit position
        ccl::Transform const &first = steps[0], &last = steps[steps.size() - 1];
        const ccl::Transform inverse = ccl::transform_inverse(steps[steps.size() / 2]);
        const ccl::Transform dFirst = first * inverse, dLast = last * inverse;
        const ccl::float4 rows[3] = {dLast.x - dFirst.x, dLast.y - dFirst.y, dLast.z - dFirst.z};
        for (int r = 0; r < 3; r++) {
          object->attributes.emplace_back(kVelocity[r], ccl::TypeFloat4, 1, &rows[r]);
        }
      }
      object->set_tfm(steps[steps.size() / 2]);
      object->set_motion(steps);
    }
    else {
      if (wantsVelocity) {
        // An object that stands still has no velocity (a missing attribute would not read as zero)
        const ccl::float4 zero = ccl::zero_float4();
        for (ccl::ustring const &name : kVelocity) {
          object->attributes.emplace_back(name, ccl::TypeFloat4, 1, &zero);
        }
      }
      object->set_tfm(unit * convertTransform(_instanced ? _localToWorld * _instanceTransforms[i] :
                                                           _localToWorld));
      ccl::array<ccl::Transform> none;
      object->set_motion(none);
    }
    object->set_receiver_light_set(_lightSet);
    object->set_blocker_shadow_set(_shadowSet);
    object->tag_update(scene);
  }
}

PXR_NAMESPACE_CLOSE_SCOPE
