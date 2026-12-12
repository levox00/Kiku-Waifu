use super::*;
use std::path::PathBuf;
use std::sync::{
    atomic::{AtomicUsize, Ordering},
    Arc,
};
use winit::platform::windows::EventLoopBuilderExtWindows;

const TIMES: [f32; 8] = [0., 0.125, 0.25, 0.375, 0.42, 0.5, 0.75, 0.875];

fn portrait_region(pixels: &image::RgbaImage, rect: egui::Rect, scale: f32) -> image::RgbaImage {
    let center = rect.center() * scale;
    let half = (rect.width().min(rect.height()) * scale * 0.49) as u32;
    image::imageops::crop_imm(
        pixels,
        center.x as u32 - half,
        center.y as u32 - half,
        2 * half,
        2 * half,
    )
    .to_image()
}

fn screenshot(ctx: &egui::Context) -> Option<image::RgbaImage> {
    let image = ctx.input(|i| {
        i.events.iter().find_map(|e| match e {
            egui::Event::Screenshot { image, .. } => Some(image.clone()),
            _ => None,
        })
    })?;
    let rgba = image.pixels.iter().flat_map(|p| p.to_array()).collect();
    image::RgbaImage::from_raw(image.width() as u32, image.height() as u32, rgba)
}

fn native_options() -> eframe::NativeOptions {
    eframe::NativeOptions {
        renderer: eframe::Renderer::Glow,
        viewport: egui::ViewportBuilder::default().with_inner_size([850., 590.]),
        event_loop_builder: Some(Box::new(|b| {
            b.with_any_thread(true);
        })),
        ..Default::default()
    }
}

struct Capture {
    ui: Features,
    output: PathBuf,
    frame: usize,
    waiting: bool,
    saved: Arc<AtomicUsize>,
    times: Vec<f32>,
}

impl eframe::App for Capture {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        let samples = self.times.len();
        if self.frame >= ALL.len() * samples {
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            return;
        }
        self.ui.index = self.frame / samples;
        self.ui.phase = self.times[self.frame % samples];
        self.ui.playing = false;
        let rect = self.ui.show(ctx);
        if self.waiting {
            if let Some(pixels) = screenshot(ctx) {
                if self.frame == 0 {
                    pixels.save(self.output.join("auswahl.png")).unwrap();
                }
                let roi = portrait_region(&pixels, rect, ctx.pixels_per_point());
                assert!(roi.pixels().all(|p| p[0] == p[1] && p[1] == p[2]));
                assert!(roi.pixels().any(|p| p[0] > 240));
                roi.save(self.output.join(format!(
                    "{}-{}.png",
                    self.ui.index,
                    self.frame % samples
                )))
                .unwrap();
                self.frame += 1;
                self.saved.store(self.frame, Ordering::SeqCst);
                self.waiting = false;
                if self.frame == ALL.len() * samples {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                    return;
                }
            }
        } else {
            ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
            self.waiting = true;
        }
        ctx.request_repaint();
    }
}

#[test]
#[ignore = "renders the actual function selector into a visible Windows window"]
fn capture_monochrome_functions() {
    let dest = PathBuf::from(std::env::var_os("APEX_FEATURE_FRAMES").unwrap());
    std::fs::create_dir(&dest).unwrap();
    let saved = Arc::new(AtomicUsize::new(0));
    let times = if std::env::var_os("APEX_FEATURE_SMOOTH_CAPTURE").is_some() {
        (0..36).map(|i| i as f32 / 36.).collect()
    } else {
        TIMES.to_vec()
    };
    let expected_frames = ALL.len() * times.len();
    let count = saved.clone();
    eframe::run_native(
        &crate::brand::title("Funktionsauswahl"),
        native_options(),
        Box::new(move |_| {
            Ok(Box::new(Capture {
                ui: Features::default(),
                output: dest,
                frame: 0,
                waiting: false,
                saved: count,
                times,
            }))
        }),
    )
    .unwrap();
    assert_eq!(saved.load(Ordering::SeqCst), expected_frames);
}

const TILTS: [(&str, usize, f32); 3] = [("z0", 0, 0.), ("z-plus", 2, 0.25), ("z-minus", 2, 0.75)];
const CORNERS: [(&str, f32, f32); 4] = [
    ("left-up", -1., 1.),
    ("right-up", 1., 1.),
    ("left-down", -1., -1.),
    ("right-down", 1., -1.),
];

#[derive(Clone, Copy)]
enum Gesture {
    Rest,
    Press,
    Move,
    Release,
}

struct DragStudy {
    ui: Features,
    output: PathBuf,
    rect: Option<egui::Rect>,
    tilt: usize,
    corner: usize,
    gesture: Gesture,
    waiting: bool,
}

impl eframe::App for DragStudy {
    fn raw_input_hook(&mut self, _: &egui::Context, input: &mut egui::RawInput) {
        // Isolate only this test window's pointer stream. Preserve viewport/screenshot events.
        use egui::Event::{PointerButton, PointerGone, PointerMoved};
        input
            .events
            .retain(|e| !matches!(e, PointerButton { .. } | PointerMoved(_) | PointerGone));
        let Some(rect) = self.rect else { return };
        if self.waiting || self.tilt == TILTS.len() {
            return;
        }
        let (_, x, y) = CORNERS[self.corner];
        let edge = rect.center() + egui::vec2(x, -y) * (rect.width().min(rect.height()) * 0.46);
        let button = |pos, pressed| PointerButton {
            pos,
            button: egui::PointerButton::Primary,
            pressed,
            modifiers: egui::Modifiers::NONE,
        };
        match self.gesture {
            Gesture::Rest => input.events.push(PointerGone),
            Gesture::Press => input
                .events
                .extend([PointerMoved(rect.center()), button(rect.center(), true)]),
            Gesture::Move => input.events.push(PointerMoved(edge)),
            Gesture::Release => input.events.extend([button(edge, false), PointerGone]),
        }
    }

    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        if self.tilt == TILTS.len() {
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            return;
        }
        let (prefix, index, phase) = TILTS[self.tilt];
        self.ui.index = index;
        self.ui.phase = phase;
        self.ui.playing = false;
        let rect = self.ui.show(ctx);
        if self.rect.replace(rect).is_none() {
            ctx.request_repaint();
            return;
        }
        if matches!(self.gesture, Gesture::Press) {
            // Press and pointer movement deliberately happen on different input frames.
            self.gesture = Gesture::Move;
        } else if !self.waiting {
            ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
            self.waiting = true;
        } else if let Some(window) = screenshot(ctx) {
            let corner = CORNERS[self.corner].0;
            let name = match self.gesture {
                Gesture::Rest => format!("{prefix}-rest"),
                Gesture::Move => format!("{prefix}-{corner}"),
                Gesture::Release => format!("{prefix}-{corner}-release"),
                Gesture::Press => unreachable!(),
            };
            let roi = portrait_region(&window, rect, ctx.pixels_per_point());
            roi.save(self.output.join(format!("{name}.png"))).unwrap();
            self.gesture = match self.gesture {
                Gesture::Rest => Gesture::Press,
                Gesture::Move => Gesture::Release,
                Gesture::Release if self.corner + 1 == CORNERS.len() => {
                    self.corner = 0;
                    self.tilt += 1;
                    Gesture::Rest
                }
                Gesture::Release => {
                    self.corner += 1;
                    Gesture::Press
                }
                Gesture::Press => unreachable!(),
            };
            self.waiting = false;
        }
        ctx.request_repaint();
    }
}

#[test]
#[ignore = "renders real egui pointer drags in a visible Windows selector"]
fn capture_diagonal_drags() {
    let dest = PathBuf::from(std::env::var_os("APEX_DIAGONAL_FRAMES").unwrap());
    std::fs::create_dir(&dest).unwrap();
    let output = dest.clone();
    eframe::run_native(
        &crate::brand::title("Diagonale Kopfbewegung"),
        native_options(),
        Box::new(move |_| {
            Ok(Box::new(DragStudy {
                ui: Features::default(),
                output,
                rect: None,
                tilt: 0,
                corner: 0,
                gesture: Gesture::Rest,
                waiting: false,
            }))
        }),
    )
    .unwrap();
    let read = |key: &str| {
        image::open(dest.join(format!("{key}.png")))
            .unwrap()
            .to_luma8()
    };
    let mut measurements = Vec::new();
    let mut corners = Vec::new();
    for (tilt, _, _) in TILTS {
        let rest = read(&format!("{tilt}-rest"));
        for (corner, _, _) in CORNERS {
            let key = format!("{tilt}-{corner}");
            let held = read(&key);
            let release = read(&format!("{key}-release"));
            // Require a material change in the portrait and exact return after each separate drag.
            assert_eq!(rest.dimensions(), held.dimensions());
            assert!(
                rest == release,
                "{key}: released portrait differs from its paused base"
            );
            let changed = changed_pixels(&held, &rest);
            assert!(changed > 1000, "{key}: pointer did not move the portrait");
            measurements
                .push(json!({"pose":key,"changedFromRestPx":changed,"changedAfterReleasePx":0}));
            corners.push((key, held));
        }
    }
    let mut pairs = Vec::new();
    for (i, (name, image)) in corners.iter().enumerate() {
        for (other, second) in &corners[..i] {
            let changed = changed_pixels(image, second);
            assert!(
                changed > 1000,
                "{name} and {other}: corner or tilt collapsed"
            );
            pairs.push(json!({"first":name,"second":other,"changedPx":changed}));
        }
    }
    let report = json!({"measurement":"Luminance differs by more than 8/255 on native viewport crops; release equality compares all grayscale bytes.","corners":measurements,"pairs":pairs});
    std::fs::write(
        dest.join("measurements.json"),
        serde_json::to_vec_pretty(&report).unwrap(),
    )
    .unwrap();
}

fn changed_pixels(a: &image::GrayImage, b: &image::GrayImage) -> usize {
    assert_eq!(a.dimensions(), b.dimensions());
    a.as_raw()
        .iter()
        .zip(b.as_raw())
        .filter(|(p, q)| p.abs_diff(**q) > 8)
        .count()
}
