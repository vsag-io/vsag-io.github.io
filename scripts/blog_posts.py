"""Read the blog catalog and render standalone articles directly from Markdown."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit

from latex2mathml.converter import convert
from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.token import Token
from markdown_it.tree import SyntaxTreeNode
from mdit_py_plugins.dollarmath import dollarmath_plugin


@dataclass(frozen=True)
class Post:
    title: str
    title_id: str
    label: str
    date: date
    language: str
    url: str
    cover_url: str | None
    body_html: str
    sections: list[tuple[str, str]]
    author: str
    source_path: Path


def mathml(expression: str, options: dict) -> str:
    display = "block" if options["display_mode"] else "inline"
    # Authors use the common shorthand for the set of real numbers.
    expression = re.sub(r"\\R(?![A-Za-z])", r"\\mathbb{R}", expression)
    return convert(expression, display=display)


class BlogHTML(RendererHTML):
    def table_open(self, tokens, index, options, env):
        return '<div class="table-scroll"><table>\n'

    def table_close(self, tokens, index, options, env):
        return '</table></div>\n'


MARKDOWN = MarkdownIt("commonmark", {"html": True, "linkify": True}, renderer_cls=BlogHTML)
MARKDOWN.enable(["table", "strikethrough", "linkify"])
MARKDOWN.use(dollarmath_plugin, renderer=mathml, allow_labels=False)


def plain_text(children: list[Token]) -> str:
    return "".join(" " if t.type in ("softbreak", "hardbreak") else t.content
                   for t in children if t.type != "html_inline").strip()


def catalog(summary: Path):
    for token in MARKDOWN.parse(summary.read_text(encoding="utf-8")):
        children = token.children or []
        for index, child in enumerate(children):
            if child.type != "link_open":
                continue
            link = urlsplit(child.attrs["href"])
            if link.scheme or link.netloc or not link.path:
                continue
            path = Path(unquote(link.path))
            if path == Path("README.md"):
                continue  # The introduction at each language root.
            if path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".md":
                raise ValueError(f"Invalid article link in {summary}: {link.path}")
            end = next(i for i in range(index + 1, len(children))
                       if children[i].type == "link_close")
            if not (summary.parent / path).is_file():
                raise FileNotFoundError(f"Missing article linked from {summary}: {path}")
            yield path, plain_text(children[index + 1:end])


def html_path(path: Path) -> Path:
    if path.name == "README.md":
        return path.with_name("index.html")
    return path.with_suffix(".html")


def publication_date(path: Path) -> date | None:
    for part in path.parts[:-1]:
        match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:-.+)?", part)
        if match:
            try:
                return date.fromisoformat(match[1])
            except ValueError as error:
                raise ValueError(f"Invalid publication date in {path}") from error
    return None


def heading_id(text: str, used_ids: set[str]) -> str:
    # Preserve existing published anchors, including repeated hyphens for spaces.
    base = "".join("-" if c == " " else c for c in text.lower()
                   if c.isalnum() or c in " -_") or "section"
    anchor = base
    suffix = 0
    while anchor in used_ids:
        suffix += 1
        anchor = f"{base}-{suffix}"
    used_ids.add(anchor)
    return anchor


def rewrite_article_links(children: list[Token]) -> None:
    for child in children:
        if child.type == "link_open":
            target = urlsplit(child.attrs["href"])
            if not (target.scheme or target.netloc) and target.path.lower().endswith(".md"):
                child.attrs["href"] = target._replace(
                    path=html_path(Path(target.path)).as_posix()
                ).geturl()


def group_parameter_rows(table: SyntaxTreeNode) -> None:
    """The parameter tables use a blank first cell to continue the previous group."""
    if len(table.children) != 2:
        return
    head, body = table.children
    columns = [plain_text(cell[0].token.children).casefold() for cell in head[0].children[:2]]
    if tuple(columns) not in {("stage", "parameter"), ("group", "parameter"), ("", "参数名")}:
        return

    rows = body.children
    starts = [i for i, row in enumerate(rows) if row[0][0].content]
    if not starts or starts[0] != 0 or len(starts) == len(rows):
        return
    table.children = [head]
    for start, end in zip(starts, starts[1:] + [len(rows)]):
        group = SyntaxTreeNode(body.nester_tokens, create_root=False)
        group.children = rows[start:end]
        group.parent = table
        table.children.append(group)
        opening, closing = group[0][0].nester_tokens
        opening.tag = closing.tag = "th"
        opening.attrSet("scope", "rowgroup")
        opening.attrSet("rowspan", end - start)
        for row in group.children:
            row.parent = group
        for row in group.children[1:]:
            del row.children[0]


def render_body(tokens: list[Token], used_ids: set[str]) -> tuple[str, list[tuple[str, str]]]:
    heading_levels = [int(t.tag[1:]) for t in tokens if t.type == "heading_open"]
    shift = 2 - min(heading_levels, default=2)
    sections = []
    for index, token in enumerate(tokens):
        if token.type in ("heading_open", "heading_close"):
            token.tag = f"h{min(6, int(token.tag[1:]) + shift)}"
        if token.type == "heading_open":
            text = plain_text(tokens[index + 1].children)
            anchor = heading_id(text, used_ids)
            token.attrSet("id", anchor)
            if token.tag == "h2" and text:
                token.attrSet("tabindex", "-1")
                sections.append((anchor, text))
        if token.type == "inline":
            rewrite_article_links(token.children)

    tree = SyntaxTreeNode(tokens)
    for node in tree.walk():
        if node.type == "table":
            group_parameter_rows(node)
    body = MARKDOWN.renderer.render(tree.to_tokens(), MARKDOWN.options, {})
    # Only group a standalone image followed immediately by its caption.
    body = re.sub(
        r"^(?:<p>(<img\b[^<>\n]*>)</p>|(<img\b[^<>\n]*>))\s*\n<p>"
        r"((?:图\s*\d+|Fig(?:ure)?\.?\s+\d+)\s*[:：.][^\n]*?)</p>",
        lambda m: f"<figure>{m[1] or m[2]}<figcaption>{m[3]}</figcaption></figure>",
        body, flags=re.MULTILINE,
    )
    return body, sections


def read_post(src: Path, language: str, path: Path, published: date, label: str) -> Post:
    tokens = MARKDOWN.parse((src / path).read_text(encoding="utf-8-sig"))
    label = re.sub(rf"\s*[（(]{published}[）)]\s*$", "", label).strip()
    title = label or path.stem
    if tokens and tokens[0].type == "heading_open":
        title = plain_text(tokens[1].children) or title
        tokens = tokens[3:]

    author = ""
    if tokens and tokens[0].type == "paragraph_open":
        match = re.fullmatch(r"(?:本文作者|作者|Authors?)\s*[:：]\s*(.+)",
                             plain_text(tokens[1].children), flags=re.IGNORECASE)
        if match:
            author = match[1].strip()
            tokens = tokens[3:]

    prefix = f"/blogs/{language}/"
    cover_url = None
    for ext in ("svg", "png", "webp", "jpg", "jpeg"):
        cover = path.parent / f"cover.{ext}"
        if (src / cover).is_file():
            cover_url = prefix + quote(cover.as_posix())
            break

    used_ids = {"main"}
    title_id = heading_id(title, used_ids)
    body, sections = render_body(tokens, used_ids)
    return Post(title=title, title_id=title_id, label=label or title, date=published, language=language,
                url=prefix + quote(html_path(path).as_posix()), cover_url=cover_url,
                body_html=body, sections=sections, author=author, source_path=path)


def collect_posts(source: Path) -> list[Post]:
    posts = {}
    for language in ("en", "zh"):
        src = source / language / "src"
        summary = src / "SUMMARY.md"
        labels = dict(catalog(summary)) if summary.is_file() else {}
        for article in sorted(src.rglob("*.md")):
            path = article.relative_to(src)
            published = publication_date(path)
            if published is None:
                continue
            key = (language, html_path(path))
            if key in posts:
                raise ValueError(f"Conflicting article URL for {path} and {posts[key].source_path}")
            posts[key] = read_post(src, language, path, published, labels.get(path, ""))
    return sorted(posts.values(), key=lambda post: (-post.date.toordinal(), post.url))
