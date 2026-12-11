"""Export src/ from a git ref (read-only) for FPGA builds of design variants.

    python3 export_src.py REF DEST

Writes DEST/src/... from `git archive REF src`, plus DEST/chip_sources.f
listing that ref's info.yaml source_files (paths relative to fpga/), and
prints IMEM_DEPTH parsed from its project.v. The working tree and branches
are never modified.
"""
import io
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

FPGA = Path(__file__).resolve().parent
REPO = FPGA.parent


def git(*args):
    return subprocess.run(["git", "-c", "safe.directory=*", *args], cwd=REPO,
                          check=True, stdout=subprocess.PIPE).stdout


def source_files(info_yaml):
    """source_files entries from info.yaml, without needing PyYAML."""
    files, inside = [], False
    for line in info_yaml.splitlines():
        if re.match(r"\s*source_files\s*:", line):
            inside = True
            continue
        if inside:
            match = re.match(r'\s*-\s*["\']?([^"\'#]+?)["\']?\s*(#.*)?$', line)
            if match:
                files.append(match.group(1))
            elif line.strip() and not line.strip().startswith("#"):
                break
    if not files:
        raise RuntimeError("info.yaml has no source_files")
    return files


def imem_depth(project_v):
    match = re.search(r"localparam\s+IMEM_DEPTH\s*=\s*(\d+)", project_v)
    if not match:
        raise RuntimeError("project.v has no IMEM_DEPTH localparam")
    return int(match.group(1))


def export(ref, dest):
    dest = Path(dest).resolve()
    if FPGA / "build" not in dest.parents:
        raise RuntimeError("Refusing to export outside fpga/build: " + str(dest))
    commit = git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(git("archive", commit, "src"))) as archive:
        archive.extractall(dest, filter="data")
    files = source_files(git("show", commit + ":info.yaml").decode("utf-8"))
    for name in files:
        if not (dest / "src" / name).is_file():
            raise RuntimeError("info.yaml lists missing source: " + name)
    # Yosys `read -F` resolves entries relative to the manifest's directory.
    (dest / "chip_sources.f").write_text(
        "".join("src/%s\n" % name for name in files), encoding="utf-8")
    (dest / "commit").write_text(commit + "\n", encoding="utf-8")
    depth = imem_depth((dest / "src" / "project.v").read_text(encoding="utf-8"))
    (dest / "imem_depth").write_text("%d\n" % depth, encoding="utf-8")
    return commit, depth


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    commit, depth = export(sys.argv[1], sys.argv[2])
    print("Exported %s (%s), IMEM_DEPTH=%d" % (sys.argv[1], commit[:10], depth))
