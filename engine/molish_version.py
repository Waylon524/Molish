"""Release identity for reports produced by the standard-library runtime."""

from hashlib import sha256
from pathlib import Path


VERSION = "2.0.0"


def runtime_digest():
    root = Path(__file__).resolve().parents[1]
    conformance_tools = {"export_enzyme.py", "verify_core.py", "verify_format.py"}
    sources = [p for p in (root / "engine").glob("*.py")
               if not p.name.startswith("test_") and p.name not in conformance_tools]
    sources.extend((root / "author" / "lib").glob("*.mol"))
    digest = sha256()
    for path in sorted(sources, key=lambda p: p.relative_to(root).as_posix()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return "sha256:" + digest.hexdigest()


BUILD_ID = runtime_digest()
