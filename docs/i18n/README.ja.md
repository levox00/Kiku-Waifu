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
  <a href="README.zh-TW.md">繁體中文</a> ·
  <strong>日本語</strong> ·
  <a href="README.ko.md">한국어</a>
</p>

**リギングの前に 2D VTuber アバターの動きを設計できます。** ブラウザでサンプルキャラクターの 7 種類の動きを試せます。Kiku Waifu のインストール、原画のアップロード、モデルのダウンロードは不要です。

**[デモを試す](https://levox00.github.io/Kiku-Waifu/)** · [デスクトップアプリを起動](#デスクトップアプリを起動) · [ビルド手順](../../docs/setup.md) · [質問する](https://github.com/levox00/Kiku/discussions/categories/q-a)

> **2 つの設定を比較**
>
> [デモ](https://levox00.github.io/Kiku-Waifu/)で **Halstuch nachschwingen**（スカーフの揺れ）を選び、**Dämpfung**（減衰）を **Niedrig**（弱）から **Hoch**（強）に変更します。
>
> 一時停止中の場合は **Abspielen**（再生）を押します。キャラクターは 0.8 秒で止まります。2 秒の時点で、減衰が弱いとスカーフはまだ揺れていますが、強いと既に止まっています。

[![スカーフのデモを開く。画像では弱い減衰を選択しています。](../../docs/media/scarf.png)](https://levox00.github.io/Kiku-Waifu/)

<details>
<summary>オフラインで試す</summary>

リポジトリ全体をクローンし、[apex/preview/index.html](../../apex/preview/index.html) を開きます。キャラクターが表示されない場合は HTML と同じ場所に WebP ファイルがあるか確認してください。

</details>

## デスクトップアプリを起動

Windows x64、安定版 Rust、MSVC C++ ビルドツール、Windows SDK、Vulkan または DirectX 対応 GPU が必要です。初回ビルド時に Cargo が GitHub 上の指定リビジョンの Rune などを取得します。

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

[Feature Studio](../../apps/feature-studio) で部位を選んで動きを調整します。設定は現在のセッション中のみメモリに残ります。[Creator](../../apps/desktop) は同じディレクトリから次のコマンドで開きます。

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

<details>
<summary>Windows 版 Feature Studio の画面を見る</summary>

[![Feature Studio のキャラクタープレビュー、モーション操作、部位の選択画面。](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

</details>

## 原画から動くアバターへ

1. 加工する権利のある原画を使い、Creator でポーズを確認してレイヤーを準備します。`avatar.apex` はプロジェクトフォルダーと一緒に保管してください。
2. Cubism Editor でリギングを仕上げ、組み込み用データを書き出します。PSD やプレビューだけでは編集可能なリグや VTube Studio との互換性は保証されません。
3. 書き出した `.model3.json` を `.moc3` やテクスチャと一緒に [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.ja.md) で開きます。音声を加えるには [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.ja.md) と連携します。仮想カメラは必要なときだけ起動してください。

## 開発

Kiku Waifu は仮称です。Rust の画面はモデルの重みなしで起動できます。描画と生成機能は開発中で、[ローカルの Python ツールや外部コンポーネント](../../docs/setup.md)が必要な場合があります。学習データ、重み、ユーザーの原画、エディター本体、書き出し済みデータ、認証情報は含みません。

[ビルド手順](../../docs/setup.md) · [オフラインデモ](../../apex/preview/index.html) · [各プロジェクトの役割](../../docs/projects.md) · [スキーマ](../../packages/schemas/contracts.v1.json)

## コミュニティ

[質問する](https://github.com/levox00/Kiku/discussions/categories/q-a) · [作例を共有](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [アイデア](https://github.com/levox00/Kiku/discussions/categories/ideas) · [不具合報告と機能の提案](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

作例を共有する際は、他の人が再現できるよう動きと設定を添えてください。 投稿前に認証情報、非公開のファイル、個人情報を取り除いてください。

[サポート](../../SUPPORT.md) · [開発に参加](../../CONTRIBUTING.md) · [行動規範](../../CODE_OF_CONDUCT.md) · [セキュリティ問題の非公開報告](../../SECURITY.md)

*詳細ガイドは英語です。画面上の項目名はアプリの表記に合わせています。*
