"""Verify prototype JSON and JSONL artifacts against their JSON Schemas."""
import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path, nargs="+")
    parser.add_argument("--events", type=Path)
    args = parser.parse_args()
    schemas = Path(__file__).resolve().parents[1] / "schemas"

    def validator(name):
        schema = json.loads((schemas / f"{name}.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        return Draft202012Validator(schema)

    manifest, report = validator("manifest"), validator("report")
    for directory in args.package:
        manifest.validate(json.loads((directory / "manifest.json").read_text(encoding="utf-8")))
        report.validate(json.loads((directory / "report.json").read_text(encoding="utf-8")))
        print(directory, "valid")
    if args.events:
        event = validator("event")
        for line in args.events.read_text(encoding="utf-8").splitlines():
            event.validate(json.loads(line))
        print(args.events, "valid")


if __name__ == "__main__":
    main()
