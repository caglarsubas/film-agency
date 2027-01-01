"""Stage an isolated, offline macOS validation worker and its user LaunchAgent definition."""
import argparse
from importlib.util import find_spec
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
from tempfile import mkdtemp

from araclar.agent_watch import cases
from araclar import agent_watch_events

LABEL = "com.pictal.studio.validation"
MODULES = {
    "araclar": ("agent_approach", "agent_checks", "agent_timing", "agent_watch", "agent_watch_cases",
                "agent_faces", "agent_novelty", "agent_watch_events", "agent_lip_rest"),
    "backend": ("agent_evidence", "collected", "collected_continuity", "inbox", "library",
                "repair_coverage", "take_overlap"),
}
PACKAGES = ("annotated_doc", "annotated_types", "anyio", "fastapi", "numpy", "pydantic", "pydantic_core",
            "starlette", "typing_extensions", "typing_inspection", "idna", "sniffio")


def stage(runtime):
    # No access to Documents or the repository is required at login. Only allowlisted modules.
    source = Path(__file__).resolve().parent.parent
    for folder, modules in MODULES.items():
        (runtime/folder).mkdir()
        (runtime/folder/"__init__.py").touch()
        for name in modules:
            target = Path(folder)/(name+".py")
            shutil.copyfile(source/target, runtime/target)
    shutil.copyfile(source/"araclar/agent_faces.swift", runtime/"araclar/agent_faces.swift")
    # FastAPI imports the OpenTelemetry API even for schema-only consumers.
    site = Path(find_spec("fastapi").origin).parent.parent
    for path in (site/"opentelemetry", *site.glob("opentelemetry_api-*.dist-info")):
        shutil.copytree(path, runtime/path.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in PACKAGES:
        spec = find_spec(name)
        if spec is None and name in ("sniffio", "idna"):
            continue
        path = Path(spec.origin)
        if spec.submodule_search_locations:
            shutil.copytree(path.parent, runtime/name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))
        else:
            shutil.copyfile(path, runtime/path.name)


def definition(root, runtime, interpreter, pin):
    return dict(Label=LABEL, RunAtLoad=True, KeepAlive=True, ThrottleInterval=60,
                ProcessType="Background", LowPriorityIO=True, Nice=10, Umask=0o077,
                WorkingDirectory=str(runtime),
                ProgramArguments=[str(interpreter), "-E", "-S", "-B", "-m", "araclar.agent_watch_events",
                                  "--root", str(root), "--pin", pin],
                EnvironmentVariables={"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
                                      "VECLIB_MAXIMUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    state = args.root/"validation-watch"
    if (sys.platform != "darwin" or state.resolve() != state or state.stat().st_mode & 0o077
            or not args.python.is_absolute() or not args.python.is_file()):
        raise SystemExit("Expected a local Mac archive and absolute Python path")
    pin = cases.digest(state/"policy.json")
    runtime = Path(mkdtemp(dir=state, prefix="worker-"))
    stage(runtime)
    config = definition(args.root, runtime, args.python, pin)
    check = agent_watch_events.command(args.root, pin)
    check[0] = str(args.python)
    subprocess.run(check, cwd=runtime, env=config["EnvironmentVariables"], check=True)
    dest = runtime/(LABEL+".plist")
    dest.write_bytes(plistlib.dumps(config))
    print(dest)


if __name__ == "__main__":
    main()
