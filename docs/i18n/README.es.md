<h1 align="center"><img src="../../docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <a href="../../README.md">English</a> ·
  <a href="README.de.md">Deutsch</a> ·
  <strong>Español</strong> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.pt-BR.md">Português (BR)</a> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.ar.md">العربية</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

**Kiku Waifu te permite planificar los movimientos de un avatar VTuber 2D antes de crear su rig.** Prueba un giro de cabeza, ajusta su intensidad e identifica las capas necesarias para tu dibujo. La demo usa un personaje de ejemplo.

[![Windows x64](https://img.shields.io/badge/desktop-Windows_x64-555555)](#ejecutar-las-aplicaciones) [![Rust + Python](https://img.shields.io/badge/tools-Rust_%2B_Python-555555)](../../docs/setup.md)

**[Probar la demo](https://levox00.github.io/Kiku-Waifu/)** · [Ejecutar las aplicaciones](#ejecutar-las-aplicaciones) · [Guía de compilación](../../docs/setup.md) · [Preguntas](https://github.com/levox00/Kiku/discussions/categories/q-a)

En la [demo](https://levox00.github.io/Kiku-Waifu/), elige **Halstuch nachschwingen** (balanceo del pañuelo). Cambia **Dämpfung** (amortiguación) de **Niedrig** (baja) a **Hoch** (alta). Observa cuánto tarda en detenerse el pañuelo cuando el personaje se para.

Los siete ejemplos funcionan en el navegador sin subir dibujos ni descargar modelos. Tras clonar el repositorio, abre [apex/preview/index.html](../../apex/preview/index.html) en tu equipo para probarlos sin conexión.

[![Feature Studio con la vista del personaje, los controles de movimiento y el selector de zonas del cuerpo.](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

## Ejecutar las aplicaciones

Necesitas Windows x64, Rust estable, las herramientas de compilación de MSVC para C++, el SDK de Windows y una GPU con Vulkan o DirectX. La primera compilación descarga las dependencias, incluida una revisión fija de Rune desde GitHub.

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

En [Feature Studio](../../apps/feature-studio), elige una zona del cuerpo y ajusta el movimiento. Los ajustes se conservan en memoria durante la sesión. Para abrir [Creator](../../apps/desktop), ejecuta este comando en la misma carpeta.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

## Del dibujo al avatar animado

1. Usa dibujos que tengas permiso para editar. Revisa las poses y prepara las capas en Creator. Conserva `avatar.apex` junto con la carpeta del proyecto.
2. Termina el rig en Cubism Editor y exporta el paquete de ejecución. Un PSD o una vista previa por sí solos no garantizan un rig editable ni compatibilidad con VTube Studio.
3. Abre el `.model3.json` exportado junto con el `.moc3` y las texturas en [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.es.md). Para añadir voz, conéctalo a [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.es.md). Tú decides si activas la cámara virtual.

## Desarrollo

Kiku Waifu es un nombre provisional. Las interfaces en Rust arrancan sin pesos de modelos. El renderizado y la generación siguen en desarrollo y pueden requerir [herramientas locales de Python y componentes externos](../../docs/setup.md). El repositorio excluye datos de entrenamiento, pesos, dibujos privados, binarios del editor, paquetes exportados y credenciales.

[Guía de compilación](../../docs/setup.md) · [Demo sin conexión](../../apex/preview/index.html) · [Alcance de los proyectos](../../docs/projects.md) · [Esquema de datos](../../packages/schemas/contracts.v1.json)

## Comunidad

[Preguntas](https://github.com/levox00/Kiku/discussions/categories/q-a) · [Comparte un ejemplo](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [Ideas](https://github.com/levox00/Kiku/discussions/categories/ideas) · [Errores y propuestas](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

Al compartir un ejemplo, añade el movimiento y los ajustes para que otros puedan reproducirlo. Elimina las credenciales, los archivos privados y los datos personales antes de publicar.

[Ayuda](../../SUPPORT.md) · [Cómo contribuir](../../CONTRIBUTING.md) · [Código de conducta](../../CODE_OF_CONDUCT.md) · [Informes privados de seguridad](../../SECURITY.md)

*Las guías detalladas están en inglés. Los nombres de los controles coinciden con los de las aplicaciones.*
