<h1 align="center"><img src="../../docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <a href="../../README.md">English</a> ·
  <a href="README.de.md">Deutsch</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.pt-BR.md">Português (BR)</a> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.ar.md">العربية</a> ·
  <strong>简体中文</strong> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

**用 Kiku Waifu 在绑定前规划 2D 虚拟主播的动作**。试着让角色转头，调整动作幅度，看看原画需要拆分成哪些图层。网页版演示使用示例角色。

[![Windows x64](https://img.shields.io/badge/desktop-Windows_x64-555555)](#运行桌面应用) [![Rust + Python](https://img.shields.io/badge/tools-Rust_%2B_Python-555555)](../../docs/setup.md)

**[在线体验](https://levox00.github.io/Kiku-Waifu/)** · [运行桌面应用](#运行桌面应用) · [构建指南](../../docs/setup.md) · [提问](https://github.com/levox00/Kiku/discussions/categories/q-a)

在[演示](https://levox00.github.io/Kiku-Waifu/)中选择 **Halstuch nachschwingen**（围巾摆动）。把 **Dämpfung**（阻尼）从 **Niedrig**（低）改成 **Hoch**（高），观察角色停下后围巾还会摆动多久。

全部七个示例都能在浏览器中运行，无需上传原画或下载模型。克隆仓库后，可在本地打开 [apex/preview/index.html](../../apex/preview/index.html) 离线体验。

[![Feature Studio 中的角色预览、动作控制和身体部位选择器。](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

## 运行桌面应用

需要 Windows x64、稳定版 Rust、MSVC C++ 生成工具、Windows SDK 和支持 Vulkan 或 DirectX 的显卡。首次构建时，Cargo 会下载依赖，包括 GitHub 上指定版本的 Rune。

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

在 [Feature Studio](../../apps/feature-studio) 中选择身体部位并调整动作。设置仅在当前会话中保留。要打开 [Creator](../../apps/desktop)，请在同一目录运行以下命令。

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

## 从原画到动态角色

1. 只使用你有权处理的原画。在 Creator 中检查姿势并准备分层素材。请将 `avatar.apex` 与项目目录一起保存。
2. 在 Cubism Editor 中完成绑定并导出运行时资源包。仅凭 PSD 或预览无法保证绑定可编辑，也无法保证与 VTube Studio 兼容。
3. 在 [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.zh-CN.md) 中打开导出的 `.model3.json`，并保留配套的 `.moc3` 和纹理。连接 [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.zh-CN.md) 即可添加语音。是否启动虚拟摄像头由你决定。

## 开发

Kiku Waifu 是暂用名。Rust 界面启动时无需模型权重。渲染和生成功能仍在开发中，可能需要[本地 Python 工具和外部组件](../../docs/setup.md)。仓库不包含训练数据、模型权重、用户原画、编辑器程序、运行时导出包或凭据。

[构建指南](../../docs/setup.md) · [离线演示](../../apex/preview/index.html) · [项目分工](../../docs/projects.md) · [数据结构](../../packages/schemas/contracts.v1.json)

## 社区

[提问](https://github.com/levox00/Kiku/discussions/categories/q-a) · [分享示例](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [讨论想法](https://github.com/levox00/Kiku/discussions/categories/ideas) · [报告问题或建议功能](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

分享动作示例时，请附上动作和参数设置，方便他人复现。 发布前请删除凭据、私人文件和个人信息。

[获取帮助](../../SUPPORT.md) · [参与贡献](../../CONTRIBUTING.md) · [行为准则](../../CODE_OF_CONDUCT.md) · [私下报告安全问题](../../SECURITY.md)

*详细指南为英文，界面名称与应用中的文字一致。*
