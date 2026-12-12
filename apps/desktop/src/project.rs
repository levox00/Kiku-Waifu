use anyhow::{bail, ensure, Context, Result};
use eframe::egui;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub type Pose = BTreeMap<String, f64>;

#[derive(Clone, Deserialize)]
pub struct Parameter {
    pub id: String,
    pub minimum: f64,
    pub maximum: f64,
    pub default: f64,
}

#[derive(Clone, Deserialize)]
pub struct Frame {
    #[serde(rename = "timeMs")]
    pub time: u64,
    file: String,
    sha256: String,
    pub applied: Pose,
}

#[derive(Clone, Deserialize)]
pub struct Layer {
    pub id: String,
    pub name: String,
}

#[derive(Clone, Deserialize)]
pub struct Project {
    pub name: String,
    pub revision: String,
    pub directory: PathBuf,
    pub duration: u64,
    pub parameters: Vec<Parameter>,
    pub frames: Vec<Frame>,
    pub layers: Vec<Layer>,
    #[serde(skip)]
    cache: Option<std::sync::Arc<tempfile::TempDir>>,
    #[serde(skip)]
    pub clip: Option<serde_json::Value>,
    #[serde(skip)]
    pub layer: Option<String>,
}

fn bridge(action: &str, path: &Path, input: Option<Vec<u8>>) -> Result<Vec<u8>> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let mut command = Command::new("python");
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command
        .current_dir(root)
        .args(["-B", "-m", "apex.desktop_bridge", action])
        .arg(path)
        .stdin(if input.is_some() {
            Stdio::piped()
        } else {
            Stdio::null()
        })
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .context("Lokaler Modellleser konnte nicht gestartet werden")?;
    if let Some(data) = input {
        child
            .stdin
            .take()
            .context("Modelleingabe fehlt")?
            .write_all(&data)?;
    }
    let output = child.wait_with_output()?;
    if !output.status.success() {
        bail!("{}", String::from_utf8_lossy(&output.stderr).trim());
    }
    Ok(output.stdout)
}

pub fn decode(bytes: &[u8]) -> Result<egui::ColorImage> {
    let img = image::load_from_memory_with_format(bytes, image::ImageFormat::Png)?.into_rgba8();
    Ok(egui::ColorImage::from_rgba_unmultiplied(
        [img.width() as usize, img.height() as usize],
        &img,
    ))
}

impl Project {
    pub fn open(path: &Path) -> Result<Self> {
        let project: Self = serde_json::from_slice(&bridge("open", &path.canonicalize()?, None)?)?;
        ensure!(!project.frames.is_empty(), "Der Clip enthält keine Bilder");
        Ok(project)
    }
    pub fn frame_index(&self, ms: u64) -> usize {
        self.frames
            .partition_point(|f| f.time <= ms)
            .saturating_sub(1)
    }
    pub fn frame(&self, index: usize) -> Result<egui::ColorImage> {
        let frame = &self.frames[index];
        let root = self
            .cache
            .as_ref()
            .map(|d| d.path())
            .unwrap_or(&self.directory)
            .canonicalize()?;
        let path = root.join("preview").join(&frame.file).canonicalize()?;
        ensure!(path.starts_with(&root), "Bild außerhalb des Projekts");
        let bytes = std::fs::read(path)?;
        ensure!(
            format!("{:x}", Sha256::digest(&bytes)) == frame.sha256,
            "Vorschaubild wurde geändert"
        );
        decode(&bytes)
    }
    pub fn pose(&self, values: &Pose) -> Result<egui::ColorImage> {
        let request =
            serde_json::json!({"revision": self.revision, "values": values, "layer":self.layer});
        decode(&bridge(
            "pose",
            &self.directory,
            Some(serde_json::to_vec(&request)?),
        )?)
    }

    pub fn at_time(&self, time: u64) -> Result<(Pose, egui::ColorImage)> {
        let request = serde_json::json!({"revision": self.revision, "timeMs":time, "clip":self.clip,"layer":self.layer});
        let data = bridge("seek", &self.directory, Some(serde_json::to_vec(&request)?))?;
        let header = data.get(..4).context("Zeitantwort unvollständig")?;
        let end = 4 + u32::from_le_bytes(header.try_into()?) as usize;
        let pose = serde_json::from_slice(data.get(4..end).context("Parameterwerte fehlen")?)?;
        Ok((pose, decode(&data[end..])?))
    }

    pub fn track(&self, clip: Option<serde_json::Value>, layer: Option<String>) -> Result<Self> {
        let cache = tempfile::Builder::new().prefix("apex-preview-").tempdir()?;
        let request = serde_json::json!({"revision":self.revision,"clip":clip,"layer":layer,
            "destination":cache.path().join("preview")});
        let frames: Vec<Frame> = serde_json::from_slice(&bridge(
            "track",
            &self.directory,
            Some(serde_json::to_vec(&request)?),
        )?)?;
        let duration = frames.last().context("Leerer Vorschauclip")?.time;
        Ok(Self {
            duration,
            frames,
            cache: Some(std::sync::Arc::new(cache)),
            clip,
            layer,
            ..self.clone()
        })
    }
}
