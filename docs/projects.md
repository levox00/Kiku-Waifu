# How the Kiku projects fit together

[Kiku Discord Studio](https://github.com/levox00/Kiku) · [Kiku Waifu](https://github.com/levox00/Kiku-Waifu) · [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer)

| Project | Input | Output |
| --- | --- | --- |
| [Kiku Waifu](../README.md) | Authorized artwork and movement choices | Local project or layered artwork for editing |
| [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer) | Cubism runtime export and live control values | Rendered frames, optional desktop window and virtual camera |
| [Kiku Discord Studio](https://github.com/levox00/Kiku) | Voice input and local AI configuration | Conversation and synthesized voice |

## Moving a character between projects

A native `avatar.apex` file references assets in its project directory. Keep that directory intact. The interchange exporter prepares layered artwork and motion data. Finish and validate the character in Cubism Editor before exporting a `.model3.json` bundle. Preserve the paths to its textures, motions and expressions.

For automated preview, the viewer's [local protocol](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/api.md) supports a named session, model identity checks, pose updates and transparent PNG frames. Use one session per companion. A client can drive normalized mouth opening from synthesized speech if the model has a mapped mouth parameter. See the [Studio integration notes](https://github.com/levox00/Kiku/blob/main/control/docs/KIKU_WAIFU.md) for what the host currently supports.

The files under `lab/viewer` here are shared branding resources. Build the separate [Rust viewer](https://github.com/levox00/Kiku-Model-Viewer) with `cargo build --locked --release`. In Studio, select **Companion → Kiku Waifu → Link viewer** and choose `viewer.py` from the viewer repository root. Clients that need the original JVM runtime can use the [Kotlin branch](https://github.com/levox00/Kiku-Model-Viewer/tree/legacy/kotlin).
