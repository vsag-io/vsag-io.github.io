"""Unit tests for staging raw Markdown mirrors, JSON Schemas, and llms.txt bundles."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_ai_assets


class StageAiAssetsTest(unittest.TestCase):
    def test_stages_raw_markdown_schemas_and_llms_bundles(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            book = root / "book"

            # Simulated landing files including llms.txt and llms-core.txt
            landing = root / "landing"
            landing.mkdir(parents=True)
            (landing / "index.html").write_text("<!doctype html>")
            (landing / "llms.txt").write_text("# VSAG\n")
            (landing / "llms-core.txt").write_text("# VSAG Core\n")

            # Simulated bilingual mdBook sources + existing rendered HTML in book/
            for lang in ("en", "zh"):
                src = root / "docs" / lang / "src"
                (src / "indexes").mkdir(parents=True)
                (src / "README.md").write_text(f"# Overview ({lang})\n")
                (src / "indexes" / "README.md").write_text(f"# Indexes ({lang})\n")
                (src / "indexes" / "hgraph.md").write_text(f"# HGraph ({lang})\n")
                (src / ".hidden.md").write_text("ignore hidden\n")

                out = book / "docs" / lang / "indexes"
                out.mkdir(parents=True)
                (book / "docs" / lang / "index.html").write_text("<html>overview</html>")
                (out / "index.html").write_text("<html>indexes</html>")
                (out / "hgraph.html").write_text("<html>hgraph</html>")

            # Simulated JSON Schemas directory with a stale target file in book/docs/schemas
            schemas = root / "docs" / "schemas"
            schemas.mkdir(parents=True)
            (schemas / "index-build.schema.json").write_text('{"$schema":"https://json-schema.org/draft/2020-12/schema"}\n')
            (schemas / "index-search.schema.json").write_text('{"type":"object"}\n')
            (schemas / "README.md").write_text("# Schemas\n")

            stale_schemas = book / "docs" / "schemas"
            stale_schemas.mkdir(parents=True)
            (stale_schemas / "obsolete.schema.json").write_text("{}\n")

            stage_ai_assets.stage_landing_assets(root, book)
            stage_ai_assets.stage_docs_assets(root, book)

            self.assertEqual((book / "llms.txt").read_text(), "# VSAG\n")
            self.assertEqual((book / "llms-core.txt").read_text(), "# VSAG Core\n")
            self.assertFalse((book / "index.html").exists())

            for lang in ("en", "zh"):
                self.assertEqual((book / "docs" / lang / "README.md").read_text(), f"# Overview ({lang})\n")
                self.assertEqual(
                    (book / "docs" / lang / "indexes" / "README.md").read_text(),
                    f"# Indexes ({lang})\n",
                )
                self.assertEqual(
                    (book / "docs" / lang / "indexes" / "hgraph.md").read_text(),
                    f"# HGraph ({lang})\n",
                )
                # Pre-existing mdBook HTML files remain untouched
                self.assertTrue((book / "docs" / lang / "index.html").is_file())
                self.assertTrue((book / "docs" / lang / "indexes" / "hgraph.html").is_file())
                self.assertFalse((book / "docs" / lang / ".hidden.md").exists())

            self.assertTrue((book / "docs" / "schemas" / "index-build.schema.json").is_file())
            self.assertTrue((book / "docs" / "schemas" / "index-search.schema.json").is_file())
            self.assertTrue((book / "docs" / "schemas" / "README.md").is_file())
            self.assertFalse((book / "docs" / "schemas" / "obsolete.schema.json").exists())

    def test_tolerates_absent_optional_schemas_and_llms_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            book = root / "book"
            (root / "landing").mkdir()
            (root / "docs" / "en" / "src").mkdir(parents=True)
            (root / "docs" / "en" / "src" / "README.md").write_text("# EN\n")

            self.assertEqual(stage_ai_assets.stage_landing_assets(root, book), [])
            staged = stage_ai_assets.stage_docs_assets(root, book)
            self.assertEqual(staged, [book / "docs" / "en" / "README.md"])
            self.assertFalse((book / "docs" / "schemas").exists())


if __name__ == "__main__":
    unittest.main()
