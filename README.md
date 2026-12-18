# redmine-rag

Redmineチケットの類似検索RAG。ruri-v3で埋め込み、問い合わせに近い過去チケットを上位5件返す。

![Redmine 類似チケット検索（redmine-rag）全体構成・データフロー](docs/images/redmine-rag-overview.png)

## 概要

社内Redmineのチケットを埋め込みベクトル化しておき、問い合わせ文を入力すると、意味的に近い過去チケットを関連性の高い順に表示するツールです（既定5件、画面で10件・20件も選択可）。各結果にはタイトル（チケットへのリンク）・カテゴリ・類似度・更新日時（JST）と、カスタムフィールド（現象・原因・対応）またはスニペットを表示します。

- 埋め込みモデル（`cl-nagoya/ruri-v3-310m`）は Python 内の `sentence-transformers`（PyTorch CPU）でローカル実行するため、チケット内容が外部サービスに送信されません
- プライベートチケット（`is_private: true`）は同期時に自動でエンベディング・DB保存の対象外とし、後からプライベートに変更されたチケットも検索対象から削除します（非公開チケットを閲覧できる API キーでは差分同期で、閲覧できない推奨構成の API キーでは整合性チェックで削除されるため、日次同期で `--prune` を併用します）
- `llama.cpp` や Ollama などの外部推論サーバーの構築・モデルの手動配置は不要です（初回実行時に Hugging Face Hub から自動ダウンロードされます）
- 検索UIは社内LAN内からブラウザでアクセスするシンプルなWebページです

設計の詳細（構成、データ設計、API仕様、セキュリティ運用、要確認事項）は [docs/design.md](docs/design.md) を参照してください。

## セットアップ

### 前提

- Windows 11、Python 3.12、uv
- RedmineのREST APIが有効で、APIキーを発行できること

### 手順

1. リポジトリをクローンし、依存パッケージをインストールする
   ```powershell
   uv sync
   ```
2. [.env.example](.env.example) を参考に、必要な環境変数をプロセス環境変数として設定する（アプリ本体は `.env` ファイルを読み込みません）
   - PowerShell での設定例（初回手動同期から WinSW と同じ `HF_HOME` を指定しておくとモデル再ダウンロードを防げます）:
     ```powershell
     $env:REDMINE_URL = "https://redmine.example.com"
     $env:REDMINE_API_KEY = "your-redmine-api-key"
     $env:REDMINE_PROJECT_ID = "support-project"
     $env:HF_HOME = "$PWD\cache\huggingface"
     ```
   - 同期バッチに必須: `REDMINE_URL`、`REDMINE_API_KEY`
   - 同期バッチの任意設定: `REDMINE_PROJECT_ID`（対象プロジェクトの識別子またはID）、`REDMINE_CUSTOM_FIELDS`（埋め込み対象カスタムフィールド、既定 `現象,原因,対応`）
   - 共通・任意（既定値あり）: `DB_PATH`（`./data/redmine_rag.db`）、`MAX_TEXT_LENGTH`（`4000`、埋め込み前に切り詰める文字数。検索画面・API の問い合わせ上限 4000 文字は固定で、この設定では変わりません）、`HOST`（`0.0.0.0`）、`PORT`（`8000`）
   - モデルキャッシュ（任意・推奨）: `HF_HOME`（Hugging Face のモデルキャッシュの場所。WinSW とタスクスケジューラで同じ**絶対パス**を指定します。相対パスは作業ディレクトリによって指す場所が変わります）、`HF_HUB_OFFLINE=1`（初回モデルダウンロード完了後に設定すると、以降の起動時に Hugging Face Hub へ問い合わせずローカルキャッシュのみを使用します）
   - APIサーバー保護・公開制御（任意・既定値あり）: `MAX_CONCURRENT_ENCODES`（推論並列数上限、既定 `1`）、`SEARCH_RATE_LIMIT_REQUESTS`（検索レート制限回数、`0` で無効、既定 `60`）、`SEARCH_RATE_LIMIT_WINDOW_SECONDS`（制限ウィンドウ秒数、既定 `60`）、`ENABLE_DOCS`（`/docs`・`/redoc`・`/openapi.json` の有効化、既定 `false`）
3. インデックスを作成する（初回のみ `cl-nagoya/ruri-v3-310m` 約1.2GBが Hugging Face Hub から自動ダウンロードされます）
   - WinSW 常駐サービス（既定 `LocalSystem`）とタスクスケジューラ間でキャッシュを共有するため、本番配置時は `HF_HOME` を共通の絶対パスに設定することを推奨します（詳細は [deploy/winsw/README.md](deploy/winsw/README.md) 参照）。
   - まず直近7日分だけで軽く疎通確認する場合:
     ```powershell
     uv run redmine-rag-sync --mode full --lookback-days 7 --no-reload
     ```
   - Redmine から全件（既定5年分）同期する場合（`full` モードは `updated_on` が変わらない既存チケットの再エンベディングをスキップするため、中断後の再開や再実行時も高速です。`full` が途中で失敗・中断した場合は、次の `incremental`（日次同期）が未取得分を自動で補います（その回は全件の一覧取得を行うため時間がかかります）。すぐ補いたい場合は `full` を再実行してください。**ただし `--force-reembed` を付けた `full` が中断した場合は、必ず `--force-reembed` を付けて `full` を再実行してください**（`incremental` は変更のないチケットを再計算しません）。`REDMINE_CUSTOM_FIELDS`・`MAX_TEXT_LENGTH`・埋め込みモデル等の設定変更を既存チケットへ反映する場合は `--force-reembed` を付与して全件強制再計算してください）:
     ```powershell
     uv run redmine-rag-sync --mode full --no-reload
     ```
   - ダミーデータでローカル動作確認する場合（投入先は本番とは別の `./data/redmine_rag_seed.db` が既定で、`DB_PATH` は参照しません。ダミーの ID は 10001 から始まるため、本番 DB には投入しないでください）:
     ```powershell
     uv run redmine-rag-seed --count 10
     $env:DB_PATH = ".\data\redmine_rag_seed.db"  # このウィンドウだけ検索サーバーの参照先をダミー用 DB にする
     ```
4. 検索サーバーを起動し、ブラウザで `http://127.0.0.1:8000`（LAN内からは `http://<サーバーIP>:8000`）へアクセスする
   ```powershell
   uv run redmine-rag-server
   ```
   - LAN 内の別 PC からアクセスする場合は、実行マシン（Windows 11）の Windows Defender ファイアウォールで `PORT`（既定 TCP `8000`）の受信を許可してください。
   - `POST /admin/reload` は `127.0.0.1` 宛てで呼び出されるため、`HOST` は既定の `0.0.0.0`（ローカル専用時は `127.0.0.1`）のままとし、特定の LAN IP には固定しないでください。

### 運用・検証用コマンド

- 日次差分更新＋整合性チェック（完了後に `POST /admin/reload` を実行）: `uv run redmine-rag-sync --mode incremental --prune`
- 整合性チェックのみ（削除・非公開化・権限変更分の除外）: `uv run redmine-rag-sync --mode prune`
- CPU推論ベンチマーク: `uv run redmine-rag-bench`
- Windows 11 でのサービス常駐（WinSW）およびタスクスケジューラ設定は [deploy/winsw/README.md](deploy/winsw/README.md) を参照してください
- **Slack 連携（任意）**:
  - Slack を使わない環境を分離するため、`slack-bolt` は optional dependency（`slack`）としています。Slack アダプタを使う環境では更新時も必ず `--extra slack` を付けて同期してください：
    ```powershell
    uv sync --extra slack
    uv run --extra slack redmine-rag-slack
    ```
  - アプリ作成時は [deploy/slack/manifest.yaml](deploy/slack/manifest.yaml) を使用し、WinSW サービス化・環境変数（`SLACK_BOT_TOKEN` / `SLACK_APP_TOKEN` / `SLACK_ALLOWED_CHANNEL_IDS`）は [deploy/winsw/README.md](deploy/winsw/README.md) を参照してください。
  - 監査ログ・フィードバック集計: `uv run --extra slack redmine-rag-slack-stats`

### Redmine APIキーの取得手順

1. （管理者確認）Redmine の「管理」→「設定」→「API」タブで、**「RESTによるWebサービスを有効にする」** が有効になっていることを確認する
2. 検索対象にしたい閲覧権限を持つユーザーで Redmine にログインし、画面右上の **「個人設定」**（`/my/account`）を開く
3. サイドバーの **「APIアクセスキー」** にある **「表示」** をクリックし、表示されたキーをコピーする（未発行または再発行したい場合は **「リセット」** を実行）
4. コピーした値を `REDMINE_API_KEY` に設定する（機密情報のため、リポジトリにコミットしないこと）

> 同期時にアプリ側で `is_private: true` のプライベートチケットは自動除外しますが、二重の安全策として、APIキー自体も「プライベートチケットの閲覧権限を持たない専用ユーザー」で発行することを推奨します（[docs/design.md](docs/design.md) 参照）。

## ライセンス

MIT License
