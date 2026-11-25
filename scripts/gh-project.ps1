<#
.SYNOPSIS
    Обёртка над GitHub Projects v2 API для перемещения задач между столбцами.

.DESCRIPTION
    Все перемещения карточек по доске TinyTeam выполняются только через этот скрипт
    (или эквивалентный вызов GraphQL/MCP) — вручную в UI карточки не таскаются (rule RB-001).

    Зависимости: GitHub CLI (gh), авторизация с scope repo + project
    (gh auth login) либо переменная окружения GH_TOKEN.

    Конфигурация (см. AGENTS.md §3.1, TODO: заполнить после создания доски):
      GH_PROJECT_ORG  - org или имя владельца
      GH_PROJECT_NUM  - номер проекта (узнать: ./gh-project.ps1 -Init)

    ID проекта, поле Status и option-id столбцов определяются автоматически.

.EXAMPLE
    ./gh-project.ps1 -Init                      # список проектов, узнать номер
    ./gh-project.ps1 -List                      # карточки доски со статусами
    ./gh-project.ps1 -Add -Url https://github.com/org/repo/issues/42
    ./gh-project.ps1 -Issue 42 -Status "In progress"
    ./gh-project.ps1 -Issue 42 -Reviewer "vasya"          # взял PR на ревью (RB-004)
    ./gh-project.ps1 -Issue 42 -Reviewer "vasya" -Unassign  # закончил ревью
#>

[CmdletBinding(DefaultParameterSetName = 'Move')]
param(
    [Parameter(ParameterSetName = 'Init')][switch]$Init,
    [Parameter(ParameterSetName = 'List')][switch]$List,
    [Parameter(ParameterSetName = 'Add', Mandatory)][switch]$Add,
    [Parameter(ParameterSetName = 'Add', Mandatory)][string]$Url,
    [Parameter(Mandatory, ParameterSetName = 'Move')][Parameter(Mandatory, ParameterSetName = 'Reviewer')][Parameter(Mandatory, ParameterSetName = 'Assign')][int]$Issue,
    [Parameter(ParameterSetName = 'Move', Mandatory)]
    [ValidateSet('Backlog', 'Ready', 'In progress', 'In review', 'Rework', 'Done')]
    [string]$Status,
    # Создать issue с ответственным и приоритетом (rule RB-005)
    [Parameter(ParameterSetName = 'Create', Mandatory)][switch]$Create,
    [Parameter(ParameterSetName = 'Create', Mandatory)][string]$Title,
    [Parameter(ParameterSetName = 'Create', Mandatory)][string]$Body,
    [Parameter(ParameterSetName = 'Create', Mandatory)]
    [ValidateSet('high', 'normal', 'low')]
    [string]$Priority,
    [Parameter(ParameterSetName = 'Create')][string]$Assignee,
    # Назначить ответственного на существующую issue (rule RB-005)
    [Parameter(ParameterSetName = 'Assign', Mandatory)][string]$AssigneeTo,
    # Отметить/снять ревьюера в поле Reviewer карточки — маркер «PR взят на ревью» (rule RB-004)
    [Parameter(ParameterSetName = 'Reviewer', Mandatory)][string]$Reviewer,
    [Parameter(ParameterSetName = 'Reviewer')][switch]$Unassign
)

# PS 5.1: пайп в нативные процессы (gh) по умолчанию в ASCII — кириллица превращается в '?'
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
# Чтение вывода gh (UTF-8) — иначе кириллические имена полей из API читаются в CP866
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# Конфигурация — .env в корне репозитория (локальный файл, в git не входит; шаблон — .env.example).
# В .env можно держать и GH_TOKEN — поэтому файл игнорируется git'ом (rule RSec-001).
# Переменные из окружения имеют приоритет над значениями из .env.
$envFile = Join-Path (Split-Path -Parent $PSScriptRoot) '.env'
if (Test-Path $envFile) {
    Get-Content $envFile -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if ($line -match '^(?<k>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?<v>.*)$') {
            $v = (($Matches.v -split '#')[0]).Trim().Trim('"')
            if ($v -and -not [Environment]::GetEnvironmentVariable($Matches.k)) {
                Set-Item "env:$($Matches.k)" $v
            }
        }
    }
}

function Fail($msg) { throw "gh-project: $msg" }

function Get-Config {
    if (-not $env:GH_PROJECT_ORG) { Fail 'GH_PROJECT_ORG не задан (см. AGENTS.md §3.1)' }
    if (-not $env:GH_PROJECT_NUM) { Fail 'GH_PROJECT_NUM не задан (узнать: ./gh-project.ps1 -Init)' }
    @{ Org = $env:GH_PROJECT_ORG; Num = [int]$env:GH_PROJECT_NUM }
}

function Invoke-Gh([Parameter(Mandatory)][string]$Json) {
    # Тело через временный файл UTF-8: stdin-пайп в PS 5.1 кодирует в ASCII и ломает кириллицу
    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $Json, (New-Object System.Text.UTF8Encoding $false))
    $out = $null; $err = $null
    foreach ($attempt in 1..2) {
        $err = gh api graphql --input $tmp 2>&1
        if ($LASTEXITCODE -eq 0) {
            Remove-Item $tmp -ErrorAction SilentlyContinue
            return ($err | Out-String | ConvertFrom-Json)
        }
        Start-Sleep -Seconds 2   # сеть/VPN мигает — одна повторная попытка
    }
    Remove-Item $tmp -ErrorAction SilentlyContinue
    Fail "API недоступен или вернул ошибку: $err`nСтатус доски НЕ изменён. Не имитируй перемещение — сообщи напарнику и запиши факт в Change.md (rule RB-002)."
}

function Get-Project([hashtable]$cfg) {
    $q = @{
        query = @'
query($o:String!,$n:Int!){
  organization(login:$o){ projectV2(number:$n){ id
    fields(first:30){ nodes{
      ... on ProjectV2Field{ id name dataType }
      ... on ProjectV2SingleSelectField{ id name options{ id name } }
    } }
    items(first:100){ nodes{ id
      content{ __typename ... on Issue{ number title url } }
      status: fieldValueByName(name:"Status"){ ... on ProjectV2ItemFieldSingleSelectValue{ name } }
      rev: fieldValueByName(name:"Ревьюер"){ ... on ProjectV2ItemFieldTextValue{ text } ... on ProjectV2ItemFieldSingleSelectValue{ name } }
    } }
  } }
}
'@
        variables = @{ o = $cfg.Org; n = $cfg.Num }
    } | ConvertTo-Json -Compress
    $r = (Invoke-Gh $q).data.organization.projectV2
    if (-not $r) { Fail "проект #$($cfg.Num) у '$($cfg.Org)' не найден (gh project list --org $($cfg.Org))" }
    $statusField = $r.fields.nodes | Where-Object { $_.name -eq 'Status' } | Select-Object -First 1
    if (-not $statusField) { Fail 'поле Status не найдено на проекте — создай его или переименуй' }
    $reviewerField = $r.fields.nodes | Where-Object { $_.name -eq 'Ревьюер' } | Select-Object -First 1
    @{ Project = $r; StatusField = $statusField; ReviewerField = $reviewerField; Cfg = $cfg }
}

# Поле Ревьюер (текст, rule RB-004): создаём автоматически, если его нет
function Get-ReviewerField([hashtable]$p) {
    if ($p.ReviewerField) { return $p.ReviewerField }
    $q = @{
        query = 'mutation($p:ID!){ createProjectV2Field(input:{projectId:$p,name:"Ревьюер",dataType:TEXT}){ projectV2Field{ ... on ProjectV2Field{ id } } } }'
        variables = @{ p = $p.Project.id }
    } | ConvertTo-Json -Compress
    # Поле могло быть создано параллельно — тогда перечитываем проект
    try {
        $f = (Invoke-Gh $q).data.createProjectV2Field.projectV2Field
    } catch {
        $fresh = Get-Project $p.Cfg
        $f = $fresh.ReviewerField
    }
    if (-not $f) { Fail 'не удалось создать или найти поле Ревьюер' }
    Write-Host 'Поле Ревьюер готово (rule RB-004).'
    $f
}

switch ($PSCmdlet.ParameterSetName) {

    'Init' {
        if (-not $env:GH_PROJECT_ORG) { Fail 'GH_PROJECT_ORG не задан (см. AGENTS.md §3.1)' }
        Write-Host "Проекты $($env:GH_PROJECT_ORG) — номер (number) нужен для GH_PROJECT_NUM:"
        gh project list --org $env:GH_PROJECT_ORG
    }

    'List' {
        $p = Get-Project (Get-Config)
        $p.Project.items.nodes | ForEach-Object {
            $rev = if ($_.rev.text) { $_.rev.text } elseif ($_.rev.name) { $_.rev.name } else { '-' }
            '{0,5}  {1,-12}  {2,-12}  {3}' -f $_.content.number, $_.status.name, $rev, $_.content.title
        }
    }
    'Add' {
        $cfg = Get-Config
        $p = Get-Project $cfg

        # URL -> owner/repo/номер
        $m = [regex]::Match($Url, 'github\.com/([^/]+)/([^/]+)/(issues|pull)/(\d+)')
        if (-not $m.Success) { Fail "не удалось разобрать URL: $Url" }
        $owner = $m.Groups[1].Value; $repo = $m.Groups[2].Value; $num = [int]$m.Groups[4].Value

        $existing = $p.Project.items.nodes | Where-Object { $_.content.number -eq $num } | Select-Object -First 1
        if ($existing) { Fail "карточка issue #$num уже на доске (status: $($existing.status.name)) — дубль не добавляем" }

        $q = @{
            query = 'query($o:String!,$r:String!,$n:Int!){ repository(owner:$o,name:$r){ issue(number:$n){ id } } }'
            variables = @{ o = $owner; r = $repo; n = $num }
        } | ConvertTo-Json -Compress
        $issueId = (Invoke-Gh $q).data.repository.issue.id
        if (-not $issueId) { Fail "issue #$num не найдена в $owner/$repo" }

        $q2 = @{
            query = 'mutation($p:ID!,$c:ID!){ addProjectV2ItemById(input:{projectId:$p,contentId:$c}){ item{ id } } }'
            variables = @{ p = $p.Project.id; c = $issueId }
        } | ConvertTo-Json -Compress
        Write-Host "Карточка добавлена, item-id: $((Invoke-Gh $q2).data.addProjectV2ItemById.item.id)"
    }

    'Move' {
        $cfg = Get-Config
        $p = Get-Project $cfg

        $item = $p.Project.items.nodes | Where-Object { $_.content.number -eq $Issue }
        if (-not $item) {
            Fail "issue #$Issue не найдена на доске — сначала добавь карточку: ./gh-project.ps1 -Add -Url <url issue>"
        }

        $option = $p.StatusField.options | Where-Object { $_.name -eq $Status }
        if (-not $option) { Fail "столбец '$Status' отсутствует на доске (rule RB-001)" }

        $q = @{
            query = @'
mutation($p:ID!,$i:ID!,$f:ID!,$v:String!){
  updateProjectV2ItemFieldValue(input:{projectId:$p,itemId:$i,fieldId:$f,value:{singleSelectOptionId:$v}}){
    projectV2Item{ id }
  }
}
'@
            variables = @{ p = $p.Project.id; i = $item.id; f = $p.StatusField.id; v = $option.id }
        } | ConvertTo-Json -Compress

        $moved = (Invoke-Gh $q).data.updateProjectV2ItemFieldValue.projectV2Item
        if ($moved.id) {
            Write-Host "OK: issue #$Issue -> '$Status' (rule RB-001: статус обновлён сразу после факта)."
        }
    }

    'Assign' {
        # Назначить ответственного на существующую issue (rule RB-005)
        gh issue edit $Issue --add-assignee $AssigneeTo
        if ($LASTEXITCODE -ne 0) { Fail 'assignee не назначен (rule RB-002: не имитируй выполненный шаг)' }
        Write-Host "OK: issue #$Issue, assignee: $AssigneeTo (rule RB-005)"
    }

    'Create' {
        # Создание issue с ответственным и приоритетом (rule RB-005)
        $labelArgs = @('--label', "priority: $Priority")
        gh issue create --title $Title --body $Body --assignee $Assignee @labelArgs
        if ($LASTEXITCODE -ne 0) { Fail 'issue не создана (rule RB-002: не имитируй выполненный шаг)' }
        Write-Host "OK: issue создана, assignee: $Assignee, приоритет: $Priority (rule RB-005)"
    }

    'Reviewer' {
        $cfg = Get-Config
        $p = Get-Project $cfg
        $revField = Get-ReviewerField $p

        $item = $p.Project.items.nodes | Where-Object { $_.content.number -eq $Issue }
        if (-not $item) { Fail "issue #$Issue не найдена на доске" }

        $value = if ($Unassign) { '' } else { $Reviewer }
        $q = @{
            query = @'
mutation($p:ID!,$i:ID!,$f:ID!,$v:String!){
  updateProjectV2ItemFieldValue(input:{projectId:$p,itemId:$i,fieldId:$f,value:{text:$v}}){
    projectV2Item{ id }
  }
}
'@
            variables = @{ p = $p.Project.id; i = $item.id; f = $revField.id; v = $value }
        } | ConvertTo-Json -Compress

        $ok = (Invoke-Gh $q).data.updateProjectV2ItemFieldValue.projectV2Item
        if ($ok.id) {
            $verb = if ($Unassign) { 'снят (поле очищено)' } else { "установлен: $Reviewer" }
            Write-Host "OK: issue #$Issue, поле Reviewer — $verb (rule RB-004)"
        }
    }
}
