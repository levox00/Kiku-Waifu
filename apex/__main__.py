"""Prepare artwork for Cubism, preview motion and render existing projects."""

import argparse
import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

from packages.runtime.project import open_project
from packages.runtime.replay import capture_replay
from packages.schemas import load_contract


def main():
    description = __doc__
    if len(sys.argv) == 1 or sys.argv[1] in ("--help", "-h"):
        from .brand import display_name
        description = f"{display_name()} - {description}"
    parser = argparse.ArgumentParser(prog="python -m apex", description=description)
    commands = parser.add_subparsers(dest="action", required=True)
    preview = commands.add_parser("preview", help="open the native feature selector, project viewer or mask review")
    source = preview.add_mutually_exclusive_group()
    source.add_argument("--mask-review", type=Path, help="local JSON listing the original and registered mask groups")
    source.add_argument("--project", nargs="?", const="", help="open a native project or choose an avatar.apex file")
    preview.add_argument("--clip", type=Path, help="optional native MotionClip for the project preview")
    preview.add_argument("--out", type=Path, help="new standalone HTML file for the mask review")
    preview.add_argument("--no-open", action="store_true", help="print the selector or mask review path without opening it")
    for action, help_text in (("generate","prepare artwork for Cubism, or explicitly generate a native comparison rig"),
                              ("job-create","prepare a durable local job and print its directory")):
        generate = commands.add_parser(action, help=help_text)
        generate.add_argument("--image", type=Path, required=True)
        generate.add_argument("--config", type=Path, help="optional JobConfig v1")
        generate.add_argument("--out", type=Path, required=True, help="new project directory")
        generate.add_argument("--workspace", type=Path, help="local job runs and cache, defaults to .apex-work beside output")
        if action == "generate":
            generate.add_argument("--local-int8",action="store_true",help="complete supported Cubism motion surfaces with installed FLUX INT8 weights")
            generate.add_argument("--lash-continuation",action="store_true",help="use the other visible eye to guide a concealed eyelash with local FLUX")
            generate.add_argument("--target", choices=("cubism","native"), help="defaults to Cubism for new unconfigured jobs")
    for action, help_text in (("job-run","start or resume a prepared job"), ("job-status","read local job state"),
                              ("job-cancel","request cancellation of a local job")):
        commands.add_parser(action,help=help_text).add_argument("--run",type=Path,required=True)
    render = commands.add_parser("render", help="reopen a native project and capture a motion clip")
    render.add_argument("--project", type=Path, required=True, help="avatar.apex or its project directory")
    render.add_argument("--clip", type=Path, help="optional MotionClip v1 with native parameter IDs")
    render.add_argument("--out", type=Path, required=True, help="new frame and trace directory")
    render.add_argument("--fps", type=int, default=25)
    artwork = commands.add_parser("cubism-artwork", help="prepare layered artwork from one PNG for authoring in Cubism")
    artwork.add_argument("--image", type=Path, required=True)
    artwork.add_argument("--out", type=Path, required=True, help="new artwork directory")
    artwork.add_argument("--config", type=Path)
    artwork.add_argument("--workspace", type=Path)
    artwork.add_argument("--local-int8",action="store_true",help="add local FLUX motion underlays to the import PSD")
    artwork.add_argument("--lash-continuation",action="store_true",help="include inferred concealed eyelashes with local FLUX")
    reveal = commands.add_parser("cubism-reveal", help="prepare local per-surface jobs for a moving source fragment")
    reveal.add_argument("--artwork",type=Path,required=True)
    motion = reveal.add_mutually_exclusive_group(required=True)
    motion.add_argument("--moving",help="moving source fragment ID from the artwork manifest")
    motion.add_argument("--blink",choices=("l","r","both"),help="prepare eyelid skin behind each selected eye")
    motion.add_argument("--lash",choices=("l","r","both"),help="prepare a supported concealed upper lash from the paired eyes")
    motion.add_argument("--mouth",action="store_true",help="prepare an inferred cavity behind a closed painted mouth")
    motion.add_argument("--jaw-lift",type=int,metavar="SOURCE_PIXELS",help="prepare neck material under the locally raised jaw edge")
    reveal.add_argument("--behind",nargs="+",help="limit the eligible registered receivers")
    reveal.add_argument("--complete-moving",action="store_true",help="complete the moving part where it emerges from behind upper layers")
    reveal.add_argument("--angle",type=int,default=8)
    reveal.add_argument("--profile",type=Path,required=True,help="local INT8 weight profile JSON")
    reveal.add_argument("--out",type=Path,required=True)
    assembly = commands.add_parser("cubism-assemble", help="assemble local part completions into editable and import PSDs")
    assembly.add_argument("--artwork",type=Path,required=True)
    assembly.add_argument("--patch",type=Path,nargs=2,action="append",required=True,metavar=("REQUEST","RESULT"))
    assembly.add_argument("--out",type=Path,required=True)
    blink_preview = commands.add_parser("cubism-blink-preview",help="inspect the eyelid travel and closure of assembled PSD layers")
    blink_preview.add_argument("--assembly",type=Path,required=True)
    blink_preview.add_argument("--side",choices=("l","r","both"),default="both")
    blink_preview.add_argument("--out",type=Path,required=True)
    mouth_preview = commands.add_parser("cubism-mouth-preview",help="inspect lip travel in the assembled PSD")
    mouth_preview.add_argument("--assembly",type=Path,required=True)
    mouth_preview.add_argument("--out",type=Path,required=True)
    jaw_preview = commands.add_parser("cubism-jaw-preview",help="export registered lower-face and neck form targets")
    jaw_preview.add_argument("--assembly",type=Path,required=True)
    jaw_preview.add_argument("--out",type=Path,required=True)
    assembly.add_argument("--profile",type=Path,help="shared weight profile for earlier jobs that used a staged profile")
    export = commands.add_parser("export", help="export neutral artwork and native parameter animation")
    export.add_argument("--project", type=Path, required=True)
    export.add_argument("--target", choices=("cubism-exchange",), required=True)
    export.add_argument("--out", type=Path, required=True, help="new export directory")
    export.add_argument("--clip", type=Path, help="optional native MotionClip v1")
    install = commands.add_parser("vts-install", help="install a Cubism runtime export in VTube Studio")
    install.add_argument("--model", type=Path, required=True, help="Cubism-exported .model3.json")
    install.add_argument("--models", type=Path, required=True, help="existing VTube Studio Live2DModels directory")
    install.add_argument("--apex-setup", type=Path, help="optional original .vtube.json for tracking and animation hotkeys")
    head = commands.add_parser("head-audit", help="screen a native project for flat head rotation substitutes")
    head.add_argument("--project", type=Path, required=True)
    head.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        config_path = getattr(args, "config", None)
        config = load_contract(config_path, expected_kind="JobConfig") if config_path else None
        artwork = args.action == "cubism-artwork"
        if args.action in ("cubism-reveal","cubism-assemble","cubism-blink-preview","cubism-mouth-preview","cubism-jaw-preview"):
            if find_spec("psd_tools") is None:
                worker = Path(__file__).resolve().parents[1]/"research/runtime/see-through/Scripts/python.exe"
                if not worker.is_file() or worker.resolve()==Path(sys.executable).resolve():
                    raise ValueError("working with layered PSDs requires psd-tools")
                parser.exit(subprocess.run([str(worker),"-B","-m","apex",*sys.argv[1:]]).returncode)
            if args.action == "cubism-blink-preview":
                from services.generation.eye_closure import export_blink
                print(export_blink(args.assembly,args.side,args.out))
                return
            if args.action == "cubism-mouth-preview":
                from services.generation.mouth_pose import export_mouth
                print(export_mouth(args.assembly,args.out))
                return
            if args.action == "cubism-jaw-preview":
                from services.generation.jaw_pose import export_jaw
                print(export_jaw(args.assembly,args.out))
                return
            if args.action == "cubism-assemble":
                from services.inpainting.assemble import assemble
                print(assemble(args.artwork,args.patch,args.out,shared_profile=args.profile))
                return
            from services.inpainting.registered_reveal import prepare_registered_reveal
            result = prepare_registered_reveal(args.artwork,args.moving,args.out,args.profile,
                                               receivers=args.behind,angle=args.angle,complete_moving=args.complete_moving,
                                               blink=args.blink,mouth=args.mouth,jaw_lift=args.jaw_lift,lash=args.lash)
            print(json.dumps(result))
            return
        if args.action == "generate":
            default_target = "cubism" if config is None or config["exportTargets"] == ["cubism_authoring"] else "native"
            artwork = (args.target or default_target) == "cubism"
            if args.lash_continuation and not artwork:
                raise ValueError("Concealed eyelash material requires the Cubism artwork target")
            if args.local_int8 and not artwork:
                raise ValueError("--local-int8 prepares material for the Cubism target")
        if artwork:
            if find_spec("psd_tools") is None:
                worker = Path(__file__).resolve().parents[1] / "research/runtime/see-through/Scripts/python.exe"
                if not worker.is_file() or worker.resolve() == Path(sys.executable).resolve():
                    raise ValueError("the artwork exporter requires psd-tools")
                command=[str(worker), "-B", "-m", "apex", "cubism-artwork",
                         "--image", str(args.image.absolute()), "--out", str(args.out.absolute())]
                for flag in ("config","workspace"):
                    if value:=getattr(args,flag):
                        command.extend(["--"+flag,str(value.absolute())])
                if args.local_int8:
                    command.append("--local-int8")
                if args.lash_continuation:
                    command.append("--lash-continuation")
                parser.exit(subprocess.run(command).returncode)
            from services.generation.cubism_artwork import generate_artwork
            print(generate_artwork(args.image.read_bytes(), args.out, job=config, workspace=args.workspace,
                                   local_int8=args.local_int8,lash_continuation=args.lash_continuation))
            return
        if args.action == "head-audit":
            from packages.runtime.head_audit import audit
            result = audit(open_project(args.project), args.out)
            print(json.dumps({"status": result["status"], "reasons": result["reasons"]}))
            raise SystemExit(2 if result["status"] == "REJECTED" else 3)
        if args.action == "preview":
            desktop=Path(__file__).resolve().parents[1]/"apps/desktop/target/release/apex-creator.exe"
            if args.project is not None:
                if args.out or args.no_open:
                    parser.error("--project opens the native viewer and cannot be combined with --out or --no-open")
                command=[str(desktop),str(Path(args.project).absolute()) if args.project else "--choose-project"]
                if args.clip:
                    command.extend(["--clip",str(args.clip.absolute())])
                subprocess.Popen(command)
                return
            if args.clip:
                parser.error("--clip requires --project")
            if not (args.mask_review or args.out):
                if not desktop.is_file():
                    raise ValueError("the desktop release build is missing")
                if not args.no_open:
                    subprocess.Popen([str(desktop)])
                print(desktop)
                return
            if not (args.mask_review and args.out):
                parser.error("--mask-review and --out are required together")
            import webbrowser
            from apex.preview.mask_review import build_review
            page = build_review(args.mask_review, args.out)
            print(page)
            if not args.no_open:
                webbrowser.open(page.as_uri())
        elif args.action in ("generate", "job-create"):
            from services.generation.creator import prepare_job, run_job
            run = prepare_job(args.image.read_bytes(), args.out, job=config, workspace=args.workspace)
            if args.action == "generate":
                print(f"job: {run}",file=sys.stderr,flush=True)
                print(run_job(run))
            else:
                print(run)
        elif args.action == "job-run":
            from services.generation.creator import run_job
            print(run_job(args.run))
        elif args.action == "job-status":
            from services.generation.jobs import status
            print(json.dumps(status(args.run),allow_nan=False))
        elif args.action == "job-cancel":
            from services.generation.jobs import request_cancel
            print(request_cancel(args.run))
        elif args.action == "vts-install":
            from packages.exporters.vtube_install import install_cubism
            print(json.dumps(install_cubism(args.model,args.models,apex_setup=args.apex_setup), indent=2))
        elif args.action == "export":
            if find_spec("psd_tools") is None:
                root = Path(__file__).resolve().parents[1]
                worker = root / "research/runtime/see-through/Scripts/python.exe"
                if not worker.is_file() or worker.resolve() == Path(sys.executable).resolve():
                    raise ValueError("the layered artwork exporter requires psd-tools 1.14.2")
                cmd = [str(worker), "-B", "-m", "apex", "export", "--target", args.target,
                       "--project", str(args.project.absolute()), "--out", str(args.out.absolute())]
                if args.clip:
                    cmd.extend(["--clip", str(args.clip.absolute())])
                parser.exit(subprocess.run(cmd, cwd=root).returncode)
            from packages.exporters.cubism_exchange import export_exchange
            clip = load_contract(args.clip, expected_kind="MotionClip") if args.clip else None
            print(export_exchange(args.project, args.out, clip=clip))
        else:
            project = open_project(args.project)
            clip = load_contract(args.clip, expected_kind="MotionClip") if args.clip else project.clip
            trace = capture_replay(project.rig, project.assets, clip, args.out, fps=args.fps)
            print(f"{len(trace['frames'])} native frames in {args.out}")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"apex: {exc}\n")


if __name__ == "__main__":
    main()
