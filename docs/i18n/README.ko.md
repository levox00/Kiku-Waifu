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
  <a href="README.ja.md">日本語</a> ·
  <strong>한국어</strong>
</p>

**리깅 전에 2D 버튜버 아바타의 동작을 설계하세요.** 브라우저에서 예시 캐릭터로 일곱 가지 동작을 시험할 수 있습니다. Kiku Waifu 설치, 원화 업로드, 모델 다운로드는 필요 없습니다.

**[데모 체험](https://levox00.github.io/Kiku-Waifu/)** · [데스크톱 앱 실행](#데스크톱-앱-실행) · [빌드 안내](../../docs/setup.md) · [질문하기](https://github.com/levox00/Kiku/discussions/categories/q-a)

> **두 설정 비교하기**
>
> [데모](https://levox00.github.io/Kiku-Waifu/)에서 **Halstuch nachschwingen**(스카프 흔들림)을 선택하세요. **Dämpfung**(감쇠)을 **Niedrig**(낮음)에서 **Hoch**(높음)로 바꾸세요.
>
> 일시 정지 상태라면 **Abspielen**(재생)을 누르세요. 캐릭터는 0.8초에 멈춥니다. 2초 지점에서 감쇠가 낮으면 스카프가 아직 흔들리고 높으면 이미 멈춰 있습니다.

[![스카프 데모 열기. 화면은 감쇠가 낮은 설정입니다.](../../docs/media/scarf.png)](https://levox00.github.io/Kiku-Waifu/)

<details>
<summary>오프라인에서 사용하기</summary>

저장소 전체를 복제한 뒤 [apex/preview/index.html](../../apex/preview/index.html)을 여세요. 캐릭터가 보이지 않으면 WebP와 HTML 파일이 같은 폴더에 있는지 확인하세요.

</details>

## 데스크톱 앱 실행

Windows x64, 안정 버전의 Rust, MSVC C++ 빌드 도구, Windows SDK, Vulkan 또는 DirectX 지원 GPU가 필요합니다. 첫 빌드에서 Cargo가 GitHub의 지정된 Rune 버전을 포함한 의존성을 가져옵니다.

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

[Feature Studio](../../apps/feature-studio)에서 신체 부위를 골라 동작을 조절하세요. 설정은 현재 세션의 메모리에만 유지됩니다. [Creator](../../apps/desktop)를 열려면 같은 디렉터리에서 아래 명령을 실행하세요.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

<details>
<summary>Windows용 Feature Studio 화면 보기</summary>

[![캐릭터 미리보기와 동작 조절, 신체 부위 선택 도구가 표시된 Feature Studio.](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

</details>

## 원화에서 움직이는 아바타까지

1. 편집 권한이 있는 원화를 사용하세요. Creator에서 포즈를 확인하고 레이어를 준비하세요. `avatar.apex` 파일은 프로젝트 폴더와 함께 보관하세요.
2. Cubism Editor에서 리깅을 마치고 런타임 패키지를 내보내세요. PSD나 미리보기만으로 편집 가능한 리그나 VTube Studio 호환성이 보장되지는 않습니다.
3. [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.ko.md)에서 내보낸 `.model3.json`을 `.moc3` 및 텍스처와 함께 여세요. 음성을 추가하려면 [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.ko.md)에 연결하세요. 가상 카메라는 원할 때만 켜세요.

## 개발

Kiku Waifu는 가칭입니다. Rust 인터페이스는 모델 가중치 없이 시작합니다. 렌더링과 생성 기능은 개발 중이며 [로컬 Python 도구와 외부 구성 요소](../../docs/setup.md)가 필요할 수 있습니다. 저장소에는 학습 데이터, 가중치, 사용자 원화, 편집기 실행 파일, 런타임 내보내기 파일, 인증 정보가 포함되지 않습니다.

[빌드 안내](../../docs/setup.md) · [오프라인 데모](../../apex/preview/index.html) · [프로젝트별 역할](../../docs/projects.md) · [데이터 스키마](../../packages/schemas/contracts.v1.json)

## 커뮤니티

[질문하기](https://github.com/levox00/Kiku/discussions/categories/q-a) · [예제 공유](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [아이디어](https://github.com/levox00/Kiku/discussions/categories/ideas) · [버그 신고 및 기능 제안](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

다른 사람이 따라 할 수 있도록 동작과 설정을 함께 공유하세요. 게시 전에 인증 정보, 비공개 파일, 개인 정보를 삭제하세요.

[도움말](../../SUPPORT.md) · [기여하기](../../CONTRIBUTING.md) · [행동 강령](../../CODE_OF_CONDUCT.md) · [보안 문제 비공개 신고](../../SECURITY.md)

*상세 안내서는 영어로 제공됩니다. 버튼과 메뉴 이름은 앱에 표시되는 표기를 따릅니다.*
