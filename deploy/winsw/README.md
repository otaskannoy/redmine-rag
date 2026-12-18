# WinSW・タスクスケジューラ配置手順（Windows 11）

APIサーバーの常駐化に **WinSW (Windows Service Wrapper)** を、定期同期バッチに **Windows タスクスケジューラ** を使うためのテンプレートです。

## 1. APIサーバーの常駐化（WinSW）

1. [WinSW Releases](https://github.com/winsw/winsw/releases) から `WinSW-x64.exe` を取得し、リポジトリルートに `redmine-rag-service.exe` として配置します。
2. [redmine-rag.xml](redmine-rag.xml) を同じディレクトリへ `redmine-rag-service.xml` としてコピーし、必要に応じて `DB_PATH`・`MAX_TEXT_LENGTH`・`HOST`・`PORT`・`HF_HOME` を調整します。
   - **APIキー（`REDMINE_API_KEY`）や `REDMINE_URL` は検索APIサーバーには不要**なため、XMLには記載しないでください。
   - `redmine-rag-server.exe` は `<env>` の `HOST` / `PORT` を自動読み込みし、設計仕様どおり Uvicorn を `--workers 1` で起動します。
   - 定期同期からの `POST http://127.0.0.1:<PORT>/admin/reload` を通すため、`HOST` は既定の `0.0.0.0`（または `127.0.0.1`）のままとし、特定の LAN IP には固定しないでください。LAN 内の別 PC からアクセスする場合は、Windows Defender ファイアウォールで `PORT`（既定 TCP `8000`）の受信許可を追加してください。
   - **Hugging Face モデルキャッシュの共有（重要）**: WinSW の既定実行アカウントは `LocalSystem` であり、タスクスケジューラ（通常ユーザー）とユーザープロファイルが異なります。`HF_HOME` を `%BASE%\cache\huggingface` のような共通ディレクトリに固定し、双方のアカウントに `cache/` および `data/` への読み書き権限を付与してください（または WinSW サービスのログオンアカウントをタスク実行ユーザーと統一してください）。これにより約1.2GBのモデル二重ダウンロードやオフライン起動時のキャッシュ不整合を防げます。初回モデルダウンロード完了後は、`redmine-rag-service.xml` に `<env name="HF_HUB_OFFLINE" value="1" />` を追加しておくと、起動時の Hugging Face Hub 問い合わせを完全に抑止できます。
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

日次の差分更新と、削除・非公開化・権限変更分の除外（整合性チェック）は、Windows タスクスケジューラから `--mode incremental --prune` で毎日実行します。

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
  - `HF_HUB_OFFLINE`（任意、初回モデルダウンロード完了後に `1` を設定推奨。Hugging Face Hub へのアクセスを抑止しローカルキャッシュのみ使用）

### 引数例

- **初回全件投入**（手動実行時、サーバー未起動なら `--no-reload` を付与。`full` は既定で DB 上の `updated_on` と一致する既存チケットの再エンベディングをスキップするため、設定変更後に全件再計算する場合は `--force-reembed` を併用）:
  ```powershell
  uv run redmine-rag-sync --mode full --no-reload
  ```
  - `full` が途中で失敗・中断した場合は、次の日次同期（`incremental`）が未取得分を自動で補います。その回は全件の一覧取得（約4分）と未取得分の埋め込みのため、通常より時間がかかります。すぐ補いたい場合は `full` を再実行してください（既存チケットの再埋め込みはスキップされるため短時間で済みます）。
  - 自動で補うのは既定の期間（5年）で同期した場合です。`full` が中断した後、日次同期より先に短い `--lookback-days` を付けた `incremental` を手動実行すると、その期間だけ取得して完了扱いになり、残りは補われません。その場合は既定の期間で `full` を再実行してください。
  - 同期カーソルを持たない古いバージョンの DB では、更新後の最初の日次同期が一度だけ全件の一覧取得になり、通常より時間がかかります（変更のないチケットは再埋め込みしません）。
  - `--force-reembed` を付けた `full` が中断した場合は、必ず `--force-reembed` を付けて `full` を再実行してください。日次同期は変更のないチケットを再計算しないため、再計算前のベクトルが混在したまま残ります。
- **日次差分更新＋整合性チェック**（毎日深夜に実行。差分更新の後に、削除済み・非公開化・権限変更されたチケットを DB から除外し、完了後に自動で `POST /admin/reload` を実行）:
  ```text
  --mode incremental --prune
  ```
  - 推奨構成（非公開チケットを閲覧できない専用ユーザーの API キー）では、非公開化されたチケットは差分更新の応答に現れず、整合性チェックでのみ削除されます。`--prune` を付けないと、非公開化の反映が次の整合性チェックまで遅れます。
  - 整合性チェックは公開チケット ID 一覧（更新日5年以内）を全ページ取得するため、参考実測環境（Ryzen 9 5900HX / 32GB / Windows 11）で約4分かかります（埋め込みは行いません）。
  - 安全ガードとして、Redmine が0件を返した場合（`--allow-empty-prune` で解除）や削除率が 50% を超える場合（`--max-prune-ratio` / `--force-prune` で解除）は中断し、タスクは失敗で終了します。中断しても差分更新の結果は DB に保存済みですが、削除が0件のまま中断した場合は `POST /admin/reload` が実行されないため、検索画面への反映は次に同期が成功するまで遅れます（すぐ反映したい場合は、`--prune` を付けずに `--mode incremental` を手動実行すると再読込されます。中断の原因は別途確認します）。
- **整合性チェックのみ**（手動で確認したい場合）:
  ```text
  --mode prune
  ```

## 3. Slack アダプタの常駐化（WinSW・任意）

Slack Socket Mode アダプタ（`redmine-rag-slack`）を併用する場合は、検索サーバーとは別サービスとして 2 つ目の WinSW サービスを登録します。

1. 先に Slack 依存を含めて同期します（**注意**: 以後のアップデート時も `--extra slack` を付けずに `uv sync` すると `slack-bolt` が削除されるため、必ず `--extra slack` を付けて実行してください）：
   ```powershell
   uv sync --extra slack
   ```
2. `WinSW-x64.exe` をリポジトリルートへ `redmine-rag-slack-service.exe` としてコピーし、[redmine-rag-slack.xml](redmine-rag-slack.xml) を `redmine-rag-slack-service.xml` としてコピーします（いずれも `.gitignore` 対象）。
3. `redmine-rag-slack-service.xml` の `SLACK_BOT_TOKEN`・`SLACK_APP_TOKEN`・`SLACK_ALLOWED_CHANNEL_IDS` を実値に書き換えます（テンプレート XML には実トークン・実チャンネル ID を記入しないでください）。
   - `SLACK_ALLOWED_CHANNEL_IDS` が空のまま起動すると、安全側（全員拒否）として動作します。
4. 管理者権限の PowerShell でサービスを登録・起動します：
   ```powershell
   .\redmine-rag-slack-service.exe install
   .\redmine-rag-slack-service.exe start
   .\redmine-rag-slack-service.exe status
   ```
5. 集計確認（`redmine-rag-slack-stats`）：
   ```powershell
   uv run --extra slack redmine-rag-slack-stats
   ```

## 4. 最新版の適用（アップデート手順）

稼働中の実行ホストへ最新版を反映する手順です（Windows ではサービス起動中に `.exe` を上書きできないため、必ずサービスを停止してから `uv sync` を実行します）。

1. 開発 PC 側で [scripts/export_deploy.bat](../../scripts/export_deploy.bat) を実行して配布用フォルダ（既定 `..\redmine-rag-deploy`）を作成します（実行ホスト上で直接 `git pull` できる場合はそれで構いません）。
2. 実行ホストの管理者権限 PowerShell（リポジトリルート）で、稼働中の WinSW サービスを停止します：
   ```powershell
   .\redmine-rag-slack-service.exe stop   # Slack アダプタ併用時
   .\redmine-rag-service.exe stop
   ```
3. 配布用フォルダの中身をリポジトリルートへ上書きコピーします（既存の `data\`、`cache\`、`logs\`、`*-service.exe` / `.xml` はそのまま保持されます）。
4. 依存パッケージとアプリ本体を同期します（**Slack アダプタ併用時は必ず `--extra slack` を付与**してください）：
   ```powershell
   uv sync --extra slack   # 検索サーバー単体構成の場合は uv sync
   ```
5. サービスを起動し、稼働とヘルスチェック（必要に応じて Slack `/redmine` 応答）を確認します：
   ```powershell
   .\redmine-rag-service.exe start
   .\redmine-rag-slack-service.exe start   # Slack アダプタ併用時
   Get-Service -Name "redmine-rag","redmine-rag-slack" | Select-Object Name, Status, StartType
   Invoke-RestMethod http://127.0.0.1:8000/health
   ```
