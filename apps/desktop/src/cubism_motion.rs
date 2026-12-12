use anyhow::{bail, ensure, Context, Result};
use serde::Deserialize;
use std::{collections::BTreeMap, fs, path::Path};

#[derive(Deserialize)]
#[serde(rename_all = "PascalCase")]
struct File {
    version: u8,
    meta: Meta,
    curves: Vec<RawCurve>,
}

#[derive(Deserialize)]
#[serde(rename_all = "PascalCase")]
struct Meta {
    duration: f64,
}

#[derive(Deserialize)]
#[serde(rename_all = "PascalCase")]
struct RawCurve {
    id: String,
    target: String,
    segments: Vec<f64>,
}

type Point = [f64; 2];

enum Shape {
    Linear,
    Bezier(Point, Point),
    Step,
    InverseStep,
}

struct Segment {
    start: Point,
    end: Point,
    shape: Shape,
}

pub struct Curve {
    first: Point,
    segments: Vec<Segment>,
    pub peak: f64,
}

impl Curve {
    fn parse(raw: &[f64]) -> Result<Self> {
        ensure!(
            raw.len() >= 2 && raw.iter().all(|n| n.is_finite()),
            "Ungültige Kurvendaten"
        );
        let first = [raw[0], raw[1]];
        let mut start = first;
        let mut rest = &raw[2..];
        let mut segments = Vec::new();
        let mut peak = first[1].abs();
        while let Some((&kind, values)) = rest.split_first() {
            let size = if kind == 1.0 { 6 } else { 2 };
            ensure!(values.len() >= size, "Unvollständiges Kurvensegment");
            let end = [values[size - 2], values[size - 1]];
            ensure!(end[0] > start[0], "Kurvenzeiten müssen ansteigen");
            let shape = match kind {
                0. => Shape::Linear,
                1. => {
                    ensure!(
                        start[0] <= values[0] && values[0] <= values[2] && values[2] <= end[0],
                        "Nicht monotone Bézier-Zeitkurve"
                    );
                    peak = peak.max(values[1].abs()).max(values[3].abs());
                    Shape::Bezier([values[0], values[1]], [values[2], values[3]])
                }
                2. => Shape::Step,
                3. => Shape::InverseStep,
                _ => bail!("Unbekannter Cubism-Kurventyp {kind}"),
            };
            peak = peak.max(end[1].abs());
            segments.push(Segment { start, end, shape });
            start = end;
            rest = &values[size..];
        }
        Ok(Self {
            first,
            segments,
            peak,
        })
    }

    pub fn value(&self, time: f64) -> f64 {
        if time < self.first[0] {
            return self.first[1];
        }
        let idx = self.segments.partition_point(|s| s.end[0] <= time);
        let Some(s) = self.segments.get(idx) else {
            return self.segments.last().map_or(self.first[1], |s| s.end[1]);
        };
        match s.shape {
            Shape::Linear => {
                s.start[1] + (s.end[1] - s.start[1]) * (time - s.start[0]) / (s.end[0] - s.start[0])
            }
            Shape::Step => s.start[1],
            Shape::InverseStep => s.end[1],
            Shape::Bezier(a, b) => {
                let cubic = |u: f64, axis: usize| {
                    let t = 1. - u;
                    t * t * t * s.start[axis]
                        + 3. * t * t * u * a[axis]
                        + 3. * t * u * u * b[axis]
                        + u * u * u * s.end[axis]
                };
                let (mut lo, mut hi) = (0., 1.);
                for _ in 0..28 {
                    let middle = (lo + hi) * 0.5;
                    if cubic(middle, 0) < time {
                        lo = middle
                    } else {
                        hi = middle
                    }
                }
                cubic((lo + hi) * 0.5, 1)
            }
        }
    }
}

pub struct Motion {
    pub name: String,
    pub duration: f64,
    pub curves: BTreeMap<String, Curve>,
}

impl Motion {
    pub fn open(path: &Path) -> Result<Self> {
        ensure!(
            fs::metadata(path)?.len() <= 16 * 1024 * 1024,
            "Bewegungsdatei zu groß"
        );
        let file: File =
            serde_json::from_slice(&fs::read(path)?).context("Ungültige motion3.json")?;
        ensure!(
            file.version == 3 && file.meta.duration > 0. && file.meta.duration.is_finite(),
            "Ungültige Cubism-Bewegung"
        );
        let mut curves = BTreeMap::new();
        for raw in file.curves.into_iter().filter(|c| c.target == "Parameter") {
            let curve = Curve::parse(&raw.segments).with_context(|| raw.id.clone())?;
            ensure!(
                curves.insert(raw.id, curve).is_none(),
                "Parameter mehrfach vorhanden"
            );
        }
        ensure!(!curves.is_empty(), "Keine Parameterkurven in dieser Datei");
        Ok(Self {
            name: path
                .file_name()
                .unwrap_or_default()
                .to_string_lossy()
                .into_owned(),
            duration: file.meta.duration,
            curves,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn samples_cubism_segment_types_and_rejects_truncation() {
        let c = Curve::parse(&[
            0., 0., 0., 1., 1., 2., 2., 0., 3., 3., 1., 1., 3.1, 1., 3.3, 0., 4., 0.,
        ])
        .unwrap();
        assert_eq!(c.value(0.5), 0.5);
        assert_eq!(c.value(1.5), 1.);
        assert_eq!(c.value(2.5), 1.);
        assert!(c.value(3.5) < 0.4);
        assert_eq!(c.value(5.), 0.);
        assert!(Curve::parse(&[0., 0., 1., 0.2]).is_err());
    }
}
