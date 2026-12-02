#!/usr/bin/env python3
"""Build and flash an ESP-IDF v5.4 project cleanly on macOS."""
import argparse
import os
from pathlib import Path
import subprocess


def idf_env():
    env = dict(os.environ, IDF_COMPONENT_MANAGER="0", IDF_TARGET="esp32s3", PYTHONDONTWRITEBYTECODE="1")
    sdk = Path(env.get("IDF_PATH", Path.home() / "esp/esp-idf")).resolve()
    env["IDF_PATH"] = str(sdk)
    envs = Path(env.get("IDF_TOOLS_PATH", Path.home() / ".espressif")) / "python_env"
    python = sorted(envs.glob("idf5.4*_env/bin/python"))[-1]
    out = subprocess.check_output(
        [str(python), str(sdk / "tools/idf_tools.py"), "export", "--format", "key-value"],
        env=env,
        text=True,
    )
    for line in out.splitlines():
        key, sep, val = line.partition("=")
        if sep:
            env[key] = val.replace("$PATH", env["PATH"])
    return str(python), str(sdk / "tools/idf.py"), env


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project", help="Project directory")
    ap.add_argument("--port", default="", help="Serial port to flash (optional)")
    args = ap.parse_args()

    python, idf_py, env = idf_env()
    proj = str(Path(args.project).resolve())
    if not (Path(proj) / "build").exists():
        subprocess.run([python, idf_py, "-C", proj, "set-target", "esp32s3"], env=env, check=True)
    subprocess.run([python, idf_py, "-C", proj, "build"], env=env, check=True)
    if args.port:
        subprocess.run([python, idf_py, "-C", proj, "-p", args.port, "flash"], env=env, check=True)


if __name__ == "__main__":
    main()
