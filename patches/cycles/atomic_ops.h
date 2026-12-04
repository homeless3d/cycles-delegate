/* SPDX-FileCopyrightText: 2025 Hou_CyclesDelegate contributors
 *
 * SPDX-License-Identifier: Apache-2.0 */

/* Replacement for Cycles' `third_party/atomic/atomic_ops.h` (CPU path of `src/util/atomic.h`).
 *
 * Original implementation, written from the documented semantics only. It provides exactly the
 * functions Cycles 4.4.0 calls on the host, implemented with the GCC/Clang `__atomic` builtins
 * (Cycles builds as C++17, where `std::atomic_ref` is not available). Names and semantics:
 *
 *  - `*_and_fetch_*`  : atomically modify and return the NEW value.
 *  - `fetch_and_*`    : atomically modify and return the OLD value.
 *  - `cas_float`      : returns the value found at the address (equals `old` on success).
 *
 * All operations are sequentially consistent, like the code they replace.
 */

#pragma once

#include <cassert> /* Cycles code (util/stats.h) relies on this being pulled in by the atomics header. */
#include <cstddef>
#include <cstdint>
#include <cstring>

#if !defined(__GNUC__) && !defined(__clang__)
#  error "atomic_ops.h: only GCC/Clang `__atomic` builtins are supported"
#endif

#define ATOMIC_INLINE static inline

ATOMIC_INLINE size_t atomic_add_and_fetch_z(size_t *p, size_t x)
{
  return __atomic_add_fetch(p, x, __ATOMIC_SEQ_CST);
}

ATOMIC_INLINE size_t atomic_sub_and_fetch_z(size_t *p, size_t x)
{
  return __atomic_sub_fetch(p, x, __ATOMIC_SEQ_CST);
}

/* Raises `*p` to `x` if it is smaller; returns the previous value of `*p`. */
ATOMIC_INLINE size_t atomic_fetch_and_update_max_z(size_t *p, size_t x)
{
  size_t seen = __atomic_load_n(p, __ATOMIC_SEQ_CST);
  while (seen < x &&
         !__atomic_compare_exchange_n(p, &seen, x, false, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST))
  {
    /* `seen` was refreshed by the failed exchange; retry while still smaller. */
  }
  return seen;
}

ATOMIC_INLINE unsigned int atomic_add_and_fetch_u(unsigned int *p, unsigned int x)
{
  return __atomic_add_fetch(p, x, __ATOMIC_SEQ_CST);
}

ATOMIC_INLINE uint32_t atomic_fetch_and_add_uint32(uint32_t *p, uint32_t x)
{
  return __atomic_fetch_add(p, x, __ATOMIC_SEQ_CST);
}

ATOMIC_INLINE uint32_t atomic_fetch_and_sub_uint32(uint32_t *p, uint32_t x)
{
  return __atomic_fetch_sub(p, x, __ATOMIC_SEQ_CST);
}

ATOMIC_INLINE uint32_t atomic_fetch_and_or_uint32(uint32_t *p, uint32_t x)
{
  return __atomic_fetch_or(p, x, __ATOMIC_SEQ_CST);
}

/* Floats have no native atomic arithmetic: operate on the bit pattern with a compare-exchange
 * loop. The comparison is bitwise, so -0.0f and NaN payloads are handled exactly. */
ATOMIC_INLINE float atomic_cas_float(float *v, float old, float _new)
{
  static_assert(sizeof(float) == sizeof(uint32_t), "float must be 32 bit");
  uint32_t expected, desired;
  std::memcpy(&expected, &old, sizeof(expected));
  std::memcpy(&desired, &_new, sizeof(desired));
  __atomic_compare_exchange_n(reinterpret_cast<uint32_t *>(v),
                              &expected,
                              desired,
                              false,
                              __ATOMIC_SEQ_CST,
                              __ATOMIC_SEQ_CST);
  float found;
  std::memcpy(&found, &expected, sizeof(found));
  return found;
}

/* Returns the NEW value. */
ATOMIC_INLINE float atomic_add_and_fetch_fl(float *p, const float x)
{
  uint32_t *bits = reinterpret_cast<uint32_t *>(p);
  uint32_t seen = __atomic_load_n(bits, __ATOMIC_SEQ_CST);
  float sum;
  for (;;) {
    float cur;
    std::memcpy(&cur, &seen, sizeof(cur));
    sum = cur + x;
    uint32_t desired;
    std::memcpy(&desired, &sum, sizeof(desired));
    if (__atomic_compare_exchange_n(bits, &seen, desired, true, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST))
    {
      return sum;
    }
  }
}
