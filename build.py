#!/usr/bin/env python3
"""마크다운 글을 검색엔진·AI 크롤러 친화적인 정적 블로그로 빌드합니다.

사용법:
    python build.py                 # _site/ 폴더에 빌드
    python build.py --serve         # 빌드 후 http://localhost:8000 에서 미리보기
    python build.py --drafts        # draft: true 인 글도 포함
    python build.py --base-url URL  # 사이트 주소 지정 (배포 시 GitHub Actions가 자동 지정)
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import html
import http.server
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import quote, urlparse

import markdown
import yaml
from markdown.extensions.toc import slugify_unicode
from pygments.formatters import HtmlFormatter

ROOT = Path(__file__).resolve().parent
POSTS_DIR = ROOT / "posts"
PAGES_DIR = ROOT / "pages"
STATIC_DIR = ROOT / "static"
OUT_DIR = ROOT / "_site"
DEFAULT_ACCENT = "#7DD3FC"

esc = functools.partial(html.escape, quote=True)


# ---------------------------------------------------------------- 설정 / 데이터

@dataclass
class Site:
    title: str
    description: str
    author: str
    language: str
    locale: str
    base_url: str          # 항상 '/'로 끝남. 예) https://user.github.io/blog/
    base_path: str         # 항상 '/'로 끝남. 예) /blog/
    tz: dt.timezone
    author_url: str = ""
    nav: list = field(default_factory=list)
    verification: dict = field(default_factory=dict)
    categories: dict = field(default_factory=dict)   # slug -> {"name", "description"}
    repo: str = ""                                   # GitHub 저장소 (owner/name)
    cat_counts: dict = field(default_factory=dict)   # 상단 카테고리 메뉴용 (빌드 중 채움)
    post_total: int = 0
    branch: str = "main"
    accent: str = DEFAULT_ACCENT
    favicon: str = ""                                # 비우면 기본 아이콘
    allow_ai_training: bool = True
    allow_ai_search: bool = True

    def category_name(self, slug: str) -> str:
        return self.categories.get(slug, {}).get("name", slug)

    def url(self, path: str = "") -> str:
        """절대 주소 (canonical, sitemap, RSS 등에 사용)."""
        return self.base_url + quote(path.lstrip("/"), safe="/#?=&")

    def href(self, path: str = "") -> str:
        """사이트 내부 링크. 이미 사이트 경로(/blog/ 등)로 시작하면 그대로 둠."""
        if self.base_path != "/" and path.startswith(self.base_path):
            path = path[len(self.base_path):]
        return self.base_path + quote(path.lstrip("/"), safe="/#?=&")


@dataclass
class Doc:
    title: str
    slug: str
    path: str              # 출력 경로. 예) posts/hello-world/
    html: str
    raw: str               # 원본 마크다운 본문
    description: str
    date: dt.datetime | None = None
    updated: dt.datetime | None = None
    tags: list = field(default_factory=list)
    category: str = ""
    draft: bool = False
    reading_min: int = 1


def _text(value, default: str = "") -> str:
    """관리자 화면에서 비워 둔 값(None, "")은 기본값으로."""
    return str(value).strip() if value not in (None, "") else default


def _bool(value, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("false", "no", "off", "0"):
        return False
    return default if value is None else bool(value)


def load_site(base_url_override: str | None) -> Site:
    cfg = yaml.safe_load((ROOT / "site.yml").read_text(encoding="utf-8")) or {}
    base_url = _text(base_url_override) or _text(cfg.get("base_url")) or "http://localhost:8000/"
    if not base_url.endswith("/"):
        base_url += "/"
    base_path = urlparse(base_url).path or "/"
    if not base_path.endswith("/"):
        base_path += "/"
    try:
        offset = float(cfg.get("timezone_offset_hours") or 9)
    except (TypeError, ValueError):
        offset = 9.0

    categories = {}
    cat_file = ROOT / "categories.yml"
    if cat_file.exists():
        data = yaml.safe_load(cat_file.read_text(encoding="utf-8")) or {}
        for item in data.get("categories") or []:
            if not isinstance(item, dict) or not (item.get("slug") or item.get("name")):
                continue
            slug = make_slug(str(item.get("slug") or item.get("name")))
            categories[slug] = {"name": _text(item.get("name"), slug),
                                "description": _text(item.get("description"))}

    nav = [n for n in (cfg.get("nav") or []) if isinstance(n, dict) and _text(n.get("title"))]
    for n in nav:
        n["path"] = _text(n.get("path"))
    accent = _text(cfg.get("accent"))
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = DEFAULT_ACCENT
    language = _text(cfg.get("language"), "ko")
    crawlers = cfg.get("crawlers") or {}

    # GitHub Actions 에서는 저장소 이름이 자동으로 들어옴
    repo = os.environ.get("GITHUB_REPOSITORY") or _text(cfg.get("repo"))
    branch = os.environ.get("GITHUB_REF_NAME") or _text(cfg.get("branch"), "main")
    return Site(
        categories=categories,
        repo=repo,
        branch=branch,
        title=_text(cfg.get("title"), "내 블로그"),
        description=_text(cfg.get("description")),
        author=_text(cfg.get("author")),
        author_url=_text(cfg.get("author_url")),
        language=language,
        locale=LOCALES.get(language, language),
        base_url=base_url,
        base_path=base_path,
        tz=dt.timezone(dt.timedelta(hours=offset)),
        nav=nav or DEFAULT_NAV,
        verification={k: _text(v) for k, v in (cfg.get("verification") or {}).items()},
        accent=accent,
        favicon=_text(cfg.get("favicon")),
        allow_ai_training=_bool(crawlers.get("ai_training")),
        allow_ai_search=_bool(crawlers.get("ai_search")),
    )


FRONT_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.S)
DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")
DEFAULT_CATEGORY = "uncategorized"
LOCALES = {"ko": "ko_KR", "en": "en_US", "ja": "ja_JP"}
DEFAULT_NAV = [{"title": "태그", "path": "tags/"}, {"title": "소개", "path": "about/"}]


def to_datetime(value, tz: dt.timezone) -> dt.datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, dt.datetime):
        d = value
    elif isinstance(value, dt.date):
        d = dt.datetime(value.year, value.month, value.day)
    else:
        d = dt.datetime.fromisoformat(str(value).strip())
    # 시간대가 있으면 블로그 시간대로 변환, 없으면 블로그 시간대로 간주
    return d.astimezone(tz) if d.tzinfo else d.replace(tzinfo=tz)


def make_slug(text: str) -> str:
    text = re.sub(r"[^\w\s-]", "", text.strip().lower(), flags=re.U)
    return re.sub(r"[\s_]+", "-", text).strip("-") or "post"


def plain_text(rendered: str) -> str:
    text = re.sub(r"<(script|style|pre)[^>]*>.*?</\1>", " ", rendered, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def summarize(text: str, limit: int = 150) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def render_markdown(body: str) -> str:
    md = markdown.Markdown(
        # nl2br: 편집기에서 Shift/Ctrl+Enter 로 넣은 줄바꿈을 그대로 보여 줌
        extensions=["extra", "codehilite", "toc", "sane_lists", "nl2br"],
        extension_configs={
            "codehilite": {"css_class": "highlight", "guess_lang": False},
            "toc": {"slugify": slugify_unicode, "permalink": "#", "permalink_class": "anchor",
                    "permalink_title": "이 제목으로 연결"},
        },
        output_format="html",
    )
    # 줄 끝 역슬래시(\) 줄바꿈 표기도 일반 줄바꿈으로 (코드 블록 밖에서만)
    parts = re.split(r"(^```.*?^```[ \t]*$)", body, flags=re.S | re.M)
    body = "".join(part if i % 2 else re.sub(r"\\\n", "\n", part) for i, part in enumerate(parts))
    return md.convert(body)


def load_doc(path: Path, site: Site, kind: str) -> Doc:
    text = path.read_text(encoding="utf-8")
    m = FRONT_RE.match(text)
    meta, body = ({}, text) if not m else (yaml.safe_load(m.group(1)) or {}, m.group(2))
    if not isinstance(meta, dict):
        sys.exit(f"[오류] {path.name}: front matter 형식이 잘못됐습니다.")
    if not meta.get("title"):
        sys.exit(f"[오류] {path.name}: title 이 없습니다.")

    slug = make_slug(str(meta.get("slug") or DATE_PREFIX_RE.sub("", path.stem)))
    rendered = render_markdown(body)
    # 본문의 "/assets/..." 같은 루트 경로를 사이트 경로에 맞게 변환 (저장소 하위 경로 배포 대응)
    rendered = re.sub(r'(\s(?:src|href)=")/(?!/)([^"]*)',
                      lambda m: m.group(1) + site.href("/" + m.group(2)), rendered)
    text_only = plain_text(rendered)
    tags = meta.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]

    doc = Doc(
        title=str(meta["title"]),
        slug=slug,
        path=f"posts/{slug}/" if kind == "post" else f"{slug}/",
        html=rendered,
        raw=body.strip() + "\n",
        description=str(meta.get("description") or summarize(text_only)),
        date=to_datetime(meta.get("date"), site.tz),
        updated=to_datetime(meta.get("updated"), site.tz),
        tags=[str(t).strip() for t in tags if t not in (None, "") and str(t).strip()],
        category=make_slug(str(meta["category"])) if meta.get("category") else "",
        draft=bool(meta.get("draft", False)),
        # 한국어 기준 분당 약 500자
        reading_min=max(1, round(len(text_only) / 500)),
    )
    if kind == "post" and not doc.date:
        sys.exit(f"[오류] {path.name}: date 가 없습니다. 예) date: 2026-12-06")
    if kind == "post" and not doc.category:
        doc.category = DEFAULT_CATEGORY
    if kind == "post" and doc.category not in site.categories:
        print(f"[경고] {path.name}: categories.yml 에 없는 카테고리 '{doc.category}' → 자동으로 추가합니다.")
        name = "미분류" if doc.category == DEFAULT_CATEGORY else doc.category
        site.categories[doc.category] = {"name": name, "description": ""}
    return doc


# ---------------------------------------------------------------- HTML 템플릿

def lighten(hex_color: str, amount: float = 0.45) -> str:
    """강조색의 마우스 오버용 밝은 색."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    r, g, b = (round(c + (255 - c) * amount) for c in (r, g, b))
    return f"#{r:02X}{g:02X}{b:02X}"


def fmt_date(d: dt.datetime) -> str:
    return f"{d.year}년 {d.month}월 {d.day}일"


def json_ld(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")
    return f'<script type="application/ld+json">\n{payload}\n</script>'


def author_ld(site: Site) -> dict:
    a = {"@type": "Person", "name": site.author}
    if site.author_url:
        a["url"] = site.author_url
    return a


def layout(site: Site, *, title: str, description: str, path: str, body: str,
           og_type: str = "website", extra_head: str = "", noindex: bool = False,
           current_cat: str = "", is_home: bool = False) -> str:
    full_title = site.title if title == site.title else f"{title} | {site.title}"
    canonical = site.url(path)
    verify = "".join(
        f'\n  <meta name="{esc(name)}" content="{esc(str(value))}">'
        for name, value in {
            "google-site-verification": site.verification.get("google"),
            "naver-site-verification": site.verification.get("naver"),
            "msvalidate.01": site.verification.get("bing"),
        }.items() if value
    )
    nav = "".join(
        f'<a href="{esc(item["path"] if re.match(r"https?://", item["path"]) else site.href(item["path"]))}">'
        f'{esc(item["title"])}</a>' for item in site.nav
    )
    robots = '\n  <meta name="robots" content="noindex">' if noindex else (
        '\n  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">')
    year = dt.datetime.now(site.tz).year
    title_tag = "h1" if is_home else "p"   # 블로그 이름은 첫 화면에서만 h1
    if site.favicon:
        favicon = f'<link rel="icon" href="{esc(site.href(site.favicon))}">'
    else:
        favicon = f'<link rel="icon" href="{esc(site.href("assets/favicon.svg"))}" type="image/svg+xml">'
    return f"""<!DOCTYPE html>
<html lang="{esc(site.language)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(full_title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="author" content="{esc(site.author)}">{robots}
  <link rel="canonical" href="{esc(canonical)}">
  <link rel="alternate" type="application/rss+xml" title="{esc(site.title)}" href="{esc(site.url('feed.xml'))}">
  <link rel="sitemap" type="application/xml" href="{esc(site.url('sitemap.xml'))}">
  {favicon}
  <link rel="stylesheet" href="{esc(site.href('assets/style.css'))}">
  <link rel="stylesheet" href="{esc(site.href('assets/code.css'))}">
  <style>:root {{ --accent: {site.accent}; --accent-hover: {lighten(site.accent)}; }}
    .align-center {{ text-align: center; }} .align-right {{ text-align: right; }}
    /* 색상: 따뜻한 짙은 회색 배경 + 눈부심을 줄인 글자색 */
    :root {{ --bg: #1F1E1D; --surface: #2B2A27; --fg: #C2BDB5; --heading: #CFCAC2; --post-heading: #C9C4BC;
            --muted: #A39E96; --dim: #76716A; --soft: #CBC6BD; --line: #34322F; --line-strong: #3D3B37;
            --code-bg: #181716; }}
    .brand, .intro h1, .post-header h1, .post-item h2 a, .content h2, .content h3, .content h4,
    .pager a, .cat-bar a[aria-current="page"] {{ color: var(--heading); }}
    .post-header h1, .content h2, .content h3, .content h4 {{ color: var(--post-heading); }}
    /* 상단: 메뉴 → 블로그 제목·소개 → 카테고리 탭 */
    .site-header > .top-row {{ min-height: 3.5rem; justify-content: flex-end; }}
    .site-header > .site-id {{ display: block; min-height: 0; padding-top: .25rem; padding-bottom: 1rem; }}
    .site-title {{ margin: 0 0 .25rem; font-size: 1.25rem; line-height: 1.4; font-weight: 700; letter-spacing: -0.01em; }}
    .site-title a {{ color: var(--heading); text-decoration: none; }}
    .site-title a:hover {{ color: var(--accent); }}
    .site-desc {{ margin: 0; color: var(--muted); font-size: .875rem; line-height: 1.7; }}
    .post-list {{ margin-top: .5rem; }}
    .post-item h2 {{ font-size: 1.125rem; line-height: 1.5; }}</style>
  <meta property="og:site_name" content="{esc(site.title)}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:url" content="{esc(canonical)}">
  <meta property="og:locale" content="{esc(site.locale)}">
  <meta name="twitter:card" content="summary">{verify}
{extra_head}
</head>
<body>
  <a class="skip" href="#main">본문으로 건너뛰기</a>
  <header class="site-header">
    <div class="wrap top-row">
      <nav class="main-nav" aria-label="주 메뉴">{nav}</nav>
    </div>
    <div class="wrap site-id">
      <{title_tag} class="site-title"><a href="{esc(site.href())}">{esc(site.title)}</a></{title_tag}>
      <p class="site-desc">{esc(site.description)}</p>
    </div>
    {category_bar(site, current_cat)}
  </header>
  <main id="main" class="wrap">
{body}
  </main>
  <footer class="site-footer">
    <div class="wrap">
      <span>© {year} {esc(site.author)}</span>
    </div>
  </footer>
</body>
</html>
"""


def tag_links(site: Site, tags: list) -> str:
    return "".join(
        f'<a class="tag" href="{esc(site.href(f"tags/{t}/"))}" rel="tag">#{esc(t)}</a>' for t in tags
    )


def cat_link(site: Site, slug: str) -> str:
    return f'<a class="cat" href="{esc(site.href(f"categories/{slug}/"))}">[{esc(site.category_name(slug))}]</a>'


def post_list(site: Site, posts: list[Doc]) -> str:
    if not posts:
        return '<p class="muted">아직 글이 없습니다.</p>'
    items = []
    for p in posts:
        items.append(f"""    <li class="post-item">
      <div class="meta"><time datetime="{p.date.isoformat()}">{p.date.date().isoformat()}</time></div>
      <h2><a href="{esc(site.href(p.path))}">{esc(p.title)}</a></h2>
      <p>{esc(p.description)}</p>
      <div class="tags">{tag_links(site, p.tags)}</div>
    </li>""")
    return '<ul class="post-list">\n' + "\n".join(items) + "\n</ul>"


def render_post(site: Site, p: Doc, prev: Doc | None, nxt: Doc | None) -> str:
    modified = p.updated or p.date
    ld = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": p.title,
        "description": p.description,
        "datePublished": p.date.isoformat(),
        "dateModified": modified.isoformat(),
        "inLanguage": site.language,
        "author": author_ld(site),
        "publisher": author_ld(site),
        "url": site.url(p.path),
        "mainEntityOfPage": {"@type": "WebPage", "@id": site.url(p.path)},
        "keywords": p.tags,
        "articleSection": site.category_name(p.category),
        "wordCount": len(plain_text(p.html)),
        "isPartOf": {"@type": "Blog", "name": site.title, "url": site.url()},
    }
    crumbs = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": site.title, "item": site.url()},
            {"@type": "ListItem", "position": 2, "name": site.category_name(p.category),
             "item": site.url(f"categories/{p.category}/")},
            {"@type": "ListItem", "position": 3, "name": p.title, "item": site.url(p.path)},
        ],
    }
    head = "\n".join([
        f'  <meta property="article:published_time" content="{p.date.isoformat()}">',
        f'  <meta property="article:modified_time" content="{modified.isoformat()}">',
        f'  <meta property="article:section" content="{esc(site.category_name(p.category))}">',
        *[f'  <meta property="article:tag" content="{esc(t)}">' for t in p.tags],
        f'  <link rel="alternate" type="text/markdown" href="{esc(site.url(p.path + "index.md"))}">',
        "  " + json_ld(ld),
        "  " + json_ld(crumbs),
    ])
    updated = (f'<span>수정 <time datetime="{p.updated.isoformat()}">{p.updated.date().isoformat()}</time></span>'
               if p.updated and p.updated.date() != p.date.date() else "")
    pager = ""
    if prev or nxt:
        left = (f'<a class="prev" href="{esc(site.href(prev.path))}" rel="prev"><span>이전 글</span>{esc(prev.title)}</a>'
                if prev else "<span></span>")
        right = (f'<a class="next" href="{esc(site.href(nxt.path))}" rel="next"><span>다음 글</span>{esc(nxt.title)}</a>'
                 if nxt else "<span></span>")
        pager = f'\n    <nav class="pager" aria-label="글 이동">{left}{right}</nav>'
    body = f"""    <article class="post">
      <header class="post-header">
        <div class="meta"><time datetime="{p.date.isoformat()}">{p.date.date().isoformat()}</time></div>
        <h1>{esc(p.title)}</h1>
        <div class="tags">{tag_links(site, p.tags)}</div>
      </header>
      <div class="content">
{p.html}
      </div>
    </article>{pager}"""
    return layout(site, title=p.title, description=p.description, path=p.path,
                  body=body, og_type="article", extra_head=head, current_cat=p.category)


def render_page(site: Site, d: Doc) -> str:
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": d.title,
          "description": d.description, "url": site.url(d.path), "inLanguage": site.language}
    body = f"""    <article class="post">
      <header class="post-header"><h1>{esc(d.title)}</h1></header>
      <div class="content">
{d.html}
      </div>
    </article>"""
    return layout(site, title=d.title, description=d.description, path=d.path, body=body,
                  extra_head="  " + json_ld(ld))


def render_index(site: Site, posts: list[Doc], cats: dict) -> str:
    ld = {
        "@context": "https://schema.org",
        "@type": "Blog",
        "name": site.title,
        "description": site.description,
        "url": site.url(),
        "inLanguage": site.language,
        "author": author_ld(site),
        "blogPost": [{"@type": "BlogPosting", "headline": p.title, "url": site.url(p.path),
                      "datePublished": p.date.isoformat()} for p in posts[:20]],
    }
    body = f"""    {post_list(site, posts)}"""
    return layout(site, title=site.title, description=site.description, path="", body=body,
                  extra_head="  " + json_ld(ld), current_cat="*", is_home=True)


def category_bar(site: Site, current: str) -> str:
    """상단 카테고리 탭. current: "*" = 전체, 카테고리 slug, "" = 선택 없음."""
    def tab(href: str, name: str, count: int, active: bool) -> str:
        cur = ' aria-current="page"' if active else ""
        return f'<a href="{esc(href)}"{cur}>{esc(name)}<span class="count">{count}</span></a>'
    tabs = [tab(site.href(), "전체", site.post_total, current == "*")]
    tabs += [tab(site.href(f"categories/{c}/"), site.category_name(c), n, current == c)
             for c, n in site.cat_counts.items()]
    return '<nav class="cat-bar" aria-label="카테고리"><div class="wrap">' + "".join(tabs) + "</div></nav>"


def ls_line(path: str, count: int) -> str:
    return (f'<p class="ls"><span class="prompt">$</span> ls -t {esc(path)} '
            f'<span class="dim">— {count}개</span></p>')


def render_category(site: Site, slug: str, posts: list[Doc], cats: dict, total: int) -> str:
    name = site.category_name(slug)
    desc = site.categories.get(slug, {}).get("description") or f"'{name}' 카테고리의 글 {len(posts)}개"
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": name,
        "description": desc,
        "url": site.url(f"categories/{slug}/"),
        "inLanguage": site.language,
        "isPartOf": {"@type": "Blog", "name": site.title, "url": site.url()},
        "hasPart": [{"@type": "BlogPosting", "headline": p.title, "url": site.url(p.path)} for p in posts[:50]],
    }
    body = f"""    <section class="intro">
      <h1>{esc(name)}</h1>
      <p>{esc(desc)}</p>
    </section>
    {post_list(site, posts)}"""
    return layout(site, title=name, description=desc, path=f"categories/{slug}/", body=body,
                  extra_head="  " + json_ld(ld), current_cat=slug)


def render_category_index(site: Site, cats: dict) -> str:
    items = []
    for slug, ps in cats.items():
        info = site.categories.get(slug, {})
        items.append(f"""    <li class="post-item">
      <h2><a href="{esc(site.href(f"categories/{slug}/"))}">{esc(site.category_name(slug))}</a> <small class="muted">{len(ps)}</small></h2>
      <p>{esc(info.get("description", ""))}</p>
    </li>""")
    body = f"""    <section class="intro"><h1>카테고리</h1></section>
    <ul class="post-list">
{chr(10).join(items)}
    </ul>"""
    return layout(site, title="카테고리", description=f"{site.title}의 모든 카테고리",
                  path="categories/", body=body)


def render_tag(site: Site, tag: str, posts: list[Doc]) -> str:
    body = f"""    <section class="intro">
      <p class="muted"><a href="{esc(site.href('tags/'))}">태그</a></p>
      <h1>#{esc(tag)}</h1>
      <p>'{esc(tag)}' 태그가 붙은 글</p>
    </section>
    {post_list(site, posts)}"""
    return layout(site, title=f"#{tag}", description=f"'{tag}' 태그가 붙은 글 {len(posts)}개",
                  path=f"tags/{tag}/", body=body)


def render_tag_index(site: Site, tags: dict) -> str:
    items = "".join(
        f'<li><a class="tag" href="{esc(site.href(f"tags/{t}/"))}">#{esc(t)} <small>{len(ps)}</small></a></li>'
        for t, ps in sorted(tags.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    )
    body = f"""    <section class="intro"><h1>태그</h1></section>
    <ul class="tag-cloud">{items}</ul>"""
    return layout(site, title="태그", description=f"{site.title}의 모든 태그", path="tags/", body=body)


def render_404(site: Site) -> str:
    body = f"""    <section class="intro">
      <h1>페이지를 찾을 수 없어요</h1>
      <p>주소가 바뀌었거나 삭제된 글일 수 있어요. <a href="{esc(site.href())}">처음으로 돌아가기</a></p>
    </section>"""
    return layout(site, title="404", description="페이지를 찾을 수 없습니다.", path="404.html",
                  body=body, noindex=True)


# ---------------------------------------------------------------- 크롤러용 파일

def render_sitemap(site: Site, posts: list[Doc], pages: list[Doc], tags: dict, cats: dict) -> str:
    def entry(path: str, lastmod: dt.datetime | None) -> str:
        lm = f"<lastmod>{lastmod.isoformat()}</lastmod>" if lastmod else ""
        return f"  <url><loc>{esc(site.url(path))}</loc>{lm}</url>"

    latest = max(((p.updated or p.date) for p in posts), default=None)
    rows = [entry("", latest)]
    rows += [entry(p.path, p.updated or p.date) for p in posts]
    rows += [entry(d.path, d.updated) for d in pages]
    rows += [entry("categories/", latest)]
    rows += [entry(f"categories/{c}/", max(p.updated or p.date for p in ps)) for c, ps in cats.items()]
    rows += [entry("tags/", latest)]
    rows += [entry(f"tags/{t}/", max(p.updated or p.date for p in ps)) for t, ps in tags.items()]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


AI_TRAINING_BOTS = ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "CCBot",
                    "meta-externalagent", "Bytespider"]
AI_SEARCH_BOTS = ["OAI-SearchBot", "ChatGPT-User", "Claude-SearchBot", "Claude-User",
                  "PerplexityBot", "Perplexity-User"]


def render_robots(site: Site) -> str:
    lines = [
        "# 이 파일은 관리자 화면의 '설정 → 블로그 정보 → 크롤러 허용'에 따라 자동으로 만들어집니다.",
        f"# 검색엔진(Google, Naver, Bing, Daum 등): 허용",
        f"# AI 학습용 크롤러: {'허용' if site.allow_ai_training else '차단'}",
        f"# AI 검색·답변용 크롤러: {'허용' if site.allow_ai_search else '차단'}",
        "",
    ]
    blocked = ([] if site.allow_ai_training else AI_TRAINING_BOTS) + ([] if site.allow_ai_search else AI_SEARCH_BOTS)
    for bot in blocked:
        lines += [f"User-agent: {bot}", "Disallow: /", ""]
    lines += ["User-agent: *", "Allow: /", "Disallow: /admin/", "", f"Sitemap: {site.url('sitemap.xml')}"]
    return "\n".join(lines) + "\n"


def render_feed(site: Site, posts: list[Doc]) -> str:
    def cdata(s: str) -> str:
        return "<![CDATA[" + s.replace("]]>", "]]]]><![CDATA[>") + "]]>"

    items = []
    for p in posts[:30]:
        cats = "".join(f"<category>{esc(t)}</category>" for t in [site.category_name(p.category), *p.tags])
        items.append(f"""    <item>
      <title>{esc(p.title)}</title>
      <link>{esc(site.url(p.path))}</link>
      <guid isPermaLink="true">{esc(site.url(p.path))}</guid>
      <pubDate>{format_datetime(p.date)}</pubDate>
      <dc:creator>{esc(site.author)}</dc:creator>
      <description>{esc(p.description)}</description>{cats}
      <content:encoded>{cdata(p.html)}</content:encoded>
    </item>""")
    build = format_datetime(dt.datetime.now(site.tz))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{esc(site.title)}</title>
    <link>{esc(site.url())}</link>
    <description>{esc(site.description)}</description>
    <language>{esc(site.language)}</language>
    <lastBuildDate>{build}</lastBuildDate>
    <atom:link href="{esc(site.url('feed.xml'))}" rel="self" type="application/rss+xml"/>
{chr(10).join(items)}
  </channel>
</rss>
"""


def render_llms(site: Site, posts: list[Doc], pages: list[Doc], cats: dict) -> str:
    lines = [f"# {site.title}", "", f"> {site.description}", "",
             f"작성자: {site.author}. 모든 글은 원본 마크다운으로도 제공됩니다 (각 글 주소 뒤에 index.md).", ""]
    if pages:
        lines += ["## 페이지", ""] + [f"- [{d.title}]({site.url(d.path + 'index.md')}): {d.description}" for d in pages] + [""]
    for slug, ps in cats.items():
        lines += [f"## {site.category_name(slug)}", ""] + [
            f"- [{p.title}]({site.url(p.path + 'index.md')}): {p.description} ({p.date.date().isoformat()})" for p in ps
        ] + [""]
    return "\n".join(lines).rstrip() + "\n"


def raw_markdown(site: Site, d: Doc) -> str:
    head = [f"# {d.title}", ""]
    if d.date:
        head += [f"- 작성일: {d.date.date().isoformat()}"]
    if d.updated:
        head += [f"- 수정일: {d.updated.date().isoformat()}"]
    if d.category:
        head += [f"- 카테고리: {site.category_name(d.category)}"]
    head += [f"- 작성자: {site.author}", f"- 원문: {site.url(d.path)}"]
    if d.tags:
        head += [f"- 태그: {', '.join(d.tags)}"]
    return "\n".join(head) + "\n\n" + d.raw


# ---------------------------------------------------------------- 관리자 화면 (위지윅 편집기)

ADMIN_HTML = r"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <title>블로그 관리</title>
  <style>
    /* ── HTML 영역 넣기: 도구 모음의 '삽입' 버튼을 아이콘만 보이게 ── */
    .x-insert-html .label, .x-insert-html .small-arrow { display: none !important; }
    .x-insert-html::before {
      content: "format_align_center"; font-family: "Material Symbols Outlined"; font-size: 20px;
      line-height: 1; font-feature-settings: "liga";
    }
    [data-component-name="x-align"] .x-insert-html,
    [data-component-name="x-align"] button.menu-button[data-label="삽입"],
    [data-component-name="x-align"] button.menu-button[data-label="Insert"] { display: none !important; }

    /* ── HTML 영역 상자 ── */
    [data-component-name="x-align"] { border: 2px solid #8A6A1F !important; border-radius: 8px !important; }
    [data-component-name="x-align"].x-active { border-color: #F5B83D !important; box-shadow: 0 0 0 3px rgba(245, 184, 61, .25); }
    [data-component-name="x-align"] > .header .type { color: #F5B83D; font-weight: 600; }
    [data-component-name="x-align"]:has(button[data-value="none"][aria-checked="true"]) {
      border-style: dashed !important; border-color: #6B6F78 !important; box-shadow: none;
    }
    [data-component-name="x-align"]:has(button[data-value="none"][aria-checked="true"])::after {
      content: "저장하면 HTML이 제거되고, 이 내용은 일반 문단으로 바뀌어요.";
      display: block; padding: 8px 14px 12px; color: #9DA0A6; font-size: 13px;
    }

    /* ── 정렬 방향: 가운데·오른쪽은 아이콘, 'HTML 제거'는 글자 버튼 ── */
    [data-component-name="x-align"] section[data-field-type="select"] > header { display: none; }
    [data-component-name="x-align"] .sui.radio { position: relative; display: inline-flex; }
    [data-component-name="x-align"] .sui.radio button[role="radio"] {
      position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; z-index: 1;
    }
    [data-component-name="x-align"] .sui.radio label {
      display: inline-flex; align-items: center; justify-content: center; min-width: 44px; min-height: 36px;
      padding: 0 12px; border: 1px solid #5A4920; border-radius: 6px; font-size: 13px;
    }
    [data-component-name="x-align"] .sui.radio button[data-value="center"] + label,
    [data-component-name="x-align"] .sui.radio button[data-value="right"] + label { font-size: 0; }
    [data-component-name="x-align"] .sui.radio button[data-value="center"] + label::before,
    [data-component-name="x-align"] .sui.radio button[data-value="right"] + label::before {
      font-family: "Material Symbols Outlined"; font-size: 20px; line-height: 1; font-feature-settings: "liga";
    }
    [data-component-name="x-align"] .sui.radio button[data-value="center"] + label::before { content: "format_align_center"; }
    [data-component-name="x-align"] .sui.radio button[data-value="right"] + label::before { content: "format_align_right"; }
    [data-component-name="x-align"] .sui.radio button[aria-checked="true"] + label {
      background: #F5B83D; border-color: #F5B83D; color: #1A1B1E; font-weight: 600;
    }
    [data-component-name="x-align"] .sui.radio button[data-value="none"][aria-checked="true"] + label {
      background: #6B6F78; border-color: #6B6F78; color: #FFFFFF;
    }
    [data-component-name="x-align"] .sui.radio button:focus-visible + label { outline: 2px solid #F5B83D; outline-offset: 2px; }

    /* ── 커서 위치 표시 ── */
    .x-cursor-status {
      margin-left: auto; align-self: center; display: inline-flex; align-items: center; gap: 6px;
      padding: 3px 10px; border-radius: 999px; font-size: 12px; white-space: nowrap;
      background: #2A2C31; color: #C9CBD0;
    }
    .x-cursor-status::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: #8E9198; }
    .x-cursor-status.x-html { background: #3D2F12; color: #F5B83D; }
    .x-cursor-status.x-html::before { background: #F5B83D; }
  </style>
</head>
<body>
  <!-- Sveltia CMS: GitHub 저장소의 마크다운 파일을 위지윅으로 편집합니다. 시험한 버전으로 고정 -->
  <script src="https://unpkg.com/@sveltia/cms@5.9.0/dist/sveltia-cms.js"></script>
  <script>
    // 본문 편집기의 'HTML 영역': 가운데/오른쪽 정렬, 'HTML 제거'를 고르면 저장할 때 일반 글로 돌아감
    CMS.registerEditorComponent({
      id: "align",
      label: "HTML 영역",
      icon: "format_align_center",
      fields: [
        { name: "align", label: "정렬 방향", widget: "select", default: "center",
          options: [{ label: "가운데 정렬", value: "center" }, { label: "오른쪽 정렬", value: "right" },
                    { label: "HTML 제거", value: "none" }] },
        { name: "text", label: "내용", widget: "markdown" },
      ],
      pattern: /^<div class="align-(center|right|left)" markdown="1">\n\n([\s\S]*?)\n\n<\/div>$/m,
      fromBlock: (m) => ({ align: m[1] === "left" ? "none" : m[1], text: m[2] }),
      toBlock: ({ align, text }) => align === "none" ? (text || "")
        : `<div class="align-${align || "center"}" markdown="1">\n\n${text || ""}\n\n</div>`,
      toPreview: ({ align, text }) =>
        `<div style="text-align:${align === "right" ? "right" : align === "none" ? "left" : "center"}">${text || ""}</div>`,
    });

    // 도구 모음 꾸미기와 커서 위치 표시
    (() => {
      const AREA = '[data-component-name="x-align"]';
      const BODY = 'section[data-key-path="body"]';
      const INSERT_LABELS = ["삽입", "Insert"];
      let pickArea = false;
      let scheduled = false;

      const closestOf = (node, sel) => {
        const el = node && (node.nodeType === 1 ? node : node.parentElement);
        return el && el.closest ? el.closest(sel) : null;
      };

      function updateStatus() {
        const sel = document.getSelection();
        const area = closestOf(sel && sel.anchorNode, AREA) || closestOf(document.activeElement, AREA);
        document.querySelectorAll(AREA).forEach((a) => a.classList.toggle("x-active", a === area));
        document.querySelectorAll(".x-cursor-status").forEach((chip) => {
          chip.classList.toggle("x-html", !!area);
          chip.textContent = area ? "커서 위치: HTML 영역" : "커서 위치: 일반 글 (마크다운)";
        });
      }

      function decorate() {
        scheduled = false;
        document.querySelectorAll(BODY + ' [role="toolbar"]').forEach((bar) => {
          if (bar.closest(AREA)) return;
          bar.querySelectorAll("button.menu-button").forEach((btn) => {
            if (!INSERT_LABELS.includes(btn.dataset.label) || btn.classList.contains("x-insert-html")) return;
            btn.classList.add("x-insert-html");
            btn.setAttribute("aria-label", "HTML 영역 넣기");
            btn.title = "HTML 영역 넣기";
            btn.addEventListener("click", () => { pickArea = true; }, true);
          });
          const row = bar.querySelector(".inner") || bar;
          if (!row.querySelector(".x-cursor-status")) {
            const chip = document.createElement("span");
            chip.className = "x-cursor-status";
            chip.setAttribute("role", "status");
            row.appendChild(chip);
            updateStatus();
          }
        });
        if (pickArea) {
          const item = [...document.querySelectorAll('[role="menu"] [role="menuitem"]')]
            .find((el) => el.textContent.includes("HTML 영역"));
          if (item) { pickArea = false; item.click(); }
        }
      }

      new MutationObserver(() => {
        if (!scheduled) { scheduled = true; requestAnimationFrame(decorate); }
      }).observe(document.documentElement, { childList: true, subtree: true });
      document.addEventListener("selectionchange", updateStatus);
      document.addEventListener("focusin", updateStatus);
      document.addEventListener("click", updateStatus, true);
    })();
  </script>
</body>
</html>
"""


def render_admin_config(site: Site) -> str:
    config = {
        "backend": {"name": "github", "repo": site.repo or "OWNER/REPO", "branch": site.branch},
        "site_url": site.base_url,
        "display_url": site.base_url,
        "media_folder": "static/images",
        "public_folder": site.base_path + "assets/images",
        "slug": {"encoding": "unicode", "clean_accents": False},
        "collections": [
            {
                "name": "posts",
                "label": "글",
                "label_singular": "글",
                "folder": "posts",
                "create": True,
                "extension": "md",
                "format": "frontmatter",
                "slug": "{{year}}-{{month}}-{{day}}-{{slug}}",
                "summary": "{{title}} · {{date | date('YYYY-MM-DD')}}",
                "sortable_fields": {"fields": ["date", "title", "category"],
                                    "default": {"field": "date", "direction": "descending"}},
                "view_groups": [{"label": "카테고리", "field": "category"}],
                "fields": [
                    {"label": "제목", "name": "title", "widget": "string"},
                    {"label": "작성일", "name": "date", "widget": "datetime", "default": "{{now}}"},
                    # 카테고리 관리(categories.yml)를 편집기가 바로 읽어 옴 → 저장 즉시 목록에 반영
                    {"label": "카테고리", "name": "category", "widget": "relation",
                     "collection": "settings", "file": "categories",
                     "value_field": "categories.*.slug", "display_fields": ["categories.*.name"],
                     "search_fields": ["categories.*.name"], "dropdown_threshold": 0},
                    {"label": "요약 설명", "name": "description", "widget": "text", "required": False,
                     "hint": "검색 결과와 AI 요약에 쓰이는 한두 문장. 비우면 본문 앞부분을 사용합니다."},
                    {"label": "태그", "name": "tags", "widget": "list", "required": False},
                    {"label": "주소 (영문, 선택)", "name": "slug", "widget": "string", "required": False,
                     "hint": "예) my-first-post → /posts/my-first-post/. 비우면 파일 이름에서 만듭니다."},
                    {"label": "수정일 (선택)", "name": "updated", "widget": "datetime", "required": False},
                    {"label": "초안 (공개 안 함)", "name": "draft", "widget": "boolean",
                     "default": False, "required": False},
                    {"label": "본문", "name": "body", "widget": "markdown"},
                ],
            },
            {
                "name": "pages",
                "label": "페이지",
                "label_singular": "페이지",
                "folder": "pages",
                "create": True,
                "extension": "md",
                "format": "frontmatter",
                "slug": "{{slug}}",
                "fields": [
                    {"label": "제목", "name": "title", "widget": "string"},
                    {"label": "주소 (영문)", "name": "slug", "widget": "string", "hint": "예) about → /about/"},
                    {"label": "요약 설명", "name": "description", "widget": "text", "required": False},
                    {"label": "본문", "name": "body", "widget": "markdown"},
                ],
            },
            {
                "name": "settings",
                "label": "설정",
                "files": [
                    {
                        "name": "categories",
                        "label": "카테고리 관리",
                        "file": "categories.yml",
                        "fields": [{
                            "label": "카테고리", "name": "categories", "widget": "list",
                            "summary": "{{fields.name}} ({{fields.slug}})",
                            "fields": [
                                {"label": "이름", "name": "name", "widget": "string"},
                                {"label": "주소 (영문)", "name": "slug", "widget": "string",
                                 "hint": "예) dev → /categories/dev/. 정한 뒤에는 바꾸지 않는 것이 좋습니다."},
                                {"label": "설명", "name": "description", "widget": "text", "required": False},
                            ],
                        }],
                    },
                    {
                        "name": "site",
                        "label": "블로그 정보",
                        "file": "site.yml",
                        "fields": [
                            {"label": "블로그 이름", "name": "title", "widget": "string"},
                            {"label": "블로그 소개", "name": "description", "widget": "text",
                             "hint": "첫 화면 소개 문구이자 검색 결과 설명입니다."},
                            {"label": "작성자", "name": "author", "widget": "string"},
                            {"label": "작성자 링크", "name": "author_url", "widget": "string", "required": False,
                             "hint": "예) https://github.com/내아이디"},
                            {"label": "포인트 색상", "name": "accent", "widget": "color", "required": False,
                             "default": DEFAULT_ACCENT, "hint": "링크와 선택된 카테고리에 쓰이는 강조색입니다."},
                            {"label": "파비콘 (브라우저 탭 아이콘)", "name": "favicon", "widget": "image",
                             "required": False, "hint": "정사각형 PNG 또는 SVG. 비우면 기본 아이콘을 씁니다."},
                            {"label": "상단 메뉴", "name": "nav", "widget": "list", "required": False,
                             "summary": "{{fields.title}} → /{{fields.path}}",
                             "hint": "비우면 기본 메뉴(태그·소개)를 씁니다.",
                             "fields": [
                                 {"label": "메뉴 이름", "name": "title", "widget": "string"},
                                 {"label": "연결할 주소", "name": "path", "widget": "string", "required": False,
                                  "hint": "예) about/ · tags/ · feed.xml · categories/dev/ · https://github.com/..."},
                             ]},
                            {"label": "크롤러 허용", "name": "crawlers", "widget": "object", "required": False,
                             "hint": "검색엔진(Google·네이버 등)은 항상 허용됩니다.",
                             "fields": [
                                 {"label": "AI 학습 허용 (GPTBot, ClaudeBot, Common Crawl 등)", "name": "ai_training",
                                  "widget": "boolean", "default": True, "required": False},
                                 {"label": "AI 검색·답변 허용 (ChatGPT 검색, Claude, Perplexity 등)", "name": "ai_search",
                                  "widget": "boolean", "default": True, "required": False},
                             ]},
                            {"label": "언어", "name": "language", "widget": "select", "required": False,
                             "default": "ko", "options": [{"label": "한국어", "value": "ko"},
                                                          {"label": "English", "value": "en"},
                                                          {"label": "日本語", "value": "ja"}]},
                            {"label": "시간대 (UTC 기준 시차)", "name": "timezone_offset_hours", "widget": "number",
                             "value_type": "float", "default": 9, "required": False, "hint": "한국은 9"},
                            {"label": "개인 도메인 주소 (선택)", "name": "base_url", "widget": "string",
                             "required": False, "hint": "예) https://blog.example.com/ — 없으면 비워 두세요."},
                            {"label": "검색엔진 소유 확인 코드", "name": "verification", "widget": "object",
                             "required": False, "fields": [
                                 {"label": "Google", "name": "google", "widget": "string", "required": False},
                                 {"label": "네이버", "name": "naver", "widget": "string", "required": False},
                                 {"label": "Bing", "name": "bing", "widget": "string", "required": False},
                             ]},
                        ],
                    },
                ],
            },
        ],
    }
    return ("# 자동 생성 파일입니다. 수정은 build.py 의 render_admin_config 에서 하세요.\n"
            + yaml.safe_dump(config, allow_unicode=True, sort_keys=False))


# ---------------------------------------------------------------- 빌드

def write(rel: str, content: str) -> None:
    target = OUT_DIR / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def build(site: Site, include_drafts: bool) -> None:
    posts = [load_doc(f, site, "post") for f in sorted(POSTS_DIR.glob("*.md"))]
    posts = [p for p in posts if include_drafts or not p.draft]
    posts.sort(key=lambda p: p.date, reverse=True)
    pages = [load_doc(f, site, "page") for f in sorted(PAGES_DIR.glob("*.md"))] if PAGES_DIR.exists() else []

    seen: dict[str, str] = {}
    for d in posts + pages:
        if d.path in seen:
            sys.exit(f"[오류] 주소가 겹칩니다: {d.path} ('{seen[d.path]}', '{d.title}'). slug 를 바꿔 주세요.")
        seen[d.path] = d.title

    tags: dict[str, list[Doc]] = {}
    for p in posts:
        for t in p.tags:
            tags.setdefault(t, []).append(p)
    # categories.yml 에 적힌 순서대로, 글이 있는 카테고리만
    cats: dict[str, list[Doc]] = {c: [p for p in posts if p.category == c] for c in site.categories}
    cats = {c: ps for c, ps in cats.items() if ps}
    site.cat_counts = {c: len(ps) for c, ps in cats.items()}
    site.post_total = len(posts)

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    shutil.copytree(STATIC_DIR, OUT_DIR / "assets")
    write("assets/code.css", HtmlFormatter(style="github-dark").get_style_defs(".highlight") + "\n")

    for i, p in enumerate(posts):
        newer = posts[i - 1] if i > 0 else None
        older = posts[i + 1] if i + 1 < len(posts) else None
        write(p.path + "index.html", render_post(site, p, older, newer))
        write(p.path + "index.md", raw_markdown(site, p))
    for d in pages:
        write(d.path + "index.html", render_page(site, d))
        write(d.path + "index.md", raw_markdown(site, d))
    for t, ps in tags.items():
        write(f"tags/{t}/index.html", render_tag(site, t, ps))

    for c, ps in cats.items():
        write(f"categories/{c}/index.html", render_category(site, c, ps, cats, len(posts)))

    write("index.html", render_index(site, posts, cats))
    write("categories/index.html", render_category_index(site, cats))
    write("tags/index.html", render_tag_index(site, tags))
    write("404.html", render_404(site))
    write("sitemap.xml", render_sitemap(site, posts, pages, tags, cats))
    write("robots.txt", render_robots(site))
    write("feed.xml", render_feed(site, posts))
    write("llms.txt", render_llms(site, posts, pages, cats))
    write("admin/index.html", ADMIN_HTML)
    write("admin/config.yml", render_admin_config(site))
    write(".nojekyll", "")

    print(f"빌드 완료: 글 {len(posts)}개, 페이지 {len(pages)}개, 카테고리 {len(cats)}개, 태그 {len(tags)}개 → {OUT_DIR}")
    if not site.repo:
        print("[안내] 저장소 이름을 몰라 관리자 화면(/admin)의 저장 기능은 배포된 사이트에서만 동작합니다.")
    print(f"사이트 주소: {site.base_url}")


def main() -> None:
    ap = argparse.ArgumentParser(description="정적 블로그 빌드")
    ap.add_argument("--base-url", help="사이트 주소. 예) https://user.github.io/")
    ap.add_argument("--drafts", action="store_true", help="draft: true 인 글도 포함")
    ap.add_argument("--serve", action="store_true", help="빌드 후 로컬 서버 실행")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()

    base = args.base_url
    if args.serve:
        base = f"http://localhost:{args.port}/"
    build(load_site(base), args.drafts or args.serve)

    if args.serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT_DIR))
        print(f"미리보기: http://localhost:{args.port}  (종료: Ctrl+C)")
        with http.server.ThreadingHTTPServer(("", args.port), handler) as server:
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
