# 引継ぎサマリ

- 最終更新：2026-12-16
- 自分のログの反映済み位置：[20261216-b94vzb（社内フィードバック募集キットの記録）](devlog-0001.md#20261216-b94vzb)

## 進行中の作業

- [GitHub PR #2](https://github.com/otaskannoy/redmine-rag/pull/2)（[Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1) 案1の12項目＋レビュー軽微指摘反映）を `main`（`f2223bb`）へマージし、`fix/issue-1-review-fixes` ブランチを削除済み。Issue #1 へ進捗コメント（https://github.com/otaskannoy/redmine-rag/issues/1#issuecomment-7752714415 ）を投稿し、残る低優先 minor 項目（うちカスタムフィールドパーサ改善は解消済み、残り3項目）のためオープンのままとしている。[セッション記録](devlog-0001.md#20261216-mrg2p1)
- リポジトリ全体レビュー（[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)）の全7項目およびサブプロジェクト確認事項はすべて対応完了（`446d6f9` でコミット済み、`pytest` 87 passed・`ruff`・`mypy` 全通過確認済み）。[セッション記録](devlog-0001.md#20261216-rev7x9)
- 2回目の全体レビュー（コード変更なし）で新たに5項目を指摘。うち「中断した `full` 後の `incremental` で未取得分が欠落する」「非公開を閲覧できないキーでは非公開化が `prune` まで反映されない」の2件は、定期運用の開始前の対応を推奨。採否はメンテナーの判断待ち。[セッション記録](devlog-0001.md#20261216-q8w3nd)
- HX90 持ち込み用クリーン展開バッチ [scripts/export_hx90.bat](../../scripts/export_hx90.bat)（`fba4b7a`）および PowerShell 環境変数設定サンプル [scripts/set_env.example.ps1](../../scripts/set_env.example.ps1)（`fee018f`）を追加済み。[セッション記録](devlog-0001.md#20261216-psenv3)
- HX90 実機にて `uv sync`、ベンチマーク（11,000件推定 約4時間、クエリ推論 mean 93.9 ms、行列積 0.87 ms、`MAX_TEXT_LENGTH=4000` 確定）、7日分スモーク（69件・UI確認OK）、非管理者専用ユーザー切替、初回全件同期（11,019件）、`prune`（`deleted=2`、計 11,017件）まで完了。[セッション記録](devlog-0001.md#20261216-hx90ok)
- 社内フィードバック募集キット [docs/feedback-kit.md](../feedback-kit.md)（`711201f`）を追加済み。案内文の送付と事例収集（30〜50件、Recall@5・失敗分類A〜F）は配備後に実施する。[セッション記録](devlog-0001.md#20261216-b94vzb)
- 残作業（メンテナー担当）：11,017件全件 DB での検索確認、WinSW 常駐サービス・ファイアウォール・タスクスケジューラ配備（環境変数スクリプトのリポジトリ外配置確認および `docs/design.md` セクション5の残り要確認事項確認を含む）、2回目全体レビュー指摘1〜5の採否判断、Issue #1 残3項目の採否判断、社内試用の案内と事例収集、および `20261216-hxbat5`・`20261216-psenv3` の担当欄（「AI」のみ）の訂正。
