"""Regression coverage for the standalone Markdown article renderer."""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from blog_posts import collect_posts


class BlogPostsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.blogs = Path(directory.name)
        self.zh = self.blogs / "zh/src"
        self.en = self.blogs / "en/src"
        self.zh.mkdir(parents=True)
        self.en.mkdir(parents=True)

    def test_discovers_unlisted_posts_and_uses_optional_short_labels(self):
        old = self.zh / "2025-07-16-old"
        old.mkdir()
        (old / "post.md").write_text("# 旧文\n", encoding="utf-8")
        (self.zh / "SUMMARY.md").write_text(
            "[简介](README.md)\n\n- [短标题（2025-07-16）](2025-07-16-old/post.md)\n",
            encoding="utf-8",
        )
        (old / "cover.svg").write_text("<svg/>")
        new = self.en / "2026-07-13-new entry"
        new.mkdir()
        (new / "README.md").write_text("# **New** article\n\nAuthor: Jane\n")
        first, second = collect_posts(self.blogs)
        self.assertEqual(first.url, "/blogs/en/2026-07-13-new%20entry/index.html")
        self.assertEqual(first.date, date(2026, 7, 13))
        self.assertEqual((first.title, first.label, first.author), ("New article", "New article", "Jane"))
        self.assertIsNone(first.cover_url)
        self.assertEqual((second.title, second.label), ("旧文", "短标题"))
        self.assertEqual(second.cover_url, "/blogs/zh/2025-07-16-old/cover.svg")

    def test_renders_technical_prose_and_preserves_heading_and_article_links(self):
        folder = self.zh / "2026-07-13-example"
        folder.mkdir()
        (folder / "post.md").write_text("""## **标题 A**

本文作者：作者名

# 1、向量

$ q $ 和 $d<D$。

> $$D3: 0.5 \\times 0.8 = 0.40$$

| 列 | 值 |
|---|---|
| a | b |

<img src="fig1.png" />

图 1：示意图

## 1、向量

[阅读](../2025-07-13-old/README.md?view=full#part)

```python
print("$x$")
```
""", encoding="utf-8")
        post, = collect_posts(self.blogs)
        self.assertEqual((post.title_id, post.author), ("标题-a", "作者名"))
        body = post.body_html
        self.assertNotIn("本文作者", body)
        self.assertNotIn("标题 A", body)
        self.assertRegex(body, r'<h2\b[^>]* id="1向量"[^>]*>')
        self.assertIn('<h3 id="1向量-1">', body)
        self.assertEqual(body.count("<math "), 3)
        self.assertIn('display="block"', body)
        self.assertIn('<div class="table-scroll"><table>', body)
        self.assertIn("<figcaption>图 1：示意图</figcaption>", body)
        self.assertIn("<code class=\"language-python\">", body)
        self.assertIn("$x$", body)
        self.assertIn('href="../2025-07-13-old/index.html?view=full#part"', body)

    def test_only_standalone_images_form_figures(self):
        folder = self.en / "2026-07-13-example"
        folder.mkdir()
        (folder / "post.md").write_text("""# Figures

Text before an image on the next line.
<img src="inline.png" />

Figure 1. This image belongs to the preceding paragraph.

<img src="raw.png" />

图 2：独立图片

![Diagram](markdown.png)

Figure 3. Markdown image.
""", encoding="utf-8")
        post, = collect_posts(self.blogs)
        body = ElementTree.fromstring(f"<body>{post.body_html}</body>")
        self.assertEqual([node.tag for node in body], ["p", "p", "figure", "figure"])
        self.assertEqual(body[0].find("img").get("src"), "inline.png")
        self.assertEqual([f.find("img").get("src") for f in body.findall("figure")],
                         ["raw.png", "markdown.png"])
        self.assertEqual([f.text for f in body.findall("figure/figcaption")],
                         ["图 2：独立图片", "Figure 3. Markdown image."])

    def test_article_title_shares_the_heading_id_namespace_with_the_page(self):
        folder = self.en / "2026-07-13-example"
        folder.mkdir()
        for title, expected in [("✨", "section"), ("Main", "main-1")]:
            with self.subTest(title=title):
                (folder / "post.md").write_text(f"# {title}\n\n## {title}\n\n## {title}\n",
                                                encoding="utf-8")
                post, = collect_posts(self.blogs)
                self.assertEqual(post.title_id, expected)
                ids = [post.title_id, "main"] + [anchor for anchor, _ in post.sections]
                self.assertEqual(len(ids), 4)
                self.assertEqual(len(set(ids)), 4)

    def test_parameter_row_groups_keep_continuation_rows_in_the_right_columns(self):
        folder = self.en / "2026-07-13-example"
        folder.mkdir()
        for first, second in (("Stage", "Parameter"), ("Group", "Parameter"), ("", "**参数名**")):
            with self.subTest(first=first, second=second):
                (folder / "post.md").write_text(f"""# Example

| {first} | {second} | Value |
| --- | --- | --- |
| **Build** | a | 1 |
| | b | |
| Search | c | 3 |
| | d | 4 |
| | e | 5 |

| Dataset | Score |
| --- | --- |
| A | 1 |
| | 2 |
""", encoding="utf-8")
                post, = collect_posts(self.blogs)
                grouped, ordinary = ElementTree.fromstring(f"<body>{post.body_html}</body>").findall(".//table")
                build, search = grouped.findall("tbody")
                for group, label, parameters in ((build, "Build", "ab"), (search, "Search", "cde")):
                    header, = group.findall("tr/th")
                    self.assertEqual(header.attrib, {"scope": "rowgroup", "rowspan": str(len(parameters))})
                    self.assertEqual("".join(header.itertext()), label)
                    self.assertEqual([row.find("td").text for row in group], list(parameters))
                    self.assertTrue(all(len(row.findall("td")) == 2 for row in group))
                self.assertIsNone(build[1].findall("td")[1].text)
                self.assertEqual([cell.text for cell in ordinary.find("tbody")[1]], [None, "2"])


if __name__ == "__main__":
    unittest.main()
