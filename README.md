<h1 align="center"><img src="docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <strong>English</strong> ·
  <a href="docs/i18n/README.de.md">Deutsch</a> ·
  <a href="docs/i18n/README.es.md">Español</a> ·
  <a href="docs/i18n/README.fr.md">Français</a> ·
  <a href="docs/i18n/README.pt-BR.md">Português (BR)</a> ·
  <a href="docs/i18n/README.ru.md">Русский</a> ·
  <a href="docs/i18n/README.ar.md">العربية</a> ·
  <a href="docs/i18n/README.zh-CN.md">简体中文</a> ·
  <a href="docs/i18n/README.zh-TW.md">繁體中文</a> ·
  <a href="docs/i18n/README.ja.md">日本語</a> ·
  <a href="docs/i18n/README.ko.md">한국어</a>
</p>

**Kiku Waifu lets you plan how a 2D VTuber avatar moves before rigging.** Try a head turn, adjust its intensity and identify the layers your drawing needs. The browser demo uses a sample character.

[![Windows x64](https://img.shields.io/badge/desktop-Windows_x64-555555)](#run-the-desktop-apps) [![Rust + Python](https://img.shields.io/badge/tools-Rust_%2B_Python-555555)](docs/setup.md)

**[Open the live demo](https://levox00.github.io/Kiku-Waifu/)** · [Run the desktop apps](#run-the-desktop-apps) · [Build guide](docs/setup.md) · [Questions](https://github.com/levox00/Kiku/discussions/categories/q-a)

In the [demo](https://levox00.github.io/Kiku-Waifu/), select **Halstuch nachschwingen** (scarf motion). Switch **Dämpfung** (damping) from **Niedrig** (low) to **Hoch** (high). Watch how long the scarf keeps moving after the character stops.

All seven studies run in your browser. You can try them without uploading artwork or downloading a model. After cloning, open [apex/preview/index.html](apex/preview/index.html) locally to use them offline.

[![Feature Studio with a character preview, motion controls and a body region selector.](docs/media/feature-studio.png)](docs/media/feature-studio.png)

## Run the desktop apps

Use Windows x64, stable Rust, MSVC C++ build tools, a Windows SDK and a Vulkan or DirectX GPU. The first build fetches Cargo dependencies including a pinned Rune revision from GitHub.

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

In [Feature Studio](apps/feature-studio), choose a body region and adjust the movement. Settings stay in memory for this session. To open [Creator](apps/desktop), run this command from the same directory.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

## From artwork to a live avatar

1. Use artwork you have permission to process. In Creator, inspect poses and prepare layered artwork. Keep the native `avatar.apex` file with its project folder.
2. Finish rigging in Cubism Editor and export the runtime package. A PSD or preview alone cannot guarantee an editable rig or VTube Studio compatibility.
3. Open the exported `.model3.json` with its `.moc3` and textures in [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer). To add voice, connect it to [Kiku Discord Studio](https://github.com/levox00/Kiku). You decide whether to start the virtual camera.

## Development

Kiku Waifu is a working title. The Rust interfaces start without model weights. Rendering and generation are under development and may require [local Python tools and external providers](docs/setup.md). The repository excludes training data, weights, user artwork, editor binaries, runtime exports and credentials.

[Build guide](docs/setup.md) · [Offline demo](apex/preview/index.html) · [Project boundaries](docs/projects.md) · [Schema](packages/schemas/contracts.v1.json)

## Community

[Questions](https://github.com/levox00/Kiku/discussions/categories/q-a) · [Share an example](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [Ideas](https://github.com/levox00/Kiku/discussions/categories/ideas) · [Bugs and feature requests](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

When sharing a study, include the movement and settings so others can reproduce it. Remove credentials, private files and personal information before posting.

[Support](SUPPORT.md) · [Contribute](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Private security reports](SECURITY.md)
