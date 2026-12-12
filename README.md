# <img src="lab/viewer/assets/mark.svg" width="38" alt=""> Kiku Waifu

**Plan how a 2D VTuber avatar moves before you start rigging.** Try a head turn,
change its intensity and inspect the artwork layers you need for that movement.
Creator and Feature Studio run locally on Windows with Rust and Python tools.

[![Try the motion demo](https://img.shields.io/badge/Play_motion_demo-In_your_browser-387661)](https://levox00.github.io/Kiku-Waifu/)
[![Desktop](https://img.shields.io/badge/desktop-Windows_x64-555555)](#run-the-desktop-apps)
[![Tools](https://img.shields.io/badge/tools-Rust_%2B_Python-555555)](docs/setup.md)

**[Run the desktop apps](#run-the-desktop-apps)** · [Build guide](docs/setup.md) · [From artwork to an avatar](#from-artwork-to-a-live-avatar) · [Ask a question](https://github.com/levox00/Kiku/discussions/categories/q-a)

Try **Halstuch nachschwingen** in the [live demo](https://levox00.github.io/Kiku-Waifu/) (German controls).
Switch **Dämpfung** from **Niedrig** to **Hoch** and watch how quickly the scarf
settles after the character stops. All seven studies run in your browser with a
sample character. No upload or model download is needed.

[![Feature Studio showing a character preview, movement controls and body region selector](docs/media/feature-studio.png)](docs/media/feature-studio.png)

| Start here | What you can do |
| --- | --- |
| [Creator](apps/desktop) | Select features, open a native project, inspect poses, prepare layered artwork and launch local export workflows. |
| [Feature Studio](apps/feature-studio) | Try movements by body region, set intensity and view a procedural character preview. Settings currently live in memory. |
| [Offline preview](apex/preview/index.html) | Open this file in a browser after cloning. Try six body and face movements plus a scarf damping study. |

## Run the desktop apps

Use 64-bit Windows, a recent stable Rust toolchain, the MSVC C++ build tools and Windows SDK. Cargo fetches dependencies on the first build. Feature Studio also uses a pinned Rune Git revision.

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

For Creator, run this from the same directory.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

Kiku Waifu is the working name. Native projects use the `avatar.apex` format. The Rust interfaces can start without inference weights. To render a project or run a generation job, follow the [setup guide](docs/setup.md). No training data, model weights, user artwork, editor binaries, runtime exports or API secrets are shipped here.

## From artwork to a live avatar

1. Try the movement you want in Feature Studio. Use artwork you have permission to process.
2. Use Creator or the local Python tools to prepare a native project or layered artwork. An editable Cubism model still needs authoring and a runtime export in Cubism Editor.
3. Load the exported `.model3.json`, `.moc3` and textures in [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer). The viewer runs independently of the Creator.
4. For a voice companion, see [Kiku Discord Studio](https://github.com/levox00/Kiku) and the [integration notes](docs/projects.md). Virtual camera output is an opt-in action on the user's own PC.

## Development

[Build and tests](docs/setup.md) · [Project boundaries](docs/projects.md) · [Schema definitions](packages/schemas/contracts.v1.json)

The app and generation pipeline are under development. The public source includes local adapters with optional external dependencies. A preview or PSD export alone does not establish a complete editable rig or VTube Studio compatibility.

## Take part

[Share a movement study](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [Get help](SUPPORT.md) · [Report a bug or request a feature](https://github.com/levox00/Kiku-Waifu/issues/new/choose) · [Contribute](CONTRIBUTING.md)

Include the movement and settings you tried so others can reproduce the result.
Keep private artwork local. [Code of conduct](CODE_OF_CONDUCT.md) · [Security reports](SECURITY.md)
