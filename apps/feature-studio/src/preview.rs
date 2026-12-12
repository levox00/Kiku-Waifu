//! Preview bust drawn in the app, used only for the Feature Studio's right-hand preview.
//!
//! Ported from the verified E-0057 selector figure (`apps/desktop/src/features/portrait.rs`) so
//! the two surfaces show the same drawn, monochrome 2D-VTuber bust. Coordinates stay on the
//! 256-square artboard. The UI variant renders straight-alpha RGBA frames into Rune
//! `Pixels`; it has no rig, texture, Cubism or export path.
use rune::Pixels;
use tiny_skia::{
    Color, FillRule, GradientStop, LineCap, LineJoin, LinearGradient, Mask, Paint, Path,
    PathBuilder, Pixmap, Point, SpreadMode, Stroke, Transform,
};

/// The drawn movements the bust can show. The pose code comes from the selector figure; the
/// eye-gaze, eye-opening and ribbon axes are small UI-only additions. A row without a matching
/// drawn movement shows the rest pose instead of borrowing an unrelated motion.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) enum Motion {
    Blink,
    Speak,
    Breath,
    Sway,
    Gaze,
    EyeShape,
    Spring,
    Accessory,
}

impl Motion {
    #[cfg(test)]
    pub(crate) const ALL: [Motion; 8] = [
        Motion::Blink,
        Motion::Speak,
        Motion::Breath,
        Motion::Sway,
        Motion::Gaze,
        Motion::EyeShape,
        Motion::Spring,
        Motion::Accessory,
    ];

    /// The time one full drawn cycle takes. Each movement gets its own pace so the preview
    /// reads as idle motion instead of a short flipbook.
    pub(crate) fn loop_seconds(self) -> f64 {
        match self {
            Motion::Blink => 3.4,
            Motion::Speak => 1.8,
            Motion::Breath => 3.6,
            Motion::Sway => 3.0,
            Motion::Gaze => 4.0,
            Motion::EyeShape => 2.8,
            Motion::Spring => 2.4,
            Motion::Accessory => 3.0,
        }
    }

    pub(crate) fn label(self) -> &'static str {
        match self {
            Motion::Blink => "Blink",
            Motion::Speak => "Mouth open",
            Motion::Breath => "Breath",
            Motion::Sway => "Hair sway",
            Motion::Gaze => "Gaze idle",
            Motion::EyeShape => "Eye shapes",
            Motion::Spring => "Head spring",
            Motion::Accessory => "Ribbon swing",
        }
    }
}

const INK: u8 = 22;
const HAIR: u8 = 45;
const HAIR_LIGHT: u8 = 108;
const SKIN: u8 = 247;
const RIM: u8 = 218;

#[derive(Clone, Copy, Default)]
struct Pose {
    yaw: f32,
    pitch: f32,
    roll: f32,
    blink: f32,
    mouth: f32,
    breath: f32,
    sway: f32,
    gaze_x: f32,
    gaze_y: f32,
    lid: f32,
    trinket: f32,
}

impl Pose {
    fn cheek_x(self, dx: f32, y: f32, profile: f32, sin_yaw: f32) -> f32 {
        let jaw = ((y - 113.) / 61.).clamp(0., 1.);
        let far_side = (dx * self.yaw.signum() / 59.).clamp(0., 1.);
        let horizontal = (1. - (dx / 66.).powi(2)).clamp(0., 1.);
        let vertical = (1. - ((y - 113.) / 82.).powi(2)).clamp(0., 1.);
        // The receding temple narrows faster than the lower jaw. Keep mass behind
        // the near ear, while the chin travels forward with the mandibular arch.
        let width = 0.67 + 0.13 * jaw - 0.24 * far_side;
        let shift = (13. + 14. * jaw + 5. * vertical) * self.yaw.signum();
        let lateral = dx * (1. + profile * (width - 1.)) * (1. + 0.32 * self.pitch * jaw);
        let center = shift * profile + 14. * horizontal * vertical * sin_yaw * (1. - profile);
        128. + lateral + center
    }

    fn point(self, part: Part, x: f32, y: f32) -> (f32, f32) {
        if matches!(part, Part::Body | Part::Ribbon) {
            let shoulder = ((x - 128.0).abs() / 60.0).min(1.0);
            let bx = x + (x - 128.0) * self.breath * 0.045;
            let by = y - self.breath * (2.0 + 4.0 * shoulder);
            if matches!(part, Part::Ribbon) {
                // The bow knot stays on the collar; the two tails swing below it.
                let drop = ((y - 219.0) / 22.0).clamp(0.0, 1.0);
                let angle = self.trinket * 0.35 * drop;
                let (sin, cos) = angle.sin_cos();
                let dx = x - 128.0;
                let dy = y - 219.0;
                return (
                    bx + dx * (cos - 1.0) - dy * sin,
                    by + dx * sin + dy * (cos - 1.0),
                );
            }
            return (bx, by);
        }
        if matches!(part, Part::Neck) {
            // The sternum follows the coat. The upper insertion travels with the jaw.
            // Interpolate their displacements, so the intermediate skin can bend.
            let t = ((197. - y) / 49.).clamp(0., 1.);
            let insertion = t * t * (3. - 2. * t);
            let bend = 4. * t * (1. - t);
            let (base_x, base_y) = self.point(Part::Body, x, y);
            let (rest_x, rest_y) = self.point(Part::Body, x, 148.);
            let (jaw_x, jaw_y) = self.point(Part::Face, x, 148.);
            let side = ((x - 128.) / 16.).clamp(-1., 1.);
            // The shortening side bulges at mid-neck; the lengthening side remains taut.
            let compression = (side * self.roll - 0.55 * self.pitch).clamp(-1., 1.);
            return (
                base_x
                    + insertion * (jaw_x - rest_x)
                    + bend * (side * 2.3 * compression + self.yaw * (2.1 + side * self.yaw)),
                base_y + insertion * (jaw_y - rest_y) + bend * side * (1.6 * self.roll + self.yaw),
            );
        }
        let (x, mut y) = match part {
            Part::Eye(side) | Part::Ear(side) => (128.0 + side * (23.0 + x), 111.0 + y),
            Part::Mouth => (128.0 + x, 147.0 + y),
            Part::Tail => {
                let free = ((y - 65.0) / 115.0).clamp(0.0, 1.0);
                (
                    x + self.sway * 23.0 * free * free,
                    y - self.sway.abs() * 5.0 * free * free,
                )
            }
            Part::Lock => {
                let free = ((y - 89.0) / 92.0).clamp(0.0, 1.0);
                (x + self.sway * 9.0 * free * free, y)
            }
            _ => (x, y),
        };
        let dx = x - 128.0;
        let horizontal = (1.0 - (dx / 66.0).powi(2)).clamp(0., 1.);
        let vertical = (1.0 - ((y - 113.) / 82.).powi(2)).clamp(0., 1.);
        let yaw = self.yaw;
        let (sin_yaw, cos_yaw) = (yaw * 1.05).sin_cos();
        let nose_relief = ((y - 94.) / 38.).clamp(0., 1.);
        let turn = yaw.abs().clamp(0., 1.);
        let profile = turn * turn * (3. - 2. * turn);
        let far_side = (dx * yaw.signum() / 59.).clamp(0., 1.);
        // Contour points describe the visible envelope. Facial landmarks sit on its front surface.
        // Treating the outline as painted landmarks collapses the skull onto the nose on a turn.
        let (x, pitch_depth) = match part {
            Part::Eye(side) => {
                let center = side * 23.;
                let tangent = (cos_yaw - side * sin_yaw * 0.48).max(0.12);
                (
                    128. + center * cos_yaw + 40. * sin_yaw + (dx - center) * tangent,
                    32. * vertical,
                )
            }
            Part::Ear(side) => {
                let temple = self.cheek_x(side * (53. - 6. * turn), 112., profile, sin_yaw);
                (temple + (dx - side * 53.) * cos_yaw, 2.)
            }
            Part::Nose | Part::NoseSide => {
                let relief = 43. + 19. * nose_relief;
                let lateral = if matches!(part, Part::NoseSide) {
                    dx * sin_yaw
                } else {
                    dx * cos_yaw
                };
                (
                    128. + relief * sin_yaw + lateral,
                    (34. + 5. * nose_relief) * vertical,
                )
            }
            Part::Mouth => (
                128. + dx * cos_yaw + (43. + 9. * profile) * sin_yaw,
                32. * vertical,
            ),
            Part::LipSide => (128. + (54. + dx) * sin_yaw, 32. * vertical),
            Part::Face => (
                self.cheek_x(dx, y, profile, sin_yaw),
                (9. + 19. * horizontal) * vertical,
            ),
            Part::Fringe => (
                128. + dx * (0.80 + 0.20 * cos_yaw - 0.25 * profile * far_side)
                    + 33.
                        * (horizontal * (1. - 0.72 * profile) + 0.25 * profile)
                        * vertical
                        * sin_yaw,
                28. * horizontal * vertical,
            ),
            Part::Lock => (
                128. + dx * (0.53 + 0.47 * cos_yaw - 0.28 * profile * far_side)
                    + (18. - 8. * profile * far_side) * sin_yaw,
                12. * vertical,
            ),
            Part::Back => (
                128. + dx * (0.87 + 0.13 * cos_yaw - 0.22 * profile * far_side)
                    - 10. * sin_yaw * vertical,
                2. * vertical,
            ),
            Part::Tail => (
                128. + dx * (0.68 + 0.32 * cos_yaw) - 15. * sin_yaw,
                2. * vertical,
            ),
            Part::Body | Part::Neck | Part::Ribbon => unreachable!(),
        };
        // Positive Cubism Y raises the facial plane. Crown and neck move less than the features.
        let pitch = self.pitch * 0.24;
        // Looking down brings more of the crown into view. Looking up rolls the chin
        // into the facial silhouette while keeping the top of the skull nearly level.
        let upper = ((105. - y) / 70.).clamp(0., 1.);
        let jaw = ((y - 116.) / 60.).clamp(0., 1.);
        // The visible top of the hair rolls forward over the crown on a downward nod.
        // Taper this drop above the brow, where the facial features retain their own pivots.
        let nod_offset = (-self.pitch).max(0.) * (3. + 8. * upper + 12. * upper * upper)
            - self.pitch.max(0.) * (3. * upper + 4.5 * jaw);
        y = 114. + (y - 114.) * pitch.cos() - pitch.sin() * pitch_depth;
        y += nod_offset;
        let angle = self.roll * 0.245;
        let (sin, cos) = angle.sin_cos();
        (
            128.0 + (x - 128.0) * cos - (y - 178.0) * sin,
            178.0 + (x - 128.0) * sin + (y - 178.0) * cos - self.breath * 1.1,
        )
    }
}

#[derive(Clone, Copy)]
enum Part {
    Body,
    Neck,
    Back,
    Face,
    Fringe,
    Lock,
    Tail,
    Eye(f32),
    Ear(f32),
    Nose,
    NoseSide,
    Mouth,
    LipSide,
    Ribbon,
}

type Cubic = [i16; 6];
type StrokeStyle = Option<(u8, f32)>;

// From the left jaw insertion to the collar, across the hidden base, then up the right side.
const NECK_CURVES: [Cubic; 7] = [
    [116, 161, 116, 173, 114, 181],
    [113, 188, 109, 191, 103, 195],
    [111, 205, 121, 218, 127, 220],
    [129, 222, 130, 222, 133, 220],
    [140, 212, 148, 202, 154, 195],
    [147, 191, 144, 187, 143, 180],
    [141, 170, 140, 158, 142, 148],
];

const FACE_CURVES: [Cubic; 7] = [
    [73, 70, 94, 46, 129, 46],
    [161, 46, 184, 66, 184, 96],
    [184, 113, 179, 131, 169, 144],
    [159, 158, 144, 170, 131, 175],
    [128, 176, 126, 176, 123, 174],
    [108, 167, 90, 153, 81, 138],
    [74, 128, 73, 114, 73, 102],
];

struct Drawing {
    pixels: Pixmap,
    pose: Pose,
    transform: Transform,
}

fn ink(gray: u8) -> Paint<'static> {
    let mut paint = Paint::default();
    paint.set_color_rgba8(gray, gray, gray, 255);
    paint
}

impl Drawing {
    fn path<T: Copy + Into<f32>>(
        &self,
        part: Part,
        start: (T, T),
        curves: &[[T; 6]],
        closed: bool,
    ) -> Path {
        let map = |x: T, y: T| self.pose.point(part, x.into(), y.into());
        let mut path = PathBuilder::new();
        let (x, y) = map(start.0, start.1);
        path.move_to(x, y);
        for &[x1, y1, x2, y2, x3, y3] in curves {
            let (ax, ay) = map(x1, y1);
            let (bx, by) = map(x2, y2);
            let (cx, cy) = map(x3, y3);
            path.cubic_to(ax, ay, bx, by, cx, cy);
        }
        if closed {
            path.close();
        }
        path.finish().expect("illustration path has segments")
    }

    fn draw(&mut self, path: &Path, fill: Option<u8>, outline: StrokeStyle, mask: Option<&Mask>) {
        if let Some(gray) = fill {
            self.pixels
                .fill_path(path, &ink(gray), FillRule::Winding, self.transform, mask);
        }
        if let Some((gray, width)) = outline {
            let stroke = Stroke {
                width,
                line_cap: LineCap::Round,
                line_join: LineJoin::Round,
                ..Stroke::default()
            };
            self.pixels
                .stroke_path(path, &ink(gray), &stroke, self.transform, mask);
        }
    }
    fn shape(
        &mut self,
        part: Part,
        start: (i16, i16),
        curves: &[Cubic],
        fill: u8,
        outline: StrokeStyle,
    ) {
        let path = self.path(part, start, curves, true);
        self.draw(&path, Some(fill), outline, None);
    }
    fn line(&mut self, part: Part, start: (i16, i16), curves: &[Cubic], color: u8, width: f32) {
        let path = self.path(part, start, curves, false);
        self.draw(&path, None, Some((color, width)), None);
    }
    fn ellipse(
        &mut self,
        part: Part,
        center: (f32, f32),
        rx: f32,
        ry: f32,
        gray: u8,
        mask: Option<&Mask>,
    ) {
        let (cx, cy) = center;
        let mut p = PathBuilder::new();
        let map = |x: f32, y: f32| self.pose.point(part, cx + rx * x, cy + ry * y);
        let (x, y) = map(1.0, 0.0);
        p.move_to(x, y);
        let k = 0.552285;
        for (a, b, c) in [
            ((1., k), (k, 1.), (0., 1.)),
            ((-k, 1.), (-1., k), (-1., 0.)),
            ((-1., -k), (-k, -1.), (0., -1.)),
            ((k, -1.), (1., -k), (1., 0.)),
        ] {
            let (ax, ay) = map(a.0, a.1);
            let (bx, by) = map(b.0, b.1);
            let (ex, ey) = map(c.0, c.1);
            p.cubic_to(ax, ay, bx, by, ex, ey);
        }
        p.close();
        self.draw(&p.finish().unwrap(), Some(gray), None, mask);
    }

    fn back_hair(&mut self) {
        use Part::{Back, Tail};
        // A tied side ponytail sits behind the face and the shoulder.
        self.shape(
            Tail,
            (172, 65),
            &[
                [183, 49, 202, 48, 212, 63],
                [228, 85, 206, 117, 211, 144],
                [212, 158, 221, 167, 229, 169],
                [218, 176, 208, 168, 204, 163],
                [207, 174, 211, 181, 218, 185],
                [199, 182, 193, 166, 193, 154],
                [187, 169, 189, 178, 191, 185],
                [170, 164, 185, 130, 179, 103],
                [178, 86, 168, 80, 172, 65],
            ],
            HAIR,
            Some((RIM, 1.65)),
        );
        self.line(
            Tail,
            (196, 63),
            &[
                [214, 80, 194, 109, 202, 139],
                [207, 158, 211, 158, 216, 163],
            ],
            HAIR_LIGHT,
            1.1,
        );
        self.shape(
            Tail,
            (201, 68),
            &[[210, 80, 205, 96, 201, 105], [203, 92, 205, 81, 201, 76]],
            120,
            None,
        );
        self.shape(
            Back,
            (61, 122),
            &[
                [53, 99, 61, 65, 84, 48],
                [99, 35, 129, 28, 150, 35],
                [177, 39, 191, 62, 193, 92],
                [196, 123, 181, 154, 192, 171],
                [185, 169, 177, 163, 175, 155],
                [177, 173, 170, 182, 171, 188],
                [161, 183, 153, 172, 152, 163],
                [145, 188, 121, 186, 109, 179],
                [96, 191, 83, 187, 78, 180],
                [73, 179, 66, 182, 61, 185],
                [62, 177, 65, 170, 67, 164],
                [56, 175, 51, 172, 48, 172],
                [58, 156, 62, 142, 61, 122],
            ],
            37,
            Some((RIM, 1.7)),
        );
        self.line(Back, (72, 124), &[[72, 146, 69, 166, 63, 174]], 90, 1.0);
        self.line(Back, (164, 131), &[[162, 151, 164, 166, 169, 175]], 91, 1.0);
    }

    fn neck_outline(&self) -> Path {
        self.path(Part::Neck, (114, 148), &NECK_CURVES, true)
    }

    fn neck_mask(&self) -> Mask {
        let mut mask = Mask::new(self.pixels.width(), self.pixels.height()).unwrap();
        mask.fill_path(
            &self.neck_outline(),
            FillRule::Winding,
            true,
            self.transform,
        );
        mask
    }

    fn jaw_shadow(&mut self, neck: &Mask) {
        // Project the posed mandibular arc onto the receiving skin. A broad penumbra
        // and a short contact shadow keep the underside readable in diagonal views.
        let jaw = self.cheek_outline();
        let lateral = 1.4 - 2.6 * self.pose.yaw + 1.7 * self.pose.roll;
        let depth = 6.4 + 2.7 * self.pose.pitch + 1.5 * self.pose.yaw.abs();
        for (reach, gray) in [(1., 203), (0.50, 173)] {
            let cast = jaw
                .clone()
                .transform(Transform::from_translate(lateral * reach, depth * reach))
                .unwrap();
            self.draw(&cast, Some(gray), None, Some(neck));
        }
    }

    fn neck(&mut self) {
        let skin = self.neck_outline();
        self.draw(&skin, Some(SKIN), None, None);
        let mut mask = Mask::new(self.pixels.width(), self.pixels.height()).unwrap();
        mask.fill_path(&skin, FillRule::Winding, true, self.transform);
        self.jaw_shadow(&mask);
        // The chin covers the upper end and the lapels cover the lower ends.
        // Only the two anatomical side contours carry a line.
        self.line(Part::Neck, (114, 148), &NECK_CURVES[..2], 57, 1.15);
        self.line(Part::Neck, (154, 195), &NECK_CURVES[5..], 57, 1.15);
    }

    fn body(&mut self) {
        use Part::Body;
        self.shape(
            Body,
            (26, 249),
            &[
                [31, 235, 34, 220, 43, 213],
                [56, 204, 75, 204, 91, 194],
                [98, 190, 103, 183, 112, 183],
                [123, 189, 138, 189, 146, 183],
                [156, 184, 158, 193, 167, 196],
                [182, 203, 202, 203, 213, 213],
                [223, 223, 227, 238, 230, 249],
                [188, 254, 69, 254, 26, 249],
            ],
            52,
            Some((RIM, 1.6)),
        );
        self.neck();
        self.collar();
    }

    fn collar(&mut self) {
        use Part::Body;
        // Dark sailor jacket, contrasting folded lapels and a tied ribbon.
        self.shape(
            Body,
            (104, 188),
            &[
                [97, 191, 89, 196, 84, 201],
                [97, 206, 110, 216, 122, 230],
                [122, 223, 124, 219, 128, 215],
                [118, 206, 110, 197, 104, 188],
            ],
            225,
            Some((INK, 1.1)),
        );
        self.shape(
            Body,
            (151, 188),
            &[
                [159, 191, 167, 197, 172, 200],
                [156, 208, 143, 219, 134, 229],
                [132, 221, 129, 217, 128, 215],
                [138, 206, 146, 197, 151, 188],
            ],
            225,
            Some((INK, 1.1)),
        );
        self.line(Body, (90, 200), &[[104, 205, 116, 216, 121, 221]], 83, 1.1);
        self.line(Body, (166, 200), &[[153, 206, 144, 214, 136, 221]], 83, 1.1);
        self.shape(
            Body,
            (127, 217),
            &[
                [118, 214, 110, 212, 106, 212],
                [106, 217, 108, 223, 110, 226],
                [116, 226, 122, 220, 127, 219],
                [133, 225, 139, 226, 145, 226],
                [147, 220, 149, 215, 147, 212],
                [138, 213, 132, 215, 127, 217],
            ],
            113,
            Some((INK, 1.1)),
        );
        self.shape(
            Part::Ribbon,
            (125, 218),
            &[
                [122, 227, 118, 233, 114, 241],
                [119, 240, 122, 238, 125, 236],
                [127, 230, 129, 224, 131, 220],
                [133, 227, 136, 233, 140, 237],
                [140, 233, 140, 230, 140, 226],
                [135, 221, 133, 218, 129, 217],
            ],
            107,
            Some((INK, 1.0)),
        );
        self.ellipse(Body, (128., 218.), 3.0, 3.8, 235, None);
        self.line(Body, (47, 216), &[[50, 222, 51, 233, 49, 246]], 113, 1.1);
        self.line(
            Body,
            (207, 216),
            &[[205, 224, 205, 237, 207, 246]],
            113,
            1.1,
        );
    }

    fn cheek_outline(&self) -> Path {
        self.path(Part::Face, (73, 102), &FACE_CURVES, true)
    }

    fn soften_inner_jaw(&mut self) {
        let strength = (0.66 * self.pose.yaw.abs() + 0.79 * self.pose.pitch.max(0.)).min(0.86);
        if strength <= 0.001 {
            return;
        }
        let jaw = self.path(Part::Face, (169, 144), &FACE_CURVES[3..6], false);
        let mask = self.neck_mask();
        let (lx, ly) = self.pose.point(Part::Neck, 111., 170.);
        let (rx, ry) = self.pose.point(Part::Neck, 145., 170.);
        let tint = Color::from_rgba8(SKIN, SKIN, SKIN, (255. * strength).round() as u8);
        let clear = Color::from_rgba8(SKIN, SKIN, SKIN, 0);
        let mut paint = ink(SKIN);
        paint.shader = LinearGradient::new(
            Point::from_xy(lx, ly),
            Point::from_xy(rx, ry),
            vec![
                GradientStop::new(0., clear),
                GradientStop::new(0.28, tint),
                GradientStop::new(0.75, tint),
                GradientStop::new(1., clear),
            ],
            SpreadMode::Pad,
            Transform::identity(),
        )
        .expect("neck section has positive width");
        let stroke = Stroke {
            width: 1.7,
            line_cap: LineCap::Round,
            line_join: LineJoin::Round,
            ..Stroke::default()
        };
        self.pixels
            .stroke_path(&jaw, &paint, &stroke, self.transform, Some(&mask));
    }

    fn nasal_plane(&self) -> Path {
        self.path(
            Part::NoseSide,
            (125i16, 94),
            &[
                [126, 106, 130, 116, 131, 123],
                [133, 129, 131, 132, 127, 133],
                [125, 134, 119, 134, 116, 136],
                [119, 131, 119, 124, 119, 118],
                [119, 110, 120, 99, 125, 94],
            ],
            true,
        )
    }

    fn lip_plane(&self) -> Path {
        // The lower lip follows the opening jaw. The philtrum, lip corners and
        // labiomental fold remain joined as the side plane rolls out of the cheek.
        let drop = 5. * self.pose.mouth.clamp(0., 1.);
        self.path(
            Part::LipSide,
            (133., 132.),
            &[
                [131., 136., 130., 139., 132., 142.],
                [134., 143., 135., 145., 134., 146.],
                [133., 147., 132., 148., 132., 148. + drop],
                [135., 149. + drop, 134., 151. + drop, 131., 152. + drop],
                [128., 154. + drop, 125., 155. + drop, 123., 159. + drop],
                [121., 162. + drop, 116., 164., 113., 164.],
                [105., 155., 103., 140., 106., 132.],
                [116., 130., 124., 131., 133., 132.],
            ],
            true,
        )
    }

    fn skin(&mut self, cheek: &Path) {
        let outline = Some((INK, 1.7));
        if self.pose.yaw.abs() < 0.001 {
            self.draw(cheek, Some(SKIN), outline, None);
            return;
        }
        let nose = self.nasal_plane();
        let lips = self.lip_plane();
        // Stroke the material union: each fill covers the interior seams of the other
        // surfaces. Only exposed edges contribute ink to the profile.
        for surface in [cheek, &nose, &lips] {
            self.draw(surface, Some(SKIN), outline, None);
        }
        for surface in [cheek, &nose, &lips] {
            self.draw(surface, Some(SKIN), None, None);
        }
        let mut exposed_cheek = Mask::new(self.pixels.width(), self.pixels.height()).unwrap();
        for plane in [&nose, &lips] {
            exposed_cheek.fill_path(plane, FillRule::Winding, true, self.transform);
        }
        exposed_cheek.invert();
        self.draw(cheek, None, outline, Some(&exposed_cheek));
    }

    fn face(&mut self) {
        use Part::{Face, Mouth, Nose};
        for side in [-1., 1.] {
            let ear = Part::Ear(side);
            self.shape(
                ear,
                (30, 1),
                &[[39, -6, 42, 3, 38, 12], [36, 19, 30, 22, 27, 17]],
                217,
                Some((INK, 1.5)),
            );
            self.line(ear, (32, 7), &[[37, 1, 37, 8, 33, 12]], 140, 1.3);
        }
        let cheek = self.cheek_outline();
        self.skin(&cheek);
        self.soften_inner_jaw();
        self.shape(
            Face,
            (74, 93),
            &[
                [84, 66, 105, 53, 137, 53],
                [156, 54, 170, 65, 178, 78],
                [162, 73, 152, 73, 144, 73],
                [139, 84, 126, 95, 115, 100],
                [120, 93, 123, 86, 123, 82],
                [110, 95, 96, 99, 86, 100],
                [83, 109, 79, 117, 76, 121],
            ],
            216,
            None,
        );
        for side in [-1., 1.] {
            self.eye_on_surface(side, &cheek);
        }
        self.nose_side();
        self.line(
            Nose,
            (128, 123),
            &[
                [128, 126, 126, 129, 125, 131],
                [125, 132, 127, 132, 129, 132],
            ],
            145,
            1.05,
        );
        self.ellipse(Nose, (130.7, 132.2), 0.8, 0.55, 95, None);
        let open = self.pose.mouth.clamp(0., 1.);
        let w = 9.0 - open * 2.0;
        let top = 1.5 - open * 4.5;
        let bottom = 1.5 + open * 9.5;
        let corners = open - 1.0;
        let opening = self.path(
            Mouth,
            (-w, corners),
            &[
                [-5., top, 5., top, w, corners],
                [5., bottom, -5., bottom, -w, corners],
            ],
            true,
        );
        self.draw(&opening, Some(48), Some((INK, 1.15)), None);
        if open > 0.35 {
            let y = bottom * 0.52;
            let tongue = self.path(
                Mouth,
                (-3., y),
                &[[-1., y - 0.6, 1., y - 0.6, 3., y]],
                false,
            );
            self.draw(&tongue, None, Some((145, (open - 0.35) * 1.8)), None);
        }
        let lip_y = 4.0 + open * 6.8;
        let lip = self.path(
            Mouth,
            (-3., lip_y),
            &[[-1., lip_y + 1., 1., lip_y + 1., 3., lip_y]],
            false,
        );
        self.draw(&lip, None, Some((178, 0.8)), None);
    }

    fn nose_side(&mut self) {
        let turn = self.pose.yaw.abs().min(1.);
        if turn < 0.001 {
            return;
        }
        // The near cheek and nasal bridge cover the inner corner of the far eye as their
        // projected surfaces cross. The eye and its blinking animation stay behind them.
        let side = Part::NoseSide;
        let profile = self.nasal_plane();
        self.draw(&profile, Some(SKIN), None, None);
        self.line(
            side,
            (128, 105),
            &[
                [127, 111, 130, 120, 131, 123],
                [133, 129, 131, 132, 127, 133],
            ],
            148,
            0.95 * turn,
        );
    }

    fn eye_on_surface(&mut self, side: f32, cheek: &Path) {
        let draw = |d: &mut Drawing| {
            d.eye(side);
            let skin = Part::Eye(side);
            d.line(skin, (8, 18), &[[8, 18, 9, 16, 10, 15]], 180, 0.8);
            d.line(skin, (12, 18), &[[12, 18, 13, 16, 14, 15]], 180, 0.8);
        };
        if side * self.pose.yaw <= 0.18 {
            draw(self);
            return;
        }
        let mut layer = Self {
            pose: self.pose,
            transform: self.transform,
            pixels: Pixmap::new(self.pixels.width(), self.pixels.height()).unwrap(),
        };
        draw(&mut layer);
        let mut mask = Mask::new(layer.pixels.width(), layer.pixels.height()).unwrap();
        mask.fill_path(cheek, FillRule::Winding, true, self.transform);
        self.pixels.draw_pixmap(
            0,
            0,
            layer.pixels.as_ref(),
            &Default::default(),
            Transform::identity(),
            Some(&mask),
        );
    }

    fn eye(&mut self, side: f32) {
        let eye = Part::Eye(side);
        self.shape(
            eye,
            (-11, -15),
            &[[-5, -19, 7, -21, 14, -17], [7, -18, -2, -16, -11, -14]],
            72,
            None,
        );
        let closure = self.pose.blink.clamp(0., 1.);
        let lid = self.pose.lid.clamp(-1., 1.);
        let upper = -11.0 + 19.0 * closure - 5.4 * lid;
        let outer = -12.0 + 19.0 * closure - 4.4 * lid;
        let (gaze_x, gaze_y) = (self.pose.gaze_x * 3.8, self.pose.gaze_y * 2.4);
        let top = [[-6., upper, 7., outer, 14., -4.]];
        if closure < 0.98 {
            let aperture = self.path(
                eye,
                (-13., 1.),
                &[top[0], [8., 7., -5., 8., -13., 1.]],
                true,
            );
            self.draw(&aperture, Some(255), None, None);
            let mut mask = Mask::new(self.pixels.width(), self.pixels.height()).unwrap();
            mask.fill_path(&aperture, FillRule::Winding, true, self.transform);
            self.ellipse(eye, (0.2 + gaze_x, -1. + gaze_y), 7.5, 9.0, 31, Some(&mask));
            self.ellipse(eye, (gaze_x, 0.3 + gaze_y), 5.6, 6.6, 103, Some(&mask));
            self.ellipse(eye, (gaze_x, -1.5 + gaze_y), 3.4, 5.1, 24, Some(&mask));
            self.ellipse(
                eye,
                (-side * 2.4 + gaze_x, -4.4 + gaze_y),
                2.15,
                2.1,
                255,
                Some(&mask),
            );
            self.ellipse(
                eye,
                (side * 2.4 + gaze_x, 2.6 + gaze_y),
                1.0,
                0.95,
                231,
                Some(&mask),
            );
            self.line(eye, (14, -4), &[[12, 1, 10, 3, 8, 4]], 61, 1.0);
        }
        let lid = self.path(eye, (-13., 1.), &top, false);
        self.draw(&lid, None, Some((INK, 2.15)), None);
        let lashes = self.path(
            eye,
            (8., outer / 2.),
            &[
                [12., outer / 2. - 2., 14., -5., 18., -8.],
                [17., -4., 15., -2., 13., -2.],
            ],
            true,
        );
        self.draw(&lashes, Some(INK), None, None);
        self.line(eye, (14, -4), &[[15, -6, 16, -7, 16, -9]], INK, 1.0);
    }

    fn side_lock(&mut self, right: bool) {
        use Part::Lock;
        if !right {
            self.shape(
                Lock,
                (71, 76),
                &[
                    [62, 88, 62, 103, 67, 122],
                    [73, 140, 77, 159, 68, 176],
                    [75, 172, 79, 168, 81, 162],
                    [79, 175, 73, 183, 71, 186],
                    [89, 176, 93, 156, 86, 135],
                    [80, 118, 83, 108, 87, 99],
                    [89, 89, 84, 78, 71, 76],
                ],
                HAIR,
                Some((INK, 1.3)),
            );
            self.line(Lock, (70, 105), &[[69, 124, 87, 148, 77, 170]], 110, 1.0);
            return;
        }
        self.shape(
            Lock,
            (174, 77),
            &[
                [185, 83, 186, 102, 181, 120],
                [174, 139, 166, 153, 173, 168],
                [166, 165, 163, 154, 164, 147],
                [159, 157, 162, 165, 162, 169],
                [152, 153, 160, 135, 168, 117],
                [172, 106, 166, 92, 174, 77],
            ],
            HAIR,
            Some((INK, 1.35)),
        );
        self.line(
            Lock,
            (177, 106),
            &[[177, 126, 162, 143, 166, 157]],
            116,
            1.0,
        );
    }

    fn bangs(&mut self) {
        use Part::Fringe;
        self.shape(
            Fringe,
            (60, 111),
            &[
                [54, 91, 59, 68, 72, 52],
                [85, 36, 103, 29, 121, 31],
                [114, 28, 116, 24, 120, 21],
                [121, 26, 125, 28, 130, 30],
                [153, 28, 174, 40, 184, 58],
                [192, 71, 194, 91, 185, 108],
                [182, 103, 178, 98, 174, 94],
                [168, 87, 162, 83, 157, 77],
                [161, 88, 166, 93, 169, 97],
                [152, 92, 141, 82, 137, 69],
                [133, 80, 124, 89, 112, 95],
                [117, 89, 121, 82, 122, 76],
                [114, 87, 103, 96, 90, 100],
                [93, 96, 96, 91, 98, 86],
                [87, 96, 83, 105, 79, 119],
                [75, 114, 73, 107, 74, 101],
                [68, 113, 66, 118, 65, 124],
                [61, 119, 60, 115, 60, 111],
            ],
            HAIR,
            Some((RIM, 1.45)),
        );
        self.line(Fringe, (63, 96), &[[64, 72, 79, 53, 103, 43]], 99, 1.1);
        self.line(Fringe, (81, 88), &[[88, 68, 103, 50, 123, 40]], 109, 1.0);
        self.line(Fringe, (104, 87), &[[120, 72, 124, 56, 131, 46]], 105, 0.9);
        self.line(Fringe, (140, 45), &[[145, 58, 150, 72, 161, 82]], 104, 1.1);
        self.shape(
            Fringe,
            (74, 68),
            &[
                [81, 58, 92, 50, 101, 47],
                [96, 51, 94, 54, 94, 55],
                [87, 57, 79, 64, 74, 68],
            ],
            152,
            None,
        );
        self.shape(
            Fringe,
            (145, 40),
            &[
                [160, 43, 172, 51, 178, 61],
                [170, 55, 167, 55, 164, 54],
                [159, 48, 152, 44, 145, 40],
            ],
            136,
            None,
        );
        // Two crossing enamel pins make the fringe readable even at menu size.
        self.line(Fringe, (164, 64), &[[169, 65, 174, 68, 179, 71]], 219, 2.4);
        self.line(Fringe, (167, 62), &[[169, 66, 171, 70, 173, 74]], 219, 2.0);
    }

    fn rasterize(side: u32, pose: Pose, background: Color) -> Pixmap {
        let mut drawing = Self {
            pixels: Pixmap::new(side, side).unwrap(),
            pose,
            transform: Transform::from_scale(side as f32 / 256.0, side as f32 / 256.0),
        };
        drawing.pixels.fill(background);
        drawing.back_hair();
        drawing.body();
        let far_right = pose.yaw > 0.;
        let travel = ((pose.yaw.abs() - 0.18) / 0.64).clamp(0., 1.);
        if travel > 0. {
            drawing.side_lock(far_right);
        }
        drawing.face();
        drawing.side_lock(!far_right);
        if travel == 0. {
            drawing.side_lock(far_right);
        } else if travel < 1. {
            // Only the overlapping far lock transitions behind the cheek. Keep its silhouette
            // intact against the rear hair throughout the turn.
            let mut layer = Self {
                pose,
                transform: drawing.transform,
                pixels: Pixmap::new(side, side).unwrap(),
            };
            layer.side_lock(far_right);
            let opacity = 1. - travel * travel * (3. - 2. * travel);
            let paint = tiny_skia::PixmapPaint {
                opacity,
                ..Default::default()
            };
            drawing.pixels.draw_pixmap(
                0,
                0,
                layer.pixels.as_ref(),
                &paint,
                Transform::identity(),
                None,
            );
        }
        drawing.bangs();
        drawing.pixels
    }
}

pub(crate) const FRAME_COUNT: usize = 24;
pub(crate) const SIDE: u32 = 384;

/// Interpolates a small keyed track with a smoothstep between keys.
fn track(phase: f32, keys: &[(f32, f32)]) -> f32 {
    for pair in keys.windows(2) {
        let (t0, v0) = pair[0];
        let (t1, v1) = pair[1];
        if phase <= t1 {
            let u = ((phase - t0) / (t1 - t0)).clamp(0.0, 1.0);
            let smooth = u * u * (3.0 - 2.0 * u);
            return v0 + (v1 - v0) * smooth;
        }
    }
    keys.last().map_or(0.0, |&(_, value)| value)
}

/// One blink per loop. The eyes stay open for most of the cycle, close quickly and reopen;
/// a uniform triangular blink would make them droop shut for seconds at this loop length.
const BLINK: &[(f32, f32)] = &[
    (0.00, 0.0),
    (0.44, 0.0),
    (0.49, 0.92),
    (0.54, 0.92),
    (0.60, 0.0),
    (1.00, 0.0),
];

const GAZE_X: &[(f32, f32)] = &[
    (0.0, 0.0),
    (0.10, 0.0),
    (0.18, -1.0),
    (0.46, -1.0),
    (0.54, 1.0),
    (0.80, 1.0),
    (0.88, 0.0),
    (1.0, 0.0),
];
const GAZE_Y: &[(f32, f32)] = &[
    (0.0, 0.0),
    (0.18, 0.12),
    (0.46, 0.12),
    (0.54, -0.08),
    (0.80, -0.08),
    (0.88, 0.0),
    (1.0, 0.0),
];

/// A pose on the looping preview phase. Blink closes once per loop; mouth and breath open and
/// close once per loop; gaze holds and glances; eye shapes morph between half-lidded and wide;
/// the head spring turns with a damped overshoot; hair and the collar ribbon sway.
fn pose_at(motion: Motion, phase: f32, amplitude: f32) -> Pose {
    let wave = (std::f32::consts::TAU * phase).cos();
    let mut pose = Pose::default();
    match motion {
        Motion::Blink => pose.blink = track(phase, BLINK) * amplitude,
        Motion::Speak => pose.mouth = (0.5 - 0.5 * wave) * amplitude,
        Motion::Breath => pose.breath = (0.5 - 0.5 * wave) * amplitude,
        Motion::Sway => pose.sway = wave * 0.9 * amplitude,
        Motion::Gaze => {
            pose.gaze_x = track(phase, GAZE_X) * amplitude;
            pose.gaze_y = track(phase, GAZE_Y) * amplitude;
        }
        Motion::EyeShape => pose.lid = wave * amplitude,
        Motion::Spring => {
            // A damped step from one side to the other. The mirrored second half makes the
            // turn repeat without a jump at the loop boundary.
            let step =
                |t: f32| 1.0 - (-5.5 * t).exp() * ((8.0 * t).cos() + (5.5 / 8.0) * (8.0 * t).sin());
            let half = (phase * 2.0) % 1.0;
            let value = if phase < 0.5 {
                -1.0 + 2.0 * step(half)
            } else {
                1.0 - 2.0 * step(half)
            };
            pose.yaw = value * 0.85 * amplitude;
        }
        Motion::Accessory => pose.trinket = wave * 0.9 * amplitude,
    }
    pose
}

fn render_pose(pose: Pose) -> Pixels {
    let pixmap = Drawing::rasterize(SIDE, pose, Color::TRANSPARENT);
    let mut rgba = Vec::with_capacity(pixmap.data().len());
    for pixel in pixmap.pixels() {
        let color = pixel.demultiply();
        rgba.extend_from_slice(&[color.red(), color.green(), color.blue(), color.alpha()]);
    }
    Pixels::from_rgba(SIDE, SIDE, rgba)
}

/// Loop frames for one motion at one amplitude. Frame `i` sits at phase
/// `(i + 0.5) / FRAME_COUNT`, so a centered frame always shows a moved pose instead of the
/// neutral one. Playback uses `Motion::loop_seconds` to stretch the same frames over a
/// natural cycle.
pub(crate) fn frames(motion: Motion, amplitude: f32) -> Vec<Pixels> {
    (0..FRAME_COUNT)
        .map(|i| {
            let phase = (i as f32 + 0.5) / FRAME_COUNT as f32;
            render_pose(pose_at(motion, phase, amplitude))
        })
        .collect()
}

/// The rest pose used when the selected row is Off or no movement is selected.
pub(crate) fn neutral() -> Pixels {
    render_pose(Pose::default())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn composited(pixels: &Pixels) -> Vec<(u32, u32, [u8; 4])> {
        let (width, _, rgba) = pixels.to_rgba().unwrap();
        let mut out = Vec::new();
        for (i, chunk) in rgba.as_chunks::<4>().0.iter().enumerate() {
            if chunk[3] > 0 {
                out.push(((i as u32) % width, (i as u32) / width, *chunk));
            }
        }
        out
    }

    #[test]
    fn every_motion_has_loop_frames() {
        for motion in Motion::ALL {
            let frames = frames(motion, 0.85);
            assert_eq!(frames.len(), FRAME_COUNT);
            for frame in &frames {
                assert_eq!(frame.size(), (SIDE, SIDE));
            }
        }
    }

    #[test]
    fn every_motion_differs_from_the_neutral_pose() {
        let rest = neutral();
        let (w, h, rest_rgba) = rest.to_rgba().unwrap();
        assert_eq!((w, h), (SIDE, SIDE));
        for motion in Motion::ALL {
            let frames = frames(motion, 1.0);
            let center = &frames[FRAME_COUNT / 2];
            let (_, _, rgba) = center.to_rgba().unwrap();
            let changed = rest_rgba
                .as_chunks::<4>()
                .0
                .iter()
                .zip(rgba.as_chunks::<4>().0.iter())
                .filter(|(a, b)| a != b)
                .count();
            assert!(changed > 100, "{motion:?} only changed {changed} pixels");
        }
    }

    #[test]
    fn amplitude_zero_matches_the_neutral_pose() {
        let rest = neutral();
        let (_, _, rest_rgba) = rest.to_rgba().unwrap();
        for motion in Motion::ALL {
            let frames = frames(motion, 0.0);
            for frame in &frames {
                let (_, _, rgba) = frame.to_rgba().unwrap();
                assert_eq!(rgba, rest_rgba, "{motion:?} at zero amplitude");
            }
        }
    }

    #[test]
    fn motion_loops_have_idle_pace() {
        for motion in Motion::ALL {
            let seconds = motion.loop_seconds();
            assert!(
                (1.5..=5.0).contains(&seconds),
                "{motion:?} loops in {seconds} s"
            );
        }
        assert!(Motion::Blink.loop_seconds() >= 3.0);
        assert!(Motion::Gaze.loop_seconds() >= 3.5);
    }

    #[test]
    fn blink_holds_open_and_closes_for_a_few_frames() {
        let rest = neutral();
        let (_, _, rest_rgba) = rest.to_rgba().unwrap();
        let frames = frames(Motion::Blink, 1.0);
        let moved = frames
            .iter()
            .filter(|frame| {
                let (_, _, rgba) = frame.to_rgba().unwrap();
                rgba != rest_rgba
            })
            .count();
        assert!(
            (1..=6).contains(&moved),
            "blink moved on {moved} of {FRAME_COUNT} frames"
        );
    }

    #[test]
    fn transparent_background_keeps_the_bust_inside_the_frame() {
        let visible = composited(&neutral());
        assert!(visible.len() > 20_000);
        assert!(visible.iter().any(|(x, _, _)| *x < 40));
        assert!(visible.iter().any(|(_, y, _)| *y > SIDE - 40));
        assert!(visible.iter().all(|(x, y, _)| *x < SIDE && *y < SIDE));
    }
}
