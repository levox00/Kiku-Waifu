use crate::project::{Pose, Project};
use anyhow::{ensure, Context, Result};
use rune::{Source, Sources, Vm};
use serde_json::{json, Value};
use std::sync::Arc;

const EYES: [&str; 2] = ["ParamEyeLOpen", "ParamEyeROpen"];

pub fn available(p: &Project) -> bool {
    EYES.iter().all(|id| {
        p.parameters
            .iter()
            .any(|a| a.id == *id && a.minimum < a.maximum)
    })
}

pub fn blink(p: &Project, base: &Pose) -> Result<Value> {
    ensure!(available(p), "Die beiden Augenregler fehlen");
    let context = rune::Context::with_default_modules()?;
    let mut sources = Sources::new();
    sources.insert(Source::memory(include_str!("actions/blink.rn"))?)?;
    let unit = rune::prepare(&mut sources).with_context(&context).build()?;
    let mut vm = Vm::new(Arc::new(context.runtime()?), Arc::new(unit));
    let keys: Vec<(u32, f64)> = rune::from_value(vm.call(["blink"], ())?)?;
    let duration = keys.last().context("Leere Aktion")?.0;
    let mut samples = Vec::new();
    for (time, openness) in keys {
        let mut inputs = base.clone();
        for id in EYES {
            let axis = p
                .parameters
                .iter()
                .find(|a| a.id == id)
                .context("Augenregler fehlt")?;
            let start = base.get(id).copied().unwrap_or(axis.default);
            let value = if openness == 1.0 {
                start
            } else {
                axis.minimum + (start - axis.minimum) * openness
            };
            inputs.insert(id.into(), value);
        }
        samples.push(json!({"timeMs":time,"inputs":inputs}));
    }
    Ok(
        json!({"kind":"MotionClip","schemaVersion":1,"id":"blink","seed":0,"durationMs":duration,
              "initialState":{"physicsEnabled":false,"warmupMs":0},"samples":samples}),
    )
}
