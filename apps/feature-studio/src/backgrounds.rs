//! Three procedural colour fields for the workspace. All modes share one GPU program.
use rune::{el, Color, El, ElementShader};

#[derive(Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum Backdrop { Aurora, Silk, Prism, None }

impl Backdrop {
    pub const ALL: [Self; 4] = [Self::Aurora, Self::Silk, Self::Prism, Self::None];
    pub fn index(self) -> usize { self as usize }
    pub fn label(self) -> &'static str { ["Aurora", "Silk", "Prism", "Off"][self.index()] }
}

pub fn layer(backdrop: Backdrop, dark: bool, reduce_motion: bool) -> El {
    let base = el().key("backdrop").w_full().h_full().fill(Color::TRANSPARENT);
    if backdrop == Backdrop::None { return base; }
    base.shader(ElementShader::new(include_str!("light.wgsl"))
        .clock(!reduce_motion)
        .uniform_f32(backdrop.index() as f32)
        .uniform_f32(if dark { 0.0 } else { 1.0 })
        .uniform_f32(if reduce_motion { 0.0 } else { 0.18 }))
}
