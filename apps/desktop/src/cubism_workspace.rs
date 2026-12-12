use anyhow::{bail, Context, Result};
use std::collections::VecDeque;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Material {
    Decomposition,
    Source,
    LocalInt8,
    LocalInt8WithLashes,
}

impl Material {
    pub fn label(self) -> &'static str {
        match self {
            Self::Decomposition => "Bildzerlegung",
            Self::Source => "Originalpixel",
            Self::LocalInt8 | Self::LocalInt8WithLashes => "Originalpixel + FLUX INT8",
        }
    }

    fn file(self) -> &'static str {
        match self {
            Self::Decomposition => "APEX-Arbeitsmodell.psd",
            Self::Source => "APEX-Import.psd",
            Self::LocalInt8 | Self::LocalInt8WithLashes => "cubism/APEX-Import.psd",
        }
    }

    pub fn uses_flux(self) -> bool {
        matches!(self, Self::LocalInt8 | Self::LocalInt8WithLashes)
    }
}

pub enum Preparation {
    Progress(String),
    Done(Result<String>),
}

fn creator_command() -> Command {
    let mut command = Command::new("python");
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    command
        .current_dir(Path::new(env!("CARGO_MANIFEST_DIR")).join("../.."))
        .env("PYTHONIOENCODING", "utf-8")
        .args(["-B", "-m", "apex"]);
    command
}

fn generate_command(image: &Path, destination: &Path, material: Material) -> Command {
    let mut command = creator_command();
    command
        .args(["generate", "--target", "cubism", "--image"])
        .arg(image)
        .arg("--out")
        .arg(destination);
    if material.uses_flux() {
        command.arg("--local-int8");
    }
    if material == Material::LocalInt8WithLashes {
        command.arg("--lash-continuation");
    }
    command
}

pub fn install_vts(model: &Path, models: &Path, setup: Option<&Path>) -> Result<String> {
    let mut command = creator_command();
    command.args(["vts-install", "--model"]).arg(model).arg("--models").arg(models);
    if let Some(setup) = setup {
        command.arg("--apex-setup").arg(setup);
    }
    let output = command.output()
        .context("Cubism-Export für VTube Studio installieren")?;
    if !output.status.success() {
        bail!("{}", String::from_utf8_lossy(&output.stderr).trim())
    }
    let receipt: serde_json::Value = serde_json::from_slice(&output.stdout)?;
    let folder = receipt["installed"].as_str().context("Der Modellordner fehlt in der Installationsquittung")?;
    Ok(format!("Modell für VTube Studio installiert in {folder}"))
}

fn prepare_image(
    image: &Path,
    parent: &Path,
    intent: &[u8],
    material: Material,
    notify: impl Fn(String),
) -> Result<(PathBuf, String)> {
    let stem = image
        .file_stem()
        .context("Bildname fehlt")?
        .to_string_lossy();
    let destination = parent.join(format!("APEX-{stem}"));
    let mut child = generate_command(image, &destination, material)
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .context("Arbeitsmaterial vorbereiten")?;
    let mut recent = VecDeque::new();
    let stderr = child
        .stderr
        .take()
        .context("Fortschritt des Generators lesen")?;
    for line in BufReader::new(stderr).split(b'\n') {
        let line = String::from_utf8_lossy(&line?).trim().to_owned();
        if let Some(message) = line.strip_prefix("APEX_MATERIAL ") {
            notify(message.to_owned());
        }
        if recent.len() == 12 {
            recent.pop_front();
        }
        recent.push_back(line);
    }
    if !child.wait()?.success() {
        bail!("{}", recent.into_iter().collect::<Vec<_>>().join("\n"))
    }
    std::fs::write(destination.join("cubism-arbeitsauftrag.json"), intent)?;
    let path = destination.join(material.file());
    anyhow::ensure!(
        path.is_file(),
        "Erwartete Cubism-Importdatei fehlt: {}",
        path.display()
    );
    let mut summary = String::new();
    if material.uses_flux() {
        let report: serde_json::Value = serde_json::from_slice(&std::fs::read(
            destination.join("cubism/motion-material.json"),
        )?)?;
        let count = report["completedSurfaces"]
            .as_u64()
            .context("Anzahl der Ergänzungen fehlt")?;
        summary = format!(" {count} lokale Ergänzungen.");
        if material == Material::LocalInt8WithLashes {
            let lashes = report["actions"].as_array()
                .and_then(|actions| actions.iter().find(|action| action["action"] == "lash-continuation"))
                .and_then(|action| action["requests"].as_u64())
                .context("Ergebnis der Wimpernprüfung fehlt")?;
            summary.push_str(match lashes {
                0 => " Keine verdeckte Wimper sicher erkannt.",
                1 => " Eine verdeckte Wimper ergänzt.",
                _ => " Beide verdeckten Wimpern ergänzt.",
            });
        }
        if let Some(missing) = report["missing"].as_array() {
            let labels: Vec<_> = missing
                .iter()
                .filter_map(|s| match s.as_str()? {
                    "blink-l" => Some("linkes Auge"),
                    "blink-r" => Some("rechtes Auge"),
                    "mouth" => Some("Mund"),
                    "hair-swing" => Some("Haare"),
                    key if key.starts_with("swing-") => Some("Haarteil"),
                    _ => None,
                })
                .collect();
            if !labels.is_empty() {
                summary.push_str(&format!(" Schnitt prüfen: {}.", labels.join(", ")));
            }
        }
    }
    Ok((path, summary))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[ignore = "requires a local Cubism runtime export in APEX_VTS_TEST_MODEL"]
    fn installs_selected_cubism_export_in_vts_library() -> Result<()> {
        let model = PathBuf::from(std::env::var("APEX_VTS_TEST_MODEL")?);
        let tmp = tempfile::tempdir()?;
        let library = tmp.path().join("VTS Modelle");
        std::fs::create_dir(&library)?;
        let setup = std::env::var_os("APEX_VTS_TEST_SETUP").map(PathBuf::from);
        let first = install_vts(&model, &library, setup.as_deref())?;
        let repeated = install_vts(&model, &library, setup.as_deref())?;
        assert_eq!(first, repeated);
        let installed = std::fs::read_dir(library)?.collect::<std::io::Result<Vec<_>>>()?;
        assert_eq!(installed.len(), 1);
        assert_eq!(
            std::fs::read(&model)?,
            std::fs::read(installed[0].path().join(model.file_name().unwrap()))?,
        );
        Ok(())
    }

    #[test]
    fn selects_final_import_for_local_completion_only() {
        for (material, completed, filename) in [
            (Material::Decomposition, false, "APEX-Arbeitsmodell.psd"),
            (Material::Source, false, "APEX-Import.psd"),
            (Material::LocalInt8, true, "cubism/APEX-Import.psd"),
            (Material::LocalInt8WithLashes, true, "cubism/APEX-Import.psd"),
        ] {
            let cmd = generate_command(Path::new("figure.png"), Path::new("output"), material);
            assert_eq!(cmd.get_args().any(|arg| arg == "--local-int8"), completed);
            assert_eq!(cmd.get_args().any(|arg| arg == "--lash-continuation"), material == Material::LocalInt8WithLashes);
            assert_eq!(material.file(), filename);
        }
    }

    #[test]
    #[ignore = "requires an identified local Cubism workspace"]
    fn opens_registered_workspace_with_its_actual_editor_status() -> Result<()> {
        let reference = PathBuf::from(std::env::var("APEX_CUBISM_TEST_REFERENCE")?);
        let work = PathBuf::from(std::env::var("APEX_CUBISM_TEST_WORK")?);
        let expected = std::env::var("APEX_CUBISM_TEST_STATUS_TEXT")?;
        let status = open(&reference, &work)?;
        assert!(status.contains(&expected), "{status}");
        Ok(())
    }

    #[test]
    #[ignore = "requires installed INT8 weights and a local input PNG"]
    fn prepare_local_material_from_selected_png() -> Result<()> {
        let image = PathBuf::from(std::env::var("APEX_CUBISM_TEST_PNG")?);
        let folder = PathBuf::from(std::env::var("APEX_CUBISM_TEST_OUT")?);
        let (path, summary) = prepare_image(&image, &folder, b"{}", Material::LocalInt8, |s| {
            println!("{s}")
        })?;
        assert!(path.ends_with("cubism/APEX-Import.psd"));
        assert!(path.is_file());
        println!("{} {summary}", path.display());
        Ok(())
    }
}

pub fn from_image(
    reference: &Path,
    image: &Path,
    parent: &Path,
    intent: &[u8],
    material: Material,
    notify: impl Fn(String),
) -> Result<String> {
    let (path, summary) = prepare_image(image, parent, intent, material, notify)?;
    Ok(open(reference, &path)? + &summary)
}

pub fn open(reference: &Path, work: &Path) -> Result<String> {
    let script = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tools/open-cubism-pair.ps1");
    let mut command = Command::new("powershell.exe");
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let output = command
        .args(["-NoProfile", "-NonInteractive", "-File"])
        .arg(script)
        .arg("-Reference")
        .arg(reference)
        .arg("-Work")
        .arg(work)
        .output()
        .context("Cubism-Arbeitsplatz öffnen")?;
    if !output.status.success() {
        bail!("{}", String::from_utf8_lossy(&output.stderr).trim())
    }
    let result: serde_json::Value = serde_json::from_slice(&output.stdout)?;
    let filename = work.file_name().unwrap_or_default().to_string_lossy();
    anyhow::ensure!(
        result["reference"]["pid"].as_u64().is_some()
            && result["work"]["pid"].as_u64().is_some()
            && result["reference"]["pid"] != result["work"]["pid"],
        "Getrennte Editorfenster nicht bestätigt"
    );
    match result["work"]["status"].as_str() {
        Some("dialog-pending") => Ok(format!(
            "Im Arbeitsfenster für {filename} ist der Cubism-Dialog „{}“ offen.",
            result["work"]["dialogs"].get(0).and_then(|d| d.as_str()).unwrap_or("Cubism")
        )),
        Some("document-visible") => Ok(format!(
            "{filename} wird im separaten Cubism-Arbeitsfenster angezeigt."
        )),
        Some("awaiting-document") if work.extension().is_some_and(|ext| ext.eq_ignore_ascii_case("psd")) => Ok(format!(
            "Das Cubism-Arbeitsfenster (PID {}) zeigt noch keinen Dokumentnamen. Wenn „Model Settings“ erscheint, „Create new model from PSD file“ wählen. Arbeitsdatei: {}",
            result["work"]["pid"], work.display()
        )),
        Some("awaiting-document" | "unrecognized-title") => Ok(format!(
            "Cubism wurde für {} gestartet. Die Anzeige des Arbeitsdokuments steht noch aus.", work.display()
        )),
        _ => bail!("Das Arbeitsdokument konnte dem Cubism-Fenster nicht zugeordnet werden."),
    }
}
