# WinSW・タスクスケジューラ配置手順（Windows 11 / HX90）

APIサーバーの常駐化に **WinSW (Windows Service Wrapper)** を、定期同期バッチに **Windows タスクスケジューラ** を使うためのテンプレートです。

## 1. APIサーバーの常駐化（WinSW）

1. [WinSW Releases](https://github.com/winsw/winsw/releases) から `WinSW-x64.exe` を取得し、リポジトリルートに `redmine-rag-service.exe` として配置します。
2. [redmine-rag.xml](redmine-rag.xml) を同じディレクトリへ `redmine-rag-service.xml` としてコピーし、必要に応じて `DB_PATH`・`MAX_TEXT_LENGTH`・`HOST`・`PORT`・`HF_HOME` を調整します。
   - **APIキー（`REDMINE_API_KEY`）や `REDMINE_URL` は検索APIサーバーには不要**なため、XMLには記載しないでください。
   - `redmine-rag-server.exe` は `<env>` の `HOST` / `PORT` を自動読み込みし、設計仕様どおり Uvicorn を `--workers 1` で起動します。
   - 定期同期からの `POST http://127.0.0.1:<PORT>/admin/reload` を通すため、`HOST` は既定の `0.0.0.0`（または `127.0.0.1`）のままとし、特定の LAN IP には固定しないでください。LAN 内の別 PC からアクセスする場合は、Windows Defender ファイアウォールで `PORT`（既定 TCP `8000`）の受信許可を追加してください。
   - **Hugging Face モデルキャッシュの共有（重要）**: WinSW の既定実行アカウントは `LocalSystem` であり、タスクスケジューラ（通常ユーザー）とユーザープロファイルが異なります。`HF_HOME` を `%BASE%\cache\huggingface` のような共通ディレクトリに固定し、双方のアカウントに `cache/` および `data/` への読み書き権限を付与してください（または WinSW サービスのログオンアカウントをタスク実行ユーザーと統一してください）。これにより約1.2GBのモデル二重ダウンロードやオフライン起動時のキャッシュ不整合を防げます。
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
- 環境変数（**タスクスケジューラで「タスク実行時」に設定する Windows ユーザー自身の環境変数**、またはラッパースクリプト外部で設定し、リポジトリへコミットしないこと。対話的に作業した別のユーザーのユーザー環境変数に設定しても、実行ユーザーが異なると参照されません）:
  - `REDMINE_URL`
  - `REDMINE_API_KEY`
  - `REDMINE_PROJECT_ID`（対象プロジェクトの識別子またはID・任意）
  - `REDMINE_CUSTOM_FIELDS`（既定 `現象,原因,対応`）
  - `DB_PATH`（WinSW と同じパスを指定）
  - `MAX_TEXT_LENGTH`（既定 `4000`）
  - `PORT`（既定 `8000`、`POST http://127.0.0.1:<PORT>/admin/reload` の宛先決定に使用）
  - `HF_HOME`（WinSW と同じ `<リポジトリパス>\cache\huggingface` を指定してモデルキャッシュを共有）

### 引数例

- **初回全件投入**（手動実行時、サーバー未起動なら `--no-reload` を付与。`full` は既定で DB 上の `updated_on` と一致する既存チケットの再エンベディングをスキップするため、設定変更後に全件再計算する場合は `--force-reembed` を併用）:
  ```powershell
  uv run redmine-rag-sync --mode full --no-reload
  ```
- **日次差分更新**（毎日深夜に実行、完了後に自動で `POST /admin/reload` を実行）:
  ```text
  --mode incremental
  ```
- **週次整合性チェック**（削除済み・権限変更されたチケットを DB から除外しリロード。安全ガードとして削除率 50% 超では中断するため、意図的な大量削除時は `--max-prune-ratio` または `--force-prune` を使用）:
  ```text
  --mode prune
  ```
