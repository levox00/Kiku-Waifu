<img src="lab/viewer/assets/mark.svg" width="72" alt="Kiku Waifu infinity symbol">

# Kiku Waifu

**Plan a character's movements, inspect artwork layers and preview a local 2D rig.** This project contains the Rust desktop Creator, Feature Studio and the Python tools that prepare and render native projects. Kiku Waifu is the working name. Older project files keep the `avatar.apex` format.

[Kiku Discord Studio](https://github.com/levox00/Kiku) · [Kiku Waifu](https://github.com/levox00/Kiku-Waifu) · [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer)

| Start here | What you can do |
| --- | --- |
| [Creator](apps/desktop) | Select features, open a native project, inspect poses, prepare layered artwork and launch local export workflows. |
| [Feature Studio](apps/feature-studio) | Try movements by body region, set intensity and view a procedural character preview. Settings currently live in memory. |
| [Offline preview](apex/preview/index.html) | Open this file in a browser after cloning. Play six motion studies and adjust scarf damping without an inference model. |

![Feature Studio with a character preview, movement controls and body region selector](docs/media/feature-studio.png)

## Run the desktop apps

Use 64-bit Windows, a recent stable Rust toolchain, the MSVC C++ build tools and Windows SDK. Cargo fetches dependencies on the first build. Feature Studio also uses a pinned Rune Git revision. Run these commands separately from the repository root.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

The Rust interfaces can start without inference weights. To render a project or run a generation job, follow the [setup guide](docs/setup.md). No training data, model weights, user artwork, editor binaries, runtime exports or API secrets are shipped here.

## From artwork to a live avatar

1. Try the movement you want in Feature Studio. Use artwork you have permission to process.
2. Use Creator or the local Python tools to prepare a native project or layered artwork. An editable Cubism model still needs authoring and a runtime export in Cubism Editor.
3. Load the exported `.model3.json`, `.moc3` and textures in [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer). The viewer runs independently of the Creator.
4. For a voice companion, see [Kiku Discord Studio](https://github.com/levox00/Kiku) and the [integration notes](docs/projects.md). Virtual camera output is an opt-in action on the user's own PC.

## Development

[Build and tests](docs/setup.md) · [Project boundaries](docs/projects.md) · [Schema definitions](packages/schemas/contracts.v1.json)

The app and generation pipeline are under development. The public source includes local adapters with optional external dependencies. A preview or PSD export alone does not establish a complete editable rig or VTube Studio compatibility.
