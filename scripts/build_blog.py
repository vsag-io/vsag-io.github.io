"""Publish the blog index, article pages and their local assets."""
from html import escape
from pathlib import Path
from string import Template
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from blog_posts import Post, collect_posts


ROOT = Path(__file__).resolve().parents[1]
LANGUAGE_NAMES = {"en": "English", "zh": "中文"}


def metadata(post: Post) -> str:
    day = post.date.isoformat()
    lang = escape(post.language)
    language_name = escape(LANGUAGE_NAMES.get(post.language, post.language))
    return (f'<p class="meta"><time datetime="{day}">{day}</time>'
            f' · <span lang="{lang}">{language_name}</span></p>')


def featured(post: Post, language: str) -> str:
    label = post.label.removesuffix(" 简介") or post.label
    title_class = "feature-title"
    if len(label) > (12 if post.language == "zh" else 24):
        title_class += " long-title"
    url, lang = escape(post.url), escape(post.language)
    description = ""
    if post.title != label:
        description = f'<p class="feature-description" lang="{lang}">{escape(post.title)}</p>'
    art = ""
    if post.cover_url:
        art = f'<div class="feature-art"><img src="{escape(post.cover_url)}" alt=""></div>'

    return f"""
      <article class="featured{' with-cover' if art else ''}">
        <div class="feature-copy">
          <p class="kicker">{"最新文章" if language == "zh" else "Latest article"}</p>
          <h2 class="{title_class}" lang="{lang}"><a href="{url}">{escape(label)}</a></h2>
          {description}
          {metadata(post)}
          <a class="read-button" href="{url}">{"阅读全文" if language == "zh" else "Read article"}
            <span class="sr-only" lang="{lang}">{escape(post.label)}</span>
            <span aria-hidden="true">→</span>
          </a>
        </div>
        {art}
      </article>"""


def archive_row(post: Post) -> str:
    thumbnail = ""
    if post.cover_url:
        thumbnail = f'<img class="post-thumb" src="{escape(post.cover_url)}" alt="" loading="lazy">'
    return f"""
          <li>
            <a class="post-row" href="{escape(post.url)}">
              {thumbnail}
              <div class="post-copy">
                <h3 lang="{escape(post.language)}">{escape(post.title)}</h3>
                {metadata(post)}
              </div>
              <span class="row-arrow" aria-hidden="true">→</span>
            </a>
          </li>"""


def blog_index(posts: list[Post], language: str, fallback_url: str) -> str:
    if posts:
        content = featured(posts[0], language)
    else:
        empty = "暂无文章。" if language == "zh" else "No articles have been published yet."
        if fallback_url:
            browse = "浏览英文文章" if language == "zh" else "Browse articles in Chinese"
            empty += f' <a href="{escape(fallback_url)}">{browse}</a>'
        content = f"<p>{empty}</p>"
    if len(posts) > 1:
        rows = "".join(archive_row(post) for post in posts[1:])
        content += f"""
      <section class="archive" aria-labelledby="earlier">
        <h2 id="earlier">{"往期文章" if language == "zh" else "Earlier articles"}</h2>
        <ul>{rows}
        </ul>
      </section>"""
    title = "博客" if language == "zh" else "Blog"
    return f"<h1>{title}</h1>" + content


def translation_key(post: Post) -> Path:
    # Translations share a dated directory and filename, apart from the language suffix.
    path = post.source_path
    return path.with_name(path.stem.removesuffix(f"_{post.language}"))


def language_navigation(urls: dict[str, str], language: str) -> dict[str, str]:
    alternates = "\n    ".join(
        f'<link rel="alternate" hreflang="{lang}" href="https://vsag.io{escape(url)}">'
        for lang, url in urls.items()
    )
    other = "zh" if language == "en" else "en"
    switch = ""
    if other in urls:
        switch = (f'<a class="lang" href="{escape(urls[other])}" lang="{other}" '
                  f'hreflang="{other}">{LANGUAGE_NAMES[other]}</a>')
    return {"alternates": alternates, "switch_link": switch}


def article_toc(post: Post) -> str:
    if not post.sections:
        return ""
    label = "目录" if post.language == "zh" else "On this page"
    items = "".join(
        f'<li><a href="#{escape(anchor)}">{escape(text)}</a></li>'
        for anchor, text in post.sections
    )
    return f"""
    <nav class="article-toc toc-desktop" aria-label="{label}">
      <p class="toc-label">{label}</p>
      <ul>{items}</ul>
    </nav>
    <details class="article-toc toc-mobile">
      <summary>{label}</summary>
      <nav aria-label="{label}"><ul>{items}</ul></nav>
    </details>"""


def render_site(destination: Path) -> None:
    assets = ROOT / "assets/blog"
    source = ROOT / "blogs"
    posts = collect_posts(source)
    layout = Template((assets / "page.html").read_text(encoding="utf-8"))
    article = Template((assets / "article.html").read_text(encoding="utf-8"))

    for filename in ("blog.css", "article.css", "article-toc.js"):
        shutil.copyfile(assets / filename, destination / filename)
    for language in LANGUAGE_NAMES:
        # Copy article illustrations and downloads with their original relative paths.
        language_dir = destination / language
        language_dir.mkdir()
        src = source / language / "src"
        if src.is_dir():
            shutil.copytree(src, language_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("*.md", ".*", "*~"))

    editions = {lang: f"/blogs/{lang}/" for lang in LANGUAGE_NAMES}
    translations = {}
    for post in posts:
        translations.setdefault(translation_key(post), {})[post.language] = post.url

    # The English-language front page falls back to the available edition of each article.
    front_posts = [post for post in posts
                   if post.language == "en" or "en" not in translations[translation_key(post)]]
    for edition in (None, "en", "zh"):
        language = edition or "en"
        page_url = editions[edition] if edition else "/blogs/"
        selected = [post for post in posts if post.language == edition] if edition else front_posts
        fallback_url = editions[posts[0].language] if posts and not selected else ""
        index = layout.substitute(
            page_title="博客 · VSAG" if edition == "zh" else "Blog · VSAG",
            description="VSAG 向量检索技术博客。" if edition == "zh" else
                        "Research and engineering articles from VSAG.",
            page_url=page_url, home_url=page_url, language=language, article_css="",
            main_class="blog-main", current="page", content=blog_index(selected, language, fallback_url),
            **language_navigation({**editions, "x-default": "/blogs/"}, language))
        (destination / (edition or "") / "index.html").write_text(index, encoding="utf-8")

    for post in posts:
        byline = f'<span class="byline">{escape(post.author)}</span> · ' if post.author else ""
        cover = ""
        if post.cover_url:
            cover = f'<figure class="article-cover"><img src="{escape(post.cover_url)}" alt=""></figure>'
        home_url = editions[post.language]
        content = article.substitute(
            home_url=home_url,
            language=post.language, title=escape(post.title), title_id=escape(post.title_id),
            back_label="返回博客" if post.language == "zh" else "All articles",
            byline=byline, day=post.date.isoformat(), language_name=LANGUAGE_NAMES[post.language],
            cover=cover, body=post.body_html, toc=article_toc(post),
            toc_class=" has-toc" if post.sections else "",
            toc_script='<script defer src="/blogs/article-toc.js"></script>' if post.sections else "")
        page = layout.substitute(
            page_title=f"{escape(post.title)} · VSAG Blog", description=escape(post.title),
            page_url=escape(post.url), home_url=home_url, language=post.language, main_class="article-main",
            current="location", article_css='<link rel="stylesheet" href="/blogs/article.css">',
            content=content, **language_navigation(translations[translation_key(post)], post.language))
        target = Path(unquote(post.url.removeprefix("/blogs/")))
        if target.is_absolute() or ".." in target.parts:
            raise ValueError(f"Unexpected blog destination: {post.url}")
        (destination / target).write_text(page, encoding="utf-8")
        raw_source = source / post.language / "src" / post.source_path
        raw_target = destination / post.language / post.source_path
        if raw_source.is_file():
            raw_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(raw_source, raw_target)


def build(book: Path) -> None:
    book.mkdir(parents=True, exist_ok=True)
    # Build from scratch so removed posts and old rendering assets disappear.
    # Keep the last successful site available if rendering or copying fails.
    with TemporaryDirectory(prefix=".blog-build-", dir=book) as staging:
        stage = Path(staging)
        site = stage / "new"
        site.mkdir()
        render_site(site)
        live = book / "blogs"
        old = stage / "previous"
        if live.exists():
            live.rename(old)
        try:
            site.rename(live)
        except OSError:
            if old.exists():
                old.rename(live)
            raise


if __name__ == "__main__":
    build(Path(sys.argv[1]))
