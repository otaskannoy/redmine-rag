# 引継ぎサマリ

- 最終更新：2026-12-16
- 自分のログの反映済み位置：[20261216-r7m2k9（GitHub Issue #1 案1の反映・検証）](devlog-0001.md#20261216-r7m2k9)

## 進行中の作業

- [GitHub Issue #1](https://github.com/otaskannoy/redmine-rag/issues/1) の案1（HX90配備前2件＋重要6件＋一部改善4件＝計12項目：`docs/design.md`・WinSW `HF_HOME` 共通化・タスク実行ユーザー環境変数明記、`sync_state` カーソル、即時非公開削除＋partial reload、prune 削除率ガード、`/search` 長さ・レート制限・`/docs` 既定無効、推論セマフォ、`http://` 警告、`full` 未変更スキップ、NaN/Inf 検証、`.gitignore`、決定論的タイブレーク）を実装し、`pytest` 78件・`ruff`・`mypy`（22ファイル）全通過（PR作成対象）。[セッション記録](devlog-0001.md#20261216-r7m2k9)
- 残作業（メンテナー担当）：本PRのレビュー・マージ、必要に応じて Issue #1 の更新・クローズ、および HX90 実機（PowerShell）での `uv sync`・7日分疎通・実機ベンチマーク・WinSW/タスクスケジューラ配備（`docs/design.md` セクション5の残り要確認事項確認を含む）。
