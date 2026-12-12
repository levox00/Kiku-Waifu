<h1 align="center"><img src="../../docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <a href="../../README.md">English</a> ·
  <a href="README.de.md">Deutsch</a> ·
  <a href="README.es.md">Español</a> ·
  <strong>Français</strong> ·
  <a href="README.pt-BR.md">Português (BR)</a> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.ar.md">العربية</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

**Préparez les mouvements de votre avatar VTuber 2D avant le rigging.** Essayez sept mouvements avec un personnage de démonstration dans le navigateur, sans installer Kiku Waifu, envoyer de dessin ni télécharger de modèle.

**[Essayer la démo](https://levox00.github.io/Kiku-Waifu/)** · [Lancer les applications](#lancer-les-applications) · [Guide de compilation](../../docs/setup.md) · [Questions](https://github.com/levox00/Kiku/discussions/categories/q-a)

> **Comparer deux réglages**
>
> Dans la [démo](https://levox00.github.io/Kiku-Waifu/), choisissez **Halstuch nachschwingen** (balancement du foulard). Faites passer **Dämpfung** (amortissement) de **Niedrig** (faible) à **Hoch** (fort).
>
> Si la démo est en pause, cliquez sur **Abspielen** (lecture). Le personnage s’arrête à 0,8 seconde. À 2 secondes, le foulard bouge encore avec un amortissement faible et reste immobile avec un amortissement fort.

[![Ouvrir la démo du foulard avec un amortissement faible.](../../docs/media/scarf.png)](https://levox00.github.io/Kiku-Waifu/)

<details>
<summary>Essayer la démo hors ligne</summary>

Ouvrez [apex/preview/index.html](../../apex/preview/index.html) dans une copie complète du dépôt. Si le personnage manque, vérifiez que les WebP sont dans le même dossier que le fichier HTML.

</details>

## Lancer les applications

Utilisez Windows x64, Rust stable, les outils de compilation C++ de MSVC, le SDK Windows et une carte graphique compatible Vulkan ou DirectX. À la première compilation, Cargo récupère les dépendances, dont une révision précise de Rune sur GitHub.

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

Dans [Feature Studio](../../apps/feature-studio), choisissez une partie du corps et ajustez le mouvement. Les réglages restent en mémoire pendant la session. Pour ouvrir [Creator](../../apps/desktop), lancez cette commande depuis le même dossier.

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

<details>
<summary>Voir Feature Studio sous Windows</summary>

[![Feature Studio avec aperçu du personnage, réglages du mouvement et choix de la partie du corps.](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

</details>

## Du dessin à l’avatar animé

1. Utilisez des dessins que vous avez le droit de modifier. Dans Creator, vérifiez les poses et préparez les calques. Conservez `avatar.apex` avec le dossier de son projet.
2. Terminez le rigging dans Cubism Editor et exportez les fichiers d’exécution. Un PSD ou un aperçu seul ne garantit ni un rig modifiable ni la compatibilité avec VTube Studio.
3. Ouvrez le fichier `.model3.json` exporté avec le `.moc3` et les textures dans [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.fr.md). Pour ajouter la voix, reliez-le à [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.fr.md). Vous choisissez quand démarrer la caméra virtuelle.

## Développement

Kiku Waifu est un nom provisoire. Les interfaces Rust démarrent sans les poids des modèles. Le rendu et la génération sont en développement et peuvent nécessiter des [outils Python locaux et des composants externes](../../docs/setup.md). Le dépôt exclut données d’entraînement, poids, illustrations des utilisateurs, exécutables de l’éditeur, exports et identifiants.

[Guide de compilation](../../docs/setup.md) · [Démo hors ligne](../../apex/preview/index.html) · [Rôle de chaque projet](../../docs/projects.md) · [Schéma de données](../../packages/schemas/contracts.v1.json)

## Communauté

[Questions](https://github.com/levox00/Kiku/discussions/categories/q-a) · [Partager un exemple](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [Idées](https://github.com/levox00/Kiku/discussions/categories/ideas) · [Signaler un bug ou proposer une fonction](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

Précisez le mouvement et les réglages pour que les autres puissent reproduire votre exemple. Retirez les identifiants, fichiers privés et données personnelles avant de publier.

[Aide](../../SUPPORT.md) · [Contribuer](../../CONTRIBUTING.md) · [Code de conduite](../../CODE_OF_CONDUCT.md) · [Signalement privé de sécurité](../../SECURITY.md)

*Les guides détaillés sont en anglais. Les noms des commandes reprennent les libellés des applications.*
