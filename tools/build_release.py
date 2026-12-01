"""Build the portable Molish distribution from a committed Git revision."""

import argparse
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile


def build(revision, destination, prism_adapter=False):
    repo = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"],
        cwd=repo, text=True).strip()
    tree = subprocess.check_output(["git", "archive", "--format=tar", commit], cwd=repo)
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(tree), mode="r:") as source:
        if prism_adapter:
            paths = ["LICENSE"] + [f"adapters/prism/{name} -> {name}" for name in
                                   ("README.md", "mapping.py", "molish_prism.py")]
        else:
            paths = source.extractfile("tools/distribution-files.txt").read().decode("utf-8").splitlines()
        contents = {}
        for path in paths:
            src, _, alias = path.partition(" -> ")
            target = alias or src
            if target in contents or Path(target).is_absolute() or ".." in Path(target).parts:
                raise ValueError(f"invalid or duplicate release path: {target}")
            member = source.getmember(src)
            if not member.isfile():
                raise ValueError(f"expected a regular file in the release list: {src}")
            contents[target] = member
        metadata = source.extractfile("engine/molish_version.py").read()
        version = re.search(rb'^VERSION = "(\d+\.\d+\.\d+)"$', metadata, re.M)
        if not version:
            raise ValueError("release version missing from committed engine/molish_version.py")
        prefix = "molish-prism-" if prism_adapter else "molish-"
        name = prefix + version.group(1).decode("ascii")
        archive = destination / (name + ".tar.gz")
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            pending = Path(tmp) / archive.name
            with pending.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0,
                                                         compresslevel=9) as gz:
                with tarfile.open(fileobj=gz, mode="w|", format=tarfile.USTAR_FORMAT) as out:
                    for target, member in sorted(contents.items()):
                        entry = tarfile.TarInfo(f"{name}/{target}")
                        entry.size = member.size
                        entry.mode = 0o755 if member.mode & 0o111 else 0o644
                        out.addfile(entry, source.extractfile(member))
            checksum = hashlib.sha256(pending.read_bytes()).hexdigest()
            sums = Path(tmp) / (archive.name + ".sha256")
            sums.write_text(f"{checksum}  {archive.name}\n", encoding="ascii")
            os.replace(pending, archive)
            os.replace(sums, destination / sums.name)
    print(f"{checksum}  {archive.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prism-adapter", action="store_true", help="build the optional PRISM adapter separately")
    options = parser.parse_args()
    build(options.revision, options.output, options.prism_adapter)
