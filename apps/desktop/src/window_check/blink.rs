use super::*;
use std::io::Write;
use std::sync::atomic::{AtomicBool, Ordering};

struct BlinkCheck {
    app: Creator,
    cases: Vec<Case>,
    index: usize,
    phase: u8,
    start: Instant,
    complete: Arc<AtomicBool>,
}

impl eframe::App for BlinkCheck {
    fn update(&mut self, ctx: &egui::Context, frame: &mut eframe::Frame) {
        self.app.update(ctx, frame);
        assert!(self.start.elapsed().as_secs() < 90, "{}", self.app.message);
        assert!(
            !self.app.message.starts_with("Fehler"),
            "{}",
            self.app.message
        );
        let case = &self.cases[self.index];
        let Some(p) = self.app.model.clone() else {
            return;
        };
        if self.app.opening {
            return;
        }
        match self.phase {
            0 => {
                let mut missing = (*p).clone();
                missing.parameters.retain(|a| a.id != "ParamEyeROpen");
                assert!(!actions::available(&missing));
                assert!(actions::blink(&missing, &case.values).is_err());
                self.app.values = case.values.clone();
                self.app.manual(ctx);
                self.phase = 1;
            }
            1 if self.app.message == "Freie Pose" => {
                self.app.change_track(ctx, true, None, false);
                self.phase = 2;
            }
            2 if self.app.playing.is_none() && self.app.position == 280 => {
                assert_eq!(self.app.values, case.values);
                assert!(p.clip.is_some());
                assert_eq!(p.frames.len(), 8);
                let mut results = Vec::new();
                for (i, f) in p.frames.iter().enumerate() {
                    let golden = case.manual.join(format!("{i}.png"));
                    let expected = project::decode(&std::fs::read(golden).unwrap()).unwrap();
                    assert_eq!(p.frame(i).unwrap().pixels, expected.pixels, "frame {i}");
                    results.push(
                        serde_json::json!({"timeMs":f.time,"pose":f.applied,"pixelMatch":true}),
                    );
                }
                let mut output = std::fs::File::create(case.output.join("frames.json")).unwrap();
                write!(
                    output,
                    "{}",
                    serde_json::to_string_pretty(&results).unwrap()
                )
                .unwrap();
                self.app.scrub(ctx, 120);
                self.phase = 3;
            }
            3 => {
                assert_eq!(self.app.position, 120);
                ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
                self.phase = 4;
            }
            4 => {
                let screenshot = ctx.input(|i| {
                    i.events.iter().find_map(|e| match e {
                        egui::Event::Screenshot { image, .. } => Some(image.clone()),
                        _ => None,
                    })
                });
                if let Some(img) = screenshot {
                    let rgba: Vec<u8> = img.pixels.iter().flat_map(|p| p.to_array()).collect();
                    image::save_buffer(
                        case.output.join("window.png"),
                        &rgba,
                        img.width() as u32,
                        img.height() as u32,
                        image::ColorType::Rgba8,
                    )
                    .unwrap();
                    if self.index + 1 == self.cases.len() {
                        self.complete.store(true, Ordering::SeqCst);
                        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                    } else {
                        self.index += 1;
                        self.app.open(ctx, self.cases[self.index].path.clone());
                        self.phase = 0;
                    }
                }
            }
            _ => {}
        }
        ctx.request_repaint_after(Duration::from_millis(20));
    }
}

#[test]
#[ignore = "requires two local projects, independent render frames and a Windows display"]
fn offline_blink_window() {
    let path = std::env::var_os("APEX_BLINK_CASES").unwrap();
    let cases: Vec<Case> = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
    assert_eq!(cases.len(), 2);
    let complete = Arc::new(AtomicBool::new(false));
    let status = complete.clone();
    let options = eframe::NativeOptions {
        renderer: eframe::Renderer::Glow,
        viewport: egui::ViewportBuilder::default().with_inner_size([920., 660.]),
        event_loop_builder: Some(Box::new(|b| {
            b.with_any_thread(true);
        })),
        ..Default::default()
    };
    eframe::run_native(
        &crate::brand::title("Creator"),
        options,
        Box::new(move |cc| {
            let app = Creator::new(cc, Some(cases[0].path.clone()));
            Ok(Box::new(BlinkCheck {
                app,
                cases,
                index: 0,
                phase: 0,
                start: Instant::now(),
                complete: status,
            }))
        }),
    )
    .unwrap();
    assert!(complete.load(Ordering::SeqCst));
}
