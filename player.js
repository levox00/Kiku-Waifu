"use strict";

const canvas = document.querySelector("canvas");
const context = canvas.getContext("2d");
const motions = document.querySelector("#motions");
const timeline = document.querySelector("#timeline");
const strength = document.querySelector("#strength");
const damping = document.querySelector("#damping");
const play = document.querySelector("#play");
const time = document.querySelector("#time");
const amount = document.querySelector("#amount");
const error = document.querySelector("#error");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const atlases = new Map();
let active;
let position = 0;
let playing = !reduced.matches;
let inView = true;
let previousTime = null;
let pendingFrame = null;
let materialLevel = 1;

function atlasFor(clip) {
  const variant = clip.variants?.[materialLevel];
  const key = variant ? variant.atlas : clip.id;
  if (!atlases.has(key)) {
    const image = new Image();
    atlases.set(key, image);
    image.onload = () => {
      if (active === clip) refresh();
    };
    image.onerror = () => {
      if (active === clip) refresh();
    };
    image.src = variant ? variant.atlas : clip.atlas;
  }
  return atlases.get(key);
}

function driveAt(clip, ms) {
  for (let i = 1; i < clip.keys.length; i++) {
    const [end, value] = clip.keys[i];
    if (ms <= end) {
      const [start, from] = clip.keys[i - 1];
      return from + (value - from) * (ms - start) / (end - start);
    }
  }
  return clip.keys.at(-1)[1];
}

function draw() {
  const image = atlasFor(active);
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (image.naturalWidth) {
    let index;
    if (active.variants) {
      const frames = active.variants[materialLevel].frames;
      index = frames[Math.min(frames.length - 1, Math.round(position * active.fps / 1000))];
    } else {
      const value = driveAt(active, position) * strength.valueAsNumber / 100;
      index = Math.round((value - active.minimum) / (1 - active.minimum) * (active.count - 1));
    }
    const size = active.size;
    context.drawImage(image, index % active.columns * size, Math.floor(index / active.columns) * size,
      size, size, 0, 0, canvas.width, canvas.height);
  }
  timeline.value = Math.round(position);
  const display = (position / 1000).toLocaleString("de-DE", {minimumFractionDigits: 1, maximumFractionDigits: 1}) + " s";
  time.value = display;
  timeline.setAttribute("aria-valuetext", display);
  amount.value = strength.value + " %";
}

function tick(now) {
  pendingFrame = null;
  if (previousTime !== null) position = (position + now - previousTime) % active.duration;
  previousTime = now;
  draw();
  pendingFrame = requestAnimationFrame(tick);
}

function refresh() {
  cancelAnimationFrame(pendingFrame);
  pendingFrame = null;
  previousTime = null;
  const image = atlasFor(active);
  const failed = image.complete && !image.naturalWidth;
  error.hidden = !failed;
  error.textContent = failed ? "Die Bilddatei für diese Bewegung konnte nicht geladen werden." : "";
  if (failed) playing = false;
  play.disabled = failed;
  play.textContent = playing ? "Pause" : "Abspielen";
  draw();
  if (playing && !document.hidden && inView && image.naturalWidth) pendingFrame = requestAnimationFrame(tick);
}

function select(clip) {
  active = clip;
  position = 0;
  timeline.max = clip.duration;
  strength.closest(".strength").hidden = Boolean(clip.variants);
  document.querySelector("#material").hidden = !clip.variants;
  if (clip.variants) {
    damping.replaceChildren(...clip.variants.map((variant, index) => new Option(variant.label, index)));
    damping.value = String(materialLevel);
    const stopSeconds = (clip.stopMs / 1000).toLocaleString("de-DE");
    document.querySelector("#stop-time").textContent = "Die Figur stoppt bei " + stopSeconds + " s.";
  }
  for (const button of motions.children) button.setAttribute("aria-pressed", String(button.value === clip.id));
  refresh();
}

for (const clip of apexPreviewClips) {
  const button = document.createElement("button");
  button.type = "button";
  button.value = clip.id;
  button.textContent = clip.label;
  button.onclick = () => select(clip);
  motions.append(button);
}
play.onclick = () => { playing = !playing; refresh(); };
timeline.oninput = () => { playing = false; position = timeline.valueAsNumber; refresh(); };
strength.oninput = draw;
damping.onchange = () => { materialLevel = Number(damping.value); refresh(); };
document.querySelector("#reset").onclick = () => { playing = false; position = 0; refresh(); };
reduced.addEventListener("change", () => { if (reduced.matches) playing = false; refresh(); });
document.addEventListener("visibilitychange", refresh);
new IntersectionObserver(([entry]) => { inView = entry.isIntersecting; refresh(); }).observe(canvas);
select(apexPreviewClips[0]);
