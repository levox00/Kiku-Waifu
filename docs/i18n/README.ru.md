<h1 align="center"><img src="../../docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <a href="../../README.md">English</a> ·
  <a href="README.de.md">Deutsch</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.pt-BR.md">Português (BR)</a> ·
  <strong>Русский</strong> ·
  <a href="README.ar.md">العربية</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

**Спланируйте движения 2D-аватара для стримов до риггинга.** Попробуйте семь движений на демонстрационном персонаже в браузере. Устанавливать Kiku Waifu, загружать рисунки и скачивать модели не нужно.

**[Открыть демо](https://levox00.github.io/Kiku-Waifu/)** · [Запуск приложений](#запуск-приложений) · [Руководство по сборке](../../docs/setup.md) · [Задать вопрос](https://github.com/levox00/Kiku/discussions/categories/q-a)

> **Сравните две настройки**
>
> В [демо](https://levox00.github.io/Kiku-Waifu/) выберите **Halstuch nachschwingen** (колебания шарфа). Измените **Dämpfung** (затухание) с **Niedrig** (слабое) на **Hoch** (сильное).
>
> Если движение приостановлено, нажмите **Abspielen** (воспроизвести). Персонаж останавливается через 0,8 секунды. На отметке 2 секунды при слабом затухании шарф ещё колышется, а при сильном уже неподвижен.

[![Открыть демо с шарфом. На снимке выбрано слабое затухание.](../../docs/media/scarf.png)](https://levox00.github.io/Kiku-Waifu/)

<details>
<summary>Запуск демо без сети</summary>

Откройте [apex/preview/index.html](../../apex/preview/index.html) в полной копии репозитория. Если персонаж не виден, проверьте, что файлы WebP лежат рядом с HTML.

</details>

## Запуск приложений

Нужны Windows x64, стабильный Rust, средства сборки MSVC для C++, Windows SDK и видеокарта с поддержкой Vulkan или DirectX. При первой сборке Cargo скачает зависимости, включая закреплённую версию Rune с GitHub.

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

В [Feature Studio](../../apps/feature-studio) выберите часть тела и настройте движение. Настройки хранятся в памяти до конца сеанса. Для запуска [Creator](../../apps/desktop) выполните команду в том же каталоге.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

<details>
<summary>Посмотреть Feature Studio в Windows</summary>

[![Предпросмотр персонажа, управление движением и выбор части тела в Feature Studio.](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

</details>

## От рисунка к живому аватару

1. Используйте рисунки, которые имеете право обрабатывать. Проверьте позы и подготовьте слои в Creator. Храните `avatar.apex` вместе с папкой проекта.
2. Завершите риггинг в Cubism Editor и экспортируйте пакет для запуска модели. PSD или предпросмотр сами по себе не гарантируют редактируемый риг или совместимость с VTube Studio.
3. Откройте экспортированный `.model3.json` вместе с `.moc3` и текстурами в [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.ru.md). Для голоса подключите [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.ru.md). Вы сами решаете, когда включать виртуальную камеру.

## Разработка

Kiku Waifu — рабочее название. Интерфейсы на Rust запускаются без весов моделей. Рендеринг и генерация ещё в разработке и могут требовать [локальных инструментов Python и внешних компонентов](../../docs/setup.md). В репозитории нет обучающих данных, весов, рисунков пользователей, исполняемых файлов редактора, экспортированных пакетов и учётных данных.

[Руководство по сборке](../../docs/setup.md) · [Демо без сети](../../apex/preview/index.html) · [Роли проектов](../../docs/projects.md) · [Схема данных](../../packages/schemas/contracts.v1.json)

## Сообщество

[Задать вопрос](https://github.com/levox00/Kiku/discussions/categories/q-a) · [Поделиться примером](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [Идеи](https://github.com/levox00/Kiku/discussions/categories/ideas) · [Ошибки и предложения](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

Укажите движение и настройки, чтобы другие могли повторить ваш пример. Перед публикацией удалите учётные данные, личную информацию и приватные файлы.

[Поддержка](../../SUPPORT.md) · [Участие в проекте](../../CONTRIBUTING.md) · [Правила поведения](../../CODE_OF_CONDUCT.md) · [Сообщить об уязвимости приватно](../../SECURITY.md)

*Подробные руководства написаны на английском. Названия элементов интерфейса приведены как в приложениях.*
