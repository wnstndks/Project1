# 데모를 임시 주소로 잠깐 공개해 다른 사람(폰 포함)에게 보여 준다.
# 공개되는 것은 예시 데이터로 도는 보기 전용 데모뿐이다(실제 장부는 컨테이너에 없다, docs/DEPLOY.md).
#
# 사용: 프로젝트 루트에서
#   .\scripts\share-demo.ps1            데모 + 임시 주소 터널을 켜고 주소를 알려 준다
#   .\scripts\share-demo.ps1 -Status    데모·터널이 켜져 있는지와 지금 주소
#   .\scripts\share-demo.ps1 -Stop      공개만 닫는다(이 PC의 http://127.0.0.1:8010 은 그대로)
#   .\scripts\share-demo.ps1 -Down      데모까지 모두 내린다(데모 데이터는 남는다)
#   .\scripts\share-demo.ps1 -Build     코드를 고친 뒤 이미지를 다시 만들어 켠다
#   .\scripts\share-demo.ps1 -SelfTest  주소 찾기 기능만 점검(Docker·네트워크 없이)
#
# 이 파일은 UTF-8(BOM 포함)로 저장한다. Windows PowerShell 5.1은 BOM이 없으면 한글을 깨뜨린다.
# deploy/.env 는 고치지 않는다(없을 때만 .env.example 을 복사). 내용을 화면에 찍지 않는다.
[CmdletBinding(DefaultParameterSetName = 'Start')]
param(
    [Parameter(ParameterSetName = 'Start')]
    [switch]$Build,
    [Parameter(ParameterSetName = 'Start')]
    [ValidateRange(10, 900)]
    [int]$WaitSeconds = 120,
    [Parameter(ParameterSetName = 'Stop', Mandatory = $true)]
    [switch]$Stop,
    [Parameter(ParameterSetName = 'Down', Mandatory = $true)]
    [switch]$Down,
    [Parameter(ParameterSetName = 'Status', Mandatory = $true)]
    [switch]$Status,
    [Parameter(ParameterSetName = 'SelfTest', Mandatory = $true)]
    [switch]$SelfTest
)

$root = Split-Path -Parent $PSScriptRoot
$deployDir = Join-Path $root 'deploy'
$envFile = Join-Path $deployDir '.env'
$envExample = Join-Path $deployDir '.env.example'

# deploy/docker-compose.yml 의 서비스·프로필 이름
$DemoService = 'demo'
$QuickService = 'tunnel'          # profile: quick
$NamedService = 'tunnel-named'    # profile: named
$AllProfiles = '--profile quick --profile named'
# 안내 문구에만 쓰는 값: 데모 이미지의 이름과, 내 실제 앱(개발 서버)의 주소
$ImageName = 'asset-manager-demo:local'
$RealAppAddress = 'http://127.0.0.1:8001'

# 임시 주소는 <단어-단어-...>.trycloudflare.com 이다. api./www. 는 Cloudflare 자체 주소라 뺀다.
$TunnelUrlPattern = 'https://(?!(?:api|www)\.)[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com'

$script:DockerExit = 0


function Get-TunnelUrl {
    # 로그 줄들에서 임시 주소를 찾는다. 여러 개면 마지막 것(가장 최근에 받은 주소)이다.
    param([string[]]$Lines)
    $found = $null
    $options = [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    foreach ($line in $Lines) {
        if ([string]::IsNullOrEmpty($line)) { continue }
        foreach ($match in [regex]::Matches($line, $TunnelUrlPattern, $options)) {
            $found = $match.Value.ToLowerInvariant()
        }
    }
    return $found
}


function Invoke-Docker {
    # docker 를 cmd 로 실행해 stderr 를 거기서 합친다. PowerShell 5.1 에서 네이티브 명령의
    # stderr 를 직접 돌리면 줄마다 오류 레코드가 된다. 종료 코드는 $script:DockerExit.
    param(
        [Parameter(Mandatory = $true)][string]$Arguments,
        [switch]$Show
    )
    if ($Show) {
        cmd /c "docker $Arguments 2>&1" | ForEach-Object { Write-Host "  $_" }
        $script:DockerExit = $LASTEXITCODE
        return
    }
    $lines = @(cmd /c "docker $Arguments 2>&1")
    $script:DockerExit = $LASTEXITCODE
    return $lines
}


function Test-DockerReady {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { return $false }
    $null = Invoke-Docker 'info --format {{.ServerVersion}}'
    return ($script:DockerExit -eq 0)
}


function Write-DockerNotReady {
    Write-Host 'Docker가 켜져 있지 않습니다.'
    Write-Host 'Docker Desktop을 실행하고, 트레이의 고래 아이콘이 멈출 때까지 기다린 뒤 다시 실행해 주세요.'
}


function Get-RunningServices {
    $lines = Invoke-Docker "compose $AllProfiles ps --status running --services"
    if ($script:DockerExit -ne 0) { return @() }
    return @($lines | ForEach-Object { "$_".Trim() } | Where-Object { $_ })
}


function Get-ContainerId {
    param([Parameter(Mandatory = $true)][string]$Service)
    $lines = Invoke-Docker "compose $AllProfiles ps -q $Service"
    if ($script:DockerExit -ne 0) { return $null }
    foreach ($line in $lines) {
        $text = "$line".Trim()
        if ($text -match '^[0-9a-f]{12,64}$') { return $text }
    }
    return $null
}


function Get-TunnelLogLines {
    # 터널 컨테이너가 마지막으로 시작된 뒤의 로그만 읽는다(예전 주소가 섞이지 않게).
    $id = Get-ContainerId $QuickService
    if (-not $id) { return @() }
    $since = ''
    $started = Invoke-Docker "inspect --format {{.State.StartedAt}} $id" | Select-Object -First 1
    if ($script:DockerExit -eq 0 -and "$started" -match '^\d{4}-\d{2}-\d{2}T\S+$') {
        $since = "--since $("$started".Trim()) "
    }
    $lines = Invoke-Docker "logs $since$id"
    if ($script:DockerExit -ne 0) { return @() }
    return $lines
}


function Wait-TunnelUrl {
    param([int]$TimeoutSeconds)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ($true) {
        $url = Get-TunnelUrl (Get-TunnelLogLines)
        if ($url) { return $url }
        if ((Get-Date) -ge $deadline) { return $null }
        Start-Sleep -Seconds 3
    }
}


function Get-LocalAddress {
    $default = 'http://127.0.0.1:8010'
    $line = Invoke-Docker "compose $AllProfiles port $DemoService 8000" | Select-Object -First 1
    if ($script:DockerExit -eq 0 -and "$line".Trim() -match '^\d{1,3}(\.\d{1,3}){3}:\d+$') {
        return "http://$("$line".Trim())"
    }
    return $default
}


function Get-FixedHostname {
    # 고정 주소(named 터널) 설정이 있는지만 본다. 값은 화면에 찍지 않는다.
    if ($env:DEMO_HOSTNAME) { return $env:DEMO_HOSTNAME.Trim() }
    if (-not (Test-Path -LiteralPath $envFile)) { return '' }
    $value = ''
    foreach ($line in [System.IO.File]::ReadAllLines($envFile)) {
        if ($line -match '^\s*DEMO_HOSTNAME\s*=(.*)$') {
            $value = ($Matches[1] -replace '\s+#.*$', '').Trim().Trim('"').Trim("'")
        }
    }
    return $value
}


function Test-RealAppOpen {
    # 내 실제 앱(8001번)이 지금 로그인 없이 답하는지 이 PC 안에서만 물어본다. 읽기만 하고
    # 아무것도 바꾸지 않는다. 꺼져 있거나 답이 없거나 다른 프로그램이면 $false.
    param([string]$Address = $RealAppAddress)
    try {
        $session = Invoke-RestMethod -Uri "$Address/api/auth/session" -TimeoutSec 3 -UseBasicParsing
        return ($session.auth_required -eq $false)
    }
    catch {
        return $false
    }
}


function Write-RealAppWarning {
    Write-Host '주의: 내 실제 앱(8001번)이 지금 로그인 없이 열려 있습니다.'
    Write-Host '      공개해 둔 동안에는 실제 앱에 로그인을 켜 두는 편이 안전합니다(docs\DEPLOY.md 의 "로그인").'
}


function ConvertTo-LocalBuildTime {
    # Docker 가 알려 주는 이미지 생성 시각(예: 2026-11-11T05:21:51.123456789Z)을 이 PC의
    # 시각으로 바꾼다. 읽을 수 없으면 빈 값.
    param([string]$Text)
    $pattern = '^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?(Z|[+-]\d{2}:\d{2})?$'
    if ("$Text".Trim() -notmatch $pattern) { return '' }
    $offset = $Matches[2]
    if (-not $offset -or $offset -eq 'Z') { $offset = '+00:00' }
    try {
        $moment = [DateTimeOffset]::ParseExact(
            $Matches[1] + $offset, "yyyy-MM-dd'T'HH:mm:sszzz", [System.Globalization.CultureInfo]::InvariantCulture)
        return $moment.ToLocalTime().ToString('yyyy-MM-dd HH:mm')
    }
    catch {
        return ''
    }
}


function Get-ImageBuiltAt {
    # 지금 있는 이미지를 만든 때. 이미지가 없으면 빈 값.
    $created = Invoke-Docker "image inspect --format {{.Created}} $ImageName" | Select-Object -First 1
    if ($script:DockerExit -ne 0) { return '' }
    return (ConvertTo-LocalBuildTime "$created")
}


function Write-ShareNotes {
    Write-Host '- 보이는 것은 예시 데이터뿐이고 보기만 됩니다(저장·수정은 막혀 있습니다).'
    Write-Host '- 이 주소를 아는 사람은 누구나 열 수 있습니다. 보여 줄 사람에게만 보내세요.'
    Write-Host '- 주소는 켤 때마다 바뀝니다. 폰에서도 같은 주소로 열립니다.'
    Write-Host '- 이 PC와 Docker가 켜져 있는 동안에만 열립니다.'
    Write-Host '- 닫으려면:  .\scripts\share-demo.ps1 -Stop'
    Write-Host '- 공개해 둔 동안에는 내 실제 앱(8001번)에 로그인을 켜 두세요(docs\DEPLOY.md).'
}


function Start-Share {
    if (-not (Test-DockerReady)) {
        Write-DockerNotReady
        return 1
    }
    if (-not (Test-Path -LiteralPath $envFile)) {
        if (-not (Test-Path -LiteralPath $envExample)) {
            Write-Host 'deploy\.env.example 파일을 찾지 못했습니다. 저장소가 온전한지 확인해 주세요.'
            return 1
        }
        Copy-Item -LiteralPath $envExample -Destination $envFile -ErrorAction Stop
        Write-Host 'deploy\.env 파일이 없어 기본값으로 만들었습니다.'
    }
    if (Get-FixedHostname) {
        Write-Host '고정 주소(DEMO_HOSTNAME)가 설정돼 있어 임시 주소로는 열리지 않습니다.'
        Write-Host '고정 주소를 쓰는 중이면 그 주소를 그대로 보내면 됩니다(docs\DEPLOY.md 3절).'
        Write-Host '임시 주소를 쓰려면 deploy\.env 의 DEMO_HOSTNAME 을 비운 뒤 다시 실행해 주세요.'
        return 1
    }

    Write-Host '데모와 임시 주소 터널을 켭니다. 처음이거나 다시 만들 때는 몇 분 걸릴 수 있습니다.'
    # 아래 두 가지는 안내만 한다. 켜고 끄는 동작은 바꾸지 않고, 실제 앱은 건드리지 않는다.
    if (-not $Build) {
        $builtAt = Get-ImageBuiltAt
        if ($builtAt) {
            Write-Host "이미지는 다시 만들지 않고, 마지막으로 만든 것($builtAt)을 그대로 켭니다."
            Write-Host '그 뒤에 코드를 고쳤다면 -Build 를 붙여 다시 실행해 주세요.'
        }
    }
    $realAppOpen = Test-RealAppOpen
    if ($realAppOpen) { Write-RealAppWarning }
    $upArgs = 'compose --profile quick up -d'
    if ($Build) { $upArgs = "$upArgs --build" }
    Invoke-Docker $upArgs -Show
    if ($script:DockerExit -ne 0) {
        Write-Host ''
        Write-Host '데모를 켜지 못했습니다. 위 메시지와 아래 명령의 로그를 확인해 주세요.'
        Write-Host '  cd deploy; docker compose logs --tail 50 demo'
        return 1
    }

    Write-Host "공개 주소를 기다리는 중입니다(최대 ${WaitSeconds}초)."
    $url = Wait-TunnelUrl $WaitSeconds
    if (-not $url) {
        Write-Host ''
        Write-Host '공개 주소를 아직 받지 못했습니다. 잠시 뒤 아래 명령으로 다시 확인해 주세요.'
        Write-Host '  .\scripts\share-demo.ps1 -Status'
        return 1
    }

    Write-Host ''
    Write-Host '공개 주소(이 줄을 보내면 됩니다. 처음 1~2분은 안 열릴 수 있습니다):'
    Write-Host ''
    Write-Host $url
    Write-Host ''
    try {
        Set-Clipboard -Value $url -ErrorAction Stop
        Write-Host '(주소를 클립보드에 복사했습니다.)'
    }
    catch {
        # 클립보드를 쓸 수 없는 창이면 그냥 넘어간다.
    }
    Write-ShareNotes
    if ($realAppOpen) {
        Write-Host ''
        Write-RealAppWarning
    }
    return 0
}


function Stop-Share {
    if (-not (Test-DockerReady)) {
        Write-Host 'Docker가 꺼져 있습니다. 공개 주소도 이미 닫혀 있습니다.'
        return 0
    }
    $running = Get-RunningServices
    if ($running -contains $QuickService) {
        Invoke-Docker "compose --profile quick stop $QuickService" -Show
        if ($script:DockerExit -ne 0) {
            Write-Host '터널을 멈추지 못했습니다. 위 메시지를 확인해 주세요.'
            return 1
        }
        Write-Host '공개 주소를 닫았습니다.'
    }
    else {
        Write-Host '임시 주소 터널은 켜져 있지 않습니다(공개 주소 없음).'
    }
    if ($running -contains $NamedService) {
        Write-Host '주의: 고정 주소 터널은 그대로 켜져 있습니다. 모두 내리려면 -Down 으로 실행해 주세요.'
    }
    if ($running -contains $DemoService) {
        Write-Host "이 PC에서는 계속 볼 수 있습니다: $(Get-LocalAddress)"
    }
    return 0
}


function Stop-Everything {
    if (-not (Test-DockerReady)) {
        Write-Host 'Docker가 꺼져 있습니다. 데모와 터널은 이미 내려가 있습니다.'
        return 0
    }
    Invoke-Docker "compose $AllProfiles down" -Show
    if ($script:DockerExit -ne 0) {
        Write-Host '데모를 내리지 못했습니다. 위 메시지를 확인해 주세요.'
        return 1
    }
    Write-Host '데모와 터널을 모두 내렸습니다(데모 데이터는 남아 있습니다).'
    return 0
}


function Show-Status {
    if (-not (Test-DockerReady)) {
        Write-DockerNotReady
        Write-Host '(Docker가 꺼져 있으면 데모와 터널도 꺼져 있습니다.)'
        return 1
    }
    $running = Get-RunningServices

    if ($running -contains $DemoService) {
        $state = '켜짐'
        $id = Get-ContainerId $DemoService
        if ($id) {
            $health = Invoke-Docker "inspect --format {{.State.Health.Status}} $id" | Select-Object -First 1
            if ($script:DockerExit -eq 0) {
                switch ("$health".Trim()) {
                    'healthy' { $state = '켜짐(준비 완료)' }
                    'starting' { $state = '켜짐(준비 중)' }
                    'unhealthy' { $state = '켜짐(응답 없음: cd deploy; docker compose logs demo 확인)' }
                }
            }
        }
        Write-Host "데모: $state - 이 PC에서 $(Get-LocalAddress)"
    }
    else {
        Write-Host '데모: 꺼짐'
    }

    if ($running -contains $QuickService) {
        $url = Get-TunnelUrl (Get-TunnelLogLines)
        if ($url) {
            Write-Host '임시 주소 터널: 켜짐 - 공개 주소:'
            Write-Host ''
            Write-Host $url
            Write-Host ''
        }
        else {
            Write-Host '임시 주소 터널: 켜짐 - 주소를 아직 받지 못했습니다(잠시 뒤 다시 확인).'
        }
    }
    else {
        Write-Host '임시 주소 터널: 꺼짐(공개 주소 없음)'
    }

    if ($running -contains $NamedService) {
        Write-Host '고정 주소 터널: 켜짐'
    }
    return 0
}


function Invoke-SelfTest {
    # Get-TunnelUrl 만 점검한다. Docker 도 네트워크도 쓰지 않는다. 주소는 지어낸 것이다.
    $cases = @(
        @{
            Name = 'cloudflared 안내 상자에서 주소를 찾는다'
            Lines = @(
                'tunnel-1  | 2026-11-17T05:12:38Z INF Requesting new quick Tunnel on trycloudflare.com...',
                'tunnel-1  | 2026-11-17T05:12:40Z INF +----------------------------------------------------+',
                'tunnel-1  | 2026-11-17T05:12:40Z INF |  Your quick Tunnel has been created! Visit it at:  |',
                'tunnel-1  | 2026-11-17T05:12:40Z INF |  https://aaa-bbb-ccc-ddd.trycloudflare.com         |',
                'tunnel-1  | 2026-11-17T05:12:40Z INF +----------------------------------------------------+'
            )
            Expected = 'https://aaa-bbb-ccc-ddd.trycloudflare.com'
        },
        @{
            Name = '아직 주소가 없으면 빈 값'
            Lines = @(
                '2026-11-17T05:12:38Z INF Requesting new quick Tunnel on trycloudflare.com...',
                '2026-11-17T05:12:39Z INF Version 2026.10.7'
            )
            Expected = $null
        },
        @{
            Name = 'Cloudflare 자체 주소(api, www)는 공개 주소가 아니다'
            Lines = @(
                '2026-11-17T05:12:39Z ERR failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": context deadline exceeded',
                '2026-11-17T05:12:39Z INF see https://www.trycloudflare.com and https://www.cloudflare.com/website-terms/'
            )
            Expected = $null
        },
        @{
            Name = '주소가 여러 번 나오면 마지막 것'
            Lines = @(
                '2026-11-17T05:00:00Z INF |  https://old-old-old-old.trycloudflare.com  |',
                '2026-11-17T06:00:00Z INF |  https://new-new-new-new.trycloudflare.com  |'
            )
            Expected = 'https://new-new-new-new.trycloudflare.com'
        },
        @{
            Name = '대문자·뒤에 붙은 경로·색 코드가 있어도 주소만'
            Lines = @(
                ("{0}[32mINF{0}[0m Visit HTTPS://Aaa-Bbb-123.TryCloudflare.com/api/health now" -f [char]27)
            )
            Expected = 'https://aaa-bbb-123.trycloudflare.com'
        },
        @{
            Name = '고정 주소 터널 로그와 빈 줄에는 임시 주소가 없다'
            Lines = @(
                '',
                '2026-11-17T05:12:40Z INF Registered tunnel connection connIndex=0 location=icn01 protocol=quic',
                '2026-11-17T05:12:40Z INF Updated to new configuration config="{\"ingress\":[{\"hostname\":\"demo.example.com\"}]}"'
            )
            Expected = $null
        },
        @{
            Name = '로그가 하나도 없으면 빈 값'
            Lines = @()
            Expected = $null
        }
    )

    $failed = 0
    foreach ($case in $cases) {
        $actual = Get-TunnelUrl $case.Lines
        if ($actual -eq $case.Expected) {
            Write-Host "통과: $($case.Name)"
        }
        else {
            $failed++
            Write-Host "실패: $($case.Name) (기대 '$($case.Expected)', 실제 '$actual')"
        }
    }
    Write-Host ''
    if ($failed -eq 0) {
        Write-Host "자체 점검 통과: $($cases.Count)개"
        return 0
    }
    Write-Host "자체 점검 실패: $failed / $($cases.Count)개"
    return 1
}


# 각 함수의 마지막 출력이 종료 코드다(중간에 다른 값이 섞여도 마지막 것만 쓴다).
$result = @(1)
if ($SelfTest) {
    $result = @(Invoke-SelfTest)
}
else {
    # compose 가 deploy/docker-compose.yml 과 deploy/.env 를 읽도록 그 폴더에서 실행한다.
    Push-Location -LiteralPath $deployDir
    try {
        if ($Status) { $result = @(Show-Status) }
        elseif ($Stop) { $result = @(Stop-Share) }
        elseif ($Down) { $result = @(Stop-Everything) }
        else { $result = @(Start-Share) }
    }
    finally {
        Pop-Location
    }
}
$code = 1
if ($result.Count -gt 0 -and $result[-1] -is [int]) { $code = $result[-1] }
exit $code
