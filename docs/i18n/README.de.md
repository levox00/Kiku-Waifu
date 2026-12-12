<h1 align="center"><img src="../../docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <a href="../../README.md">English</a> ·
  <strong>Deutsch</strong> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.pt-BR.md">Português (BR)</a> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.ar.md">العربية</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

**Plane vor dem Rigging, wie sich dein 2D-VTuber-Avatar bewegt.** Probiere sieben Bewegungen mit einer Beispielfigur direkt im Browser aus. Das geht ohne Installation, eigene Bilder oder Modelldownload.

**[Live-Demo starten](https://levox00.github.io/Kiku-Waifu/)** · [Desktop-Apps starten](#desktop-apps-starten) · [Build-Anleitung](../../docs/setup.md) · [Fragen](https://github.com/levox00/Kiku/discussions/categories/q-a)

> **Zwei Einstellungen vergleichen**
>
> Wähle in der [Demo](https://levox00.github.io/Kiku-Waifu/) **Halstuch nachschwingen**. Stelle die **Dämpfung** von **Niedrig** auf **Hoch**.
>
> Falls die Vorschau pausiert, drücke **Abspielen**. Die Figur stoppt nach 0,8 Sekunden. Nach zwei Sekunden schwingt das Halstuch bei niedriger Dämpfung noch nach. Bei hoher Dämpfung steht es dann schon still.

[![Halstuch-Demo öffnen. Die Vorschau zeigt die niedrige Dämpfung.](../../docs/media/scarf.png)](https://levox00.github.io/Kiku-Waifu/)

<details>
<summary>Demo offline nutzen</summary>

Öffne nach dem Klonen [apex/preview/index.html](../../apex/preview/index.html). Fehlt die Figur, prüfe, ob die WebP-Dateien neben der HTML-Datei liegen.

</details>

## Desktop-Apps starten

Du brauchst Windows x64, eine stabile Rust-Version, die MSVC-Buildtools für C++, ein Windows SDK und eine GPU mit Vulkan oder DirectX. Beim ersten Build lädt Cargo die Abhängigkeiten und eine festgelegte Rune-Version von GitHub.

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

Wähle in [Feature Studio](../../apps/feature-studio) eine Körperregion und passe die Bewegung an. Die Einstellungen bleiben für diese Sitzung im Arbeitsspeicher. Starte [Creator](../../apps/desktop) mit diesem Befehl im selben Verzeichnis.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

<details>
<summary>Feature Studio unter Windows ansehen</summary>

[![Feature Studio mit Figurenvorschau, Bewegungssteuerung und Auswahl der Körperregion.](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

</details>

## Von der Zeichnung zum Avatar

1. Verwende nur Bilder, die du bearbeiten darfst. Prüfe in Creator die Posen und bereite die Ebenen vor. Bewahre die Projektdatei `avatar.apex` im zugehörigen Ordner auf.
2. Schließe das Rigging im Cubism Editor ab und exportiere das Paket für die Laufzeitumgebung. Eine PSD oder Vorschau allein garantiert weder ein bearbeitbares Rig noch die Kompatibilität mit VTube Studio.
3. Öffne die exportierte `.model3.json` samt `.moc3` und Texturen im [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.de.md). Für Sprache verbindest du ihn mit [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.de.md). Die virtuelle Kamera startest du bei Bedarf selbst.

## Entwicklung

Kiku Waifu ist ein Arbeitstitel. Die Rust-Oberflächen starten ohne Modellgewichte. Rendering und Generierung sind in Entwicklung und benötigen je nach Verfahren [lokale Python-Werkzeuge und externe Komponenten](../../docs/setup.md). Trainingsdaten, Gewichte, Nutzerbilder, Editorprogramme, Laufzeitexporte und Zugangsdaten sind nicht enthalten.

[Build-Anleitung](../../docs/setup.md) · [Offline-Demo](../../apex/preview/index.html) · [Projektumfang](../../docs/projects.md) · [Datenschema](../../packages/schemas/contracts.v1.json)

## Community

[Fragen](https://github.com/levox00/Kiku/discussions/categories/q-a) · [Beispiel teilen](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [Ideen](https://github.com/levox00/Kiku/discussions/categories/ideas) · [Fehler und Wünsche](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

Nenne bei einer Bewegungsstudie die Bewegung und deine Einstellungen, damit andere sie nachstellen können. Entferne vor dem Veröffentlichen Zugangsdaten, private Dateien und personenbezogene Angaben.

[Hilfe](../../SUPPORT.md) · [Mitmachen](../../CONTRIBUTING.md) · [Verhaltenskodex](../../CODE_OF_CONDUCT.md) · [Vertrauliche Sicherheitsmeldungen](../../SECURITY.md)

*Die ausführlichen Anleitungen sind auf Englisch. Die Namen der Bedienelemente entsprechen denen in der App.*
