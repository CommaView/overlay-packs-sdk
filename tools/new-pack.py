#!/usr/bin/env python3
"""Start an overlay pack from the SDK examples without running their code."""

import argparse
import json
import re
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def create(pack_id: str, starter: str, author: str) -> None:
  example = EXAMPLES / ("datetime" if starter == "clock" else "pack-test")
  manifest = json.loads((example / "manifest.json").read_text(encoding="utf-8"))
  overlay = json.loads((example / "overlay.json").read_text(encoding="utf-8"))
  manifest.update(id=pack_id, name=pack_id.replace("-", " ").title(), author=author, version="0.1.0")
  overlay["id"] = pack_id
  if starter == "runtime":
    for layer in overlay["layers"]:
      if "text" in layer:
        layer["text"] = layer["text"].replace("pack-test ·", f"{pack_id} ·")
  files = {
    "manifest.json": json.dumps(manifest, indent=2) + "\n",
    "overlay.json": json.dumps(overlay, indent=2) + "\n",
  }
  if starter == "runtime":
    files["export.py"] = (example / "export.py").read_text(encoding="utf-8")

  folder = Path(pack_id)
  folder.mkdir()
  for name, text in files.items():
    with (folder / name).open("x", encoding="utf-8") as output:
      output.write(text)
  print(f"Created {folder}. Edit the name and description in manifest.json and the drawing in overlay.json.")
  if starter == "runtime":
    print("This diagnostic example is for testing only. Read export.py before running the checker.")
  else:
    print("This clock uses app data. Nothing runs on the comma.")
  print(f"python3 tools/check-pack.py {folder}")


def main() -> None:
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("id", nargs="?", help="new folder and pack ID")
  parser.add_argument("--starter", choices=("clock", "runtime"), help="app timestamp or Python test pack")
  parser.add_argument("--author", help="name to display in the manifest")
  args = parser.parse_args()
  try:
    pack_id = args.id if args.id is not None else input("Pack ID (for example my-pack): ").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", pack_id):
      parser.error("Use 1-32 lowercase letters, digits or hyphens. Start with a letter or digit.")
    if (EXAMPLES / pack_id).exists():
      parser.error("An SDK example already uses that ID. Choose a different one.")
    starter = args.starter
    if starter is None:
      print("Choose clock for app data or runtime for custom data from Python on the comma.")
      starter = input("Starter [clock]: ").strip() or "clock"
      if starter not in ("clock", "runtime"):
        parser.error("Choose clock or runtime.")
    author = (args.author if args.author is not None else input("Author name: ")).strip()
    if not author or author.casefold() == "commaview":
      parser.error("Enter your own author name. CommaView is reserved for official packs.")
    create(pack_id, starter, author)
  except (EOFError, KeyboardInterrupt):
    parser.error("Cancelled.")
  except FileExistsError:
    parser.error(f"{pack_id} already exists. Choose a different ID.")
  except (OSError, ValueError) as error:
    parser.error(str(error))


if __name__ == "__main__":
  main()
