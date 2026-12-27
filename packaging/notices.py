"""Collect license texts from the isolated build environment, never user files."""

import sys
from importlib.metadata import distribution, distributions
from pathlib import Path


def collect(output: Path) -> None:
    texts = []
    base = Path(sys.base_prefix) / "lib" / ("python%d.%d" % sys.version_info[:2])
    license_py = base / "LICENSE.txt"
    if not license_py.exists():
        license_py = Path(sys.base_prefix) / "LICENSE.txt"
    texts.append("Python " + sys.version.split()[0] + "\n" + license_py.read_text())
    for path in sorted(Path(sys.base_prefix).glob("lib/tk*/demos/license.terms")):
        texts.append("Tcl/Tk\n" + path.read_text())
    for dist in sorted(distributions(), key=lambda d: d.name.lower()):
        if dist.name.lower() in ("pip", "wheel"):
            continue
        files = [
            f
            for f in dist.files or []
            if any(word in f.name.lower() for word in ("licen", "notice", "copying"))
            and f.suffix.lower() in ("", ".txt", ".md", ".rst")
            and ".." not in f.parts
        ]
        if not files and dist.name.lower() == "pyobjc-core":
            files = [
                f
                for f in distribution("pyobjc-framework-cocoa").files or []
                if f.name == "LICENSE.txt"
            ]
        if not files:
            raise ValueError("Missing license for " + dist.name)
        texts.append("\n==== " + dist.name + " " + dist.version + " ====\n")
        for f in files:
            texts.append(f.read_text(encoding="utf-8"))
    output.write_text("\n".join(texts), encoding="utf-8")
