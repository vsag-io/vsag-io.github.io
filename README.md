# vsag-io.github.io

## Blog

Run `make serve-blog` and open <http://localhost:8000/blogs/>. Python 3.9+ is
required. The first build installs the pinned Markdown and math parsers in
`.venv-blog/`. Use `make blog` to generate the static site without starting
a server. Run `make test` to check article rendering and language navigation.

Publish an article in `antgroup/vsag` under
`docs/blog/{en,zh}/src/YYYY-MM-DD-slug/` with its Markdown and images.
The sync workflow mirrors the source into `blogs/`.
The generator reads the Markdown directly and renders the blog index and
individual articles. The newest article is featured automatically. The English
and Chinese editions live at `/blogs/en/` and `/blogs/zh/`. To link translations,
use the same dated directory and matching filenames such as `topic_en.md` and
`topic_zh.md`, or `README.md` for both. The main blog index lists each story once, using the English edition when available
and the Chinese edition otherwise.

Use the article’s first heading for the title. Existing links in a language’s
`SUMMARY.md` can optionally provide a shorter title for the index. Keep images beside the article. An optional `cover.svg`,
`cover.png`, `cover.webp`, `cover.jpg` or `cover.jpeg` supplies the cover
for both the index and the article. Without a cover the layout uses text only.

## Entire site

Run `make build` to build both the blog and the mdBook documentation into
`book/`. GitHub Pages publishes that directory.
