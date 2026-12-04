# Render settings UI

See also [houdini_integration.md](houdini_integration.md) for how this fits Houdini's native nodes and the naming rule for lights, geometry and cameras.

How the delegate's settings appear in Houdini, how that is wired, and which names are wired today. Checked
headlessly with `hython` on Houdini 21.0 and 22.0 (`tests/run_ui_test.sh`); the Solaris GUI was not opened.

Every control, with its attribute, default and help text, is in the generated [settings_reference.md](settings_reference.md); the tables below say which source file reads each name.

## How Houdini finds the UI

Houdini has no registration step for it. When a Render Settings LOP is created its `OnCreated` script calls
`loputils.addRendererParmFolders(node, 'Global')` (`$HFS/houdini/python3.11libs/loputils.py`; `python3.13libs` in 22).
For every renderer in `hou.lop.availableRendererNames()` it looks along `HOUDINI_SOHO_PATH` (which follows
`HOUDINI_PATH`) for `soho/parameters/<RendererName>_Global.ds` and, if the file exists, adds its parameters as a
folder named after the file's `label`. The same function is called with other group names by the Camera, Light,
Geometry, Render Product and Render Var LOPs (`_Camera.ds`, `_Light.ds`, `_Geometry.ds`, `_Product.ds`, `_Aov.ds`);
Karma ships all of them (`$HFS/houdini/soho/parameters/BRAY_HdKarma_*.ds`). The renderer name is the key in
`UsdRenderers.json` (`HdHouCyclesPlugin`), so the files are:

| File (installed to `<prefix>/houdini/soho/parameters/`) | Where it shows |
|---|---|
| `HdHouCyclesPlugin_Global.ds` | **Cycles** folder on the Render Settings LOP |
| `HdHouCyclesPlugin_Viewport.ds` | Solaris viewport display options for Cycles CPU (same mechanism as `HdEmbreeRendererPlugin_Viewport.ds`). Not checked: it needs the GUI. |
| `HdHouCyclesGPUPlugin_Viewport.ds` | The same for Cycles GPU, with its own defaults. Not checked in the GUI either; `tests/run_ui_test.sh` reads the defaults from the file. |

### Two renderers, one Render Settings tab

Cycles CPU and Cycles GPU each have a key in `UsdRenderers.json` and a type in `plugInfo.json`, as `BRAY_HdKarma` and `BRAY_HdKarmaXPU` do. The viewport reads one `_Viewport.ds` per renderer, so each has its own defaults there. Which defaults: the `variants` of `settings.json`, see [gpu.md](gpu.md#cycles-cpu-and-cycles-gpu).

The Render Settings LOP has **one Cycles tab for both**, like Karma's one tab, and there cannot be two. `loputils.addDialogScriptFolder` skips a parameter the node already has, and a parameter's name is its USD attribute, so a `HdHouCyclesGPUPlugin_Global.ds` comes out as an empty tab (tried on Houdini 21). The tab shows Cycles CPU's values: `cycles:device` says `cpu` and `cycles:samples` 128, disabled until the control is *Set or Create*. With nothing set, the attribute is not authored and the renderer's own default applies. The help of those settings says what Cycles GPU uses. Setting the control writes the value shown, for either renderer.

Nodes created before the package was installed do not have the folder: use *Initialize Parameters > Rebuild
Renderer-Specific Parameters* on the node, or create a new one.

Every setting is two parameters, as in Karma's files: a value (`xn__cyclessamples_8wa`, the USD attribute name
`cycles:samples` run through `hou.text.encodeParm`) and a `..._control` menu (Do Nothing / Set or Create / Block).
The attribute is only written to the `RenderSettings` prim when the control is *Set or Create*; the values are
shown disabled until then.

## There is no separate HDA

The Render Settings LOP already is the "settings HDA": it builds the Cycles folder from the `.ds` file and writes
the attributes. A second "Cycles Render Settings" node would only duplicate the standard settings of that LOP
(resolution, camera, products, purposes, motion blur and depth-of-field switches, shutter), so none was made.
The stock parameters `disableMotionBlur`, `disableDepthOfField`, `instantaneousShutter`, the shutter range and
`includedPurposes` already reach the delegate (see [features.md](features.md)). If a shot-level preset node is wanted
later it can wrap a Render Settings LOP in an HDA that saves the Cycles folder.

## Wired names

The source of truth is `src/houdini/settings.json`; `tools/gen_settings_ds.py` turns it into the `.ds` files
(`--check` fails when the committed files are stale, and the CI workflow runs it). Attribute names are exactly
what the delegate receives in `SetRenderSetting`.

| Attribute | Type | Default | Read by the delegate | Notes |
|---|---|---|---|---|
| `cycles:samples` | int | 128 | `renderDelegate.cpp` (also viewport) | The delegate accepts `samples` too; the UI writes the namespaced one. |
| `threads` | int | 0 | `renderDelegate.cpp` | 0 = all cores. Read only when the session is created. |
| `cycles:camera:panorama_type` | string menu | none | `camera.cpp` | `equirectangular`, `fisheye_equidistant`, `fisheye_equisolid`, `mirrorball`, `cylindrical`. |
| `cycles:camera:fisheye_fov` | float | 180 | `camera.cpp` | Degrees. |
| `cycles:camera:fisheye_lens` | float | 10.5 | `camera.cpp` | mm. |
| `cycles:camera:latitude_min`, `latitude_max` | float | -90, 90 | `camera.cpp` | Degrees. |
| `cycles:camera:longitude_min`, `longitude_max` | float | -180, 180 | `camera.cpp` | Degrees. |
| `cycles:camera:blades`, `blades_rotation`, `aperture_ratio` | int, float, float | 0, 0, 1 | `camera.cpp` | Bokeh shape; read by the code but not covered by any test scene. |

Only `cycles:samples` is exposed in the viewport display options.

### M9 entries

| Attribute | Type | Default | Where | Read by the delegate | Notes |
|---|---|---|---|---|---|
| `cycles:shadow_catcher_alpha` | toggle | off | Render Settings LOP, Cycles folder, Image | `renderSettings.cpp` | Shadow of a shadow catcher in the alpha. |
| `cycles:override_object` | string | empty | Render Settings LOP, Cycles folder, Geometry | `objectDefaults.cpp` | Override Object Settings: pattern of property names whose `karma:object:*` default overrides every object's own; alias `karma:global:overrideobject` (the Cycles one wins). The defaults themselves are authored with Karma's names on the Karma tab. |
| `cycles:match_karma_default_shader` | toggle | on | Render Settings LOP, Cycles folder, Shading | `renderSettings.cpp`, `session.cpp` | Match Karma Default Shader: surface of prims without a material is Karma's (on) or Cycles' plain diffuse (off). |
| `primvars:cycles:object:holdout_mode` | menu | `none` | Render Geometry Settings LOP, Shading | `objectProps.cpp` | `none`, `matte`, `shadow_catcher`; alias `primvars:karma:object:holdoutmode` (int 0, 1, 2). |
| `primvars:cycles:object:rendervisibility` | string with menu | `*` | same, Shading | `objectProps.cpp` | Karma's expression grammar; alias `primvars:karma:object:rendervisibility`. |
| `primvars:cycles:object:width_scale` | float | 1 | same, Geometry | `curves.cpp`, `points.cpp` | Alias `primvars:karma:object:width_scale`. |
| `primvars:cycles:object:curve_basis` | menu | `default` | same, Geometry | `curves.cpp` | `default`, `linear`, `bezier`, `bspline`, `catmullRom`; alias `primvars:karma:object:curve_basis` (int 0 to 4). |
| `primvars:cycles:object:curve_samples` | int | 0 | same, Geometry | `curves.cpp` | 0 chooses 8 or 3 by the number of curves. No Karma name. |

- A `string` entry with a `menu` list is written by `tools/gen_settings_ds.py` with `menureplace`: the menu replaces the
  text and the field stays editable, like Karma's Render Visibility parameter. A type `menu` is a fixed list.
- `inputs:cycles:light:illuminate_holdouts` was added in S0, removed in S1 (no mapping then) and added back with core patch 0040
  in the M9 gap closing ([houdini_integration.md](houdini_integration.md)).
- `tests/ui/check_render_settings_ui.py` authors the new Geometry attributes on a sphere through a Render Geometry
  Settings LOP, checks that `rendervisibility` is a string parameter with a string-replace menu offering
  `primary|shadow`, and authors `cycles:shadow_catcher_alpha`. The existing loops check that every entry of
  `settings.json` has a parameter and a control.
- Attributes that need no UI because they come from the geometry: per-instance values and `karma:object:instance_vblur`
  (see [user_guide.md](user_guide.md)).

## Adding the M8 settings

Append one object per setting to `groups.Global.settings` in `src/houdini/settings.json` (`attr`, `label`,
`type` of `int`, `float`, `toggle`, `string` or `menu`, `default`, optional `range`, `menu`, `help`, `category`,
`viewport`), run `python3 tools/gen_settings_ds.py`, add the names to the table above, and run
`tests/run_ui_test.sh <HFS>` (it checks that every entry in the JSON has a parameter on the node; add an
authoring assertion for it in `tests/ui/check_render_settings_ui.py` if wanted). Rebuild or `cmake --install` so the
`.ds` files reach the install tree.

## What was checked, and what was not

Checked on Houdini 21.0 and 22.0 with `tests/ui/check_render_settings_ui.py`:

- the generated names equal `hou.text.encodeParm` for every setting;
- a Render Settings LOP created with the install on `HOUDINI_PATH` has a Cycles folder with all parameters;
- setting a control to *Set or Create* and a value authors the attribute on `/Render/rendersettings` with the right
  USD type (`int`, `string`, `float`), and an untouched setting is not authored;
- the USD Render ROP lists Cycles in its renderer menu (`hou.lop.availableRendererLabels()`).

Not checked, because it needs the GUI: how the folder looks, whether the viewport `.ds` shows up in the display
options, and whether editing a value flips its control to *Set or Create* by itself (Karma's files use the same
structure). Whether a husk render of a stage authored by the node picks the values up relies on the attribute
names being the ones the M6 scenes already author by hand.
