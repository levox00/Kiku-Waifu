//! Opt-in local resource measurement using the same creator and release executable.
use super::*;
use anyhow::{ensure, Context};
use serde_json::json;
use std::fs::File;
use std::io::Write;

#[derive(Clone, Copy, PartialEq, Debug)]
enum Phase {
    Idle,
    Opening,
    Playing,
    Selecting,
    Solo,
    Switching,
    Closed,
}

pub struct Probe {
    app: Creator,
    projects: [PathBuf; 2],
    log: File,
    phase: Phase,
    since: Instant,
    switches: usize,
    last_frame: Option<usize>,
    last_change: Option<Instant>,
    frame_ms: Vec<f64>,
}

impl Probe {
    pub fn new(
        cc: &eframe::CreationContext<'_>,
        paths: [PathBuf; 2],
        log: PathBuf,
    ) -> Result<Self> {
        let mut probe = Self {
            app: Creator::new(cc, None),
            projects: paths,
            log: File::create_new(log)?,
            phase: Phase::Idle,
            since: Instant::now(),
            switches: 0,
            last_frame: None,
            last_change: None,
            frame_ms: Vec::new(),
        };
        probe.enter(Phase::Idle)?;
        Ok(probe)
    }

    fn record(&mut self, data: serde_json::Value) -> Result<()> {
        writeln!(self.log, "{data}")?;
        self.log.flush()?;
        Ok(())
    }

    fn enter(&mut self, phase: Phase) -> Result<()> {
        self.phase = phase;
        self.since = Instant::now();
        self.last_frame = None;
        self.last_change = None;
        self.record(json!({"phase":format!("{phase:?}"), "switches":self.switches}))
    }

    fn motion(&mut self) -> Result<()> {
        ensure!(self.app.playing.is_some(), "Wiedergabe unterbrochen");
        if self.app.frame != self.last_frame {
            let now = Instant::now();
            if let Some(last) = self.last_change.replace(now) {
                self.frame_ms.push((now - last).as_secs_f64() * 1000.);
            }
            self.last_frame = self.app.frame;
        }
        Ok(())
    }

    fn step(&mut self, ctx: &egui::Context) -> Result<bool> {
        ensure!(
            !self.app.message.starts_with("Fehler"),
            "{}",
            self.app.message
        );
        ensure!(
            self.since.elapsed().as_secs() < 90,
            "Zeitlimit {:?}",
            self.phase
        );
        let ready = self.app.worker.is_none();
        let elapsed = self.since.elapsed().as_secs();
        match self.phase {
            Phase::Idle if elapsed >= 30 => {
                self.app.open(ctx, self.projects[0].clone());
                self.enter(Phase::Opening)?;
            }
            Phase::Opening if ready => {
                let duration = self.app.model.as_ref().context("Kein Projekt")?.duration;
                self.app.looping = true;
                self.app.toggle(ctx, duration);
                self.enter(Phase::Playing)?;
            }
            Phase::Playing | Phase::Solo => {
                self.motion()?;
                if elapsed >= 30 {
                    ensure!(self.frame_ms.len() > 2, "Keine Modellbewegung");
                    let intervals = std::mem::take(&mut self.frame_ms);
                    self.record(
                        json!({"timing":format!("{:?}",self.phase),"frameIntervalsMs":intervals}),
                    )?;
                    if self.phase == Phase::Playing {
                        let layer = self
                            .app
                            .model
                            .as_ref()
                            .and_then(|p| p.layers.first())
                            .context("Keine Ebene")?
                            .id
                            .clone();
                        self.app.change_track(ctx, false, Some(layer), false);
                        self.enter(Phase::Selecting)?;
                    } else {
                        self.app.open(ctx, self.projects[1].clone());
                        self.enter(Phase::Switching)?;
                    }
                }
            }
            Phase::Selecting if ready => {
                ensure!(
                    self.app.model.as_ref().is_some_and(|p| p.layer.is_some()),
                    "Einzelansicht fehlt"
                );
                self.enter(Phase::Solo)?;
            }
            Phase::Switching if ready => {
                self.switches += 1;
                let p = self.app.model.as_ref().context("Modell fehlt")?;
                ensure!(
                    self.projects[self.switches % 2]
                        .canonicalize()?
                        .starts_with(p.directory.canonicalize()?),
                    "Modellwechsel fehlt"
                );
                self.record(json!({"opened":self.switches,"revision":p.revision}))?;
                if self.switches == 10 {
                    self.app.close_project();
                    self.enter(Phase::Closed)?;
                } else {
                    self.app
                        .open(ctx, self.projects[(self.switches + 1) % 2].clone());
                }
            }
            Phase::Closed if elapsed >= 30 => {
                ensure!(
                    self.app.model.is_none() && self.app.texture.is_none(),
                    "Projekt noch geladen"
                );
                self.record(json!({"phase":"Complete"}))?;
                return Ok(true);
            }
            _ => {}
        }
        // While playing, only the creator's normal playback clock requests redraws.
        if self.app.playing.is_none() {
            ctx.request_repaint_after(Duration::from_millis(250));
        }
        Ok(false)
    }
}

impl eframe::App for Probe {
    fn update(&mut self, ctx: &egui::Context, frame: &mut eframe::Frame) {
        self.app.update(ctx, frame);
        match self.step(ctx) {
            Ok(false) => return,
            Err(error) => {
                let _ = self.record(json!({"error":error.to_string()}));
            }
            Ok(true) => {}
        }
        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
    }
}
