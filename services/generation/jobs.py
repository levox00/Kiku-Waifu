"""Local generation controls and immutable, hash-verified stage checkpoints."""
import json
import os
import re
import shutil
from contextlib import contextmanager, ExitStack
from hashlib import file_digest, sha256
from pathlib import Path
from uuid import uuid4

from packages.runtime.project import STAGES, json_bytes


class JobCancelled(ValueError):
    pass


def atomic_json(path, data):
    tmp = path.with_name(f".{path.name}-{uuid4().hex}")
    try:
        tmp.write_bytes(json_bytes(data))
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    return json.loads(path.read_bytes())


@contextmanager
def locked(path, *, wait):
    # Kernel locks expire on process exit, including forced termination.
    with path.open("a+b") as f, ExitStack() as cleanup:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ValueError(f"job is busy: {path.parent}") from exc
            cleanup.callback(msvcrt.locking, f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError as exc:
                raise ValueError(f"job is busy: {path.parent}") from exc
        yield


def fingerprint():
    root = Path(__file__).resolve().parents[2]
    paths = sorted(p for directory in ("services/generation", "packages/runtime", "packages/schemas")
                   for p in (root/directory).iterdir() if p.suffix in (".py", ".json"))
    return sha256(json_bytes([[p.relative_to(root).as_posix(), sha256(p.read_bytes()).hexdigest()] for p in paths])).hexdigest()


def request_cancel(run):
    run = Path(run).resolve(strict=True)
    with locked(run/"control.lock", wait=True):
        state = read(run/"result.json")
        if state["status"] in ("ready", "running"):
            (run/"cancel").touch()
            return "requested"
        return state["status"]


def check_cancel(run):
    if (run/"cancel").exists():
        raise JobCancelled("generation cancelled")


def status(run):
    run = Path(run).resolve(strict=True)
    state = read(run/"result.json")
    if state["status"] == "running":
        try:
            with locked(run/"execution.lock", wait=False):
                state = read(run/"result.json")
                if state["status"] == "running":
                    state["status"] = "interrupted"
        except ValueError:
            pass
    return state | {"cancelRequested":(run/"cancel").exists()}


def commit_stage(run, project, record):
    # Unique partial directories are invisible to the checkpoint index until all files exist.
    key = uuid4().hex
    store = run/"checkpoints"/key
    store.mkdir(parents=True)
    for name in record["outputs"]:
        dst = store/name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project/name, dst)
    atomic_json(store/"stage.json", record)
    return {"store":key, "sha256":sha256(json_bytes(record)).hexdigest()}


def restore_prefix(run, project, entries):
    stages = []
    for expected, entry in zip(STAGES, entries):
        key = entry["store"]
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("invalid checkpoint key")
        store = (run/"checkpoints"/key).resolve()
        if not store.is_relative_to(run):
            raise ValueError("checkpoint outside the job")
        try:
            record = read(store/"stage.json")
            parents = {stages[-1]["id"]: sha256(json_bytes(stages[-1])).hexdigest()} if stages else {}
            if (sha256(json_bytes(record)).hexdigest() != entry["sha256"]
                    or record["id"] != expected or record["dependsOn"] != parents):
                break
            verified = []
            for name, digest in record["outputs"].items():
                source = (store/name).resolve()
                target = (project/name).resolve()
                if not source.is_relative_to(store) or not target.is_relative_to(project) or target.exists():
                    raise ValueError("unsafe or duplicate checkpoint artifact")
                with source.open("rb") as f:
                    if file_digest(f,"sha256").hexdigest() != digest:
                        break
                verified.append((source,target))
            else:
                for source,target in verified:
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(source,target)
                stages.append(record)
                continue
            break
        except (FileNotFoundError, json.JSONDecodeError):
            break
    return stages
