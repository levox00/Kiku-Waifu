# Contributing to Kiku Waifu

A useful first contribution can be as small as documenting a setup step you had to discover, testing keyboard navigation or explaining a movement with a reproducible example.

## Pick a place to start

| You are looking at | Where to work | How to check it |
| --- | --- | --- |
| A motion study | [Browser preview](apex/preview) | Open `apex/preview/index.html`, try the timeline and reset to the neutral pose. |
| Movement selection | [Feature Studio](apps/feature-studio) | Try the same movement at two intensities and switch body regions. |
| Artwork or poses | [Creator](apps/desktop) | Describe the input layers, the pose and the visible result. |
| Project interchange | [Schemas](packages/schemas) | Provide a small synthetic example and check the affected importer or exporter. |

[Ask a question](https://github.com/levox00/Kiku/discussions/categories/q-a) if you need help choosing a component. For a reproducible problem or a specific proposal, [open an issue](https://github.com/levox00/Kiku-Waifu/issues/new/choose).

## Check your change

Fork the repo and work on a focused branch. Run the checks that match your change from the repository root.

~~~powershell
cargo test --locked --manifest-path apps/desktop/Cargo.toml
cargo test --locked --manifest-path apps/feature-studio/Cargo.toml
node --test tests/cubism-sessions.test.mjs
~~~

The [setup guide](docs/setup.md#check-the-checkout) covers the Python tests and optional providers. For changes to the demo, mention which browser and movements you tried. The published demo serves a separate static copy of the player and its assets.

In your pull request, explain the user-visible result, the checks you ran and anything you could not verify. Keep original artwork, model exports, weights, credentials and machine-specific paths out of the diff. Use examples you have permission to publish.

[Code of conduct](CODE_OF_CONDUCT.md) · [Security reports](SECURITY.md)
