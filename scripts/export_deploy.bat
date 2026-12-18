@echo off
setlocal EnableExtensions

for %%I in ("%~dp0..") do set "REPO_ROOT=%%~fI"

if "%~1"=="" (
    for %%I in ("%REPO_ROOT%\..\redmine-rag-deploy") do set "DST=%%~fI"
) else (
    for %%I in ("%~1") do set "DST=%%~fI"
)

where git >nul 2>&1
if errorlevel 1 (
    echo [ERROR] git command not found in PATH.
    exit /b 1
)

where tar >nul 2>&1
if errorlevel 1 (
    echo [ERROR] tar command not found in PATH.
    exit /b 1
)

pushd "%REPO_ROOT%" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Failed to access repository root: %REPO_ROOT%
    exit /b 1
)

set "HEAD_SHA="
for /f "delims=" %%H in ('git rev-parse --short HEAD 2^>nul') do set "HEAD_SHA=%%H"
if "%HEAD_SHA%"=="" (
    echo [ERROR] Failed to resolve HEAD commit in %REPO_ROOT%.
    popd
    exit /b 1
)

set "HAS_DIRTY="
for /f "delims=" %%S in ('git status --short') do set "HAS_DIRTY=1"
if defined HAS_DIRTY (
    echo [WARN] Uncommitted changes exist and will NOT be included in HEAD export.
)

set "TMP_TAR=%TEMP%\redmine-rag-export-%RANDOM%.tar"
if exist "%TMP_TAR%" del /f /q "%TMP_TAR%" >nul 2>&1

git archive --format=tar --output="%TMP_TAR%" HEAD
if errorlevel 1 (
    echo [ERROR] git archive failed.
    if exist "%TMP_TAR%" del /f /q "%TMP_TAR%" >nul 2>&1
    popd
    exit /b 1
)

if exist "%DST%" (
    rmdir /s /q "%DST%"
    if exist "%DST%" (
        echo [ERROR] Failed to clean existing destination: %DST%
        del /f /q "%TMP_TAR%" >nul 2>&1
        popd
        exit /b 1
    )
)

mkdir "%DST%"
if errorlevel 1 (
    echo [ERROR] Failed to create destination directory: %DST%
    del /f /q "%TMP_TAR%" >nul 2>&1
    popd
    exit /b 1
)

tar -xf "%TMP_TAR%" -C "%DST%"
if errorlevel 1 (
    echo [ERROR] tar extraction failed.
    del /f /q "%TMP_TAR%" >nul 2>&1
    popd
    exit /b 1
)

del /f /q "%TMP_TAR%" >nul 2>&1
popd

echo [OK] Exported HEAD (%HEAD_SHA%) to %DST%
exit /b 0
