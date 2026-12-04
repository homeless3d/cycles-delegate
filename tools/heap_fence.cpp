// Guard-page allocator for chasing heap corruption in husk (see tests/run_fenced.sh).
//
// Houdini allocates with tcmalloc, which only fails much later and elsewhere (a crash in
// tcmalloc::SLL_Next with some other function's stack) when something writes outside a block or into a
// freed one. Preloaded, this library gives every allocation of FENCE_MIN bytes or more (default 1024)
// its own pages, ends it at a PROT_NONE guard page and makes it PROT_NONE when it is freed, without
// ever reusing the address: an overflow or a use after free then faults on the offending instruction.
// Smaller allocations and pointers it does not own go to tcmalloc (glibc without it).
//
//   g++ -O1 -g -shared -fPIC -std=c++17 -o heap_fence.so tools/heap_fence.cpp
#define _GNU_SOURCE 1
#include <dlfcn.h>
#include <atomic>
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <new>
#include <sys/mman.h>
#include <unistd.h>

extern "C" {
void *tc_malloc(size_t) __attribute__((weak));
void tc_free(void *) __attribute__((weak));
void *tc_realloc(void *, size_t) __attribute__((weak));
void *tc_calloc(size_t, size_t) __attribute__((weak));
void *tc_memalign(size_t, size_t) __attribute__((weak));
void *__libc_malloc(size_t);
void __libc_free(void *);
void *__libc_realloc(void *, size_t);
void *__libc_calloc(size_t, size_t);
void *__libc_memalign(size_t, size_t);
}

namespace {
constexpr size_t PAGE = 4096;
constexpr size_t REGION = size_t(1) << 38;  // 256 GB of address space
char *base = nullptr;
std::atomic<size_t> bump{0};
std::atomic<int> state{0};
size_t minSize = 1024;

struct Header {
  size_t size;
  char *start;
  size_t dataBytes;
  size_t pad;
};

void init()
{
  if (state.load() == 2) return;
  int expected = 0;
  if (state.compare_exchange_strong(expected, 1)) {
    void *p = mmap(nullptr, REGION, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    base = p == MAP_FAILED ? nullptr : static_cast<char *>(p);
    if (const char *s = getenv("FENCE_MIN")) minSize = strtoul(s, nullptr, 10);
    state.store(2);
  }
  while (state.load() != 2) {
  }
}

inline bool mine(void *p)
{
  return base && static_cast<char *>(p) >= base && static_cast<char *>(p) < base + REGION;
}
inline Header *hdr(void *p) { return reinterpret_cast<Header *>(static_cast<char *>(p) - sizeof(Header)); }

inline void *fMalloc(size_t n) { return tc_malloc ? tc_malloc(n) : __libc_malloc(n); }
inline void fFree(void *p) { if (tc_free) tc_free(p); else __libc_free(p); }
inline void *fRealloc(void *p, size_t n) { return tc_realloc ? tc_realloc(p, n) : __libc_realloc(p, n); }
inline void *fMemalign(size_t a, size_t n) { return tc_memalign ? tc_memalign(a, n) : __libc_memalign(a, n); }

void *fenced(size_t size, size_t align)
{
  if (align < 16) align = 16;
  const size_t dataPages = (size + sizeof(Header) + align + PAGE - 1) / PAGE;
  const size_t total = (dataPages + 1) * PAGE;
  const size_t at = bump.fetch_add(total);
  if (at + total > REGION) return nullptr;
  char *start = base + at;
  if (mprotect(start, dataPages * PAGE, PROT_READ | PROT_WRITE) != 0) return nullptr;
  char *end = start + dataPages * PAGE;
  char *user = reinterpret_cast<char *>(reinterpret_cast<uintptr_t>(end - size) & ~(align - 1));
  *hdr(user) = Header{size, start, dataPages * PAGE, 0};
  return user;
}

void *allocate(size_t size, size_t align)
{
  init();
  if (base && size >= minSize) {
    if (void *p = fenced(size, align)) return p;
  }
  return align <= 16 ? fMalloc(size) : fMemalign(align, size);
}

void release(void *p)
{
  if (!p) return;
  if (!mine(p)) { fFree(p); return; }
  Header h = *hdr(p);
  mprotect(h.start, h.dataBytes, PROT_NONE);  // any later access faults; the address is never reused
  madvise(h.start, h.dataBytes, MADV_DONTNEED);
}
}  // namespace

extern "C" {
void *malloc(size_t n) { return allocate(n, 16); }
void free(void *p) { release(p); }
void *calloc(size_t a, size_t b)
{
  const size_t n = a * b;
  if (b && n / b != a) return nullptr;
  void *p = allocate(n, 16);
  if (p) memset(p, 0, n);
  return p;
}
void *realloc(void *p, size_t n)
{
  if (!p) return allocate(n, 16);
  if (!mine(p)) {
    return fRealloc(p, n);
  }
  if (n == 0) { release(p); return nullptr; }
  void *q = allocate(n, 16);
  if (!q) return nullptr;
  const size_t old = hdr(p)->size;
  memcpy(q, p, old < n ? old : n);
  release(p);
  return q;
}
void *memalign(size_t a, size_t n) { return allocate(n, a); }
void *aligned_alloc(size_t a, size_t n) { return allocate(n, a); }
int posix_memalign(void **out, size_t a, size_t n)
{
  void *p = allocate(n, a);
  if (!p) return ENOMEM;
  *out = p;
  return 0;
}
void *valloc(size_t n) { return allocate(n, PAGE); }
void *pvalloc(size_t n) { return allocate((n + PAGE - 1) & ~(PAGE - 1), PAGE); }
size_t malloc_usable_size(void *p)
{
  if (!p) return 0;
  if (mine(p)) return hdr(p)->size;
  static auto next = reinterpret_cast<size_t (*)(void *)>(dlsym(RTLD_NEXT, "malloc_usable_size"));
  return next ? next(p) : 0;  // what the next allocator (tcmalloc, glibc) makes of a pointer it owns
}
}

void *operator new(size_t n) { void *p = allocate(n, 16); if (!p) throw std::bad_alloc(); return p; }
void *operator new[](size_t n) { void *p = allocate(n, 16); if (!p) throw std::bad_alloc(); return p; }
void *operator new(size_t n, std::nothrow_t const &) noexcept { return allocate(n, 16); }
void *operator new[](size_t n, std::nothrow_t const &) noexcept { return allocate(n, 16); }
void *operator new(size_t n, std::align_val_t a) { void *p = allocate(n, size_t(a)); if (!p) throw std::bad_alloc(); return p; }
void *operator new[](size_t n, std::align_val_t a) { void *p = allocate(n, size_t(a)); if (!p) throw std::bad_alloc(); return p; }
void operator delete(void *p) noexcept { release(p); }
void operator delete[](void *p) noexcept { release(p); }
void operator delete(void *p, size_t) noexcept { release(p); }
void operator delete[](void *p, size_t) noexcept { release(p); }
void operator delete(void *p, std::align_val_t) noexcept { release(p); }
void operator delete[](void *p, std::align_val_t) noexcept { release(p); }
void operator delete(void *p, size_t, std::align_val_t) noexcept { release(p); }
void operator delete[](void *p, size_t, std::align_val_t) noexcept { release(p); }
void operator delete(void *p, std::nothrow_t const &) noexcept { release(p); }
void operator delete[](void *p, std::nothrow_t const &) noexcept { release(p); }
