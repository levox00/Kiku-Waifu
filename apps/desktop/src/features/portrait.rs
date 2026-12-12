//! Original layered character illustration for the feature selector.
//! Coordinates are on a 256-square artboard. Each path belongs to a moving part.
use super::Feature;
use eframe::egui;
use tiny_skia::{
    Color, FillRule, GradientStop, LineCap, LineJoin, LinearGradient, Mask, Paint, Path,
    PathBuilder, Pixmap, Point, SpreadMode, Stroke, Transform,
};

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
}

impl Pose {
    fn new(feature: Feature, value: f32) -> Self {
        let mut pose = Self::default();
        match feature {
            Feature::Turn => pose.yaw = value,
            Feature::Nod => pose.pitch = value,
            Feature::Tilt => pose.roll = value,
            Feature::Blink => pose.blink = 1.0 - value,
            Feature::Speak => pose.mouth = value,
            Feature::Breath => pose.breath = value,
            Feature::Sway => pose.sway = value,
        }
        pose
    }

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
        if matches!(part, Part::Body) {
            let shoulder = ((x - 128.0).abs() / 60.0).min(1.0);
            return (
                x + (x - 128.0) * self.breath * 0.045,
                y - self.breath * (2.0 + 4.0 * shoulder),
            );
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
            Part::Body | Part::Neck => unreachable!(),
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
            Body,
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
        let upper = -11.0 + 19.0 * closure;
        let outer = -12.0 + 19.0 * closure;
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
            self.ellipse(eye, (0.2, -1.), 7.5, 9.0, 31, Some(&mask));
            self.ellipse(eye, (0., 0.3), 5.6, 6.6, 103, Some(&mask));
            self.ellipse(eye, (0., -1.5), 3.4, 5.1, 24, Some(&mask));
            self.ellipse(eye, (-side * 2.4, -4.4), 2.15, 2.1, 255, Some(&mask));
            self.ellipse(eye, (side * 2.4, 2.6), 1.0, 0.95, 231, Some(&mask));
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

    fn render(side: u32, pose: Pose) -> egui::ColorImage {
        let pixels = Self::rasterize(side, pose, Color::BLACK);
        egui::ColorImage::from_rgba_unmultiplied(
            [side as usize, side as usize],
            pixels.data(),
        )
    }
}

pub(crate) fn export_neutral(path: &std::path::Path) -> anyhow::Result<()> {
    use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder};
    use std::io::Write;
    const SIDE: u32 = 1536;
    let drawing = Drawing::rasterize(SIDE, Pose::default(), Color::TRANSPARENT);
    let mut rgba = Vec::with_capacity(drawing.data().len());
    for pixel in drawing.pixels() {
        let color = pixel.demultiply();
        rgba.extend_from_slice(&[color.red(), color.green(), color.blue(), color.alpha()]);
    }
    let parent = path.parent().filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| std::path::Path::new("."));
    let mut file = tempfile::NamedTempFile::new_in(parent)?;
    {
        let mut writer = std::io::BufWriter::new(file.as_file_mut());
        PngEncoder::new(&mut writer).write_image(&rgba, SIDE, SIDE, ExtendedColorType::Rgba8)?;
        writer.flush()?;
    }
    file.persist_noclobber(path)?;
    Ok(())
}

#[derive(Default)]
pub(super) struct Portrait {
    frame: Option<(Feature, u32, u32, Option<[u32;2]>)>,
    texture: Option<egui::TextureHandle>,
}

impl Portrait {
    pub(super) fn show(&mut self, ui: &egui::Ui, rect: egui::Rect, feature: Feature, value: f32, aim: Option<[f32;2]>) {
        let length = rect.width().min(rect.height());
        let side = (length * ui.ctx().pixels_per_point())
            .round()
            .clamp(96., 640.) as u32;
        let mut pose = Pose::new(feature, value);
        if let Some([yaw,pitch]) = aim {
            pose.yaw = yaw;
            pose.pitch = pitch;
        }
        let driven = if aim.is_some() && feature != Feature::Tilt { 0. } else { value };
        let key = (feature, side, driven.to_bits(), aim.map(|axes| axes.map(f32::to_bits)));
        if self.frame != Some(key) {
            let image = Drawing::render(side, pose);
            let options = egui::TextureOptions::LINEAR;
            if let Some(texture) = &mut self.texture {
                texture.set(image, options);
            } else {
                self.texture = Some(ui.ctx().load_texture(
                    "vtuber-feature-portrait",
                    image,
                    options,
                ));
            }
            self.frame = Some(key);
        }
        let destination = egui::Rect::from_center_size(rect.center(), egui::Vec2::splat(length));
        ui.painter().image(
            self.texture.as_ref().unwrap().id(),
            destination,
            egui::Rect::from_min_max(egui::pos2(0., 0.), egui::pos2(1., 1.)),
            egui::Color32::WHITE,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn surface(pose: Pose) -> Drawing {
        Drawing {
            pixels: Pixmap::new(256, 256).unwrap(),
            pose,
            transform: Transform::identity(),
        }
    }

    fn row_extent(image: &Pixmap, y: u32) -> (i32, i32) {
        let visible = |&x: &u32| image.pixel(x, y).unwrap().alpha() >= 128;
        let left = (0..image.width()).find(visible).unwrap();
        let right = (0..image.width()).rfind(visible).unwrap();
        (left as i32, right as i32)
    }

    #[test]
    fn rendered_profile_uses_nose_and_lips_at_the_exposed_edge_on_both_turns() {
        for side in [-1, 1] {
            for step in [0.25, 0.5, 1.] {
                let mut d = surface(Pose::new(Feature::Turn, step * side as f32));
                let cheek = d.cheek_outline();
                d.draw(&cheek, Some(SKIN), Some((INK, 1.7)), None);
                let base = d.pixels.clone();
                d.skin(&cheek);
                let projection = |y| {
                    let (l, r) = row_extent(&d.pixels, y);
                    let (bl, br) = row_extent(&base, y);
                    if side > 0 {
                        r - br
                    } else {
                        bl - l
                    }
                };
                let nasal_rows = (114..135).filter(|&y| projection(y) >= 2).count();
                let lip_rows = (142..154).filter(|&y| projection(y) >= 2).count();
                if step == 1. {
                    assert!(
                        nasal_rows > 6 && lip_rows > 3,
                        "turn {side}: {nasal_rows} nasal, {lip_rows} labial rows"
                    );
                } else {
                    assert_eq!((nasal_rows, lip_rows), (0, 0));
                }
            }
        }
    }

    #[test]
    fn turning_changes_cranial_and_jaw_widths_at_different_rates() {
        let widths = |yaw| {
            let mut d = surface(Pose::new(Feature::Turn, yaw));
            let contour = d.cheek_outline();
            d.draw(&contour, Some(SKIN), None, None);
            let width = |y| {
                let (l, r) = row_extent(&d.pixels, y);
                (r - l + 1) as f32
            };
            (width(89), width(151), row_extent(&d.pixels, 167))
        };
        let (forehead, jaw, chin) = widths(0.);
        for side in [-1., 1.] {
            let (new_forehead, new_jaw, new_chin) = widths(side);
            assert!(new_forehead / forehead + 0.06 < new_jaw / jaw);
            let chin_shift = ((new_chin.0 + new_chin.1) - (chin.0 + chin.1)) as f32 * 0.5;
            assert!(side * chin_shift > 15.);
        }
    }

    #[test]
    fn nod_changes_the_width_of_the_drawn_lower_jaw() {
        let jaw_width = |pitch| {
            let mut d = surface(Pose::new(Feature::Nod, pitch));
            let cheek = d.cheek_outline();
            d.skin(&cheek);
            let top = cheek.bounds().top();
            let y = top + 0.82 * cheek.bounds().height();
            let (left, right) = row_extent(&d.pixels, y.round() as u32);
            right - left
        };
        assert!(jaw_width(-1.) + 3 < jaw_width(0.));
        assert!(jaw_width(0.) + 3 < jaw_width(1.));
    }

    #[test]
    fn neck_cap_and_near_ear_root_stay_inside_the_drawn_head() {
        for side in [-1., 1.] {
            for step in [0.25, 0.5, 0.75, 1.] {
                let pose = Pose::new(Feature::Turn, side * step);
                let mut d = surface(pose);
                let cheek = d.cheek_outline();
                d.skin(&cheek);
                for (part, x, y) in [
                    (Part::Neck, 112., 154.),
                    (Part::Neck, 144., 154.),
                    (Part::Ear(-side), 30., 1.),
                ] {
                    let (px, py) = pose.point(part, x, y);
                    let (left, right) = row_extent(&d.pixels, py.round() as u32);
                    assert!(
                        (left..=right).contains(&(px.round() as i32)),
                        "yaw {} anchor {x} {y} at {px}, row {left}..{right}",
                        side * step
                    );
                }
            }
        }
    }

    #[test]
    fn both_cut_ends_of_the_neck_are_covered_in_diagonal_poses() {
        for yaw in [-1., -0.5, 0., 0.5, 1.] {
            for pitch in [-1., 0., 1.] {
                for roll in [-1., 0., 1.] {
                    let pose = Pose {
                        yaw,
                        pitch,
                        roll,
                        ..Pose::default()
                    };
                    let mut head = surface(pose);
                    let cheek = head.cheek_outline();
                    head.skin(&cheek);
                    let mut clothing = surface(pose);
                    clothing.collar();
                    let upper_l = pose.point(Part::Neck, 114., 148.);
                    let upper_r = pose.point(Part::Neck, 142., 148.);
                    for t in 0..=20 {
                        let f = t as f32 / 20.;
                        let x = upper_l.0 + (upper_r.0 - upper_l.0) * f;
                        let y = upper_l.1 + (upper_r.1 - upper_l.1) * f;
                        assert!(
                            head.pixels
                                .pixel(x.round() as u32, y.round() as u32)
                                .unwrap()
                                .alpha()
                                > 200
                        );
                    }
                    let mut base = surface(pose);
                    base.line(Part::Neck, (103, 195), &NECK_CURVES[2..5], 255, 1.);
                    for (seam, coat) in base.pixels.pixels().iter().zip(clothing.pixels.pixels()) {
                        assert!(
                            seam.alpha() <= 100 || coat.alpha() > 128,
                            "uncovered collar seam at yaw {yaw} pitch {pitch} roll {roll}"
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn neck_insertion_follows_the_mandible_and_bends_above_a_fixed_collar() {
        for pose in [
            Pose::new(Feature::Turn, -1.),
            Pose::new(Feature::Nod, 1.),
            Pose::new(Feature::Tilt, -1.),
            Pose {
                yaw: 0.8,
                pitch: -0.6,
                roll: 0.7,
                breath: 0.5,
                ..Pose::default()
            },
        ] {
            for x in [114., 128., 142.] {
                assert_eq!(
                    pose.point(Part::Neck, x, 197.),
                    pose.point(Part::Body, x, 197.)
                );
                let top = pose.point(Part::Neck, x, 148.);
                let skull = pose.point(Part::Face, x, 148.);
                assert!((top.0 - skull.0).abs() + (top.1 - skull.1).abs() < 0.001);
            }
            let top = pose.point(Part::Neck, 142., 148.);
            let mid = pose.point(Part::Neck, 142., 172.5);
            let base = pose.point(Part::Neck, 142., 197.);
            let bend = (2. * mid.0 - top.0 - base.0).abs() + (2. * mid.1 - top.1 - base.1).abs();
            assert!(
                bend > 1.,
                "the flank should curve between the two attachments"
            );
        }
    }

    #[test]
    fn projected_jaw_shadow_stays_on_the_neck_and_changes_with_the_pose() {
        let visible_shadow = |pose| {
            let mut d = surface(pose);
            let neck = d.neck_outline();
            let mut mask = Mask::new(256, 256).unwrap();
            mask.fill_path(&neck, FillRule::Winding, true, d.transform);
            d.jaw_shadow(&mask);
            let mut head = surface(pose);
            let cheek = head.cheek_outline();
            head.skin(&cheek);
            let mut count = 0.;
            let mut centroid_x = 0.;
            let mut centroid_y = 0.;
            for (i, p) in d.pixels.pixels().iter().enumerate() {
                if p.alpha() > 128 {
                    assert!(mask.data()[i] > 64);
                    if head.pixels.pixels()[i].alpha() < 32 {
                        count += 1.;
                        centroid_x += (i % 256) as f32;
                        centroid_y += (i / 256) as f32;
                    }
                }
            }
            assert!(count > 20., "visible contact shadow");
            (centroid_x / count, centroid_y / count)
        };
        let left = visible_shadow(Pose {
            yaw: -1.,
            pitch: 0.7,
            roll: -0.5,
            ..Pose::default()
        });
        let right = visible_shadow(Pose {
            yaw: 1.,
            pitch: 0.7,
            roll: 0.5,
            ..Pose::default()
        });
        assert!(right.0 > left.0 + 12.);
        assert!(
            visible_shadow(Pose::new(Feature::Nod, -1.)).1
                > visible_shadow(Pose::new(Feature::Nod, 1.)).1 + 5.
        );
    }

    #[test]
    fn only_the_jaw_line_over_neck_skin_softens() {
        for pose in [
            Pose::default(),
            Pose::new(Feature::Turn, -1.),
            Pose::new(Feature::Nod, 1.),
            Pose {
                yaw: 0.8,
                pitch: 0.9,
                roll: -0.75,
                ..Pose::default()
            },
        ] {
            let mut d = surface(pose);
            d.neck();
            let cheek = d.cheek_outline();
            d.skin(&cheek);
            let before = d.pixels.clone();
            let mask = d.neck_mask();
            d.soften_inner_jaw();
            let mut softened = 0;
            for (i, (a, b)) in before.pixels().iter().zip(d.pixels.pixels()).enumerate() {
                if mask.data()[i] == 0 {
                    assert_eq!(a, b);
                }
                if b.red().saturating_sub(a.red()) > 16 {
                    assert!(b.alpha() >= a.alpha(), "softening must not remove skin coverage");
                    softened += 1;
                }
            }
            if pose.yaw == 0. && pose.pitch == 0. {
                assert_eq!(softened, 0);
            } else {
                assert!(
                    softened > 8,
                    "visible interior line at yaw {} pitch {}",
                    pose.yaw,
                    pose.pitch
                );
            }
        }
    }

    #[test]
    fn one_rest_pose_and_local_facial_changes() {
        let neutral = Drawing::render(256, Pose::default());
        for feature in super::super::ALL {
            let rest_value = if feature == Feature::Blink { 1.0 } else { 0.0 };
            assert_eq!(
                Drawing::render(256, Pose::new(feature, rest_value)).pixels,
                neutral.pixels
            );
        }
        for (feature, value, region) in [
            (Feature::Blink, 0., [80, 96, 179, 128]),
            (Feature::Speak, 1., [112, 139, 145, 164]),
        ] {
            let pose = Drawing::render(256, Pose::new(feature, value));
            let mut changed = 0;
            for (i, (a, b)) in pose.pixels.iter().zip(&neutral.pixels).enumerate() {
                if a != b {
                    let (x, y) = (i % 256, i / 256);
                    assert!(x >= region[0] && y >= region[1] && x < region[2] && y < region[3]);
                    changed += 1;
                }
            }
            assert!(changed > 50);
        }
    }

    #[test]
    fn pitch_shortens_the_skull_and_keeps_jaw_and_neck_in_contact() {
        let neutral_length = 175. - 21.;
        let mut previous_nose = f32::INFINITY;
        for step in -20..=20 {
            let pose = Pose::new(Feature::Nod, step as f32 / 20.);
            let crown = pose.point(Part::Fringe, 120., 21.).1;
            let chin = pose.point(Part::Face, 131., 175.).1;
            let nose = pose.point(Part::Nose, 128., 132.).1;
            let eye = pose.point(Part::Eye(1.), 0., 0.).1;
            let neck = pose.point(Part::Neck, 128., 154.).1;
            assert!((chin - crown) / neutral_length <= 1.03 && chin > neck + 8.);
            assert!(nose < previous_nose && (nose - 132.).abs() < 14.);
            if step >= 0 {
                assert!((crown - 21.).abs() < 2. && (eye - 111.).abs() < 8.);
            } else {
                assert!(crown >= 21. && crown < 48. && eye > 111.);
            }
            previous_nose = nose;
        }
        let head_height = |pitch| {
            let mut d = surface(Pose::new(Feature::Nod, pitch));
            let cheek = d.cheek_outline();
            d.skin(&cheek);
            d.bangs();
            let occupied =
                |&y: &u32| (0..256).any(|x| d.pixels.pixel(x, y).unwrap().alpha() >= 128);
            (0..256).rfind(occupied).unwrap() - (0..256).find(occupied).unwrap()
        };
        let neutral = head_height(0.);
        let down = head_height(-1.);
        let up = head_height(1.);
        assert!(down < up && up < neutral && neutral - down > (neutral - up) * 3 / 2);
    }

    #[test]
    fn nasal_surface_actually_covers_far_eye_pixels_in_both_directions() {
        for sign in [-1., 1.] {
            let mut last_width = 28.;
            for step in 0..=10 {
                let pose = Pose::new(Feature::Turn, sign * step as f32 / 10.);
                let eye = Part::Eye(sign);
                let width = (pose.point(eye, 14., 0.).0 - pose.point(eye, -13., 0.).0).abs();
                assert!(width <= last_width + 0.001);
                last_width = width;
            }
            let count_covered = |side| {
                let mut d = Drawing {
                    pixels: Pixmap::new(256, 256).unwrap(),
                    pose: Pose::new(Feature::Turn, sign),
                    transform: Transform::identity(),
                };
                d.eye(side);
                let pixels = d.pixels.clone();
                d.nose_side();
                pixels
                    .pixels()
                    .iter()
                    .zip(d.pixels.pixels())
                    .filter(|(a, b)| a.alpha() > 200 && a.red() < 150 && b.red() > 210)
                    .count()
            };
            assert!(count_covered(sign) > 3);
            assert_eq!(count_covered(-sign), 0);
        }
    }

    #[test]
    fn pose_landmarks_distinguish_turn_nod_tilt_breath_and_sway() {
        let yaw = Pose::new(Feature::Turn, 1.);
        let eye_width = |side| {
            (yaw.point(Part::Eye(side), 14., 0.).0 - yaw.point(Part::Eye(side), -13., 0.).0).abs()
        };
        assert!(eye_width(1.) < eye_width(-1.) * 0.85);
        let nod = Pose::new(Feature::Nod, 1.);
        let nose_y = nod.point(Part::Nose, 128., 132.).1;
        assert!((121.0..129.0).contains(&nose_y));
        assert_eq!(nod.point(Part::Nose, 128., 132.).0, 128.);
        let tilt = Pose::new(Feature::Tilt, 1.);
        assert!(tilt.point(Part::Eye(1.), 0., 0.).1 > tilt.point(Part::Eye(-1.), 0., 0.).1 + 8.);
        let breath = Pose::new(Feature::Breath, 1.);
        assert!(breath.point(Part::Body, 47., 216.).1 < 211.);
        let sway = Pose::new(Feature::Sway, 1.);
        assert_eq!(sway.point(Part::Tail, 172., 65.), (172., 65.));
        assert!(sway.point(Part::Tail, 218., 185.).0 > 238.);
        assert_eq!(sway.point(Part::Face, 128., 125.), (128., 125.));
    }
}
