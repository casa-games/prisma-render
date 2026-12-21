"""Command interface. stdout is a single JSON record."""

import argparse
import json
import platform
import shutil
import sys
from .store import ROOT


def doctor():
    return dict(
        system=platform.platform(),
        python=platform.python_version(),
        tools={
            t: shutil.which(t)
            for t in ["c++", "swiftc", "xcrun", "ffmpeg", "blender", "uv"]
        },
        root=str(ROOT),
        sceneVersion=1,
    )


def main():
    parser = argparse.ArgumentParser(prog="prisma")
    parser.add_argument("command", choices=["doctor"])
    parser.parse_args()
    print(json.dumps(dict(ok=True, **doctor())))


if __name__ == "__main__":
    main()
