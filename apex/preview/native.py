"""Read-only local viewer for generated projects, backed by the native renderer."""

import tkinter as tk
from bisect import bisect_right
from hashlib import sha256
from io import BytesIO
import re
from time import monotonic
from tkinter import filedialog, ttk

from PIL import Image, ImageTk
from apex.brand import ICON, display_name

from packages.runtime.project import open_project
from packages.runtime.render import RigRenderer
from packages.runtime.replay import MotionTimeline, ReplayCursor
from packages.schemas import load_contract


VIEW_MODES = {"Modell": "model", "Im Modell markieren": "overlay", "Teil einzeln": "solo",
              "Sichtbarer Anteil": "visible", "Teil ausblenden": "hide"}


class ProjectView:
    def __init__(self, window, project, clip):
        self.window = window
        self.renderer = RigRenderer(project.rig, project.assets)
        params = project.rig["parameters"]
        self.specs = {param["id"]: param for param in params}
        timeline = MotionTimeline(clip, params, allow_physics=bool(project.rig.get("physicsGroups")))
        self.cursor = ReplayCursor(self.renderer, timeline, project.rig)
        self.duration = timeline.duration_ms
        self.saved = {}
        self.directory = project.directory
        if clip == project.clip and project.preview_trace and self.directory:
            for entry in project.preview_trace["frames"]:
                if set(entry.get("applied", {})) != self.specs.keys():
                    continue
                if not re.fullmatch(r"frames/[0-9]{6}\.png", entry["file"]):
                    raise ValueError("invalid native preview frame path")
                self.saved[entry["timeMs"]] = entry
        self.saved_times = sorted(self.saved)
        self.timer = None
        self.playing = False
        self.updating = False
        self.position = tk.DoubleVar(window)
        self.amount = tk.DoubleVar(window)
        window.title(f"{display_name()} · Projektvorschau")
        outer = ttk.Frame(window, padding=12)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text=f"Projektvorschau · {project.rig['id']}", wraplength=480).pack(anchor="w")
        self.picture = tk.Label(outer, background="#e4e9e5", borderwidth=0, highlightthickness=0, padx=0, pady=0)
        self.picture.pack(fill="both", expand=True, pady=8)
        self.status = ttk.Label(outer)
        self.status.pack(anchor="w")
        transport = ttk.Frame(outer)
        transport.pack(fill="x", pady=6)
        self.play = ttk.Button(transport, text="Abspielen", command=self.toggle)
        self.play.pack(side="left")
        self.seek = ttk.Scale(transport, from_=0, to=self.duration, variable=self.position, command=self.scrub)
        self.seek.pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(transport, text="Neutralpose", command=self.neutral).pack(side="right")
        controls = ttk.LabelFrame(outer, text="Modellparameter", padding=8)
        controls.pack(fill="x")
        self.selector = ttk.Combobox(controls, state="readonly", values=list(self.specs), width=25)
        self.selector.pack(side="left")
        self.slider = ttk.Scale(controls, variable=self.amount, command=self.adjust)
        self.slider.pack(side="left", fill="x", expand=True, padx=8)
        self.readout = ttk.Label(controls, width=8)
        self.readout.pack(side="right")
        self.selector.bind("<<ComboboxSelected>>", lambda _: self.sync_parameter())
        if self.specs:
            first = next(iter(timeline.bindings.values()), next(iter(self.specs)))
            self.selector.set(first)
        else:
            self.slider.state(["disabled"])
        parts = ttk.LabelFrame(outer, text="Modellteil auswählen oder ins Modell klicken", padding=8)
        parts.pack(fill="x", pady=(6, 0))
        elements = {e["layerId"]: e for e in (project.parts or {}).get("elements", [])}
        names = {o["objectId"]: o["name"] for o in (project.parts or {}).get("objects", [])}
        rows = []
        for layer in project.rig["layers"]:
            ident = layer["id"]
            element = elements.get(ident, {})
            name = names.get(element.get("objectId"), layer.get("regionId", ident))
            fragment = element.get("lineage", {}).get("fragment")
            if fragment and fragment != "whole":
                name = f"{name} / {fragment}"
            rows.append((f"{name}  ·  {ident}", ident))
        rows.sort(key=lambda row: row[0].casefold())
        self.layer_ids = [ident for _, ident in rows]
        self.layer = ttk.Combobox(parts, state="readonly", values=[name for name, _ in rows], width=30)
        self.layer.pack(side="left", fill="x", expand=True)
        self.mode = ttk.Combobox(parts, state="readonly", values=list(VIEW_MODES), width=20)
        self.mode.pack(side="left", padx=(8, 0))
        self.mode.current(0)
        if rows:
            self.layer.current(0)
        else:
            self.mode.state(["disabled"])
        self.layer.bind("<<ComboboxSelected>>", self.select_layer)
        self.mode.bind("<<ComboboxSelected>>", self.refresh_view)
        self.picture.bind("<Button-1>", self.pick)
        self.max_size = (max(200, min(740, window.winfo_screenwidth()-80)),
                         max(150, min(740, window.winfo_screenheight()-315)))
        self.show_clip(0)
        window.protocol("WM_DELETE_WINDOW", self.close)

    def sync_parameter(self):
        ident = self.selector.get()
        if ident:
            spec = self.specs[ident]
            self.updating = True
            try:
                self.slider.configure(from_=spec["minimum"], to=spec["maximum"])
                self.amount.set(self.pose[ident])
                self.readout.configure(text=f"{self.pose[ident]:.3f}")
            finally:
                self.updating = False

    def display(self, image, pose, text):
        self.pose = pose.copy()
        if image.width > self.max_size[0] or image.height > self.max_size[1]:
            image = image.copy()
            image.thumbnail(self.max_size, Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(image, master=self.window)
        self.picture.configure(image=self.photo)
        self.status.configure(text=text)
        self.sync_parameter()

    def render_pose(self, values, text):
        mode = VIEW_MODES[self.mode.get()]
        if mode == "model":
            rendered = self.renderer.frame(values)
        else:
            rendered = self.renderer.layer_view(values, self.layer_ids[self.layer.current()], mode)
        self.display(rendered.image, rendered.pose.parameters, text)

    def refresh_view(self, event=None):
        self.render_pose(self.pose, self.status.cget("text"))

    def select_layer(self, event=None):
        if VIEW_MODES[self.mode.get()] == "model":
            self.mode.set("Im Modell markieren")
        self.refresh_view()

    def pick(self, event):
        if VIEW_MODES[self.mode.get()] not in ("model", "overlay"):
            return
        width, height = self.photo.width(), self.photo.height()
        left = (self.picture.winfo_width()-width)//2
        top = (self.picture.winfo_height()-height)//2
        x = (event.x-left)*self.renderer.size[0]//width
        y = (event.y-top)*self.renderer.size[1]//height
        ident = self.renderer.pick_layer(self.pose, x, y)
        if ident is not None:
            self.layer.current(self.layer_ids.index(ident))
            self.select_layer()

    def show_clip(self, time):
        # During playback use the project's actual sample clock. A paused seek is exact.
        index = bisect_right(self.saved_times, time) - 1
        sample = self.saved_times[index] if self.playing and index >= 0 else time
        self.position.set(sample)
        entry = self.saved.get(sample)
        label = f"Clip  ·  {sample} / {self.duration} ms"
        if entry and VIEW_MODES[self.mode.get()] == "model":
            path = (self.directory / "preview" / entry["file"]).resolve(strict=True)
            if not path.is_relative_to(self.directory):
                raise ValueError("preview frame outside the project")
            data = path.read_bytes()
            if sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError("stored preview frame has changed")
            image = Image.open(BytesIO(data))
            self.display(image, entry["applied"], label)
        else:
            values = entry["applied"] if entry else self.cursor.parameters_at(sample)[1]
            self.render_pose(values, label)

    def stop(self):
        self.playing = False
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.play.configure(text="Abspielen")

    def scrub(self, value):
        self.stop()
        self.show_clip(round(float(value)))

    def adjust(self, value):
        if self.updating or not self.selector.get():
            return
        self.stop()
        values = self.pose | {self.selector.get(): float(value)}
        self.render_pose(values, "Manuelle Pose")

    def neutral(self):
        self.stop()
        self.position.set(0)
        self.render_pose({}, "Neutralpose")

    def tick(self):
        self.timer = None
        now = monotonic()
        time = min(self.duration, round((now-self.started)*1000))
        self.show_clip(time)
        if time >= self.duration:
            self.stop()
        else:
            wait_ms = max(1, round(1000/30 - (monotonic()-now)*1000))
            self.timer = self.window.after(wait_ms, self.tick)

    def toggle(self):
        if self.playing:
            self.stop()
            return
        start = round(self.position.get())
        self.started = monotonic() - (0 if start >= self.duration else start/1000)
        self.playing = True
        self.play.configure(text="Pause")
        self.tick()

    def close(self):
        self.stop()
        self.window.destroy()


def launch(path, clip_path=None):
    window = tk.Tk()
    window.withdraw()
    try:
        if ICON.is_file():
            window.iconphoto(True, tk.PhotoImage(master=window, file=str(ICON)))
        if not path:
            label = f"{display_name()}-Projekt"
            path = filedialog.askopenfilename(parent=window, title=f"{label} öffnen",
                                              filetypes=[(label, "*.apex")])
        if path:
            project = open_project(path)
            clip = load_contract(clip_path, expected_kind="MotionClip") if clip_path else project.clip
            ProjectView(window, project, clip)
            window.deiconify()
            window.mainloop()
    finally:
        if window.tk.call("info", "commands", "."):
            window.destroy()
