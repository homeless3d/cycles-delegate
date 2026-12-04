# Help pages for the Cycles native shader nodes

Houdini-style help for the 88 Cycles shader nodes the delegate exposes as VOPs ([cycles_native_nodes.md](../cycles_native_nodes.md),
[user guide](../user_guide.md#cycles-shader-nodes-native)): what each node does, every parameter (name as the delegate takes it, default,
menu values), inputs, outputs, differences from Karma, and a picture of the material on Houdini's shaderball.

The pages are **Houdini wiki markup** (`.txt`, the format of `$HFS/houdini/help/*.zip`), so they are plain text on GitHub; start with
[cycles/native_nodes.txt](cycles/native_nodes.txt).

| Path | What |
|---|---|
| `nodes/vop/cycles_<node>.txt` | One page per node (88). Houdini opens it for the node (F1 in the network editor, or the node's help button). |
| `cycles/native_nodes.txt` | Overview: how to use the nodes, conventions, the picture rig, an index of all nodes. |
| `cycles/native_shaders.txt`, `native_volumes.txt`, `native_textures.txt`, `native_inputs.txt` | One gallery per family: every picture with the values it was rendered with. |
| `images/cycles/*.jpg` | The 54 shaderball pictures (384 x 384 JPEG, about 15 KB each). |

## How they ship

`CMakeLists.txt` installs `nodes/`, `cycles/` and `images/` into `<install>/houdini/help/`; `tools/make_rpm.sh` copies the whole `houdini/` tree, so the
RPMs contain them. Houdini overlays every `$HOUDINI_PATH/help` directory on its own help (`houdinihelp.hstores.HoudiniPathStore`), and the delegate's
package puts `<install>/houdini` on `HOUDINI_PATH`, so no setting is needed. Checked with Houdini 21's `hython`: the store finds
`/nodes/vop/cycles_toon_bsdf.txt`, `/cycles/native_nodes.txt` and `/images/cycles/*.jpg`, and Houdini's own wiki parser (`bookish`) reads all the pages.
**Not checked: how they look in the help browser** (no GUI session here).

## Regenerating

Everything here except this file is generated; edit the data, not the pages.

| File | Holds |
|---|---|
| `tools/cycles_help_spec.py` | The materials of the pictures: nodes and input values, exactly what the delegate takes. |
| `tools/cycles_help_text.py` | What each node and each parameter means, the Karma notes, which pictures belong to which node. |
| `tools/cycles_help_scene.py` | The USD scene of a picture: the shaderball referenced from `$HFS/houdini/usd/assets/shaderball/shaderball.usd`, its `PreviewSurface` mesh bound to the material, the dome (an HDRI shipped with Houdini) plus one distant light, the camera. |
| `tools/make_cycles_help_images.py` | Renders the pictures with `husk --renderer HdHouCyclesPlugin` (3x supersampled, denoised, box filtered down over a gray background). |
| `tools/make_cycles_help_pages.py` | Writes the pages from the HDA (labels, folders, defaults, menus), the registry and the two data files. |

```bash
# pictures (hours on a busy machine: about 1 to 2 minutes each at nice 19); needs the delegate installed in install/hfs<N>
cd /opt/hfs22.0 && source houdini_setup && cd - && hython tools/make_cycles_help_images.py --hfs /opt/hfs22.0 [--only principled_metal ...]
# pages
cd /opt/hfs21.0 && source houdini_setup && cd - && hython tools/make_cycles_help_pages.py --rendered-with "Houdini 22.0"
```

Notes:

- husk is started from a clean shell: launched with the environment of a running `hython` it crashed at start. Houdini 22 segfaults
  at start from time to time (h22_issues.md); the script retries three times.
- **Rendered with Houdini 21** (husk 21.0, delegate in `install/hfs21`). Houdini 22 crashed husk and hython 22 a few seconds after start for most of the
  session (h22_issues.md), so the pictures were not rendered with 22. The same scene (shaderball referenced from `$HFS/houdini/usd/assets/`, material, dome, distant light,
  camera) did render once with husk 22 on an early test frame, and the shaderball's geometry (meshes, point and face counts, materials) is identical in 21 and 22;
  only the bytes of `payload.usdc` differ. Re-run the script with `--hfs /opt/hfs22.0` when Houdini 22 starts reliably.
- The pictures use `specular_ior_level` 0.5 and set other values explicitly; the node defaults are the Cycles core's (see the overview page).
- Two shaders, Principled Hair BSDF and Hair BSDF, are shown on the shaderball's surface, which has no strands: the caption says so.
- Not rendered: Holdout (the ball would vanish), Ambient Occlusion (white everywhere on the shaderball, see its page), Wireframe (white on the subdivided ball), Ray Portal BSDF (no portal geometry in the delegate), Sky / Environment / IES / Point Density textures, Displacement
  nodes (no render scene in the tests), and the plain math / converter nodes, which have no picture of their own.
