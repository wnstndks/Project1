# 친구 체험방: 친구 한 명이 자기 보유 종목을 직접 넣어 볼 수 있는 방을 하나 연다.
# 방은 보기 전용 데모도 아니고 내 실제 앱도 아니다. 빈 장부로 시작하고, 비밀번호로 잠겨 있고,
# 내 실제 장부·설정·모델 파일은 방 안에 없다(docs/DEPLOY.md "친구 체험방").
#
# 사용: 프로젝트 루트에서
#   .\scripts\share-room.ps1 -Room 1 -SetPassword   방 1의 비밀번호를 정한다(직접 두 번 입력, 12자 이상)
#   .\scripts\share-room.ps1 -Room 1                방 1과 임시 주소를 켜고 보낼 링크를 알려 준다
#   .\scripts\share-room.ps1 -Room 1 -Status        방·링크가 켜져 있는지와 지금 링크
#   .\scripts\share-room.ps1 -Room 1 -Stop          링크만 닫는다(방은 이 PC에서 계속 열림)
#   .\scripts\share-room.ps1 -Room 1 -Down          방까지 끈다(친구가 넣은 내용은 남는다)
#   .\scripts\share-room.ps1 -Room 1 -Reset         방의 내용을 지운다(방 이름을 입력해 확인)
#   .\scripts\share-room.ps1 -Room 1 -Build         코드를 고친 뒤 이미지를 다시 만들어 켠다
#   .\scripts\share-room.ps1 -SelfTest              주소 찾기·설정 줄 바꾸기만 점검(Docker·네트워크 없이)
# -Room 은 1 또는 2(기본 1). 방마다 장부·비밀번호·링크가 따로다.
#
# 이 파일은 UTF-8(BOM 포함)로 저장한다. Windows PowerShell 5.1은 BOM이 없으면 한글을 깨뜨린다.
# 비밀번호와 그 해시, 세션 값은 화면에 찍지 않는다. deploy/.env 에서는 그 방의 두 줄만 고친다.
[CmdletBinding(DefaultParameterSetName = 'Start')]
param(
    [ValidateSet(1, 2)]
    [int]$Room = 1,
    [Parameter(ParameterSetName = 'Start')]
    [switch]$Build,
    [Parameter(ParameterSetName = 'Start')]
    [ValidateRange(10, 900)]
    [int]$WaitSeconds = 180,
    [Parameter(ParameterSetName = 'SetPassword', Mandatory = $true)]
    [switch]$SetPassword,
    [Parameter(ParameterSetName = 'Stop', Mandatory = $true)]
    [switch]$Stop,
    [Parameter(ParameterSetName = 'Down', Mandatory = $true)]
    [switch]$Down,
    [Parameter(ParameterSetName = 'Status', Mandatory = $true)]
    [switch]$Status,
    [Parameter(ParameterSetName = 'Reset', Mandatory = $true)]
    [switch]$Reset,
    [Parameter(ParameterSetName = 'SelfTest', Mandatory = $true)]
    [switch]$SelfTest
)

$root = Split-Path -Parent $PSScriptRoot
$deployDir = Join-Path $root 'deploy'
$envFile = Join-Path $deployDir '.env'
$envExample = Join-Path $deployDir '.env.example'

# deploy/docker-compose.rooms.yml 의 이름들
$ComposeFile = 'docker-compose.rooms.yml'
$ProjectName = 'asset-manager-rooms'
$ImageName = 'asset-manager-demo:local'
# 내 실제 앱(개발 서버)의 주소. 링크를 열기 전에 로그인이 켜져 있는지 물어보기만 한다.
$RealAppAddress = 'http://127.0.0.1:8001'
$MinPasswordLength = 12
$MaxPasswordLength = 1024
# 켜지 않는 방의 자리 채움 값. 해시 모양이 아니라서 이 값으로는 방이 뜨지 않는다.
$Placeholder = 'not-set'

# 임시 주소는 <단어-단어-...>.trycloudflare.com 이다. api./www. 는 Cloudflare 자체 주소라 뺀다.
$TunnelUrlPattern = 'https://(?!(?:api|www)\.)[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com'
# python -m app.security.hash_password 가 내는 한 줄의 모양
$HashSearchPattern = 'scrypt\$\d{1,7}\$\d{1,2}\$\d{1,2}\$[A-Za-z0-9_\-+/=]{8,}\$[A-Za-z0-9_\-+/=]{16,}'
$HashPattern = '^' + $HashSearchPattern + '$'

$script:DockerExit = 0


function Get-RoomNames {
    # 방 번호에 딸린 이름들(서비스·프로필·볼륨·설정 키·기본 포트).
    param([Parameter(Mandatory = $true)][int]$Number)
    return @{
        Label        = "방 $Number"
        RoomService  = "room$Number"
        LinkService  = "room$Number-tunnel"
        RoomProfile  = "room$Number"
        LinkProfile  = "room$Number-link"
        Volume       = "asset-manager-room$Number-data"
        HashKey      = "ROOM${Number}_PASSWORD_HASH"
        SecretKey    = "ROOM${Number}_SESSION_SECRET"
        DefaultLocal = "http://127.0.0.1:$(8010 + $Number)"
    }
}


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


function Test-EnvValueSet {
    # 설정 줄들에 그 키의 값이 (비어 있지 않게) 적혀 있는지. 값 자체는 돌려주지 않는다.
    param([string[]]$Lines, [Parameter(Mandatory = $true)][string]$Key)
    $pattern = '^\s*' + [regex]::Escape($Key) + '\s*=(.*)$'
    $set = $false
    foreach ($line in $Lines) {
        if ($line -match $pattern) {
            $value = $Matches[1].Trim().Trim('"').Trim("'")
            $set = ($value.Length -gt 0)
        }
    }
    return $set
}


function Set-EnvLines {
    # 설정 줄들에서 주어진 키의 줄만 바꾼다. 있으면 그 자리에서 바꾸고(중복 줄은 지움),
    # 없으면 끝에 덧붙인다. 다른 줄(주석 포함)은 그대로 둔다. 값은 작은따옴표로 감싼다:
    # 해시의 $ 를 Compose 가 변수로 읽지 않게 하기 위해서다.
    param(
        [string[]]$Lines,
        [Parameter(Mandatory = $true)][System.Collections.Specialized.OrderedDictionary]$Values
    )
    $written = @{}
    $out = New-Object System.Collections.Generic.List[string]
    foreach ($line in $Lines) {
        $matched = $null
        foreach ($key in $Values.Keys) {
            if ($line -match ('^\s*' + [regex]::Escape($key) + '\s*=')) { $matched = $key }
        }
        if ($null -eq $matched) {
            $out.Add($line)
        }
        elseif (-not $written.ContainsKey($matched)) {
            $out.Add("$matched='$($Values[$matched])'")
            $written[$matched] = $true
        }
    }
    foreach ($key in $Values.Keys) {
        if (-not $written.ContainsKey($key)) {
            $out.Add("$key='$($Values[$key])'")
        }
    }
    return , $out.ToArray()
}


function Test-HashFormat {
    param([string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return $false }
    return ($Text -cmatch $HashPattern)
}


function New-SessionSecret {
    # 48바이트(= 글자 64개)의 무작위 값. 운영체제의 암호용 난수를 쓴다.
    $bytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}


function Read-EnvLines {
    # 파일의 줄들과, 그 파일이 쓰던 줄바꿈을 돌려준다.
    param([Parameter(Mandatory = $true)][string]$Path)
    $text = [System.IO.File]::ReadAllText($Path)
    $newline = "`n"
    if ($text.Contains("`r`n")) { $newline = "`r`n" }
    $body = $text -replace "`r`n", "`n"
    if ($body.EndsWith("`n")) { $body = $body.Substring(0, $body.Length - 1) }
    $lines = @()
    if ($body.Length -gt 0) { $lines = $body.Split("`n") }
    return @{ Lines = $lines; Newline = $newline }
}


function Write-EnvLines {
    # BOM 없는 UTF-8로, 원래 줄바꿈 그대로 쓴다.
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [string[]]$Lines,
        [string]$Newline = "`n"
    )
    $text = ($Lines -join $Newline) + $Newline
    [System.IO.File]::WriteAllText($Path, $text, (New-Object System.Text.UTF8Encoding($false)))
}


function Update-EnvFile {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][System.Collections.Specialized.OrderedDictionary]$Values
    )
    $current = Read-EnvLines $Path
    $lines = Set-EnvLines -Lines $current.Lines -Values $Values
    Write-EnvLines -Path $Path -Lines $lines -Newline $current.Newline
}


function ConvertTo-PlainText {
    param([Parameter(Mandatory = $true)][System.Security.SecureString]$Secure)
    $pointer = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try { return [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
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


function Get-Container {
    # 이 방의 컨테이너(꺼진 것 포함)를 Compose 이름표로 찾는다. deploy/.env 를 읽지 않으므로
    # 비밀번호가 아직 없어도 상태 확인·정지가 된다. 돌려주는 값: @{ Id; State } 또는 $null.
    param([Parameter(Mandatory = $true)][string]$Service)
    $filter = "--filter label=com.docker.compose.project=$ProjectName --filter label=com.docker.compose.service=$Service"
    $lines = Invoke-Docker "ps -a $filter --format {{.ID}}={{.State}}"
    if ($script:DockerExit -ne 0) { return $null }
    foreach ($line in $lines) {
        if ("$line".Trim() -match '^([0-9a-f]{12,64})=(\w+)$') {
            return @{ Id = $Matches[1]; State = $Matches[2] }
        }
    }
    return $null
}


function Get-Health {
    param([Parameter(Mandatory = $true)][string]$Id)
    $health = Invoke-Docker "inspect --format {{.State.Health.Status}} $Id" | Select-Object -First 1
    if ($script:DockerExit -ne 0) { return '' }
    return "$health".Trim()
}


function Get-LocalAddress {
    param([Parameter(Mandatory = $true)][hashtable]$Names, [string]$Id)
    if ($Id) {
        $line = Invoke-Docker "port $Id 8000" | Select-Object -First 1
        if ($script:DockerExit -eq 0 -and "$line".Trim() -match '^\d{1,3}(\.\d{1,3}){3}:\d+$') {
            return "http://$("$line".Trim())"
        }
    }
    return $Names.DefaultLocal
}


function Get-TunnelLogLines {
    # 링크 컨테이너가 마지막으로 시작된 뒤의 로그만 읽는다(예전 주소가 섞이지 않게).
    param([Parameter(Mandatory = $true)][string]$Id)
    $since = ''
    $started = Invoke-Docker "inspect --format {{.State.StartedAt}} $Id" | Select-Object -First 1
    if ($script:DockerExit -eq 0 -and "$started" -match '^\d{4}-\d{2}-\d{2}T\S+$') {
        $since = "--since $("$started".Trim()) "
    }
    $lines = Invoke-Docker "logs $since$Id"
    if ($script:DockerExit -ne 0) { return @() }
    return $lines
}


function Wait-TunnelUrl {
    param([Parameter(Mandatory = $true)][string]$Service, [int]$TimeoutSeconds)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ($true) {
        $container = Get-Container $Service
        if ($container) {
            $url = Get-TunnelUrl (Get-TunnelLogLines $container.Id)
            if ($url) { return $url }
        }
        if ((Get-Date) -ge $deadline) { return $null }
        Start-Sleep -Seconds 3
    }
}


function Wait-RoomHealthy {
    param([Parameter(Mandatory = $true)][string]$Service, [int]$TimeoutSeconds)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ($true) {
        $container = Get-Container $Service
        if ($container -and $container.State -eq 'running') {
            if ((Get-Health $container.Id) -eq 'healthy') { return $container }
        }
        if ((Get-Date) -ge $deadline) { return $null }
        Start-Sleep -Seconds 3
    }
}


function Test-IsGuestRoom {
    # 이 PC에서만 묻는다: 켜진 것이 정말 "비밀번호로 잠긴 체험방"인지. 아니면 링크를 열지 않는다.
    param([Parameter(Mandatory = $true)][string]$LocalAddress)
    try {
        $session = Invoke-RestMethod -Uri "$LocalAddress/api/auth/session" -TimeoutSec 10 -UseBasicParsing
        return ($session.guest_room -eq $true -and $session.auth_required -eq $true -and $session.demo_mode -eq $false)
    }
    catch {
        return $false
    }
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
    Write-Host '      링크를 열어 둔 동안에는 실제 앱에 로그인을 켜 두는 편이 안전합니다(docs\DEPLOY.md 의 "로그인").'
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


function Get-EnvFileLines {
    if (-not (Test-Path -LiteralPath $envFile)) { return @() }
    return (Read-EnvLines $envFile).Lines
}


function Test-RoomPasswordSet {
    param([Parameter(Mandatory = $true)][hashtable]$Names)
    $lines = Get-EnvFileLines
    return ((Test-EnvValueSet -Lines $lines -Key $Names.HashKey) -and (Test-EnvValueSet -Lines $lines -Key $Names.SecretKey))
}


function Initialize-EnvFile {
    # deploy/.env 가 없으면 기본값으로 만든다. 있으면 건드리지 않는다.
    if (Test-Path -LiteralPath $envFile) { return $true }
    if (-not (Test-Path -LiteralPath $envExample)) {
        Write-Host 'deploy\.env.example 파일을 찾지 못했습니다. 저장소가 온전한지 확인해 주세요.'
        return $false
    }
    Copy-Item -LiteralPath $envExample -Destination $envFile -ErrorAction Stop
    Write-Host 'deploy\.env 파일이 없어 기본값으로 만들었습니다.'
    return $true
}


function Set-OtherRoomPlaceholders {
    # Compose 는 파일을 읽을 때 두 방의 값을 모두 요구한다. 지금 켜지 않는 방에 값이 없으면
    # 이 창 안에서만 자리 채움 값을 준다(그 값으로는 방이 뜨지 않는다). 돌려주는 값: 채운 키들.
    $filled = @()
    $lines = Get-EnvFileLines
    foreach ($number in 1, 2) {
        if ($number -eq $Room) { continue }
        $other = Get-RoomNames $number
        foreach ($key in $other.HashKey, $other.SecretKey) {
            $inFile = Test-EnvValueSet -Lines $lines -Key $key
            $inShell = [bool][Environment]::GetEnvironmentVariable($key, 'Process')
            if (-not $inFile -and -not $inShell) {
                [Environment]::SetEnvironmentVariable($key, $Placeholder, 'Process')
                $filled += $key
            }
        }
    }
    return , $filled
}


function Clear-Placeholders {
    param([string[]]$Keys)
    foreach ($key in $Keys) {
        [Environment]::SetEnvironmentVariable($key, $null, 'Process')
    }
}


function Write-RoomNotes {
    param([Parameter(Mandatory = $true)][hashtable]$Names)
    Write-Host '- 링크와 비밀번호는 따로 보내 주세요(같은 메시지에 함께 적지 않기).'
    Write-Host '- 친구가 넣은 내용은 이 PC 안(Docker)에 저장됩니다. 내 실제 장부와 섞이지 않습니다.'
    Write-Host '- 링크는 켤 때마다 바뀝니다. 폰에서도 같은 링크로 열립니다.'
    Write-Host '- 이 PC와 Docker가 켜져 있는 동안에만 열립니다.'
    Write-Host '- 스크린샷 읽기는 이 PC의 로컬 모델(Ollama)이 켜져 있을 때만 됩니다. 직접 입력은 언제나 됩니다.'
    Write-Host "- 닫으려면:  .\scripts\share-room.ps1 -Room $Room -Stop"
    Write-Host '- 링크를 열어 둔 동안에는 내 실제 앱(8001번)에 로그인을 켜 두세요(docs\DEPLOY.md).'
}


function Start-Room {
    $names = Get-RoomNames $Room
    if (-not (Test-DockerReady)) {
        Write-DockerNotReady
        return 1
    }
    if (-not (Initialize-EnvFile)) { return 1 }
    if (-not (Test-RoomPasswordSet $names)) {
        Write-Host "$($names.Label)에는 아직 비밀번호가 없습니다. 먼저 비밀번호를 정해 주세요:"
        Write-Host "  .\scripts\share-room.ps1 -Room $Room -SetPassword"
        return 1
    }

    $compose = "compose -f $ComposeFile --profile $($names.RoomProfile) --profile $($names.LinkProfile)"
    $realAppOpen = $false
    $filled = Set-OtherRoomPlaceholders
    try {
        Write-Host "$($names.Label)을 켭니다. 처음이거나 다시 만들 때는 몇 분 걸릴 수 있습니다."
        if (-not $Build) {
            $builtAt = Get-ImageBuiltAt
            if ($builtAt) {
                Write-Host "이미지는 다시 만들지 않고, 마지막으로 만든 것($builtAt)을 그대로 켭니다."
                Write-Host '그 뒤에 코드를 고쳤다면 -Build 를 붙여 다시 실행해 주세요.'
            }
            else {
                Write-Host '앱 이미지가 아직 없어 처음 만듭니다.'
            }
        }
        $upArgs = "$compose up -d"
        if ($Build) { $upArgs = "$upArgs --build" }
        Invoke-Docker "$upArgs $($names.RoomService)" -Show
        if ($script:DockerExit -ne 0) {
            Write-Host ''
            Write-Host "$($names.Label)을 켜지 못했습니다. 위 메시지를 확인해 주세요."
            Write-Host "이미지가 없다는 메시지면 -Build 를 붙여 다시 실행해 주세요."
            return 1
        }

        Write-Host "$($names.Label)이 준비되기를 기다립니다(최대 ${WaitSeconds}초)."
        $container = Wait-RoomHealthy $names.RoomService $WaitSeconds
        if (-not $container) {
            Write-Host ''
            Write-Host "$($names.Label)이 준비되지 않았습니다. 링크는 열지 않았습니다. 로그를 확인해 주세요:"
            Write-Host "  docker logs --tail 50 $ProjectName-$($names.RoomService)-1"
            return 1
        }
        $local = Get-LocalAddress $names $container.Id
        if (-not (Test-IsGuestRoom $local)) {
            Write-Host ''
            Write-Host '켜진 방이 "비밀번호로 잠긴 체험방"으로 확인되지 않아 링크를 열지 않았습니다.'
            Write-Host '이미지가 예전 것이면 이렇게 됩니다. -Build 를 붙여 다시 실행해 주세요:'
            Write-Host "  .\scripts\share-room.ps1 -Room $Room -Build"
            return 1
        }

        # 경고만 한다. 링크 열기를 막지 않고, 실제 앱은 건드리지 않는다.
        $realAppOpen = Test-RealAppOpen
        if ($realAppOpen) { Write-RealAppWarning }

        Write-Host '임시 주소를 엽니다.'
        Invoke-Docker "$compose up -d $($names.LinkService)" -Show
        if ($script:DockerExit -ne 0) {
            Write-Host ''
            Write-Host '링크를 열지 못했습니다. 위 메시지를 확인해 주세요.'
            Write-Host "방은 이 PC에서 열려 있습니다: $local"
            return 1
        }
    }
    finally {
        Clear-Placeholders $filled
    }

    Write-Host "링크를 기다리는 중입니다(최대 ${WaitSeconds}초)."
    $url = Wait-TunnelUrl $names.LinkService $WaitSeconds
    if (-not $url) {
        Write-Host ''
        Write-Host '링크를 아직 받지 못했습니다. 잠시 뒤 아래 명령으로 다시 확인해 주세요.'
        Write-Host "  .\scripts\share-room.ps1 -Room $Room -Status"
        return 1
    }

    Write-Host ''
    Write-Host "$($names.Label) 링크(이 줄을 보내면 됩니다. 처음 1~2분은 안 열릴 수 있습니다):"
    Write-Host ''
    Write-Host $url
    Write-Host ''
    try {
        Set-Clipboard -Value $url -ErrorAction Stop
        Write-Host '(링크를 클립보드에 복사했습니다.)'
    }
    catch {
        # 클립보드를 쓸 수 없는 창이면 그냥 넘어간다.
    }
    Write-RoomNotes $names
    if ($realAppOpen) {
        Write-Host ''
        Write-RealAppWarning
    }
    return 0
}


function Stop-Link {
    $names = Get-RoomNames $Room
    if (-not (Test-DockerReady)) {
        Write-Host 'Docker가 꺼져 있습니다. 링크도 이미 닫혀 있습니다.'
        return 0
    }
    $link = Get-Container $names.LinkService
    if ($link -and $link.State -eq 'running') {
        Invoke-Docker "stop $($link.Id)" -Show
        if ($script:DockerExit -ne 0) {
            Write-Host '링크를 닫지 못했습니다. 위 메시지를 확인해 주세요.'
            return 1
        }
        Write-Host "$($names.Label) 링크를 닫았습니다."
    }
    else {
        Write-Host "$($names.Label) 링크는 열려 있지 않습니다."
    }
    $roomContainer = Get-Container $names.RoomService
    if ($roomContainer -and $roomContainer.State -eq 'running') {
        Write-Host "이 PC에서는 계속 열 수 있습니다: $(Get-LocalAddress $names $roomContainer.Id)"
    }
    return 0
}


function Remove-RoomContainers {
    # 이 방의 컨테이너(링크, 방)를 멈추고 지운다. 볼륨은 건드리지 않는다. 성공하면 $true.
    param([Parameter(Mandatory = $true)][hashtable]$Names)
    foreach ($service in $Names.LinkService, $Names.RoomService) {
        $container = Get-Container $service
        if (-not $container) { continue }
        Invoke-Docker "rm --force $($container.Id)" -Show
        if ($script:DockerExit -ne 0) { return $false }
    }
    return $true
}


function Stop-Room {
    $names = Get-RoomNames $Room
    if (-not (Test-DockerReady)) {
        Write-Host 'Docker가 꺼져 있습니다. 방과 링크는 이미 내려가 있습니다.'
        return 0
    }
    if (-not (Remove-RoomContainers $names)) {
        Write-Host "$($names.Label)을 끄지 못했습니다. 위 메시지를 확인해 주세요."
        return 1
    }
    Write-Host "$($names.Label)과 링크를 껐습니다(친구가 넣은 내용은 남아 있습니다)."
    return 0
}


function Reset-Room {
    $names = Get-RoomNames $Room
    if (-not (Test-DockerReady)) {
        Write-DockerNotReady
        return 1
    }
    Write-Host "$($names.Label)에 저장된 내용(친구가 넣은 종목·거래·설정)을 모두 지웁니다. 되돌릴 수 없습니다."
    Write-Host '비밀번호는 그대로 남습니다. 다른 방과 데모, 내 실제 장부는 건드리지 않습니다.'
    $typed = Read-Host "지우려면 방 이름 $($names.RoomService) 를 그대로 입력해 주세요"
    if ("$typed".Trim() -cne $names.RoomService) {
        Write-Host '입력이 방 이름과 달라 아무것도 지우지 않았습니다.'
        return 1
    }
    if (-not (Remove-RoomContainers $names)) {
        Write-Host "$($names.Label)을 끄지 못해 내용을 지우지 않았습니다. 위 메시지를 확인해 주세요."
        return 1
    }
    $null = Invoke-Docker "volume inspect $($names.Volume)"
    if ($script:DockerExit -ne 0) {
        Write-Host "$($names.Label)에는 저장된 내용이 없습니다(지울 것이 없음)."
        return 0
    }
    Invoke-Docker "volume rm $($names.Volume)" -Show
    if ($script:DockerExit -ne 0) {
        Write-Host '내용을 지우지 못했습니다. 위 메시지를 확인해 주세요.'
        return 1
    }
    Write-Host "$($names.Label)의 내용을 지웠습니다. 다음에 켜면 빈 장부로 시작합니다."
    return 0
}


function Show-Status {
    $names = Get-RoomNames $Room
    if (Test-RoomPasswordSet $names) {
        Write-Host "$($names.Label) 비밀번호: 정해져 있음"
    }
    else {
        Write-Host "$($names.Label) 비밀번호: 아직 없음(.\scripts\share-room.ps1 -Room $Room -SetPassword)"
    }
    if (-not (Test-DockerReady)) {
        Write-DockerNotReady
        Write-Host '(Docker가 꺼져 있으면 방과 링크도 꺼져 있습니다.)'
        return 1
    }

    $roomContainer = Get-Container $names.RoomService
    if ($roomContainer -and $roomContainer.State -eq 'running') {
        $state = '켜짐'
        switch (Get-Health $roomContainer.Id) {
            'healthy' { $state = '켜짐(준비 완료)' }
            'starting' { $state = '켜짐(준비 중)' }
            'unhealthy' { $state = "켜짐(응답 없음: docker logs $ProjectName-$($names.RoomService)-1 확인)" }
        }
        Write-Host "$($names.Label): $state - 이 PC에서 $(Get-LocalAddress $names $roomContainer.Id)"
    }
    else {
        Write-Host "$($names.Label): 꺼짐"
    }

    $link = Get-Container $names.LinkService
    if ($link -and $link.State -eq 'running') {
        $url = Get-TunnelUrl (Get-TunnelLogLines $link.Id)
        if ($url) {
            Write-Host "$($names.Label) 링크: 열림"
            Write-Host ''
            Write-Host $url
            Write-Host ''
        }
        else {
            Write-Host "$($names.Label) 링크: 켜짐 - 주소를 아직 받지 못했습니다(잠시 뒤 다시 확인)."
        }
    }
    else {
        Write-Host "$($names.Label) 링크: 닫힘(공개 주소 없음)"
    }
    return 0
}


function Get-PasswordHash {
    # 이미지 안의 해시 도구에 비밀번호를 표준 입력으로만 넘긴다(명령줄·환경변수·파일·화면에
    # 남지 않는다). 그 컨테이너는 네트워크 없이, 읽기 전용으로 한 번 돌고 사라진다.
    # 돌려주는 값: 해시 한 줄, 실패하면 $null.
    param([Parameter(Mandatory = $true)][string]$Plain)
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = 'docker'
    # utf-8-sig: 창의 글자 설정이 UTF-8이면 Windows가 입력 맨 앞에 표식(BOM)을 끼워 넣는데,
    # 그 표식이 비밀번호의 일부로 읽히지 않게 한다. 표식이 없어도 똑같이 동작한다.
    $info.Arguments = "run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp -e PYTHONIOENCODING=utf-8-sig --entrypoint python $ImageName -m app.security.hash_password"
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $process = $null
    try {
        $process = [System.Diagnostics.Process]::Start($info)
        $errorTask = $process.StandardError.ReadToEndAsync()
        # 도구는 비밀번호를 두 번 묻는다. 한글 등도 그대로 가도록 UTF-8 바이트로 쓴다.
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($Plain + "`n" + $Plain + "`n")
        try {
            $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
            $process.StandardInput.BaseStream.Flush()
        }
        finally {
            [Array]::Clear($bytes, 0, $bytes.Length)
            $process.StandardInput.Close()
        }
        $output = $process.StandardOutput.ReadToEnd()
        $process.WaitForExit()
        $null = $errorTask.Result
        if ($process.ExitCode -ne 0) { return $null }
        # 출력에서 해시만 집어낸다(앞에 표식이나 다른 글자가 붙어 있어도 된다).
        $found = [regex]::Match($output, $HashSearchPattern)
        if ($found.Success -and (Test-HashFormat $found.Value)) { return $found.Value }
        return $null
    }
    catch {
        return $null
    }
    finally {
        if ($process) { $process.Dispose() }
    }
}


function Test-ImagePresent {
    $null = Invoke-Docker "image inspect --format {{.Id}} $ImageName"
    return ($script:DockerExit -eq 0)
}


function Set-RoomPassword {
    $names = Get-RoomNames $Room
    if (-not (Test-DockerReady)) {
        Write-DockerNotReady
        return 1
    }
    if (-not (Test-ImagePresent)) {
        Write-Host '앱 이미지가 아직 없어 먼저 만듭니다. 몇 분 걸립니다.'
        Push-Location -LiteralPath $root
        try { Invoke-Docker "build -t $ImageName ." -Show }
        finally { Pop-Location }
        if ($script:DockerExit -ne 0) {
            Write-Host ''
            Write-Host '이미지를 만들지 못했습니다. 위 메시지를 확인해 주세요.'
            return 1
        }
    }
    if (-not (Initialize-EnvFile)) { return 1 }

    Write-Host "$($names.Label)의 비밀번호를 정합니다. ${MinPasswordLength}자 이상으로, 다른 곳에서 쓰지 않는 것을 넣어 주세요."
    Write-Host '(입력하는 글자는 화면에 보이지 않습니다.)'
    $first = ConvertTo-PlainText (Read-Host -AsSecureString '새 비밀번호')
    if ($first.Length -lt $MinPasswordLength -or $first.Length -gt $MaxPasswordLength) {
        $first = $null
        Write-Host "비밀번호는 ${MinPasswordLength}자 이상 ${MaxPasswordLength}자 이하여야 합니다. 바꾼 것은 없습니다."
        return 1
    }
    $second = ConvertTo-PlainText (Read-Host -AsSecureString '한 번 더')
    if ($first -cne $second) {
        $first = $null
        $second = $null
        Write-Host '두 번 입력한 값이 다릅니다. 바꾼 것은 없습니다.'
        return 1
    }
    $second = $null

    Write-Host '비밀번호를 안전한 형태로 바꾸는 중입니다.'
    $hash = Get-PasswordHash $first
    $first = $null
    if (-not $hash) {
        Write-Host '비밀번호를 바꾸지 못했습니다(이미지 안의 도구가 실패). 바꾼 것은 없습니다.'
        Write-Host '이미지를 다시 만든 뒤 한 번 더 해 보세요(프로젝트 루트에서):'
        Write-Host "  docker build -t $ImageName ."
        return 1
    }

    $values = New-Object System.Collections.Specialized.OrderedDictionary
    $values[$names.HashKey] = $hash
    $values[$names.SecretKey] = New-SessionSecret
    Update-EnvFile -Path $envFile -Values $values
    $hash = $null
    $values = $null

    Write-Host "$($names.Label)의 비밀번호를 정했습니다(deploy\.env 에는 비밀번호가 아니라 변환된 값만 들어갑니다)."
    $roomContainer = Get-Container $names.RoomService
    if ($roomContainer -and $roomContainer.State -eq 'running') {
        Write-Host '방이 켜져 있습니다. 새 비밀번호는 방을 다시 켜야 적용되고, 그때 링크도 새로 바뀝니다.'
    }
    Write-Host "이제 방을 켜려면:  .\scripts\share-room.ps1 -Room $Room"
    return 0
}


function Invoke-SelfTest {
    # 순수한 기능만 점검한다. Docker 도 네트워크도 쓰지 않는다. 값은 전부 지어낸 것이다.
    $failed = 0
    $count = 0
    function Assert-Case {
        param([string]$Name, [bool]$Ok, [string]$Detail = '')
        $script:SelfTestCount++
        if ($Ok) { Write-Host "통과: $Name" }
        else {
            $script:SelfTestFailed++
            Write-Host "실패: $Name $Detail"
        }
    }
    $script:SelfTestCount = 0
    $script:SelfTestFailed = 0

    # 1. 주소 찾기
    $box = @(
        'room1-tunnel-1  | 2026-11-17T05:12:40Z INF |  Your quick Tunnel has been created! Visit it at:  |',
        'room1-tunnel-1  | 2026-11-17T05:12:40Z INF |  https://aaa-bbb-ccc-ddd.trycloudflare.com         |'
    )
    Assert-Case '안내 상자에서 주소를 찾는다' ((Get-TunnelUrl $box) -eq 'https://aaa-bbb-ccc-ddd.trycloudflare.com')
    Assert-Case '아직 주소가 없으면 빈 값' ($null -eq (Get-TunnelUrl @('INF Requesting new quick Tunnel on trycloudflare.com...')))
    $own = @('ERR failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel"', 'see https://www.trycloudflare.com')
    Assert-Case 'Cloudflare 자체 주소는 링크가 아니다' ($null -eq (Get-TunnelUrl $own))
    $two = @('INF |  https://old-old-old-old.trycloudflare.com  |', 'INF |  https://new-new-new-new.trycloudflare.com  |')
    Assert-Case '주소가 여러 번 나오면 마지막 것' ((Get-TunnelUrl $two) -eq 'https://new-new-new-new.trycloudflare.com')
    Assert-Case '로그가 없으면 빈 값' ($null -eq (Get-TunnelUrl @()))

    # 2. 방 이름
    $one = Get-RoomNames 1
    $twoNames = Get-RoomNames 2
    Assert-Case '방 1의 이름들' ($one.RoomService -eq 'room1' -and $one.LinkService -eq 'room1-tunnel' -and $one.LinkProfile -eq 'room1-link' -and $one.Volume -eq 'asset-manager-room1-data' -and $one.HashKey -eq 'ROOM1_PASSWORD_HASH' -and $one.SecretKey -eq 'ROOM1_SESSION_SECRET' -and $one.DefaultLocal -eq 'http://127.0.0.1:8011')
    Assert-Case '방 2의 이름들' ($twoNames.RoomService -eq 'room2' -and $twoNames.HashKey -eq 'ROOM2_PASSWORD_HASH' -and $twoNames.Volume -eq 'asset-manager-room2-data' -and $twoNames.DefaultLocal -eq 'http://127.0.0.1:8012')

    # 3. 값이 적혀 있는지 보기(값은 지어낸 것)
    $fakeHash = 'scrypt$32768$8$3$' + ('A' * 22) + '$' + ('B' * 43)
    $otherHash = 'scrypt$32768$8$3$' + ('C' * 22) + '$' + ('D' * 43)
    $sample = @(
        '# comment',
        'COMPOSE_PROFILES=quick',
        'TUNNEL_TOKEN=fake-token-value',
        '# ROOM1_PASSWORD_HASH=',
        'ROOM2_PASSWORD_HASH=',
        "ROOM2_SESSION_SECRET='fake-secret-for-room-two'"
    )
    Assert-Case '주석 줄은 값이 아니다' (-not (Test-EnvValueSet -Lines $sample -Key 'ROOM1_PASSWORD_HASH'))
    Assert-Case '빈 값은 값이 아니다' (-not (Test-EnvValueSet -Lines $sample -Key 'ROOM2_PASSWORD_HASH'))
    Assert-Case '따옴표 안의 값은 값이다' (Test-EnvValueSet -Lines $sample -Key 'ROOM2_SESSION_SECRET')
    Assert-Case '없는 키는 값이 없다' (-not (Test-EnvValueSet -Lines @() -Key 'ROOM1_SESSION_SECRET'))

    # 4. 그 방의 두 줄만 바꾸기
    $values = New-Object System.Collections.Specialized.OrderedDictionary
    $values['ROOM1_PASSWORD_HASH'] = $fakeHash
    $values['ROOM1_SESSION_SECRET'] = 'fake-secret-for-room-one'
    $added = Set-EnvLines -Lines $sample -Values $values
    Assert-Case '없던 줄은 끝에 덧붙인다' ($added.Count -eq 8 -and $added[6] -eq "ROOM1_PASSWORD_HASH='$fakeHash'" -and $added[7] -eq "ROOM1_SESSION_SECRET='fake-secret-for-room-one'")
    Assert-Case '다른 줄은 그대로다' ((($added[0..5]) -join '|') -eq ($sample -join '|'))

    $again = New-Object System.Collections.Specialized.OrderedDictionary
    $again['ROOM1_PASSWORD_HASH'] = $otherHash
    $again['ROOM1_SESSION_SECRET'] = 'another-fake-secret'
    $withDuplicate = @($added) + @("ROOM1_PASSWORD_HASH='stale-duplicate'")
    $replaced = Set-EnvLines -Lines $withDuplicate -Values $again
    Assert-Case '있던 줄은 제자리에서 바꾸고 중복은 지운다' ($replaced.Count -eq 8 -and $replaced[6] -eq "ROOM1_PASSWORD_HASH='$otherHash'" -and $replaced[7] -eq "ROOM1_SESSION_SECRET='another-fake-secret'")
    Assert-Case '다른 방의 줄은 건드리지 않는다' ($replaced[4] -eq 'ROOM2_PASSWORD_HASH=' -and $replaced[5] -eq "ROOM2_SESSION_SECRET='fake-secret-for-room-two'" -and $replaced[2] -eq 'TUNNEL_TOKEN=fake-token-value')

    # 5. 임시 파일에 쓰고 다시 읽기: $ 가 그대로이고, BOM 이 없고, 줄바꿈이 유지된다
    $temp = [System.IO.Path]::GetTempFileName()
    try {
        foreach ($newline in "`n", "`r`n") {
            [System.IO.File]::WriteAllText($temp, (($sample -join $newline) + $newline), (New-Object System.Text.UTF8Encoding($false)))
            Update-EnvFile -Path $temp -Values $values
            $raw = [System.IO.File]::ReadAllBytes($temp)
            $text = [System.Text.Encoding]::UTF8.GetString($raw)
            $label = 'LF'
            if ($newline -eq "`r`n") { $label = 'CRLF' }
            Assert-Case "파일에 쓴 해시의 `$ 가 그대로다($label)" ($text.Contains("ROOM1_PASSWORD_HASH='$fakeHash'$newline"))
            Assert-Case "BOM 이 없다($label)" (-not ($raw.Length -ge 3 -and $raw[0] -eq 0xEF -and $raw[1] -eq 0xBB -and $raw[2] -eq 0xBF))
            $expectedBreaks = 8
            $breaks = ([regex]::Matches($text, [regex]::Escape($newline))).Count
            $stray = $false
            if ($newline -eq "`n") { $stray = $text.Contains("`r") }
            Assert-Case "줄바꿈이 유지된다($label)" ($breaks -eq $expectedBreaks -and -not $stray)
            $reread = (Read-EnvLines $temp).Lines
            Assert-Case "다시 읽으면 값이 적혀 있다($label)" ((Test-EnvValueSet -Lines $reread -Key 'ROOM1_PASSWORD_HASH') -and (Test-EnvValueSet -Lines $reread -Key 'ROOM1_SESSION_SECRET') -and $reread.Count -eq 8)
        }
        # 빈 파일에서 시작해도 된다
        [System.IO.File]::WriteAllText($temp, '', (New-Object System.Text.UTF8Encoding($false)))
        Update-EnvFile -Path $temp -Values $values
        Assert-Case '빈 파일에는 두 줄만 생긴다' (((Read-EnvLines $temp).Lines).Count -eq 2)
    }
    finally {
        Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue
    }

    # 6. 해시 모양, 세션 값
    Assert-Case '해시 모양을 알아본다' (Test-HashFormat $fakeHash)
    Assert-Case '해시가 아닌 줄은 거른다' (-not (Test-HashFormat 'Warning: Password input may be echoed.') -and -not (Test-HashFormat '') -and -not (Test-HashFormat $Placeholder) -and -not (Test-HashFormat 'scrypt$32768$8$3$short'))
    $secretA = New-SessionSecret
    $secretB = New-SessionSecret
    Assert-Case '세션 값은 64글자의 무작위 값이다' ($secretA.Length -eq 64 -and $secretA -cmatch '^[A-Za-z0-9_-]+$' -and $secretA -cne $secretB)

    # 7. 이미지를 만든 때(Docker 가 주는 시각을 이 PC의 시각으로)
    $utc = New-Object DateTimeOffset 2026, 11, 11, 5, 21, 51, ([TimeSpan]::Zero)
    $expectedLocal = $utc.ToLocalTime().ToString('yyyy-MM-dd HH:mm')
    Assert-Case '이미지 생성 시각을 이 PC의 시각으로 바꾼다' ((ConvertTo-LocalBuildTime '2026-11-11T05:21:51.123456789Z') -eq $expectedLocal)
    Assert-Case '소수점이 없거나 시간대가 붙어 있어도 같다' ((ConvertTo-LocalBuildTime '2026-11-11T05:21:51Z') -eq $expectedLocal -and (ConvertTo-LocalBuildTime '2026-11-11T14:21:51.5+09:00') -eq $expectedLocal)
    Assert-Case '읽을 수 없는 시각은 빈 값' ((ConvertTo-LocalBuildTime '') -eq '' -and (ConvertTo-LocalBuildTime 'Error: No such image') -eq '')

    $count = $script:SelfTestCount
    $failed = $script:SelfTestFailed
    Write-Host ''
    if ($failed -eq 0) {
        Write-Host "자체 점검 통과: ${count}개"
        return 0
    }
    Write-Host "자체 점검 실패: $failed / ${count}개"
    return 1
}


# 각 함수의 마지막 출력이 종료 코드다(중간에 다른 값이 섞여도 마지막 것만 쓴다).
$result = @(1)
if ($SelfTest) {
    $result = @(Invoke-SelfTest)
}
else {
    # compose 가 deploy/docker-compose.rooms.yml 과 deploy/.env 를 읽도록 그 폴더에서 실행한다.
    Push-Location -LiteralPath $deployDir
    try {
        if ($Status) { $result = @(Show-Status) }
        elseif ($SetPassword) { $result = @(Set-RoomPassword) }
        elseif ($Stop) { $result = @(Stop-Link) }
        elseif ($Down) { $result = @(Stop-Room) }
        elseif ($Reset) { $result = @(Reset-Room) }
        else { $result = @(Start-Room) }
    }
    finally {
        Pop-Location
    }
}
$code = 1
if ($result.Count -gt 0 -and $result[-1] -is [int]) { $code = $result[-1] }
exit $code
