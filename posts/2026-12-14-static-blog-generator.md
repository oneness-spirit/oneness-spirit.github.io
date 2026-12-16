---
title: Python으로 정적 블로그 생성기 만들기
date: 2026-12-14
slug: static-blog-generator
category: dev
description: 마크다운을 HTML로 바꾸고 sitemap과 RSS까지 만드는 이 블로그의 구조를 정리했습니다.
tags: [python, 블로그, 정적사이트]
---

이 블로그는 `build.py` 파일 하나로 만들어집니다. 마크다운 글을 읽어서 완성된 HTML 페이지를 만드는 정적 사이트 생성기입니다.

## 왜 정적 사이트인가

글 내용이 HTML에 처음부터 들어 있어서 JavaScript를 실행하지 않는 검색엔진·AI 크롤러도 글을 그대로 읽을 수 있습니다.

## 만들어지는 것

| 파일 | 역할 |
| --- | --- |
| `index.html` | 글 목록 |
| `categories/` | 카테고리별 목록 |
| `sitemap.xml` | 검색엔진용 주소 목록 |
| `feed.xml` | RSS |
| `llms.txt` | AI용 글 목록 |

```python
def build(site, include_drafts):
    posts = load_posts()
    write_pages(posts)
    write_sitemap(posts)
```
