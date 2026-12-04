/* SPDX-FileCopyrightText: 2026 Hou_CyclesDelegate contributors
 *
 * SPDX-License-Identifier: Apache-2.0 */

/* Replacement for Cycles' `third_party/sky/source/sky_float3.h`, the small vector type used by the Nishita
 * sky model (`sky_nishita.cpp`). Original code written from how the sky model uses it: a three component
 * float vector, the arithmetic it needs and a few math helpers. Installed by `tools/patch_cycles.sh`. */

#pragma once

#include <cmath>

#ifndef M_PI_F
#  define M_PI_F 3.14159265358979323846f
#endif
#ifndef M_PI_2_F
#  define M_PI_2_F 1.57079632679489661923f
#endif
#ifndef M_2PI_F
#  define M_2PI_F 6.28318530717958647692f
#endif

struct float3 {
  float x, y, z;

  float3() = default;
  explicit float3(float v) : x(v), y(v), z(v) {}
  explicit float3(int v) : x(float(v)), y(float(v)), z(float(v)) {}
  float3(float px, float py, float pz) : x(px), y(py), z(pz) {}
  float3(const float *p) : x(p[0]), y(p[1]), z(p[2]) {}
  float3(const float (*p)[3]) : x((*p)[0]), y((*p)[1]), z((*p)[2]) {}

  operator const float *() const { return &x; }
  operator float *() { return &x; }

  float3 &operator+=(const float3 &o)
  {
    x += o.x;
    y += o.y;
    z += o.z;
    return *this;
  }

  float length_squared() const { return x * x + y * y + z * z; }
  float length() const { return std::sqrt(length_squared()); }
};

inline float3 operator+(const float3 &a, const float3 &b)
{
  return float3(a.x + b.x, a.y + b.y, a.z + b.z);
}
inline float3 operator-(const float3 &a, const float3 &b)
{
  return float3(a.x - b.x, a.y - b.y, a.z - b.z);
}
inline float3 operator-(const float3 &a)
{
  return float3(-a.x, -a.y, -a.z);
}
inline float3 operator*(const float3 &a, const float3 &b)
{
  return float3(a.x * b.x, a.y * b.y, a.z * b.z);
}
inline float3 operator*(const float3 &a, float s)
{
  return float3(a.x * s, a.y * s, a.z * s);
}
inline float3 operator*(float s, const float3 &a)
{
  return a * s;
}

inline float sqr(float a)
{
  return a * a;
}
inline float3 make_float3(float x, float y, float z)
{
  return float3(x, y, z);
}
inline float dot(const float3 &a, const float3 &b)
{
  return a.x * b.x + a.y * b.y + a.z * b.z;
}
inline float len_squared(const float3 &a)
{
  return a.length_squared();
}
inline float len(const float3 &a)
{
  return a.length();
}
inline float distance(const float3 &a, const float3 &b)
{
  return (a - b).length();
}
inline float reduce_add(const float3 &a)
{
  return a.x + a.y + a.z;
}
