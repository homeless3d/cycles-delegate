# Integration with Houdini's native nodes (the Karma workflow)

Goal: choosing **Cycles** in Solaris should feel like choosing Karma. Render settings appear on the Render Settings
LOP, per-light properties on the Light LOP, per-object properties on geometry (Edit Properties / Mesh LOPs), camera
properties on the Camera LOP, product / AOV properties on the Render Product and Render Var LOPs, viewport options in the
viewport's display options. This page records how Karma does it (read from the Houdini 21 install, not from
documentation), what we verified experimentally, what Cycles already has, and the rule every new feature follows.

## How Karma is wired

There is no registration API. `loputils.addRendererParmFolders(node, group)` (in `$HFS/houdini/python3.11libs`,
`python3.13libs` in 22) is called by the OnCreated scripts of the LOPs. For every renderer in
`hou.lop.availableRendererNames()` it loads `soho/parameters/<RendererName>_<Group>.ds` along `HOUDINI_SOHO_PATH`
and adds the file's parameters as a folder named after the file's `label`:

| Group file | LOP that shows it | Karma's file has about |
|---|---|---|
| `_Global.ds` | Render Settings | 180 parameters (sampling, limits, image, path tracing, volumes, ...) |
| `_Light.ds` | Light (and light-like) LOPs | 17 |
| `_Geometry.ds` | Edit Properties / geometry LOPs | 90, grouped Motion Blur, Sampling, Limits, Shading, Light, Geometry, Dicing, Outline ... |
| `_Camera.ds` | Camera | 7 |
| `_Product.ds`, `_Aov.ds` | Render Product, Render Var | 4 and 8 |
| `_Viewport.ds` | Viewport display options | a handful |

Each setting is a *value* parameter plus a `..._control` menu (Do Nothing / Set or Create / Block); the attribute is
authored only when the control is not "Do Nothing". The value parameter's name is the USD attribute name run through
`hou.text.encodeParm`, and its tags carry the USD type (`usdvaluetype`). The attribute naming convention is what
makes the values reach the renderer:

| Where | Attribute pattern in Karma | How it reaches a Hydra delegate (**verified here**) |
|---|---|---|
| Render Settings prim | `karma:global:*` (+ some `karma:object:*` defaults) | `SetRenderSetting(name, value)`, name as authored |
| Lights | `inputs:karma:light:*` | `GetLightParamValue(id, "inputs:karma:light:x")`: the **full** authored name (an attribute without the `inputs:` prefix arrives under its own name) |
| Geometry | `primvars:karma:object:*`, plain constant primvars, no API schema | a primvar named `karma:object:x` (prefix `primvars:` dropped), read with `GetPrimvarDescriptors` / `Get(id, "karma:object:x")`. A custom attribute that is **not** a primvar is **not delivered** |
| Cameras | `karma:camera:*` | camera params / `GetCameraParamValue` |
| Product / Var | `karma:*` under the product / var prim | settings of the product / render var |

The experiment behind the light and geometry rows: a scene with `float inputs:cycles:light:probe` and `float
cycles:light:probe2` on a sphere light, and `float primvars:cycles:object:probe` and `float cycles:object:probe2` on a
mesh, rendered through a temporary build that printed what `GetLightParamValue`, `GetPrimvarDescriptors` and `Get`
returned (Houdini 21). Only the forms in the table above arrived.

Karma's files also name a USD API schema for some groups (`KarmaRenderSettingsAPI`, `KarmaLightAPI`, ...). Those come
from the `usdKarma` schema plugin and only add `apiSchemas` metadata; delivery works without them (Karma's geometry
properties have none). We do not ship a schema plugin.

## What Cycles has today

- `HdHouCyclesPlugin_Global.ds` (Render Settings LOP, folder **Cycles**, shared by Cycles CPU and Cycles GPU),
  and one `_Viewport.ds` for each of the two, `HdHouCyclesPlugin_Viewport.ds` and `HdHouCyclesGPUPlugin_Viewport.ds`
  (samples and device in the viewport display options), generated from `src/houdini/settings.json` by `tools/gen_settings_ds.py`.
  It now covers every setting the delegate reads from the Render Settings prim: sampling (adaptive, threshold,
  min samples, time limit, seed), light paths (six bounce limits, clamps, caustics, filter glossy), image (pixel
  filter and width), device, and the M6 panoramic camera options. See [render_settings.md](render_settings.md) and
  [render_settings_ui.md](render_settings_ui.md).
- The delegate also reads Karma's own setting names as aliases (`karma:global:pixelfilter`, `karma:object:diffuselimit`,
  ...), so values authored in Karma's folder still drive Cycles. Priorities are in `render_settings.md`.
- Checked headlessly with `tests/run_ui_test.sh` on 21 and 22 (the folder exists, the names are the encoded
  attribute names, a Set-or-Create value authors the right USD type). **Not checked: how it looks in the Solaris GUI.**
- M7 added `HdHouCyclesPlugin_Aov.ds` (Render Var LOP: Cryptomatte overlap and manifest file), `_Light.ds` (Light LOPs: light
  group) and `_Geometry.ds` (Render Geometry Settings LOP: light group of emissive geometry); `tools/gen_settings_ds.py`
  writes one file for every group of `settings.json` that has settings, and `tests/run_ui_test.sh` finds the Cycles folder on
  the `rendervar`, `light` and `rendergeometrysettings` LOPs and authors a value on the render var. Also the denoise settings
  in the Global folder.
- Missing: `_Camera.ds` (the camera options are read from the Render Settings prim) and `_Product.ds`: no Cycles setting lives
  on a render product, husk writes the files. Geometry properties appear on the **Render Geometry Settings** LOP, not on Edit
  Properties.

## M9: shadow catcher, visibility, curves

Added to the **Render Geometry Settings** LOP (folder **Cycles**) and to the Render Settings LOP, all declared in
`src/houdini/settings.json`:

| Group, category | Attribute | Type, default | Karma alias read by the delegate |
|---|---|---|---|
| Geometry, Shading | `primvars:cycles:object:holdout_mode` | menu `none`, `matte`, `shadow_catcher`; `none` | `primvars:karma:object:holdoutmode` (int 0, 1, 2) |
| Geometry, Shading | `primvars:cycles:object:rendervisibility` | string, `*`, with Karma's menu (`menureplace`: the field stays editable) | `primvars:karma:object:rendervisibility` |
| Geometry, Geometry | `primvars:cycles:object:width_scale` | float, 1 | `primvars:karma:object:width_scale` |
| Geometry, Geometry | `primvars:cycles:object:curve_basis` | menu `default`, `linear`, `bezier`, `bspline`, `catmullRom`; `default` | `primvars:karma:object:curve_basis` (int 0 to 4 in that order) |
| Geometry, Geometry | `primvars:cycles:object:curve_samples` | int, 0 (automatic) | none |
| Global, Image | `cycles:shadow_catcher_alpha` | toggle, off | none |
| Global, Shading | `cycles:match_karma_default_shader` | toggle Match Karma Default Shader; on | none (Karma has only its own) |

- The Cycles name wins when both are authored. All are constant primvars, so they inherit down the hierarchy and
  through instancers.
- **The native LOPs need no Cycles UI.** The Karma Shadow Catcher LOP and the Background Plate LOP author
  `primvars:karma:object:holdoutmode` and `rendervisibility`, which are read as aliases (`M09_shadow_catcher_lop`,
  `M09_background_plate`). The Background Plate's image is composited by Karma's IPR filter, so it does not appear
  with Cycles.
- Per-instance values need no UI either: they come from the geometry (a PointInstancer's primvars, or the
  attributes of the packed points through SOP Import). `primvars:karma:object:instance_vblur` (Instance Velocity
  Blur) is read as Karma's own name from the instancer and has no Cycles entry.
- **Illuminate Background Holdout** (`inputs:karma:light:illumbackground`, alias `inputs:cycles:light:illuminate_holdouts`,
  Light > Cycles > Light) is done with core patch 0040 (`M09_illuminate_holdouts`). Measured on a Background holdout
  (holdout mode 2) in Karma 21 and 22: the light's shadow leaves the shadow AOV, and reflections and bounces see the
  holdout as its plate (its diffuse albedo, unlit) plus the light of the lights that have the toggle on. An earlier
  measurement that found the inverse effect did not reproduce on holdout mode 2; the first UI entry had been removed
  then and is back.
- `karma:object:*` on the RenderSettings prim (Karma's default geometry settings, its Karma tab) is every object's
  fallback, and `karma:global:overrideobject` (or the Cycles tab's `cycles:override_object`) makes the names it matches an
  override, as in Karma (measured; M9_notes_settings.md). `rendervisibility` on that prim
  does nothing in Karma and is not read.
- `string` entries with a `menu` list are written with `menureplace` by `tools/gen_settings_ds.py` (the menu replaces
  the text); a type `menu` is a fixed list.

## The rule for every new feature

1. A Cycles-specific parameter gets an attribute name by prefix: `cycles:...` on the Render Settings prim and cameras,
   `inputs:cycles:light:...` on lights, `primvars:cycles:object:...` on geometry (**primvars, or it will not arrive**),
   `cycles:...` on products and render vars.
2. The delegate reads exactly that name, and, when Karma has an equivalent property, also reads Karma's name as a
   lower-priority alias (as already done for settings), so scenes lit and set up for Karma keep working.
3. The parameter is declared in `src/houdini/settings.json` (group `Global`, and `Light`, `Geometry`, `Camera`,
   `Product`, `Aov` once the generator supports them), `python3 tools/gen_settings_ds.py` regenerates the `.ds` files, and
   `tests/run_ui_test.sh` checks the UI/delegate names agree. A feature without a UI entry is not done.
4. Stock USD / Houdini parameters (UsdLux intensity, exposure, color temperature, shaping, camera fStop and focus
   distance, `visibility`, purposes, ...) are never duplicated in the Cycles folder: the delegate reads them directly.

## Planned properties (inventory against Karma's folders)

| Group | Karma has (examples) | Cycles equivalent | Milestone |
|---|---|---|---|
| Light | Contributes to Caustics, Single Sided, Render Light Geometry, Spread, Contributions, Flip Rectangle Light Texture, Maximum HDRI Size, LPE Tag (done: `inputs:cycles:light:use_caustics`, `single_sided`, `use_camera`, `spread`, `use_diffuse` / `use_glossy` / `use_transmission` / `use_scatter`, `rect_texture_flip`, `sky_model` (Karma / Nishita sky atmosphere, Cycles only), `map_resolution`, `use_mis`, `max_bounces`, `lightgroup`); MIS Bias, Portal MIS bias, Sampling Mode / Quality, Equiangular, Light Shader, Active Radius, Point Light Radius, Illuminate Background Holdout (no safe Cycles mapping, measured: `Light::is_shadow_catcher` has the inverse effect, see M9 below; not read, no UI entry) | `use_caustics`, `use_mis`, `max_bounces`, `use_diffuse` ..., `spread`, `map_resolution`, `lightgroup` | M3, M7 |
| Geometry: Motion Blur | Enable Motion Blur, time samples, velocity blur style | per-object `motion_blur` (already global in M6) | M6 leftovers |
| Geometry: Shading | Holdout Mode, Render Visibility (done in M9: `primvars:cycles:object:holdout_mode`, `rendervisibility`); Opacity, Dielectric Priority, Enable Caustics, Custom Tracesets | `is_holdout`, `is_shadow_catcher`, per-ray visibility flags (done); `is_caustics_caster/receiver` (not read) | M9 |
| Geometry: Geometry | Render Curves As, Render Points As (done as `karma:object:curve_style` / `point_style`, no Cycles name), Width Scale, Curve Basis (done in M9: `primvars:cycles:object:width_scale`, `curve_basis`; plus `curve_samples`, no Karma name), Cull Backface | hair shape, point shape (discs / spheres), width scale | M2, M9 |
| Geometry: Dicing | Dicing Quality, True Displacements | `subd_dicing_rate`, displacement method | M4 displacement |
| Geometry: Sampling / Limits | per-object quality and bounce limits | global only in Cycles (documented) | M8 (done as global) |
| Geometry: Uniform Volume, Volume (quality) | Uniform Volume, samples; Volume Step Rate, Quality, Filter, Velocity Blur Scale | `primvars:cycles:object:volume_step_rate`, `volume_sampling_method`, `volume_interpolation_method`, `homogeneous_volume` (done; Karma names read as aliases; shadow step rate, sampling field, filter width, uniform samples, lattice quality not read) | M5 |
| Camera | Lens Material, Screen Window, Tint | `cycles:camera:*` lenses (M6, done), screen window | M6 |
| Product / Aov | Cryptomatte, Dithering, Utility Path Expression | cryptomatte, lightgroups, LPE passes | M7 |

Karma's Outline group (contour shader) and texture-baking group have no Cycles equivalent and are marked `n/a`.

## Cycles shader nodes (M4b)

Not render settings but material nodes: `otls/HdHouCycles.hda` (89 shader VOPs, render mask `cycles`) and `toolbar/HdHouCycles.shelf`
("Cycles Material Builder"). The mechanism, measured on Houdini 21 and 22: a shader VOP's *render mask* is the render context of the
terminal it feeds (`outputs:cycles:surface`), its *vopnet mask* is matched by the builder subnet's `tabmenumask` (Karma's and
MaterialX's builders do not list Cycles nodes and the reverse), its shader name is the USD `info:id` (`cycles:principled_bsdf`) and the VOP type
of the output picks the terminal (`surface`, `volume`, `displacement`). Details and findings in
milestones/M4b_cycles_native_shaders.md; regenerate with `tools/gen_cycles_nodes.sh`. The Solaris
GUI (Tab menu, builder tool) was only checked headless, like the render settings UI.
