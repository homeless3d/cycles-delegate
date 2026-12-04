"""Plain-text USD helpers for the M05 volume test scenes (see tools/make_m5_volume_scenes.py): an
orthographic camera at z=10, an emissive backdrop at z=-5 (the only light, Karma's headlight is
switched off with a black distant light) and Volume prims or any extra prims."""
BACKDROP_MAT = '''        def Material "backdrop"
        {{
            token outputs:surface.connect = </World/Materials/backdrop/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0, 0, 0)
                color3f inputs:emissiveColor = {color}
                token outputs:surface
            }}
        }}
'''
BACKDROP_MESH = '''    def Mesh "backdrop" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-30, -30, -5), (30, -30, -5), (30, 30, -5), (-30, 30, -5)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/backdrop>
    }}
'''


def scene(volumes, mats, width_units=8, res=(64,32), extra='', backdrop=(1,1,1), light0=True, cam_z=10, samples=256, settings='', camera_extra=''):
    # volumes: list of (name, material_name or None, (x,y,z), vdb, [grids], extra_attrs)
    vols=''
    for name, mat, pos, vdb, grids, attrs in volumes:
        b = f'\n        rel material:binding = </World/Materials/{mat}>' if mat else ''
        api = '\n        prepend apiSchemas = ["MaterialBindingAPI"]' if mat else ''
        fl=''.join(f'\n        rel field:{g} = </World/{name}/{g}>' for g in grids)
        fa=''.join(f'''
        def OpenVDBAsset "{g}"
        {{
            asset filePath = @{vdb}@
            token fieldName = "{g}"
        }}''' for g in grids)
        vols+=f'''
    def Volume "{name}" ({api}
    )
    {{{b}{fl}{attrs}
        double3 xformOp:translate = {pos}
        uniform token[] xformOpOrder = ["xformOp:translate"]{fa}
    }}
'''
    backdrop_mat = '' if backdrop is None else BACKDROP_MAT.replace('{{','{').replace('}}','}').replace('{color}', str(backdrop))
    backdrop_mesh = '' if backdrop is None else BACKDROP_MESH.replace('{{','{').replace('}}','}')
    h=width_units*10; v=res[1]/res[0]*h
    return f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)
def Xform "World"
{{
    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = {h}
        float verticalAperture = {v}
        float focalLength = 50
        double3 xformOp:translate = (0, 0, {cam_z})
        uniform token[] xformOpOrder = ["xformOp:translate"]{camera_extra}
    }}
    {"def DistantLight \"dark\"" + chr(10) + "    {" + chr(10) + "        float inputs:intensity = 0" + chr(10) + "    }" if light0 else ""}
    def Scope "Materials"
    {{
{mats}
{backdrop_mat}
    }}
{backdrop_mesh}{vols}{extra}}}
def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int karma:global:pathtracedsamples = {samples}
        int karma:global:samplesperpixel = {samples}
        int samples = {samples}{settings}
        int2 resolution = ({res[0]}, {res[1]})
        rel products = </Render/product>
    }}
    def RenderProduct "product"
    {{
        token productName = "t.exr"
        rel orderedVars = </Render/color>
    }}
    def RenderVar "color"
    {{
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }}
}}
'''
def kmat(name, absorption=None, scattering=None, emission=None, anisotropy=None, nodes='', extra_inputs=''):
    """kma_volume material; coefficient args are '<path>' connection strings relative to the material (e.g. 'a.outputs:out')"""
    ins=''
    for k,v,t in (('absorption',absorption,'color3f'),('scattering',scattering,'color3f'),('emission',emission,'color3f')):
        if v: ins+=f'\n                {t} inputs:{k}.connect = </World/Materials/{name}/{v}>'
    return f'''
        def Material "{name}"
        {{
            token outputs:volume.connect = </World/Materials/{name}/vol.outputs:out>
            def Shader "vol"
            {{
                uniform token info:id = "kma_volume"{ins}{extra_inputs}
                token outputs:out
            }}{nodes}
        }}'''
def shader(name, mat, id_, body):
    return f'''
            def Shader "{name}"
            {{
                uniform token info:id = "{id_}"
{body}
            }}'''
def density_node(mat, grid='density', name='d'):
    return shader(name, mat, 'ND_geompropvalue_float', f'                string inputs:geomprop = "{grid}"\n                float outputs:out')
