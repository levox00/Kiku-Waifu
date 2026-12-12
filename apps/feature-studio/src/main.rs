//! Feature Studio — a UI-only movement planner grouped by body region.
//!
//! This app deliberately has no rig, Cubism, export or generation integration. Every control
//! changes in-memory state only. The stable row ids match `docs/features/README.md` and
//! `specs/32_FEATURE_STUDIO_UI.md` so a later RigIR mapping can reuse them.
//!
//! The surface follows Hex's Rune design system: `rune-theme-opencode` supplies colours, type,
//! radii, elevation and motion tokens; `rune-kit` supplies the switch, segmented control,
//! button and badge. Cards are raised surfaces with hairline separators.

#![forbid(unsafe_code)]

use std::sync::OnceLock;

use std::time::Duration;

use rune::{
    AppSpec, Color, Cx, El, Pixels, ScrollSpec, Spring, SpringPair, TextStyle, Transition, Tx, col,
    el, row, text,
};
use rune_kit::{Badge, Button, ButtonVariant, Kit, SegmentedControl, Switch};
use rune_theme_opencode as theme;

mod backgrounds;
#[path = "../../brand.rs"]
mod brand;
mod preview;

use preview::Motion;

use backgrounds::Backdrop;

const HEADLINE: TextStyle = TextStyle::new(22.0, 600.0).lh(28.0).tracking(-0.3);
const CARD_TITLE: TextStyle = TextStyle::new(14.0, 600.0).lh(20.0);
const DESCRIPTION: TextStyle = TextStyle::new(12.0, 440.0).lh(16.0);
const NUMBER: TextStyle = TextStyle::new(10.0, 600.0).lh(12.0);

const SIDEBAR_W: f32 = 300.0;
const PANEL_PAD: f32 = 24.0;
const ROW_H: f32 = 60.0;
const MODE_W: f32 = 168.0;
const INTENSITY_W: f32 = 258.0;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Mode {
    Auto,
    On,
    Off,
}

impl Mode {
    fn index(self) -> usize {
        match self {
            Mode::Auto => 0,
            Mode::On => 1,
            Mode::Off => 2,
        }
    }

    fn label(self) -> &'static str {
        match self {
            Mode::Auto => "Auto",
            Mode::On => "On",
            Mode::Off => "Off",
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Intensity {
    Calm,
    Natural,
    Lively,
}

impl Intensity {
    fn index(self) -> usize {
        match self {
            Intensity::Calm => 0,
            Intensity::Natural => 1,
            Intensity::Lively => 2,
        }
    }

    fn label(self) -> &'static str {
        match self {
            Intensity::Calm => "Calm",
            Intensity::Natural => "Natural",
            Intensity::Lively => "Lively",
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Preset {
    Natural,
    Calm,
    Lively,
    Stage,
    Custom,
}

impl Preset {
    fn label(self) -> &'static str {
        match self {
            Preset::Natural => "Natural",
            Preset::Calm => "Calm",
            Preset::Lively => "Lively",
            Preset::Stage => "Stage",
            Preset::Custom => "Custom",
        }
    }

    fn key(self) -> &'static str {
        match self {
            Preset::Natural => "natural",
            Preset::Calm => "calm",
            Preset::Lively => "lively",
            Preset::Stage => "stage",
            Preset::Custom => "custom",
        }
    }
}

struct RowDef {
    id: &'static str,
    label: &'static str,
    hint: &'static str,
    default: Mode,
    /// The drawn movement this row previews in the right-hand pane. `None` holds the rest
    /// pose because the bust has no drawn counterpart for the row.
    motion: Option<Motion>,
}

struct RegionDef {
    key: &'static str,
    name: &'static str,
    hint: &'static str,
    rows: &'static [RowDef],
}

const REGIONS: [RegionDef; 6] = [
    RegionDef {
        key: "face",
        name: "Face",
        hint: "Eyes, mouth and expression",
        rows: &[
            RowDef {
                id: "eye_shapes",
                label: "Eye shapes",
                hint: "Lids follow the mood",
                default: Mode::Auto,
                motion: Some(Motion::EyeShape),
            },
            RowDef {
                id: "mouth_shapes",
                label: "Mouth shapes",
                hint: "Opening matches the sound",
                default: Mode::Auto,
                motion: Some(Motion::Speak),
            },
            RowDef {
                id: "blink",
                label: "Blinks",
                hint: "Irregular, sometimes double",
                default: Mode::Auto,
                motion: Some(Motion::Blink),
            },
            RowDef {
                id: "gaze_idle",
                label: "Gaze idle",
                hint: "Short glances, calm holds",
                default: Mode::Auto,
                motion: Some(Motion::Gaze),
            },
            RowDef {
                id: "face_follow",
                label: "Face anchor",
                hint: "Eyes stay put when the head turns",
                default: Mode::Auto,
                motion: None,
            },
        ],
    },
    RegionDef {
        key: "hair",
        name: "Hair",
        hint: "Sway, spring and headwear",
        rows: &[
            RowDef {
                id: "hair_sway",
                label: "Hair sway",
                hint: "Strands follow with a lag",
                default: Mode::Auto,
                motion: Some(Motion::Sway),
            },
            RowDef {
                id: "head_spring",
                label: "Head spring",
                hint: "Head turn settles with a slight bounce",
                default: Mode::Auto,
                motion: Some(Motion::Spring),
            },
            RowDef {
                id: "hat_fit",
                label: "Hat fit",
                hint: "Hat stays on the head",
                default: Mode::Auto,
                motion: None,
            },
        ],
    },
    RegionDef {
        key: "body",
        name: "Body",
        hint: "Breath, hips, turn and stance",
        rows: &[
            RowDef {
                id: "breathing",
                label: "Breath & bob",
                hint: "Calm body motion while idle",
                default: Mode::Auto,
                motion: Some(Motion::Breath),
            },
            RowDef {
                id: "hip_sway",
                label: "Hip sway",
                hint: "Weight shifts softly to the side",
                default: Mode::Auto,
                motion: None,
            },
            RowDef {
                id: "body_turn",
                label: "3D turn",
                hint: "Shoulders and silhouette turn along",
                default: Mode::Auto,
                motion: None,
            },
            RowDef {
                id: "leg_ik",
                label: "Stance & knees",
                hint: "Feet stay on the ground",
                default: Mode::Auto,
                motion: None,
            },
        ],
    },
    RegionDef {
        key: "clothing",
        name: "Clothing",
        hint: "Fabrics, hems and loose sleeves",
        rows: &[
            RowDef {
                id: "skirt_physics",
                label: "Skirt physics",
                hint: "Hem swings behind, waist stays put",
                default: Mode::Auto,
                motion: None,
            },
            RowDef {
                id: "sleeve_physics",
                label: "Sleeve physics",
                hint: "Loose fabric follows the arm with a lag",
                default: Mode::Auto,
                motion: None,
            },
        ],
    },
    RegionDef {
        key: "accessory",
        name: "Accessories",
        hint: "Charms, pins and small figures",
        rows: &[
            RowDef {
                id: "accessory_physics",
                label: "Accessory physics",
                hint: "Earrings and ribbons swing along",
                default: Mode::Auto,
                motion: Some(Motion::Accessory),
            },
            RowDef {
                id: "pin_eyes",
                label: "Pin eyes",
                hint: "Figures on the hair ornament look around",
                default: Mode::Auto,
                motion: None,
            },
        ],
    },
    RegionDef {
        key: "stage",
        name: "Stage",
        hint: "What the audience sees on top",
        rows: &[
            RowDef {
                id: "hands",
                label: "Hands",
                hint: "Visible hands at the arm ends",
                default: Mode::Auto,
                motion: None,
            },
            RowDef {
                id: "chibi",
                label: "Chibi",
                hint: "Compact stage figure",
                default: Mode::Off,
                motion: None,
            },
            RowDef {
                id: "cast_shadow",
                label: "Drop shadow",
                hint: "Soft shadow under the figure",
                default: Mode::Auto,
                motion: None,
            },
            RowDef {
                id: "toon_marks",
                label: "Toon marks",
                hint: "Short comic marks on actions",
                default: Mode::Off,
                motion: None,
            },
            RowDef {
                id: "cues",
                label: "Action cues",
                hint: "Trigger predefined entrances",
                default: Mode::Off,
                motion: None,
            },
        ],
    },
];

const MAX_ROWS: usize = 5;
const MODE_OPTIONS: [(&str, Mode); 3] =
    [("Auto", Mode::Auto), ("On", Mode::On), ("Off", Mode::Off)];
const INTENSITY_OPTIONS: [Intensity; 3] = [Intensity::Calm, Intensity::Natural, Intensity::Lively];

struct State {
    modes: [[Mode; MAX_ROWS]; 6],
    intensities: [Intensity; 6],
    region: Option<usize>,
    /// The row whose drawn movement the preview shows. `None` is the idle breath.
    focus: Option<(usize, usize)>,
    preset: Preset,
    dark: bool,
    reduce_motion: bool,
    backdrop: Backdrop,
    preview: PreviewState,
}

/// The rendered right-hand bust. The drawn frames loop at the selected movement's own pace
/// while the app runs; headless runs hold the centered frame so snapshots stay deterministic.
struct PreviewState {
    frames: Vec<Pixels>,
    index: usize,
    current: Pixels,
    motion: Option<Motion>,
    idle: bool,
    mode: Mode,
    amplitude: f32,
    animating: bool,
}

/// The drawn input for the preview: motion, idle flag, caption mode, amplitude. Auto
/// previews at 85 % of the chosen intensity, On at full intensity, Off holds the rest pose.
/// A row without a drawn movement holds the rest pose at zero amplitude.
fn preview_input(
    focus: Option<(usize, usize)>,
    modes: &[[Mode; MAX_ROWS]; 6],
    intensities: &[Intensity; 6],
) -> (Option<Motion>, bool, Mode, f32) {
    let (motion, mode, intensity) = match focus {
        Some((region, row)) if REGIONS.get(region).and_then(|r| r.rows.get(row)).is_some() => (
            REGIONS[region].rows[row].motion,
            modes[region][row],
            intensities[region],
        ),
        _ => (Some(Motion::Breath), Mode::Auto, intensities[2]),
    };
    let base = match intensity {
        Intensity::Calm => 0.55,
        Intensity::Natural => 0.8,
        Intensity::Lively => 1.0,
    };
    let gain = if motion.is_none() {
        0.0
    } else {
        match mode {
            Mode::Auto => 0.85,
            Mode::On => 1.0,
            Mode::Off => 0.0,
        }
    };
    (motion, focus.is_none(), mode, base * gain)
}

impl PreviewState {
    fn for_state(
        focus: Option<(usize, usize)>,
        modes: &[[Mode; MAX_ROWS]; 6],
        intensities: &[Intensity; 6],
        frozen: bool,
    ) -> Self {
        let (motion, idle, mode, amplitude) = preview_input(focus, modes, intensities);
        let frames = match (motion, amplitude) {
            (Some(motion), amplitude) if amplitude > 0.001 => preview::frames(motion, amplitude),
            _ => vec![preview::neutral()],
        };
        let animating = !frozen && frames.len() > 1;
        let index = frames.len() / 2;
        let current = frames[index].clone();
        Self {
            frames,
            index,
            current,
            motion,
            idle,
            mode,
            amplitude: if motion.is_some() && amplitude > 0.001 {
                amplitude
            } else {
                0.0
            },
            animating,
        }
    }

    fn same_input(&self, motion: Option<Motion>, idle: bool, mode: Mode, amplitude: f32) -> bool {
        self.motion == motion
            && self.idle == idle
            && self.mode == mode
            && (self.amplitude - amplitude).abs() < 0.001
    }
}

impl State {
    /// Rebuilds the preview only when its drawn input changed, so unrelated switches do not
    /// re-rasterize the loop frames.
    fn sync_preview(&mut self) {
        let (motion, idle, mode, amplitude) =
            preview_input(self.focus, &self.modes, &self.intensities);
        if self.preview.same_input(motion, idle, mode, amplitude) {
            let was_animating = self.preview.animating;
            self.preview.animating = !self.reduce_motion && self.preview.frames.len() > 1;
            // Reduced motion stops on the moved center frame, not on whichever half-step the
            // loop happened to show when the switch flipped.
            if was_animating && !self.preview.animating && self.preview.frames.len() > 1 {
                let center = self.preview.frames.len() / 2;
                self.preview.index = center;
                self.preview.current = self.preview.frames[center].clone();
            }
            return;
        }
        self.preview = PreviewState::for_state(
            self.focus,
            &self.modes,
            &self.intensities,
            self.reduce_motion,
        );
    }
}

// Evidence hook: `FEATURE_STUDIO_BACKDROP=aurora|silk|prism|none` starts the headless
// snapshot on a given animated backdrop without driving the segmented control.
fn initial_backdrop() -> Backdrop {
    match std::env::var("FEATURE_STUDIO_BACKDROP").as_deref() {
        Ok("aurora") => Backdrop::Aurora,
        Ok("prism") => Backdrop::Prism,
        Ok("none") => Backdrop::None,
        _ => Backdrop::Silk,
    }
}

impl Default for State {
    fn default() -> Self {
        let mut modes = [[Mode::Auto; MAX_ROWS]; 6];
        for (r, region) in REGIONS.iter().enumerate() {
            for (i, row) in region.rows.iter().enumerate() {
                modes[r][i] = row.default;
            }
        }
        let intensities = [Intensity::Natural; 6];
        let preview = PreviewState::for_state(None, &modes, &intensities, false);
        State {
            modes,
            intensities,
            region: None,
            focus: None,
            preset: Preset::Natural,
            dark: true,
            reduce_motion: false,
            backdrop: initial_backdrop(),
            preview,
        }
    }
}

impl State {
    fn set_mode(&mut self, region: usize, row: usize, mode: Mode) {
        self.focus = Some((region, row));
        if let Some(slot) = self.modes.get_mut(region).and_then(|r| r.get_mut(row))
            && *slot != mode
        {
            *slot = mode;
            self.preset = Preset::Custom;
        }
        self.sync_preview();
    }

    fn set_intensity(&mut self, region: usize, intensity: Intensity) {
        if let Some(slot) = self.intensities.get_mut(region)
            && *slot != intensity
        {
            *slot = intensity;
            self.preset = Preset::Custom;
        }
        if self.focus.is_none_or(|(r, _)| r != region) {
            self.focus = Some((region, 0));
        }
        self.sync_preview();
    }

    fn apply_preset(&mut self, preset: Preset) {
        self.preset = preset;
        for (r, region) in REGIONS.iter().enumerate() {
            self.intensities[r] = match preset {
                Preset::Calm => Intensity::Calm,
                Preset::Lively => Intensity::Lively,
                _ => Intensity::Natural,
            };
            for (i, row) in region.rows.iter().enumerate() {
                self.modes[r][i] = row.default;
            }
        }
        if preset == Preset::Stage {
            for (r, region) in REGIONS.iter().enumerate() {
                for (i, row) in region.rows.iter().enumerate() {
                    if matches!(row.id, "hands" | "cast_shadow" | "toon_marks" | "cues") {
                        self.modes[r][i] = Mode::On;
                    }
                }
            }
        }
        self.sync_preview();
    }

    fn toggle_region(&mut self, region: usize) {
        self.region = if self.region == Some(region) {
            None
        } else {
            Some(region)
        };
        // Opening a region previews its first row unless a row of that region already has
        // focus. Clearing the filter leaves the last previewed row alone.
        if self.region == Some(region) && self.focus.is_none_or(|(focused, _)| focused != region) {
            self.focus = Some((region, 0));
        }
        self.sync_preview();
    }

    fn reset(&mut self) {
        let dark = self.dark;
        let reduce_motion = self.reduce_motion;
        let backdrop = self.backdrop;
        *self = State::default();
        self.dark = dark;
        self.reduce_motion = reduce_motion;
        self.backdrop = backdrop;
        self.sync_preview();
    }

    fn counts(&self) -> (usize, usize, usize) {
        let mut on = 0;
        let mut auto = 0;
        let mut off = 0;
        for (r, region) in REGIONS.iter().enumerate() {
            for i in 0..region.rows.len() {
                match self.modes[r][i] {
                    Mode::On => on += 1,
                    Mode::Auto => auto += 1,
                    Mode::Off => off += 1,
                }
            }
        }
        (on, auto, off)
    }
}

#[derive(Clone, Copy)]
struct Paint {
    k: &'static Kit,
    accent: Color,
}

// The opencode kit with its blue accent replaced by the one coral accent the spec allows.
// theme::kit caches by blend mode, so the override is cached the same way.
fn kit(dark: bool) -> &'static Kit {
    static KITS: [OnceLock<Kit>; 2] = [const { OnceLock::new() }; 2];
    KITS[dark as usize].get_or_init(|| {
        let mut k = theme::kit(dark).clone();
        let accent = rune::color::hex(if dark { "#fc533a" } else { "#da3319" })
            .expect("accent hex is valid");
        k.c.bg_accent = accent;
        k.c.text_accent = accent;
        k.c.icon_accent = accent;
        k.c.border_focus = accent;
        k
    })
}

impl Paint {
    fn new(dark: bool) -> Self {
        let k = kit(dark);
        Self {
            k,
            accent: k.c.text_accent,
        }
    }
}

fn view(s: &State, cx: &mut Cx<State>) -> El {
    cx.reduced_motion(s.reduce_motion);
    // Below 700 pt the sidebar switches to a compact rhythm so the full column fits at the
    // declared 860 x 620 minimum instead of scrolling and clipping its last rows.
    let compact = cx.window_size().1 < 700.0;
    // The preview rail costs 236 pt. At 1000 pt the row hints already wrap to two lines and
    // the first card cuts off, so only the default 1080 pt window and wider show it. The
    // 860 x 620 layout keeps its previous two-column geometry.
    let wide = cx.window_size().0 >= 1080.0;
    let p = Paint::new(s.dark);
    let scrim = if s.dark { 0.6 } else { 0.7 };
    col()
        .key("window")
        .w_full()
        .h_full()
        .fill(p.k.c.page)
        .child(
            backgrounds::layer(s.backdrop, s.dark, s.reduce_motion)
                .absolute(0.0, 0.0)
                .w_full()
                .h_full(),
        )
        .child(
            el().key("scrim")
                .absolute(0.0, 0.0)
                .w_full()
                .h_full()
                .fill(p.k.c.page.alpha(scrim))
                .a11y_hidden(),
        )
        .child(
            row()
                .key("app")
                .w_full()
                .h_full()
                .child(sidebar(s, p, compact))
                .child(main_panel(s, p, wide)),
        )
}

fn sidebar(s: &State, p: Paint, compact: bool) -> El {
    col()
        .key("sidebar")
        .w(SIDEBAR_W)
        .min_w(SIDEBAR_W)
        .shrink_by(0.0)
        .h_full()
        .padding(if compact { 12.0 } else { 16.0 })
        .gap(if compact { 8.0 } else { 12.0 })
        .scroll(ScrollSpec {
            stick_bottom: false,
        })
        .scroll_edge_fade(10.0)
        .child(brand(p))
        .child(body_map(s, p, compact))
        .child(legend(s, p, compact))
        .child(presets(s, p, compact))
        .child(display_options(s, p, compact))
        .child(backdrop_options(s, p, compact))
}

fn brand(p: Paint) -> El {
    static MARK: OnceLock<Pixels> = OnceLock::new();
    let pixels = MARK.get_or_init(|| {
        let image = brand::icon();
        Pixels::from_rgba(image.width(), image.height(), image.into_raw())
    });
    let mut mark = el()
        .key("brand-mark")
        .size(34.0, 34.0)
        .radius(8.0)
        .pixels(pixels)
        .a11y_hidden();
    for shadow in &p.k.elevation.button_contrast {
        mark = mark.box_shadow(*shadow);
    }
    row()
        .key("brand")
        .w_full()
        .center_y()
        .gap(10.0)
        .child(mark)
        .child(
            col()
                .key("brand-text")
                .gap(1.0)
                .child(
                    text(brand::name())
                        .key("brand-name")
                        .font(TextStyle::new(14.0, 600.0).lh(18.0))
                        .color(p.k.c.text_base),
                )
                .child(
                    text("Feature Studio")
                        .key("brand-sub")
                        .font(DESCRIPTION)
                        .color(p.k.c.text_muted),
                ),
        )
}

fn body_map(s: &State, p: Paint, compact: bool) -> El {
    let ink = p.k.c.text_base;
    // A light card washes out low-alpha ink faster than a dark one; keep the figure legible.
    let boost = if p.k.dark { 1.0 } else { 1.8 };
    let silhouette = ink.alpha(0.10 * boost);
    let skin = ink.alpha(0.18 * boost);
    let hair = ink.alpha(0.26 * boost);
    let cloth = ink.alpha(0.20 * boost);
    let mut figure = el().key("body-map").w_full().h(200.0);
    for shape in [
        ("fig-hair", 88.0, 2.0, 68.0, 46.0, 23.0, hair),
        ("fig-hair-l", 82.0, 18.0, 12.0, 40.0, 6.0, hair),
        ("fig-hair-r", 150.0, 18.0, 12.0, 40.0, 6.0, hair),
        ("fig-head", 96.0, 10.0, 52.0, 50.0, 24.0, skin),
        ("fig-neck", 114.0, 52.0, 16.0, 12.0, 4.0, skin),
        ("fig-shoulder-l", 84.0, 58.0, 22.0, 22.0, 11.0, silhouette),
        ("fig-shoulder-r", 138.0, 58.0, 22.0, 22.0, 11.0, silhouette),
        ("fig-arm-l", 78.0, 66.0, 13.0, 62.0, 6.0, silhouette),
        ("fig-arm-r", 153.0, 66.0, 13.0, 62.0, 6.0, silhouette),
        ("fig-torso", 86.0, 60.0, 72.0, 68.0, 20.0, silhouette),
        ("fig-skirt", 80.0, 124.0, 84.0, 32.0, 9.0, cloth),
        ("fig-leg-l", 100.0, 154.0, 15.0, 36.0, 7.0, silhouette),
        ("fig-leg-r", 129.0, 154.0, 15.0, 36.0, 7.0, silhouette),
        ("fig-shoe-l", 96.0, 186.0, 22.0, 7.0, 3.0, hair),
        ("fig-shoe-r", 126.0, 186.0, 22.0, 7.0, 3.0, hair),
    ] {
        let (key, x, y, w, h, r, fill) = shape;
        figure = figure.child(
            el().key(key)
                .absolute(x, y)
                .size(w, h)
                .radius(r)
                .fill(fill)
                .a11y_hidden(),
        );
    }
    for (key, x, y, w, h, r) in [
        ("fig-eye-l", 112.0, 30.0, 4.0, 5.0, 2.0),
        ("fig-eye-r", 128.0, 30.0, 4.0, 5.0, 2.0),
        ("fig-mouth", 118.0, 44.0, 8.0, 2.0, 1.0),
    ] {
        figure = figure.child(
            el().key(key)
                .absolute(x, y)
                .size(w, h)
                .radius(r)
                .fill(ink.alpha(0.42 * boost))
                .a11y_hidden(),
        );
    }
    figure = figure.child(
        el().key("fig-floor-shadow")
            .absolute(92.0, 194.0)
            .size(84.0, 10.0)
            .radius(5.0)
            .fill(p.k.c.black.alpha(0.45))
            .blur(6.0)
            .a11y_hidden(),
    );
    for (region, x, y) in [
        (0, 122.0, 46.0),
        (1, 146.0, 24.0),
        (2, 122.0, 96.0),
        (3, 122.0, 140.0),
        (4, 160.0, 112.0),
        (5, 122.0, 183.0),
    ] {
        if s.region == Some(region) {
            figure = figure.child(
                el().key(format!("marker-halo-{}", REGIONS[region].key))
                    .absolute(x - 18.0, y - 18.0)
                    .size(36.0, 36.0)
                    .radius(18.0)
                    .fill(p.accent.alpha(0.18))
                    .blur(4.0)
                    .a11y_hidden(),
            );
        }
        figure = figure.child(marker(s, p, region, x, y));
    }
    let mut card = col()
        .key("map-card")
        .w_full()
        .fill(p.k.c.bg_base)
        .radius(p.k.radius.lg)
        .border(1.0, p.k.c.border_muted)
        .padding(if compact { 8.0 } else { 10.0 })
        .gap(if compact { 6.0 } else { 7.0 })
        .child(
            row()
                .key("map-head")
                .w_full()
                .justify_between()
                .center_y()
                .child(
                    text("Body map")
                        .key("map-title")
                        .font(p.k.ty.ui_medium)
                        .color(p.k.c.text_muted),
                )
                .child(
                    text("6 regions")
                        .key("map-count")
                        .font(p.k.ty.small)
                        .color(p.k.c.text_faint),
                ),
        )
        .child(figure);
    for shadow in &p.k.elevation.raised {
        card = card.box_shadow(*shadow);
    }
    card
}

fn marker(s: &State, p: Paint, region: usize, x: f32, y: f32) -> El {
    let selected = s.region == Some(region);
    let mut marker = el()
        .key(format!("marker-{}", REGIONS[region].key))
        .role("button")
        .label(format!("{} region", REGIONS[region].name))
        .checked(selected)
        .focusable(true)
        .press_on_return()
        .focus_ring(2.0, 2.0, p.accent)
        .size(22.0, 22.0)
        .absolute(x - 11.0, y - 11.0)
        .radius(11.0)
        .fill(if selected { p.accent } else { p.k.c.bg_base })
        .border(
            1.0,
            if selected {
                p.accent
            } else {
                p.k.c.border_base
            },
        )
        .hover(if selected { p.accent } else { p.k.c.hover })
        .on_press(move |s: &mut State| s.toggle_region(region))
        .center();
    for shadow in &p.k.elevation.knob {
        marker = marker.box_shadow(*shadow);
    }
    marker.child(
        text(format!("{}", region + 1))
            .key("marker-num")
            .font(NUMBER)
            .color(if selected {
                p.k.c.text_contrast
            } else {
                p.k.c.text_muted
            })
            .a11y_hidden(),
    )
}

fn legend(s: &State, p: Paint, compact: bool) -> El {
    let mut grid = col().key("legend").w_full().gap(4.0);
    for pair in REGIONS.chunks(if compact { 3 } else { 2 }) {
        let mut line = row()
            .key(format!("legend-row-{}", pair[0].key))
            .w_full()
            .gap(4.0);
        for region in pair {
            let index = REGIONS
                .iter()
                .position(|r| r.key == region.key)
                .unwrap_or(0);
            line = line.child(legend_item(s, p, index, compact));
        }
        grid = grid.child(line);
    }
    grid
}

fn legend_item(s: &State, p: Paint, region: usize, compact: bool) -> El {
    let selected = s.region == Some(region);
    let dot = if compact { 14.0 } else { 18.0 };
    let mut item = el()
        .key(format!("legend-{}", REGIONS[region].key))
        .role("button")
        .label(REGIONS[region].name)
        .checked(selected)
        .focusable(true)
        .press_on_return()
        .focus_ring(2.0, 2.0, p.accent)
        .h(if compact { 22.0 } else { 30.0 })
        .px(if compact { 2.0 } else { 6.0 })
        .radius(p.k.radius.sm)
        .fill(if selected {
            p.accent.alpha(0.12)
        } else {
            Color::TRANSPARENT
        });
    item = if compact {
        item.grow(1.0).min_w(0.0)
    } else {
        item.w(126.0)
    };
    let mut item = item
        .hover(p.k.c.hover)
        .on_press(move |s: &mut State| s.toggle_region(region))
        .child(
            row()
                .gap(if compact { 4.0 } else { 7.0 })
                .center_y()
                .child(
                    el().size(dot, dot)
                        .radius(dot / 2.0)
                        .fill(if selected {
                            p.accent.alpha(0.22)
                        } else {
                            p.k.c.layer_02
                        })
                        .center()
                        .a11y_hidden()
                        .child(
                            text(format!("{}", region + 1))
                                .font(NUMBER)
                                .color(if selected { p.accent } else { p.k.c.text_muted })
                                .a11y_hidden(),
                        ),
                )
                .child(
                    text(REGIONS[region].name)
                        .key("legend-label")
                        .font(if compact { p.k.ty.small } else { p.k.ty.ui })
                        .color(if selected {
                            p.k.c.text_base
                        } else {
                            p.k.c.text_muted
                        })
                        .truncate()
                        .a11y_hidden(),
                ),
        );
    if selected {
        for shadow in &p.k.elevation.elements {
            item = item.box_shadow(*shadow);
        }
    }
    item
}

fn presets(s: &State, p: Paint, compact: bool) -> El {
    col()
        .key("presets")
        .w_full()
        .gap(if compact { 6.0 } else { 8.0 })
        .child(
            row()
                .key("presets-head")
                .w_full()
                .justify_between()
                .center_y()
                .child(
                    text("Character")
                        .key("presets-title")
                        .font(p.k.ty.ui_medium)
                        .color(p.k.c.text_muted),
                )
                .child(
                    text(s.preset.label())
                        .key("presets-current")
                        .font(p.k.ty.small)
                        .color(p.k.c.text_faint),
                ),
        )
        .child(
            row()
                .key("preset-row-1")
                .w_full()
                .gap(6.0)
                .child(preset_button(p, s.preset, Preset::Natural))
                .child(preset_button(p, s.preset, Preset::Calm)),
        )
        .child(
            row()
                .key("preset-row-2")
                .w_full()
                .gap(6.0)
                .child(preset_button(p, s.preset, Preset::Lively))
                .child(preset_button(p, s.preset, Preset::Stage)),
        )
}

fn preset_button(p: Paint, current: Preset, preset: Preset) -> El {
    let selected = current == preset;
    let variant = if selected {
        ButtonVariant::Submit
    } else {
        ButtonVariant::Neutral
    };
    Button::new(preset.label())
        .variant(variant)
        .pressed(selected)
        .on_press(move |s: &mut State| s.apply_preset(preset))
        .build(p.k)
        .key(format!("preset-{}", preset.key()))
        .grow(1.0)
        .min_w(0.0)
        .press_on_return()
}

fn display_options(s: &State, p: Paint, compact: bool) -> El {
    col()
        .key("display-options")
        .w_full()
        .gap(if compact { 2.0 } else { 4.0 })
        .child(
            text("Display")
                .key("display-title")
                .font(p.k.ty.ui_medium)
                .color(p.k.c.text_muted)
                .mb(if compact { 0.0 } else { 2.0 }),
        )
        .child(toggle_row(
            p,
            "option-dark",
            "Dark surface",
            s.dark,
            toggle_dark,
            compact,
        ))
        .child(toggle_row(
            p,
            "option-reduced",
            "Reduce motion",
            s.reduce_motion,
            toggle_reduced_motion,
            compact,
        ))
}

fn backdrop_options(s: &State, p: Paint, compact: bool) -> El {
    let labels: Vec<&str> = Backdrop::ALL.iter().map(|b| b.label()).collect();
    col()
        .key("backdrop-options")
        .w_full()
        .gap(if compact { 4.0 } else { 6.0 })
        .mt(if compact { 2.0 } else { 6.0 })
        .child(
            row()
                .key("backdrop-head")
                .w_full()
                .justify_between()
                .center_y()
                .child(
                    text("Background")
                        .key("backdrop-title")
                        .font(p.k.ty.ui_medium)
                        .color(p.k.c.text_muted),
                )
                .child(
                    text(s.backdrop.label())
                        .key("backdrop-current")
                        .font(p.k.ty.small)
                        .color(p.k.c.text_faint),
                ),
        )
        .child(
            SegmentedControl::new(&labels, Some(s.backdrop.index()))
                .width(Some(268.0))
                .label("Background")
                .on_pick(|s: &mut State, index, _tx| {
                    s.backdrop = Backdrop::ALL[index];
                })
                .build(p.k)
                .key("backdrop"),
        )
}

fn toggle_dark(s: &mut State) {
    s.dark = !s.dark;
}

fn toggle_reduced_motion(s: &mut State) {
    s.reduce_motion = !s.reduce_motion;
    s.sync_preview();
}

fn toggle_row(
    p: Paint,
    key: &'static str,
    label: &'static str,
    on: bool,
    on_press: fn(&mut State),
    compact: bool,
) -> El {
    row()
        .key(key)
        .role("switch")
        .label(label)
        .checked(on)
        .w_full()
        .h(if compact { 30.0 } else { 34.0 })
        .px(4.0)
        .center_y()
        .justify_between()
        .radius(p.k.radius.sm)
        .focusable(true)
        .press_on_return()
        .focus_ring(2.0, 2.0, p.accent)
        .on_press(on_press)
        .child(
            text(label)
                .key("label")
                .font(p.k.ty.ui)
                .color(p.k.c.text_base)
                .a11y_hidden(),
        )
        .child(
            Switch::new(on)
                .build(p.k)
                .key("switch")
                .focusable(false)
                .a11y_hidden(),
        )
}

fn main_panel(s: &State, p: Paint, wide: bool) -> El {
    let mut panel = col()
        .key("panel")
        .grow(1.0)
        .min_w(0.0)
        .min_h(0.0)
        .fill(p.k.c.bg_base)
        .radius(p.k.radius.xl)
        .border(1.0, p.k.c.border_muted)
        .padding(PANEL_PAD)
        .gap(16.0);
    for shadow in &p.k.elevation.floating {
        panel = panel.box_shadow(*shadow);
    }
    let mut panel = panel.child(header(s, p)).child(toolbar(s, p));
    panel = if wide {
        panel.child(
            row()
                .key("workspace")
                .w_full()
                .grow(1.0)
                .min_h(0.0)
                .gap(16.0)
                .child(content(s, p))
                .child(preview_column(s, p)),
        )
    } else {
        panel.child(content(s, p))
    };
    col()
        .key("panel-wrap")
        .grow(1.0)
        .min_w(0.0)
        .min_h(0.0)
        .padding(10.0)
        .child(panel.child(footer(p)))
}

fn preview_column(s: &State, p: Paint) -> El {
    let (label, status) = match s.focus {
        Some((region, row)) => {
            let status = if REGIONS[region].rows[row].motion.is_none() {
                "No drawn preview for this setting".to_owned()
            } else {
                format!(
                    "{} · {}",
                    s.intensities[region].label(),
                    s.modes[region][row].label()
                )
            };
            (REGIONS[region].rows[row].label, status)
        }
        None => (
            "Idle breath",
            format!("Idle · {}", s.intensities[2].label()),
        ),
    };
    let stage = if p.k.dark {
        p.k.c.bg_deep
    } else {
        p.k.c.bg_contrast
    };
    let mut card = col()
        .key("preview-card")
        .w_full()
        .fill(p.k.c.layer_01)
        .radius(p.k.radius.lg)
        .border(1.0, p.k.c.border_muted)
        .padding(12.0)
        .gap(10.0)
        .child(
            row()
                .key("preview-head")
                .w_full()
                .justify_between()
                .center_y()
                .child(
                    text("Preview")
                        .key("preview-title")
                        .font(p.k.ty.ui_medium)
                        .color(p.k.c.text_muted),
                )
                .child(
                    text(s.preview.motion.map_or("No preview", Motion::label))
                        .key("preview-motion")
                        .font(p.k.ty.small)
                        .color(p.k.c.text_faint),
                ),
        )
        .child(
            el().key("preview-stage")
                .w_full()
                .h(212.0)
                .radius(p.k.radius.md)
                .fill(stage)
                .border(1.0, p.k.c.border_muted)
                .center()
                .a11y_hidden()
                .child(
                    el().key("preview-bust")
                        .size(208.0, 208.0)
                        .pixels(&s.preview.current)
                        .a11y_hidden(),
                ),
        )
        .child(
            text(label)
                .key("preview-label")
                .font(p.k.ty.ui)
                .color(p.k.c.text_base)
                .w_full()
                .truncate(),
        )
        .child(
            row()
                .key("preview-status")
                .w_full()
                .gap(6.0)
                .center_y()
                .child(
                    el().size(5.0, 5.0)
                        .radius(2.5)
                        .fill(if s.preview.animating {
                            p.accent
                        } else {
                            p.k.c.text_faint
                        })
                        .a11y_hidden(),
                )
                .child(
                    text(status)
                        .key("preview-state")
                        .font(p.k.ty.small)
                        .color(p.k.c.text_faint)
                        .truncate(),
                ),
        );
    for shadow in &p.k.elevation.raised {
        card = card.box_shadow(*shadow);
    }
    col()
        .key("preview-column")
        .w(236.0)
        .min_w(236.0)
        .child(card)
}

fn header(s: &State, p: Paint) -> El {
    let (on, auto, off) = s.counts();
    let summary = format!("{on} On · {auto} Auto · {off} Off");
    col()
        .key("header")
        .w_full()
        .gap(5.0)
        .child(
            row()
                .key("header-top")
                .w_full()
                .justify_between()
                .center_y()
                .gap(12.0)
                .child(
                    text("Set movement")
                        .key("page-title")
                        .font(HEADLINE)
                        .color(p.k.c.text_base)
                        .grow(1.0)
                        .min_w(0.0),
                )
                .child(Badge::new(summary).build(p.k).key("summary-badge")),
        )
        .child(
            text(if s.preset == Preset::Custom {
                "Custom mix. Auto adapts to the parts that exist."
            } else {
                "Choose what should move. Auto adapts to the model."
            })
            .key("page-sub")
            .font(DESCRIPTION)
            .color(p.k.c.text_muted)
            .w_full()
            .max_w(560.0),
        )
}

fn toolbar(s: &State, p: Paint) -> El {
    let left = if let Some(region) = s.region {
        row()
            .gap(10.0)
            .center_y()
            .child(
                Button::new("← All regions")
                    .variant(ButtonVariant::Ghost)
                    .on_press(|s: &mut State| s.region = None)
                    .build(p.k)
                    .key("clear-filter")
                    .press_on_return(),
            )
            .child(
                text(format!("Region: {}", REGIONS[region].name))
                    .key("filter-name")
                    .font(p.k.ty.ui_medium)
                    .color(p.accent),
            )
    } else {
        row()
            .gap(8.0)
            .center_y()
            .child(el().size(6.0, 6.0).radius(3.0).fill(p.accent).a11y_hidden())
            .child(
                text("All regions")
                    .key("filter-all")
                    .font(p.k.ty.ui_medium)
                    .color(p.k.c.text_muted),
            )
    };
    row()
        .key("toolbar")
        .w_full()
        .h(30.0)
        .justify_between()
        .center_y()
        .child(left)
        .child(
            Button::new("Reset")
                .variant(ButtonVariant::GhostMuted)
                .on_press(|s: &mut State| s.reset())
                .build(p.k)
                .key("reset")
                .press_on_return(),
        )
}

fn content(s: &State, p: Paint) -> El {
    col()
        .key("scroll-body")
        .grow(1.0)
        .min_w(0.0)
        .min_h(0.0)
        .scroll(ScrollSpec {
            stick_bottom: false,
        })
        .scroll_edge_fade(12.0)
        .pb(8.0)
        .child(cards(s, p))
}

fn cards(s: &State, p: Paint) -> El {
    let mut list = col().key("cards").w_full().gap(24.0);
    let mut any = false;
    for (r, region) in REGIONS.iter().enumerate() {
        if let Some(selected) = s.region
            && selected != r
        {
            continue;
        }
        any = true;
        list = list.child(region_section(s, p, r, region).transition(card_motion()));
    }
    if any {
        list
    } else {
        list.child(
            text("No region selected.")
                .font(p.k.ty.body)
                .color(p.k.c.text_muted),
        )
    }
}

fn card_motion() -> Transition {
    let mut motion = Transition::opacity();
    motion.insertion.offset = rune::Vec2::new(0.0, 6.0);
    // Old sections leave almost at once; a long fade ghosted their text over the filtered card.
    motion.removal.offset = rune::Vec2::ZERO;
    motion.springs = SpringPair::new(Spring::new(0.32, 0.0), Spring::new(0.12, 0.0));
    motion
}

fn region_section(s: &State, p: Paint, r: usize, region: &'static RegionDef) -> El {
    col()
        .key(format!("section-{}", region.key))
        .w_full()
        .gap(8.0)
        .child(
            row()
                .key(format!("section-head-{}", region.key))
                .w_full()
                .gap(16.0)
                .flex_wrap()
                .center_y()
                .justify_between()
                .child(
                    col()
                        .key("section-copy")
                        .gap(1.0)
                        .grow(1.0)
                        .min_w(140.0)
                        .child(
                            text(region.name)
                                .key("section-title")
                                .font(CARD_TITLE)
                                .color(p.k.c.text_base),
                        )
                        .child(
                            text(region.hint)
                                .key("section-hint")
                                .font(DESCRIPTION)
                                .color(p.k.c.text_muted)
                                .wrap(),
                        ),
                )
                .child(intensity_control(p, r, s.intensities[r], region.key)),
        )
        .child(region_card(s, p, r, region))
}

fn region_card(s: &State, p: Paint, r: usize, region: &'static RegionDef) -> El {
    let mut body = col().key(format!("rows-{}", region.key)).w_full().py(4.0);
    let count = region.rows.len();
    for (i, def) in region.rows.iter().enumerate() {
        body = body.child(row_entry(s, p, r, i, def));
        if i + 1 < count {
            body = body.child(
                el().key(format!("sep-{}-{i}", region.key))
                    .w_full()
                    .h(1.0)
                    .ml(16.0)
                    .mr(16.0)
                    .fill(p.k.c.border_muted)
                    .a11y_hidden(),
            );
        }
    }
    let mut card = col()
        .key(format!("card-{}", region.key))
        .w_full()
        .fill(p.k.c.layer_01)
        .radius(p.k.radius.lg)
        .border(1.0, p.k.c.border_muted);
    for shadow in &p.k.elevation.raised {
        card = card.box_shadow(*shadow);
    }
    card.child(body)
}

fn intensity_control(p: Paint, region: usize, current: Intensity, prefix: &'static str) -> El {
    let labels: Vec<&str> = INTENSITY_OPTIONS.iter().map(|i| i.label()).collect();
    SegmentedControl::new(&labels, Some(current.index()))
        .width(Some(INTENSITY_W))
        .label(format!("{} intensity", REGIONS[region].name))
        .on_pick(move |s: &mut State, index, _tx| {
            s.set_intensity(region, INTENSITY_OPTIONS[index]);
        })
        .build(p.k)
        .key(format!("intensity-{prefix}"))
}

fn mode_control(
    p: Paint,
    region: usize,
    row_index: usize,
    row_id: &'static str,
    row_label: &'static str,
    current: Mode,
) -> El {
    let labels: Vec<&str> = MODE_OPTIONS.iter().map(|(label, _)| *label).collect();
    SegmentedControl::new(&labels, Some(current.index()))
        .width(Some(MODE_W))
        .label(format!("{row_label} mode"))
        .on_pick(move |s: &mut State, index, _tx| {
            s.set_mode(region, row_index, MODE_OPTIONS[index].1);
        })
        .build(p.k)
        .key(format!("modes-{row_id}"))
}

fn row_entry(s: &State, p: Paint, r: usize, i: usize, def: &'static RowDef) -> El {
    row()
        .key(format!("row-{}", def.id))
        .w_full()
        .min_h(ROW_H)
        .px(16.0)
        .py(8.0)
        .gaps(8.0, 24.0)
        .center_y()
        .justify_between()
        .flex_wrap()
        .child(
            col()
                .key("row-copy")
                .gap(2.0)
                .grow(1.0)
                .min_w(140.0)
                .child(
                    text(def.label)
                        .key("row-label")
                        .font(p.k.ty.ui)
                        .color(p.k.c.text_base),
                )
                .child(
                    text(def.hint)
                        .key("row-hint")
                        .font(DESCRIPTION)
                        .color(p.k.c.text_muted)
                        .wrap(),
                ),
        )
        .child(mode_control(p, r, i, def.id, def.label, s.modes[r][i]))
}

fn footer(p: Paint) -> El {
    col()
        .key("footer")
        .w_full()
        .gap(10.0)
        .child(el().h(1.0).w_full().fill(p.k.c.border_muted).a11y_hidden())
        .child(
            row()
                .w_full()
                .center_y()
                .gap(7.0)
                .child(
                    el().size(5.0, 5.0)
                        .radius(2.5)
                        .fill(p.k.c.text_faint)
                        .a11y_hidden(),
                )
                .child(
                    text("Preview only · no rig or export changes")
                        .key("footer-note")
                        .font(p.k.ty.small)
                        .color(p.k.c.text_faint),
                ),
        )
}

/// Loops the drawn preview frames at the selected movement's cycle time while the app is
/// live. Headless runs hold the centered frame, so `--snap` evidence stays independent of the
/// virtual clock.
fn poll(s: &mut State, t: f64, tx: &mut Tx) -> bool {
    let preview = &mut s.preview;
    if preview.frames.len() < 2 || !preview.animating {
        return false;
    }
    let center = preview.frames.len() / 2;
    if rune::is_headless() {
        if preview.index != center {
            preview.index = center;
            preview.current = preview.frames[center].clone();
            return true;
        }
        return false;
    }
    let count = preview.frames.len();
    let fps = preview
        .motion
        .map_or(20.0, |motion| count as f64 / motion.loop_seconds());
    let index = ((t * fps) as usize + center) % count;
    tx.wake_after(Duration::from_millis(45));
    if index == preview.index {
        return false;
    }
    preview.index = index;
    preview.current = preview.frames[index].clone();
    true
}

fn main() {
    static TITLE: OnceLock<String> = OnceLock::new();
    rune::set_app_icon(brand::ICON).expect("invalid application icon");
    let mut spec = AppSpec::new(
        TITLE.get_or_init(|| brand::title("Feature Studio")),
        (1080.0, 720.0),
        State::default,
        view,
    );
    spec.min_size = Some((860.0, 620.0));
    spec.fonts = theme::FONTS;
    spec.families = theme::FAMILIES;
    spec.poll = Some(poll);
    rune::run(spec);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn preview_modes_scale_the_chosen_intensity() {
        let mut modes = [[Mode::Auto; MAX_ROWS]; 6];
        let intensities = [Intensity::Lively; 6];
        let (motion, idle, mode, amplitude) = preview_input(Some((0, 0)), &modes, &intensities);
        assert_eq!(motion, Some(Motion::EyeShape));
        assert!(!idle);
        assert_eq!(mode, Mode::Auto);
        assert!((amplitude - 0.85).abs() < f32::EPSILON);

        modes[0][0] = Mode::On;
        assert!((preview_input(Some((0, 0)), &modes, &intensities).3 - 1.0).abs() < f32::EPSILON);

        modes[0][0] = Mode::Off;
        assert_eq!(preview_input(Some((0, 0)), &modes, &intensities).3, 0.0);
    }

    #[test]
    fn idle_preview_follows_the_body_intensity() {
        let modes = [[Mode::Auto; MAX_ROWS]; 6];
        let mut intensities = [Intensity::Natural; 6];
        let (motion, idle, mode, amplitude) = preview_input(None, &modes, &intensities);
        assert_eq!(motion, Some(Motion::Breath));
        assert!(idle);
        assert_eq!(mode, Mode::Auto);
        assert!((amplitude - 0.68).abs() < 0.001);

        intensities[2] = Intensity::Calm;
        let calm = preview_input(None, &modes, &intensities).3;
        assert!((calm - 0.4675).abs() < 0.001);
    }

    #[test]
    fn only_rows_with_a_drawn_counterpart_animate() {
        let supported = [
            "eye_shapes",
            "mouth_shapes",
            "blink",
            "gaze_idle",
            "hair_sway",
            "head_spring",
            "breathing",
            "accessory_physics",
        ];
        for region in &REGIONS {
            for row in region.rows {
                assert_eq!(
                    row.motion.is_some(),
                    supported.contains(&row.id),
                    "{}",
                    row.id
                );
            }
        }
    }

    #[test]
    fn rows_without_a_drawn_preview_hold_the_rest_pose() {
        let modes = [[Mode::Auto; MAX_ROWS]; 6];
        let intensities = [Intensity::Natural; 6];
        let (motion, idle, mode, amplitude) = preview_input(Some((2, 3)), &modes, &intensities);
        assert_eq!(motion, None, "Leg IK has no drawn counterpart");
        assert!(!idle);
        assert_eq!(mode, Mode::Auto);
        assert_eq!(amplitude, 0.0);

        let preview = PreviewState::for_state(Some((2, 3)), &modes, &intensities, false);
        assert_eq!(preview.frames.len(), 1);
        assert!(!preview.animating);

        let mut state = State::default();
        state.set_mode(2, 3, Mode::On);
        assert_eq!(state.preview.motion, None);
        assert!(!state.preview.animating);
    }

    #[test]
    fn filtering_keeps_the_previewed_row_when_it_is_already_in_the_region() {
        let mut state = State::default();
        assert!(state.focus.is_none());
        state.toggle_region(3);
        assert_eq!(state.focus, Some((3, 0)));
        state.set_mode(3, 1, Mode::On);
        assert_eq!(state.focus, Some((3, 1)));
        state.toggle_region(3);
        assert_eq!(
            state.focus,
            Some((3, 1)),
            "closing the filter keeps the focus"
        );
        state.toggle_region(3);
        assert_eq!(
            state.focus,
            Some((3, 1)),
            "reopening the same region keeps the focus"
        );
        state.toggle_region(0);
        assert_eq!(
            state.focus,
            Some((0, 0)),
            "another region previews its first row"
        );
    }
}
