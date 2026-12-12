#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod actions;
#[path = "../../brand.rs"]
mod brand;
mod cubism_motion;
mod cubism_workspace;
mod features;
mod models;
mod playback_probe;
mod project;
#[cfg(all(test, windows))]
mod window_check;

use anyhow::Result;
use eframe::egui::{self, Color32, RichText};
use project::{Pose, Project};
use std::path::PathBuf;
use std::sync::{mpsc, Arc};
use std::time::{Duration, Instant};

enum Loaded {
    Project(Arc<Project>, egui::ColorImage),
    Pose(egui::ColorImage),
    Time(Pose, egui::ColorImage),
    Track(Arc<Project>, bool, u64),
}

#[derive(Clone, Copy)]
enum PoseRequest {
    Manual,
    ClipTime(u64),
}

struct Creator {
    brand_icon: egui::TextureHandle,
    features: features::Features,
    selecting: bool,
    downloads: models::ModelDownloads,
    original: Option<Arc<Project>>,
    model: Option<Arc<Project>>,
    texture: Option<egui::TextureHandle>,
    frame: Option<usize>,
    position: u64,
    playing: Option<(Instant, u64)>,
    looping: bool,
    values: Pose,
    parameter: usize,
    generation: u64,
    worker: Option<(u64, mpsc::Receiver<Result<Loaded>>)>,
    opening: bool,
    next_pose: Option<(Instant, PoseRequest)>,
    message: String,
}

impl Creator {
    fn new(cc: &eframe::CreationContext<'_>, path: Option<PathBuf>) -> Self {
        let mut visuals = egui::Visuals::dark();
        visuals.panel_fill = Color32::from_rgb(27, 30, 35);
        visuals.selection.bg_fill = Color32::from_rgb(31, 108, 94);
        visuals.override_text_color = Some(Color32::from_rgb(230, 235, 236));
        cc.egui_ctx.set_visuals(visuals);
        cc.egui_ctx.style_mut(|s| {
            s.spacing.item_spacing = egui::vec2(8., 9.);
            s.spacing.interact_size.y = 26.;
            s.spacing.button_padding = egui::vec2(10., 5.);
            s.spacing.combo_width = 180.;
        });
        let icon = brand::icon();
        let brand_icon = cc.egui_ctx.load_texture(
            "product-mark",
            egui::ColorImage::from_rgba_unmultiplied([icon.width() as usize, icon.height() as usize], &icon),
            egui::TextureOptions::LINEAR,
        );
        let mut app = Self {
            brand_icon,
            features: features::Features::default(),
            selecting: path.is_none(),
            original: None,
            model: None,
            texture: None,
            frame: None,
            downloads: models::ModelDownloads::default(),
            position: 0,
            playing: None,
            looping: false,
            values: Pose::new(),
            parameter: 0,
            generation: 0,
            worker: None,
            opening: false,
            next_pose: None,
            message: String::new(),
        };
        if let Some(path) = path {
            app.open(&cc.egui_ctx, path);
        }
        app
    }

    fn run(&mut self, ctx: &egui::Context, f: impl FnOnce() -> Result<Loaded> + Send + 'static) {
        let (tx, rx) = mpsc::channel();
        let wake = ctx.clone();
        self.worker = Some((self.generation, rx));
        std::thread::spawn(move || {
            let _ = tx.send(f());
            wake.request_repaint();
        });
    }

    fn cancel_pose(&mut self) {
        self.generation += 1;
        self.next_pose = None;
    }

    fn open(&mut self, ctx: &egui::Context, path: PathBuf) {
        self.open_with_clip(ctx,path,None);
    }

    fn open_with_clip(&mut self, ctx: &egui::Context, path: PathBuf, clip:Option<PathBuf>) {
        self.cancel_pose();
        self.opening = true;
        self.playing = None;
        self.message = "Projekt wird geprüft …".into();
        self.run(ctx, move || {
            let base=Project::open(&path)?;
            let p=Arc::new(if let Some(clip_path)=clip {
                let clip=serde_json::from_slice(&std::fs::read(clip_path)?)?;
                base.track(Some(clip),None)?
            } else {base});
            let image = p.frame(0)?;
            Ok(Loaded::Project(p, image))
        });
    }

    fn show(&mut self, ctx: &egui::Context, image: egui::ColorImage) {
        if let Some(tex) = &mut self.texture {
            tex.set(image, egui::TextureOptions::LINEAR);
        } else {
            self.texture = Some(ctx.load_texture("model", image, egui::TextureOptions::LINEAR));
        }
    }

    fn poll(&mut self, ctx: &egui::Context) {
        if let Some((version, rx)) = &self.worker {
            let result = match rx.try_recv() {
                Ok(result) => Some(result),
                Err(mpsc::TryRecvError::Disconnected) => {
                    Some(Err(anyhow::anyhow!("Modellprozess beendet")))
                }
                Err(mpsc::TryRecvError::Empty) => None,
            };
            if let Some(result) = result {
                let current = *version == self.generation;
                self.worker = None;
                self.opening = false;
                if current {
                    match result {
                        Ok(Loaded::Project(p, image)) => {
                            self.original = Some(p.clone());
                            self.position = 0;
                            self.frame = Some(0);
                            self.parameter = p
                                .parameters
                                .iter()
                                .position(|v| v.id == "ParamAngleX")
                                .unwrap_or(0);
                            self.values = p.frames[0].applied.clone();
                            self.model = Some(p);
                            self.show(ctx, image);
                            self.message.clear();
                        }
                        Ok(Loaded::Pose(image)) => {
                            self.show(ctx, image);
                            self.message = "Freie Pose".into();
                        }
                        Ok(Loaded::Time(pose, image)) => {
                            self.show(ctx, image);
                            self.values = pose;
                            self.frame = None;
                            self.message.clear();
                        }
                        Ok(Loaded::Track(p, play, time)) => {
                            self.model = Some(p);
                            self.frame = None;
                            self.seek(ctx, time);
                            if play {
                                self.playing = Some((Instant::now(), time));
                                ctx.request_repaint();
                            }
                        }
                        Err(error) => self.message = format!("Fehler: {error:#}"),
                    }
                }
            }
        }
        if let Some((when, request)) = self.next_pose {
            if self.worker.is_none() && Instant::now() >= when {
                self.next_pose = None;
                if let Some(p) = self.model.clone() {
                    let values = self.values.clone();
                    if let PoseRequest::ClipTime(ms) = request {
                        self.run(ctx, move || {
                            let (pose, image) = p.at_time(ms)?;
                            Ok(Loaded::Time(pose, image))
                        });
                    } else {
                        self.run(ctx, move || Ok(Loaded::Pose(p.pose(&values)?)));
                    }
                }
            } else if self.worker.is_none() {
                ctx.request_repaint_after(when.saturating_duration_since(Instant::now()));
            }
        }
    }

    fn seek(&mut self, ctx: &egui::Context, ms: u64) {
        let Some(p) = self.model.clone() else { return };
        self.cancel_pose();
        let index = p.frame_index(ms);
        self.position = ms;
        if self.frame == Some(index) {
            return;
        }
        match p.frame(index) {
            Ok(image) => {
                self.show(ctx, image);
                self.values = p.frames[index].applied.clone();
                self.frame = Some(index);
                self.message.clear();
            }
            Err(error) => {
                self.message = error.to_string();
                self.playing = None;
            }
        }
    }

    fn manual(&mut self, ctx: &egui::Context) {
        self.cancel_pose();
        self.playing = None;
        self.frame = None;
        self.next_pose = Some((
            Instant::now() + Duration::from_millis(140),
            PoseRequest::Manual,
        ));
        self.message = "Pose wird berechnet …".into();
        ctx.request_repaint_after(Duration::from_millis(140));
    }

    fn close_project(&mut self) {
        self.cancel_pose();
        self.original = None;
        self.model = None;
        self.texture = None;
        self.playing = None;
        self.frame = None;
        self.position = 0;
        self.values.clear();
        self.message.clear();
    }

    fn change_track(
        &mut self,
        ctx: &egui::Context,
        blink: bool,
        layer: Option<String>,
        original_clip: bool,
    ) {
        let (Some(base), Some(current)) = (self.original.clone(), self.model.clone()) else {
            return;
        };
        let play = blink || self.playing.is_some();
        let time = if blink || original_clip {
            0
        } else {
            self.position
        };
        self.cancel_pose();
        self.playing = None;
        self.opening = true;
        self.message = "Bewegung wird vorbereitet …".into();
        let values = self.values.clone();
        self.run(ctx, move || {
            let clip = if blink {
                Some(actions::blink(&base, &values)?)
            } else if original_clip {
                None
            } else {
                current.clip.clone()
            };
            let track = if clip.is_none() && layer.is_none() {
                base
            } else {
                Arc::new(base.track(clip, layer)?)
            };
            Ok(Loaded::Track(track, play, time))
        });
    }

    fn toggle(&mut self, ctx: &egui::Context, duration: u64) {
        if self.playing.take().is_some() {
            return;
        }
        let ms = if self.position == duration {
            0
        } else {
            self.position
        };
        self.message.clear();
        self.seek(ctx, ms);
        self.playing = Some((Instant::now(), ms));
        ctx.request_repaint();
    }

    fn scrub(&mut self, ctx: &egui::Context, ms: u64) {
        self.playing = None;
        // A previous exact seek may have replaced the texture at the same stored-frame index.
        self.frame = None;
        self.seek(ctx, ms);
        if let (Some(p), Some(i)) = (&self.model, self.frame) {
            if p.frames[i].time != ms {
                self.next_pose = Some((
                    Instant::now() + Duration::from_millis(140),
                    PoseRequest::ClipTime(ms),
                ));
                self.message = "Zeitpunkt wird berechnet …".into();
                ctx.request_repaint_after(Duration::from_millis(140));
            }
        }
    }
}

impl eframe::App for Creator {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.poll(ctx);
        // A project switch is transactional. Keep the previous image until the new package validates.
        let opening = self.opening;
        egui::TopBottomPanel::top("bar").show(ctx, |ui| {
            ui.add_space(6.);
            ui.horizontal_wrapped(|ui| {
                ui.add_space(8.);
                ui.image((self.brand_icon.id(), egui::vec2(30., 30.)));
                ui.heading(RichText::new(brand::name()).strong());
                if ui.selectable_label(self.selecting,"Funktionsauswahl").clicked() {
                    self.selecting=true;
                    self.playing=None;
                    self.features.reset_clock();
                }
                if ui.selectable_label(!self.selecting,"Modell prüfen").clicked() { self.selecting=false; }
                if ui.button("Modelle").clicked() {
                    self.downloads.open = true;
                }
                if ui
                    .add_enabled(!opening, egui::Button::new("Projekt öffnen …"))
                    .clicked()
                {
                    if let Some(path) = rfd::FileDialog::new()
                        .add_filter(format!("{}-Projekt", brand::name()), &["apex"])
                        .pick_file()
                    {
                        self.selecting=false;
                        self.open(ctx, path);
                    }
                }
                if self.model.is_some() && !opening && ui.button("Schließen").clicked() {
                    self.close_project();
                }
            });
            ui.add_space(6.);
        });
        self.downloads.show(ctx);
        if self.selecting {
            self.features.show(ctx);
            return;
        }
        let opening = self.opening;
        if let Some(p) = self.model.clone() {
            if let Some((start, offset)) = self.playing {
                let elapsed = start.elapsed().as_millis() as u64 + offset;
                let ms = if self.looping && p.duration > 0 {
                    elapsed % p.duration
                } else {
                    elapsed.min(p.duration)
                };
                self.seek(ctx, ms);
                if ms == p.duration {
                    self.playing = None;
                } else {
                    ctx.request_repaint_after(Duration::from_millis(16));
                }
            }
            egui::SidePanel::right("inspector")
                .default_width(260.)
                .show(ctx, |ui| {
                    ui.add_space(14.);
                    ui.add_enabled_ui(!opening, |ui| {
                        ui.heading("Bewegung");
                        if ui
                            .add_enabled(
                                actions::available(&p)
                                    && self.next_pose.is_none()
                                    && self.worker.is_none(),
                                egui::Button::new("Blinzeln"),
                            )
                            .clicked()
                        {
                            self.change_track(ctx, true, p.layer.clone(), false);
                        }
                        if p.clip.is_some() && ui.button("Zum Projektclip").clicked() {
                            self.change_track(ctx, false, p.layer.clone(), true);
                        }
                        let mut layer = p.layer.clone();
                        egui::ComboBox::from_id_salt("layer")
                            .selected_text(
                                p.layers
                                    .iter()
                                    .find(|l| Some(&l.id) == layer.as_ref())
                                    .map_or("Ganzes Modell", |l| l.name.as_str()),
                            )
                            .show_ui(ui, |ui| {
                                ui.selectable_value(&mut layer, None, "Ganzes Modell");
                                for l in &p.layers {
                                    ui.selectable_value(
                                        &mut layer,
                                        Some(l.id.clone()),
                                        format!("{} · {}", l.name, l.id),
                                    );
                                }
                            });
                        if layer != p.layer {
                            self.change_track(ctx, false, layer, false);
                        }
                        ui.checkbox(&mut self.looping, "Wiederholen");
                    });
                    ui.separator();
                    ui.heading("Modellparameter");
                    ui.separator();
                    ui.add_enabled_ui(!opening && !p.parameters.is_empty(), |ui| {
                        if let Some(param) = p.parameters.get(self.parameter) {
                            egui::ComboBox::from_id_salt("axis")
                                .selected_text(&param.id)
                                .show_ui(ui, |ui| {
                                    for (i, axis) in p.parameters.iter().enumerate() {
                                        ui.selectable_value(&mut self.parameter, i, &axis.id);
                                    }
                                });
                            let axis = &p.parameters[self.parameter];
                            let v = self.values.entry(axis.id.clone()).or_insert(axis.default);
                            if ui
                                .add(egui::Slider::new(v, axis.minimum..=axis.maximum))
                                .changed()
                            {
                                self.manual(ctx);
                            }
                            if ui.button("Neutralpose").clicked() {
                                self.values = p
                                    .parameters
                                    .iter()
                                    .map(|x| (x.id.clone(), x.default))
                                    .collect();
                                self.manual(ctx);
                            }
                        }
                    });
                });
            egui::TopBottomPanel::bottom("transport").show(ctx, |ui| {
                ui.add_enabled_ui(!opening, |ui| {
                    ui.horizontal(|ui| {
                        if ui
                            .button(if self.playing.is_some() {
                                "Pause"
                            } else {
                                "Abspielen"
                            })
                            .clicked()
                        {
                            self.toggle(ctx, p.duration);
                        }
                        let mut pos = self.position;
                        ui.spacing_mut().slider_width = (ui.available_width() - 100.).max(60.);
                        if ui
                            .add(egui::Slider::new(&mut pos, 0..=p.duration).suffix(" ms"))
                            .changed()
                        {
                            self.scrub(ctx, pos);
                        }
                    });
                });
            });
        }
        egui::CentralPanel::default().show(ctx, |ui| {
            if !self.message.is_empty() {
                ui.label(&self.message);
            }
            if let (Some(tex), Some(p)) = (&self.texture, &self.model) {
                let name = p
                    .directory
                    .file_name()
                    .and_then(|s| s.to_str())
                    .unwrap_or(&p.name);
                ui.strong(name).on_hover_text(&p.name);
                let area = ui.available_rect_before_wrap();
                let size = tex.size_vec2();
                let scale = (area.width() / size.x).min(area.height() / size.y).max(0.);
                let target = egui::Rect::from_center_size(area.center(), size * scale);
                ui.painter()
                    .rect_filled(area, 4., Color32::from_rgb(56, 61, 67));
                ui.put(target, egui::Image::new((tex.id(), target.size())));
            } else {
                ui.centered_and_justified(|ui| {
                    ui.label("Ein avatar.apex-Projekt öffnen");
                });
            }
        });
    }
}

fn main() -> eframe::Result<()> {
    let args: Vec<PathBuf> = std::env::args_os().skip(1).map(PathBuf::from).collect();
    if let [action, id] = args.as_slice() {
        if action.as_os_str() == "--export-preview-neutral" {
            if let Err(error) = features::export_neutral(id) {
                eprintln!("{error:#}");
                std::process::exit(1);
            }
            return Ok(());
        }
        if action == std::path::Path::new("--download-model") || action == std::path::Path::new("--verify-model") {
            if let Err(error) = models::model_command(action, id) {
                eprintln!("{error:#}");
                std::process::exit(1);
            }
            return Ok(());
        }
    }
    let icon = brand::icon();
    let options = eframe::NativeOptions {
        renderer: eframe::Renderer::Glow,
        viewport: egui::ViewportBuilder::default()
            .with_icon(egui::IconData {
                width: icon.width(),
                height: icon.height(),
                rgba: icon.into_raw(),
            })
            .with_inner_size([920., 660.])
            .with_min_inner_size([590., 410.]),
        ..Default::default()
    };
    eframe::run_native(
        &brand::title("Creator"),
        options,
        Box::new(move |cc| {
            if args
                .first()
                .is_some_and(|p| p.as_os_str() == "--measure-playback")
            {
                let [_, first, second, log] = args.as_slice() else {
                    return Err(
                        "Angaben für die Messung: Projekt A, Projekt B und neue Protokolldatei"
                            .into(),
                    );
                };
                Ok(Box::new(playback_probe::Probe::new(
                    cc,
                    [first.clone(), second.clone()],
                    log.clone(),
                )?))
            } else {
                let project=match args.first() {
                    Some(path) if path.as_os_str()=="--choose-project" => rfd::FileDialog::new()
                         .add_filter(format!("{}-Projekt", brand::name()),&["apex"]).pick_file(),
                    other => other.cloned(),
                };
                let clip=match args.as_slice() {
                    [_,flag,path] if flag.as_os_str()=="--clip"=>Some(path.clone()),
                    _=>None,
                };
                let mut app=Creator::new(cc,None);
                if let Some(path)=project {
                    app.selecting=false;
                    app.open_with_clip(&cc.egui_ctx,path,clip);
                }
                Ok(Box::new(app))
            }
        }),
    )
}
