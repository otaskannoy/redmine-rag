# 社内Redmine 類似チケット検索システム 設計メモ

## 1. 目的とスコープ

- 目的: 問い合わせ文に近い過去の社内Redmineチケットを埋め込みベクトル検索し、関連性の高い上位5件を返す。
- 対象チケット: 対象サポートプロジェクトの公開チケット（更新日が5年以内、約11,000件）。プライベートチケット（`is_private: true`）は除外。「件名＋カスタムフィールド（現象・原因・対応）＋説明」を対象とし、コメント（journals）は対象外。検索UIではカテゴリ（ユーザー名等）による絞り込みに対応する。
- 公開範囲: 社内LAN限定（外部公開・トンネル接続は当面行わない）。

## 2. 技術スタック・実行環境

- 実装言語: Python（Windowsネイティブ）
- 埋め込みモデル: cl-nagoya/ruri-v3-310m（315M / 768次元 / Apache 2.0 / CPU実行、リビジョン `18b60fb8c2b9df296fb4212bb7d23ef94e579cd3` で固定）
  - 接頭辞：チケット側 `検索文書: ` / 問い合わせ側 `検索クエリ: `
  - 最適化方針: まずは sentence-transformers（PyTorch CPU）で実測し、レイテンシやバッチ時間に問題がある場合のみ ONNX Runtime 化を検討する。
- 実行環境（参考実測構成）: Windows 11 PC（Ryzen 9 5900HX / 32GB RAM）
- 開発環境: FMV Note U（Core Ultra 7 155H / 64GB / Windows / WSL2）
- 常駐化: WinSW (Windows Service Wrapper) を使用してWindowsサービス化。Uvicornは `--workers 1` で起動し、推論処理は同期エンドポイント（def）としてスレッドプール実行する。

## 3. アーキテクチャとデータ設計

### 3.1 データ保存（SQLite 単一管理）

整合性担保のため、.npy との二重管理は行わず、SQLite（WALモード）の1テーブルにチケット情報とベクトル（float32 BLOB：約3KB/行、全体約33MB）をまとめて保存する。

メモリキャッシュとアトミックリロード:

- API起動時にSQLiteから全ベクトルとチケットIDをNumPy配列としてメモリへロードし、検索時は総当たりコサイン類似度計算を行う。
- バッチ更新完了後、同期バッチがローカル限定エンドポイント（POST /admin/reload）を呼び出し、新配列を構築してから参照を一括スワップする。DB ファイルの更新時刻は監視しないため、同期バッチ以外で DB を更新・差し替えた場合は `POST /admin/reload` を呼ぶか、検索サーバーを再起動する。
- ベクトルは埋め込み生成時にL2正規化しておく（`encode(..., normalize_embeddings=True)`）。検索時のコサイン類似度計算が単純な行列積（`vectors @ query_vec`）で完結し、高速化とゼロ除算防止になる。

### 3.2 Redmine 同期・差分更新バッチ

- 初回／全件取得: GET /issues.json に `status_id=*`、`limit=100`、`sort=id:asc`（対象プロジェクト指定時は `project_id` に文字列識別子または数値ID）を指定し、ページネーション中のoffsetズレを防止する。さらに次ページの開始位置を直前ページと5件重ねて（`page_overlap`、既定5）取得し、取得済みIDは読み飛ばす。これにより、ページ取得の間に先行チケットが一覧から消えても5件までは取りこぼさない。6件以上消えた場合は超過分を読み飛ばしうるが、ID順のため更新では一覧から外れず、発生頻度は低いとして許容する（2回目全体レビュー指摘4、見送り）。取得時に `is_private: true` のチケットは埋め込み・DB保存の対象外とし、既にDBに存在した場合は即削除する。また、`updated_on` がDBと一致する既存公開チケットは再エンベディングをスキップする（`--force-reembed` で強制再計算可能）。
- 日次差分更新: `sync_state` テーブルに記録された前回正常完了時の同期開始時刻から数分のマージンを引いた時刻を `updated_on` に指定して取得する。カーソルが未記録の場合（`full` が完走していない場合を含む）は、`full` と同じく `lookback_cutoff` から全件を取得し、`updated_on` がDBと一致する既存チケットの再エンベディングをスキップする。`sync_state` のカーソルは全チャンクがエラーなく完了した時点でのみ更新し、途中失敗時のチケット取りこぼしを防ぐ。既存チケットが `is_private: true` に変更されていた場合は検出時に即座に SQLite から削除し、途中失敗時も削除が発生していれば best-effort で `POST /admin/reload` を試行する。
- 定期整合性チェック: 日次差分更新に続けて（`--mode incremental --prune`）公開チケットID一覧を取得し、DB側と照合して削除済み・非公開化・権限変更されたチケットを除外する。安全ガードとしてリモート0件応答時（`--allow-empty-prune` で解除）に加え、削除率が上限（既定 50%、`--max-prune-ratio`）を超える場合は中断する（`--force-prune` で解除）。推奨構成の API キー（非公開チケットを閲覧できない専用ユーザー）では非公開化されたチケットが差分更新の応答に現れないため、非公開化の反映は整合性チェックに依存する。これを日次で実行し、反映の遅れを最大1日に抑える。安全ガードで中断した場合も差分更新の結果は保存されるが、削除が0件なら reload は行わないため、検索への反映は次回の同期成功時となる。
- 長文チケットと埋め込み順の扱い: ruri-v3-310mは最大8,192トークン対応だが、スタックトレースやログが大量に貼られたチケットはCPU推論が極端に遅くなるため、埋め込み前に先頭N文字（既定 4,000文字）で切り捨てる上限を設け、バッチ時間を安定させる。長文説明でカスタム項目が切り落とされないよう、「件名 → 指定カスタムフィールド（現象・原因・対応） → 説明」の順で結合する。
- `full` の中断時の扱い: `full` は開始時にカーソルを削除し（コミット済み）、最後まで成功したときだけ新しいカーソルを保存する。途中で失敗した場合はカーソルがない状態で残るため、次の `incremental`（日次タスク）は `lookback_cutoff` から全件を取得し、取得済みで変更のないチケットをスキップしながら未取得分を埋め込む。つまり中断した `full` の続きを自動で行い、完走した時点でカーソルを保存して通常の差分同期に戻る（Issue #5）。この回の日次同期は、一覧の全件取得（参考実測環境で約4分）に加えて未取得分の埋め込み時間がかかる。以前の実装では、カーソルが残っていれば以前のカーソル（例: 7日分の疎通同期の完了時刻）、なければ `MAX(updated_on)` を起点にしていたため、未取得分のうち起点より古い `updated_on` のチケットを補えなかった。
  - 自動補完は既定の `lookback_cutoff`（5年）での全件取得を前提とする。カーソルがない状態で短い `--lookback-days` を付けた `incremental` を手動実行すると、その期間だけを取得して成功時にカーソルを保存するため、残りは補われない（7日分の疎通同期の `full` と同じ扱い）。この場合は既定の期間で `full` を再実行する。日次タスクは既定値で実行するため通常は該当しない。
  - カーソルを持たない旧バージョンの DB では、更新後の最初の `incremental` が一度だけ全件の一覧取得になる（変更のないチケットは再埋め込みしない）。完了時にカーソルを保存し、以降は通常の差分同期になる。
  - `--force-reembed` を付けた `full`（埋め込みモデルや対象フィールドの変更時）が中断した場合は、同じく `--force-reembed` を付けて `full` を再実行する。`incremental` は `updated_on` が変わらないチケットを再埋め込みしないため、再計算前のベクトルが混在したまま残る。
- 同期の多重起動防止: 同期バッチは DB ファイルと同じ場所のロックファイル（`<DBファイル名>.sync.lock`）を排他ロックし（Windows は `msvcrt.locking`、それ以外は `fcntl.flock`）、取得できなければ `SyncLockError` で即座に終了する。タスクスケジューラの実行と手動実行が重なっても DB を同時に更新しない。
- Redmine API のリトライ: 通信エラー・HTTP 429・5xx は最大3回まで指数バックオフ（1秒・2秒・4秒）で再試行する。HTTP 429・5xx で `Retry-After`（秒数）があればそれに従うが、上限は60秒とする。
- 定期バッチの実行方式: WindowsタスクスケジューラからPythonバッチを起動し、完了後に POST /admin/reload を叩く構成とする（API常駐はWinSW）。reload 要求は `127.0.0.1` 宛てのため、`HTTP_PROXY` 等のプロキシ環境変数を無視して直接送る（httpx の `trust_env=False`）。

### 3.3 API・UI設計

- フレームワーク: FastAPI（UIは素のHTML/JS 1ページを StaticFiles で同一オリジン配信）。Swagger UI / OpenAPI（`/docs`・`/redoc`・`/openapi.json`）は既定で無効とする（`ENABLE_DOCS=true` で有効化可能）。
- 検索エンドポイント: POST /search
  - 将来のGoogle Chat連携を見据え、レスポンスにはタイトル・URLだけでなく issue_id、score、updated_on、category、custom_fields、本文先頭スニペット を含める。
  - `category` 指定時は部分一致で対象を絞り込んでからコサイン類似度検索する。同率スコアは `issue_id` 昇順で決定的に順位付けする。
  - 推論負荷保護のため、`query` 最大長（4000文字。`MAX_TEXT_LENGTH` とは独立した固定値で、UI の文字数表示も同じ値を使う）、送信元IPごとのインメモリレート制限（既定60秒間に60回、超過時HTTP 429）、および `SearchEngine` 内のエンコード同時実行数制限（セマフォ、既定1並列）を備える。
- カテゴリ一覧エンドポイント: GET /categories
  - DBに保存されているユニークなカテゴリ一覧を返し、UIの入力補完（datalist）に利用する。

## 4. リポジトリ・セキュリティ運用

- 公開形態: パブリックリポジトリ（MITライセンス）。
- 機密情報・環境変数管理: Redmine APIキー、Redmine URL、対象プロジェクトIDなどの社内固有情報はプロセス環境変数（PowerShell、タスクスケジューラ実行ユーザーの環境変数、または WinSW の `<env>`）から供給する。`.env` ファイルの作成・読み込みは禁止し、リポジトリには定義例としての `.env.example` のみを置く（LLMにも機密値は渡さない）。
- キャッシュ・通信の注意点:
  - WinSW（既定 `LocalSystem`）とタスクスケジューラ実行ユーザー間のモデルキャッシュ二重取得・不整合を防ぐため、`HF_HOME` を共通の絶対パス（例: `%BASE%\cache\huggingface`。WinSW の `%BASE%` は WinSW の実行ファイルと設定 XML を置いたディレクトリの絶対パスに展開される）へ固定する運用を推奨する（[deploy/winsw/README.md](../deploy/winsw/README.md) 参照）。初回モデルダウンロード完了後は `HF_HUB_OFFLINE=1` を設定し、以後の起動時はローカルキャッシュのみを使用する。
  - `REDMINE_URL` が平文 `http://` の場合は APIキー平文送信リスクを知らせる警告ログを出力する（可能なら `https://` を使用する）。
- 留保事項: gitleaks や pre-commit フックによる機械的ブロックは初期段階では見送り、必要に応じて後から導入する。

## 5. 着工前の要確認事項（優先度順）

1. プライベートチケットの扱い（決定・二重防御）:
   - 社内LANの誰でも検索できるUIとなるため、プライベートチケット（`is_private: true`）は同期バッチ側でエンベディング・DB保存の対象外とし、後から非公開化されたチケットも削除する（非公開を閲覧できるキーでは差分同期で検出して即削除、閲覧できないキーでは日次の整合性チェックで削除する）。
   - さらに二重防御として、APIキー自体も対象プロジェクトの公開チケットのみ閲覧可能な専用ユーザーで発行する運用を推奨する。
2. 実行マシン（Windows 11）でのCPU推論ベンチマーク:
   - 100件程度のサンプルで、1クエリあたりのレイテンシと11,000件の初期インデックス作成所要時間を実測する。
3. 社内LANの通信・ポート要件:
   - 実行マシンのWindows Defenderファイアウォールでのポート開放可否、およびHTTP（平文）運用の許容確認。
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
- `MAX_TEXT_LENGTH`: 埋め込み対象テキスト（件名＋カスタムフィールド＋説明を連結したもの。問い合わせ文も同様）を埋め込み前に切り詰める文字数（既定 4000）。`POST /search` の `query` の上限（4000文字）は固定値で、この設定では変わらない。4000 より小さくすると、上限内の問い合わせでも埋め込み前に切り詰められる
- `HOST` / `PORT`: APIサーバーの待ち受け（既定 0.0.0.0 / 8000）
- `MAX_CONCURRENT_ENCODES`: `POST /search` クエリ推論の同時実行数上限（既定 1）
- `SEARCH_RATE_LIMIT_REQUESTS` / `SEARCH_RATE_LIMIT_WINDOW_SECONDS`: 送信元IPごとの検索レート制限回数とウィンドウ秒数（既定 60回 / 60秒、`0` で制限無効）
- `ENABLE_DOCS`: Swagger `/docs`・`/redoc`・`/openapi.json` の有効化（既定 `false`）
- `HF_HOME`: Hugging Face のモデルキャッシュの場所（アプリではなく `sentence-transformers` / `huggingface_hub` が参照する。WinSW とタスクスケジューラでキャッシュを共有するため、両方に同じ**絶対パス**を指定することを推奨。相対パスは作業ディレクトリによって指す場所が変わる）
- `HF_HUB_OFFLINE`: `huggingface_hub` のオフラインモード（`1` でローカルキャッシュのみ使用。初回モデルダウンロード完了後の運用時に設定推奨）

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

CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
```

- vector は float32 × 768次元、L2正規化済み（NaN / Inf を含まない有限値のみ許可）
- `custom_fields_text` は埋め込み対象のカスタムフィールドを JSON 配列（`[{"name": "現象", "value": "..."}, ...]`、`ensure_ascii=False`）で保存する。空の項目は含めず、該当がなければ NULL。読み込み時は旧形式（`名前: 値` の行区切り）も解釈する
- `sync_state` には前回正常完了した同期の開始時刻（`last_successful_sync_at`）等を保存する
- DBはWALモードで開く

### 6.4 APIのJSONスキーマ

POST /search

リクエスト（`query` は 1〜4000文字で前後の空白を除いて空でないこと、`top_k` は 1〜50（既定 5）、`category` は最大200文字。違反時は HTTP 422。送信元IPごとのレート制限を超えると HTTP 429）:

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
      "custom_fields": [
        {"name": "現象", "value": "現象の内容（200文字まで）"},
        {"name": "原因", "value": "原因の内容"},
        {"name": "対応", "value": "対応の内容"}
      ],
      "snippet": "カスタムフィールドと説明を連結した先頭200文字"
    }
  ]
}
```

- `score` はコサイン類似度（小数第4位で丸め）。`updated_on` は Redmine の値（UTC）をそのまま返し、UI で JST に変換して表示する。
- `custom_fields` は埋め込み対象のカスタムフィールドのうち値があるものを、`REDMINE_CUSTOM_FIELDS` の順に返す（各値は200文字で切り詰め）。該当がなければ空配列。
- `snippet` は「`名前: 値` 形式のカスタムフィールド」と説明を連結し、空白を詰めて先頭200文字に切り詰めたもの。UI は `custom_fields` が空のときだけ `snippet` を表示する。

GET /categories

- `{"categories": ["カテゴリA", "カテゴリB"]}` を返す

POST /admin/reload

- ローカル限定: 送信元IPが 127.0.0.1 または ::1（IPv6ループバック）の場合のみ許可し、それ以外は403を返す。Windows環境でバッチから http://localhost:8000/admin/reload を叩くと送信元IPが ::1 として渡されることがあるため、両方を許可する
- SQLiteから全ベクトルを再読み込みし、メモリ上の配列をアトミックに差し替える

GET /health

- `{"status": "ok", "issues": 件数}` を返す

### 6.5 実装フェーズ

1. フェーズ1（検証）: 実行マシン用の ruri-v3-310m ベンチマークスクリプト
2. フェーズ2（土台）: SQLiteスキーマ、ダミーデータ投入スクリプト、FastAPI（/search, /admin/reload, /health）＋素のHTML/JS UI
3. フェーズ3（連携）: Redmine REST API 同期・差分更新バッチ、WinSW用の設定XMLテンプレート

「5. 着工前の要確認事項」は実装フェーズと切り離し、エージェントが勝手に仮定を置かないこと。
