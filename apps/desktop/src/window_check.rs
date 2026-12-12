use super::*;
use serde::Deserialize;
use std::path::Path;
use winit::platform::windows::EventLoopBuilderExtWindows;
mod blink;

#[derive(Clone, Deserialize)]
struct Case {
    path: PathBuf,
    manual: PathBuf,
    values: Pose,
    output: PathBuf,
}

struct Check {
    app: Creator,
    cases: Vec<Case>,
    index: usize,
    stage: u8,
    started: Instant,
    complete: Arc<std::sync::atomic::AtomicBool>,
}

impl eframe::App for Check {
    fn update(&mut self, ctx: &egui::Context, frame: &mut eframe::Frame) {
        self.app.update(ctx, frame);
        assert!(
            self.started.elapsed().as_secs() < 60,
            "{}",
            self.app.message
        );
        assert!(
            !self.app.message.starts_with("Fehler"),
            "{}",
            self.app.message
        );
        let case = &self.cases[self.index];
        let Some(p) = self.app.model.clone() else {
            return;
        };
        match self.stage {
            0 if self.app.worker.is_none() => {
                for i in 0..p.frames.len() {
                    let golden = project::decode(
                        &std::fs::read(p.directory.join(format!("preview/frames/{i:06}.png")))
                            .unwrap(),
                    )
                    .unwrap();
                    assert_eq!(p.frame(i).unwrap().pixels, golden.pixels);
                }
                self.app.seek(ctx, 320);
                assert_eq!(self.app.values, p.frames[p.frame_index(320)].applied);
                self.app.seek(ctx, 80);
                assert_eq!(self.app.values, p.frames[p.frame_index(80)].applied);
                self.app.toggle(ctx, p.duration);
                self.stage = 4;
            }
            4 if self.app.position >= 160 => {
                self.app.toggle(ctx, p.duration);
                assert!(self.app.playing.is_none());
                self.app.scrub(ctx, 333);
                self.stage = 1;
            }
            1 if self.app.worker.is_none() && self.app.next_pose.is_none() => {
                for (id, value) in &case.values {
                    if id != "ParamAngleX" && id != "ParamMouthOpenY" {
                        assert!(
                            (self.app.values[id] - value).abs() < 1e-8,
                            "case {} {id}: {} vs {} at {} ms, frame {:?}, status {}",
                            self.index,
                            self.app.values[id],
                            value,
                            self.app.position,
                            self.app.frame,
                            self.app.message
                        );
                    }
                }
                self.app.values.insert("ParamAngleX".into(), 17.);
                self.app.values.insert("ParamMouthOpenY".into(), 0.7);
                self.app.manual(ctx);
                self.stage = 2;
            }
            2 if self.app.message == "Freie Pose" => {
                let expected = project::decode(&std::fs::read(&case.manual).unwrap()).unwrap();
                let manual = p.pose(&case.values).unwrap();
                assert_eq!(manual.pixels, expected.pixels, "free pose disagreement");
                assert_ne!(manual.pixels, p.frame(0).unwrap().pixels);
                assert_eq!(self.app.texture.as_ref().unwrap().size(), manual.size);
                ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
                self.stage = 3;
            }
            3 => {
                let image = ctx.input(|i| {
                    i.events.iter().find_map(|e| match e {
                        egui::Event::Screenshot { image, .. } => Some(image.clone()),
                        _ => None,
                    })
                });
                if let Some(image) = image {
                    let rgba: Vec<u8> = image.pixels.iter().flat_map(|p| p.to_array()).collect();
                    image::save_buffer(
                        &case.output,
                        &rgba,
                        image.width() as u32,
                        image.height() as u32,
                        image::ColorType::Rgba8,
                    )
                    .unwrap();
                    if self.index + 1 == self.cases.len() {
                        self.complete
                            .store(true, std::sync::atomic::Ordering::SeqCst);
                        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                    } else {
                        self.index += 1;
                        self.app.open(ctx, self.cases[self.index].path.clone());
                        self.stage = 0;
                    }
                }
            }
            _ => {}
        }
        ctx.request_repaint_after(Duration::from_millis(30));
    }
}

#[test]
#[ignore = "requires a Windows display and local projects in APEX_WINDOW_CASES"]
fn native_window() {
    let path = std::env::var_os("APEX_WINDOW_CASES").unwrap();
    let cases: Vec<Case> =
        serde_json::from_slice(&std::fs::read(Path::new(&path)).unwrap()).unwrap();
    let complete = Arc::new(std::sync::atomic::AtomicBool::new(false));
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
            Ok(Box::new(Check {
                app,
                cases,
                index: 0,
                stage: 0,
                started: Instant::now(),
                complete: status,
            }))
        }),
    )
    .unwrap();
    assert!(complete.load(std::sync::atomic::Ordering::SeqCst));
}
