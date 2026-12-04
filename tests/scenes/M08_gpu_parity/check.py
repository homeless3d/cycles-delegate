# hython check: the GPU devices give the image of the CPU over the features most likely to differ (textures, the sky atmosphere's computed image, curves, volumes
# with their dense grids, motion blur, depth of field, AOVs, SSS, denoising). Compared block by block, since their noise differs.
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import gpu
import variant

gpu.skip_without_gpu("M08_gpu_parity")
scenes = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SCENES = ["M03_dome", "M03_sky_atmosphere", "M03_sky_atmosphere_nishita", "M03_sky_atmosphere_dome", "M03_rect_texture", "M03_ies", "M02_curves", "M02_points", "M02_subdiv", "M02_native_instancing",
          "M04_preview_surface", "M04_mtlx_bsdf", "M04_sss", "M04_uv_texture", "M04_displacement", "M05_vdb_density",
          "M05_scene_fog", "M06_dof", "M06_motionblur_object", "M06_motionblur_deform", "M06_motionblur_lights", "M06_motionblur_light_distant", "M07_aov_basic", "M07_denoise",
          "M09_shadow_catcher", "M09_cull_backface", "M09_treat_as_lightsource"]
worst = []
for name in SCENES:
    d = os.path.join(scenes, name)
    results = {}
    for device in ["cpu"] + gpu.backends():
        os.environ["CYCLES_DEVICE"] = device
        os.environ["CYCLES_GPUS"] = "first"
        start = time.time()
        img, meta, out = variant.render(d, "", "gpu_" + device)
        results[device] = img
        assert device == "cpu" or device in meta["device"].lower() or "nvidia" in meta["device"].lower(), (name, device, meta["device"])
        print(f"{name}: {device} {time.time() - start:.1f} s on {meta['device']}")
    for device in gpu.backends():
        diff = gpu.difference(results["cpu"], results[device])
        worst.append((diff, name, device))
        print(f"{name}: {device} differs from the CPU by {diff:.3f}")
worst.sort(reverse=True)
print("worst:", worst[:5])
failed = [w for w in worst if w[0] > 0.1]
assert not failed, failed
print("M08_gpu_parity OK")
