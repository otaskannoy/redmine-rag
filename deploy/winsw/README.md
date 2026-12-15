# WinSW・タスクスケジューラ配置手順（Windows 11 / HX90）

APIサーバーの常駐化に **WinSW (Windows Service Wrapper)** を、定期同期バッチに **Windows タスクスケジューラ** を使うためのテンプレートです。

## 1. APIサーバーの常駐化（WinSW）

1. [WinSW Releases](https://github.com/winsw/winsw/releases) から `WinSW-x64.exe` を取得し、リポジトリルートに `redmine-rag-service.exe` として配置します。
2. [redmine-rag.xml](redmine-rag.xml) を同じディレクトリへ `redmine-rag-service.xml` としてコピーし、必要に応じて `DB_PATH`・`MAX_TEXT_LENGTH`・`HOST`・`PORT` を調整します。
   - **APIキー（`REDMINE_API_KEY`）や `REDMINE_URL` は検索APIサーバーには不要**なため、XMLには記載しないでください。
   - `redmine-rag-server.exe` は `<env>` の `HOST` / `PORT` を自動読み込みし、設計仕様どおり Uvicorn を `--workers 1` で起動します。
3. 管理者権限の PowerShell でサービスを登録・起動します。

```powershell
.\redmine-rag-service.exe install
.\redmine-rag-service.exe start
.\redmine-rag-service.exe status
```

停止・アンインストール時は以下を実行します。

```powershell
.\redmine-rag-service.exe stop
.\redmine-rag-service.exe uninstall
```

## 2. 定期同期・整合性チェック（タスクスケジューラ）

日次差分更新（`--mode incremental`）および定期的な削除・権限変更分の除外（`--mode prune`）は、Windows タスクスケジューラから実行します。

- 実行プログラム: `<リポジトリパス>\.venv\Scripts\redmine-rag-sync.exe`
- 開始場所: `<リポジトリパス>`
- 環境変数（タスク実行ユーザーの環境変数またはラッパースクリプト外部で設定し、リポジトリへコミットしないこと）:
  - `REDMINE_URL`
  - `REDMINE_API_KEY`
  - `REDMINE_PROJECT_ID`（対象プロジェクトの識別子またはID・任意）
  - `REDMINE_CUSTOM_FIELDS`（既定 `現象,原因,対応`）
  - `DB_PATH`（WinSW と同じパスを指定）
  - `MAX_TEXT_LENGTH`（既定 `4000`）
  - `PORT`（既定 `8000`、`POST http://127.0.0.1:<PORT>/admin/reload` の宛先決定に使用）

### 引数例

- **初回全件投入**（手動実行時、サーバー未起動なら `--no-reload` を付与）:
  ```powershell
  uv run redmine-rag-sync --mode full --no-reload
  ```
- **日次差分更新**（毎日深夜に実行、完了後に自動で `POST /admin/reload` を実行）:
  ```text
  --mode incremental
  ```
- **週次整合性チェック**（削除済み・権限変更されたチケットを DB から除外しリロード）:
  ```text
  --mode prune
  ```
