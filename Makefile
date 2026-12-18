ROOT := $(CURDIR)
BOOK := $(ROOT)/book
BLOG_VENV ?= $(ROOT)/.venv-blog
BLOG_PYTHON := $(BLOG_VENV)/bin/python
PORT ?= 8000
STATUS_ARCHIVE ?= $(ROOT)/status/history

.PHONY: build blog status test serve-docs-zh serve-docs-en serve-blog serve-blogs-zh serve-blogs-en

build: blog status
	mdbook build docs/zh -d "$(BOOK)/docs/zh"
	mdbook build docs/en -d "$(BOOK)/docs/en"
	python3 scripts/stage_ai_assets.py docs "$(BOOK)"
	cp assets/docs-index.html "$(BOOK)/docs/index.html"
	cp CNAME "$(BOOK)/CNAME"

$(BLOG_VENV)/.installed: requirements-blog.txt
	python3 -m venv "$(BLOG_VENV)"
	"$(BLOG_PYTHON)" -m pip install --disable-pip-version-check -r requirements-blog.txt
	touch "$@"

blog: $(BLOG_VENV)/.installed
	"$(BLOG_PYTHON)" -B scripts/build_blog.py "$(BOOK)"
	cp landing/index.html landing/style.css landing/favicon.svg "$(BOOK)/"
	python3 scripts/stage_ai_assets.py landing "$(BOOK)"

status:
	python3 scripts/status/build.py "$(STATUS_ARCHIVE)" "$(BOOK)/status"

test: $(BLOG_VENV)/.installed
	"$(BLOG_PYTHON)" -B -m unittest discover -s tests

serve-blog: blog
	python3 -m http.server "$(PORT)" --bind 127.0.0.1 --directory "$(BOOK)"

serve-blogs-zh serve-blogs-en: serve-blog

serve-docs-zh:
	mdbook serve docs/zh -d "$(BOOK)/docs/zh" --open
serve-docs-en:
	mdbook serve docs/en -d "$(BOOK)/docs/en" --open
