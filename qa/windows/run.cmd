@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 2
set "app=AnimeMusicSync-Windows-x64.exe"
set "expected=732e426914dc15f792f736132118f157aa9b81fe65f47c6b1adefc63681f9847"
set "ps=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
set "exe=%CD%\%app%"
if /i "%~1"=="status" goto status
if not exist "%exe%" set "exe=%USERPROFILE%\Downloads\%app%"
if not exist "%exe%" (
 echo STOP NEED_EXE 54d30e4 https://github.com/lewis022/AnimeMusicSync-Python/releases/download/v0.3.2-rc.2/AnimeMusicSync-Windows-x64.zip
 exit /b 10
)
"%ps%" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop';function digest($p){$stream=[IO.File]::OpenRead((Convert-Path -LiteralPath $p));try{[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($stream)).Replace('-','')}finally{$stream.Dispose()}};if((digest $env:exe) -ne $env:expected){exit 11};foreach($line in (Get-Content -LiteralPath 'cases.sha256')){$h,$p=$line.Split(' ');if((digest $p) -ne $h){exit 12}}"
if errorlevel 1 (
 echo STOP HASH_OR_FIXTURE
 exit /b 11
)
for %%P in ("%exe%") do if not exist "%%~dpP_internal\python312.dll" (
 echo STOP EXTRACT_WHOLE_ZIP
 exit /b 14
)
if not exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" if not exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" if not exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" (
 echo STOP NEED_CHROME
 exit /b 12
)
if "%~1"=="" goto auto
if /i "%~1"=="auto" goto auto
if not exist result.log goto needauto
findstr /x /c:"PASS OFFLINE 54d30e4" result.log >nul || goto needauto
if /i "%~1"=="login" goto login
if /i "%~1"=="check" goto check
if /i "%~1"=="preview" goto preview
if /i "%~1"=="verify" goto verify
if /i "%~1"=="next" goto next
echo STOP UNKNOWN_COMMAND
exit /b 2

:auto
for %%i in (1 2) do (
 start "" /wait "%exe%" --smoke --smoke-chrome --reports cases\seed
 if errorlevel 1 goto failed
 if errorlevel 0 (echo PASS START_%%i) else goto failed
)
if not exist qa-name.txt "%ps%" -NoProfile -NonInteractive -Command "Set-Content -LiteralPath qa-name.txt -Value ('AMS-QA-'+[guid]::NewGuid().ToString('N').Substring(0,10)) -Encoding ASCII"
if not exist qa-name.txt goto failed
>>result.log echo PASS OFFLINE 54d30e4
echo PASS OFFLINE 54d30e4 NEXT check
exit /b 0
:login
echo HUMAN LOGIN ONLY. Close the app after login.
start "" /wait "%exe%" --first-login
if errorlevel 1 goto failed
:check
for %%i in (1 2) do (
 start "" /wait "%exe%" --check-existing
 if errorlevel 1 goto auth
 if not errorlevel 0 goto auth
)
echo PASS CN_RESTART>>result.log
echo PASS CN_RESTART NEXT preview
exit /b 0
:auth
echo STOP CN_UNCONFIRMED
echo STOP CN_UNCONFIRMED>>result.log
exit /b 21
:preview
start "" "%exe%"
echo MANUAL 2021-04 Generate and Export Excel. No write.
exit /b 0
:next
findstr /x /c:"PASS CN_RESTART" result.log >nul || goto auth
if exist pending.txt goto pending
call :index
if errorlevel 1 goto failed
if "%stage%"=="5" goto done
if "%stage%"=="0" set "sample=seed"
if "%stage%"=="1" set "sample=add"
if "%stage%"=="2" set "sample=full"
if "%stage%"=="3" set "sample=full"
if "%stage%"=="4" set "sample=final"
"%ps%" -NoProfile -NonInteractive -Command "if((Get-Content -LiteralPath qa-name.txt -Raw).Trim() -cnotmatch '^AMS-QA-[a-f0-9]{10}$'){exit 1}"
if errorlevel 1 goto failed
>pending.txt echo %stage%
echo TARGET anime_song
type qa-name.txt
echo STEP %stage%
start "" "%exe%" --reports cases\%sample%
echo WAIT HUMAN. Close app then run verify.
exit /b 0
:index
set "stage=0"
for %%i in (1 2 3 4 5) do (
 findstr /x /c:"PASS STEP_%%i" result.log >nul && set "stage=%%i"
)
exit /b 0
:verify
if not exist pending.txt (
 echo STOP NO_PENDING_STEP
 exit /b 22
)
call :index
"%ps%" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop';function j($f){Get-Content -LiteralPath $f -Raw -Encoding UTF8|ConvertFrom-Json};function hash($x){[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($x))).Replace('-','').ToLower()};$i=[int]$env:stage;if([int](Get-Content pending.txt) -ne $i){exit 1};$n=(Get-Content qa-name.txt -Raw).Trim();if($n -cnotmatch '^AMS-QA-[a-f0-9]{10}$'){exit 1};$root=Join-Path $env:LOCALAPPDATA AnimeMusicSync;$sub=hash $n.ToLower();$hits=@(Get-ChildItem -Path ($root+'\Deliveries\*\'+$sub+'\response.json') -File);if($hits.Count -ne 1){exit 1};$folder=$hits[0].DirectoryName;$res=j $hits[0].FullName;$id=$res.playlist;if($res.status -ne 201 -or $id -cnotmatch '^p\.[A-Za-z0-9_-]+$'){exit 1};$a=(j ($folder+'\operation.json')).approval;$orders=@('1589936687,1537337838','1589936687,1537337838,1553035193','1589936687,1537337838,1553035193,1537337720','1589936687,1553035193,1537337720','1589936687,1537337720');if($a.folder -cne 'anime_song' -or $a.region -ne 'cn' -or $a.request.attributes.name -cne $n -or ($a.request.relationships.tracks.data.id -join ',') -ne $orders[0]){exit 1};if($i -eq 0){$r=j ((Get-ChildItem -LiteralPath $folder -Filter 'read-*.json'|Sort-Object Name|Select-Object -Last 1).FullName);$s=$r.result;if($r.id -cne $id -or !$s.name_matches -or !$s.private -or !$s.parent_matches -or !$s.ordered_ids_match -or $s.count -ne 2 -or $s.duplicates -ne 0){exit 1}}else{$base=$root+'\Appends\'+(hash $id);if(Test-Path -LiteralPath ($base+'\pending.json')){exit 1};$op=if($i -eq 1){hash (($orders[1].Split(',')|Sort-Object) -join ',')}else{hash ('edit:'+$orders[$i-1]+'>'+$orders[$i])};$dir=$base+'\'+$op;$a=j ($dir+'\operation.json');$r=j ((Get-ChildItem -LiteralPath $dir -Filter 'read-*.json'|Sort-Object Name|Select-Object -Last 1).FullName);if($a.playlist -cne $id -or $a.name -cne $n -or ($a.before -join ',') -ne $orders[$i-1] -or !$r.verified -or ($r.ordered_ids -join ',') -ne $orders[$i] -or (j ($dir+'\verified.json')).count -ne $r.ordered_ids.Count){exit 1}};exit 0" 2>nul
if errorlevel 1 goto pending
set /a stage+=1 >nul
>>result.log echo PASS STEP_%stage%
del /q pending.txt
echo PASS STEP_%stage%
if "%stage%"=="5" goto done
exit /b 0
:pending
echo STOP PENDING READ_ONLY NO_RESEND
exit /b 23
:done
echo DONE 2-3-4-3-2
exit /b 0
:status
if exist result.log type result.log
if exist pending.txt echo PENDING READ_ONLY NO_RESEND
exit /b 0
:needauto
echo STOP RUN_AUTO
exit /b 13
:failed
echo STOP TEST_FAILED
exit /b 20
