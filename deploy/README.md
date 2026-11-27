# deploy/ — 공개 데모 실행 메모

읽기 전용 **데모 인스턴스**를 이 PC의 Docker에서 띄우고 Cloudflare Tunnel로 공개하기 위한 파일이다(DECISIONS.md D-035). 전체 안내는 [`docs/DEPLOY.md`](../docs/DEPLOY.md)를 본다. 여기에는 파일 설명과 명령만 적는다.

## 파일

| 파일 | 역할 |
| --- | --- |
| `../Dockerfile` | 프론트 빌드(node) + 백엔드(python, uv) 단일 이미지. 비루트 사용자, 헬스체크 `GET /api/health`, torch·transformers·lightgbm·pytest·ruff 없음 |
| `../.dockerignore` | 빌드 컨텍스트 허용 목록. `.env`, `*.db*`, `backend/artifacts/`는 들어가지 않는다 |
| `../backend/scripts/entrypoint.sh` | `alembic upgrade head` → 데모 장부가 비어 있으면 `python -m seed.load` → uvicorn 워커 1개 |
| `docker-compose.yml` | `demo`(앱) + `tunnel`(quick) / `tunnel-named`(named). 호스트에는 `127.0.0.1:8010`만 연다 |
| `docker-compose.rooms.yml` | 친구 체험방. `room1`·`room2`(앱) + 방마다 `roomN-tunnel`(quick). 데모와 별개의 프로젝트(`asset-manager-rooms`)이고 호스트에는 `127.0.0.1:8011`·`8012`만 연다 |
| `.env.example` | `deploy/.env`로 복사해 채우는 값(터널 종류·토큰·호스트 이름). `deploy/.env`는 커밋되지 않는다 |

컨테이너가 볼 수 있는 것은 이미지(코드)와 데모 DB가 든 볼륨 `demo-data`뿐이다. 실제 장부(`backend/asset_manager.db`), `backend/.env`, `backend/artifacts/`는 복사도 마운트도 하지 않는다. `docker-compose.yml`에 `env_file`·호스트 경로 마운트를 추가하지 않는다.

## 가장 쉬운 방법

프로젝트 루트에서 `.\scripts\share-demo.ps1` 하나로 데모와 임시 주소(quick 터널)를 켜고 보낼 주소를 받는다. Docker Desktop이 켜져 있어야 한다.

| 명령 | 하는 일 |
| --- | --- |
| `.\scripts\share-demo.ps1` | `demo` + `tunnel`(quick)을 켜고 `https://....trycloudflare.com` 주소를 적어 준다. `deploy/.env`는 고치지 않는다(없으면 `.env.example`을 복사) |
| `.\scripts\share-demo.ps1 -Status` | 데모·터널이 켜져 있는지와 현재 주소 |
| `.\scripts\share-demo.ps1 -Stop` | `tunnel`만 멈춘다(공개 닫힘, `127.0.0.1:8010`은 그대로) |
| `.\scripts\share-demo.ps1 -Down` | 모두 내린다(데모 DB 볼륨은 남는다) |
| `.\scripts\share-demo.ps1 -Build` | 이미지를 다시 만들어 켠다(코드를 고친 뒤) |
| `.\scripts\share-demo.ps1 -SelfTest` | 로그에서 주소를 찾는 기능만 점검한다(Docker·네트워크 없이) |

`deploy/.env`에 `DEMO_HOSTNAME`(고정 주소)이 적혀 있으면 임시 주소로는 열리지 않으므로 스크립트가 켜지 않고 알려 준다. 아래는 같은 일을 손으로 하는 명령이다.

## 실행 (PowerShell, 이 폴더에서)

Docker Desktop을 먼저 켠다.

```powershell
cd deploy
Copy-Item .env.example .env        # 처음 한 번
docker compose up -d --build       # .env의 COMPOSE_PROFILES에 따라 터널까지 함께 뜬다
docker compose ps                  # demo가 healthy가 될 때까지 기다린다(첫 실행은 시세를 받느라 보통 1분 안)
docker compose logs -f demo
```

- **quick 터널**(기본, `COMPOSE_PROFILES=quick`): Cloudflare 계정이 필요 없다. 주소는 시작할 때마다 바뀌고 로그에 찍힌다.
  `docker compose logs tunnel` 에서 `https://....trycloudflare.com` 줄을 찾는다.
- **named 터널**(`COMPOSE_PROFILES=named`): Cloudflare Zero Trust에서 터널을 만들고 공개 호스트 이름의 서비스를 `http://demo:8000`으로 지정한 뒤, `.env`에 `TUNNEL_TOKEN`과 `DEMO_HOSTNAME`을 적는다. 토큰은 비밀값이다.
- **터널 없이**(`COMPOSE_PROFILES=` 비움): 이 PC의 `http://127.0.0.1:8010`에서만 열린다. 공개 전에 먼저 이렇게 확인한다.

멈춤과 초기화:

```powershell
docker compose --profile quick --profile named down       # 컨테이너 정지·삭제(데모 DB는 남음)
docker compose --profile quick --profile named down -v    # 데모 DB 볼륨까지 삭제(다음 시작 때 새로 seed)
```

## 확인

```powershell
# 로컬 헬스체크
Invoke-RestMethod http://127.0.0.1:8010/api/health

# 데모는 쓰기를 거부해야 한다(403이 출력되어야 한다, code=demo_read_only)
curl.exe -s -o NUL -w "%{http_code}" -X POST http://127.0.0.1:8010/api/transactions

# 이미지 안에 비밀·DB·모델 파일이 없는지 (아무것도 출력되지 않아야 한다. /root까지 보려고 root로 실행한다)
docker run --rm --user 0 --entrypoint sh asset-manager-demo:local -c "find /app /data /tmp /root /home \( -name '.env*' -o -name '*.db*' -o -name '*.sqlite*' -o -name 'artifacts' \) 2>/dev/null"

# 컨테이너에 호스트 경로가 마운트되지 않았는지
# (Mounts는 Type이 volume인 demo-data 하나, Tmpfs는 /tmp, 포트는 HostIp 127.0.0.1뿐이어야 한다)
docker inspect (docker compose ps -q demo) --format '{{json .Mounts}} {{json .HostConfig.Tmpfs}} {{json .HostConfig.PortBindings}}'
```

빌드 컨텍스트에 무엇이 실리는지 보려면 저장소 루트에서(`.env`, `*.db`, `artifacts`가 목록에 없어야 한다. 실행할 때마다 이름 없는 이미지가 하나 남으니 가끔 `docker image prune`으로 지운다):

```powershell
"FROM python:3.11.18-slim-bookworm`nCOPY . /ctx`nRUN find /ctx -type f | sort" | docker build --no-cache --progress=plain -f - .
```

## 첫 시작이 실패할 때

- **seed 실패**(네트워크 없음·시세 공급자 차단): 데모 장부의 거래 단가는 실제 시세에서 받는다. 받지 못하면 합성 시세로 바꾸지 않고, 빈 데모도 띄우지 않는다. 로그에 이유를 남기고 5분 뒤 종료하며 재시작 정책이 다시 시도한다. 빈 장부로라도 띄우려면 `.env`에 `DEMO_SEED_ON_FAILURE=continue`.
- **`AM_ENV=production needs either AM_DEMO_MODE ...`**: 이미지를 compose 없이 그냥 실행한 경우다. 설정 없이 뜨지 않는 것이 정상이다.
- **주소 범위 겹침**(`Pool overlaps`): `.env`에 `DEMO_SUBNET_PREFIX=172.30.36`처럼 다른 값을 준다.
- **400 Invalid host header**: 접속한 호스트 이름이 `AM_ALLOWED_HOSTS`에 없다. named 터널이면 `DEMO_HOSTNAME`을 확인한다.

## 친구 체험방

친구 한두 명이 **자기 보유 종목을 직접 넣어 볼 수 있는 방**이다. 데모(보기 전용, 예시 데이터)와 다르고 내 실제 앱과도 다르다. 방마다 컨테이너 하나, 빈 장부가 든 볼륨 하나, 비밀번호 하나, 임시 링크 하나가 따로 있다. 내 실제 장부·`backend/.env`·모델 파일은 데모와 마찬가지로 방 안에 없다. 데모용 파일(`docker-compose.yml`, `share-demo.ps1`)과는 서로 영향을 주지 않는다.

프로젝트 루트에서(`-Room`은 1 또는 2, 생략하면 1):

| 명령 | 하는 일 |
| --- | --- |
| `.\scripts\share-room.ps1 -Room 1 -SetPassword` | 방 1의 비밀번호를 정한다. 직접 두 번 입력한다(12자 이상). `deploy/.env`에는 비밀번호가 아니라 변환된 값 두 줄만 들어가고, 화면에는 찍히지 않는다 |
| `.\scripts\share-room.ps1 -Room 1` | 방 1을 켜고, 준비된 것을 확인한 뒤 임시 링크를 열어 주소를 적어 준다. 비밀번호가 없으면 켜지 않고 위 명령을 알려 준다 |
| `.\scripts\share-room.ps1 -Room 1 -Status` | 방·링크가 켜져 있는지와 현재 링크 |
| `.\scripts\share-room.ps1 -Room 1 -Stop` | 링크만 닫는다(방은 `127.0.0.1:8011`에서 그대로) |
| `.\scripts\share-room.ps1 -Room 1 -Down` | 방까지 끈다(친구가 넣은 내용은 볼륨에 남는다) |
| `.\scripts\share-room.ps1 -Room 1 -Reset` | 그 방의 내용을 지운다. 방 이름(`room1`)을 입력해야 지워진다. 다른 방·데모는 그대로 |
| `.\scripts\share-room.ps1 -Room 1 -Build` | 이미지를 다시 만들어 켠다(코드를 고친 뒤) |
| `.\scripts\share-room.ps1 -SelfTest` | 주소 찾기와 설정 줄 바꾸기만 점검한다(Docker·네트워크 없이) |

알아 둘 것:

- **링크와 비밀번호는 따로 보낸다.** 링크만으로는 로그인 화면까지만 열린다. 비밀번호를 5번 틀리면 15분 동안 잠기고, 로그인은 하루 동안 유지된다(`ROOM_SESSION_TTL_HOURS`).
- 친구가 넣은 내용은 이 PC의 Docker 볼륨(`asset-manager-room1-data`)에 저장된다. 링크는 켤 때마다 바뀌고, 이 PC와 Docker가 켜져 있는 동안에만 열린다.
- 스크린샷 읽기는 이 PC의 로컬 모델(Ollama, `host.docker.internal:11434`)을 쓴다. Ollama가 꺼져 있으면 스크린샷 읽기만 안 되고 직접 입력은 된다. 방에는 유료 API 키를 넣지 않는다.
- 방에서는 예측 모델 학습이 막혀 있다(`POST /api/forecasts/train`, `POST /api/predictions/{symbol}/train` → 403 `guest_room_not_allowed`). 내 PC의 CPU를 몇 분씩 쓰는 일이라서다. 그 밖의 저장·수정은 모두 된다.
- 비밀번호를 바꾸려면 `-SetPassword`를 다시 실행하고 방을 다시 켠다. 그때 열려 있던 로그인은 모두 풀린다.
- 링크를 열어 둔 동안에는 내 실제 앱(8001번)에 로그인을 켜 둔다(`docs/DEPLOY.md`). 스크립트는 링크를 열기 전에 실제 앱이 로그인 없이 답하는지 물어보고, 그렇다면 경고 한 줄을 적는다(막지는 않고 실제 앱을 바꾸지도 않는다).
- `-Build` 없이 켜면 마지막으로 만든 이미지를 그대로 쓴다. 스크립트가 그 이미지를 만든 날짜를 적어 주므로, 코드를 고친 뒤라면 `-Build`를 붙인다. `share-demo.ps1`도 이 두 가지를 똑같이 안내한다.

손으로 할 때(이 폴더에서). **터널 서비스를 켜는 것이 곧 공개다.**

```powershell
cd deploy
docker compose -f docker-compose.rooms.yml --profile room1 up -d room1                 # 방 1만, 이 PC의 127.0.0.1:8011
docker compose -f docker-compose.rooms.yml --profile room1 --profile room1-link up -d room1 room1-tunnel   # + 임시 링크(공개)
docker logs asset-manager-rooms-room1-tunnel-1                                         # https://....trycloudflare.com 줄
docker compose -f docker-compose.rooms.yml --profile room1 --profile room1-link down   # 방 1과 링크 정지(내용은 남음, 방 2는 그대로)
docker volume rm asset-manager-room1-data                                              # 방 1의 내용 삭제
```

방 2가 켜져 있을 때 방 1을 내리면 `Network ... Resource is still in use`가 나오는데, 두 방이 같이 쓰는 네트워크를 남겨 둔다는 뜻이고 정상이다.

- Compose는 이 파일을 읽을 때 **두 방의 값을 모두** 요구한다. 방 2를 쓰지 않아도 손으로 실행하려면 `deploy/.env`에 `ROOM2_PASSWORD_HASH='not-set'`, `ROOM2_SESSION_SECRET='not-set'`처럼 동작하지 않는 값을 적어 둔다(그 값으로는 방 2가 뜨지 않는다). 스크립트는 이 일을 알아서 한다.
- 해시는 반드시 **작은따옴표** 안에 둔다. 따옴표가 없거나 큰따옴표면 Compose가 `$` 뒤를 변수로 읽어 값을 잘라 버리고, 방은 잘못된 해시라며 시작을 거부한다.
- `down -v`는 **`--profile`로 지정한 방의 내용만** 지운다. `--profile room1 --profile room1-link down -v`는 방 1의 컨테이너와 볼륨 `asset-manager-room1-data`를 지우고 방 2는 그대로 둔다. 프로필 없이 `docker compose -f docker-compose.rooms.yml down -v`만 치면 아무것도 지워지지 않는다(모든 서비스가 프로필 안에 있다). 어느 쪽이든 데모와 그 볼륨, `deploy/.env`의 비밀번호 줄은 건드리지 않는다.

확인:

```powershell
# 로그인 없이는 401, 방 표시는 guest_room=true
curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:8011/api/transactions
Invoke-RestMethod http://127.0.0.1:8011/api/auth/session

# 호스트 경로가 마운트되지 않았는지(Mounts는 볼륨 asset-manager-room1-data 하나, 포트는 127.0.0.1뿐)
docker inspect asset-manager-rooms-room1-1 --format '{{json .Mounts}} {{json .HostConfig.Tmpfs}} {{json .HostConfig.PortBindings}}'
```

## 실제 장부 백업 (터널과 무관)

```powershell
.\scripts\backup-db.ps1                                # → %USERPROFILE%\asset-manager-backups, 최근 14개 유지
.\scripts\backup-db.ps1 -DestDir D:\backups -Keep 30
```

서버가 켜져 있어도 된다(SQLite 온라인 백업, 무결성 검사 후 저장). 백업에는 실제 보유 내역이 들어 있으므로 저장소 안이나 컨테이너가 볼 수 있는 폴더에 두지 않는다.
