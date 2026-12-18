"""Check that translation links and edition indexes use real published routes."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_blog


class EditionTest(unittest.TestCase):
    def test_translations_and_single_language_posts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copytree(ROOT / "assets/blog", root / "assets/blog")
            for language, slug in [("en", "pair"), ("zh", "pair"), ("en", "single"), ("zh", "solo")]:
                directory = root / "blogs" / language / "src" / ("2026-01-01-" + slug)
                directory.mkdir(parents=True)
                source = f"# {slug} {language}\n"
                if slug == "pair":
                    source += "\n## A & B\n\n### Details\n\n## A & B\n\n## ✨\n\n## Main\n"
                (directory / f"{slug}_{language}.md").write_text(source)
            with patch.object(build_blog, "ROOT", root):
                build_blog.build(root / "site")

            blogs = root / "site/blogs"
            common = (blogs / "index.html").read_text()
            english = (blogs / "en/index.html").read_text()
            chinese = (blogs / "zh/index.html").read_text()
            en_url = "/blogs/en/2026-01-01-pair/pair_en.html"
            zh_url = "/blogs/zh/2026-01-01-pair/pair_zh.html"
            self.assertIn(en_url, common)
            self.assertNotIn(zh_url, common)
            self.assertIn('class="lang" href="/blogs/zh/"', common)
            self.assertIn('class="lang" href="/blogs/en/"', chinese)
            self.assertIn(en_url, english)
            self.assertNotIn(zh_url, english)
            self.assertIn(zh_url, chinese)
            self.assertNotIn(en_url, chinese)
            single = "/blogs/en/2026-01-01-single/single_en.html"
            self.assertIn(single, common)
            self.assertIn(single, english)
            self.assertNotIn(single, chinese)
            zh_only = "/blogs/zh/2026-01-01-solo/solo_zh.html"
            self.assertIn(zh_only, common)
            self.assertIn(zh_only, chinese)
            self.assertNotIn(zh_only, english)
            article = (root / "site" / en_url.lstrip("/")).read_text()
            self.assertTrue((root / "site/blogs/en/2026-01-01-pair/pair_en.md").is_file())
            self.assertTrue((root / "site/blogs/zh/2026-01-01-pair/pair_zh.md").is_file())
            self.assertIn(f'class="lang" href="{zh_url}"', article)
            self.assertIn('class="back-link" href="/blogs/en/"', article)
            untranslated = (root / "site" / single.lstrip("/")).read_text()
            self.assertNotIn('class="lang"', untranslated)
            self.assertIn('class="article-layout has-toc"', article)
            self.assertIn('class="article-toc toc-desktop" aria-label="On this page"', article)
            self.assertIn('<summary>On this page</summary>', article)
            for anchor, label in (("a--b", "A &amp; B"), ("a--b-1", "A &amp; B"), ("section", "✨"), ("main-1", "Main")):
                self.assertRegex(article, rf'<h2\b(?=[^>]* id="{anchor}")(?=[^>]* tabindex="-1")[^>]*>')
                self.assertEqual(article.count(f'<a href="#{anchor}">{label}</a>'), 2)
            self.assertNotIn('href="#details"', article)
            self.assertIn('<summary>目录</summary>', (root / "site" / zh_url.lstrip("/")).read_text())
            self.assertIn('src="/blogs/article-toc.js"', article)
            self.assertNotIn('article-toc', untranslated)
            self.assertNotIn('has-toc', untranslated)

    def test_empty_editions_only_offer_available_articles(self):
        titles = {"en": "How a sparse vector index handles long feature headlines",
                  "zh": "面向长标题的稀疏向量索引技术文章"}
        for published in (None, "en", "zh"):
            with self.subTest(published=published), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                shutil.copytree(ROOT / "assets/blog", root / "assets/blog")
                if published:
                    source = root / "blogs" / published / "src" / "2026-01-01-single"
                    source.mkdir(parents=True)
                    (source / "README.md").write_text(f"# {titles[published]}\n")
                with patch.object(build_blog, "ROOT", root):
                    build_blog.build(root / "site")

                blogs = root / "site/blogs"
                common = (blogs / "index.html").read_text()
                if published:
                    self.assertIn(f'<h2 class="feature-title long-title" lang="{published}">', common)
                    self.assertIn(f'href="/blogs/{published}/2026-01-01-single/index.html"', common)
                for language, label in (("en", "Browse articles in Chinese"), ("zh", "浏览英文文章")):
                    index = (blogs / language / "index.html").read_text()
                    if published and published != language:
                        self.assertIn(f'<a href="/blogs/{published}/">{label}</a>', index)
                    else:
                        self.assertNotIn(label, index)
