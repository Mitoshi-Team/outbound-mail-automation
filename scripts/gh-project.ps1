<#
.SYNOPSIS
    Утилита работы с доской GitHub Projects TinyTeam (зеркало — GitLab через push origin).

.DESCRIPTION
    Правила: AGENTS.md §3, rules/github-board.md (RB-001..005), rules/git-workflow.md (RG-001..007).

    Задачи в Backlog заказывает Product enabler через агента (RB-005):
    issue (assignee + приоритет) + карточка в Backlog + соответствующий openspec change.

.EXAMPLE
    ./gh-project.ps1 -Init
    ./gh-project.ps1 -List
    ./gh-project.ps1 -Add -Url https://github.com/Mitoshi-Team/outbound-mail-automation/issues/1
    ./gh-project.ps1 -Create -Title "feat: ident card" -Body "что и зачем" -Priority "high" -Assignee "klinich-1"
    ./gh-project.ps1 -Issue 2 -AssigneeTo "krangras"     # назначить исполнителя
    ./gh-project.ps1 -Issue 2 -Status "In progress"      # перемещение
    ./gh-project.ps1 -Issue 2 -Reviewer "sser1to"        # взял PR на ревью
    ./gh-project.ps1 -Issue 2 -Reviewer "sser1to" -Unassign
#>

[CmdletBinding(DefaultParameterSetName = 'Move')]
param(
    [Parameter(ParameterSetName = 'Init')][switch]$Init,
    [Parameter(ParameterSetName = 'List')][switch]$List,
    [Parameter(ParameterSetName = 'Add', Mandatory)][switch]$Add,
    [Parameter(ParameterSetName = 'Add', Mandatory)][string]$Url,
    # Создать issue с ответственным и приоритетом (rule RB-005; заказывает Product enabler)
    [Parameter(ParameterSetName = 'Create', Mandatory)][switch]$Create,
    [Parameter(ParameterSetName = 'Create', Mandatory)][string]$Title,
    [Parameter(ParameterSetName = 'Create', Mandatory)][string]$Body,
    [Parameter(ParameterSetName = 'Create', Mandatory)]
    [ValidateSet('high', 'normal', 'low')]
    [string]$Priority,
    [Parameter(ParameterSetName = 'Create')][string]$Assignee,
    [Parameter(Mandatory, ParameterSetName = 'Move')][Parameter(Mandatory, ParameterSetName = 'Reviewer')][Parameter(Mandatory, ParameterSetName = 'Assign')][Parameter(Mandatory, ParameterSetName = 'Remove')][int]$Issue,
    [Parameter(ParameterSetName = 'Move', Mandatory)]
    [ValidateSet('Backlog', 'Ready', 'In progress', 'In review', 'Rework', 'Done')]
    [string]$Status,
    # Назначить ответственного на существующую issue (rule RB-005)
    [Parameter(ParameterSetName = 'Assign', Mandatory)][string]$AssigneeTo,
    # Убрать карточку с доски (дубликат/закрытая задача) — rule RB-005
    [Parameter(ParameterSetName = 'Remove')][switch]$RemoveCard,
    # Отметить/снять ревьюера в поле Ревьюер карточки — маркер «PR взят на ревью» (rule RB-004)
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
    try {
        foreach ($attempt in 1..2) {
            $raw = gh api graphql --input $tmp 2>&1
            if ($LASTEXITCODE -eq 0) { return ($raw | Out-String | ConvertFrom-Json) }
            Start-Sleep -Seconds 2   # сеть/VPN мигает — одна повторная попытка
        }
        Fail "API недоступен или вернул ошибку: $raw`nСтатус доски НЕ изменён. Не имитируй перемещение — сообщи напарнику и запиши факт в Change.md (rule RB-002)."
    }
    finally { Remove-Item $tmp -ErrorAction SilentlyContinue }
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

# Поле Ревьюер (текст, rule RB-004): создаём автоматически, если его нет.
# GitHub применяет изменения полей с задержкой — поэтому до 3 попыток.
function Get-ReviewerField([hashtable]$p) {
    foreach ($attempt in 1..3) {
        if ($p.ReviewerField) { return $p.ReviewerField }
        $q = @{
            query = 'mutation($p:ID!){ createProjectV2Field(input:{projectId:$p,name:"Ревьюер",dataType:TEXT}){ projectV2Field{ ... on ProjectV2Field{ id } } } }'
            variables = @{ p = $p.Project.id }
        } | ConvertTo-Json -Compress
        try {
            $created = (Invoke-Gh $q).data.createProjectV2Field.projectV2Field
            if ($created) {
                Write-Host 'Поле Ревьюер создано (rule RB-004).'
                return $created
            }
        } catch {
            # «уже существует» / гонка репликации — перечитываем поля ниже
        }
        Write-Host "Поле Ревьюер ещё не видно (попытка $attempt/3) — перечитываю проект..."
        Start-Sleep -Seconds 2
        $fresh = Get-Project $p.Cfg
        $p.ReviewerField = $fresh.ReviewerField
        $p.Project = $fresh.Project
    }
    if (-not $p.ReviewerField) { Fail 'не удалось создать или найти поле Ревьюер за 3 попытки' }
    return $p.ReviewerField
}

function Add-Card([hashtable]$p, [string]$owner, [string]$repo, [int]$num) {
    # Защита от дубля: карточка уже на доске
    $existing = $p.Project.items.nodes | Where-Object { $_.content.number -eq $num } | Select-Object -First 1
    if ($existing) { Fail "карточка issue #$num уже на доске (status: $($existing.status.name)) — дубль не добавляем" }

    $q = @{
        query     = 'query($o:String!,$r:String!,$n:Int!){ repository(owner:$o,name:$r){ issue(number:$n){ id } } }'
        variables = @{ o = $owner; r = $repo; n = $num }
    } | ConvertTo-Json -Compress
    $issueId = (Invoke-Gh $q).data.repository.issue.id
    if (-not $issueId) { Fail "issue #$num не найдена в $owner/$repo" }

    $q2 = @{
        query     = 'mutation($p:ID!,$c:ID!){ addProjectV2ItemById(input:{projectId:$p,contentId:$c}){ item{ id } } }'
        variables = @{ p = $p.Project.id; c = $issueId }
    } | ConvertTo-Json -Compress
    $itemId = (Invoke-Gh $q2).data.addProjectV2ItemById.item.id
    Write-Host "Карточка добавлена, item-id: $itemId"
}

function Set-Status([hashtable]$p, [int]$num, [string]$statusName) {
    $item = $p.Project.items.nodes | Where-Object { $_.content.number -eq $num } | Select-Object -First 1
    if (-not $item) { Fail "issue #$num не найдена на доске — сначала добавь карточку: ./gh-project.ps1 -Add -Url <url issue>" }

    $option = $p.StatusField.options | Where-Object { $_.name -eq $statusName }
    if (-not $option) { Fail "столбец '$statusName' отсутствует на доске (rule RB-001)" }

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
        Write-Host "OK: issue #$num -> '$statusName' (rule RB-001: статус обновлён сразу после факта)."
    }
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
        $m = [regex]::Match($Url, 'github\.com/([^/]+)/([^/]+)/issues/(\d+)')
        if (-not $m.Success) { Fail "не удалось разобрать URL: $Url" }
        Add-Card $p $m.Groups[1].Value $m.Groups[2].Value ([int]$m.Groups[3].Value)
    }

    'Create' {
        # Задачи в Backlog заказывает Product enabler (RB-005): issue + карточка на доске
        $cfg = Get-Config
        $p = Get-Project $cfg

        # Защита от дублей: открытая issue с таким же title уже есть?
        $search = 'in:title "' + $Title + '"'
        $dup = gh issue list --search $search --state open --json number | ConvertFrom-Json
        if ($dup.Count -gt 0) { Fail "issue с таким title уже существует: #$($dup[0].number) — дубли не создаём" }

        gh issue create --title $Title --body $Body --assignee $Assignee 2>&1 | Out-Null
        # GitHub мог создать issue и вернуть ошибку на сопутствующем запросе — проверяем факт по title
        $found = gh issue list --search $search --state open --json number | ConvertFrom-Json
        if ($found.Count -eq 0) { Fail 'issue не создана (rule RB-002: не имитируй выполненный шаг)' }
        $createdNumber = $found[0].number

        Add-Card $p $cfg.Org $cfg.Repo $createdNumber
        Set-Status $p $createdNumber 'Backlog'
        Write-Host "OK: issue #$createdNumber создана и добавлена в Backlog (rule RB-005)."
    }

    'Assign' {
        # Назначить ответственного на существующую issue (rule RB-005)
        gh issue edit $Issue --add-assignee $AssigneeTo
        if ($LASTEXITCODE -ne 0) { Fail 'assignee не назначен (rule RB-002: не имитируй выполненный шаг)' }
        Write-Host "OK: issue #$Issue, assignee: $AssigneeTo (rule RB-005)"
    }

    'Remove' {
        # Убрать карточку-дубликат с доски (rule RB-005)
        $cfg = Get-Config
        $p = Get-Project $cfg

        $item = $p.Project.items.nodes | Where-Object { $_.content.number -eq $Issue }
        if (-not $item) { Fail "issue #$Issue не найдена на доске" }

        $q = @{
            query = 'mutation($p:ID!,$i:ID!){ deleteProjectV2Item(input:{projectId:$p,itemId:$i}){ deletedItemId } }'
            variables = @{ p = $p.Project.id; i = $item.id }
        } | ConvertTo-Json -Compress
        (Invoke-Gh $q) | Out-Null
        Write-Host "OK: карточка issue #$Issue удалена с доски (rule RB-005)"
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
            Write-Host "OK: issue #$Issue, поле Ревьюер — $verb (rule RB-004)"
        }
    }
}
