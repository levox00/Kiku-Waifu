use anyhow::{bail, Context, Result};
use eframe::egui;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::time::Duration;

#[derive(Deserialize)]
struct Asset {
    path: String,
    bytes: u64,
    sha256: String,
    url: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Profile {
    id: String,
    name: String,
    profile: String,
    license_url: String,
    files: Vec<Asset>,
}

fn profile() -> Profile {
    serde_json::from_str(include_str!("../models/qwen-image-2.1-int8.json"))
        .expect("embedded model profile")
}

fn model_root() -> PathBuf {
    if let Some(path) = std::env::var_os("APEX_MODEL_DIR").filter(|p| !p.is_empty()) {
        return PathBuf::from(path);
    }
    let checkout = Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(2)
        .unwrap();
    if checkout.join("GOAL.md").is_file() && checkout.join("research/weights").is_dir() {
        return checkout.join("research/weights");
    }
    for key in ["LOCALAPPDATA", "XDG_DATA_HOME", "HOME"] {
        if let Some(path) = std::env::var_os(key).filter(|p| !p.is_empty()) {
            return PathBuf::from(path).join("APEX 2D").join("models");
        }
    }
    PathBuf::from("models")
}

fn verified(path: &Path, asset: &Asset) -> Result<bool> {
    if !path.is_file() || path.metadata()?.len() != asset.bytes {
        return Ok(false);
    }
    let mut file = BufReader::new(File::open(path)?);
    let mut hash = Sha256::new();
    let mut buffer = vec![0; 1024 * 1024];
    loop {
        let n = file.read(&mut buffer)?;
        if n == 0 {
            break;
        }
        hash.update(&buffer[..n]);
    }
    Ok(format!("{:x}", hash.finalize()) == asset.sha256)
}

fn staging_path(dest: &Path) -> PathBuf {
    let mut name = dest.as_os_str().to_owned();
    name.push(".part");
    PathBuf::from(name)
}

fn fetch(asset: &Asset, partial: &Path, resume: bool) -> Result<()> {
    let mut cmd = Command::new(if cfg!(windows) { "curl.exe" } else { "curl" });
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    cmd.args([
        "--disable",
        "--fail",
        "--location",
        "--silent",
        "--show-error",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--retry",
        "3",
        "--connect-timeout",
        "20",
        "--speed-time",
        "120",
        "--speed-limit",
        "1024",
    ]);
    if resume {
        cmd.args(["--continue-at", "-"]);
    }
    let output = cmd
        .arg("--output")
        .arg(partial)
        .arg(&asset.url)
        .output()
        .context("Der HTTPS-Download mit curl konnte nicht starten")?;
    if resume && output.status.code() == Some(33) {
        // Server declined ranges. Only the unpublished staging file is replaced.
        return fetch(asset, partial, false);
    }
    if !output.status.success() {
        bail!(
            "{}: {}",
            asset.path,
            String::from_utf8_lossy(&output.stderr).trim()
        );
    }
    Ok(())
}

fn install(root: &Path, p: &Profile, verify_only: bool, notify: impl Fn(&str)) -> Result<()> {
    let dir = root.join(&p.id);
    fs::create_dir_all(&dir)?;
    let lock = OpenOptions::new()
        .create(true)
        .truncate(false)
        .read(true)
        .write(true)
        .open(dir.join(".download.lock"))?;
    lock.try_lock()
        .context("Der Modellordner wird bereits geprüft oder heruntergeladen")?;
    for asset in &p.files {
        let dest = dir.join(&asset.path);
        notify(&format!("Prüfe {}", asset.path));
        if verified(&dest, asset)? {
            continue;
        }
        if verify_only {
            bail!("Datei fehlt oder Prüfsumme stimmt nicht: {}", asset.path);
        }
        fs::create_dir_all(dest.parent().unwrap())?;
        let partial = staging_path(&dest);
        if !verified(&partial, asset)? {
            let size = partial.metadata().map(|m| m.len()).unwrap_or(0);
            notify(&format!("Lade {}", asset.path));
            fetch(asset, &partial, size > 0 && size < asset.bytes)?;
            notify(&format!("Prüfe {}", asset.path));
            if !verified(&partial, asset)? {
                bail!(
                    "Die heruntergeladene Datei hat eine falsche Prüfsumme: {}",
                    asset.path
                );
            }
        }
        fs::rename(&partial, &dest).with_context(|| format!("Speichern von {}", dest.display()))?;
    }
    Ok(())
}

enum Update {
    Status(String),
    Done(String),
}

pub struct ModelDownloads {
    model: Profile,
    root: PathBuf,
    pub open: bool,
    worker: Option<Receiver<Update>>,
    message: String,
}

impl Default for ModelDownloads {
    fn default() -> Self {
        Self {
            model: profile(),
            root: model_root(),
            open: false,
            worker: None,
            message: String::new(),
        }
    }
}

impl ModelDownloads {
    fn start(&mut self, ctx: &egui::Context) {
        let (tx, rx) = mpsc::channel();
        let wake = ctx.clone();
        let root = self.root.clone();
        self.worker = Some(rx);
        std::thread::spawn(move || {
            let result = download_in_background(&root, |text| {
                let _ = tx.send(Update::Status(text));
                wake.request_repaint();
            });
            let done = match result {
                Ok(()) => "Alle Dateien gespeichert und geprüft.".to_owned(),
                Err(e) => format!("{e:#}"),
            };
            let _ = tx.send(Update::Done(done));
            wake.request_repaint();
        });
    }

    pub fn show(&mut self, ctx: &egui::Context) {
        if let Some(rx) = &self.worker {
            let mut done = false;
            for update in rx.try_iter() {
                match update {
                    Update::Status(s) => self.message = s,
                    Update::Done(s) => {
                        self.message = s;
                        done = true;
                    }
                }
            }
            if done {
                self.worker = None;
            }
        }
        let mut open = self.open;
        egui::Window::new("Modelle")
            .open(&mut open)
            .resizable(true)
            .show(ctx, |ui| {
                ui.heading(&self.model.name);
                ui.label(&self.model.profile);
                ui.label("Optionaler Download für spätere lokale Bildbearbeitung.");
                ui.hyperlink_to(
                    "Qwen-Forschungslizenz · kommerzielle Nutzung separat lizenzieren",
                    &self.model.license_url,
                );
                let dir = self.root.join(&self.model.id);
                ui.label(dir.display().to_string());
                let total: u64 = self.model.files.iter().map(|a| a.bytes).sum();
                let mut stored = 0;
                let mut complete = true;
                for asset in &self.model.files {
                    let dest = dir.join(&asset.path);
                    if dest
                        .metadata()
                        .map(|m| m.len() == asset.bytes)
                        .unwrap_or(false)
                    {
                        stored += asset.bytes;
                    } else {
                        complete = false;
                        let part = staging_path(&dest);
                        stored += part
                            .metadata()
                            .map(|m| m.len().min(asset.bytes))
                            .unwrap_or(0);
                    }
                }
                ui.label(format!(
                    "{:.2} / {:.2} GB lokal",
                    stored as f64 / 1e9,
                    total as f64 / 1e9
                ));
                if self.worker.is_some() {
                    ui.spinner();
                    ctx.request_repaint_after(Duration::from_secs(1));
                } else if ui
                    .button(if complete {
                        "Dateien prüfen und ggf. reparieren"
                    } else {
                        "Herunterladen"
                    })
                    .clicked()
                {
                    self.start(ctx);
                }
                if !self.message.is_empty() {
                    ui.label(&self.message);
                }
            });
        self.open = open;
    }
}

// The helper owns the filesystem lock even if the user closes the main window.
fn download_in_background(root: &Path, notify: impl Fn(String)) -> Result<()> {
    let mut cmd = Command::new(std::env::current_exe()?);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    let mut child = cmd
        .args(["--download-model", &profile().id])
        .env("APEX_MODEL_DIR", root)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    for line in BufReader::new(child.stdout.take().unwrap()).lines() {
        notify(line?);
    }
    let output = child.wait_with_output()?;
    if !output.status.success() {
        bail!("{}", String::from_utf8_lossy(&output.stderr).trim());
    }
    Ok(())
}

pub fn model_command(action: &Path, id: &Path) -> Result<()> {
    let p = profile();
    if id != Path::new(&p.id) {
        bail!("Unbekanntes Modell: {}", id.display());
    }
    install(
        &model_root(),
        &p,
        action == Path::new("--verify-model"),
        |s| {
            let _ = writeln!(std::io::stdout().lock(), "{s}");
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn visible_text(shape: &egui::Shape, text: &mut Vec<String>) {
        match shape {
            egui::Shape::Vec(children) => {
                for child in children {
                    visible_text(child, text);
                }
            }
            egui::Shape::Text(glyphs) => text.push(glyphs.galley.text().to_owned()),
            _ => {}
        }
    }

    #[test]
    fn optional_download_is_offered_without_an_open_project() -> Result<()> {
        let empty = tempfile::tempdir()?;
        let mut panel = ModelDownloads {
            open: true,
            root: empty.path().to_owned(),
            ..Default::default()
        };
        let ctx = egui::Context::default();
        let mut text = Vec::new();
        for frame in 0..3 {
            let input = egui::RawInput {
                time: Some(frame as f64),
                ..Default::default()
            };
            let out = ctx.run(input, |ctx| panel.show(ctx));
            for shape in out.shapes {
                visible_text(&shape.shape, &mut text);
            }
        }
        assert!(text.iter().any(|s| s == "Qwen-Image-2.1"));
        assert!(text.iter().any(|s| s == "Herunterladen"));
        assert!(panel.worker.is_none() && empty.path().read_dir()?.next().is_none());
        Ok(())
    }

    #[test]
    fn verified_staging_is_published_and_a_second_install_reuses_it() -> Result<()> {
        let root = tempfile::tempdir()?;
        let mut p = profile();
        let payload = b"optional model fixture";
        p.files = vec![Asset {
            path: "encoder/file.bin".into(),
            bytes: payload.len() as u64,
            sha256: format!("{:x}", Sha256::digest(payload)),
            url: "invalid URL must never be fetched".into(),
        }];
        let dest = root.path().join(&p.id).join(&p.files[0].path);
        fs::create_dir_all(dest.parent().unwrap())?;
        fs::write(&dest, vec![0; payload.len()])?;
        assert!(install(root.path(), &p, true, |_| {}).is_err());
        fs::write(staging_path(&dest), payload)?;
        install(root.path(), &p, false, |_| {})?;
        assert!(!staging_path(&dest).exists());
        assert_eq!(fs::read(&dest)?, payload);
        install(root.path(), &p, false, |_| {})?;
        install(root.path(), &p, true, |_| {})?;
        let lock = File::options()
            .read(true)
            .write(true)
            .open(root.path().join(&p.id).join(".download.lock"))?;
        lock.try_lock()?;
        assert!(install(root.path(), &p, false, |_| {}).is_err());
        Ok(())
    }

    #[test]
    #[ignore = "explicit HTTPS check; downloads the pinned license text only"]
    fn fetch_publisher_license() -> Result<()> {
        let root = tempfile::tempdir()?;
        let mut p = profile();
        p.files.retain(|a| a.path == "LICENSE");
        assert_eq!(p.files.len(), 1);
        install(root.path(), &p, false, |_| {})?;
        install(root.path(), &p, true, |_| {})?;
        Ok(())
    }
}
