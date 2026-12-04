#pragma once

#include "util/transform.h"

#include <pxr/base/gf/matrix4d.h>

PXR_NAMESPACE_OPEN_SCOPE

/// USD matrices are row-vector (translation in the last row); Cycles transforms are
/// three float4 rows applied to column vectors.
inline ccl::Transform convertTransform(GfMatrix4d const &m)
{
  ccl::Transform t;
  t.x = ccl::make_float4(m[0][0], m[1][0], m[2][0], m[3][0]);
  t.y = ccl::make_float4(m[0][1], m[1][1], m[2][1], m[3][1]);
  t.z = ccl::make_float4(m[0][2], m[1][2], m[2][2], m[3][2]);
  return t;
}

PXR_NAMESPACE_CLOSE_SCOPE
