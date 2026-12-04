# Hou_CyclesDelegate

A Hydra render delegate that brings the [Cycles](https://www.cycles-renderer.org/) renderer (v4.4.0) to
SideFX Houdini: the Solaris viewport, Render Settings and `husk`.

- Houdini **21.0** and **22.0**, **Linux**.
- **CPU and NVIDIA GPUs** (CUDA, OptiX). AMD and Intel GPUs are not built.
- Geometry, lights, MaterialX and UsdPreviewSurface materials, volumes, depth of field, motion blur, AOVs,
  Cryptomatte and denoising. See [docs/features.md](docs/features.md) for what is covered and what is not.

This is an independent project. It is not affiliated with or endorsed by SideFX or the Blender Foundation.
Houdini, Karma, Blender and Cycles are names of their respective owners.

## Build and install

The delegate is distributed as source code; you build it against your own Houdini. The examples use Houdini 22.0;
for 21.0 use `/opt/hfs21.0` and `hfs21`.

```bash
git clone https://github.com/homeless3d/cycles-delegate.git
cd cycles-delegate
git clone --depth 1 --branch v4.4.0 https://github.com/blender/cycles.git third_party/cycles-v4.4.0
```

For the CPU only:

```bash
tools/build.sh /opt/hfs22.0
```

For the CPU and NVIDIA GPUs (CUDA toolkit 13.5; leave out the first line for CUDA without OptiX):

```bash
export CYCLES_OPTIX=on
tools/build_gpu_kernels.sh /opt/hfs22.0
tools/build.sh /opt/hfs22.0
```

Then start Houdini with the package of the build:

```bash
export HOUDINI_PACKAGE_DIR=$PWD/install/hfs22/houdini/packages
/opt/hfs22.0/bin/houdini
```

In Solaris, choose **Cycles CPU** or **Cycles GPU** in the viewport renderer menu or in the USD Render ROP.
The build runs `hython` to generate the shader node HDA, which is not part of the repository, so a Houdini license
must be available. Requirements and details are in [docs/building.md](docs/building.md).

## Documentation

[User guide](docs/user_guide.md) · [Features](docs/features.md) · [GPU](docs/gpu.md) ·
[Render settings](docs/render_settings.md) · [AOVs](docs/aovs.md) · [Benchmark](docs/benchmark.md) ·
[Node help](docs/help/README.md)

## License

Apache-2.0 (`LICENSE`, `NOTICE`). Third-party components: `THIRD_PARTY_NOTICES.md`. A build with OptiX
includes code compiled with NVIDIA's OptiX SDK headers; read [docs/licensing.md](docs/licensing.md) before redistributing it.
