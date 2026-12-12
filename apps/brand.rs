//! Shared presentation only. Project IDs, paths and wire formats do not depend on the name.
use std::sync::OnceLock;

pub const ICON: &[u8] = include_bytes!("../lab/viewer/assets/icon.png");
const BUILTIN: &str = include_str!("../lab/viewer/brand.json");

fn parse_name(config: &str) -> Option<String> {
    let json: serde_json::Value = serde_json::from_str(config).ok()?;
    let value = json.get("name")?.as_str()?.trim();
    if value.is_empty() || value.chars().any(char::is_control) {
        return None;
    }
    Some(value.to_owned())
}

/// In a checkout a rename takes effect at next launch. A standalone binary keeps its build name.
pub fn name() -> &'static str {
    static NAME: OnceLock<String> = OnceLock::new();
    NAME.get_or_init(|| {
        let config = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../lab/viewer/brand.json");
        std::fs::read_to_string(config)
            .ok()
            .and_then(|s| parse_name(&s))
            .or_else(|| parse_name(BUILTIN))
            .expect("invalid bundled display name")
    })
}

pub fn title(view: &str) -> String {
    format!("{} · {view}", name())
}

pub fn icon() -> image::RgbaImage {
    image::load_from_memory_with_format(ICON, image::ImageFormat::Png)
        .expect("invalid bundled window icon")
        .into_rgba8()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn display_name_is_replaceable_and_independent_of_ids() {
        assert_eq!(parse_name(r#"{"name":"  第二 ∞  "}"#).as_deref(), Some("第二 ∞"));
        for bad in ["{}", "!", r#"{"name":"  "}"#, r#"{"name":"X\nY"}"#] {
            assert!(parse_name(bad).is_none());
        }
        assert!(parse_name(BUILTIN).is_some());
        assert_eq!(title("Studio"), format!("{} · Studio", name()));
    }

    #[test]
    fn window_icon_has_a_transparent_corner_and_visible_cream_curve() {
        let image = icon();
        assert_eq!(image.dimensions(), (256, 256));
        assert_eq!(image.get_pixel(0, 0)[3], 0);
        assert!(image.pixels().any(|pixel| pixel.0 == [0xf1, 0xf0, 0xeb, 255]));
    }
}
