"""Load data/documentation/*.md into the knowledge base. Re-running skips what is already there."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.session import session_scope  # noqa: E402
from app.rag.service import ingest_document  # noqa: E402

for path in sorted((ROOT / "data" / "documentation").glob("*.md")):
    if path.name == "SOURCES.md":
        continue
    text = path.read_text(encoding="utf-8")
    title = text.splitlines()[0].lstrip("# ").strip()
    with session_scope() as db:
        document = ingest_document(db, title, f"data/documentation/{path.name}", "documentation", "project-authored", text)
        print(f"{document.status:12} {title}")
