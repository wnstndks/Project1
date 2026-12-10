# 커밋 전 관문: 리드가 손으로 하던 점검을 한 번에 돌린다. 하나라도 실패하면 마지막 표에 보이고 exit 1.
# 사용: 프로젝트 루트에서
#   .\scripts\precommit.ps1                 전부(날짜를 옮긴 전체 테스트 포함, 10분 안팎)
#   .\scripts\precommit.ps1 -Quick          날짜를 옮긴 전체 테스트(shifted_clock)만 건너뜀
#   .\scripts\precommit.ps1 -SkipBackend    백엔드 단계(pytest·ruff·shifted_clock) 건너뜀
#   .\scripts\precommit.ps1 -SkipFrontend   프론트 단계(tsc·vitest·oxlint·build·gen:api) 건너뜀
#   .\scripts\precommit.ps1 -Screens        화면 자동 점검도 돌림(5173 개발 서버가 떠 있어야 함)
# 순서: 1 저장소 위생(금지 파일·루트의 새 파일·docs/dev/ISSUES.md 절 구조) → 2 실제 보유 티커·비밀 형태 → 3 백엔드 → 4 프론트 → 5 화면(-Screens).
# 검사 로직(1·2단계)은 backend/scripts/precommit_scan.py(표준 라이브러리만)에 있다. 걸린 곳은
# 파일:줄만 찍고 티커·비밀 글자는 찍지 않는다. 실제 장부는 읽기 전용으로만 연다.
# 로그·화면 캡처는 저장소 밖(시스템 임시 폴더)에만 쓴다. 저장소 파일은 gen:api가 스키마를 다시
# 만들 때만 바뀐다(바뀌었으면 스키마 갱신이 빠졌다는 뜻이라 실패로 표시하고, 바뀐 파일을 커밋에 넣는다).
# uv 호출은 `py -3.11 -m uv`(셸 VIRTUAL_ENV 때문에 `py -m uv`가 실패하는 환경, ISSUE-032).
param(
    [switch]$Quick,
    [switch]$SkipBackend,
    [switch]$SkipFrontend,
    [switch]$Screens
)
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$logDir = Join-Path ([IO.Path]::GetTempPath()) "asset-manager-precommit-$stamp"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'
$env:NO_COLOR = '1'
$env:FORCE_COLOR = '0'

$results = New-Object System.Collections.ArrayList

function Add-Result {
    param([string]$Step, [string]$Status, [double]$Seconds, [string]$Detail, [string]$Log)
    [void]$results.Add([pscustomobject]@{
        '단계' = $Step
        '결과' = $Status
        '시간(초)' = [math]::Round($Seconds, 1)
        '핵심' = $Detail
        'Log' = $Log
    })
}

# 명령 한 줄을 cmd로 돌려 표준 출력·오류를 로그 파일 하나에 받는다(PowerShell 5.1의 stderr 감싸기를 피함).
function Invoke-Logged {
    param([string]$Dir, [string]$CommandLine, [string]$LogName)
    $log = Join-Path $logDir $LogName
    Push-Location $Dir
    try {
        cmd /c "$CommandLine > `"$log`" 2>&1"
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    return @{ Code = $code; Log = $log }
}

function Read-Log {
    param([string]$Log)
    if (Test-Path $Log) {
        # ANSI 색 코드가 남아 있으면 지운다.
        return (Get-Content -Path $Log -Encoding UTF8) | ForEach-Object { $_ -replace "\x1b\[[0-9;]*[A-Za-z]", '' }
    }
    return @()
}

function Find-LastMatch {
    param([string[]]$Lines, [string]$Pattern)
    $hit = $Lines | Where-Object { $_ -match $Pattern } | Select-Object -Last 1
    if ($hit) { return $hit.Trim() }
    return ''
}

# 한 단계를 돌리고 결과 행을 남긴다. $Key는 로그 줄 배열을 받아 핵심 숫자 문장을 돌려준다.
function Invoke-Step {
    param([string]$Step, [string]$Dir, [string]$CommandLine, [string]$LogName, [scriptblock]$Key)
    Write-Host ""
    Write-Host "== $Step" -ForegroundColor Cyan
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $run = Invoke-Logged -Dir $Dir -CommandLine $CommandLine -LogName $LogName
    $watch.Stop()
    $lines = @(Read-Log $run.Log)
    $detail = ''
    if ($Key) { $detail = & $Key $lines }
    if (-not $detail) { $detail = "exit $($run.Code)" }
    $status = '통과'
    if ($run.Code -ne 0) {
        $status = '실패'
        Write-Host "  실패(exit $($run.Code)). 로그 끝부분:" -ForegroundColor Yellow
        $lines | Select-Object -Last 15 | ForEach-Object { Write-Host "    $_" }
    }
    Write-Host "  $status · $detail · $([math]::Round($watch.Elapsed.TotalSeconds, 1))초"
    Add-Result -Step $Step -Status $status -Seconds $watch.Elapsed.TotalSeconds -Detail $detail -Log $run.Log
}

function Add-Skipped {
    param([string]$Step, [string]$Why)
    Add-Result -Step $Step -Status '건너뜀' -Seconds 0 -Detail $Why -Log ''
}

$scanKey = {
    param($lines)
    $line = Find-LastMatch $lines '^RESULT '
    return ($line -replace '^RESULT (ok|fail) ', '')
}

# --- 1·2: 저장소 위생, 실제 보유 티커·비밀 형태 -------------------------------------------------
foreach ($cmd in @('hygiene', 'leaks')) {
    $name = '1 저장소 위생'
    if ($cmd -eq 'leaks') { $name = '2 보유 티커·비밀 형태' }
    Invoke-Step -Step $name -Dir $root -LogName "scan-$cmd.log" -Key $scanKey `
        -CommandLine "py -3.11 backend\scripts\precommit_scan.py $cmd --repo `"$root`""
    # 걸린 곳(파일:줄)은 화면에도 보인다. 로그에도 티커·비밀 글자는 없다.
    $last = $results[$results.Count - 1]
    Read-Log $last.Log | Where-Object { $_ -notmatch '^RESULT ' } | ForEach-Object { Write-Host "    $_" }
}

# --- 3: 백엔드 ---------------------------------------------------------------------------------
if ($SkipBackend) {
    Add-Skipped '3 백엔드' '-SkipBackend'
} else {
    $pytestTmp = Join-Path $logDir 'pytest-tmp'
    Invoke-Step -Step '3a pytest' -Dir $backend -LogName 'pytest.log' `
        -CommandLine "py -3.11 -m uv run pytest -o addopts= -q -p no:cacheprovider --basetemp `"$pytestTmp`"" `
        -Key { param($l) Find-LastMatch $l '\d+ (passed|failed|errors?)' }
    Invoke-Step -Step '3b ruff check' -Dir $backend -LogName 'ruff-check.log' `
        -CommandLine 'py -3.11 -m uv run ruff check .' `
        -Key { param($l) Find-LastMatch $l '(All checks passed|Found \d+ error)' }
    Invoke-Step -Step '3c ruff format' -Dir $backend -LogName 'ruff-format.log' `
        -CommandLine 'py -3.11 -m uv run ruff format --check .' `
        -Key { param($l) Find-LastMatch $l '(already formatted|would be reformatted)' }
    if ($Quick) {
        Add-Skipped '3d shifted_clock' '-Quick'
    } else {
        Invoke-Step -Step '3d shifted_clock' -Dir $backend -LogName 'shifted-clock.log' `
            -CommandLine 'py -3.11 -m uv run python -m tests.shifted_clock' `
            -Key { param($l) ($l | Where-Object { $_ -match '\d+ (passed|failed)' } | ForEach-Object { $_.Trim() }) -join ' / ' }
    }
}

# --- 4: 프론트 ---------------------------------------------------------------------------------
if ($SkipFrontend) {
    Add-Skipped '4 프론트' '-SkipFrontend'
} else {
    Invoke-Step -Step '4a tsc -b' -Dir $frontend -LogName 'tsc.log' -CommandLine 'npx tsc -b' `
        -Key { param($l) $n = @($l | Where-Object { $_ -match 'error TS\d+' }).Count; "타입 오류 ${n}개" }
    Invoke-Step -Step '4b vitest' -Dir $frontend -LogName 'vitest.log' -CommandLine 'npx vitest run' `
        -Key { param($l) Find-LastMatch $l '^\s*Tests\s+' }
    Invoke-Step -Step '4c oxlint' -Dir $frontend -LogName 'oxlint.log' -CommandLine 'npx oxlint' `
        -Key { param($l) Find-LastMatch $l 'Found \d+ warning' }
    Invoke-Step -Step '4d build' -Dir $frontend -LogName 'build.log' -CommandLine 'npm run build' `
        -Key { param($l) Find-LastMatch $l 'built in' }

    # gen:api는 스키마 파일을 다시 쓴다. 돌리기 전과 뒤의 내용이 다르면 스키마 갱신이 빠진 것이다.
    # (git diff로 보면 이미 갱신해 둔 커밋 예정 변경까지 실패로 잡히므로 전후 해시를 비교한다.)
    $apiDir = Join-Path $frontend 'src\api'
    $before = @{}
    Get-ChildItem -Path $apiDir -File | ForEach-Object { $before[$_.Name] = (Get-FileHash $_.FullName -Algorithm SHA256).Hash }
    Invoke-Step -Step '4e gen:api' -Dir $frontend -LogName 'gen-api.log' -CommandLine 'npm run gen:api' -Key $null
    $changed = @()
    Get-ChildItem -Path $apiDir -File | ForEach-Object {
        $h = (Get-FileHash $_.FullName -Algorithm SHA256).Hash
        if (-not $before.ContainsKey($_.Name) -or $before[$_.Name] -ne $h) { $changed += $_.Name }
    }
    $gen = $results[$results.Count - 1]
    if ($gen.'결과' -eq '통과') {
        if ($changed.Count -gt 0) {
            $gen.'결과' = '실패'
            $gen.'핵심' = "스키마 갱신 누락: $($changed -join ', ') 가 바뀜(바뀐 파일을 커밋에 넣는다)"
        } else {
            $gen.'핵심' = '스키마 파일 변화 없음'
        }
    }
}

# --- 5: 화면 -----------------------------------------------------------------------------------
if ($Screens) {
    $listening = $null
    try { $listening = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction Stop | Select-Object -First 1 } catch { $listening = $null }
    if ($listening) {
        $shots = Join-Path $logDir 'screens'
        Invoke-Step -Step '5 화면 점검' -Dir $frontend -LogName 'screens.log' `
            -CommandLine "node scripts/screen-check.mjs `"$shots`"" `
            -Key { param($l) Find-LastMatch $l 'page x width checks' }
    } else {
        Add-Result -Step '5 화면 점검' -Status '실패' -Seconds 0 -Detail '5173 개발 서버가 떠 있지 않음(npm run dev 뒤 다시)' -Log ''
    }
} else {
    Add-Skipped '5 화면 점검' '-Screens 없음'
}

# --- 요약 --------------------------------------------------------------------------------------
Write-Host ""
Write-Host "== 요약 (로그: $logDir)" -ForegroundColor Cyan
$results | Select-Object '단계', '결과', '시간(초)', '핵심' | Format-Table -AutoSize -Wrap | Out-String -Width 220 | Write-Host
$failed = @($results | Where-Object { $_.'결과' -eq '실패' })
if ($failed.Count -gt 0) {
    Write-Host "실패 $($failed.Count)개: $(($failed | ForEach-Object { $_.'단계' }) -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host '모든 단계 통과(건너뛴 단계는 표의 "건너뜀"을 확인).' -ForegroundColor Green
exit 0
