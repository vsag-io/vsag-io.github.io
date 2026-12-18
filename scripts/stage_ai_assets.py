"""Stage raw Markdown pages, JSON Schemas, and llms.txt bundles into book/."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[1]
DOC_LANGUAGES = ("zh", "en")


def stage_landing_assets(root: Path, book: Path) -> list[Path]:
    """Copy landing/llms*.txt files into the published site root when present."""
    staged: list[Path] = []
    landing_dir = root / "landing"
    if not landing_dir.is_dir():
        return staged

    book.mkdir(parents=True, exist_ok=True)
    for candidate in sorted(landing_dir.glob("llms*.txt")):
        if not candidate.is_file():
            continue
        target = book / candidate.name
        shutil.copyfile(candidate, target)
        staged.append(target)
    return staged


def stage_docs_assets(root: Path, book: Path) -> list[Path]:
    """Mirror raw docs/{zh,en}/src/**/*.md alongside HTML and copy docs/schemas/."""
    staged: list[Path] = []

    for language in DOC_LANGUAGES:
        src_dir = root / "docs" / language / "src"
        dest_dir = book / "docs" / language
        if not src_dir.is_dir():
            continue
        for md_file in sorted(src_dir.rglob("*.md")):
            if not md_file.is_file():
                continue
            rel_path = md_file.relative_to(src_dir)
            if any(part.startswith(".") for part in rel_path.parts):
                continue
            target = dest_dir / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(md_file, target)
            staged.append(target)

    schemas_src = root / "docs" / "schemas"
    schemas_dest = book / "docs" / "schemas"
    if schemas_src.is_dir():
        if schemas_dest.exists():
            shutil.rmtree(schemas_dest)
        shutil.copytree(
            schemas_src,
            schemas_dest,
            ignore=shutil.ignore_patterns(".*", "*~"),
        )
        staged.extend(sorted(p for p in schemas_dest.rglob("*") if p.is_file()))

    return staged


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in {"landing", "docs", "all"}:
        print(
            "Usage: python3 scripts/stage_ai_assets.py <landing|docs|all> <book_dir>",
            file=sys.stderr,
        )
        return 2

    mode = argv[1]
    book = Path(argv[2])
    if mode in {"landing", "all"}:
        stage_landing_assets(ROOT, book)
    if mode in {"docs", "all"}:
        stage_docs_assets(ROOT, book)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
