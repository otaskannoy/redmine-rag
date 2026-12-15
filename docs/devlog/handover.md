# 引継ぎサマリ

- 最終更新：2026-12-15
- 自分のログの反映済み位置：[20261215-hx90p4（進捗表示・WinSW直接起動・PowerShell手順・プライベートチケット除外）](devlog-0001.md#20261215-hx90p4)

## 進行中の作業

- `phase-3-sync-winsw` 同期バッチの進捗表示、WinSW XML の `redmine-rag-server.exe` 直接起動化、[README.md](../../README.md) への PowerShell 手順追記、およびプライベートチケット（`is_private: true`）のエンベディング・DB保存除外と非公開化時削除を実装し、`pytest` 66件・`ruff`・`mypy`（22ファイル）全通過（未コミット）。[セッション記録](devlog-0001.md#20261215-hx90p4)
- 残作業（メンテナー担当）：本変更のコミット・`push`、HX90 実機（PowerShell）での `uv sync`・7日分疎通・実機ベンチマーク・WinSW 配備（`docs/design.md` セクション5の残り要確認事項確認を含む）。
