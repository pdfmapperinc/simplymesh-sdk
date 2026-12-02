"""Validate progress archives or a standalone iteration using only the standard library."""

import argparse
import os
from pathlib import Path, PureWindowsPath
import re
import sys
import unicodedata
from urllib.parse import unquote, urlsplit


VERSION = re.compile(r"v([1-9][0-9]*)")
REPORT = re.compile(r"progress-v([1-9][0-9]*)\.md")
SECTIONS = {"comparisons", "benchmarks", "reports", "logs", "code-review"}
EXCLUDED_DIRS = {
    ".git", ".deps", ".venv", "__pycache__", "build", "build-cache", "cmakefiles",
    "cmake-build-debug", "cmake-build-release", "node_modules", "out", "vcpkg_installed",
    "review-packages", "test ai glb models",
}
EXCLUDED_SUFFIXES = {
    ".a", ".app", ".blend", ".dmg", ".dll", ".dylib", ".exe", ".fbx", ".glb", ".gltf",
    ".gz", ".lib", ".msi", ".o", ".obj", ".pdb", ".ply", ".pyc", ".rar", ".so", ".stl",
    ".tar", ".tgz", ".wasm", ".zip", ".7z",
}
EXCLUDED_FILES = {".ds_store", "cmakecache.txt", "build.ninja", "ninja.build", ".ninja_log", ".ninja_deps"}
BINARY_HEADERS = (
    b"\x7fELF", b"MZ", b"\x00asm", b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca",
    b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca", b"PK\x03\x04", b"glTF",
)
PARTS = ("# ЧАСТЬ I. ПОСТАВЛЕННАЯ ЗАДАЧА", "# ЧАСТЬ II. ФАКТИЧЕСКИЙ ПРОГРЕСС")
SPEC_IDS = (
    {f"M{i}" for i in range(15)} | {f"P{i:02}" for i in range(16)}
    | {f"F{i:02}" for i in range(1, 15)} | {f"AT{i:02}" for i in range(1, 30)}
)
FENCE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")
DESTINATION = r"<([^>]+)>|((?:[^\s()<>]+|\([^()\s]*\))+)"
INLINE_LINK = re.compile(r"\]\(\s*(?:" + DESTINATION + r")(?:[ \t]+[\"'].*?[\"'])?\s*\)")
REFERENCE_LINK = re.compile(r"^[ ]{0,3}\[[^\]]+\]:\s*(?:" + DESTINATION + r")")
INLINE_CODE = re.compile(r"(`+).*?\1")
EXTERNAL_CODE = re.compile(
    r"\.\./\.\./(?:sdk|cli|worker|blender_addon|blender_headless|tests|tools)/[\w./ -]+"
)


def markdown_lines(text):
    """Skip fenced examples and the verbatim task quoted by the report."""
    fence = ""
    for number, line in enumerate(text.splitlines(), 1):
        match = FENCE.match(line)
        if fence:
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence) and not match[2].strip():
                fence = ""
            continue
        if match:
            fence = match[1]
        else:
            yield number, line


def markdown_anchors(text):
    seen = {}
    for _, line in markdown_lines(text):
        match = re.match(r"^#{1,6}\s+(.+?)(?:\s+#+)?$", line)
        if not match:
            continue
        heading = match[1].lower()
        slug = "".join(
            char for char in heading
            if char in " -_" or unicodedata.category(char)[0] in "LMN"
        ).replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        yield f"{slug}-{count}" if count else slug


def check_link(raw, source, package, version, archive, optional):
    try:
        url = urlsplit(raw)
    except ValueError:
        return f"invalid link {raw}"
    if url.scheme.lower() in {"http", "https", "mailto"}:
        return None
    path = unquote(url.path)
    link = PureWindowsPath(path)
    if (url.scheme or url.netloc or path.startswith("/") or link.drive or "\\" in path
            or any(ord(char) < 32 for char in path)):
        return f"non-portable link {raw}"

    target = (source.parent / path).resolve() if path else source
    if not target.is_relative_to(package):
        previous = re.fullmatch(r"\.\./v([1-9][0-9]*)/progress-v\1\.md", path)
        if source.parent == package and previous and int(previous[1]) < version:
            if archive and not target.is_file():
                return f"missing previous report {raw}"
            return None
        if source.parent == package and optional and EXTERNAL_CODE.fullmatch(path) and ".." not in path.split("/")[2:]:
            if archive and not target.is_file():
                return f"missing repository code reference {raw}"
            return None
        return f"link leaves the iteration folder {raw}"
    if not target.exists():
        return f"missing link target {raw}"
    if url.fragment and target.suffix.lower() == ".md":
        anchor = unquote(url.fragment)
        if anchor not in set(markdown_anchors(target.read_text(encoding="utf-8"))):
            return f"missing Markdown heading {raw}"
    return None


def report_problems(text, version):
    lines = [line for _, line in markdown_lines(text)]
    title = f"# AI Asset Optimizer SDK — Progress Report v{version}"
    if not lines or lines[0].strip() != title:
        yield f"expected title {title}"
    parts = [line.strip() for line in lines if line.strip() in PARTS]
    if parts != list(PARTS):
        yield "both main parts must be present in order"
    chapters = [int(m[1]) for line in lines if (m := re.match(r"^## ([0-9]+)\.\s+\S", line))]
    if chapters != list(range(27)):
        yield "expected sections 0–26, once each and in order"
    start = next((i for i, line in enumerate(lines) if line.startswith("## 19. ")), len(lines))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    ids = [m[1] for line in lines[start:end] if (m := re.match(r"^\|\s*((?:AT|F|M|P)\d+)\s*\|", line))]
    if len(ids) != len(SPEC_IDS) or set(ids) != SPEC_IDS:
        yield "expected all 74 specification rows, once each"


def entry_problem(path, version):
    if path.is_symlink():
        return "symbolic link"
    name = path.name.lower()
    if name in EXCLUDED_DIRS or name in EXCLUDED_FILES or name.startswith("cmake-build-"):
        return "build, cache, or temporary entry"
    if (other := VERSION.fullmatch(path.name)) and other[1] != str(version):
        return "directory or file from another iteration"
    if (report := REPORT.fullmatch(path.name)) and report[1] != str(version):
        return "report from another iteration"
    if path.is_file():
        if path.suffix.lower() in EXCLUDED_SUFFIXES or re.search(r"\.so\.\d", name):
            return "binary, archive, or model artifact"
        with path.open("rb") as stream:
            if stream.read(4).startswith(BINARY_HEADERS):
                return "binary or archive signature"
    return None


def check_iteration(package, archive):
    version = int(VERSION.fullmatch(package.name)[1])
    if package.is_symlink():
        return [f"{package}: symbolic link"]
    package = package.resolve()
    name = f"progress-v{version}.md"
    report = package / name
    errors = []

    def add(path, message):
        errors.append(f"{package.name}/{path.relative_to(package).as_posix()}: {message}")

    for section in sorted(SECTIONS):
        folder = package / section
        if not folder.is_dir() or folder.is_symlink():
            add(folder, "required directory is missing or invalid")
    if not report.is_file() or report.is_symlink():
        add(report, "required report is missing or invalid")
    else:
        for problem in report_problems(report.read_text(encoding="utf-8"), version):
            add(report, problem)

    for directory, folders, files in os.walk(package, followlinks=False):
        folders.sort()
        for entry in [*folders, *sorted(files)]:
            path = Path(directory) / entry
            if problem := entry_problem(path, version):
                add(path, problem)
                if entry in folders:
                    folders.remove(entry)
                continue
            if not path.is_file() or path.suffix.lower() != ".md":
                continue
            # Verbatim historical source documents can retain their original links.
            if path.relative_to(package).parts[0] == "archive":
                continue
            for number, line in markdown_lines(path.read_text(encoding="utf-8")):
                optional = "<!-- optional-reference -->" in line
                line = INLINE_CODE.sub("", line)
                matches = list(INLINE_LINK.finditer(line))
                if reference := REFERENCE_LINK.match(line):
                    matches.append(reference)
                for match in matches:
                    raw = next(part for part in match.groups() if part is not None)
                    if problem := check_link(raw, path, package, version, archive, optional):
                        add(path, f"line {number}: {problem}")
    return errors


def check(path):
    if path.is_symlink() or not path.is_dir():
        return [], [f"{path}: expected a regular directory"]
    if VERSION.fullmatch(path.name):
        return [path], check_iteration(path, archive=False)
    errors = []
    if not (path / "README.md").is_file() or (path / "README.md").is_symlink():
        errors.append(f"{path}: required archive README.md is missing or invalid")
    iterations = []
    for item in sorted(path.iterdir(), key=lambda entry: entry.name):
        if item.name in {"README.md", ".DS_Store"}:
            continue
        if item.is_dir() and VERSION.fullmatch(item.name):
            iterations.append(item)
            errors.extend(check_iteration(item, archive=True))
        else:
            errors.append(f"{item}: unexpected shared entry in progress archive")
    if not iterations:
        errors.append(f"{path}: no versioned report folders")
    return iterations, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, default=Path(__file__).resolve().parents[1] / "progress",
                        help="progress archive or a standalone vN directory")
    args = parser.parse_args()
    try:
        iterations, errors = check(args.path)
    except (OSError, UnicodeError, RuntimeError) as error:
        parser.exit(1, f"Could not read archive: {error}\n")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("OK: " + ", ".join(path.name for path in iterations))
    return 0


if __name__ == "__main__":
    sys.exit(main())
