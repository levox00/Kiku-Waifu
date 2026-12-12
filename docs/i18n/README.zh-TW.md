<h1 align="center"><img src="../../docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <a href="../../README.md">English</a> ·
  <a href="README.de.md">Deutsch</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.pt-BR.md">Português (BR)</a> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.ar.md">العربية</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <strong>繁體中文</strong> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

**在綁定前先規劃 2D VTuber 角色的動作。** 在瀏覽器裡用範例角色試試七種動作，不必安裝 Kiku Waifu、上傳原畫或下載模型。

**[線上體驗](https://levox00.github.io/Kiku-Waifu/)** · [啟動桌面應用程式](#啟動桌面應用程式) · [建置指南](../../docs/setup.md) · [提問](https://github.com/levox00/Kiku/discussions/categories/q-a)

> **比較兩種設定**
>
> 在[示範頁面](https://levox00.github.io/Kiku-Waifu/)選擇 **Halstuch nachschwingen**（圍巾擺動）。將 **Dämpfung**（阻尼）從 **Niedrig**（低）改成 **Hoch**（高）。
>
> 若示範暫停，請按 **Abspielen**（播放）。角色在 0.8 秒時停下。播放到第 2 秒時，低阻尼的圍巾仍在擺動，高阻尼的圍巾已經靜止。

[![開啟圍巾示範。畫面中選用的是低阻尼。](../../docs/media/scarf.png)](https://levox00.github.io/Kiku-Waifu/)

<details>
<summary>離線體驗</summary>

在完整的儲存庫副本中開啟 [apex/preview/index.html](../../apex/preview/index.html)。若角色沒有出現，請確認 WebP 檔案和 HTML 檔案在同一個資料夾。

</details>

## 啟動桌面應用程式

需要 Windows x64、穩定版 Rust、MSVC C++ 建置工具、Windows SDK 及支援 Vulkan 或 DirectX 的顯示卡。首次建置時，Cargo 會下載相依套件，包括 GitHub 上指定版本的 Rune。

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

在 [Feature Studio](../../apps/feature-studio) 選擇身體部位並調整動作。設定只會保留到本次工作階段結束。若要開啟 [Creator](../../apps/desktop)，請在同一目錄執行以下指令。

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

<details>
<summary>查看 Windows 版 Feature Studio</summary>

[![Feature Studio 中的角色預覽、動作控制及身體部位選單。](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

</details>

## 從原畫到動態角色

1. 只使用你有權處理的原畫。在 Creator 檢查姿勢並準備分層素材。請將 `avatar.apex` 與專案資料夾一起保存。
2. 在 Cubism Editor 完成綁定並匯出執行用的資源包。僅憑 PSD 或預覽無法保證綁定可編輯，也無法保證與 VTube Studio 相容。
3. 在 [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.zh-TW.md) 開啟匯出的 `.model3.json`，並保留配套的 `.moc3` 和貼圖。連結 [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.zh-TW.md) 即可加入語音。是否啟動虛擬攝影機由你決定。

## 開發

Kiku Waifu 是暫定名稱。Rust 介面啟動時不需要模型權重。算圖和生成功能仍在開發中，可能需要[本機 Python 工具和外部元件](../../docs/setup.md)。儲存庫不含訓練資料、權重、使用者原畫、編輯器程式、執行用匯出檔或登入憑證。

[建置指南](../../docs/setup.md) · [離線示範](../../apex/preview/index.html) · [專案分工](../../docs/projects.md) · [資料結構](../../packages/schemas/contracts.v1.json)

## 社群

[提問](https://github.com/levox00/Kiku/discussions/categories/q-a) · [分享範例](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [討論想法](https://github.com/levox00/Kiku/discussions/categories/ideas) · [回報問題或建議功能](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

分享範例時，請附上動作和參數設定，方便他人重現。 發佈前請移除登入憑證、私人檔案及個人資料。

[取得協助](../../SUPPORT.md) · [參與貢獻](../../CONTRIBUTING.md) · [行為準則](../../CODE_OF_CONDUCT.md) · [私下回報資安問題](../../SECURITY.md)

*詳細指南為英文，介面名稱與應用程式中的文字一致。*
