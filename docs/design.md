# 社内Redmine 類似チケット検索システム 設計メモ

## 1. 目的とスコープ

- 目的: 問い合わせ文に近い過去の社内Redmineチケットを埋め込みベクトル検索し、関連性の高い上位5件を返す。
- 対象チケット: 対象サポートプロジェクトの公開チケット（更新日が5年以内、約11,000件）。プライベートチケット（`is_private: true`）は除外。「件名＋カスタムフィールド（現象・原因・対応）＋説明」を対象とし、コメント（journals）は対象外。検索UIではカテゴリ（ユーザー名等）による絞り込みに対応する。
- 公開範囲: 社内LAN限定（外部公開・トンネル接続は当面行わない）。

## 2. 技術スタック・実行環境

- 実装言語: Python（Windowsネイティブ）
- 埋め込みモデル: cl-nagoya/ruri-v3-310m（315M / 768次元 / Apache 2.0 / CPU実行）
  - 接頭辞：チケット側 `検索文書: ` / 問い合わせ側 `検索クエリ: `
  - 最適化方針: まずは sentence-transformers（PyTorch CPU）で実測し、レイテンシやバッチ時間に問題がある場合のみ ONNX Runtime 化を検討する。
- 実行環境: Minisforum HX90（Ryzen 9 5900HX / 32GB / Windows 11）
- 開発環境: FMV Note U（Core Ultra 7 155H / 64GB / Windows / WSL2）
- 常駐化: WinSW (Windows Service Wrapper) を使用してWindowsサービス化。Uvicornは `--workers 1` で起動し、推論処理は同期エンドポイント（def）としてスレッドプール実行する。

## 3. アーキテクチャとデータ設計

### 3.1 データ保存（SQLite 単一管理）

整合性担保のため、.npy との二重管理は行わず、SQLite（WALモード）の1テーブルにチケット情報とベクトル（float32 BLOB：約3KB/行、全体約33MB）をまとめて保存する。

メモリキャッシュとアトミックリロード:

- API起動時にSQLiteから全ベクトルとチケットIDをNumPy配列としてメモリへロードし、検索時は総当たりコサイン類似度計算を行う。
- バッチ更新完了後、ローカル限定エンドポイント（POST /admin/reload）またはDB更新時刻の検知により、新配列を構築してから参照を一括スワップする。
- ベクトルは埋め込み生成時にL2正規化しておく（`encode(..., normalize_embeddings=True)`）。検索時のコサイン類似度計算が単純な行列積（`vectors @ query_vec`）で完結し、高速化とゼロ除算防止になる。

### 3.2 Redmine 同期・差分更新バッチ

- 初回／全件取得: GET /issues.json に `status_id=*`、`limit=100`、`sort=id:asc`（対象プロジェクト指定時は `project_id` に文字列識別子または数値ID）を指定し、ページネーション中のoffsetズレを防止する。取得時に `is_private: true` のチケットは埋め込み・DB保存の対象外とする。
- 日次差分更新: 前回最終更新日時から数分のマージンを引いた時刻を `updated_on` に指定して取得し、公開チケットをSQLiteへ UPSERT する（`category`・指定カスタムフィールド文字列も保持）。既存チケットが `is_private: true` に変更されていた場合は SQLite から即削除する。
- 定期整合性チェック: 定期的に公開チケットID一覧を取得し、DB側と照合して削除済み・非公開化・権限変更されたチケットを除外する。
- 長文チケットと埋め込み順の扱い: ruri-v3-310mは最大8,192トークン対応だが、スタックトレースやログが大量に貼られたチケットはCPU推論が極端に遅くなるため、埋め込み前に先頭N文字（既定 4,000文字）で切り捨てる上限を設け、バッチ時間を安定させる。長文説明でカスタム項目が切り落とされないよう、「件名 → 指定カスタムフィールド（現象・原因・対応） → 説明」の順で結合する。
- 定期バッチの実行方式: WindowsタスクスケジューラからPythonバッチを起動し、完了後に POST /admin/reload を叩く構成とする（API常駐はWinSW）。

### 3.3 API・UI設計

- フレームワーク: FastAPI（UIは素のHTML/JS 1ページを StaticFiles で同一オリジン配信）。
- 検索エンドポイント: POST /search
  - 将来のGoogle Chat連携を見据え、レスポンスにはタイトル・URLだけでなく issue_id、score、updated_on、category、本文先頭スニペット を含める。
  - `category` 指定時は部分一致で対象を絞り込んでからコサイン類似度検索する。
- カテゴリ一覧エンドポイント: GET /categories
  - DBに保存されているユニークなカテゴリ一覧を返し、UIの入力補完（datalist）に利用する。

## 4. リポジトリ・セキュリティ運用

- 公開形態: パブリックリポジトリ（MITライセンス）。
- 機密情報管理: Redmine APIキー、Redmine URL、対象・除外プロジェクトIDなどの社内固有情報はすべて .env に外出しし、リポジトリには .env.example のみを置く（LLMにも .env は渡さない）。
- 留保事項: gitleaks や pre-commit フックによる機械的ブロックは初期段階では見送り、必要に応じて後から導入する。

## 5. 着工前の要確認事項（優先度順）

1. プライベートチケットの扱い（決定・二重防御）:
   - 社内LANの誰でも検索できるUIとなるため、プライベートチケット（`is_private: true`）は同期バッチ側でエンベディング・DB保存の対象外とし、後から非公開化されたチケットも差分同期および整合性チェックで削除する。
   - さらに二重防御として、APIキー自体も対象プロジェクトの公開チケットのみ閲覧可能な専用ユーザーで発行する運用を推奨する。
2. HX90実機でのCPU推論ベンチマーク:
   - 100件程度のサンプルで、1クエリあたりのレイテンシと11,000件の初期インデックス作成所要時間を実測する。
3. 社内LANの通信・ポート要件:
   - HX90のWindows Defenderファイアウォールでのポート開放可否、およびHTTP（平文）運用の許容確認。
4. Redmineサーバーの負荷耐性:
   - 110回以上の連続APIリクエストに対するレート制限の有無。

## 6. 実装仕様（固定事項）

エージェントに実装を任せる際の推測を防ぐため、以下を固定する。

### 6.1 環境・パッケージ管理

- パッケージ管理: uv
- Pythonバージョン: 3.12
- テスト: pytest + httpx
- 品質チェック: ruff（Linter / Formatter）、mypy（型チェック）
- HTTPクライアント: httpx（FastAPI TestClient・Redmine API同期バッチ兼用）

### 6.2 環境変数（.env.example）

- `REDMINE_URL`: RedmineのベースURL
- `REDMINE_API_KEY`: Redmine REST APIキー
- `REDMINE_PROJECT_ID`: 取得対象プロジェクトの識別子またはID（任意。未指定時はAPIキーで見える全プロジェクト）
- `REDMINE_CUSTOM_FIELDS`: 埋め込みに含めるカスタムフィールド名のカンマ区切り（既定 `現象,原因,対応`）
- `DB_PATH`: SQLiteファイルのパス
- `MAX_TEXT_LENGTH`: 埋め込み対象テキストの最大文字数（既定 4000）
- `HOST` / `PORT`: APIサーバーの待ち受け（既定 0.0.0.0 / 8000）

.env ファイルは作成・読み込み禁止。設定項目は .env.example のみに定義すること。

### 6.3 SQLiteテーブル構造

```sql
CREATE TABLE IF NOT EXISTS issues (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    description TEXT,
    url TEXT NOT NULL,
    updated_on TEXT NOT NULL,
    category TEXT,
    custom_fields_text TEXT,
    vector BLOB NOT NULL
);
```

- vector は float32 × 768次元、L2正規化済み
- DBはWALモードで開く

### 6.4 APIのJSONスキーマ

POST /search

リクエスト:

```json
{"query": "問い合わせ文", "top_k": 5, "category": "絞り込みカテゴリ（部分一致・任意）"}
```

レスポンス:

```json
{
  "results": [
    {
      "issue_id": 12345,
      "title": "チケット件名",
      "url": "https://example.com/issues/12345",
      "score": 0.823,
      "updated_on": "2026-12-01T00:00:00Z",
      "category": "カテゴリ名",
      "snippet": "本文先頭のスニペット"
    }
  ]
}
```

GET /categories

- `{"categories": ["カテゴリA", "カテゴリB"]}` を返す

POST /admin/reload

- ローカル限定: 送信元IPが 127.0.0.1 または ::1（IPv6ループバック）の場合のみ許可し、それ以外は403を返す。Windows環境でバッチから http://localhost:8000/admin/reload を叩くと送信元IPが ::1 として渡されることがあるため、両方を許可する
- SQLiteから全ベクトルを再読み込みし、メモリ上の配列をアトミックに差し替える

GET /health

- `{"status": "ok", "issues": 件数}` を返す

### 6.5 実装フェーズ

1. フェーズ1（検証）: HX90用の ruri-v3-310m ベンチマークスクリプト
2. フェーズ2（土台）: SQLiteスキーマ、ダミーデータ投入スクリプト、FastAPI（/search, /admin/reload, /health）＋素のHTML/JS UI
3. フェーズ3（連携）: Redmine REST API 同期・差分更新バッチ、WinSW用の設定XMLテンプレート

「5. 着工前の要確認事項」は実装フェーズと切り離し、エージェントが勝手に仮定を置かないこと。
