// Kiku Studio backdrop, computed from normalized distance to moving lights and folds.
@fragment
fn fs_main(in: RuneShaderIn) -> @location(0) vec4<f32> {
    let duration = u_rune.time * rune_param(2);
    let p = in.uv - vec2<f32>(0.5);
    let day = rune_param(1);
    let base = mix(vec3<f32>(0.035,0.038,0.053), vec3<f32>(0.986,0.978,0.963), day);
    let tint = mix(vec3<f32>(0.63,0.19,0.12), vec3<f32>(1.0,0.65,0.49), day);
    let axis = vec2<f32>(cos(duration),sin(duration));
    let offset = p - axis*0.34;
    let mode = rune_param(0);
    var value = 0.0;
    if mode < 0.5 {
        let arc = length(p + vec2<f32>(0.31,0.82)) - 0.72 - 0.13*axis.y;
        value = exp(-12.0*abs(arc)) * (0.6 - p.x) + 0.22*exp(-5.0*dot(offset,offset));
    } else if mode < 1.5 {
        let fold = p.x + 0.35*p.y - 0.14*cos(4.0*p.y-duration);
        value = 0.18 + 0.7*pow(0.5+0.5*cos(16.0*fold),4.0) * (0.58 - p.y);
    } else {
        let crystal = abs(offset.x) + abs(offset.y*0.68);
        value = 0.5*exp(-5.0*crystal) + 0.38*exp(-21.0*abs(crystal-0.31));
    }
    return vec4<f32>(mix(base,tint,clamp(value*0.44,0.0,0.55)),1.0);
}
