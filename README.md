# redmine-rag

Redmineチケットの類似検索RAG。ruri-v3で埋め込み、問い合わせに近い過去チケットを上位5件返す。

## 概要

社内Redmineのチケットを埋め込みベクトル化しておき、問い合わせ文を入力すると、意味的に近い過去チケットを関連性の高い順に5件（タイトルとURL）表示するツールです。

- 埋め込みモデル（`cl-nagoya/ruri-v3-310m`）は Python 内の `sentence-transformers`（PyTorch CPU）でローカル実行するため、チケット内容が外部サービスに送信されません
- `llama.cpp` や Ollama などの外部推論サーバーの構築・モデルの手動配置は不要です（初回実行時に Hugging Face Hub から自動ダウンロードされます）
- 検索UIは社内LAN内からブラウザでアクセスするシンプルなWebページです

設計の詳細（構成、データ設計、API仕様、セキュリティ運用、要確認事項）は [docs/design.md](docs/design.md) を参照してください。

## セットアップ

### 前提

- Windows 11、Python 3.12、uv
- RedmineのREST APIが有効で、APIキーを発行できること

### 手順

1. リポジトリをクローンし、`uv sync` で依存パッケージをインストール
2. `.env.example` をコピーして `.env` を作成し、RedmineのURLとAPIキーを設定
3. インデックス作成スクリプトを実行（初回のみ `cl-nagoya/ruri-v3-310m` 約1.2GBが Hugging Face Hub から自動ダウンロードされます）
4. 検索サーバーを起動し、ブラウザでアクセス

詳細は実装に合わせて追記します。

## ライセンス

MIT License
