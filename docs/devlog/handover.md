# 引継ぎサマリ

- 最終更新：2026-12-16
- 自分のログの反映済み位置：[20261216-cf2j8k（カスタムフィールドJSON構造化保存およびis_private欠落時警告の実装）](devlog-0001.md#20261216-cf2j8k)

## 進行中の作業

- [GitHub PR #2](https://github.com/otaskannoy/redmine-rag/pull/2)（[Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1) 案1の12項目＋レビュー軽微指摘反映）を `main`（`f2223bb`）へマージし、`fix/issue-1-review-fixes` ブランチを削除済み。Issue #1 へ進捗コメント（https://github.com/otaskannoy/redmine-rag/issues/1#issuecomment-7752714415 ）を投稿し、残る低優先 minor 4項目のためオープンのままとしている。[セッション記録](devlog-0001.md#20261216-mrg2p1)
- HX90 初回エンベディング開始前に対応すべきコード修正（カスタムフィールド JSON 構造化保存、`is_private` 欠落時警告ログ）を実装・単体テスト検証済み（未コミット）。[セッション記録](devlog-0001.md#20261216-cf2j8k)
- リポジトリ全体レビュー（[20261216-b0oa3q](devlog-0001.md#20261216-b0oa3q)）の残提案（#3 ページング読み飛ばし対策、#4 `ruff format`、#5 多重起動ロック、#7 細かい点）が記録済み。採否・優先順位はメンテナー判断待ち（サブプロジェクト除外対応は対象にサブプロジェクトが存在しないため不要確定）。
- 残作業（メンテナー担当）：HX90 実機（PowerShell）での `uv sync`・実機ベンチマーク（`MAX_TEXT_LENGTH` 決定）・7日分スモーク同期（`is_private` 欠落警告確認）・初回全件同期・WinSW/タスクスケジューラ配備（`docs/design.md` セクション5の残り要確認事項確認を含む）、および上記レビュー残項目の対応判断。
