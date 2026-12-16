# 내 블로그

GitHub에 올려 두면 무료로 운영되는 독립형 블로그입니다.
글쓰기와 설정은 모두 **관리자 화면**(`블로그주소/admin/`)에서 하고, 파일을 직접 고칠 일은 없습니다.

- 검색엔진(Google, 네이버, Bing)과 AI 크롤러가 읽을 수 있도록 sitemap, robots.txt, RSS, 구조화 데이터가 자동으로 만들어집니다.
- 글은 마크다운(.md) 파일로 저장소에 남습니다.

---

## 처음 한 번만 하는 설정 (약 10분)

### 1. 저장소 만들기

1. [github.com](https://github.com)에 로그인 → 오른쪽 위 **+** → **New repository**
2. Repository name: `내아이디.github.io`
   - 이렇게 지으면 블로그 주소가 `https://내아이디.github.io/`가 됩니다.
   - 다른 이름(예: `blog`)이면 `https://내아이디.github.io/blog/`가 됩니다.
3. **Public** 선택 → **Create repository**

### 2. 파일 올리기

1. 받은 압축 파일을 풉니다.
2. 새 저장소 화면에서 **uploading an existing file** 링크(또는 **Add file → Upload files**)를 누릅니다.
3. `blog` 폴더 **안에 있는 것 전부**를 끌어다 놓습니다.
   - `.github` 폴더가 꼭 포함돼야 합니다. Mac은 Finder에서 `Cmd + Shift + .`을 누르면 숨은 폴더가 보입니다.
4. 맨 아래 **Commit changes**를 누릅니다.
5. 저장소 첫 화면에 `.github`, `posts`, `build.py` 등이 보이면 성공입니다.

### 3. 자동 배포 켜기

1. 저장소의 **Settings → Pages**
2. **Build and deployment → Source**를 **GitHub Actions**로 바꿉니다.
3. 저장소 위쪽 **Actions** 탭 → 왼쪽 **Deploy blog** → 오른쪽 **Run workflow** → **Run workflow**
4. 1~2분 뒤 초록색 체크가 뜨면 블로그 주소로 접속해 봅니다.

### 4. 관리자 화면 로그인용 토큰 만들기

관리자 화면은 GitHub 토큰으로 로그인합니다. 토큰은 비밀번호와 같으니 다른 사람에게 보여 주지 마세요.

1. GitHub 오른쪽 위 프로필 사진 → **Settings** → 맨 아래 **Developer settings**
2. **Personal access tokens → Fine-grained tokens → Generate new token**
3. 입력:
   - Token name: `blog-admin`
   - Expiration: 원하는 기간 (만료되면 같은 방법으로 새로 만들면 됩니다)
   - Repository access: **Only select repositories** → 블로그 저장소 선택
   - Permissions → Repository permissions → **Contents: Read and write**
4. **Generate token** → 나온 토큰을 복사해 둡니다.

### 5. 관리자 화면 들어가기

1. `https://내아이디.github.io/admin/` 접속
2. **액세스 토큰으로 로그인**(Sign In Using Access Token) 선택 → 복사한 토큰 붙여 넣기
3. 화면이 영어로 보일 수 있지만, 메뉴와 입력 칸은 한국어로 되어 있습니다.

---

## 관리자 화면에서 할 수 있는 것

저장하면 1~2분 뒤 블로그에 반영됩니다.

### 글
글 쓰기·수정·삭제, 제목, 작성일, **카테고리**, 요약 설명, 태그, 글 주소, 초안(공개 안 함), 이미지 넣기.
요약 설명은 검색 결과와 AI 요약에 쓰이니 꼭 쓰는 것을 추천합니다.
들어 있는 예시 글 4개는 필요 없으면 지우세요.

### 페이지
소개 페이지 수정, 새 페이지 추가.

### 설정 → 카테고리 관리
카테고리 추가·삭제·이름 변경, 순서 바꾸기(끌어서 이동), 설명.
글이 없는 카테고리는 상단 메뉴에 나타나지 않고, 글이 생기면 자동으로 보입니다.

### 설정 → 블로그 정보

| 항목 | 설명 |
| --- | --- |
| 블로그 이름, 소개, 작성자, 작성자 링크 | 화면과 검색 결과에 표시 |
| 포인트 색상 | 링크와 선택된 카테고리 색 |
| 파비콘 | 브라우저 탭 아이콘 (이미지 올리기) |
| 상단 메뉴 | 메뉴 이름과 연결할 주소 |
| 크롤러 허용 | AI 학습 / AI 검색·답변 각각 켜고 끄기 (검색엔진은 항상 허용) |
| 언어, 시간대 | 기본: 한국어, 한국 시간 |
| 개인 도메인 주소 | 내 도메인을 쓸 때만 |
| 검색엔진 소유 확인 코드 | Google, 네이버, Bing |

---

## 검색엔진에 등록하기 (추천)

등록하면 검색 결과에 훨씬 빨리 나옵니다.

1. 각 사이트에 블로그 주소를 등록합니다.
   - [Google Search Console](https://search.google.com/search-console)
   - [네이버 서치어드바이저](https://searchadvisor.naver.com)
   - [Bing Webmaster Tools](https://www.bing.com/webmasters)
2. 소유 확인 방법으로 **HTML 태그**를 고르면 `<meta ... content="abc123...">` 같은 코드가 나옵니다.
   `content="..."` 안의 값만 복사해서 관리자 화면 **설정 → 블로그 정보 → 검색엔진 소유 확인 코드**에 붙여 넣고 저장합니다.
3. 1~2분 뒤 각 사이트에서 **확인**을 누릅니다.
4. 사이트맵 제출 메뉴에 `https://내아이디.github.io/sitemap.xml`을 입력합니다.

## 개인 도메인 쓰기 (선택)

1. 관리자 화면 **블로그 정보 → 개인 도메인 주소**에 `https://blog.example.com/` 입력 후 저장
2. 저장소 **Settings → Pages → Custom domain**에 `blog.example.com` 입력
3. 도메인을 산 곳에서 DNS 설정 (GitHub 안내: Settings → Pages 화면의 링크 참고)

## 문제가 생겼을 때

- **저장했는데 반영이 안 돼요** → 저장소 **Actions** 탭에서 빨간 X가 있는지 확인하세요. 눌러 보면 원인이 나옵니다.
- **관리자 화면 로그인이 안 돼요** → 토큰이 만료됐거나 권한(Contents: Read and write)이 빠졌는지 확인하세요.
