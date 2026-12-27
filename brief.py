"""Print only the requested phase-two acceptance row and optional original section."""

import argparse
from pathlib import Path

DOCUMENT = Path(__file__).resolve().parents[1] / "docs/PHASE2.md"


def brief(text: str, step: str, section: str | None = None) -> str:
    lines = text.splitlines()
    rows = [line for line in lines if line.startswith(f"| {step} |")]
    if len(rows) != 1:
        raise ValueError(f"{step} 验收行缺失或重复")
    if section:
        headings = [
            i
            for i, line in enumerate(lines)
            if line.startswith("#") and line.lstrip("# ") == section
        ]
        if len(headings) != 1:
            raise ValueError(f"{section} 标题缺失或重复")
        start = headings[0]
        end = next(
            (i for i in range(start + 1, len(lines)) if lines[i].startswith("#")),
            len(lines),
        )
        rows.extend(lines[start:end])
    return "\n".join(rows).strip()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step")
    parser.add_argument("section", nargs="?")
    args = parser.parse_args()
    print(brief(DOCUMENT.read_text(encoding="utf-8"), args.step, args.section))
