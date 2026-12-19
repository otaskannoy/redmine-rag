# 開発ログ 第1巻

- 前巻：なし
- 開始理由：新規開始
- [ログ運用ガイド](README.md)

## 20261215-r4k8m2

- 日時：2026-12-15 20:35 +09:00
- 担当：メンテナー（人）、AI（計画・設計相談・フェーズ1実装）
- テーマ：開発環境・運用ルール策定とフェーズ1（ruri-v3ベンチマーク）実装
- 課題：phase-1-benchmark
- 確認した統合先のコミット：a9b0e63
- 前提・参照：[docs/design.md](../design.md)、[AGENTS.md](../../AGENTS.md)
- 引継ぎ：フェーズ1の土台およびベンチマークスクリプト一式を作成済み。次は WSL に `uv` を導入して `uv sync`・全単体テスト・lint・型チェックを通し、HX90 実機で `ruri-v3-310m` ベンチマークを実測する。

### [DECISION] 開発環境・開発ログ・品質管理ツールの採用方針

- 承認者と根拠：メンテナー（2026-12-15 対話にて承認）
- 適用範囲と反映先：
  - 開発は WSL2（`virtiofs=true` 有効化済み）で行い、本番実行環境は Windows 11（Minisforum HX90）ネイティブとする（[docs/design.md](../design.md) セクション2に反映）。
  - チーム開発ログ運用ガイドを導入し、1人メンテナンスのためサブディレクトリを省略して `docs/devlog/devlog-0001.md` と `docs/devlog/handover.md` を `docs/devlog/` 直下に配置する（[docs/devlog/README.md](README.md)、[AGENTS.md](../../AGENTS.md) に反映）。
  - テスト・品質管理ツールとして `pytest` + `httpx`、`ruff`、`mypy`（標準＋外部未対応ライブラリ無視設定）を採用する（[docs/design.md](../design.md) セクション6.1、[pyproject.toml](../../pyproject.toml) に反映）。

### [FACT] フェーズ1ファイル一式の作成と検証結果

- 作成・更新ファイル：
  - 設定・テンプレート：[.python-version](../../.python-version)、[.gitignore](../../.gitignore)、[.gitattributes](../../.gitattributes)、[.env.example](../../.env.example)、[pyproject.toml](../../pyproject.toml)
  - ドキュメント・運用：[docs/design.md](../design.md)、[docs/devlog/README.md](README.md)、[AGENTS.md](../../AGENTS.md)
  - 実装・スクリプト：[src/redmine_rag/__init__.py](../../src/redmine_rag/__init__.py)、[src/redmine_rag/embedding.py](../../src/redmine_rag/embedding.py)、[src/redmine_rag/benchmark.py](../../src/redmine_rag/benchmark.py)、[scripts/benchmark_ruri.py](../../scripts/benchmark_ruri.py)
  - テスト：[tests/test_embedding.py](../../tests/test_embedding.py)、[tests/test_benchmark.py](../../tests/test_benchmark.py)
- 実行した検証（WSL2 Ubuntu、`/usr/bin/python3` 3.14.4、`pytest` 9.0.2、`uv` 未導入・`numpy` 未導入環境）：
  - `pyproject.toml` 構文検証（`tomllib.loads`）：成功（`redmine-rag`、依存9件、`dev` グループ `mypy`/`pytest`/`ruff`）。
  - `python3 -m py_compile`（`src/redmine_rag/*.py`, `scripts/benchmark_ruri.py`, `tests/*.py`）：終了コード 0。
  - `PYTHONPATH=src python3 -m pytest tests/test_embedding.py tests/test_benchmark.py -k "not fake_encoder" -v`：22 passed, 2 deselected（`fake_encoder` を含む2件は `numpy` 依存のため除外）。
  - `PYTHONPATH=src python3 scripts/benchmark_ruri.py --help`：終了コード 0、CLIヘルプ表示を確認。
  - `ls -la .env*`：`.env.example` のみ存在し、`.env` は未作成であることを確認。
- 未実施・未検証の範囲：
  - WSL に `uv` が未導入のため、`uv sync`（Python 3.12 + CPU版PyTorch環境構築）、`uv run pytest`（`numpy` 使用の2件含む全24件）、`uv run ruff check`、`uv run mypy src tests scripts` は未実施。
  - HX90 実機での `cl-nagoya/ruri-v3-310m` 推論ベンチマークは未実施。

### [OPEN] WSLでのフルテスト・静的解析とHX90実機ベンチマーク

- 確認済みの範囲：純粋Pythonロジックの単体テスト22件・構文チェック・CLIヘルプ出力を確認済み。
- 次の作業と担当：
  1. メンテナー：WSL に `uv` を導入し、`uv sync`・`uv run pytest`・`uv run ruff check .`・`uv run mypy src tests scripts` を実行する。
  2. メンテナー：HX90 実機（Windows 11）で `uv sync` 後、`uv run redmine-rag-bench` を実行して 1クエリレイテンシ・11,000件推定所要時間を実測する（[docs/design.md](../design.md) セクション5.2）。

## 20261215-v7n2q4

- 日時：2026-12-15 20:46 +09:00
- 担当：メンテナー（人）、AI（uvセットアップ・検証・README追記・運用追記）
- テーマ：WSLでのuv環境構築・pytest/ruff検証・READMEへのモデル実行方式明記
- 課題：phase-1-benchmark
- 確認した統合先のコミット：a9b0e63
- 前提・参照：[20261215-r4k8m2](devlog-0001.md#20261215-r4k8m2)、[README.md](../../README.md)、[AGENTS.md](../../AGENTS.md)
- 引継ぎ：WSL での `uv sync`・`pytest`（24件）・`ruff`・`mypy` の全チェック通過を確認済み。残タスクは HX90 実機でのベンチマーク計測。

### [DECISION] モデル実行方式の確認とログ随時記録ルールの追加

- 承認者と根拠：メンテナー（2026-12-15 対話にて承認・指示）
- 適用範囲と反映先：
  - 埋め込み実行方式は現行設計どおり Python 内の `sentence-transformers`（PyTorch CPU、`cl-nagoya/ruri-v3-310m`）を維持し、`llama.cpp` 等の外部推論サーバーやモデルの手動配置は行わない（[README.md](../../README.md) に明記）。
  - 開発ログは利用制限等でのLLM切替に備え、判断・検証の区切りがついた時点でこまめに `devlog` と `handover.md` を更新する（[AGENTS.md](../../AGENTS.md) に追記）。

### [FACT] WSLでのuv環境構築とpytest・ruff検証結果

- `uv` 導入：`/home/plk/.local/bin/uv`（`uv 0.13.15 (x86_64-unknown-linux-gnu)`）。
- `uv sync` 結果：成功（`CPython 3.12.16`、66パッケージインストール、`uv.lock` 生成）。
  - `uv run python` による実測確認：`3.12.16 2.15.0+cpu cuda= False numpy= 2.5.5`（`sentence-transformers==6.3.0`、`transformers==5.27.1`、`pytest==9.2.0`、`ruff==0.17.7`、`mypy==2.4.1`）。
- ドキュメント更新：[README.md](../../README.md) に `sentence-transformers`（PyTorch CPU）ローカル実行・外部推論サーバー不要・初回自動ダウンロードの旨を追記。
- 実行済みチェック：
  - `uv run pytest -v`：`24 passed in 10.08s`（`fake_encoder` 2件を含む全24件通過）。
  - `uv run ruff check .`：`All checks passed!`（終了コード 0）。
  - `uv run mypy src tests scripts`：`Success: no issues found in 6 source files`（終了コード 0）。

### [OPEN] HX90実機ベンチマーク

- 確認済みの範囲：WSL 上で `uv sync`・`pytest`（24件全通過）・`ruff check .`・`mypy src tests scripts` の全チェック通過を確認済み。
- 次の作業と担当：
  1. メンテナー：HX90 実機（Windows 11）で `uv sync` 後、`uv run redmine-rag-bench` を実行して 1クエリレイテンシ・11,000件推定所要時間を実測する（[docs/design.md](../design.md) セクション5.2）。

## 20261215-b3m9x5

- 日時：2026-12-15 21:00 +09:00
- 担当：メンテナー（人）、AI（ベンチマーク実行・結果記録）
- テーマ：開発機（WSL2 / Core Ultra 7 155H）での ruri-v3-310m 実モデル疎通・参考ベンチマーク計測
- 課題：phase-1-benchmark
- 確認した統合先のコミット：85a351e（ローカル `main`、`origin/main` は `a9b0e63`）
- 前提・参照：[20261215-v7n2q4](devlog-0001.md#20261215-v7n2q4)、[docs/design.md](../design.md)
- 引継ぎ：開発機（WSL2）での実モデル疎通と参考値計測が完了。検索レイテンシは合計約121msと十分高速。11,000件バッチ推定は合成長文1/3混在条件で約8時間43分となったため、HX90実機での本計測時に `max_text_length`（2000 vs 4000）や必要に応じた ONNX Runtime 化を比較検討できる状態。

### [FACT] 開発機（WSL2）での cl-nagoya/ruri-v3-310m ベンチマーク実測結果（参考値）

- 実行コマンド：`/home/plk/.local/bin/uv run redmine-rag-bench --num-docs 100 --num-queries 20 --total-issues 11000 --json-out /tmp/bench_wsl.json`（終了コード 0、所要時間 6m20s）
- 実行環境（開発機・参考値であり HX90 本番実測ではない）：
  - OS / CPU：`Linux 6.18.58.1-microsoft-standard-WSL2 (x86_64) / logical_cpus=22`（FMV Note U / Core Ultra 7 155H）
  - Python / Torch：`3.12.16 / threads=11`（`torch 2.15.0+cpu`、`sentence-transformers 6.3.0`、`transformers 5.27.1`）
  - モデル設定：`cl-nagoya/ruri-v3-310m (device=cpu, batch_size=16, max_text_length=4000)`
- 計測値：
  - モデル読込：`89.97 s`（初回 1.26GB ダウンロード込み）、`warmup: 0.10 s`
  - 文書埋め込み：`100 件 -> 285.22 s (0.35 docs/s, 2852.2 ms/doc)`（※合成サンプルの1/3が4,000文字上限のログ付き長文）
  - 全件推定時間：`11,000 件 -> 31374.7 s (522分54.7秒)`（約8時間43分）
  - ベクトル検証：`shape=(100, 768), dtype=float32, mean_l2_norm=1.000000`
  - クエリ推論（20回）：`mean=116.0 ms, p50=112.8 ms, p95=136.8 ms (min=98.8, max=141.4)`
  - 行列積検索（11,000件, `top_k=5`）：`mean=5.09 ms, p50=3.69 ms, p95=10.45 ms (min=2.17, max=20.35)`

### [PROPOSAL] 初期バッチ時間短縮の検証候補（未承認）

- 理由：検索レイテンシ（クエリ推論 mean 116.0 ms ＋ 行列積検索 mean 5.09 ms）は十分高速である一方、長文混在時のバッチ推定時間は約8時間43分となったため。
- 確認方法：HX90 実機での本計測時に、`MAX_TEXT_LENGTH` の短縮（例: `2000` vs `4000`）や `--threads` 調整、必要に応じて `sentence-transformers` の ONNX Runtime バックエンドを比較計測する。

### [OPEN] HX90実機ベンチマーク

- 確認済みの範囲：開発機（WSL2）での実モデル疎通および参考値計測は完了。HX90 実機（Windows 11）での計測は未実施。
- 次の作業と担当：
  1. メンテナー：HX90 実機（Windows 11）で `uv sync` 後、`uv run redmine-rag-bench` を実行して 1クエリレイテンシ・11,000件推定所要時間を実測する（[docs/design.md](../design.md) セクション5.2）。

## 20261215-p2f8k1

- 日時：2026-12-15 21:07 +09:00
- 担当：メンテナー（人）、AI（フェーズ2実装・テスト・検証）
- テーマ：フェーズ2（SQLite・ダミーデータ投入・FastAPI・HTML/JS UI）の実装と単体/APIテスト
- 課題：phase-2-api-ui
- 確認した統合先のコミット：83d2b3a（ローカル `main`、`origin/main` は `a9b0e63`）
- 前提・参照：[20261215-b3m9x5](devlog-0001.md#20261215-b3m9x5)、[docs/design.md](../design.md)
- 引継ぎ：フェーズ2一式（SQLite WAL + `issues` テーブル、ダミー投入コマンド、FastAPI `/search`・`/admin/reload`・`/health`、素のHTML/JS UI、単体・APIテスト）を実装し、`pytest`（46件）・`ruff`・`mypy` 全通過を確認済み。未コミット状態で残しているため、確認・コミット後にブラウザでの手動UI確認やフェーズ3（Redmine同期バッチ・WinSW設定XML）へ進める。

### [FACT] フェーズ2の実装内容と検証結果

- 実装・更新ファイル：
  - 設定・DB・検索：[src/redmine_rag/config.py](../../src/redmine_rag/config.py)、[src/redmine_rag/db.py](../../src/redmine_rag/db.py)、[src/redmine_rag/search.py](../../src/redmine_rag/search.py)
  - API・UI：[src/redmine_rag/api.py](../../src/redmine_rag/api.py)、[src/redmine_rag/static/index.html](../../src/redmine_rag/static/index.html)
  - ダミーデータ投入：[src/redmine_rag/seed.py](../../src/redmine_rag/seed.py)、[scripts/seed_dummy_data.py](../../scripts/seed_dummy_data.py)
  - パッケージ定義：[pyproject.toml](../../pyproject.toml)（`redmine-rag-seed`、`redmine-rag-server` を追加し `uv sync --offline` で反映）
  - テスト：[tests/test_config.py](../../tests/test_config.py)、[tests/test_db.py](../../tests/test_db.py)、[tests/test_search.py](../../tests/test_search.py)、[tests/test_api.py](../../tests/test_api.py)、[tests/test_seed.py](../../tests/test_seed.py)
- 実行済み検証（最終編集後に実施）：
  - `uv run pytest -v`：`46 passed in 14.22s`（`/health`、`/search`、`/admin/reload` の `127.0.0.1` / `::1` 許可・その他 `403`、SQLite WAL・UPSERT・アトミックリロード、UI配信、ダミー投入を含む全46件。ただし API/検索テストは高速化のためフェイクエンコーダ使用）。
  - `uv run ruff check .`：`All checks passed!`（終了コード 0）。
  - `uv run mypy src tests scripts`：`Success: no issues found in 17 source files`（終了コード 0）。
- 未実施・未確認の範囲：
  - ブラウザ実画面での手動UI操作確認（`uv run redmine-rag-seed` ＋ `uv run redmine-rag-server`）。
  - フェーズ3（Redmine REST API 同期・差分更新バッチ、WinSW XMLテンプレート）。

### [OPEN] 手動UI確認・HX90実機計測・フェーズ3着手

- 確認済みの範囲：フェーズ2の自動テスト（フェイクエンコーダ使用）・Linter・型チェック全通過。
- 次の作業と担当：
  1. メンテナー：必要に応じ `uv run redmine-rag-seed` と `uv run redmine-rag-server` でブラウザ上の検索UIを手動確認する。
  2. メンテナー：HX90 実機（Windows 11）で `uv run redmine-rag-bench` を実行し、本番実測値を取得する（[docs/design.md](../design.md) セクション5.2）。
  3. メンテナー／AI：フェーズ3（Redmine REST API 同期・差分更新バッチ、WinSW用XMLテンプレート）の実装に進む。

## 20261215-p3s4m7

- 日時：2026-12-15 21:21 +09:00
- 担当：メンテナー（人）、AI（フェーズ3実装・テスト・検証）
- テーマ：フェーズ3（Redmine REST API同期・差分更新・整合性チェックバッチ、WinSW XMLテンプレート）の実装と検証
- 課題：phase-3-sync-winsw
- 確認した統合先のコミット：bacb8bb（ローカル `main`、`origin/main` は `a9b0e63`）
- 前提・参照：[20261215-p2f8k1](devlog-0001.md#20261215-p2f8k1)、[docs/design.md](../design.md)
- 引継ぎ：フェーズ3（`httpx` Redmine RESTクライアント、全件・差分・整合性チェックバッチ、同期後 `POST /admin/reload`、WinSW XMLテンプレート・運用手順、単体テスト）を実装し、`pytest`（58件）・`ruff`・`mypy`（22ファイル）全通過を確認済み（未コミット）。次は変更確認・コミット後、実 Redmine 環境との疎通・要確認事項の確認（セクション5）および HX90 実機ベンチマーク・WinSW 導入へ進む。

### [FACT] フェーズ3の実装内容と検証結果

- 実装・更新ファイル：
  - DB・設定拡張：[src/redmine_rag/db.py](../../src/redmine_rag/db.py)（`get_latest_updated_on`、`list_issue_ids`、`delete_issues`）、[src/redmine_rag/config.py](../../src/redmine_rag/config.py)（`SyncConfig`、`load_sync_config`）
  - Redmineクライアント・同期バッチ：[src/redmine_rag/redmine.py](../../src/redmine_rag/redmine.py)、[src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)、[scripts/sync_redmine.py](../../scripts/sync_redmine.py)
  - パッケージ定義：[pyproject.toml](../../pyproject.toml)（`redmine-rag-sync` を追加し `uv sync --offline` で反映）
  - WinSWテンプレート・手順：[deploy/winsw/redmine-rag.xml](../../deploy/winsw/redmine-rag.xml)、[deploy/winsw/README.md](../../deploy/winsw/README.md)
  - テスト：[tests/test_config.py](../../tests/test_config.py)、[tests/test_db.py](../../tests/test_db.py)、[tests/test_redmine.py](../../tests/test_redmine.py)、[tests/test_sync.py](../../tests/test_sync.py)
- 実行済み検証（最終編集後に実施）：
  - `uv sync --offline`：成功（`redmine-rag-sync` エントリポイント反映）。
  - `uv run pytest -v`：`58 passed in 13.49s`（`httpx.MockTransport` とフェイクエンコーダによりページネーション・リトライ・APIキー非漏洩・全件/差分/prune・空応答ガード・`/admin/reload`・WinSW XML検証を確認）。
  - `uv run ruff check .`：`All checks passed!`（終了コード 0）。
  - `uv run mypy src tests scripts`：`Success: no issues found in 22 source files`（終了コード 0）。
- 未実施・未確認の範囲：
  - 実 Redmine サーバーとの接続・レート制限・プライベートチケット権限確認（[docs/design.md](../design.md) セクション5）。
  - HX90 実機（Windows 11）でのベンチマーク実測と WinSW サービス実起動確認。

### [OPEN] 実Redmine疎通・要確認事項・HX90本番配備

- 確認済みの範囲：フェーズ1〜3の実装およびモックベース自動テスト58件・Linter・型チェック全通過。
- 次の作業と担当：
  1. メンテナー：変更内容をレビュー・コミットする。
  2. メンテナー：[docs/design.md](../design.md) セクション5の要確認事項（プライベートチケット扱い・HX90実機ベンチマーク・LANポート要件・Redmine負荷耐性）を確認し、実環境へ配備する。

## 20261215-e2e7c9

- 日時：2026-12-15 21:33 +09:00
- 担当：メンテナー（人：ブラウザUI確認）、AI（実モデルE2Eスモークテスト・記録）
- テーマ：実モデル（ruri-v3-310m）でのE2E疎通テストとブラウザUI手動確認
- 課題：phase-2-api-ui
- 確認した統合先のコミット：9d0a2f4（ローカル `main`、`origin/main` は `a9b0e63`）
- 前提・参照：[20261215-p3s4m7](devlog-0001.md#20261215-p3s4m7)
- 引継ぎ：開発機（WSL2）上で実モデルを使ったE2Eスモークテストおよびブラウザ上のUI手動確認まで完了。残作業は実Redmineサーバーとの接続確認、HX90実機でのベンチマーク・WinSW配備、および必要に応じた `origin` への `push`・README詳細追記。

### [FACT] 実モデルE2EスモークテストとブラウザUI確認結果

- 実モデル（`cl-nagoya/ruri-v3-310m`、`HF_HUB_OFFLINE=1` ローカルキャッシュ）を用いた `/tmp` 一時DBでのE2Eスモークテスト（終了コード 0、所要 42秒）：
  - ダミー10件投入（`seed_dummy_data`、`use_fake_vectors=False`）
  - `GET /health` → `{'status': 'ok', 'issues': 10}`
  - `GET /` → HTTP `200`
  - `POST /admin/reload`（`127.0.0.1`）→ `{'status': 'ok', 'issues': 10}`
  - 日本語クエリ3件の `POST /search` すべてで意図したチケットが1位（スコア `0.9171` / `0.8795` / `0.8783`）になることを確認。
- ブラウザ手動確認：メンテナーが検索UIの動作を手動確認し、良好であることを確認（2026-12-15）。

### [OPEN] 実Redmine疎通・HX90実機配備

- 確認済みの範囲：開発機（WSL2）でのフェーズ1〜3自動テスト（58件）、実モデルE2Eスモークテスト、ブラウザUI手動確認まで完了。
- 次の作業と担当：
  1. メンテナー：[docs/design.md](../design.md) セクション5の要確認事項（プライベートチケット扱い・レート制限・LANポート要件）を確認し、実 Redmine サーバーとの接続確認（`redmine-rag-sync`）を行う。
  2. メンテナー：HX90 実機（Windows 11）でベンチマーク実測および WinSW サービス・タスクスケジューラ配備を行う。

## 20261215-sup8d3

- 日時：2026-12-15 21:51 +09:00
- 担当：メンテナー（人）、AI（設計調整・実装・テスト・検証）
- テーマ：サポートプロジェクト絞り込み・カスタムフィールド埋め込み・カテゴリ検索UIの追加
- 課題：support-custom-fields-category-filter
- 確認した統合先のコミット：5edfa27（ローカル `main`、`origin/main` は `a9b0e63`）
- 前提・参照：[20261215-e2e7c9](devlog-0001.md#20261215-e2e7c9)、[docs/design.md](../design.md)
- 引継ぎ：サポートチケット向けの機能拡張（プロジェクト識別子による同期絞り込み、指定カスタムフィールド `現象,原因,対応` の先行埋め込み、カテゴリ一覧 `GET /categories` と部分一致絞り込みUI）を実装し、`pytest`（62件）・`ruff`・`mypy` 全通過および社内固有情報の非混入を確認済み（未コミット）。次は変更確認・コミット後、実 Redmine 環境への接続確認および HX90 実機配備へ進む。

### [DECISION] サポートチケット対象化・カスタムフィールド順・カテゴリ絞り込み仕様

- 承認者と根拠：メンテナー（2026-12-15 対話にて承認）
- 適用範囲と反映先：
  - 同期対象は環境変数 `REDMINE_PROJECT_ID`（Redmine プロジェクト識別子または数値ID、任意）でサポートプロジェクトへ絞り込めるようにする（実URL・実プロジェクト識別子はパブリックリポジトリに記載せず環境変数へ外出し）。
  - 埋め込み対象と結合順を「件名 → カスタムフィールド（`REDMINE_CUSTOM_FIELDS`、既定 `現象,原因,対応`） → 説明」とし、長文説明でカスタム項目が切り落とされないようにする。
  - SQLite `issues` テーブルに `category`・`custom_fields_text` 列を追加し（既存DBへの自動マイグレーション対応）、`GET /categories` と `POST /search`（`category` 部分一致）および `datalist` 入力補完UIを提供する。
  - 反映先：[docs/design.md](../design.md)、[.env.example](../../.env.example)、[README.md](../../README.md)、[deploy/winsw/README.md](../../deploy/winsw/README.md)、および実装モジュール一式。

### [FACT] 実装内容と検証結果

- 更新ファイル：
  - ドキュメント・設定：[docs/design.md](../design.md)、[.env.example](../../.env.example)、[README.md](../../README.md)、[deploy/winsw/README.md](../../deploy/winsw/README.md)
  - 実装：[src/redmine_rag/embedding.py](../../src/redmine_rag/embedding.py)、[src/redmine_rag/config.py](../../src/redmine_rag/config.py)、[src/redmine_rag/db.py](../../src/redmine_rag/db.py)、[src/redmine_rag/redmine.py](../../src/redmine_rag/redmine.py)、[src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)、[src/redmine_rag/search.py](../../src/redmine_rag/search.py)、[src/redmine_rag/api.py](../../src/redmine_rag/api.py)、[src/redmine_rag/static/index.html](../../src/redmine_rag/static/index.html)、[src/redmine_rag/seed.py](../../src/redmine_rag/seed.py)
  - テスト：[tests/test_embedding.py](../../tests/test_embedding.py)、[tests/test_config.py](../../tests/test_config.py)、[tests/test_db.py](../../tests/test_db.py)、[tests/test_redmine.py](../../tests/test_redmine.py)、[tests/test_sync.py](../../tests/test_sync.py)、[tests/test_search.py](../../tests/test_search.py)、[tests/test_api.py](../../tests/test_api.py)、[tests/test_seed.py](../../tests/test_seed.py)
- 実行済み検証（最終編集後に実施）：
  - `uv run pytest -v`：`62 passed in 20.87s`（カスタムフィールド優先順序、DBマイグレーション、文字列 `project_id` と `custom_fields` パース、`GET /categories`、カテゴリ部分一致検索・UI要素、ダミーシードを含む全62件）。
  - `uv run ruff check .`：`All checks passed!`（終了コード 0）。
  - `uv run mypy src tests scripts`：`Success: no issues found in 22 source files`（終了コード 0）。
  - 機密情報・`.env` 確認：`.env.example` のみ存在し、社内URL・実プロジェクト識別子・実APIキー・実ユーザー名の混入がないことを確認。
- ブラウザ手動確認：メンテナーが新スキーマでのダミーデータ投入後、検索UIのカテゴリ入力補完・部分一致絞り込み・カテゴリバッジ・カスタムフィールド付きスニペット表示を手動確認し、OKであることを確認（2026-12-15）。

### [OPEN] 実Redmine環境での動作確認とHX90配備

- 確認済みの範囲：自動テスト62件・Linter・型チェック全通過。
- 次の作業と担当：
  1. メンテナー：変更内容を確認・コミットする。
  2. メンテナー：実 Redmine 環境で `REDMINE_URL`・`REDMINE_API_KEY`・`REDMINE_PROJECT_ID` を環境変数に設定して `uv run redmine-rag-sync` を疎通し、`現象`/`原因`/`対応` の抽出とカテゴリ絞り込みを確認する（[docs/design.md](../design.md) セクション5の要確認事項確認を含む）。
  3. メンテナー：HX90 実機でのベンチマーク実測と WinSW 配備を行う。

## 20261215-cf3c9a

- 日時：2026-12-15 22:18 +09:00
- 担当：メンテナー（人）、AI（UI/API拡張・テスト・検証）
- テーマ：検索結果カードでの「現象・原因・対応」構造化および色分け表示
- 課題：support-custom-fields-category-filter
- 確認した統合先のコミット：99577b9（ローカル `main`、`origin/main` は `a9b0e63`）
- 前提・参照：[20261215-sup8d3](devlog-0001.md#20261215-sup8d3)
- 引継ぎ：`POST /search` の各結果に構造化 `custom_fields`（`name`, `value`）を追加し、検索UIで「現象（赤系）・原因（黄/琥珀系）・対応（緑系）」を色分けカード表示できるよう実装・検証済み（未コミット）。既存の `snippet` フィールドも維持している。

### [FACT] カスタムフィールド構造化と色分け表示の実装・検証結果

- 更新ファイル：
  - [src/redmine_rag/search.py](../../src/redmine_rag/search.py)：`parse_custom_fields_text`（複数行値対応）と `SearchHit.custom_fields` を追加
  - [src/redmine_rag/api.py](../../src/redmine_rag/api.py)：`CustomFieldItem` と `SearchResultItem.custom_fields` を追加（既存 `snippet` も維持）
  - [src/redmine_rag/static/index.html](../../src/redmine_rag/static/index.html)：`.cf-phenomenon`（現象：赤系）、`.cf-cause`（原因：琥珀系）、`.cf-action`（対応：緑系）、`.cf-default` の色分けスタイルおよび XSS 安全な DOM 描画を追加
  - [tests/test_search.py](../../tests/test_search.py)、[tests/test_api.py](../../tests/test_api.py)
- 実行済み検証（最終編集後に実施）：
  - `uv run pytest -v`：`63 passed in 17.08s`
  - `uv run ruff check .`：`All checks passed!`
  - `uv run mypy src tests scripts`：`Success: no issues found in 22 source files`
- ブラウザ手動確認：メンテナーが検索UI上で「現象・原因・対応」の色分け表示を手動確認し、OKであることを確認（2026-12-15）。

### [OPEN] 実Redmine疎通・HX90実機配備

- 確認済みの範囲：構造化パース・API出力・CSS/DOM 出力の自動テスト63件・Linter・型チェック通過、およびブラウザ上での色分け表示手動確認完了。
- 次の作業と担当：
  1. メンテナー：実 Redmine 疎通および HX90 実機配備を進める（[docs/design.md](../design.md) セクション5の要確認事項確認を含む）。

## 20261215-hx90p4

- 日時：2026-12-15 22:32 +09:00
- 担当：メンテナー（人）、AI（HX90 PowerShell向け改善・プライベートチケット除外・検証）
- テーマ：同期バッチの進捗表示・WinSW XML直接起動化・PowerShell手順追記・プライベートチケット除外
- 課題：phase-3-sync-winsw
- 確認した統合先のコミット：8b9d97f（ローカル `main`・`origin/main` とも一致）
- 前提・参照：[20261215-cf3c9a](devlog-0001.md#20261215-cf3c9a)、[README.md](../../README.md)、[deploy/winsw/README.md](../../deploy/winsw/README.md)、[docs/design.md](../design.md)
- 引継ぎ：HX90（Windows 11 PowerShell）での初回導入・疎通向け改善（同期進捗表示、WinSW `redmine-rag-server.exe` 直接起動、PowerShell `$env:`・7日間スモーク同期手順）と、プライベートチケット（`is_private: true`）のエンベディング対象外・非公開化時DB削除・設計/README明記を実装・検証済み（未コミット）。コミット・`push` 後に HX90 実機へ導入可能な状態。

### [DECISION] プライベートチケットの自動除外方針

- 承認者と根拠：メンテナー（2026-12-15 対話にて承認）
- 適用範囲と反映先：
  - Redmine の `is_private: true` チケットは同期バッチ（`full`/`incremental`/`prune`）でエンベディングおよび DB 保存の対象外とし、後から非公開化されたチケットも差分同期・整合性チェックで SQLite から削除する。
  - 二重防御として、APIキー自体もプライベートチケット閲覧権限のない専用ユーザーで発行することを推奨する。
  - 反映先：[src/redmine_rag/redmine.py](../../src/redmine_rag/redmine.py)、[src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)、[README.md](../../README.md)、[docs/design.md](../design.md)。

### [FACT] HX90 PowerShell向け改善・プライベートチケット除外の検証結果

- 更新ファイル：
  - [src/redmine_rag/redmine.py](../../src/redmine_rag/redmine.py)：`RedmineIssue.is_private` パースと `fetch_all_issue_ids(exclude_private=True)` を追加
  - [src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)：`on_progress` コールバック・進捗表示、`is_private: true` チケットのスキップ（`skipped_private`）・非公開化時の即時 DB 削除を追加
  - [deploy/winsw/redmine-rag.xml](../../deploy/winsw/redmine-rag.xml)：`<executable>` を `%BASE%\.venv\Scripts\redmine-rag-server.exe` へ変更し `<arguments>` 変数展開依存を解消
  - [deploy/winsw/README.md](../../deploy/winsw/README.md)：`redmine-rag-server.exe` が `<env>` の `HOST`/`PORT` を読み `--workers 1` 起動する旨へ更新
  - [README.md](../../README.md) / [docs/design.md](../design.md)：PowerShell `$env:` 設定例、`--lookback-days 7` 軽量疎通手順、およびプライベートチケット除外・二重防御方針を明記
  - [tests/test_redmine.py](../../tests/test_redmine.py)、[tests/test_sync.py](../../tests/test_sync.py)：進捗コールバック、WinSW XML `<executable>`、`is_private` 除外・即時削除・prune のテストを追加
- 実行済み検証（最終編集後に実施）：
  - `uv run pytest -v`：`66 passed in 18.91s`
  - `uv run ruff check .`：`All checks passed!`
  - `uv run mypy src tests scripts`：`Success: no issues found in 22 source files`
  - 機密情報確認：`.env` 不在（`.env.example` のみ）、社内URL・実プロジェクト識別子の混入なし

### [OPEN] コミット・pushおよびHX90実機導入

- 確認済みの範囲：自動テスト66件・Linter・型チェック全通過。
- 次の作業と担当：
  1. メンテナー：本変更をコミット・`push` する。
  2. メンテナー：HX90（PowerShell）でクローン・`uv sync`・7日分疎通同期・実機ベンチマーク・WinSW サービス登録を行う（[docs/design.md](../design.md) セクション5の残り要確認事項確認を含む）。

## 20261216-r7m2k9

- 日時：2026-12-16 07:45 +09:00
- 担当：メンテナー（人）、AI（Issue #1 案1の実装・テスト・設計整合）
- テーマ：GitHub Issue #1 案1（HX90配備前対応・重要修正・一部改善）の反映
- 課題：issue-1-review-fixes
- 確認した統合先のコミット：a3b0382（ローカル `main`・`origin/main` とも一致）
- 前提・参照：[20261215-hx90p4](devlog-0001.md#20261215-hx90p4)、[GitHub Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1)、[docs/design.md](../design.md)、[deploy/winsw/README.md](../../deploy/winsw/README.md)
- 引継ぎ：Issue #1 のメンテナー選択（案1：計12項目＝HX90配備前2件＋重要6件＋一部改善4件）を実装・設計反映し、`pytest` 78件・`ruff`・`mypy` 全通過を確認済み（PR作成対象）。

### [DECISION] GitHub Issue #1 レビュー指摘への対応方針（案1）

- 承認者と根拠：メンテナー（2026-12-15/16 Issue #1 確認後に案1「HX90配備前2件＋重要6件＋一部改善4件」を選択）
- 適用範囲と反映先：
  - **HX90配備前（2件）**：
    1. [docs/design.md](../design.md) セクション4の旧 `.env` 記述を「プロセス環境変数管理（`.env` ファイル作成・読み込み禁止）」へ統一し、[deploy/winsw/README.md](../../deploy/winsw/README.md) にタスクスケジューラ実行ユーザーの環境変数設定対象を明記。
    2. [deploy/winsw/redmine-rag.xml](../../deploy/winsw/redmine-rag.xml) と [deploy/winsw/README.md](../../deploy/winsw/README.md)（および [README.md](../../README.md)）へ共通 `HF_HOME`（`%BASE%\cache\huggingface`）を追加し、WinSW（既定 `LocalSystem`）とタスク実行ユーザー間のモデルキャッシュ二重ダウンロード・不整合を解消。
  - **重要修正（6件）**：
    1. `sync_state` テーブルを新設し、差分更新カーソル（`last_successful_sync_at`）は同期開始時刻を全チャンク正常完了時のみ保存する方式へ変更（途中失敗時の取りこぼし防止、従来DBフォールバック時は未来時刻を同期開始時刻でクランプ）。
    2. `is_private: true` チケット検出時はループ完了を待たず即座に SQLite から削除し、途中失敗時でも削除が発生していれば best-effort で `POST /admin/reload` を試行（元の例外をマスクしない）。
    3. `prune` に削除率上限ガード（既定 `0.5`＝50%、`--max-prune-ratio` / `--force-prune`）を追加。
    4. `POST /search` の `query` 長上限（4000文字、`category` 200文字）・送信元IP別インメモリレート制限（既定60秒60回、`SEARCH_RATE_LIMIT_REQUESTS=0` で無効可、超過時 HTTP 429）を追加し、`/docs`・`/redoc`・`/openapi.json` を既定無効化（`ENABLE_DOCS=true` で有効化可）。
    5. `SearchEngine.search` の `encode_query` を `threading.Semaphore`（既定 `MAX_CONCURRENT_ENCODES=1`）で直列化保護。
    6. `REDMINE_URL` が `http://` の場合に警告ログを出力。
  - **一部改善（4件）**：
    1. `full` 同期で DB 上の `updated_on` が一致する既存チケットの再エンベディングをスキップ（`--force-reembed` で強制再計算可）。
    2. `vector_to_blob` / `blob_to_vector` で `np.all(np.isfinite(...))` による NaN / Inf 検証を追加。
    3. [.gitignore](../../.gitignore) に `redmine-rag-service.exe`・`redmine-rag-service.xml`・`cache/` を追加。
    4. `SearchEngine.search` の同率スコア順位付けを `np.argsort(-scores, kind="stable")` による `issue_id` 昇順へ決定化。

### [FACT] Issue #1 案1 の実装・検証結果

- 更新ファイル：
  - ドキュメント・設定：[.gitignore](../../.gitignore)、[README.md](../../README.md)、[docs/design.md](../design.md)、[deploy/winsw/redmine-rag.xml](../../deploy/winsw/redmine-rag.xml)、[deploy/winsw/README.md](../../deploy/winsw/README.md)
  - 実装：[src/redmine_rag/db.py](../../src/redmine_rag/db.py)、[src/redmine_rag/config.py](../../src/redmine_rag/config.py)、[src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)、[src/redmine_rag/search.py](../../src/redmine_rag/search.py)、[src/redmine_rag/api.py](../../src/redmine_rag/api.py)
  - テスト：[tests/test_config.py](../../tests/test_config.py)、[tests/test_db.py](../../tests/test_db.py)、[tests/test_sync.py](../../tests/test_sync.py)、[tests/test_search.py](../../tests/test_search.py)、[tests/test_api.py](../../tests/test_api.py)
- 実行済み検証（最終コード編集後に実施）：
  - `uv run pytest -v`：`78 passed in 12.49s`（`sync_state` カーソル保持・途中失敗・未来時刻クランプ、即時非公開削除＋partial reload、prune 比率ガード、`full` 未変更スキップ・`--force-reembed`、NaN/Inf 拒否、同率タイブレーク、推論セマフォ、`query` 長上限、レート制限429、OpenAPI既定404、`http://` 警告、`HF_HOME` を含む全78件）。
  - `uv run ruff check .`：`All checks passed!`
  - `uv run mypy src tests scripts`：`Success: no issues found in 22 source files`
  - 機密情報・`.env`・差分確認：`.env` 不在、`git diff --check` 異常なし、社内URL・実プロジェクト識別子・実APIキーの混入なし。

### [OPEN] コミット・push、HX90実機導入、およびIssue #1 残項目

- 確認済みの範囲：Issue #1 案1 の12項目すべて実装完了・自動テスト78件・Linter・型チェック全通過。
- 次の作業と担当：
  1. メンテナー：本変更（PR）を確認・マージし、必要に応じて GitHub Issue #1 へコメント・クローズする（残る低優先 minor 項目＝`prune` 時の必要フィールド限定、5年超期限切れ整理、カスタムフィールド表示パーサ改善、HFモデル `revision` 固定は別Issueまたは後続判断）。
  2. メンテナー：HX90 実機（PowerShell）での導入・7日分疎通同期・実機ベンチマーク・WinSW/タスクスケジューラ配備を実施する。

## 20261216-pr2d4c

- 日時：2026-12-16 07:55 +09:00
- 担当：メンテナー（人）、AI（PR #2 レビュー軽微指摘のドキュメント反映）
- テーマ：PR #2 レビューコメント（軽微な指摘）へのドキュメント追記
- 課題：issue-1-review-fixes
- 確認した統合先のコミット：916b91a（ローカル `fix/issue-1-review-fixes`）
- 前提・参照：[20261216-r7m2k9](devlog-0001.md#20261216-r7m2k9)、[GitHub PR #2](https://github.com/otaskannoy/redmine-rag/pull/2#issuecomment-7752491803)
- 引継ぎ：PR #2 へのレビューで「マージ可」および軽微なドキュメント追記提案を受け、新規環境変数（`MAX_CONCURRENT_ENCODES`、`SEARCH_RATE_LIMIT_*`、`ENABLE_DOCS`）の [.env.example](../../.env.example)・[README.md](../../README.md)・[docs/design.md](../design.md) への追記と、`--force-reembed` の使用条件補足を反映済み。

### [FACT] PR #2 レビュー指摘の反映内容

- 更新ファイル：
  - [.env.example](../../.env.example)：`MAX_CONCURRENT_ENCODES=1`、`SEARCH_RATE_LIMIT_REQUESTS=60`、`SEARCH_RATE_LIMIT_WINDOW_SECONDS=60`、`ENABLE_DOCS=false` を追記
  - [README.md](../../README.md)：新規環境変数一覧および `REDMINE_CUSTOM_FIELDS`・`MAX_TEXT_LENGTH`・モデル変更時に `--force-reembed` が必要な旨を明記
  - [docs/design.md](../design.md)：セクション 6.2 に上記4環境変数を同期追記
- 備考：レビューで確認された「`sync_state` カーソル保存後に `prune` を行う順序」については、差分取得自体は完了済みで取りこぼしにはならないため現状仕様のまま維持。

### [OPEN] PR #2 のマージおよび HX90 実機導入

- 確認済みの範囲：PR #2 の軽微な指摘反映とチェック完了。
- 次の作業と担当：
  1. メンテナー：[PR #2](https://github.com/otaskannoy/redmine-rag/pull/2) をマージする。
  2. メンテナー：HX90 実機導入を実施する（[docs/design.md](../design.md) セクション5の残り要確認事項確認を含む）。

## 20261216-b0oa3q

- 日時：2026-12-16 +09:00
- 担当：メンテナー（人）、AI（リポジトリ全体のコードレビュー。コード変更なし）
- テーマ：リポジトリ全体レビュー（`fix/issue-1-review-fixes` 時点）
- 課題：issue-1-review-fixes
- 確認した統合先のコミット：a3b0382（ローカル `main`。`git fetch origin` は権限エラーで失敗したため、最新の統合先は未確認）
- 前提・参照：[20261216-pr2d4c](devlog-0001.md#20261216-pr2d4c)、対象コミット 155281c
- 引継ぎ：指摘は下記の [PROPOSAL] のとおり。修正するかどうかと優先順位はメンテナーが判断する。

### [FACT] 検証結果（155281c、WSL2）

- `uv run --frozen pytest -q -m "not slow"`：`78 passed`
- `uv run --frozen ruff check .`：`All checks passed!`
- `uv run --frozen ruff format --check .`：**6 files would be reformatted**（例：`src/redmine_rag/api.py:213`）。過去の検証記録では `ruff check` のみ実施しており、フォーマッタは未確認だった。
- `uv run --frozen mypy src tests`：`Success`
- カスタムフィールドの保存・表示の往復で値が崩れることを再現：`現象` の複数行の値に `ERROR: connection refused` という行があると、表示用パーサ（`search.parse_custom_fields_text`）が `ERROR` という別項目に分け、さらに後続の `対応 内容: …`（名前に空白を含む項目）を `ERROR` の値にまとめてしまう。

### [PROPOSAL] レビュー指摘（優先度順）

1. カスタムフィールドの往復を壊れない形にする：`custom_fields_text` に表示用の構造化データ（JSON など）を保存し、埋め込み用テキストとは分ける（既知の minor 項目「カスタムフィールド表示パーサ改善」の具体的な再現例）。
2. `is_private` が欠けている場合に公開扱いになる（`redmine.py` の `raw_item.get("is_private", False)`）：欠落時は警告を出すか除外する。対象 Redmine の応答に `is_private` が含まれるかは実機で確認する。
3. offset 方式のページングと埋め込みを交互に行うため、同期中に先行 ID のチケットが削除・非公開化されると、後続の1件を読み飛ばすことがある。incremental ではカーソルが進むので、その更新は full を再実行するまで反映されない。ページを少し重ねて取得し ID で重複を除く、または先に対象 ID を確定させる案。
4. `ruff format` を適用し、検証手順に `ruff format --check` を加える。
5. 同期バッチの多重起動を防ぐ仕組み（ロックファイルなど）がない。full と incremental／prune が重なると、モデルの二重ロードと SQLite の書き込み競合が起きる。
6. `reload_url` が `127.0.0.1` 固定のため、`HOST` を特定の LAN IP にすると reload できない。注意書きを加えるか、起動時に検知する。
7. 細かい点：`Retry-After` の待機時間に上限がない。`updated_on` が欠けると空文字で保存され、incremental のフォールバックで例外になる。full の再実行で全件スキップされると進捗表示が出ない。

### [OPEN] サブプロジェクトの扱い

- 確認済みの範囲：`project_id` 指定時に `subproject_id` を指定していない。Redmine は設定によってサブプロジェクトのチケットも返す。
- 次の作業と担当：メンテナーが、サブプロジェクトを対象に含めるかを決める（design.md 5章の扱いに準じ、AI は仮定を置かない）。

## 20261216-mrg2p1

- 日時：2026-12-16 08:04 +09:00
- 担当：メンテナー（人）、AI（PR #2 マージ・ブランチ整理・Issue #1 進捗コメント）
- テーマ：PR #2 マージおよび Issue #1 進捗記録
- 課題：issue-1-review-fixes
- 確認した統合先のコミット：f2223bb（`main`）
- 前提・参照：[20261216-pr2d4c](devlog-0001.md#20261216-pr2d4c)、[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)、[GitHub PR #2](https://github.com/otaskannoy/redmine-rag/pull/2)
- 引継ぎ：PR #2 を `main` へマージし（`f2223bb`）、不要となった `fix/issue-1-review-fixes` ブランチを削除、Issue #1 へ進捗コメントを投稿した。全体レビュー（`20261216-b0oa3q`）の提案7件・サブプロジェクト確認事項、Issue #1 残4項目、および HX90 実機導入が次の検討・作業対象。

### [FACT] マージ・同期結果

- [PR #2](https://github.com/otaskannoy/redmine-rag/pull/2) を `main` へマージ完了（マージコミット：`f2223bb`）。
- リモートおよびローカルの `fix/issue-1-review-fixes` ブランチを削除し、ローカル `main` を `f2223bb` へ同期済み。
- [Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1#issuecomment-7752714415) へマージ完了報告と残る低優先 minor 4項目（`prune` 時の必要フィールド限定取得、5年超チケットの期限切れ整理、カスタムフィールド表示パーサ改善、Hugging Face モデルの `revision` 固定）をコメント投稿（Issue #1 はオープンのまま維持）。

### [OPEN] 次作業（レビュー指摘判断・HX90実機導入）

- 確認済みの範囲：PR #2 の全変更および全体レビュー記録（[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)）の `main` 反映準備完了。
- 次の作業と担当：
  1. メンテナー：[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q) の提案7件・サブプロジェクト扱い、および Issue #1 残4項目の採否・優先順位を判断する。
  2. メンテナー：HX90 実機（PowerShell）での `uv sync`・7日分疎通同期・実機ベンチマーク・WinSW/タスクスケジューラ配備を実施する（[docs/design.md](../design.md) セクション5の残り要確認事項確認を含む）。

## 20261216-hxdoc1

- 日時：2026-12-16 08:10 +09:00
- 担当：メンテナー（人）、AI（HX90導入手順への補足追記）
- テーマ：HX90導入手順への `HF_HOME` 例・ファイアウォール・`HOST=0.0.0.0` 注意書き追記
- 課題：issue-1-review-fixes
- 確認した統合先のコミット：f791878（`main`）
- 前提・参照：[20261216-mrg2p1](devlog-0001.md#20261216-mrg2p1)、[README.md](../../README.md)、[deploy/winsw/README.md](../../deploy/winsw/README.md)
- 引継ぎ：HX90 初回導入時につまずきやすい点（初回手動同期からの `HF_HOME` 指定、LAN アクセス用の Windows Defender ファイアウォール許可、`POST /admin/reload` のための `HOST=0.0.0.0` 維持）を手順書へ追記。

### [FACT] HX90導入手順の追記内容

- [README.md](../../README.md)：PowerShell 環境変数例へ `$env:HF_HOME = "$PWD\cache\huggingface"` を追加し、起動手順へファイアウォール受信許可と `HOST=0.0.0.0` 維持（特定 LAN IP 固定禁止）の注意書きを追記。
- [deploy/winsw/README.md](../../deploy/winsw/README.md)：WinSW セクション1へ `HOST` の特定 LAN IP 固定禁止およびファイアウォール受信許可の注意書きを追記。

### [OPEN] HX90実機導入・全体レビュー指摘の判断

- 確認済みの範囲：HX90 導入手順ドキュメント更新完了。
- 次の作業と担当：
  1. メンテナー：HX90 実機での `uv sync`・ベンチマーク・7日分疎通同期・WinSW/タスクスケジューラ配備を実施する。
  2. メンテナー：[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q) のレビュー指摘7件・サブプロジェクト扱い・Issue #1 残4項目の採否を判断する。

## 20261216-cf2j8k

- 日時：2026-12-16 12:35 +09:00
- 担当：メンテナー（人）、AI（HX90エンベディング開始前対応の実装・テスト）
- テーマ：カスタムフィールドJSON構造化保存および `is_private` 欠落時警告の実装
- 課題：pre-hx90-embedding-fixes
- 確認した統合先のコミット：fe44e51（`main`）
- 前提・参照：[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)、[20261216-hxdoc1](devlog-0001.md#20261216-hxdoc1)
- 引継ぎ：HX90 で初回全件エンベディングを開始する前にコード側で必要な 2 点（カスタムフィールドの JSON 構造化保存による往復破損防止、`is_private` 欠落時の警告ログ）を実装・検証済み。また対象プロジェクトにサブプロジェクト自体が存在しないことが確定したため `subproject_id` 除外対応は不要となった。残る開始前確認は HX90 実機でのベンチマークによる `MAX_TEXT_LENGTH` 決定、7日分スモーク同期での `is_private` 応答・APIキー権限確認。

### [DECISION] サブプロジェクト除外対応の不要確定

- 承認者と根拠：メンテナー（2026-12-16 対話にて「対象プロジェクトにサブプロジェクト自体がない」ことを確認）
- 適用範囲と反映先：
  - `REDMINE_PROJECT_ID` 指定時の `subproject_id` 除外オプションは実装せず、現行仕様（[src/redmine_rag/redmine.py](../../src/redmine_rag/redmine.py)）を維持する（[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q) の `[OPEN]` を解消）。

### [FACT] HX90エンベディング開始前対応の実装内容と検証結果

- 更新ファイル：
  - [src/redmine_rag/embedding.py](../../src/redmine_rag/embedding.py)：`serialize_custom_fields`（JSON配列シリアライズ、空時は `None`）を追加。埋め込み用テキスト生成（`build_document_text` / `format_custom_fields_text`）は従来形式を維持。
  - [src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)、[src/redmine_rag/seed.py](../../src/redmine_rag/seed.py)：`IssueRecord.custom_fields_text` への保存形式を `serialize_custom_fields` による JSON 配列へ変更。
  - [src/redmine_rag/search.py](../../src/redmine_rag/search.py)：`parse_custom_fields_text` と `make_snippet` で JSON 配列形式を優先パース・整形し、従来の `name: value` 行テキスト形式への後方互換フォールバックを維持。
  - [src/redmine_rag/redmine.py](../../src/redmine_rag/redmine.py)：`RedmineClient.iter_issues()` で `"is_private"` キーが欠落したチケットをカウントし、イテレーション終了時に `WARNING` ログを1回出力するよう追加。
  - [tests/test_embedding.py](../../tests/test_embedding.py)、[tests/test_search.py](../../tests/test_search.py)、[tests/test_seed.py](../../tests/test_seed.py)、[tests/test_sync.py](../../tests/test_sync.py)、[tests/test_redmine.py](../../tests/test_redmine.py)：JSON 往復（値内のコロン・複数行・空白含む項目名）および `is_private` 欠落警告の単体テストを追加・更新。
- 実行済み検証（最終コード編集後に実施、`.venv` 構築後に `--frozen --offline` で実行）：
  - `uv run --frozen --offline pytest -v`：`81 passed`（全81件通過）
  - `uv run --frozen --offline ruff check .`：`All checks passed!`
  - `uv run --frozen --offline mypy src tests scripts`：`Success: no issues found`
  - `.env` 不在確認・`git diff --check` 異常なし。

### [OPEN] HX90実機確認およびレビュー残項目の判断

- 確認済みの範囲：カスタムフィールド構造化保存と `is_private` 欠落警告の実装、自動テスト81件・Linter・型チェック通過、およびサブプロジェクト除外不要の確認完了。
- 次の作業と担当：
  1. メンテナー：HX90 実機（PowerShell）で `uv sync`・実機ベンチマーク（`MAX_TEXT_LENGTH` 決定）・7日分スモーク同期（`is_private` 欠落警告の有無・APIキー権限確認）を実施してから初回全件同期を開始する。
  2. メンテナー：定期運用前または後続で、全体レビュー残項目（#3 ページング読み飛ばし対策、#4 `ruff format`、#5 多重起動防止ロック、#7 細かい点）および Issue #1 残項目の採否を判断する。

## 20261216-rfmt4w

- 日時：2026-12-16 12:45 +09:00
- 担当：メンテナー（人）、AI（`ruff format` 全体適用および検証）
- テーマ：全体レビュー #4（`ruff format` 適用）および関連チェックの反映
- 課題：pre-hx90-embedding-fixes
- 確認した統合先のコミット：cb39384（`main`）
- 前提・参照：[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)、[20261216-cf2j8k](devlog-0001.md#20261216-cf2j8k)
- 引継ぎ：`uv run --frozen --offline ruff format .` を全29ファイルへ適用し（7ファイル整形）、`ruff format --check .`・`ruff check .`・`pytest`（81 passed）をすべて通過。全体レビュー指摘 #4 を完了した。

### [FACT] ruff format 適用と検証結果

- 整形対象（7ファイル）：
  - [src/redmine_rag/api.py](../../src/redmine_rag/api.py)、[src/redmine_rag/config.py](../../src/redmine_rag/config.py)、[src/redmine_rag/embedding.py](../../src/redmine_rag/embedding.py)、[src/redmine_rag/search.py](../../src/redmine_rag/search.py)、[src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)
  - [tests/test_embedding.py](../../tests/test_embedding.py)、[tests/test_sync.py](../../tests/test_sync.py)
- 実行済み検証：
  - `uv run --frozen --offline ruff format .`：`7 files reformatted, 22 files left unchanged`
  - `uv run --frozen --offline ruff format --check .`：`29 files already formatted`
  - `uv run --frozen --offline ruff check .`：`All checks passed!`
  - `uv run --frozen --offline pytest -v`：`81 passed`

### [OPEN] HX90実機導入および残レビュー項目の判断

- 確認済みの範囲：開始前コード修正（`cb39384`）および全体フォーマット適用・自動テスト81件通過完了。
- 次の作業と担当：
  1. メンテナー：HX90 実機（PowerShell）で `uv sync`・実機ベンチマーク（`MAX_TEXT_LENGTH` 決定）・7日分スモーク同期（`is_private` 欠落警告の有無・APIキー権限確認）を実施してから初回全件同期を開始する。
  2. メンテナー：定期運用前または後続で、全体レビュー残項目（#3 ページング読み飛ばし対策、#5 多重起動防止ロック、#7 細かい点）および Issue #1 残項目の採否を判断する。

## 20261216-rev7x9

- 日時：2026-12-16 12:58 +09:00
- 担当：メンテナー（人）、AI（全体レビュー残項目の実装・テスト・検証）
- テーマ：同期バッチ多重起動防止、offsetページング読み飛ばし対策、および軽微堅牢化（#3・#5・#7）の実装
- 課題：review-remaining-fixes
- 確認した統合先のコミット：3041c91（`main`）
- 前提・参照：[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)、[20261216-rfmt4w](devlog-0001.md#20261216-rfmt4w)
- 引継ぎ：リポジトリ全体レビュー（`20261216-b0oa3q`）の残提案3件（#3 offsetページングの読み飛ばし対策、#5 同期バッチの多重起動防止ロック、#7 `Retry-After` 上限・`updated_on` 欠落対策・`full` 全件スキップ時進捗表示）を実装・テスト・フォーマットし、全チェック通過を確認済み（未コミット）。これにより全体レビュー `20261216-b0oa3q` の指摘7件およびサブプロジェクト確認事項はすべて解消した。

### [FACT] 全体レビュー残項目（#3・#5・#7）の実装内容と検証結果

- 更新ファイル：
  - [src/redmine_rag/redmine.py](../../src/redmine_rag/redmine.py)：`MAX_RETRY_AFTER_SECONDS = 60.0` と `math.isfinite` 検証による `Retry-After` 上限クランプ、`DEFAULT_PAGE_OVERLAP = 5` によるページ重複取得＋`seen_ids` 重複排除、`updated_on` の `None` 安全化（空文字正規化）を追加。
  - [src/redmine_rag/db.py](../../src/redmine_rag/db.py)：`get_latest_updated_on` で空文字 `updated_on` を除外するよう修正。
  - [src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)：`SyncLockError` と OS ファイルロック `_acquire_sync_lock`（Windows `msvcrt.locking` / POSIX `fcntl.flock`、`*.sync.lock`）による多重起動防止、`get_latest_updated_on` フォールバック時の不正日時警告・`lookback_cutoff` 退避、`full` 再実行で全件 `skipped_unchanged` 時にも `on_progress` を呼ぶ改善を追加。
  - [tests/test_redmine.py](../../tests/test_redmine.py)、[tests/test_db.py](../../tests/test_db.py)、[tests/test_sync.py](../../tests/test_sync.py)：上記各保護機能の単体テスト6件を追加。
- 実行済み検証（最終コード編集後に実施）：
  - `uv run --frozen --offline ruff format .`：`2 files reformatted, 27 files left unchanged`
  - `uv run --frozen --offline ruff format --check .`：`29 files already formatted`
  - `uv run --frozen --offline ruff check .`：`All checks passed!`
  - `uv run --frozen --offline mypy src tests scripts`：`Success: no issues found in 22 source files`
  - `uv run --frozen --offline pytest -v`：`87 passed`
  - `git diff --check` 異常なし、`.env` 不在（`.env.example` のみ）。

### [OPEN] HX90実機導入およびIssue #1低優先残項目

- 確認済みの範囲：全体レビュー（[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)）全7項目対応完了・自動テスト87件・Linter/Formatter・型チェック全通過。
- 次の作業と担当：
  1. メンテナー：変更内容を確認・コミットする。
  2. メンテナー：HX90 実機（PowerShell）で `uv sync`・実機ベンチマーク（`MAX_TEXT_LENGTH` 決定）・7日分スモーク同期（`is_private` 欠落警告の有無・APIキー権限確認）・初回全件同期・WinSW/タスクスケジューラ配備を実施する（[docs/design.md](../design.md) セクション5の残り要確認事項確認を含む）。
  3. メンテナー：必要に応じて [Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1) の残る低優先 minor 3項目（`prune` 時の必要フィールド限定、5年超チケット整理、HFモデル `revision` 固定）を後続判断する。

## 20261216-q8w3nd

- 日時：2026-12-16 13:12 +09:00
- 担当：メンテナー（人）、Claude Opus 5.5 / Claude Code（リポジトリ全体のコードレビュー。コード変更なし）
- テーマ：リポジトリ全体レビュー（多重起動防止・ページング重複の追加後）
- 課題：full-review-2
- 確認した統合先のコミット：3041c91（`origin/main`）。レビュー対象はローカル `main` の 446d6f9（未 push）
- 前提・参照：[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)、[20261216-rev7x9](devlog-0001.md#20261216-rev7x9)
- 引継ぎ：下記 [PROPOSAL] の1・2は初回全件同期・定期運用の開始前に対応することを推奨する。採否はメンテナーが判断する。

### [FACT] 検証結果（446d6f9、WSL2）

- `pytest -q`：`87 passed`。`ruff check .`・`ruff format --check .`・`mypy src tests scripts`：すべて通過（いずれも `uv run --frozen --offline`）。
- 以下は偽の Redmine 応答（`httpx.MockTransport`、ダミーチケット）で再現した。HX90 実機・実 Redmine・Windows では未確認。
  - 全件500件の `full` を3ページ目で失敗させた後に `incremental` を実行すると正常終了し、350〜360件が未登録のまま残る。次の `incremental` でも補われない。カーソル未記録時（`MAX(updated_on)` を起点にする）と、7日分の疎通同期でカーソル記録済みの時の両方で発生する。
  - 非公開チケットを閲覧できない API キーでは、非公開化されたチケットが `incremental` の応答に現れず、DB に残る。`--prune` を付けると削除される。
  - 環境変数 `HTTP_PROXY` があると、`trigger_reload` の `127.0.0.1` 宛て要求がプロキシへ送られ、`ReloadError` になる。
  - ページ取得の間に先行チケットが6件以上一覧から消えると、重複幅5件を超えた分を読み飛ばす（6件で1件、20件で15件）。5件以下では読み飛ばさない。
- 該当箇所（446d6f9 時点の行番号）：
  - 指摘1：`src/redmine_rag/sync.py:248-272`（取得起点の決定）、`src/redmine_rag/sync.py:311`（カーソル保存）
  - 指摘2：`src/redmine_rag/sync.py:283-286`（非公開検出時の削除）、`deploy/winsw/README.md:52`（日次タスクの引数例）、`README.md:10`・`docs/design.md:61`（差分同期で削除するという記述）
  - 指摘3：`src/redmine_rag/sync.py:131`
  - 指摘4：`src/redmine_rag/redmine.py:282`
  - 指摘5：`src/redmine_rag/static/index.html:251`（入力欄）、`src/redmine_rag/static/index.html:394`（更新日時）、`src/redmine_rag/seed.py:216`（投入先の既定値）
- 指摘1の欠落は、`full` を最後まで再実行すれば解消する（コードの読み取りによる。再現スクリプトでは未実施）。
- 問題がなかった点：UI はチケット内容を `textContent` で表示し、`innerHTML` 等を使っていない。`POST /admin/reload` は `127.0.0.1` と `::1` 以外を403で拒否する。追跡対象ファイル（`uv.lock` を除く）を URL・メールアドレス・トークン形式・APIキー設定値・プライベートIPで検索し、実在の値と見られるものはなかった（例示用とテスト用の値のみ）。

### [PROPOSAL] レビュー指摘（優先度順）

1. 中断した `full` の後の `incremental` で未取得分が恒久的に欠落する（[sync.py](../../src/redmine_rag/sync.py) の `sync_issues`）：`full` 開始時にカーソルを削除し、カーソルのない `incremental` は `MAX(updated_on)` ではなく `lookback_cutoff` を起点に、`updated_on` が一致するチケットをスキップして取得する案。design.md 3.2 の変更を伴う。
2. 推奨構成（非公開を閲覧できない専用キー）では、非公開化の反映が週次 `prune` まで遅れる：日次タスクを `--mode incremental --prune` にし、README・design.md の「差分同期で削除する」の記述を、キーの権限による違いが分かるように直す案。
3. `trigger_reload` の `httpx.Client` に `trust_env=False` を指定し、プロキシ設定の影響を受けないようにする案。
4. ページ重複で読み飛ばしを検知する：2ページ目以降に取得済み ID が1件も含まれなければ、位置を戻して再取得するか中断する案。
5. 細かい点：UI の入力欄に4000文字の上限表示がなく、超過時は「HTTP 422」とだけ表示される。更新日時が UTC のまま表示される。`redmine-rag-seed` の既定の投入先が本番と同じ DB。同期ロック・ページ重複・`Retry-After` 上限・`custom_fields_text` の JSON 形式が design.md に未反映。自動テストを実行する CI がない。

### [OPEN] 指摘の採否

- 確認済みの範囲：上記の再現結果。Windows でのロック動作とプロキシ設定の有無は未確認。
- 次の作業と担当：メンテナーが指摘1〜5の採否を判断する。

## 20261216-hxbat5

- 日時：2026-12-16 13:54 +09:00
- 担当：メンテナー（人）、AI（HX90持ち込み用エクスポートバッチ作成）
- テーマ：HX90 持ち込み用クリーンコピーバッチ（`scripts/export_hx90.bat`）の作成
- 課題：hx90-export-script
- 確認した統合先のコミット：446d6f9（ローカル `main`）
- 前提・参照：[20261216-rev7x9](devlog-0001.md#20261216-rev7x9)、[.gitattributes](../../.gitattributes)
- 引継ぎ：`HEAD` の追跡対象ファイルのみを `../redmine-rag-hx90` へ毎回クリーンに展開する [scripts/export_hx90.bat](../../scripts/export_hx90.bat) を作成済み（未コミット）。CRLF・ASCII-only・`git diff --check` を確認済みだが、WSL からの `cmd.exe` 呼び出しは応答せず中断したため Windows 側での実実行は未確認。なお別セッションの2回目全体レビュー（[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)）の指摘1〜5は未対応のまま残っている。

### [FACT] export_hx90.bat の実装内容と検証結果

- 作成ファイル：[scripts/export_hx90.bat](../../scripts/export_hx90.bat)
  - `git archive --format=tar` + `tar -xf` により、`.venv`・`.git`・`.env`・各種キャッシュを除外した `HEAD` の追跡対象ファイルのみを既定先 `%REPO_ROOT%\..\redmine-rag-hx90`（または第1引数）へクリーン展開する。未コミット変更がある場合は `[WARN]` を出して続行する。
- 実行済み検証：
  - `python3` による検証：`crlf_lines: 85 ascii: True`（CRLF 改行・ASCII のみ）
  - `git diff --check scripts/export_hx90.bat`：異常なし
- 未検証・中断：
  - WSL2 から `/mnt/c/Windows/System32/cmd.exe /c 'scripts\export_hx90.bat'` を試行したが応答せず中断したため、Windows 環境での実実行は未確認。

### [OPEN] Windows 側でのバッチ実実行および 2回目全体レビュー指摘の採否

- 確認済みの範囲：[scripts/export_hx90.bat](../../scripts/export_hx90.bat) の CRLF・ASCII・構文記述まで確認済み。
- 次の作業と担当：
  1. メンテナー：Windows 側コマンドプロンプト／PowerShell で `scripts\export_hx90.bat` を実実行し、出力結果を確認する。
  2. メンテナー：2回目全体レビュー（[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)）の指摘1〜5の採否を判断する。

## 20261216-psenv3

- 日時：2026-12-16 14:16 +09:00
- 担当：メンテナー（人）、AI（PowerShell環境変数設定サンプルの作成）
- テーマ：PowerShell ウィンドウ向け環境変数設定スクリプトサンプル（`scripts/set_env.example.ps1`）の追加
- 課題：hx90-env-script-sample
- 確認した統合先のコミット：fba4b7a（ローカル `main`）
- 前提・参照：[20261216-hxbat5](devlog-0001.md#20261216-hxbat5)、[.env.example](../../.env.example)、[.gitattributes](../../.gitattributes)
- 引継ぎ：HX90 の PowerShell ウィンドウで一時設定またはユーザー環境変数へ永続登録できるサンプルスクリプト [scripts/set_env.example.ps1](../../scripts/set_env.example.ps1) を追加した（プレースホルダ値のみ・使い方コメント付き・UTF-8 BOM + CRLF）。

### [FACT] set_env.example.ps1 の作成と検証結果

- 作成ファイル：[scripts/set_env.example.ps1](../../scripts/set_env.example.ps1)
  - 使い方（リポジトリ外へのコピー手順、ドットソース実行、`-Persist` によるユーザー環境変数への永続登録、実行ポリシー設定、確認コマンド）を先頭コメントに明記。
  - 設定値は [.env.example](../../.env.example) 準拠のプレースホルダのみ（実値・機密情報なし）。
- 実行済み検証：
  - `python3` によるエンコード・改行確認：UTF-8 BOM 付き（`bom: True`）・CRLF（LF 単独なし）。
  - `git diff --check` 異常なし、`.env` 不在（`.env.example` のみ）。

### [OPEN] Windows 側での実機導入および 2回目全体レビュー指摘の採否

- 確認済みの範囲：[scripts/set_env.example.ps1](../../scripts/set_env.example.ps1) の書式・改行・非機密確認完了（PowerShell 実機実行はメンテナー側で実施）。
- 次の作業と担当：
  1. メンテナー：HX90 側で `scripts\export_hx90.bat` およびコピー後の `D:\redmine-rag-env.ps1` を実実行し、実機ベンチマーク・7日分スモーク同期へ進む。
  2. メンテナー：2回目全体レビュー（[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)）の指摘1〜5の採否を判断する。

## 20261216-hx90ok

- 日時：2026-12-16 18:21 +09:00
- 担当：メンテナー（人：HX90実機導入・ベンチマーク・同期・UI確認）、Gemini 4 Neon / Antigravity CLI（実機導入支援・開発ログ記録）
- テーマ：HX90 実機セットアップ・ベンチマーク・7日分スモーク・専用ユーザー移行・初回全件同期・`prune` 検証
- 課題：hx90-initial-deployment
- 確認した統合先のコミット：fee018f（ローカル `main`）
- 前提・参照：[20261216-psenv3](devlog-0001.md#20261216-psenv3)、[docs/design.md](../design.md)
- 引継ぎ：HX90 実機（Windows 11）での `uv sync`、ベンチマーク（`MAX_TEXT_LENGTH=4000` で実用十分と確認）、7日分スモーク同期および検索 UI 確認、非管理者専用ユーザーへの API キー切替、初回全件同期（11,019件）、`prune`（`deleted=2`、DB 計 11,017件）まで完了。残作業は 11,017件全件 DB での検索確認、WinSW 常駐サービス・ファイアウォール・タスクスケジューラ配備、および 2回目全体レビュー（[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)）指摘・Issue #1 残項目の採否判断。

### [FACT] HX90 実機ベンチマークおよび初回全件同期・prune 検証結果

- 環境構築：HX90 実機（Windows 11 AMD64 / `logical_cpus=16` / メモリ 32GB）に `uv` を導入し、`uv sync`（Python 3.12.16）およびリポジトリ外 PowerShell スクリプトによる環境変数設定を実施。
- 実機ベンチマーク結果（`uv run redmine-rag-bench --num-docs 100 --num-queries 20 --total-issues 11000`、`cl-nagoya/ruri-v3-310m`, `device=cpu`, `threads=8`, `batch_size=16`, `max_text_length=4000`）：
  - モデル読込：`83.77 s`（初回ダウンロード込み、`warmup: 0.12 s`）
  - 文書埋め込み：`100 件 -> 131.65 s (0.76 docs/s, 1316.5 ms/doc)`
  - 全件推定：`11,000 件 -> 14481.0 s (241分21.0秒)`（約4時間）
  - ベクトル検証：`shape=(100, 768), dtype=float32, mean_l2_norm=1.000000`
  - クエリ推論（20回）：`mean=93.9 ms, p50=92.8 ms, p95=107.0 ms (min=83.4, max=108.1)`
  - 行列積検索（11,000件, `top_k=5`）：`mean=0.87 ms, p50=0.83 ms, p95=0.92 ms (min=0.76, max=1.54)`
  - 実行時リソース：CPU 約54%（3.10 GHz）、メモリ 13.5 / 31.4 GB（43%、圧縮 0 MB）。`MAX_TEXT_LENGTH=4000`（既定値）で実用十分であることを確認（[docs/design.md](../design.md) セクション 5.2 完了）。
- 実 Redmine 疎通・初回全件同期・`prune` 検証：
  - 7日分スモーク同期（`uv run redmine-rag-sync --mode full --lookback-days 7 --no-reload`）：`fetched=69, upserted=69, skipped_private=0, skipped_unchanged=0, deleted=0, total_in_db=69`。実データ 69 件で `uv run redmine-rag-server` の検索画面表示をメンテナーが確認し OK。
  - 非管理者の専用ユーザーを作成して API キーを発行し、二重防御構成へ切り替え。
  - 初回全件同期（`uv run redmine-rag-sync --mode full --no-reload`）：`fetched=11019, upserted=10950, skipped_private=0, skipped_unchanged=69, deleted=0, total_in_db=11019` で完走。
  - 整合性チェック（`uv run redmine-rag-sync --mode prune --no-reload`）：約4分で完了し、`fetched=0, upserted=0, deleted=2, total_in_db=11017` を確認。
  - 公開チケットでは Redmine 応答の `is_private` キーが省略され、`omitted 'is_private'` 警告ログが正常に出力されることを確認。専用ユーザー権限と `prune` の組み合わせで整合性を担保できることを確認。

### [OPEN] 全件 DB 検索確認・WinSW/タスクスケジューラ配備・レビュー残項目の判断

- 確認済みの範囲：HX90 実機での環境構築・ベンチマーク・7日分疎通・専用ユーザー切替・11,017件の同期・`prune` 検証まで完了。
- 次の作業と担当：
  1. メンテナー：11,017件全件 DB で `uv run redmine-rag-server` の検索精度・応答を確認し、WinSW 常駐サービス・Windows Defender ファイアウォール・タスクスケジューラ配備を実施する（環境変数スクリプトのリポジトリ外配置確認および [docs/design.md](../design.md) セクション 5 の残り要確認事項確認を含む）。
  2. メンテナー：2回目全体レビュー（[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)）の指摘1〜5および [Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1) の残る低優先 minor 3項目の採否を判断する。

## 20261216-b94vzb

- 日時：2026-12-16 20:20 +09:00
- 担当：メンテナー（人：フィードバック募集キットの作成・コミット）、Claude Opus 5.5 / Claude Code（開発ログ・引継ぎサマリへの反映）。`711201f` の作成に LLM が関与したかはコミットから判別できないため記載しない
- テーマ：社内フィードバック募集キット（`docs/feedback-kit.md`）の追加を開発ログへ反映
- 課題：feedback-kit
- 確認した統合先のコミット：711201f（`origin/main`、ローカル `main` と一致）
- 前提・参照：[20261216-hx90ok](devlog-0001.md#20261216-hx90ok)、[docs/feedback-kit.md](../feedback-kit.md)
- 引継ぎ：`711201f` で追加済みのフィードバック募集キットを記録し、`handover.md` の反映位置を本セッションへ進めた。案内文の送付と事例収集は、全件 DB 検索確認・常駐サービス配備の後にメンテナーが行う。

### [FACT] 711201f で追加されたフィードバック募集キットの内容

- 対象コミット：`711201f`（`docs: 社内フィードバック募集キットを追加`、`docs/feedback-kit.md` 新規62行のみ）。開発ログ・`handover.md` の更新は含まれておらず、本セッションで反映した。
- [docs/feedback-kit.md](../feedback-kit.md) の構成：
  1. 社内案内文（コピペ用。URL・連絡先はプレースホルダ `<社内URL>`・`<連絡先>`）
  2. 集める項目（検索文・期待チケット・結果の3点を利用者から収集し、分類は受け側で行う）。指標は Recall@5 と平均順位（入った事例のみ）
  3. 失敗の切り分け表（A：情報がコメント側 → journals 取り込み、B：キーワード不一致 → ハイブリッド検索、C：長文の後半 → チャンク分割、D：順位付け → リランカー、E：フィールドの重み → 重み付け、F：対象外）。30〜50件を集めて多い分類から対応する方針
  4. 運用メモ（検索文ログ取得時の利用者への明示、評価セットとしての保存、`is_private` 欠落警告ログの初期監視）
- 前提として記載された数値（11,019件 → `prune` 後 11,017件、クエリ推論 mean 93.9 ms、行列積 0.87 ms、`MAX_TEXT_LENGTH=4000`）は [20261216-hx90ok](devlog-0001.md#20261216-hx90ok) の記録と一致する。対象範囲（更新日5年以内、プライベート除外、journals 対象外）は [docs/design.md](../design.md) の記述と一致する。
- 実在の URL・連絡先・APIキー等の機密情報は含まれていない（プレースホルダのみ）。

### [OPEN] 社内試用の案内・事例収集、および担当欄の記載漏れ

- 確認済みの範囲：キットの内容と、既存記録・設計との整合まで。社内への案内は未実施。
- 次の作業と担当：
  1. メンテナー：全件 DB での検索確認と WinSW 常駐サービス等の配備（[20261216-hx90ok](devlog-0001.md#20261216-hx90ok) の残作業）の後、案内文を送付し、事例を収集・分類する。
  2. メンテナー：[20261216-hxbat5](devlog-0001.md#20261216-hxbat5) と [20261216-psenv3](devlog-0001.md#20261216-psenv3) は、LLM 名の記載を必須化した `c46ae40`（2026-12-16 13:20）より後のセッションだが、担当欄が「AI」のみとなっている。担当した LLM が判明すれば `[CORRECTION]` で追記し、判明しなければ `LLM不明` として訂正する。

## 20261216-eh4fht

- 日時：2026-12-16 20:34 +09:00
- 担当：メンテナー（人：採否判断）、Claude Opus 5.5 / Claude Code（指摘の再評価・実装・テスト・記録）
- テーマ：2回目全体レビュー指摘の採否と、指摘2（日次 `--prune`）・指摘3（reload のプロキシ回避）の実装
- 課題：full-review-2
- 確認した統合先のコミット：03a6e80（`origin/main`）。作業ブランチ `fix/review2-daily-prune-reload-proxy`
- 前提・参照：[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)（指摘の元記録）、[20261216-hx90ok](devlog-0001.md#20261216-hx90ok)（実機での全件同期・`prune` 所要時間）
- 引継ぎ：指摘2・3を実装しコミット済み。push はメンテナーが Windows 側から行い、その後 PR を作成する。指摘1・4・5の採否はメンテナーの判断待ち（下記 [PROPOSAL]）。

### [DECISION] 指摘2・3を採用する

- 承認者と根拠：メンテナー。本セッションでの「指摘2と3を実装してPR作成まで進めて」という指示による。
- 適用範囲と反映先：
  - 指摘2：日次タスクを `--mode incremental --prune` とする。[deploy/winsw/README.md](../../deploy/winsw/README.md)、[README.md](../../README.md)、[docs/design.md](../design.md)（3.2・5.1）へ反映。
  - 指摘3：`trigger_reload` の `httpx.Client` に `trust_env=False` を指定する。[src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)、[docs/design.md](../design.md)（3.2）へ反映。

### [FACT] 指摘2・3の実装内容と検証結果

- 指摘2：コード変更なし（`--prune` は `incremental` と併用可能な既存オプション）。`src/redmine_rag/sync.py` の `sync_issues` を読み、`--mode incremental --prune` では差分更新とカーソル保存の後に `prune` を行い、最後に1回だけ reload することを確認した。`set_sync_state` と `delete_issues` はそれぞれ `with conn:` でコミットされるため、`prune` が安全ガードで中断しても差分更新の結果は残る。ドキュメントでは週次の `--mode prune` を日次タスクへ統合し、`--mode prune` 単独は手動確認用とした。
- 指摘3：httpx 0.29.0 の `Client.__init__` は `allow_env_proxies = trust_env and transport is None` としている。本番の `trigger_reload` は `transport=None` で呼ばれるため、プロキシ環境変数があると `127.0.0.1` 宛ての要求がプロキシへ送られる。`trust_env=False` を指定して修正した。
- 追加テスト：`tests/test_sync.py::test_trigger_reload_ignores_proxy_env`（`HTTP_PROXY`・`http_proxy`・`ALL_PROXY` の3パターン）。本番と同じく `transport=None` でクライアントを生成し、直接接続用の transport だけをモックに差し替える。修正前のコードでは3件とも `ReloadError` で失敗し、修正後は通過することを確認した。なお `transport` を渡す既存テストの方式では、httpx が環境変数のプロキシを無効にするため、この不具合を検出できない。
- 検証（WSL2、いずれも `uv run --frozen --offline`）：`pytest -q`：`90 passed`。`ruff check .`・`ruff format --check .`・`mypy src tests scripts`：すべて通過。`git diff --check`：異常なし。
- 未検証：HX90 実機（Windows）でのタスクスケジューラ実行と、HX90 にプロキシ環境変数が設定されているかの確認。

### [PROPOSAL] 指摘1・4・5の採否案（メンテナー未承認）

- 指摘1（中断した `full` の後の `incremental` で未取得分が欠落する）：**採用（優先度を下げる）**。初回全件同期は完走しており（[20261216-hx90ok](devlog-0001.md#20261216-hx90ok)）、現在の DB には影響がない。ただし DB を作り直すとき（モデルの変更や破損など）に `full` が中断すると再発する。まず README に「`full` が中断したら `full` を再実行する」と追記し、コードの修正（design.md 3.2 の変更を伴う）は後で行う。
- 指摘4（ページの取得中に先行チケットが6件以上消えると読み飛ばす）：**不採用（見送り）**。取得順は `sort=id:asc`（`src/redmine_rag/redmine.py`）のため、更新では一覧から外れない。外れるのは削除・非公開化・プロジェクト移動のときだけで、1ページを処理する間（約2分）に6件以上起きる可能性は低い。`prune` 中に起きると読み飛ばしたチケットを誤って削除するが、次の `full` で戻るため影響は限られる。
- 指摘5（細かい点）：一部を採用する。
  - **採用**：`redmine-rag-seed` の既定の投入先を変える（`src/redmine_rag/seed.py` の `parse_args` は `DB_PATH` を既定値に使うため、本番環境で実行すると本番 DB にダミーデータが混ざる）。
  - **採用（社内試用の前）**：UI の入力欄に4000文字の上限を表示し、超過時のメッセージを分かりやすくする。更新日時を JST で表示する。
  - **採用**：同期ロック・ページ重複・`Retry-After` の上限・`custom_fields_text` の JSON 形式を design.md へ反映する。
  - **任意**：CI の追加（1人での保守で、毎回ローカルでテストを実行しているため）。

### [OPEN] push・PR作成と残る指摘の採否

- 確認済みの範囲：上記の自動テストと静的検査まで。
- 次の作業と担当：
  1. メンテナー：Windows 側から `fix/review2-daily-prune-reload-proxy` を push する。その後 Claude Code が PR を作成する。
  2. メンテナー：HX90 のタスクスケジューラへ日次タスク（`--mode incremental --prune`）を登録する。
  3. メンテナー：上記 [PROPOSAL] の指摘1・4・5の採否を判断する。

## 20261216-3z4b6e

- 日時：2026-12-16 20:44 +09:00
- 担当：メンテナー（人：PR レビュー依頼・マージ指示）、Claude Opus 5.5 / Claude Code（レビュー確認・軽微指摘の反映・マージ）
- テーマ：PR #3（2回目レビュー指摘2・3）のレビュー対応とマージ
- 課題：full-review-2
- 確認した統合先のコミット：03a6e80（`origin/main`）。PR の head は 069a8a6
- 前提・参照：[PR #3](https://github.com/otaskannoy/redmine-rag/pull/3)、[20261216-eh4fht](devlog-0001.md#20261216-eh4fht)
- 引継ぎ：レビューで「マージ可」とされ、軽微指摘1件をドキュメントに反映したうえで `main` へマージする。HX90 では最新の `main` を取り込み、日次タスクを `--mode incremental --prune` で登録する。

### [FACT] PR #3 のレビュー結果と対応

- レビュー：PR #3 へのコメント（メンテナーのアカウントから投稿。本文の記載によれば Muse によるレビュー。差分とテスト内容の静的確認で、テストの再実行はしていない）。結論は「マージ可」。
  - 指摘2：`--mode incremental --prune` が差分更新 → カーソル保存 → `prune` → reload 1回の順に動くこと、README・`deploy/winsw/README.md`・`docs/design.md` の記述が整合しており、週次 `prune` の旧記述が残っていないことを確認済みとされた。
  - 指摘3：`trust_env=False` が正しい対処であること、回帰テストが本番と同じ `transport=None` の経路で検証していることを確認済みとされた。
  - 軽微指摘（マージ後でも可）：`prune` が安全ガードで中断し、削除が0件だった場合は reload が実行されず、検索への反映が次の成功時まで遅れる。この点をドキュメントに書いておくとよい。
- 対応：軽微指摘は `src/redmine_rag/sync.py` の例外処理（削除が1件以上のときだけ best-effort で reload する）の読み取りと一致するため、[deploy/winsw/README.md](../../deploy/winsw/README.md) と [docs/design.md](../design.md) 3.2 に一文を追加した。コードの変更はない。
- CI：PR に CI のチェックはない（`gh pr checks 3`：no checks reported）。マージ前に GitHub 上でマージ可能（`mergeStateStatus: CLEAN`）であることを確認した。

### [OPEN] HX90 への反映と残る指摘の採否

- 次の作業と担当：
  1. メンテナー：HX90 で最新の `main` を取り込み、タスクスケジューラに日次タスク（`--mode incremental --prune`）を登録する。
  2. メンテナー：[20261216-eh4fht](devlog-0001.md#20261216-eh4fht) の [PROPOSAL]（指摘1・4・5の採否案）を判断する。

## 20261216-h7vtsx

- 日時：2026-12-16 20:51 +09:00
- 担当：メンテナー（人：採否判断）、Claude Opus 5.5 / Claude Code（実装・テスト・記録）
- テーマ：2回目全体レビュー指摘1・4・5の採否確定と実装
- 課題：full-review-2
- 確認した統合先のコミット：ce50ef7（`origin/main`、PR #3 マージ後）。作業ブランチ `fix/review2-remaining-items`
- 前提・参照：[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)（指摘の元記録）、[20261216-eh4fht](devlog-0001.md#20261216-eh4fht)（採否案）
- 引継ぎ：指摘1（手順の追記）と指摘5（採用分）を実装した。指摘4は見送り、CI は追加しない。指摘1のコード修正は今後の課題として残す。

### [DECISION] 指摘1・4・5の採否

- 承認者と根拠：メンテナー。本セッションでの「指摘1・4・5は提案どおりで進めて」という指示による。対象は [20261216-eh4fht](devlog-0001.md#20261216-eh4fht) の [PROPOSAL]。
- 適用範囲と反映先：
  - 指摘1：**採用（優先度を下げる）**。今回は手順として「`full` が中断したら `full` を再実行する」を [README.md](../../README.md)・[deploy/winsw/README.md](../../deploy/winsw/README.md)・[docs/design.md](../design.md) 3.2 に記載する。コードの修正は後で行う。
  - 指摘4：**不採用（見送り）**。理由（ID 順の取得のため更新では一覧から外れず、6件以上消える頻度が低い）を [docs/design.md](../design.md) 3.2 に記載する。
  - 指摘5：`redmine-rag-seed` の既定の投入先の変更、UI の文字数上限表示と分かりやすいエラー表示、更新日時の JST 表示、design.md への仕様反映を**採用**する。CI の追加は**今回は行わない**（提案では「任意」）。

### [FACT] 実装内容と検証結果

- 指摘1：README と WinSW 手順に「`full` が途中で失敗・中断した場合は `incremental` ではなく `full` を再実行する」を追記した。design.md 3.2 に理由（カーソルがないときの `incremental` は `MAX(updated_on)` を起点にするため、ID 順の途中で止まった `full` の未取得分を補えない）を記載した。コードは変更していない。
- 指摘5（seed）：[src/redmine_rag/seed.py](../../src/redmine_rag/seed.py) の既定の投入先を `./data/redmine_rag_seed.db`（`DEFAULT_SEED_DB_PATH`）とし、`DB_PATH` 環境変数を参照しないようにした。ダミーの ID は 10001 から始まるため、本番 DB へ投入すると実チケットを上書きしうる（`generate_dummy_records` の `issue_id = 10001 + idx` による）。README の手順は、ダミー用 DB を検索サーバーで参照するための `$env:DB_PATH` の設定例を加えた。テスト `test_seed_default_db_path_ignores_db_path_env` を追加した。
- 指摘5（UI）：[src/redmine_rag/static/index.html](../../src/redmine_rag/static/index.html)
  - 入力欄の下に「N / 4000 文字」を表示し、超過時は赤字にする。超過したまま検索すると、送信せずに「4000 文字以内で入力してください（現在 N 文字）」と表示する。文字数はサーバーの `len()` と合わせるため、コードポイント数（`Array.from`）で数える。
  - HTTP 422 は文字数上限の案内、HTTP 429 は「少し待ってから再度」の案内を表示する。
  - 更新日時を `Intl.DateTimeFormat`（`timeZone: "Asia/Tokyo"`）で「2026/12/16 18:05 (JST)」の形式に変換する。解釈できない値はそのまま表示する。
  - 上限値は `data-max-length` 属性に持たせ、`tests/test_api.py` で API の `MAX_QUERY_LENGTH` と一致することを検査する。
- 指摘5（design.md）：同期ロック（`<DBファイル名>.sync.lock`）、ページ重複（5件）、Redmine API のリトライ（最大3回、指数バックオフ、`Retry-After` の上限60秒）、`custom_fields_text` の JSON 形式を追記した。いずれも `src/redmine_rag/sync.py`・`redmine.py`・`embedding.py`・`search.py` の現在の実装を読んで記載した。
- 検証（WSL2、いずれも `uv run --frozen --offline`）：`pytest -q`：`91 passed`。`ruff check .`・`ruff format --check .`・`mypy src tests scripts`：すべて通過。`git diff --check`：異常なし。UI のスクリプトは Node.js で構文を確認し、日時の変換結果（`2026-12-16T09:05:00Z` → `2026/12/16 18:05`）とコードポイント数の数え方を確認した。
- 未検証：ブラウザでの実際の表示と操作。

### [OPEN] PR のレビュー・マージと、指摘1のコード修正

- 次の作業と担当：
  1. メンテナー：PR をレビューし、ブラウザで文字数表示・エラー表示・JST 表示を確認したうえでマージを判断する。
  2. 担当未定（メンテナーが割り当てる）：指摘1のコード修正（`full` 開始時にカーソルを削除し、カーソルのない `incremental` は `lookback_cutoff` を起点に `updated_on` が一致するチケットをスキップする案。design.md 3.2 の変更を伴う）。

## 20261216-82vnae

- 日時：2026-12-16 20:56 +09:00
- 担当：メンテナー（人：PR レビュー依頼）、Claude Opus 5.5 / Claude Code（レビュー確認・軽微指摘の反映）
- テーマ：PR #4（2回目レビュー指摘1・5）のレビュー対応
- 課題：full-review-2
- 確認した統合先のコミット：ce50ef7（`origin/main`）。PR の head は ff435a1
- 前提・参照：[PR #4](https://github.com/otaskannoy/redmine-rag/pull/4)、[20261216-h7vtsx](devlog-0001.md#20261216-h7vtsx)
- 引継ぎ：レビューの結論は「マージ可（ブラウザでの表示確認後に）」。軽微指摘3件のうち2件を反映した。マージはメンテナーのブラウザ確認を待つ。

### [FACT] PR #4 のレビュー結果と対応

- レビュー：PR #4 へのコメント（メンテナーのアカウントから投稿。本文の記載によれば Muse によるレビュー。差分とテスト内容の静的確認で、テストの再実行はしていない）。結論は「マージ可。ただしブラウザでの文字数表示・エラー表示・JST 表示を確認してからマージする」。
- 軽微指摘1（design.md の欠落理由がカーソル未記録時に偏っている）：**反映した**。`full` は失敗時にカーソルを更新しないため、カーソルが記録済みのときも、以前のカーソル（例：7日分の疎通同期の完了時刻）を起点にする `incremental` では未取得分を補えない（[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd) の再現結果とも一致）。[docs/design.md](../design.md) 3.2 を両方の場合を書く形に直した。
- 軽微指摘2（HTTP 422 の案内が、カテゴリの文字数超過など、問い合わせ内容以外のエラーでも文字数上限の案内になる）：**反映した**。FastAPI の 422 応答の `detail[].loc` の末尾で項目を判別し、`category` ならカテゴリの上限（200文字）、`query` なら問い合わせ内容の上限（1〜4000文字）、それ以外は「入力内容を確認してください」と表示する。カテゴリ入力欄に `data-max-length="200"` を持たせ、`tests/test_api.py` で API の `MAX_CATEGORY_LENGTH` と一致することを検査する。
  - 422 応答の `loc` は、FastAPI の TestClient で確認した（4001文字の `query` → `['body', 'query']`、201文字の `category` → `['body', 'category']`、空白だけの `query` → `['body', 'query']`）。
  - UI の関数は Node.js で DOM を模して確認した（`category`・`query`・`top_k`・JSON でない応答の4パターンで、それぞれ意図した文言になる。429・500 の文言と、JST 変換・解釈できない値・空の値の表示も確認した）。
- 軽微指摘3（指摘1のコード修正が担当未定のまま devlog にだけ残っている。Issue などで追跡するとよい）：メンテナーの指示により [Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5) を作成した（原因・再現結果・修正案・完了条件を記載。担当は未定）。
- 検証（WSL2、いずれも `uv run --frozen --offline`）：`pytest -q`：`91 passed`。`ruff check .`・`ruff format --check .`・`mypy src tests scripts`：すべて通過。`git diff --check`：異常なし。
- 未検証：ブラウザでの実際の表示と操作。

### [OPEN] ブラウザでの確認・マージと、指摘1のコード修正の追跡

- 次の作業と担当：
  1. メンテナー：ブラウザで文字数表示・エラー表示・JST 表示を確認し、PR #4 のマージを判断する。
  2. 担当未定（メンテナーが割り当てる）：指摘1のコード修正（[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5)）。

## 20261216-2kticx

- 日時：2026-12-16 21:03 +09:00
- 担当：メンテナー（人：マージ判断）、Claude Opus 5.5 / Claude Code（再レビューの確認・記録・マージ）
- テーマ：PR #4 の再レビュー確認と、ブラウザ確認前のマージ
- 課題：full-review-2
- 確認した統合先のコミット：ce50ef7（`origin/main`）。PR の head は 729ce49
- 前提・参照：[PR #4](https://github.com/otaskannoy/redmine-rag/pull/4)、[20261216-82vnae](devlog-0001.md#20261216-82vnae)、[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5)
- 引継ぎ：本コミットを含めて PR #4 を `main` へマージする。ブラウザでの表示確認はマージ後、2026-12-17 にメンテナーが職場環境で行う。不具合があれば新しい PR で直す。

### [FACT] PR #4 の再レビュー結果

- レビュー：PR #4 への2件目のコメント（メンテナーのアカウントから投稿。本文の記載によれば Muse によるレビュー。対象は `f503181` までで、差分とテスト内容の静的確認。テストの再実行とブラウザでの表示確認はしていない）。結論は「マージ可。ただしブラウザでの文字数表示・エラー表示・JST 表示を確認してからマージする」。
  - 前回の軽微指摘3件（design.md の欠落理由、422 の案内の項目別表示、指摘1の追跡）は対応済みと確認された。
  - 2コミット目はドキュメントと UI のエラー表示のみで、同期・seed などのロジックへの回帰はないとされた。
  - 新たな軽微指摘：`query` と `category` が同時に不正な場合は、カテゴリの案内が優先して表示される（レビューでも実害は小さいとされた）。
- 対応しない判断の根拠：UI は `query` が空の場合と4000文字を超える場合を送信前に止める（`runSearch`）。このため、`query` と `category` が同時に 422 になる状況は通常の操作では起きない。コードは変更していない。
- `729ce49`（[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5) の番号を開発ログ・引継ぎサマリへ記録しただけのコミット）は、この再レビューの対象外。
- これまでの検証（[20261216-82vnae](devlog-0001.md#20261216-82vnae)）：`pytest -q`：`91 passed`。`ruff check .`・`ruff format --check .`・`mypy src tests scripts`：すべて通過。UI の関数は Node.js で DOM を模して確認済み。

### [DECISION] ブラウザでの表示確認の前に PR #4 をマージする

- 承認者と根拠：メンテナー。本セッションでの「今は自宅の環境なので確認できない。明日確認するので、ログに全部記録してマージして」という指示による。
- 適用範囲と反映先：PR #4（本コミットを含む）を `main` へマージする。ブラウザでの表示確認は、マージ前の条件からマージ後の確認作業へ移す。下記 [OPEN] で追跡する。

### [OPEN] マージ後のブラウザ確認（2026-12-17 予定）

- 確認済みの範囲：自動テスト・静的検査と、Node.js で DOM を模した UI 関数の確認まで。実際のブラウザでの表示と操作は未確認。
- 次の作業と担当：
  1. メンテナー（2026-12-17、職場環境）：最新の `main` で検索サーバーを起動し、ブラウザで次を確認する。不具合があれば新しい PR で直す。
     - 入力欄の下に「N / 4000 文字」が表示され、入力に合わせて更新される。4000文字を超えると赤字になり、検索ボタンを押すと送信されずに文字数超過の案内が出る。
     - カテゴリに201文字以上を入れて検索すると、カテゴリの上限（200文字）の案内が出る。
     - 検索結果の更新日時が「YYYY/MM/DD HH:MM (JST)」の形式で、Redmine 上の更新日時と一致する。
  2. 担当未定（メンテナーが割り当てる）：指摘1のコード修正（[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5)）。

## 20261216-9x195b

- 日時：2026-12-16 21:10 +09:00
- 担当：メンテナー（人：実装の指示）、Claude Opus 5.5 / Claude Code（実装・テスト・記録）
- テーマ：中断した `full` の後の `incremental` で未取得分が欠落する問題のコード修正（2回目全体レビュー指摘1）
- 課題：full-review-2、[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5)
- 確認した統合先のコミット：c51fac1（`origin/main`、PR #4 マージ後）。作業ブランチ `fix/issue-5-resume-interrupted-full`
- 前提・参照：[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)（指摘1の再現）、[20261216-h7vtsx](devlog-0001.md#20261216-h7vtsx)（指摘1の採否）
- 引継ぎ：Issue #5 の修正案どおりに実装し、PR を作成した。HX90 の現在の DB はカーソルが記録済みなので、通常の日次同期の動きは変わらない。

### [DECISION] Issue #5 を実装する

- 承認者と根拠：メンテナー。本セッションでの「Issue #5を実装してPR作成まで進めて」という指示による。
- 適用範囲と反映先：[src/redmine_rag/sync.py](../../src/redmine_rag/sync.py)・[src/redmine_rag/db.py](../../src/redmine_rag/db.py)、[docs/design.md](../design.md) 3.2、[README.md](../../README.md)、[deploy/winsw/README.md](../../deploy/winsw/README.md)。

### [FACT] 実装内容と検証結果

- `db.py`：カーソルを消す `delete_sync_state` を追加した（`with conn:` でコミットする。キーがなければ何もしない）。
- `sync.py` の `sync_issues`：
  - `full` は開始時にカーソル（`last_successful_sync_at`）を削除してコミットする。最後まで成功したときだけ新しいカーソルを保存する（保存処理は従来どおり）。
  - カーソルがない `incremental` は、`MAX(updated_on)` ではなく `lookback_cutoff`（既定5年）を起点にし、`updated_on` が DB と一致するチケットの再埋め込みをスキップする（`full` と同じ扱い。`--force-reembed` 指定時はスキップしない）。
  - これにより、`full` が中断した後の `incremental` は `full` の続きとして未取得分を埋め込み、完走した時点でカーソルを保存して通常の差分同期に戻る。
  - `MAX(updated_on)` を起点にする旧来の処理と、不正な `updated_on` のときの警告ログは不要になったため削除した。`db.py` の `get_latest_updated_on` は `sync.py` からは使われなくなったが、関数とその単体テストは残した。
- テスト（`tests/test_sync.py`・`tests/test_db.py`）：
  - 追加：`test_incremental_after_interrupted_full_fills_missing_issues`。30件を ID 順にページ取得する偽の Redmine で、`full` を4ページ目（offset 15）で失敗させた後に `incremental` を実行する。カーソルがない場合と、7日分の疎通同期でカーソル記録済みの場合の2パターンで、次のことを確認する。
    - 中断した `full` の後にカーソルが残らない。
    - 次の `incremental` で30件すべてがそろい、埋め込むのは未取得分だけ。
    - その次の `incremental` は新しいカーソルを起点に戻る。
  - 置き換え：`MAX(updated_on)` を前提にした2件（`test_incremental_sync_legacy_db_fallback_clamps_future_timestamp`、`test_incremental_sync_legacy_fallback_handles_empty_or_invalid_updated_on`）を、`test_incremental_without_cursor_scans_lookback_window_and_skips_unchanged` に置き換えた（カーソルのない DB で `lookback_cutoff` が起点になり、変更のないチケットをスキップすることを確認する）。
  - 追加：`delete_sync_state` の単体テスト（`tests/test_db.py`）。
  - 修正前の `sync.py`・`db.py` に戻すと、新しいテスト3件（パラメータ化を含む）はすべて失敗することを確認した（起点が `MAX(updated_on)` になる、未取得分が残る、中断した `full` の後にカーソルが残る）。
  - テストを書く途中で、期待値の誤り（疎通同期で ID 20 が取得済みのため、5件単位の保存に届かない ID 16〜19 が未保存になる）に気づき、期待値を確実に保存される範囲に直した。実装の不具合ではない。
- 検証（WSL2、いずれも `uv run --frozen --offline`）：`pytest -q`：`92 passed`。`ruff check .`・`ruff format --check .`・`mypy src tests scripts`：すべて通過。`git diff --check`：異常なし。
- ドキュメント：
  - 「`full` が中断したら `full` を再実行する」という必須の手順を、「次の日次同期が自動で補う（その回は約4分の一覧取得と未取得分の埋め込みで時間がかかる）。すぐ補いたい場合は `full` を再実行する」に改めた。
  - 新たに注意書きを加えた：`--force-reembed` 付きの `full` が中断した場合は、必ず `--force-reembed` 付きで `full` を再実行する。`incremental` は `updated_on` が変わらないチケットを再計算しないため、再計算前のベクトルが混在したまま残る（修正前も同じ制約だったが、記載がなかった）。
- 未検証：HX90 実機・実 Redmine での動作。

### [OPEN] PR のレビュー・マージと HX90 への反映

- 次の作業と担当：
  1. メンテナー：PR をレビューし、マージを判断する。マージで Issue #5 が閉じる。
  2. メンテナー：マージ後、HX90 で最新の `main` を取り込む。現在の DB はカーソルが記録済みなので、追加の作業は不要。

## 20261216-ukkiew

- 日時：2026-12-16 21:15 +09:00
- 担当：メンテナー（人：PR レビュー依頼）、Claude Opus 5.5 / Claude Code（レビュー確認・軽微指摘の反映）
- テーマ：PR #6（Issue #5）のレビュー対応
- 課題：full-review-2、[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5)
- 確認した統合先のコミット：c51fac1（`origin/main`）。PR の head は 3ff0968
- 前提・参照：[PR #6](https://github.com/otaskannoy/redmine-rag/pull/6)、[20261216-9x195b](devlog-0001.md#20261216-9x195b)
- 引継ぎ：レビューの結論は「マージ可」。軽微指摘2件をドキュメントに反映した。マージはメンテナーの判断待ち。

### [FACT] PR #6 のレビュー結果と対応

- レビュー：PR #6 へのコメント（メンテナーのアカウントから投稿。本文の記載によれば Muse によるレビュー。差分とテスト内容の静的確認で、テストの再実行はしていない）。結論は「マージ可」。
  - 確認された点：`full` 開始時のカーソル削除と完走時のみの保存、カーソルのない `incremental` による続きの取得（補完自体が中断しても、カーソルは保存されないので次回また続きから進む）、偽の Redmine が `updated_on` の条件とページングを実際に再現していること、ドキュメントの整合と `--force-reembed` 中断時の制約の記載。
- 軽微指摘1（カーソルのない旧 DB では、最初の `incremental` が一度だけ全件の一覧取得になる。移行時の注意があるとよい）：**反映した**。[docs/design.md](../design.md) 3.2 と [deploy/winsw/README.md](../../deploy/winsw/README.md) に記載した。HX90 の DB はカーソルが記録済みのため該当しない。
- 軽微指摘2（補完は既定の lookback（5年）が前提。短い `--lookback-days` を付けた手動の `incremental` を先に実行すると、残りが補われない）：**ドキュメントで対応した**。コードの読み取りで確認した：カーソルのない `incremental` は `lookback_cutoff` を起点にし、成功するとカーソルを保存するため、短い期間で成功すると以後は補われない。これは7日分の疎通同期の `full` 後に5年分の `full` が必要なのと同じ性質で、日次タスクは既定値で動くため、コードは変更せず、既定の期間で `full` を再実行するよう design.md 3.2 と WinSW 手順に記載した。
- コードの変更はないため、テストは再実行していない（直前の検証は [20261216-9x195b](devlog-0001.md#20261216-9x195b) の `92 passed`）。`git diff --check`：異常なし。

### [OPEN] PR #6 のマージ

- 次の作業と担当：メンテナーがマージを判断する。マージで Issue #5 が閉じる。マージ後、HX90 で最新の `main` を取り込む（追加の作業は不要）。

## 20261216-q81pzw

- 日時：2026-12-16 21:18 +09:00
- 担当：メンテナー（人：マージ指示）、Claude Opus 5.5 / Claude Code（マージ・記録）
- テーマ：PR #6（Issue #5）のマージと記録の更新
- 課題：full-review-2、[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5)
- 確認した統合先のコミット：76f28ec（`origin/main`、PR #6 マージ後）
- 前提・参照：[PR #6](https://github.com/otaskannoy/redmine-rag/pull/6)、[20261216-9x195b](devlog-0001.md#20261216-9x195b)、[20261216-ukkiew](devlog-0001.md#20261216-ukkiew)
- 引継ぎ：PR #6 をマージし、Issue #5 は自動で閉じた。2回目全体レビューの指摘はすべて対応を終えた（指摘4は見送り）。残るのは PR #4 のブラウザでの表示確認（2026-12-17）のみ。

### [FACT] PR #6 のマージ結果

- メンテナーの指示「マージして」により、PR #6 を head `bf0c495` に固定してマージコミット方式でマージした（マージコミット `76f28ec`）。マージ前の GitHub 上の状態は `MERGEABLE` を確認した。
- [Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5) は PR 本文の `Closes #5` により `CLOSED` になった。
- 作業ブランチ `fix/issue-5-resume-interrupted-full` はリモート・ローカルとも削除した。ローカルの `main` は `origin/main` と一致する。
- マージ後の `main` で `uv run --frozen --offline pytest -q`：`92 passed`。
- [20261216-ukkiew](devlog-0001.md#20261216-ukkiew) の [OPEN]（PR #6 のマージ）は本セッションで完了した。
- 2回目全体レビュー（[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)）の指摘の最終状態：
  - 指摘1：手順の追記（PR #4）とコード修正（PR #6、Issue #5）で対応済み。
  - 指摘2・3：PR #3 で対応済み。
  - 指摘4：見送り（理由は [docs/design.md](../design.md) 3.2）。
  - 指摘5：CI 以外を PR #4 で対応済み。CI は追加しない。

### [OPEN] HX90 への反映と PR #4 のブラウザ確認

- 次の作業と担当：
  1. メンテナー：HX90 で最新の `main` を取り込む。DB はカーソルが記録済みのため、追加の作業は不要。
  2. メンテナー（2026-12-17、職場環境）：PR #4 のブラウザでの表示確認（確認項目は [20261216-2kticx](devlog-0001.md#20261216-2kticx)）。

## 20261216-hjtoui

- 日時：2026-12-16 21:23 +09:00
- 担当：メンテナー（人：修正の指示）、Claude Opus 5.5 / Claude Code（ドキュメントと実装の突き合わせ・修正・記録）
- テーマ：ドキュメントと実装の差異の点検と修正
- 課題：docs-impl-alignment
- 確認した統合先のコミット：a11f6be（`origin/main`）。作業ブランチ `docs/align-docs-with-implementation`
- 前提・参照：[20261216-q81pzw](devlog-0001.md#20261216-q81pzw)（Issue #5 マージ後の状態）
- 引継ぎ：見つかった差異6件をすべて直し、Issue #5 の修正で不要になった `get_latest_updated_on` を削除した。PR を作成済みで、レビュー待ち。

### [FACT] 点検の範囲と結果

- 点検対象：`README.md`・`docs/design.md`・`deploy/winsw/README.md`・`deploy/winsw/redmine-rag.xml`・`.env.example`・`scripts/set_env.example.ps1` と、`src/redmine_rag/` の `api.py`・`config.py`・`db.py`・`embedding.py`・`redmine.py`・`search.py`・`sync.py`・`benchmark.py`・`static/index.html`。
- 一致を確認した主な項目：
  - 環境変数の名前と既定値（`.env.example`・design.md 6.2・README・`config.py`）
  - 同期の取得条件（`status_id=*`・`limit=100`・`sort=id:asc`・ページ重複5件）
  - リトライ（最大3回、1・2・4秒、`Retry-After` の上限60秒）と同期ロック
  - `prune` の安全ガード、非公開チケットの即時削除、カーソルの扱い（Issue #5 の修正後）、reload のプロキシ回避
  - API の入力制限、レート制限、`/admin/reload` のローカル限定、`workers=1`、Swagger の既定無効、同じスコアの ID 昇順
  - DB のテーブル構造、WAL、ベクトルが有限値であることの検査、`custom_fields_text` の JSON 形式
  - WinSW の XML と手順書
- 見つかった差異と修正内容：
  1. design.md 3.1 の「`POST /admin/reload` **または DB 更新時刻の検知**」：DB 更新時刻の検知は実装されていない（`search.py` は起動時と `/admin/reload` でのみ読み直す）。記述を削除し、同期バッチ以外で DB を更新した場合は reload か再起動が必要と記載した。
  2. design.md 6.4 の API 仕様：
     - 応答の例に `custom_fields` がなかったので追加した。
     - `top_k` の範囲（1〜50、既定5）と、422・429 を返す条件を追記した。
     - `snippet` の説明を「本文先頭」から、実装どおり「カスタムフィールドと説明を連結した先頭200文字」に直した。
     - `score`・`updated_on`・`custom_fields` の内容の説明を加えた。
  3. `src/redmine_rag/sync.py` のヘルプ文言：
     - `--margin-minutes` は「前回最終更新日時から」を「前回同期の開始時刻（カーソル）から」に直した。
     - `--force-reembed` は「full同期時に」を「full、およびカーソルがないときの incremental で有効」に直した（Issue #5 の修正で後者にも効くようになったため）。
  4. `MAX_TEXT_LENGTH` と問い合わせの上限：API と UI の問い合わせ上限（4000文字）は `MAX_QUERY_LENGTH` の固定値で、`MAX_TEXT_LENGTH` を変えても変わらない。一方 `build_query_text` は問い合わせ文も `MAX_TEXT_LENGTH` で切り詰める。この関係を design.md 3.3・6.2 と README に記載した。
  5. `HF_HOME`：README・WinSW 手順・`set_env.example.ps1` では設定を推奨しているが、`.env.example` と design.md 6.2 になかった。design.md には「設定項目は `.env.example` のみに定義」とあるため、両方に追加した（値は `./cache/huggingface`）。
  6. README 冒頭の「5件（タイトルとURL）表示」：現在の画面（5・10・20件を選択でき、カテゴリ・類似度・更新日時（JST）・カスタムフィールドまたはスニペットを表示）に合わせて書き直した。
- 不要になったコードの削除：`db.py` の `get_latest_updated_on` は、Issue #5 の修正以降どこからも呼ばれていなかったため削除した。専用テスト `test_get_latest_updated_on_ignores_empty_strings` を削除し、`test_latest_updated_on_list_ids_and_delete_issues` からは該当の検査を外して `test_list_ids_and_delete_issues` に改名した。
- 検証（WSL2、いずれも `uv run --frozen --offline`）：`pytest -q`：`91 passed`（テスト1件の削除による減少）。`ruff check .`・`mypy src tests scripts`：通過。`redmine-rag-sync --help` で新しいヘルプ文言が表示されることを確認した。`git diff --check`：異常なし。

### [OPEN] PR のレビュー・マージ

- 次の作業と担当：メンテナーが PR をレビューし、マージを判断する。

## 20261216-txneu6

- 日時：2026-12-16 21:27 +09:00
- 担当：メンテナー（人：PR レビュー依頼）、Claude Opus 5.5 / Claude Code（レビュー確認・軽微指摘の反映）
- テーマ：PR #7（ドキュメントと実装の差異の修正）のレビュー対応
- 課題：docs-impl-alignment
- 確認した統合先のコミット：a11f6be（`origin/main`）。PR の head は 06ae18e
- 前提・参照：[PR #7](https://github.com/otaskannoy/redmine-rag/pull/7)、[20261216-hjtoui](devlog-0001.md#20261216-hjtoui)
- 引継ぎ：レビューの結論は「マージ可」。軽微指摘2件を反映した。マージはメンテナーの判断待ち。

### [FACT] PR #7 のレビュー結果と対応

- レビュー：PR #7 へのコメント（メンテナーのアカウントから投稿。本文の記載によれば Muse によるレビュー。差分と実装コードの静的確認で、テストの再実行はしていない）。結論は「マージ可」。6件の修正と `get_latest_updated_on` の削除は、いずれも実装と一致していると確認された。
- 軽微指摘1（`.env.example` の `HF_HOME=./cache/huggingface` は相対パスのため、タスクスケジューラの作業ディレクトリによっては WinSW とキャッシュが分かれうる）：**反映した**。
  - `.env.example` の例の値を絶対パス `D:\redmine-rag\cache\huggingface` にした（`scripts/set_env.example.ps1` の例と同じ値）。
  - `.env.example` に「WinSW とタスクスケジューラで同じ絶対パスを指定する」というコメントを加えた。
  - design.md 6.2 と README にも、同じ絶対パスを指定すること、相対パスは作業ディレクトリで指す場所が変わることを記載した。
- 軽微指摘2（design.md 6.2 の「チケット本文を切り詰める」は不正確で、実際は件名＋カスタムフィールド＋説明を連結したテキスト全体）：**反映した**。`build_document_text`（`src/redmine_rag/embedding.py`）の実装どおり、「埋め込み対象テキスト（件名＋カスタムフィールド＋説明を連結したもの。問い合わせ文も同様）」に直した。
- コードの変更はないため、テストは再実行していない（直前の検証は [20261216-hjtoui](devlog-0001.md#20261216-hjtoui) の `91 passed`）。`git diff --check`：異常なし。

### [OPEN] PR #7 のマージ

- 次の作業と担当：メンテナーがマージを判断する。

## 20261216-4hrcjy

- 日時：2026-12-16 21:32 +09:00
- 担当：メンテナー（人：修正とマージの指示）、Claude Opus 5.5 / Claude Code（再レビュー確認・修正・記録・マージ）
- テーマ：PR #7 の再レビュー対応とマージ
- 課題：docs-impl-alignment
- 確認した統合先のコミット：a11f6be（`origin/main`）。PR の head は 52481f0
- 前提・参照：[PR #7](https://github.com/otaskannoy/redmine-rag/pull/7)、[20261216-txneu6](devlog-0001.md#20261216-txneu6)
- 引継ぎ：再レビューの軽微な点を反映し、本コミットを含めて PR #7 を `main` へマージする。

### [FACT] PR #7 の再レビュー結果と対応

- レビュー：PR #7 への2件目のコメント（メンテナーのアカウントから投稿。本文の記載によれば Muse によるレビュー。対象は `52481f0`、差分と実装コードの静的確認で、テストの再実行はしていない）。結論は「マージ可」。前回の軽微指摘2件は対応済み、2コミット目はドキュメントのみでコードへの回帰はないとされた。
- 新たな軽微指摘（README のセットアップ手順に「`HF_HOME` を共通パスに設定」とだけ書かれた箇所が残っている。実害はない）：**反映した**。README を「共通の絶対パス」に直した。同じ書き方が [docs/design.md](../design.md) 4章にも残っていたため、あわせて「共通の絶対パス（例: `%BASE%\cache\huggingface`。WinSW の `%BASE%` は WinSW の実行ファイルと設定 XML を置いたディレクトリの絶対パスに展開される）」に直した。README・design.md・`deploy/winsw/README.md` に「共通パス」とだけ書かれた箇所が残っていないことを `git grep` で確認した。
- コードの変更はないため、テストは再実行していない（直前の検証は [20261216-hjtoui](devlog-0001.md#20261216-hjtoui) の `91 passed`）。`git diff --check`：異常なし。

### [DECISION] PR #7 をマージする

- 承認者と根拠：メンテナー。本セッションでの「直してマージして」という指示による。
- 適用範囲と反映先：本コミットを含めて PR #7 を `main` へマージする。

## 20261216-3z6bc9

- 日時：2026-12-16 21:40 +09:00
- 担当：メンテナー（人：採否判断）、Claude Opus 5.5 / Claude Code（残項目の評価・記録・Issue へのコメント）
- テーマ：Issue #1 の低優先 minor 残り3項目の採否
- 課題：[Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1)
- 確認した統合先のコミット：05a7206（`origin/main`）
- 前提・参照：[20261216-mrg2p1](devlog-0001.md#20261216-mrg2p1)（PR #2 マージ時点の残項目）、[20261216-eh4fht](devlog-0001.md#20261216-eh4fht)（日次 `--prune` の採用）
- 引継ぎ：3項目の採否を確定し、Issue #1 にコメントした。`revision` 固定は、HX90 のモデルキャッシュのリビジョンを確認してから実装する。Issue #1 はその PR のマージ後にクローズする。

### [FACT] 残り3項目の評価

- `prune` 時に取得するフィールドを絞る：`fetch_all_issue_ids`（`src/redmine_rag/redmine.py`）は ID を集めるために、本文・カスタムフィールドを含む `/issues.json` を全ページ取得している。Redmine の REST API には一覧で返すフィールドを絞るパラメータがない（実 Redmine では未確認）ため、アプリ側では通信量を減らせない。HX90 実機での `prune` は約4分（[20261216-hx90ok](devlog-0001.md#20261216-hx90ok)）。
- 5年を超えたチケットの整理：PR #3 で日次タスクを `--mode incremental --prune` にした。`prune` は `fetch_all_issue_ids(updated_since=lookback_cutoff)`（`src/redmine_rag/sync.py`）で更新日5年以内のチケット ID だけを取得して照合するため、5年を超えたチケットは毎日 DB から外れる。1日に外れる件数は少なく、削除率50%の安全ガードにはかからない。
- Hugging Face モデルの `revision` 固定：`RuriEncoder`（`src/redmine_rag/embedding.py`）は `SentenceTransformer(model_name, device=device)` で `revision` を指定していない。オンライン時は起動のたびに Hugging Face 上の最新版を確認するため、モデルが更新されると、問い合わせ側と保存済みの11,017件とでモデルが食い違ったまま、エラーなく検索精度が落ちるおそれがある。
  - インストール済みの sentence-transformers は 6.3.0 で、`SentenceTransformer.__init__` に `revision` 引数があることを確認した。
  - 開発環境（WSL）のキャッシュのリビジョンは `18b60fb8c2b9df296fb4212bb7d23ef94e579cd3`（`~/.cache/huggingface/hub/models--cl-nagoya--ruri-v3-310m/refs/main`）。HX90 の値は未確認。
- カスタムフィールド表示パーサの改善（PR #2 時点の残り4項目のうち1つ）は、JSON 形式での保存により解消済み（[20261216-rev7x9](devlog-0001.md#20261216-rev7x9)）。

### [DECISION] Issue #1 残り3項目の採否

- 承認者と根拠：メンテナー。本セッションでの「提案でOK」という返答による。
- 適用範囲と反映先：
  - `prune` 時のフィールド絞り込み：**不採用**。Redmine の負荷が問題になった場合は `--request-interval` で対処する。
  - 5年を超えたチケットの整理：**対応済み**（PR #3 の日次 `--prune`）。追加の作業はしない。
  - `revision` 固定：**採用**。HX90 で11,017件を埋め込んだときのリビジョンを固定値にする。`HF_HUB_OFFLINE=1` の設定を手順書に記載する。
- Issue #1 へのコメント：https://github.com/otaskannoy/redmine-rag/issues/1#issuecomment-7770969475 。`revision` 固定の PR のマージ後にクローズする。

### [OPEN] `revision` 固定の実装

- 次の作業と担当：
  1. メンテナー（2026-12-17、職場環境）：HX90 で `<HF_HOME>\hub\models--cl-nagoya--ruri-v3-310m\refs\main` の値を確認する（PowerShell の例：`Get-Content $env:HF_HOME\hub\models--cl-nagoya--ruri-v3-310m\refs\main`）。
  2. Claude Code：その値で `revision` を固定し、`HF_HUB_OFFLINE=1` を手順書に記載する PR を作成する。値が開発環境と異なる場合は、HX90 の値を使う。
  3. メンテナー：PR のマージ後に Issue #1 をクローズする。

## 20261217-revpin

- 日時：2026-12-17 10:25 +09:00
- 担当：メンテナー（人：HX90キャッシュのリビジョン確認・タスク動作確認・直接コミット指示）、Gemini 4 Neon / Antigravity CLI（実装・テスト・ドキュメント反映）
- テーマ：`cl-nagoya/ruri-v3-310m` の `revision` 固定および `HF_HUB_OFFLINE=1` 手順書追記
- 課題：[Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1)
- 確認した統合先のコミット：58af561（`origin/main`）
- 前提・参照：[20261216-3z6bc9](devlog-0001.md#20261216-3z6bc9)、[20261216-hx90ok](devlog-0001.md#20261216-hx90ok)
- 引継ぎ：HX90 実機キャッシュのリビジョン（`18b60fb8c2b9df296fb4212bb7d23ef94e579cd3`）が開発環境（WSL）と一致することを確認し、`RuriEncoder` の `revision` 固定と `HF_HUB_OFFLINE=1` の手順書反映を実装・検証し、`main` へ直接コミットした。併せて HX90 では日次タスクスケジューラ（`Redmine RAG Daily Sync`）が `HOST=0.0.0.0` 修正後に `LastTaskResult=0` で正常完了することを確認済み。

### [FACT] HX90 実機確認および revision 固定の実装・検証結果

- HX90 実機確認（メンテナー実施）：
  - `Get-Content D:\redmine-rag\cache\huggingface\hub\models--cl-nagoya--ruri-v3-310m\refs\main`：`18b60fb8c2b9df296fb4212bb7d23ef94e579cd3`（開発環境 WSL と一致）。
  - 日次タスク `Redmine RAG Daily Sync`（`--mode incremental --prune`）：当初 `HOST` を特定 LAN IP にしていたため `127.0.0.1:8000/admin/reload` 拒否で `LastTaskResult=1` となったが、`HOST=0.0.0.0` へ修正後に再実行し `LastTaskResult=0` を確認（2026-12-17 10:12 +09:00）。
- 更新ファイル：
  - [src/redmine_rag/embedding.py](../../src/redmine_rag/embedding.py)：`MODEL_REVISION = "18b60fb8c2b9df296fb4212bb7d23ef94e579cd3"` を追加し、`RuriEncoder.__init__` で `model_name == MODEL_NAME` かつ `revision is None` の場合に既定リビジョンを渡すよう変更（明示 `revision` 指定にも対応）。
  - [tests/test_embedding.py](../../tests/test_embedding.py)：`test_ruri_encoder_pins_default_revision_and_allows_override` を追加。
  - [README.md](../../README.md)、[deploy/winsw/README.md](../../deploy/winsw/README.md)、[docs/design.md](../design.md)：`revision` 固定値と初回ダウンロード後の `HF_HUB_OFFLINE=1` 運用を追記（`deploy/winsw/redmine-rag.xml` 本体は初回自動DL互換のため未変更）。
- 実行済み検証（最終コード編集後に実施）：
  - `uv run --frozen --offline ruff format .`：`1 file reformatted, 30 files left unchanged`
  - `uv run --frozen --offline ruff format --check .`：`31 files already formatted`
  - `uv run --frozen --offline ruff check .`：`All checks passed!`
  - `uv run --frozen --offline mypy src tests scripts`：`Success: no issues found in 22 source files`
  - `uv run --frozen --offline pytest -v`：`92 passed`

### [OPEN] push・Issue #1 クローズおよび後続作業

- 確認済みの範囲：Issue #1 の最後の残項目（`revision` 固定）の実装・テスト・ドキュメント反映および全チェック通過完了。
- 次の作業と担当：
  1. メンテナー：本コミットを `origin/main` へ `push` し、[Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1) をクローズする。
  2. メンテナー：HX90 への最新 `main` 反映、WinSW サービス化（未実施の場合）、PR #4 のブラウザ確認、社内試用の案内と事例収集、および `20261216-hxbat5`・`20261216-psenv3` の担当欄（「AI」のみ）の訂正。

## 20261217-hx90svc

- 日時：2026-12-17 11:16 +09:00
- 担当：メンテナー（人：HX90実機への最新版反映・ブラウザ確認・WinSWサービス登録・動作確認）、Gemini 4 Neon / Antigravity CLI（Issue #1 クローズ・配備支援・開発ログ記録）
- テーマ：HX90 への最新版反映・PR #4 ブラウザ確認・WinSW サービス化および Issue #1 クローズ
- 課題：hx90-winsw-service-deployment
- 確認した統合先のコミット：3729e98（`origin/main`）
- 前提・参照：[20261217-revpin](devlog-0001.md#20261217-revpin)、[20261216-2kticx](devlog-0001.md#20261216-2kticx)、[deploy/winsw/README.md](../../deploy/winsw/README.md)
- 引継ぎ：Issue #1 のクローズ、HX90 実機への `3729e98` 反映、`HF_HUB_OFFLINE=1` ＋ `revision` 固定での起動・PR #4 ブラウザ確認（1〜4 すべて OK）、および WinSW v2.15.0 による検索サーバーの Windows サービス登録・起動（`/health` `status=ok, issues=11020`）まで完了。残作業は WinSW サービス稼働下での日次タスク連携の念押し確認、社内試用案内・事例収集（[docs/feedback-kit.md](../feedback-kit.md)）、および Slack アダプタ実装（[docs/slack-adapter-design.md](../slack-adapter-design.md)）の着手判断。

### [FACT] HX90 本番常駐配備および Issue #1 クローズの結果

- GitHub [Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1) クローズ：`gh issue close 1` により、`3729e98` での `revision` 固定および `HF_HUB_OFFLINE=1` 手順書追記の完了コメントを投稿してクローズ済み。
- HX90 実機への最新版反映・オフライン起動・ブラウザ確認：
  - `3729e98` を上書き反映し `uv sync` を実行（`redmine-rag==0.1.0` 更新）。
  - `$env:HF_HUB_OFFLINE` が `1`、`MODEL_REVISION` が `18b60fb8c2b9df296fb4212bb7d23ef94e579cd3` であることを確認のうえ検索サーバーを起動し、エラーなく推論・検索できることを確認。
  - PR #4 マージ後のブラウザ確認項目（[20261216-2kticx](devlog-0001.md#20261216-2kticx)：文字数カウント表示と 4000 文字超エラー、カテゴリ 200 文字上限案内、JST 更新日時表示）をメンテナーが実機で確認し、すべて OK であることを確認（2026-12-17）。
- WinSW サービス登録・起動（管理者 PowerShell）：
  - WinSW v2.15.0（`WinSW-x64.exe`）を `redmine-rag-service.exe` として配置し、`redmine-rag-service.xml`（`HOST=0.0.0.0`、`HF_HOME=%BASE%\cache\huggingface`、`HF_HUB_OFFLINE=1` 等、API キー非記載）を作成。
  - `.\redmine-rag-service.exe install` および `start` を実行し、`status` が `Started`、`Invoke-RestMethod http://127.0.0.1:8000/health` が `status=ok, issues=11020`（先般の日次タスクにより新規 3 件自動取込済み）であることを確認。

### [CORRECTION] 過去セッションの担当欄訂正

- 対象：[20261216-hxbat5](devlog-0001.md#20261216-hxbat5) および [20261216-psenv3](devlog-0001.md#20261216-psenv3) の「担当」欄
- 訂正内容：「AI（...）」とのみ記載されていた点を、モデル名・ツール名を含む **`Gemini 4 Neon / Antigravity CLI`** に訂正する（同一会話セッションにおける実施履歴に基づく）。

### [OPEN] WinSW × 日次タスク連携確認・社内試用・Slack アダプタ

- 確認済みの範囲：HX90 での検索サーバー常駐サービス化、オフラインモデル起動、PR #4 ブラウザ確認、Issue #1 クローズまで完了。
- 次の作業と担当：
  1. メンテナー：WinSW サービス稼働下での `Redmine RAG Daily Sync` タスク連携を念押し確認する（`Start-ScheduledTask` 後に `LastTaskResult=0` となること）。
  2. メンテナー：社内試用の案内送付およびフィードバック・事例収集を実施する（[docs/feedback-kit.md](../feedback-kit.md)）。
  3. メンテナー／AI：Slack アダプタ実装（[docs/slack-adapter-design.md](../slack-adapter-design.md)）の着手判断を行う。

## 20261217-slkrev

- 日時：2026-12-17 11:38 +09:00
- 担当：メンテナー（人：設計レビュー依頼・反映指示、WinSW連携・サービス起動種別確認）、Gemini 4 Neon / Antigravity CLI（Slackアダプタ設計メモのレビュー・反映）
- テーマ：Slack アダプタ設計メモ（`docs/slack-adapter-design.md`）の技術レビューと設計反映
- 課題：slack-adapter-design-review
- 確認した統合先のコミット：f18378b（`origin/main`）
- 前提・参照：[docs/slack-adapter-design.md](../slack-adapter-design.md)、[20261217-hx90svc](devlog-0001.md#20261217-hx90svc)
- 引継ぎ：[docs/slack-adapter-design.md](../slack-adapter-design.md) へ実装前に解消すべき技術仕様の落とし穴（SQLite 主キーの `NULL` 排除、一意な `action_id`・75文字制限・ephemeral 差し替え `response_url`・`value` 2000文字上限、`trigger_id` 即時処理、`trust_env=False`、UTM Socket Mode 疎通ステップ追加等）を反映済み（未コミット）。未決定事項（`user_id` ハッシュ化、保持期間、社内許可等）はメンテナー判断待ちとして維持。併せて HX90 での WinSW サービス稼働下のタスク連携（`LastTaskResult=0`）と `Running / Automatic` も確認済み。

### [FACT] レビュー指摘の反映内容および HX90 念押し確認結果

- [docs/slack-adapter-design.md](../slack-adapter-design.md) への反映内容：
  - 構成：ローカル `/search` 呼び出しの `httpx` `trust_env=False` 指定、2つ目 WinSW 配置物の `.gitignore` 追加、`slack-bolt` 依存配置の確認点を追記。
  - 問い合わせ受け方・Block Kit：ephemeral 差し替えへの `response_url`（`respond(replace_original=True, ...)`）使用、ボタン `value` の 2,000 文字上限回避（`search_id` + `category` のみ保持し `searches` から `query` 復元）、絞り込み再検索時の新 `search_id` 発行、同一メッセージ内 `action_id` 一意化（`feedback_helpful:<issue_id>` / `filter_category:<index>`）、ボタンラベル 75 文字制限、mrkdwn エスケープ順（`&` → `<` → `>` と `|` 置換）を追記。
  - フィードバック・SQLite：`trigger_id` の 3 秒失効対策（`ack()` 直後に即 `views_open`）、`searches.category` 列追加、`feedback` テーブルの `user_id TEXT NOT NULL`・`issue_id INTEGER NOT NULL DEFAULT 0` 化（`NULL` による重複挿入防止）を反映。
  - 論点・実装計画：既存 `tests/test_api.py::test_search_rate_limiting` との整合注意、ステップ 0 として「UTM 配下 HX90 からの Slack Socket Mode 最小疎通確認」を追加。
- HX90 念押し確認（メンテナー実施）：
  - WinSW サービス稼働中に `Start-ScheduledTask -TaskName "Redmine RAG Daily Sync"` を実行し、`LastTaskResult=0` を確認。
  - `Get-Service -Name "redmine-rag"` にて `Status=Running` / `StartType=Automatic`（再起動後自動起動）を確認。

### [OPEN] Slack アダプタ未決定事項と実装着手判断

- 確認済みの範囲：HX90 本番常駐構成の連携・自動起動確認完了、および Slack アダプタ設計メモの技術レビュー反映完了。
- 次の作業と担当：
  1. メンテナー：[docs/slack-adapter-design.md](../slack-adapter-design.md) の変更を確認・コミットする。
  2. メンテナー：Slack アダプタの未決定事項（チケット内容の Slack 送信社内許可、`user_id` 生/ハッシュ化、検索・フィードバック保持期間、`slack-bolt` 依存方針）を確認・決定し、ステップ 0（UTM 配下 Socket Mode 疎通確認）から着手を判断する。
  3. メンテナー：社内試用の案内送付と事例収集を実施する（[docs/feedback-kit.md](../feedback-kit.md)）。

## 20261217-slksec

- 日時：2026-12-17 12:27 +09:00
- 担当：メンテナー（人：Slackセキュリティ最小化方針・チャンネルIDホワイトリスト採用決定）、Gemini 4 Neon / Antigravity CLI（設計メモ反映・開発ログ記録）
- テーマ：Slack アダプタのセキュリティ最小化方針（Free プラン前提・最小送信・チャンネルIDホワイトリスト）の決定と反映
- 課題：slack-adapter-security-policy
- 確認した統合先のコミット：e47f291（ローカル `main`）
- 前提・参照：[docs/slack-adapter-design.md](../slack-adapter-design.md)、[20261217-slkrev](devlog-0001.md#20261217-slkrev)
- 引継ぎ：Slack Free プラン前提でのセキュリティ最小化方針（最小送信・タイトル個人情報自動マスク・取引先会社名はマスク対象外・カテゴリ絞り込みボタン維持・`SLACK_ALLOWED_CHANNEL_IDS` 専用チャンネル限定・ローカル監査ログ生 `user_id` 記録）を決定し、[docs/slack-adapter-design.md](../slack-adapter-design.md) へ反映済み（未コミット）。

### [DECISION] Slack アダプタのセキュリティ最小化・権限制御仕様

- 承認者と根拠：メンテナー（2026-12-17 対話にて承認・選択）
- 適用範囲と反映先（[docs/slack-adapter-design.md](../slack-adapter-design.md)）：
  - **Slack プラン前提**：Free プラン（監査ログなし・履歴 90 日・インテグレーション上限 10 個、グローバル ML データ利用オプトアウト確認）とする。
  - **返却データ（最小送信）**：Slack へ返す情報は「チケット番号・タイトル（自動マスク済み）・社内 Redmine URL・カテゴリ・類似度・更新日時」のみとし、「現象・原因・対応」および本文は Slack へ送信せず社内 Redmine 側で閲覧する。
  - **タイトルの自動マスキング**：メールアドレス・電話番号・IP アドレス・パスワード/トークン風・敬称付き個人名を `[MASKED]` 等へ置換し、取引先会社名は表示可としてマスク対象外にする。カテゴリ絞り込みボタン方式は維持する。
  - **権限制御（パターン A）**：`SLACK_ALLOWED_CHANNEL_IDS` による専用プライベートチャンネル限定（未設定・空時は fail-closed で全員拒否）を採用。Slack アダプタ側にのみ適用し、既存 Web UI には影響しない。
  - **ローカル監査ログ**：Free プランの監査ログ欠如を補うため、別 SQLite の `searches` テーブルに `user_id`（生 ID）・`allowed`（許可/拒否）を含めて記録する（`user_id` 生/ハッシュ化の未決定事項を解消）。

### [FACT] 設計メモ更新内容

- [docs/slack-adapter-design.md](../slack-adapter-design.md) に上記決定事項、Block Kit サンプル更新（カスタムフィールド行削除）、`searches.allowed` 列追加、および実装ステップ 1〜3 へのホワイトリスト制御・マスキング・監査ログ追記を反映。

### [OPEN] 社内許可・保持期間・Socket Mode 疎通確認

- 確認済みの範囲：Slack アダプタのセキュリティ方針・データ最小化・権限制御・監査ログ仕様を設計メモへ反映完了。
- 次の作業と担当：
  1. メンテナー：本設計メモの更新を確認・コミットする。
  2. メンテナー：Slack 送信の社内許可、Free プランのインテグレーション枠・グローバル ML オプトアウト状況、および監査ログ・検索ログの保持期間を確認・決定する。
  3. メンテナー／AI：着工時（ステップ 0）に HX90 から Slack Socket Mode の最小疎通確認を行う。

## 20261217-slkimp

- 日時：2026-12-17 13:15 +09:00
- 担当：メンテナー（人：Slackアプリ作成・トークン発行・HX90ステップ0疎通確認・optional依存方針決定）、Gemini 4 Neon / Antigravity CLI（Slackアダプタ実装・テスト・配備テンプレート作成）
- テーマ：Slack Socket Mode アダプタの実装（ステップ 1〜4、`--extra slack` 構成）
- 課題：slack-adapter-implementation
- 確認した統合先のコミット：f0774b5（`origin/main`）
- 前提・参照：[docs/slack-adapter-design.md](../slack-adapter-design.md)、[20261217-slksec](devlog-0001.md#20261217-slksec)
- 引継ぎ：HX90 でのステップ 0（UTM 配下からの Socket Mode 最小疎通確認）成功に続き、optional dependency（`uv sync --extra slack`）構成で Slack アダプタ一式（マスキング・監査/フィードバック SQLite・Block Kit・Socket Mode ハンドラ・マニフェスト・WinSW テンプレート・テスト 16 件）を実装し、`pytest` 108 件・`ruff`・`mypy`（30 ファイル）全通過を確認済み（未コミット）。

### [DECISION] Slack 依存の optional dependency 化

- 承認者と根拠：メンテナー（2026-12-17 対話にて「Slack なし構成をきれいに分離したい → optional dependency（`--extra slack`）」を選択）
- 適用範囲と反映先：
  - `slack-bolt` を [pyproject.toml](../../pyproject.toml) の `[project.optional-dependencies] slack` へ配置し、`uv sync --extra slack` で導入する（[README.md](../../README.md)、[deploy/winsw/README.md](../../deploy/winsw/README.md)、[docs/slack-adapter-design.md](../slack-adapter-design.md) に反映）。

### [FACT] ステップ 0 疎通確認およびステップ 1〜4 実装・検証結果

- ステップ 0（HX90 実機・メンテナー実施）：
  - 専用プライベートチャンネル作成、マニフェストによる Slack アプリ作成、`connections:write` 付き App-Level Token・Bot Token 発行後、HX90 から `uv run --with slack-bolt` で Socket Mode 起動（`Bolt app is running!`）し、専用チャンネルで `/redmine テスト` の ephemeral 応答成功を確認（2026-12-17）。
- 実装・更新ファイル：
  - パッケージ・設定：[pyproject.toml](../../pyproject.toml)（`slack` extra・`redmine-rag-slack`・`redmine-rag-slack-stats`）、[uv.lock](../../uv.lock)、[.gitignore](../../.gitignore)、[.env.example](../../.env.example)
  - 既存 API：[src/redmine_rag/api.py](../../src/redmine_rag/api.py)（`POST /search` の IP レート制限から `LOCAL_ALLOWED_HOSTS` を除外）
  - Slack アダプタ：[src/redmine_rag/slack_masking.py](../../src/redmine_rag/slack_masking.py)（メール・電話・IP・認証情報・敬称付き個人名マスク、取引先会社名非マスク、mrkdwn エスケープ、JST 変換）、[src/redmine_rag/slack_store.py](../../src/redmine_rag/slack_store.py)（監査ログ・フィードバック別 SQLite・統計 CLI）、[src/redmine_rag/slack_blocks.py](../../src/redmine_rag/slack_blocks.py)（最小送信 Block Kit・一意 `action_id`・75文字切り詰め・モーダル）、[src/redmine_rag/slack_adapter.py](../../src/redmine_rag/slack_adapter.py)（`SLACK_ALLOWED_CHANNEL_IDS` fail-closed 制御・`trust_env=False`・ユーザー単位レート制限・Bolt ハンドラ）
  - 配備・ドキュメント：[deploy/slack/manifest.yaml](../../deploy/slack/manifest.yaml)、[deploy/winsw/redmine-rag-slack.xml](../../deploy/winsw/redmine-rag-slack.xml)、[deploy/winsw/README.md](../../deploy/winsw/README.md)、[README.md](../../README.md)、[docs/slack-adapter-design.md](../slack-adapter-design.md)
  - テスト：[tests/test_api.py](../../tests/test_api.py)、[tests/test_slack_masking.py](../../tests/test_slack_masking.py)、[tests/test_slack_store.py](../../tests/test_slack_store.py)、[tests/test_slack_blocks.py](../../tests/test_slack_blocks.py)、[tests/test_slack_adapter.py](../../tests/test_slack_adapter.py)
- 実行済み検証（最終コード編集後に実施）：
  - `uv run --frozen --offline --extra slack ruff format --check .`：`39 files already formatted`
  - `uv run --frozen --offline --extra slack ruff check .`：`All checks passed!`
  - `uv run --frozen --offline --extra slack mypy src tests scripts`：`Success: no issues found in 30 source files`
  - `uv run --frozen --offline --extra slack pytest -v`：`108 passed`

### [OPEN] コミット・HX90 実機反映・運用確認

- 確認済みの範囲：ステップ 0 実機 Socket Mode 疎通およびステップ 1〜4 の実装・モックベース単体テスト 108 件・静的解析全通過。
- 次の作業と担当：
  1. メンテナー：変更内容を確認・コミット・`push` する。
  2. メンテナー：HX90 へ最新版を反映し、`uv sync --extra slack` 後にテストチャンネルで `/redmine` 実検索・カテゴリ絞り込み・ボタン/モーダル・`redmine-rag-slack-stats`・WinSW 2つ目サービス常駐を確認する。
  3. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261217-pr8rev

- 日時：2026-12-17 14:25 +09:00
- 担当：メンテナー（人：PR #8 作成確認・レビュー対応指示）、Gemini 4 Neon / Antigravity CLI（PR #8 作成・レビュー指摘精査・修正実装・テスト）
- テーマ：[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8)（Slack Socket Mode アダプタ）レビュー指摘の精査・反映
- 課題：slack-adapter-implementation
- 確認した統合先のコミット：f0774b5（`origin/main`）。作業ブランチ `feat/slack-adapter`（`53938d6`）
- 前提・参照：[20261217-slkimp](devlog-0001.md#20261217-slkimp)、[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8)
- 引継ぎ：PR #8 に対する Muse レビュー（マージ可・軽微指摘4点）および Gemini Code Assist レビュー（インライン指摘6点）を精査し、採用した6点（Windows 向け JST 定義変更、WAL 初期化1回化、ボタン `value` 上限対策、`SLACK_SEARCH_URL` ループバック限定検証、フィードバック系ハンドラのチャンネル許可チェック、`views_open` 例外処理）を反映・テストし、`pytest` 110 件・`ruff`・`mypy` 全通過を確認済み。次は HX90 実機で PR #8 内容を実 `/search` 連動・カテゴリ絞り込み・WinSW 2つ目サービス確認したうえでマージする。

### [FACT] PR #8 レビュー指摘の精査・対応と検証結果

- Muse レビュー対応（[PR #8 コメント](https://github.com/otaskannoy/redmine-rag/pull/8)）：
  - **反映（3件）**：`helpful` / `missing` アクションおよびモーダル送信時の元 `search_id` に対する `is_channel_allowed` チェック追加（[slack_adapter.py](../../src/redmine_rag/slack_adapter.py)）、`SLACK_SEARCH_URL` のループバックホスト限定検証（`127.0.0.1` / `localhost` / `::1`）追加、カテゴリ絞り込みボタン `value` 内のカテゴリ文字列 200 文字制限（`MAX_CATEGORY_VALUE_LENGTH = 200`、[slack_blocks.py](../../src/redmine_rag/slack_blocks.py)）追加。
  - **見送り（1件）**：IPv6 や「パスワードは○○」形式マスクは運用で漏れ事例が出た際に追加する。
- Gemini Code Assist レビュー対応：
  - **反映（3件）**：`ZoneInfo("Asia/Tokyo")` を Windows 上で `tzdata` 不要な `timezone(timedelta(hours=9))` へ変更（[slack_masking.py](../../src/redmine_rag/slack_masking.py)）、`PRAGMA journal_mode=WAL;` を `open_slack_connection` から `init_slack_db` へ移動（[slack_store.py](../../src/redmine_rag/slack_store.py)）、`client.views_open` の `try/except` ログ出力追加（[slack_adapter.py](../../src/redmine_rag/slack_adapter.py)）。
  - **不採用（3件）**：`token_verification_enabled=False` 提案は `SLACK_SIGNING_SECRET`（HTTP署名検証）と Bot Token の `auth.test` 確認の誤認であり、`True` 維持が安全。ひらがな名パターン `[ぁ-ん]` 追加は「担当の田中様」等の助詞・一般語誤爆が多いため見送り。URL 内 `&` 非エスケープは Redmine チケット URL（`/issues/<id>`）に `&` を含まず mrkdwn 推奨に反するため現行維持。
- テスト追加・検証結果（最終コード編集後に実施）：
  - [tests/test_slack_blocks.py](../../tests/test_slack_blocks.py)、[tests/test_slack_adapter.py](../../tests/test_slack_adapter.py) に上記6点の検証を追加。
  - `uv run --frozen --offline --extra slack ruff format --check .`：`39 files already formatted`
  - `uv run --frozen --offline --extra slack ruff check .`：`All checks passed!`
  - `uv run --frozen --offline --extra slack mypy src tests scripts`：`Success: no issues found in 30 source files`
  - `uv run --frozen --offline --extra slack pytest -v`：`110 passed`

### [OPEN] HX90 実機確認と PR #8 のマージ

- 確認済みの範囲：PR #8 のレビュー指摘反映および自動テスト 110 件・静的解析全通過。
- 次の作業と担当：
  1. メンテナー：HX90 へ `feat/slack-adapter` を反映し、`uv sync --extra slack` 後に実 `/search` 連動・カテゴリ絞り込み・ボタン/モーダル・WinSW 2つ目サービス常駐を確認する。
  2. メンテナー：実機確認後に [PR #8](https://github.com/otaskannoy/redmine-rag/pull/8) を `main` へマージする。
  3. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261217-pr8r2x

- 日時：2026-12-17 15:00 +09:00
- 担当：メンテナー（人：再レビュー通知・修正指示）、Gemini 4 Neon / Antigravity CLI（再レビュー指摘反映・テスト・PR更新）
- テーマ：[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8) Gemini 再レビュー指摘2件の反映
- 課題：slack-adapter-implementation
- 確認した統合先のコミット：f0774b5（`origin/main`）。作業ブランチ `feat/slack-adapter`（`f1a63a3`）
- 前提・参照：[20261217-pr8rev](devlog-0001.md#20261217-pr8rev)、[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8)
- 引継ぎ：PR #8 の Gemini Code Assist 2回目レビュー（Critical/High 0件、Medium 2件）の指摘2件を反映し、`pytest` 111件・`ruff`・`mypy` 全通過を確認して `feat/slack-adapter` へプッシュ。

### [FACT] Gemini 再レビュー指摘の反映内容と検証結果

- 修正内容（[src/redmine_rag/slack_adapter.py](../../src/redmine_rag/slack_adapter.py)）：
  - `search_tickets` の例外捕捉を `httpx.TransportError` から `httpx.RequestError` へ拡張し、タイムアウト等の全リクエスト起因例外を `SlackSearchError` に変換。
  - `handle_missing_submission` のチケット番号パースに `len(digits) <= 10` の桁数制限を追加（超過時は `issue_id=0` 扱い）。
- テスト・検証結果（最終コード編集後に実施）：
  - [tests/test_slack_adapter.py](../../tests/test_slack_adapter.py) に `test_search_tickets_wraps_request_error_and_modal_caps_issue_digits` を追加。
  - `uv run --frozen --offline --extra slack ruff format --check .`：`39 files already formatted`
  - `uv run --frozen --offline --extra slack ruff check .`：`All checks passed!`
  - `uv run --frozen --offline --extra slack mypy src tests scripts`：`Success: no issues found in 30 source files`
  - `uv run --frozen --offline --extra slack pytest -v`：`111 passed`

### [OPEN] HX90 実機確認と PR #8 のマージ

- 確認済みの範囲：PR #8 の再レビュー指摘反映および自動テスト 111 件・静的解析全通過。
- 次の作業と担当：
  1. メンテナー：HX90 へ `feat/slack-adapter` を反映し、`uv sync --extra slack` 後に実 `/search` 連動・カテゴリ絞り込み・ボタン/モーダル・WinSW 2つ目サービス常駐を確認する。
  2. メンテナー：実機確認後に [PR #8](https://github.com/otaskannoy/redmine-rag/pull/8) を `main` へマージする。
  3. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261217-pr8r3x

- 日時：2026-12-17 15:23 +09:00
- 担当：メンテナー（人：PR #8 3回目レビュー通知・修正指示）、Gemini 4 Neon / Antigravity CLI（指摘対応・テスト追加・PR更新）
- テーマ：[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8) Gemini 3回目レビュー指摘2件の反映
- 課題：slack-adapter-implementation
- 確認した統合先のコミット：f0774b5（`origin/main`）。作業ブランチ `feat/slack-adapter`（`263b29c`）
- 前提・参照：[20261217-pr8r2x](devlog-0001.md#20261217-pr8r2x)、[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8)
- 引継ぎ：PR #8 の Gemini Code Assist 3回目レビュー（Medium 2件）を精査して2件とも反映・テストし、`pytest` 113件・`ruff`・`mypy` 全通過を確認して `feat/slack-adapter` へプッシュ。次は HX90 実機確認へ進む。

### [FACT] Gemini 3回目レビュー指摘の反映内容と検証結果

- 修正内容（[src/redmine_rag/slack_adapter.py](../../src/redmine_rag/slack_adapter.py)）：
  - `SlackAdapterService` で共有 `httpx.Client`（`trust_env=False`・`timeout=15.0`）を保持・再利用し、`search_tickets(..., client=...)` へ渡してリクエスト毎の TCP 接続生成を回避。`close()` と `main()` の `try/finally` クローズ、`create_bolt_app(..., service=...)` を追加。
  - `_UserRateLimiter` に `cleanup_interval_seconds=60.0` と `_last_cleanup` を追加し、バケット数 1,024 超過時の期限切れ掃除を一定間隔に制限。
- テスト・検証結果（最終コード編集後に実施）：
  - [tests/test_slack_adapter.py](../../tests/test_slack_adapter.py) に `test_slack_adapter_service_reuses_http_client_and_closes` および `test_user_rate_limiter_throttles_cleanup` を追加。
  - `uv run --frozen --offline --extra slack ruff format --check .`：`39 files already formatted`
  - `uv run --frozen --offline --extra slack ruff check .`：`All checks passed!`
  - `uv run --frozen --offline --extra slack mypy src tests scripts`：`Success: no issues found in 30 source files`
  - `uv run --frozen --offline --extra slack pytest -v`：`113 passed`

### [OPEN] HX90 実機確認と PR #8 のマージ

- 確認済みの範囲：PR #8 の3回目レビュー指摘反映および自動テスト 113 件・静的解析全通過。
- 次の作業と担当：
  1. メンテナー：HX90 へ `feat/slack-adapter` を反映し、`uv sync --extra slack` 後に実 `/search` 連動・カテゴリ絞り込み・ボタン/モーダル・WinSW 2つ目サービス常駐を確認する。
  2. メンテナー：実機確認後に [PR #8](https://github.com/otaskannoy/redmine-rag/pull/8) を `main` へマージする。
  3. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261217-pr8r4x

- 日時：2026-12-17 15:35 +09:00
- 担当：メンテナー（人：PR #8 4回目レビュー通知・修正指示）、Gemini 4 Neon / Antigravity CLI（指摘対応・テスト追加・PR更新）
- テーマ：[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8) Gemini 4回目レビュー指摘2件の反映
- 課題：slack-adapter-implementation
- 確認した統合先のコミット：f0774b5（`origin/main`）。作業ブランチ `feat/slack-adapter`（`fbf13e3`）
- 前提・参照：[20261217-pr8r3x](devlog-0001.md#20261217-pr8r3x)、[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8)
- 引継ぎ：PR #8 の Gemini Code Assist 4回目レビュー（Security-High 1件、Medium 1件）を精査して2件とも反映・テストし、`pytest` 114件・`ruff`・`mypy` 全通過を確認して `feat/slack-adapter` へプッシュ。次は HX90 実機確認へ進む。

### [FACT] Gemini 4回目レビュー指摘の反映内容と検証結果

- 修正内容：
  - [src/redmine_rag/slack_masking.py](../../src/redmine_rag/slack_masking.py)：`_SECRET_RE` を拡張し、`"..."` や `'...'` で囲まれた機密値（例: `password="secret"`、`api_key='abc'`）も `[REDACTED]` へ置換するよう修正。
  - [src/redmine_rag/slack_blocks.py](../../src/redmine_rag/slack_blocks.py)：`MAX_TITLE_DISPLAY_LENGTH = 200` を定義し、`build_search_response` でマスク済みタイトルを先に 200 文字へ切り詰めてから Slack リンク `<URL|LABEL>` を構築するよう修正（長大タイトルによるリンク構文破損の防止）。
- テスト・検証結果（最終コード編集後に実施）：
  - [tests/test_slack_masking.py](../../tests/test_slack_masking.py) に引用符付きシークレットのマスク検証を追加。
  - [tests/test_slack_blocks.py](../../tests/test_slack_blocks.py) に `test_build_search_response_truncates_long_title_without_breaking_link` を追加。
  - `uv run --frozen --offline --extra slack ruff format --check .`：`39 files already formatted`
  - `uv run --frozen --offline --extra slack ruff check .`：`All checks passed!`
  - `uv run --frozen --offline --extra slack mypy src tests scripts`：`Success: no issues found in 30 source files`
  - `uv run --frozen --offline --extra slack pytest -v`：`114 passed`

### [OPEN] HX90 実機確認と PR #8 のマージ

- 確認済みの範囲：PR #8 の4回目レビュー指摘反映および自動テスト 114 件・静的解析全通過。
- 次の作業と担当：
  1. メンテナー：HX90 へ `feat/slack-adapter` を反映し、`uv sync --extra slack` 後に実 `/search` 連動・カテゴリ絞り込み・ボタン/モーダル・WinSW 2つ目サービス常駐を確認する。
  2. メンテナー：実機確認後に [PR #8](https://github.com/otaskannoy/redmine-rag/pull/8) を `main` へマージする。
  3. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261217-pr8mrg

- 日時：2026-12-17 15:55 +09:00
- 担当：メンテナー（人：PR #8 マージ承認）、Gemini 4 Neon / Antigravity CLI（マージ記録・PR #8 マージ実施）
- テーマ：[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8)（Slack Socket Mode アダプタ）の `main` マージ
- 課題：slack-adapter-implementation
- 確認した統合先のコミット：f0774b5（`origin/main`）。作業ブランチ `feat/slack-adapter`（`6815c69`）
- 前提・参照：[20261217-pr8r4x](devlog-0001.md#20261217-pr8r4x)、[PR #8](https://github.com/otaskannoy/redmine-rag/pull/8)
- 引継ぎ：PR #8 の 5 回目レビュー内容を確認のうえ、メンテナー承認により `main` へマージする。残作業は HX90 への最新 `main` 展開・実機確認・WinSW 2つ目サービス常駐および社内運用ルール最終確認・社内試用案内。

### [FACT] マージ前最終レビュー評価と検証状況

- Gemini Code Assist 5 回目レビュー（`6815c69` 対象）：`actions` ブロック要素上限 5 個の指摘は現行 Slack Block Kit 仕様（最大 25 個）と絞り込み時（1 カテゴリのみ表示）の前提から実害なし。他 3 件（`_last_cleanup` の初期値、`None` 時の文字列フォールバック）も軽微・防御的内容であり、現状のままマージ可と判断した。
- コード変更は行っていないためテストは再実行していない（直前の `6815c69` にて `pytest` 114 passed・`ruff`・`mypy` 全通過を確認済み）。

### [DECISION] PR #8 をマージする

- 承認者と根拠：メンテナー。本セッションでの「マージしてOK」という指示による。
- 適用範囲と反映先：本コミットを含めて [PR #8](https://github.com/otaskannoy/redmine-rag/pull/8)（`feat/slack-adapter`）を `main` へマージする。

### [OPEN] HX90 実機確認と運用開始準備

- 次の作業と担当：
  1. メンテナー：HX90 へ最新 `main` を反映し、`uv sync --extra slack` 後に実 `/search` 連動・カテゴリ絞り込み・ボタン/モーダル・WinSW 2つ目サービス常駐を確認する。
  2. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261217-slkcmb

- 日時：2026-12-17 16:30 +09:00
- 担当：メンテナー（人：HX90実機検証・カテゴリコンボボックス案A採用指示）、Gemini 4 Neon / Antigravity CLI（`external_select` 実装・テスト・HX90展開）
- テーマ：Slack カテゴリ絞り込みのコンボボックス化（`external_select`＋`GET /categories`）
- 課題：slack-adapter-category-combobox
- 確認した統合先のコミット：f0de153（`origin/main`）
- 前提・参照：[20261217-pr8mrg](devlog-0001.md#20261217-pr8mrg)、[docs/slack-adapter-design.md](../slack-adapter-design.md)
- 引継ぎ：HX90 実機での初回確認（許可検索9・拒否1・役に立った1件、`redmine-rag-slack-stats` 正常）を受け、メンテナーの要望に基づき結果下のカテゴリボタン群を Web UI 同様の入力補完つきコンボボックス（`external_select`、案 A）へ差し替え・検証し `main` へ反映した。次は HX90 でコンボボックス実機確認と WinSW 2 つ目サービス常駐へ進む。

### [DECISION] カテゴリ絞り込みを `external_select` コンボボックス（案 A）へ変更

- 承認者と根拠：メンテナー。HX90 実機確認時に「Web UI のようなコンボボックスを想像していた」との指摘があり、提案した 2 案のうち「案 A（`external_select`＋`GET /categories`）」を選択した。
- 適用範囲と反映先：[docs/slack-adapter-design.md](../slack-adapter-design.md)、[src/redmine_rag/slack_blocks.py](../../src/redmine_rag/slack_blocks.py)、[src/redmine_rag/slack_adapter.py](../../src/redmine_rag/slack_adapter.py)。

### [FACT] 実装・初回実機確認・検証結果

- HX90 初回実機確認（メンテナー実施）：WinSW 既存検索サーバー停止→`uv sync --extra slack`→再起動（`issues=11020`）後、`redmine-rag-slack` をフォアグラウンド起動し `redmine-rag-slack-stats` で `総検索数（許可 / 拒否）: 10 (9 / 1)`、`役に立った件数 / 率: 1 (11.1%)` を確認。
- コンボボックス化実装内容：
  - [src/redmine_rag/slack_blocks.py](../../src/redmine_rag/slack_blocks.py)：カテゴリボタン群を廃止し、結果上部に `external_select`（`action_id="filter_category_select"`, `block_id="category_select:<search_id>"`, 絞り込み時は `initial_option`＋隣に「絞り込み解除」ボタン）を配置。候補構築・前方一致優先ソート・100件上限制限の `build_category_options` を追加。
  - [src/redmine_rag/slack_adapter.py](../../src/redmine_rag/slack_adapter.py)：`fetch_categories` と `SlackAdapterService` の 60 秒 TTL キャッシュ、`handle_category_options`（`@app.options`、許可チャンネル外は空配列）を追加し、`handle_category_action` で `selected_option` を受け取るよう変更。併せて `_last_cleanup` の `time.monotonic()` 初期化と `None` 安全化も反映。
  - [tests/test_slack_blocks.py](../../tests/test_slack_blocks.py)、[tests/test_slack_adapter.py](../../tests/test_slack_adapter.py)：`external_select`・`/categories` キャッシュ・チャンネル拒否・クリア操作・オプション絞り込みを検証。
- 実行済み検証（最終コード編集後に実施）：
  - `uv run --frozen --offline --extra slack ruff format --check .`：`39 files already formatted`
  - `uv run --frozen --offline --extra slack ruff check .`：`All checks passed!`
  - `uv run --frozen --offline --extra slack mypy src tests scripts`：`Success: no issues found in 30 source files`
  - `uv run --frozen --offline --extra slack pytest -v`：`114 passed`

### [OPEN] HX90 でのコンボボックス実機確認と WinSW 2 つ目サービス常駐

- 確認済みの範囲：ローカル単体テスト 114 件・静的解析全通過。
- 次の作業と担当：
  1. メンテナー：HX90 へ最新版を反映し、コンボボックスによるカテゴリ絞り込み・「絞り込み解除」・「欲しいチケットがなかった」モーダル、および WinSW 2 つ目サービス（`redmine-rag-slack-service`）の常駐を確認する。
  2. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261217-slksvc

- 日時：2026-12-17 17:37 +09:00
- 担当：メンテナー（人：HX90コンボボックス実機確認・WinSW 2つ目サービス登録・起動確認）、Gemini 4 Neon / Antigravity CLI（配備支援・開発ログ記録）
- テーマ：HX90 での Slack コンボボックス実機確認および WinSW 2 つ目サービス常駐化
- 課題：slack-adapter-winsw-deployment
- 確認した統合先のコミット：d280f54（`origin/main`）
- 前提・参照：[20261217-slkcmb](devlog-0001.md#20261217-slkcmb)、[deploy/winsw/README.md](../../deploy/winsw/README.md)
- 引継ぎ：HX90 実機にてコンボボックス版 Slack アダプタ（`d280f54`）の動作確認、および WinSW 2 つ目サービス `redmine-rag-slack`（`Running / Automatic`）の登録・起動まで完了。残る確認は常駐サービス下での `/redmine` 最終疎通、社内運用ルール最終確認、および社内試用・事例収集。

### [FACT] HX90 実機確認および WinSW 2 つ目サービス登録結果

- コンボボックス版実機確認（メンテナー実施）：`d280f54` を HX90 へ反映し、Slack 上で `external_select` コンボボックス等の動作を確認（「確認できた」と報告）。
- WinSW 2 つ目サービス登録・起動（HX90・管理者 PowerShell・メンテナー実施）：
  - `.\redmine-rag-slack-service.exe install`：`Service 'Redmine RAG Slack Adapter (redmine-rag-slack)' was installed successfully.`
  - `.\redmine-rag-slack-service.exe start` / `status`：`Started`
  - `Get-Service -Name "redmine-rag-slack"`：`Status=Running`、`StartType=Automatic`（2026-12-17 17:35 +09:00）。
- コード変更は行っていないためテストは再実行していない（直前の `d280f54` にて `pytest` 114 passed・`ruff`・`mypy` 全通過を確認済み）。

### [OPEN] サービス常駐下での疎通確認・社内運用ルール確認・社内試用

- 次の作業と担当：
  1. メンテナー：WinSW サービス常駐状態での `/redmine` 応答（および再起動後の自動復帰）を念押し確認する。
  2. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261218-imgdoc

- 日時：2026-12-18 08:58 +09:00
- 担当：メンテナー（人：全体図作成・README埋め込み・アイコン除外push指示）、Gemini 4 Neon / Antigravity CLI（全体図生成・README/gitignore更新・開発ログ記録）
- テーマ：社内周知用全体構成・データフロー図の作成と README 掲載（Slack 見出し修正記録含む）
- 課題：overview-diagram-and-readme
- 確認した統合先のコミット：cde5d68（`origin/main`）＋先行コミット `d873280`
- 前提・参照：[20261217-slksvc](devlog-0001.md#20261217-slksvc)、[README.md](../../README.md)
- 引継ぎ：社内周知用の全体構成・データフロー図 [docs/images/redmine-rag-overview.png](../images/redmine-rag-overview.png) を作成し、[README.md](../../README.md) 冒頭へ掲載した（Slack アプリアイコン `docs/images/redmine-icon.png` はローカル保持専用として `.gitignore` に追加）。運用開始前の残作業を継続。

### [FACT] 全体構成図・README 掲載および先行修正の状況

- 全体構成・データフロー図の追加：
  - [docs/images/redmine-rag-overview.png](../images/redmine-rag-overview.png) を生成（Nano Banana / PNG 変換・目視確認済み）し、[README.md](../../README.md) 冒頭（`## 概要` の直前）へ埋め込んだ。
  - ローカル保存した `docs/images/redmine-icon.png` は、パブリックリポジトリの共有対象から外すため [.gitignore](../../.gitignore) へ追加し、ローカルのみ保持とした。
- 先行コード修正（`d873280`）：
  - Slack 応答見出し `*類似チケット上位{len(hits)}件*（...` の直後に全角括弧が続いて太字が効かない問題を修正（半角スペース挿入、[src/redmine_rag/slack_blocks.py](../../src/redmine_rag/slack_blocks.py)、[tests/test_slack_blocks.py](../../tests/test_slack_blocks.py)）。最終編集後に `ruff`・`mypy`・`pytest`（`114 passed`）全通過済み。
- 本セッションはドキュメント・画像・`.gitignore` のみのためテストは再実行していない（`git diff --check` のみ実施）。

### [OPEN] サービス常駐下での疎通確認・社内運用ルール確認・社内試用

- 次の作業と担当：
  1. メンテナー：WinSW サービス常駐状態での `/redmine` 応答（太字見出し反映・アイコン表示含む）および再起動後の自動復帰を確認する。
  2. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261218-prrule

- 日時：2026-12-18 09:48 +09:00
- 担当：メンテナー（人：PR更新時 `/gemini review` ルール採用指示）、Gemini 4 Neon / Antigravity CLI（AGENTS.md更新・開発ログ記録）
- テーマ：PR 更新時の `/gemini review` コメント運用を [AGENTS.md](../../AGENTS.md) へ追加
- 課題：pr-gemini-rereview-rule
- 確認した統合先のコミット：e10026a（`origin/main`）
- 前提・参照：[AGENTS.md](../../AGENTS.md)、[20261218-imgdoc](devlog-0001.md#20261218-imgdoc)
- 引継ぎ：オープン中の PR へ修正コミットをプッシュした後、エージェント側が `gh` CLI で `/gemini review` をコメントする運用ルールを [AGENTS.md](../../AGENTS.md) の「4. プルリクエスト運用」に明文化した。

### [DECISION] PR 更新時に `/gemini review` を自動コメントする運用ルールを採用

- 承認者と根拠：メンテナー。Gemini Code Assist for GitHub は新規 PR 作成時のみ自動起動する仕様のため、本セッションでの「こちら側のルールで、PR更新後に、`/gemini review` をコメントする様にできる？」→「進めて」という指示により採用。
- 適用範囲と反映先（[AGENTS.md](../../AGENTS.md)）：
  - オープン中の PR へ修正コミットをプッシュした後は、`gh` CLI で該当 PR へ `/gemini review` とコメントする（PR 新規作成時およびマージ直前の開発ログ記録のみのコミット時は不要）。
  - `gh` CLI が使えない環境では自動投稿せずメンテナーへ投稿を依頼する。

### [FACT] 検証状況

- ドキュメント更新のみのためテストは再実行していない（`git diff --check` で書式確認）。

### [OPEN] 運用開始前の確認事項

- 次の作業と担当：
  1. メンテナー：WinSW サービス常駐状態での `/redmine` 応答（太字見出し反映・アイコン表示含む）および再起動後の自動復帰を確認する。
  2. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261218-genhost

- 日時：2026-12-18 12:52 +09:00
- 担当：メンテナー（人：公開ドキュメントの環境固有表記見直し指示）、Gemini 4 Neon / Antigravity CLI（ドキュメント・スクリプト汎用化・記録）
- テーマ：公開ドキュメント・スクリプトの `HX90` 表記を汎用表現へ統一
- 課題：generic-host-terminology
- 確認した統合先のコミット：ee952cc（`origin/main`）
- 前提・参照：[20261218-prrule](devlog-0001.md#20261218-prrule)
- 引継ぎ：公開ドキュメントおよびテンプレートスクリプト内の `HX90` 表記を「実行マシン（Windows 11）」「参考実測環境」などの汎用表現へ置き換え、`scripts/export_hx90.bat` を `scripts/export_deploy.bat` へリネームして `main` へ反映する。過去の開発ログ（`docs/devlog/`）の履歴記述は事実記録として維持した。

### [FACT] 変更ファイルと確認結果

- 更新した公開ドキュメント・スクリプト：
  - [README.md](../../README.md)
  - [deploy/winsw/README.md](../../deploy/winsw/README.md)
  - [docs/design.md](../design.md)
  - [docs/feedback-kit.md](../feedback-kit.md)
  - [docs/slack-adapter-design.md](../slack-adapter-design.md)
  - [scripts/set_env.example.ps1](../../scripts/set_env.example.ps1)
  - [scripts/export_deploy.bat](../../scripts/export_deploy.bat)（`scripts/export_hx90.bat` から `git mv` で改名し、既定出力先を `..\redmine-rag-deploy` へ変更）
- 確認：`git grep -in "hx90" -- ':!docs/devlog/*'` が 0 件であることを確認。コード変更なしのためテストは再実行していない（`git diff --check` で書式確認）。

### [OPEN] 運用開始前の確認事項

- 次の作業と担当：
  1. メンテナー：WinSW サービス常駐状態での `/redmine` 応答（太字見出し反映・アイコン表示含む）および再起動後の自動復帰を確認する。
  2. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261218-upddoc

- 日時：2026-12-18 13:47 +09:00
- 担当：メンテナー（人：最新版適用手順の追記指示）、Gemini 4 Neon / Antigravity CLI（手順書追記・開発ログ記録）
- テーマ：[deploy/winsw/README.md](../../deploy/winsw/README.md) に実行ホストへの最新版適用（アップデート）手順を追記
- 課題：winsw-update-procedure
- 確認した統合先のコミット：48fa40f（`origin/main`）
- 前提・参照：[20261218-genhost](devlog-0001.md#20261218-genhost)、[deploy/winsw/README.md](../../deploy/winsw/README.md)
- 引継ぎ：[deploy/winsw/README.md](../../deploy/winsw/README.md) にサービス停止→上書き展開→`uv sync --extra slack`→再起動・確認の一連のアップデート手順を追記し、`main` へ反映する。

### [FACT] 追記内容と確認結果

- [deploy/winsw/README.md](../../deploy/winsw/README.md) に「4. 最新版の適用（アップデート手順）」を追加（`export_deploy.bat` による展開、両 WinSW サービスの停止、`--extra slack` 付き同期、再起動・`Get-Service` / `/health` 確認）。
- ドキュメント更新のみのためテストは再実行していない（`git diff --check` で書式確認）。

### [OPEN] 運用開始前の確認事項

- 次の作業と担当：
  1. メンテナー：WinSW サービス常駐状態での `/redmine` 応答（太字見出し反映・アイコン表示含む）および再起動後の自動復帰を確認する。
  2. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認し、社内試用・フィードバック収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。

## 20261219-slkchk

- 日時：2026-12-19 16:44 +09:00
- 担当：メンテナー（人：WinSW常駐下での/redmine最終疎通確認・管理職向け試験運用ヒアリング）、LLM不明 / Antigravity CLI（開発ログ・引継ぎサマリ更新）
- テーマ：WinSW 常駐状態での /redmine 最終疎通確認完了および管理職向け試験運用開始の記録
- 課題：slack-adapter-winsw-deployment
- 確認した統合先のコミット：3ea6e2b（`origin/main`・ローカル `main` とも一致）
- 前提・参照：[20261218-upddoc](devlog-0001.md#20261218-upddoc)、[20261217-slksvc](devlog-0001.md#20261217-slksvc)
- 引継ぎ：WinSW 常駐状態での `/redmine` 最終疎通確認（見出し太字修正・アイコン表示・再起動後の自動復帰）はすべて完了。現在は試験運用中として管理職に操作感をヒアリング中。

### [FACT] 最終疎通確認の完了と現在の運用状況

- WinSW 常駐下での最終疎通確認（メンテナー実施、2026-12-19 報告）：
  - `/redmine` の応答および見出し太字修正（`d873280`）の反映を確認済み。
  - Slack アプリのアイコン表示を確認済み。
  - 実行マシン再起動後の WinSW サービス自動復帰を確認済み。
- 現在のフェーズ：試験運用中（管理職に操作感をヒアリング中）。
- 開発ログ更新のみのためテストは再実行していない。

### [OPEN] 管理職ヒアリング結果の反映・運用開始準備

- 確認済みの範囲：技術的な常駐・疎通・自動復帰確認は完了。
- 次の作業と担当：
  1. メンテナー：管理職からの操作感ヒアリング結果を整理し、改善要否・優先順位を判断する。
  2. メンテナー：社内利用ルール（Slack 送信の社内承認、ログ保持期間、グローバル ML オプトアウト状況）を運用開始前に最終確認する。
  3. メンテナー：社内全体試用の案内とフィードバック・事例収集（[docs/feedback-kit.md](../feedback-kit.md)）を進める。
