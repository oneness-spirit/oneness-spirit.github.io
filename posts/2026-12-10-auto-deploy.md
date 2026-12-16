---
title: GitHub Actions로 자동 배포 붙이기
date: 2026-12-10
slug: auto-deploy
category: dev
description: main 브랜치에 push하면 GitHub Pages에 자동으로 배포되도록 설정한 방법을 정리했습니다.
tags: [github, 배포]
---

이 블로그는 글을 저장(커밋)하면 1~2분 뒤 자동으로 사이트에 반영됩니다. 설정은 `.github/workflows/deploy.yml` 파일 하나입니다.

## 흐름

1. `main` 브랜치에 커밋이 올라옵니다.
2. GitHub Actions가 Python을 설치하고 `build.py`로 사이트를 만듭니다.
3. 만들어진 `_site` 폴더를 GitHub Pages에 배포합니다.

```yaml
on:
  push:
    branches: [main]
```

저장소 **Settings → Pages**에서 Source를 **GitHub Actions**로 바꿔 두기만 하면 됩니다.
