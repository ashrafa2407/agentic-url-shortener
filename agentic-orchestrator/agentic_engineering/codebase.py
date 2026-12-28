"""Bounded read-only inventory of synthetic Java service source."""
from pathlib import Path
import hashlib
import re
from .contracts import allowed_path

# Conservative check for obvious committed secret literals. Not a complete DLP scanner.
SECRET = re.compile(r'(?i)(?:password|api[_-]?key|admin[_-]?token|client[_-]?secret)\s*[:=]\s*["\'][^"\']{12,}["\']')

def snapshot(service_dir, include_content=True):
    root = Path(service_dir).resolve(strict=True)
    if not root.is_dir() or not (root / "build.gradle").is_file():
        raise ValueError("Select the Java service directory containing build.gradle")
    files = []
    remaining = 48000
    for folder in ("src/main/java", "src/test/java", "src/main/resources/db/migration"):
        base = root / folder
        if not base.is_dir() or any((root / part).is_symlink() for part in
                                  ["/".join(folder.split("/")[:i]) for i in range(1, len(folder.split("/"))+1)]):
            continue
        for path in sorted(base.rglob("*")):
            rel = path.relative_to(root).as_posix()
            if not allowed_path(rel) or not path.is_file() or path.is_symlink():
                continue
            if any(parent.is_symlink() for parent in path.parents if parent != root and root in parent.parents):
                continue
            if not path.resolve().is_relative_to(root):
                continue
            if len(files) >= 80:
                raise ValueError("Source inventory exceeds 80 files; scope the input first")
            if path.stat().st_size > 200000:
                raise ValueError(f"Source file exceeds inventory limit: {rel}")
            raw = path.read_bytes()
            if len(raw) > 200000:
                raise ValueError(f"Source file exceeds inventory limit: {rel}")
            item = {"path": rel, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
            if include_content and remaining > 0:
                content = raw.decode("utf-8")
                if SECRET.search(content):
                    item["content_omitted"] = "possible credential literal"
                else:
                    snippet = content[:min(7000, remaining)]
                    item["content"] = snippet
                    item["truncated"] = len(snippet) < len(content)
                    remaining -= len(snippet)
            files.append(item)
    return files
