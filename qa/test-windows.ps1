$ErrorActionPreference = 'Stop'
function Run-Step($action,$expected) {
    $output = & .\run.cmd $action
    $code=$LASTEXITCODE
    Write-Host "$action => $output (code $code)"
    if ($code -ne $expected) {throw "expected $expected, got $code"}
}
function Save-Json($path,$data) {
    $data | ConvertTo-Json -Depth 12 | Set-Content -Encoding utf8 $path
}
function Hash-Value($value) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($value))).ToLower()
}
$env:LOCALAPPDATA = Join-Path $env:RUNNER_TEMP 'isolated'
$dir=Join-Path $env:RUNNER_TEMP '新电脑 验收'
Compress-Archive -Path qa/windows/* -DestinationPath "$env:RUNNER_TEMP/qa.zip"
Expand-Archive "$env:RUNNER_TEMP/qa.zip" $dir
Set-Location $dir
Run-Step auto 10
$name='AnimeMusicSync-Windows-x64.exe'
Set-Content $name 'wrong version'
Run-Step auto 11
Remove-Item $name
Expand-Archive "$env:RUNNER_TEMP/product.zip" $dir
Rename-Item _internal saved
Run-Step auto 14
Rename-Item saved _internal
Run-Step auto 0
Run-Step next 21
# Below this line all operations use local mock receipts only. Never open the live UI.
$n=(Get-Content qa-name.txt -Raw).Trim()
$root="$env:LOCALAPPDATA/AnimeMusicSync"
$d="$root/Deliveries/mock/$(Hash-Value $n.ToLower())"
New-Item -ItemType Directory -Force $d|Out-Null
$id='p.mock'
$orders=@('1589936687,1537337838','1589936687,1537337838,1553035193','1589936687,1537337838,1553035193,1537337720','1589936687,1553035193,1537337720','1589936687,1537337720')
Save-Json "$d/response.json" @{status=201;playlist=$id}
Save-Json "$d/operation.json" @{approval=@{folder='anime_song';region='cn';request=@{attributes=@{name=$n};relationships=@{tracks=@{data=@(@{id='1589936687'},@{id='1537337838'})}}}}}
Set-Content pending.txt 0
Run-Step verify 23
Save-Json "$d/read-1.json" @{id=$id;result=@{name_matches=$true;private=$true;parent_matches=$true;ordered_ids_match=$true;count=2;duplicates=0}}
Run-Step verify 0
foreach ($i in 1..4) {
    Set-Content pending.txt $i
    $op=if($i -eq 1){Hash-Value '1537337838,1553035193,1589936687'}else{Hash-Value ('edit:'+$orders[$i-1]+'>'+$orders[$i])}
    $d="$root/Appends/$(Hash-Value $id)/$op"
    New-Item -ItemType Directory -Force $d|Out-Null
    $ids=$orders[$i].Split(',')
    Save-Json "$d/operation.json" @{playlist=$id;name=$n;before=$orders[$i-1].Split(',')}
    Save-Json "$d/verified.json" @{count=$ids.Count}
    $wrong=$ids.Clone()
    [array]::Reverse($wrong)
    Save-Json "$d/read-1.json" @{ordered_ids=$wrong;verified=$true}
    Run-Step verify 23
    Save-Json "$d/read-2.json" @{ordered_ids=$ids;verified=$true}
    Run-Step verify 0
}
Run-Step verify 22
Run-Step status 0
