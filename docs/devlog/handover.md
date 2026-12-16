# 引継ぎサマリ

- 最終更新：2026-12-16
- 自分のログの反映済み位置：[20261216-ukkiew（PR #6 レビュー対応）](devlog-0001.md#20261216-ukkiew)

## 進行中の作業

- [GitHub PR #2](https://github.com/otaskannoy/redmine-rag/pull/2)（[Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1) 案1の12項目＋レビュー軽微指摘反映）を `main`（`f2223bb`）へマージし、`fix/issue-1-review-fixes` ブランチを削除済み。Issue #1 へ進捗コメント（https://github.com/otaskannoy/redmine-rag/issues/1#issuecomment-7752714415 ）を投稿し、残る低優先 minor 項目（うちカスタムフィールドパーサ改善は解消済み、残り3項目）のためオープンのままとしている。[セッション記録](devlog-0001.md#20261216-mrg2p1)
- リポジトリ全体レビュー（[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)）の全7項目およびサブプロジェクト確認事項はすべて対応完了（`446d6f9` でコミット済み、`pytest` 87 passed・`ruff`・`mypy` 全通過確認済み）。[セッション記録](devlog-0001.md#20261216-rev7x9)
- 2回目の全体レビュー（[20261216-q8w3nd](devlog-0001.md#20261216-q8w3nd)）の5項目の採否が確定した。指摘2（日次タスクを `--mode incremental --prune` にする）と指摘3（reload 要求でプロキシ環境変数を無視する）は [PR #3](https://github.com/otaskannoy/redmine-rag/pull/3) で `main` へマージ済み（[採否](devlog-0001.md#20261216-eh4fht)・[レビュー対応](devlog-0001.md#20261216-3z4b6e)）。指摘1・4・5は提案どおりに確定し（1は手順の追記で採用・コード修正は後回し、4は見送り、5は CI 以外を採用）、[PR #4](https://github.com/otaskannoy/redmine-rag/pull/4) で実装し `main` へマージした（`pytest` 91 passed、2回のレビューでいずれもマージ可）。指摘1のコード修正（[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5)：中断した `full` の続きを次の `incremental` が自動で補う）は、[PR #6](https://github.com/otaskannoy/redmine-rag/pull/6) で実装した（`pytest` 92 passed）。レビューは「マージ可」で、軽微指摘2件はドキュメントに反映済み。マージはメンテナー待ち。[実装の記録](devlog-0001.md#20261216-9x195b)・[レビュー対応](devlog-0001.md#20261216-ukkiew)ブラウザでの表示確認（文字数表示・エラー表示・JST 表示）は、メンテナーの判断でマージ後の 2026-12-17 に職場環境で行う。[採否と実装の記録](devlog-0001.md#20261216-h7vtsx)・[レビュー対応](devlog-0001.md#20261216-82vnae)・[マージの記録](devlog-0001.md#20261216-2kticx)
- HX90 持ち込み用クリーン展開バッチ [scripts/export_hx90.bat](../../scripts/export_hx90.bat)（`fba4b7a`）および PowerShell 環境変数設定サンプル [scripts/set_env.example.ps1](../../scripts/set_env.example.ps1)（`fee018f`）を追加済み。[セッション記録](devlog-0001.md#20261216-psenv3)
- HX90 実機にて `uv sync`、ベンチマーク（11,000件推定 約4時間、クエリ推論 mean 93.9 ms、行列積 0.87 ms、`MAX_TEXT_LENGTH=4000` 確定）、7日分スモーク（69件・UI確認OK）、非管理者専用ユーザー切替、初回全件同期（11,019件）、`prune`（`deleted=2`、計 11,017件）まで完了。[セッション記録](devlog-0001.md#20261216-hx90ok)
- 社内フィードバック募集キット [docs/feedback-kit.md](../feedback-kit.md)（`711201f`）を追加済み。案内文の送付と事例収集（30〜50件、Recall@5・失敗分類A〜F）は配備後に実施する。[セッション記録](devlog-0001.md#20261216-b94vzb)
- 残作業（メンテナー担当）：11,017件全件 DB での検索確認、WinSW 常駐サービス・ファイアウォール・タスクスケジューラ配備（環境変数スクリプトのリポジトリ外配置確認および `docs/design.md` セクション5の残り要確認事項確認を含む）、日次タスクは `--mode incremental --prune` で登録、PR #4 のマージ後のブラウザ確認（2026-12-17、確認項目は[マージの記録](devlog-0001.md#20261216-2kticx)）と、指摘1のコード修正（[Issue #5](https://github.com/otaskannoy/redmine-rag/issues/5)）の PR #6 のマージ判断、Issue #1 残3項目の採否判断、社内試用の案内と事例収集、および `20261216-hxbat5`・`20261216-psenv3` の担当欄（「AI」のみ）の訂正。
