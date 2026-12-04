"""Helpers that write the render product / render var blocks of the M07 test scenes.

The vars are authored like Houdini's Karma Render Settings LOP does (husk names them with
`driver:parameters:aov:name`, takes the buffer precision from `driver:parameters:aov:format`)."""

# name -> (dataType, precision, sourceType, sourceName)
VARS = {
    "C": ("color4f", "color4h", "lpe", "C.*[LO]"),
    "depth": ("float", "float", "raw", "ray:hitPz"),
    "P": ("point3f", "point3f", "raw", "ray:hitP"),
    "N": ("normal3f", "normal3f", "raw", "ray:hitN"),
    "UV": ("float3", "half3", "raw", "ray:hituv"),
    "primid": ("int", "float", "raw", "ray:primid"),
    "element": ("int", "float", "raw", "ray:element"),
    "motionvectors": ("vector3f", "vector3h", "raw", "ray:motionvector"),
    "albedo": ("color3f", "color3h", "lpe", "CDA"),
    "AO": ("color3f", "color3h", "raw", "AO"),
    "primarysamples": ("int", "float", "intrinsic", "ray:pixelsamples"),
}


def render_var(name, data_type=None, precision=None, source_type=None, source_name=None, extra=""):
    d = VARS.get(name, (None,) * 4)
    data_type, precision = data_type or d[0], precision or d[1]
    source_type, source_name = source_type or d[2], source_name or d[3]
    return f'''    def RenderVar "{name}" (
        prepend apiSchemas = ["KarmaRenderVarAPI", "HuskRenderVarAPI"]
    )
    {{
        uniform token dataType = "{data_type}"
        custom token driver:parameters:aov:format = "{precision}"
        custom string driver:parameters:aov:name = "{name}"
        uniform string sourceName = "{source_name}"
        uniform token sourceType = "{source_type}"
{extra}    }}
'''


def render_block(product_name, var_names, settings="", product_extra="", var_blocks=None):
    """The `Render` scope: settings, one product with all vars, and the vars."""
    paths = ", ".join(f"</Render/{n}>" for n in var_names)
    out = f'''def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (32, 32)
        rel products = </Render/product>
{settings}    }}

    def RenderProduct "product"
    {{
        token productName = "{product_name}.exr"
        rel orderedVars = [{paths}]
{product_extra}    }}
'''
    for n in var_names:
        out += (var_blocks or {}).get(n) or render_var(n)
    return out + "}\n"
