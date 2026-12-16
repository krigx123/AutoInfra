"""
AutoInfra: technical reference generator.

Builds the three compiled references that the RAG knowledge base indexes:

- rexnord_za2115_bearing_manual.pdf   Rexnord ZA-2115 Spherical Roller Bearing Technical Reference
- nsk_bearing_maintenance_guide.pdf   NSK Bearing Inspection and Maintenance Reference
- iso_10816_3_vibration_severity.pdf  Industrial Vibration and ISO Reference

The file names are kept from earlier revisions so existing paths keep working. The documents are
project-compiled references, not manufacturer or ISO publications; each says so on every page.
Content lives in manualgen/content_*.py, layout in manualgen/render.py.

Usage:  python data/manuals/generate_manuals.py [--out data/manuals]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from manualgen import content_iso, content_nsk, content_rexnord, render  # noqa: E402

BUILDERS = (content_rexnord.build, content_nsk.build, content_iso.build)


def documents():
    return [b() for b in BUILDERS]


def generate(out_dir: Path = HERE) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for doc in documents():
        path = out_dir / doc.filename
        render.build_pdf(doc, str(path))
        paths.append(path)
        print(f"Generated: {path} ({doc.code})")
    return paths


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--out", default=str(HERE), help="output folder (default: data/manuals)")
    args = ap.parse_args(argv)
    generate(Path(args.out))


if __name__ == "__main__":
    main()
