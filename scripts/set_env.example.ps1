<#
.SYNOPSIS
    HX90 (Windows 11 PowerShell) 向け環境変数設定スクリプトのサンプル。

.DESCRIPTION
    本ファイルはテンプレートです。APIキーや社内URLなどの実値を直接記入して
    Git 管理下へ置いたりコミットしたりしないでください。

    [使い方]
    1. リポジトリ外（例: D:\redmine-rag-env.ps1）へコピーし、実値を記入する。
         Copy-Item .\scripts\set_env.example.ps1 D:\redmine-rag-env.ps1

    2. 初回のみ、PowerShell のスクリプト実行を許可する（未設定の場合）。
         Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

    3. 現在の PowerShell ウィンドウだけに設定を読み込む（検証・手動実行向け）。
       ※ 先頭のドットと半角スペース（ドットソース実行）を忘れないこと。
         . D:\redmine-rag-env.ps1

    4. Windows のユーザー環境変数にも永続登録する（タスクスケジューラ向け）。
         . D:\redmine-rag-env.ps1 -Persist

    5. 反映確認（APIキー以外の主要変数を確認）。
         Get-ChildItem Env:HF_HOME, Env:DB_PATH, Env:REDMINE_URL, Env:REDMINE_PROJECT_ID, Env:MAX_TEXT_LENGTH
#>

param(
    [switch]$Persist
)

$vars = [ordered]@{
    HF_HOME            = "D:\redmine-rag\cache\huggingface"
    DB_PATH            = "D:\redmine-rag\data\redmine_rag.db"
    REDMINE_URL        = "https://redmine.example.com"
    REDMINE_API_KEY    = "your-redmine-api-key"
    REDMINE_PROJECT_ID = "support-project"
    MAX_TEXT_LENGTH    = "4000"
    HOST               = "0.0.0.0"
    PORT               = "8000"
    # REDMINE_CUSTOM_FIELDS は既定値（現象,原因,対応）を使うため未指定でOK
}

foreach ($entry in $vars.GetEnumerator()) {
    Set-Item -Path "Env:$($entry.Key)" -Value $entry.Value
    if ($Persist) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "User")
    }
}

if ($Persist) {
    Write-Host "[OK] 現在のウィンドウと Windows ユーザー環境変数へ登録しました。" -ForegroundColor Green
} else {
    Write-Host "[OK] 現在の PowerShell ウィンドウへ環境変数を読み込みました。" -ForegroundColor Green
}
