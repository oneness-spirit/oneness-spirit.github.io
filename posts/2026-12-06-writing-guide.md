---
title: 이 블로그에 글 쓰는 법
date: 2026-12-06 21:00:00
slug: writing-guide
description: 새 글 파일을 만드는 방법과 front matter, 마크다운 문법을 정리한 안내서입니다.
category: guide
tags: [블로그, 가이드, 마크다운]
---

## 가장 쉬운 방법: 관리자 화면

블로그 주소 뒤에 `/admin/`을 붙여 접속하면 워드처럼 글을 쓸 수 있는 편집기가 열립니다. 저장하면 GitHub 저장소에 마크다운 파일로 커밋되고, 1~2분 뒤 블로그에 반영됩니다. 카테고리 추가·수정은 **설정 → 카테고리 관리**에서 합니다.

## 직접 파일로 쓰는 방법

새 글은 `posts/` 폴더에 마크다운 파일을 하나 추가하면 됩니다.

### 파일 이름

`2026-12-07-my-first-post.md`처럼 **날짜-영문주소.md** 형식을 추천합니다. 날짜 부분은 빠지고 `my-first-post`가 글 주소가 됩니다.

### 맨 위 정보 (front matter)

```yaml
---
title: 글 제목
date: 2026-12-07
description: 검색 결과에 보일 한두 문장 요약
category: dev         # categories.yml 의 slug
tags: [태그1, 태그2]
slug: my-first-post   # 선택: 주소를 직접 지정
updated: 2026-12-10   # 선택: 수정한 날짜
draft: true           # 선택: 공개하지 않을 때
---
```

`description`은 꼭 써 주세요. 검색 결과와 AI 요약에 그대로 쓰이는 경우가 많습니다.

## 자주 쓰는 문법

| 쓰는 법 | 결과 |
| --- | --- |
| `**굵게**` | **굵게** |
| `*기울임*` | *기울임* |
| `` `코드` `` | `코드` |
| `[링크](https://example.com)` | [링크](https://example.com) |

### 코드 블록

언어 이름을 적으면 색이 입혀집니다.

```python
def greet(name: str) -> str:
    return f"안녕하세요, {name}님!"

print(greet("방문자"))
```

### 이미지

`static/` 폴더에 넣은 이미지는 `/assets/파일이름`으로 불러옵니다.

```markdown
![이미지 설명](/assets/photo.png)
```

이미지 설명(대체 텍스트)은 검색엔진과 AI가 이미지를 이해하는 데 쓰이니 꼭 적어 주세요.[^1]

[^1]: 저장소 이름이 `아이디.github.io`가 아니어서 주소가 `/저장소이름/`으로 시작해도, `/`로 시작하는 경로는 빌드할 때 자동으로 맞춰집니다.
