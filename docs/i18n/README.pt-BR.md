<h1 align="center"><img src="../../docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <a href="../../README.md">English</a> ·
  <a href="README.de.md">Deutsch</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.fr.md">Français</a> ·
  <strong>Português (BR)</strong> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.ar.md">العربية</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

**Planeje os movimentos do seu avatar VTuber 2D antes do rigging.** Teste sete movimentos com um personagem de exemplo no navegador, sem instalar o Kiku Waifu, enviar desenhos ou baixar um modelo.

**[Testar no navegador](https://levox00.github.io/Kiku-Waifu/)** · [Executar os aplicativos](#executar-os-aplicativos) · [Guia de compilação](../../docs/setup.md) · [Perguntas](https://github.com/levox00/Kiku/discussions/categories/q-a)

> **Compare dois ajustes**
>
> Na [demonstração](https://levox00.github.io/Kiku-Waifu/), escolha **Halstuch nachschwingen** (balanço do lenço). Mude **Dämpfung** (amortecimento) de **Niedrig** (baixo) para **Hoch** (alto).
>
> Se estiver pausado, clique em **Abspielen** (reproduzir). O personagem para em 0,8 segundo. Aos 2 segundos, o lenço ainda balança com amortecimento baixo e já está parado com o alto.

[![Abrir a demonstração do lenço com amortecimento baixo.](../../docs/media/scarf.png)](https://levox00.github.io/Kiku-Waifu/)

<details>
<summary>Testar offline</summary>

Abra [apex/preview/index.html](../../apex/preview/index.html) em uma cópia completa do repositório. Se o personagem não aparecer, verifique se os WebP estão na mesma pasta do HTML.

</details>

## Executar os aplicativos

Use Windows x64, Rust estável, ferramentas de compilação C++ do MSVC, Windows SDK e uma GPU com Vulkan ou DirectX. Na primeira compilação, o Cargo baixa as dependências, incluindo uma revisão específica do Rune no GitHub.

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

No [Feature Studio](../../apps/feature-studio), escolha uma região do corpo e ajuste o movimento. As configurações ficam na memória durante a sessão. Para abrir o [Creator](../../apps/desktop), rode este comando na mesma pasta.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

<details>
<summary>Ver o Feature Studio no Windows</summary>

[![Feature Studio com prévia do personagem, controles de movimento e seleção da região do corpo.](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

</details>

## Do desenho ao avatar animado

1. Use desenhos que você tenha permissão para editar. Confira as poses e prepare as camadas no Creator. Mantenha o arquivo `avatar.apex` junto à pasta do projeto.
2. Conclua o rigging no Cubism Editor e exporte o pacote de execução. Um PSD ou uma prévia por si só não garante um rig editável nem compatibilidade com o VTube Studio.
3. Abra o `.model3.json` exportado com o `.moc3` e as texturas no [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.pt-BR.md). Para adicionar voz, conecte o visualizador ao [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.pt-BR.md). Você decide se quer ativar a câmera virtual.

## Desenvolvimento

Kiku Waifu é um nome provisório. As interfaces em Rust abrem sem pesos de modelos. A renderização e a geração estão em desenvolvimento e podem exigir [ferramentas locais em Python e componentes externos](../../docs/setup.md). O repositório não inclui dados de treinamento, pesos, desenhos de usuários, binários do editor, pacotes exportados nem credenciais.

[Guia de compilação](../../docs/setup.md) · [Demonstração offline](../../apex/preview/index.html) · [Escopo dos projetos](../../docs/projects.md) · [Esquema de dados](../../packages/schemas/contracts.v1.json)

## Comunidade

[Perguntas](https://github.com/levox00/Kiku/discussions/categories/q-a) · [Compartilhe um exemplo](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [Ideias](https://github.com/levox00/Kiku/discussions/categories/ideas) · [Relatar erros e sugerir recursos](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

Ao compartilhar um exemplo, informe o movimento e as configurações para que outras pessoas possam reproduzi-lo. Remova credenciais, arquivos privados e dados pessoais antes de publicar.

[Suporte](../../SUPPORT.md) · [Como contribuir](../../CONTRIBUTING.md) · [Código de conduta](../../CODE_OF_CONDUCT.md) · [Relato privado de segurança](../../SECURITY.md)

*Os guias detalhados estão em inglês. Os nomes dos controles seguem o que aparece nos aplicativos.*
