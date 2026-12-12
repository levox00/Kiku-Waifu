use crate::cubism_motion::Motion;
use crate::cubism_workspace::{Material, Preparation};
use eframe::egui::{self, Color32};
mod portrait;
pub(crate) use portrait::export_neutral;
use serde_json::json;
use std::{f32::consts::TAU, time::Duration};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Feature {
    Turn,
    Nod,
    Tilt,
    Blink,
    Speak,
    Breath,
    Sway,
}
const ALL: [Feature; 7] = [
    Feature::Turn,
    Feature::Nod,
    Feature::Tilt,
    Feature::Blink,
    Feature::Speak,
    Feature::Breath,
    Feature::Sway,
];

impl Feature {
    fn spec(self) -> (&'static str, &'static str, &'static str) {
        match self {
            Self::Turn => ("Kopf drehen", "head.turn", "ParamAngleX"),
            Self::Nod => ("Nicken", "head.nod", "ParamAngleY"),
            Self::Tilt => ("Kopf neigen", "head.tilt", "ParamAngleZ"),
            Self::Blink => ("Blinzeln", "eyes.blink", "ParamEyeLOpen"),
            Self::Speak => ("Mund öffnen", "mouth.open", "ParamMouthOpenY"),
            Self::Breath => ("Atmen", "body.breath", "ParamBreath"),
            Self::Sway => ("Nachschwingen", "physics.sway", "ParamHairFront"),
        }
    }

    fn example(self, t: f32) -> f32 {
        match self {
            Self::Blink => (1. - ((t - 0.42) / 0.12).abs())
                .clamp(0., 1.)
                .mul_add(-1., 1.),
            Self::Speak => {
                ((TAU * t * 2.).sin() * 0.32 + (TAU * t).sin() * 0.18 + 0.5).clamp(0., 1.)
            }
            Self::Breath => 0.5 - 0.5 * (TAU * t).cos(),
            // Free response of a damped oscillator after release from its displaced pose.
            Self::Sway => {
                if t < 0.24 {
                    (t / 0.24 * std::f32::consts::FRAC_PI_2).sin()
                } else {
                    let dt = (t - 0.24) / 0.76;
                    (-5. * dt).exp() * (dt * TAU * 1.6).cos()
                }
            }
            _ => (TAU * t).sin(),
        }
    }
}

pub struct Features {
    portrait: portrait::Portrait,
    index: usize,
    enabled: [bool; 7],
    strength: [f32; 7],
    bindings: [String; 7],
    motion: Option<Motion>,
    playing: bool,
    phase: f32,
    last: Option<f64>,
    message: String,
    material: Material,
    vts_apex_setup: bool,
    opening: Option<std::sync::mpsc::Receiver<Preparation>>,
}

impl Default for Features {
    fn default() -> Self {
        Self {
            portrait: portrait::Portrait::default(),
            index: 0,
            enabled: [false; 7],
            strength: [1.; 7],
            bindings: ALL.map(|f| f.spec().2.into()),
            motion: None,
            playing: true,
            phase: 0.,
            last: None,
            message: String::new(),
            material: Material::Decomposition,
            vts_apex_setup: false,
            opening: None,
        }
    }
}

impl Features {
    fn pointer_angles(rect: egui::Rect, position: egui::Pos2, strength: f32) -> [f32; 2] {
        let half = (rect.width().min(rect.height()) * 0.45).max(1.0);
        let offset = (position - rect.center()) / half;
        [
            offset.x.clamp(-1., 1.) * strength,
            -offset.y.clamp(-1., 1.) * strength,
        ]
    }

    fn intent(&self) -> Vec<u8> {
        let functions: Vec<_> = ALL.iter().enumerate().filter(|(i,_)| self.enabled[*i]).map(|(i,f)| {
            json!({"function":f.spec().1,"parameter":self.bindings[i],"previewStrength":self.strength[i]})
        }).collect();
        serde_json::to_vec_pretty(
            &json!({"format":"apex.cubism-authoring-intent/v1","functions":functions}),
        )
        .expect("finite preview values")
    }

    pub fn reset_clock(&mut self) {
        self.last = None;
    }

    fn value(&self, feature: Feature) -> Option<f32> {
        let value = if let Some(motion) = &self.motion {
            let curve = motion.curves.get(&self.bindings[self.index])?;
            let raw = curve.value(motion.duration * f64::from(self.phase));
            match feature {
                Feature::Blink | Feature::Speak | Feature::Breath => raw.clamp(0., 1.) as f32,
                _ => (raw / curve.peak.max(1e-10)).clamp(-1., 1.) as f32,
            }
        } else {
            feature.example(self.phase)
        };
        let gain = self.strength[self.index];
        Some(if feature == Feature::Blink {
            1. - (1. - value) * gain
        } else {
            value * gain
        })
    }

    pub fn show(&mut self, ctx: &egui::Context) -> egui::Rect {
        if let Some(rx) = &self.opening {
            match rx.try_recv() {
                Ok(Preparation::Progress(message)) => {
                    self.message = message;
                    ctx.request_repaint();
                }
                Ok(Preparation::Done(result)) => {
                    self.message = result.unwrap_or_else(|e| format!("{e:#}"));
                    self.opening = None;
                }
                Err(std::sync::mpsc::TryRecvError::Disconnected) => {
                    self.message = "Fensterprüfung unterbrochen".into();
                    self.opening = None;
                }
                Err(std::sync::mpsc::TryRecvError::Empty) => {}
            }
        }
        egui::SidePanel::left("functions")
            .default_width(185.)
            .resizable(false)
            .show(ctx, |ui| {
                ui.add_space(12.);
                ui.heading("Funktionen");
                ui.add_space(5.);
                for (i, f) in ALL.iter().enumerate() {
                    ui.horizontal(|ui| {
                        let toggled = ui
                            .checkbox(&mut self.enabled[i], "")
                            .on_hover_text("In den Cubism-Arbeitsauftrag aufnehmen")
                            .changed();
                        if ui.selectable_label(i == self.index, f.spec().0).clicked() || toggled {
                            self.index = i;
                            self.phase = 0.;
                            self.last = None;
                        }
                    });
                }
                ui.separator();
                if ui.button("Neutralbild exportieren …").clicked() {
                    if let Some(path) = rfd::FileDialog::new()
                        .set_title("Neutralbild als neue PNG speichern")
                        .add_filter("PNG", &["png"])
                        .set_file_name("preview-neutral.png")
                        .save_file()
                    {
                        self.message = match export_neutral(&path) {
                            Ok(()) => format!("Neutralbild gespeichert: {}", path.display()),
                            Err(error) => format!("Neutralbild konnte nicht gespeichert werden: {error}"),
                        };
                    }
                }
                ui.label("Material aus PNG");
                egui::ComboBox::from_id_salt("cubism-material")
                    .width(165.)
                    .selected_text(self.material.label())
                    .show_ui(ui, |ui| {
                        for mode in [Material::Decomposition, Material::Source, Material::LocalInt8] {
                            let selected = self.material == mode || (mode == Material::LocalInt8 && self.material.uses_flux());
                            if ui.selectable_label(selected, mode.label()).clicked() && !selected {
                                self.material = mode;
                            }
                        }
                    });
                if self.material.uses_flux() {
                    let mut enabled = self.material == Material::LocalInt8WithLashes;
                    if ui.checkbox(&mut enabled, "Verdeckte Wimpern ergänzen").changed() {
                        self.material = if enabled { Material::LocalInt8WithLashes } else { Material::LocalInt8 };
                    }
                }
                if ui
                    .add_enabled(
                        self.opening.is_none(),
                        egui::Button::new("Cubism-Arbeitsplatz …"),
                    )
                    .clicked()
                {
                    if let Some(reference) = rfd::FileDialog::new()
                        .set_title("Referenzmodell")
                        .add_filter("Cubism-Modell", &["cmo3"])
                        .pick_file()
                    {
                        if let Some(work) = rfd::FileDialog::new()
                            .set_title("Eigenes Bild oder Arbeitsmodell")
                            .add_filter("Arbeitsmaterial", &["png", "psd", "cmo3"])
                            .pick_file()
                        {
                            let from_image = work
                                .extension()
                                .is_some_and(|s| s.eq_ignore_ascii_case("png"));
                            let folder = if from_image {
                                rfd::FileDialog::new()
                                    .set_title("Zielordner für das neue Cubism-Arbeitsmaterial")
                                    .pick_folder()
                            } else {
                                None
                            };
                            if from_image && folder.is_none() {
                                return;
                            }
                            let (tx, rx) = std::sync::mpsc::channel();
                            let wake = ctx.clone();
                            self.opening = Some(rx);
                            self.message = if from_image {
                                "Bildebenen für Cubism werden vorbereitet …"
                            } else {
                                "Cubism-Fenster werden geöffnet …"
                            }
                            .into();
                            let intent = self.intent();
                            let material = self.material;
                            std::thread::spawn(move || {
                                let result = match folder {
                                    Some(parent) => crate::cubism_workspace::from_image(
                                        &reference, &work, &parent, &intent, material, |message| {
                                            let _ = tx.send(Preparation::Progress(message));
                                            wake.request_repaint();
                                        },
                                    ),
                                    None => crate::cubism_workspace::open(&reference, &work),
                                };
                                let _ = tx.send(Preparation::Done(result));
                                wake.request_repaint();
                            });
                        }
                    }
                }
                ui.checkbox(&mut self.vts_apex_setup, "Tracking und Animations-Hotkeys mitinstallieren");
                if ui.add_enabled(self.opening.is_none(), egui::Button::new("In VTube Studio installieren …")).clicked() {
                    if let Some(model) = rfd::FileDialog::new()
                        .set_title("Cubism-Runtime-Export auswählen")
                        .add_filter("Cubism-Modell", &["model3.json"])
                        .pick_file()
                    {
                        let setup = if self.vts_apex_setup {
                            let Some(path) = rfd::FileDialog::new()
                                .set_title("Originale .vtube.json aus dem Export auswählen")
                                .add_filter("Tracking und Hotkeys", &["vtube.json"])
                                .pick_file() else { return };
                            Some(path)
                        } else { None };
                        let mut chooser = rfd::FileDialog::new().set_title("Live2DModels-Ordner von VTube Studio");
                        if let Some(steam) = std::env::var_os("ProgramFiles(x86)") {
                            let models = std::path::PathBuf::from(steam)
                                .join("Steam/steamapps/common/VTube Studio/VTube Studio_Data/StreamingAssets/Live2DModels");
                            if models.is_dir() {
                                chooser = chooser.set_directory(models);
                            }
                        }
                        if let Some(library) = chooser.pick_folder() {
                            let (tx, rx) = std::sync::mpsc::channel();
                            let wake = ctx.clone();
                            self.opening = Some(rx);
                            self.message = "Cubism-Export wird geprüft und kopiert …".into();
                            std::thread::spawn(move || {
                                let result = crate::cubism_workspace::install_vts(&model, &library, setup.as_deref());
                                let _ = tx.send(Preparation::Done(result));
                                wake.request_repaint();
                            });
                        }
                    }
                }
                if ui.button("Cubism-Bewegung laden …").clicked() {
                    if let Some(path) = rfd::FileDialog::new()
                        .add_filter("Cubism-Bewegung", &["json"])
                        .pick_file()
                    {
                        match Motion::open(&path) {
                            Ok(motion) => {
                                self.motion = Some(motion);
                                self.phase = 0.;
                                self.last = None;
                                self.message.clear();
                            }
                            Err(error) => self.message = format!("{error:#}"),
                        }
                    }
                }
                if self.motion.is_some() && ui.button("Beispielbewegung").clicked() {
                    self.motion = None;
                    self.phase = 0.;
                    self.last = None;
                }
                if ui
                    .add_enabled(
                        self.enabled.iter().any(|b| *b),
                        egui::Button::new("Auswahl speichern …"),
                    )
                    .clicked()
                {
                    if let Some(path) = rfd::FileDialog::new()
                        .set_file_name("cubism-arbeitsauftrag.json")
                        .save_file()
                    {
                        self.message = match std::fs::write(&path, self.intent()) {
                            Ok(()) => format!("Arbeitsauftrag gespeichert: {}", path.display()),
                            Err(e) => e.to_string(),
                        };
                    }
                }
            });
        egui::CentralPanel::default()
            .show(ctx, |ui| {
                let feature = ALL[self.index];
                ui.heading(feature.spec().0);
                if let Some(motion) = &self.motion {
                    ui.horizontal_wrapped(|ui| {
                        ui.label(&motion.name);
                        egui::ComboBox::from_id_salt("motion-channel")
                            .selected_text(&self.bindings[self.index])
                            .show_ui(ui, |ui| {
                                for id in motion.curves.keys() {
                                    ui.selectable_value(
                                        &mut self.bindings[self.index],
                                        id.clone(),
                                        id,
                                    );
                                }
                            });
                    });
                } else {
                    ui.label("Beispielbewegung");
                }
                let now = ctx.input(|i| i.time);
                if self.playing {
                    if let Some(previous) = self.last {
                        let duration = self.motion.as_ref().map_or(2.8, |m| m.duration);
                        self.phase = ((f64::from(self.phase) + (now - previous).max(0.) / duration)
                            % 1.) as f32;
                    }
                    ctx.request_repaint_after(Duration::from_millis(33));
                }
                self.last = Some(now);
                let size = egui::vec2(
                    ui.available_width(),
                    (ui.available_height() - 104.).max(60.),
                );
                let head = matches!(feature, Feature::Turn | Feature::Nod | Feature::Tilt);
                let sense = if head {
                    egui::Sense::click_and_drag()
                } else {
                    egui::Sense::hover()
                };
                let (rect, response) = ui.allocate_exact_size(size, sense);
                ui.painter().rect_filled(rect, 4., Color32::BLACK);
                let aim = if head {
                    let response = response
                        .on_hover_cursor(egui::CursorIcon::Grab)
                        .on_hover_text("Zum freien Drehen und Nicken ziehen");
                    if response.is_pointer_button_down_on() {
                        ui.ctx().set_cursor_icon(egui::CursorIcon::Grabbing);
                        response.interact_pointer_pos().map(|pos| {
                            Self::pointer_angles(rect, pos, self.strength[self.index])
                        })
                    } else {
                        None
                    }
                } else {
                    None
                };
                let value = self.value(feature);
                if value.is_some() || aim.is_some() {
                    self.portrait.show(ui, rect, feature, value.unwrap_or_default(), aim);
                } else {
                    ui.painter().text(
                        rect.center(),
                        egui::Align2::CENTER_CENTER,
                        "Parameterkurve auswählen",
                        egui::FontId::proportional(16.),
                        Color32::WHITE,
                    );
                }
                ui.horizontal(|ui| {
                    if ui
                        .button(if self.playing { "Pause" } else { "Abspielen" })
                        .clicked()
                    {
                        self.playing = !self.playing;
                    }
                    if ui
                        .add(egui::Slider::new(&mut self.phase, 0.0..=1.0).text("Zeit"))
                        .changed()
                    {
                        self.playing = false;
                    }
                });
                ui.add(egui::Slider::new(&mut self.strength[self.index], 0.0..=1.0).text("Stärke"));
                if !self.message.is_empty() {
                    ui.label(&self.message);
                }
                rect
            })
            .inner
    }
}


#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn dragging_the_preview_reaches_all_four_head_directions_and_respects_strength() {
        let rect=egui::Rect::from_center_size(egui::pos2(350.,200.),egui::vec2(500.,300.));
        assert_eq!(Features::pointer_angles(rect,rect.center(),1.),[0.,0.]);
        for side in [-1.,1.] {
            for up in [-1.,1.] {
                let extreme=rect.center()+egui::vec2(side*190.,-up*190.);
                assert_eq!(Features::pointer_angles(rect,extreme,0.5),[side*0.5,up*0.5]);
            }
        }
    }
    #[test]
    fn artist_motion_uses_the_selected_channel_and_its_own_duration() {
        let temp = tempfile::tempdir().unwrap();
        let path = temp.path().join("custom.motion3.json");
        std::fs::write(&path, br#"{
            "Version":3, "Meta":{"Duration":4},
            "Curves":[{"Target":"Parameter","Id":"CustomTurn","Segments":[0,-30,0,4,30]}]
        }"#).unwrap();
        let mut selector = Features {
            motion: Some(Motion::open(&path).unwrap()),
            phase: 0.25,
            ..Features::default()
        };
        assert!(selector.value(Feature::Turn).is_none());
        selector.bindings[0] = "CustomTurn".into();
        assert_eq!(selector.value(Feature::Turn), Some(-0.5));
        selector.strength[0] = 0.5;
        assert_eq!(selector.value(Feature::Turn), Some(-0.25));
        selector.enabled[0] = true;
        let intent: serde_json::Value = serde_json::from_slice(&selector.intent()).unwrap();
        assert_eq!(intent["functions"][0]["parameter"], "CustomTurn");
    }

    #[test]
    fn every_example_moves_and_strength_zero_returns_to_rest() {
        let mut f = Features::default();
        for (i, kind) in ALL.into_iter().enumerate() {
            f.index = i;
            let samples: Vec<_> = (0..100)
                .map(|n| {
                    f.phase = n as f32 / 100.;
                    f.value(kind).unwrap()
                })
                .collect();
            assert!(
                samples.iter().copied().fold(f32::NEG_INFINITY, f32::max)
                    - samples.iter().copied().fold(f32::INFINITY, f32::min)
                    > 0.5
            );
            f.strength[i] = 0.;
            assert_eq!(
                f.value(kind).unwrap(),
                if kind == Feature::Blink { 1. } else { 0. }
            );
        }
    }
}

#[cfg(all(test, windows))]
mod display;
