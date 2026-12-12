# Building Kiku Waifu

[Kiku Discord Studio](https://github.com/levox00/Kiku) · [Kiku Waifu](https://github.com/levox00/Kiku-Waifu) · [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer)

## Desktop

The desktop projects have independent Cargo lockfiles. The tested host is Windows x64 with MSVC, a Windows SDK and a Vulkan or DirectX-capable GPU. Feature Studio uses Rune at a pinned Git revision. The first dependency resolution needs access to GitHub and crates.io.

~~~powershell
cargo build --locked --release --manifest-path apps/desktop/Cargo.toml
cargo build --locked --release --manifest-path apps/feature-studio/Cargo.toml
.\apps\desktop\target\release\apex-creator.exe
~~~

Launch `.\apps\feature-studio\target\release\feature-studio.exe` for the separate motion planner. The desktop programs load the shared display name from [brand.json](../lab/viewer/brand.json). Existing CLI identifiers and project files retain their original technical names.

## Local Python tools

Use an isolated Python environment. The [requirements](../requirements.txt) cover the project renderer, schemas, CPU image tools and PSD handling. Use Python 3.13 or a compatible version supported by these packages. Run from the repository root with `python` pointing at that environment.

~~~powershell
python -m pip install -r requirements.txt
python -m apex --help
python -m apex render --project .\Example\avatar.apex --out .\Playback
~~~

Rendering an existing project requires the assets relative to `avatar.apex`. The [offline studies](../apex/preview/index.html) work without the Python environment. Their source is [build.py](../apex/preview/build.py).

## Optional providers

The inference adapters can use a separate dependency directory. Set `KIKU_RESEARCH` to its absolute path for the rigging, artwork and local FLUX adapters. It defaults to `research` in this checkout. Only use sources and weights you are entitled to use. Check each provider's terms independently.

| Path under the dependency directory | Expected content |
| --- | --- |
| `upstream/image2live2d` | Clean [image2live2d checkout](https://github.com/Wzhang3912/image2live2d/tree/714e7cc9191f1ef6c9a1732c80e8b566ec127d6b) at `714e7cc9191f1ef6c9a1732c80e8b566ec127d6b` |
| `upstream/see-through` | [See-through](https://github.com/shitagaki-lab/see-through/tree/fc4440db7c076518e313f378e28b1504e9886a95) at `fc4440db7c076518e313f378e28b1504e9886a95` |
| `runtime/see-through/Scripts/python.exe` | Separate Windows inference environment with the provider's dependencies |
| `weights/see-through-nf4` | Locally provisioned NF4 model files checked by the [adapter](../services/generation/see_through.py) |

With those providers configured, `python -m apex generate --image .\drawing.png --out .\Character` creates a native project in a new directory. Use `python -m apex cubism-artwork --help` for the separate artwork flow. Advanced completion requires a supported CUDA environment, local FLUX sources and the files in [the optional profile](../services/inpainting/flux-int8.json). Supplying only the CPU requirements does not set up these providers.

## Check the checkout

~~~powershell
cargo test --locked --manifest-path apps/desktop/Cargo.toml
cargo test --locked --manifest-path apps/feature-studio/Cargo.toml
node --test tests/cubism-sessions.test.mjs
python -m unittest discover -s tests
~~~

The Python integration tests also need the pinned image2live2d sources and their dependencies. The optional local FLUX validation test uses the matching source-revision file. We tested the separate source tree with the local provider environment. A fresh end-to-end inference run, a Cubism export, and a live Discord call are outside these build checks.

[Project boundaries and viewer handoff](projects.md) · [Return to the README](../README.md)
