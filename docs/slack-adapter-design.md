# redmine-rag Slackアダプタ設計メモ（2026-12-16）

前提: HX90社内LAN運用中（DB 11,017件、クエリ約94ms）、外部公開なし、UTMあり。
方針: Slack Socket Mode（HX90から外向きWebSocket接続）。ポート開放・トンネル・公開URL不要。
検索コアは既存FastAPIを再利用し、アダプタは薄い別プロセスにする。Web UIは残す。

## 構成

```
Slack ──Socket Mode(WebSocket, 外向き)──> slack_adapter (Bolt for Python, HX90常駐)
                                              │ POST http://127.0.0.1:<PORT>/search
                                              v
                                         既存FastAPI検索サーバー
                                              │
                                              v
                                         feedback用SQLite（別ファイル推奨）
```

- アダプタはWinSWで2つ目のサービスとして常駐（検索サーバーとは別サービス。片方が落ちてももう片方は生きる）。2つ目のサービス用の配置物（例: `redmine-rag-slack-service.exe` / `redmine-rag-slack-service.xml`）も `.gitignore` に追加し、XMLテンプレートには実トークンを書かない
- ローカルの `POST http://127.0.0.1:<PORT>/search` 呼び出しには `httpx` の `trust_env=False` を指定し、プロキシ環境変数（`HTTP_PROXY` 等）の影響を受けないようにする
- `slack-bolt` 等の追加依存は `pyproject.toml` の optional dependency（例: `[project.optional-dependencies] slack = [...]`）にするかメイン依存にするかを着工時に確定する
- トークンは環境変数のみ: `SLACK_BOT_TOKEN`（xoxb-）、`SLACK_APP_TOKEN`（xapp-、connections:write）
- リポジトリにはトークン・社内URL・実チケット文を入れない（既存ルール通り）

## Slackアプリ定義（マニフェスト）

api.slack.com/apps でマニフェストから作成し、このYAMLをリポジトリに残す（例: `deploy/slack/manifest.yaml`）。

```yaml
display_information:
  name: redmine-rag
  description: Redmine類似チケット検索
features:
  bot_user:
    display_name: redmine-rag
    always_online: false
  slash_commands:
    - command: /redmine
      description: 類似チケットを検索
      usage_hint: "[問い合わせ内容]"
      should_escape: false
oauth_config:
  scopes:
    bot:
      - commands
settings:
  interactivity:
    is_enabled: true
  org_deploy_enabled: false
  socket_mode_enabled: true
  token_rotation_enabled: false
```

注意:
- Socket ModeではスラッシュコマンドのRequest URLは不要
- `interactivity.is_enabled: true` を忘れるとボタンが表示されてもクリックが届かない（定番の落とし穴）
- App-Level Tokenはマニフェストでは作れない。アプリ作成後、Basic Informationで `connections:write` スコープ付きで発行する
- スコープは最小（commandsのみ）から始める。メンション対応を足す時に `app_mentions:read`、DM対応で `im:history` 等を追加し再インストール
- ワークスペース管理者がアプリインストールを承認制にしている場合は、その承認が唯一の手続き上の関門

## 問い合わせの受け方（v1）

- `/redmine <問い合わせ文>` のみ。引数でのカテゴリ指定・件数切替は入れない（引数解析が問い合わせ文と衝突し、利用者が記法を覚える必要も出るため）
- カテゴリ絞り込みは結果の下のボタンで行う。絞り込みなしの結果に出てきたカテゴリをボタン化し、押されたらそのカテゴリで再検索して結果を差し替える。候補に無いカテゴリでは絞れないが、利用者はカテゴリ名も記法も覚えなくて済む（2026-12-17 メンテナー決定）
  - ephemeral メッセージは `chat.update` では更新できないため、差し替えには **`response_url`（Bolt の `respond(replace_original=True, ...)`）** を使用する
  - ボタン `value` には Slack 仕様上 2,000 文字の上限がある（クエリは最大 4,000 文字）ため、`value` にはクエリ本文を入れず **`search_id` と `category` のみ**を保持し、押下時に `searches` テーブルから `query` を引き直して再検索する
  - 絞り込み後の再検索でも**新しい `search_id`（`category` 付き）**を発行し、「絞り込み解除」ボタンも配置できるようにする（元の `search_id` と紐付けが混ざって Recall@5 集計がズレるのを防ぐため）
- 結果は実行者のみに見える ephemeral で返す（チケット内容を含むため）
- ハンドラは最初に `ack()` してから検索し、`respond(response_type="ephemeral", ...)` で返す（Slackの3秒制限。検索自体は約0.1秒なので通常は余裕があるが、順序は固定する）
- 空クエリ・4,000文字超は検索せず使い方を ephemeral で返す（API側の422をそのまま見せない）

## 結果の見せ方（Block Kit）

候補ごとに1セクション＋ボタン行。上位5件。

```
類似チケット上位5件（問い合わせ: プリンタがオフラインになって印刷できない）

1. <#12345へのリンク|#12345 プリンタがオフライン表示になる>  類似度0.87 / 更新2026-11-02
   現象: ... / 原因: ... / 対応: ...（各フィールド短く切り詰め）
   [役に立った]
...
[欲しいチケットがなかった]
```

制約:
- Web UIの色分けは使えない。見出し＋区切り線で代替
- Block Kitは1メッセージ50ブロックまで、セクション本文は3,000文字まで。カスタムフィールドは各200文字程度に切り詰める（API応答の切り詰めと揃える）
- 同一メッセージ内で `action_id` が重複すると Slack API が `invalid_blocks` で拒否するため、`feedback_helpful:<issue_id>` や `filter_category:<index>` のようにボタンごとに一意の `action_id` を付与し、Bolt 側は正規表現ハンドラで受ける
- ボタンラベルは最大 75 文字制限があるため、長いカテゴリ名は切り詰めて表示する
- `text`（プレーンテキストのフォールバック）も必ず付ける（通知・読み上げ用）
- mrkdwnのエスケープ: `&` → `<` → `>` の順でエスケープし、チケットタイトル中の `|` も置換しないとリンク記法が壊れる

## フィードバック収集

- 候補ごとの「役に立った」ボタン（action_id: `feedback_helpful:<issue_id>`、valueに検索ID＋チケットID＋順位）
- 結果全体の「欲しいチケットがなかった」ボタン（action_id: `feedback_missing`）→ モーダルを開き「本当はどのチケットが欲しかったか（番号・任意）」「自由記述（任意）」を入力
  - `views.open` に使う `trigger_id` は 3 秒で失効するため、DB アクセス等を挟まず `ack()` 直後に即座に `views_open` を呼ぶ
- ボタンも3秒以内に `ack()`。記録後に ephemeral で「記録しました」を返す。二重クリックは `PRIMARY KEY (search_id, user_id, kind, issue_id)` で一意化して無視する

### 記録テーブル（feedback用SQLite、検索DBとは別ファイル）

```sql
CREATE TABLE searches (
  search_id    TEXT PRIMARY KEY,              -- UUID
  created_at   TEXT NOT NULL,                 -- ISO8601 JST
  query        TEXT NOT NULL,
  category     TEXT,                          -- 絞り込み検索時のみ指定（未指定はNULL）
  user_id      TEXT,                          -- Slack user ID（ハッシュ化するかは要決定）
  channel_id   TEXT,
  results_json TEXT NOT NULL                  -- [{issue_id, rank, score}, ...]
);
CREATE TABLE feedback (
  search_id    TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  user_id      TEXT NOT NULL,                 -- ユーザー未取得時は空文字等、NULLにしない
  kind         TEXT NOT NULL,                 -- helpful / missing
  issue_id     INTEGER NOT NULL DEFAULT 0,    -- helpfulの対象ID、missing未指定時は0（Redmine IDは正の整数）
  rank         INTEGER,                       -- helpfulの順位
  comment      TEXT,
  PRIMARY KEY (search_id, user_id, kind, issue_id)
);
```

- `feedback` テーブルの `user_id`・`issue_id` を `NOT NULL`（未指定時は `issue_id = 0`）にする理由: SQLite の複合主キーは `NULL` 同士を別物とみなすため、`NULL` を許すと `missing`（チケット番号未入力）の二重送信防止が効かなくなるため

- 検索DBと分ける理由: 日次同期・prune・reloadの対象にフィードバックを巻き込まないため
- 集計: 役に立った率、申告チケットの順位分布（Recall@5）、missing事例の分類（feedback-kitの6分類）
- 問い合わせ文＋正解チケットの組は評価セットとして再利用（改善前後で同一クエリを再実行して比較）

## 先に潰しておく論点

1. **レート制限の集約**: 検索APIのIP制限（60回/60秒）は、Slack経由だと全ユーザーが127.0.0.1に集約される。利用者が増えると正規利用で429になる。対策は、ループバックを制限対象外にするか、アダプタ用に上限を引き上げるか、検索を内部関数呼び出しにするか。v1では「ループバック除外＋アダプタ側でユーザー単位の簡易制限」が素直（既存 `tests/test_api.py::test_search_rate_limiting` との整合に注意）
2. **チケット内容をSlackへ送る社内許可**: 技術面より先に確認。非公開チケットは除外済みだが、タイトル・カスタムフィールドがSlack側に残る点は説明しておく
3. **user_idの記録**: 偏り確認には便利だが、評価が個人に紐付く。ハッシュ化して保存する選択肢あり（要決定）
4. **検索ログ自体の扱い**: 問い合わせ文にも社内情報が含まれうる。保持期間を決めておく

## 実装の切り方（委譲用）

0. UTM 配下の HX90 から Slack Socket Mode（外向き WebSocket）が通るかの最小疎通確認
1. マニフェスト＋アダプタ雛形（/redmine → /search → ephemeral表示、モックでテスト）
2. Block Kit整形（一意 `action_id`・75文字切り詰め・エスケープの単体テスト）
3. フィードバック記録（ボタン＋モーダル＋SQLite、カテゴリ絞り込み再検索、feedback集計の簡易CLI）
4. WinSWサービス定義（2つ目）＋ `.gitignore` 更新＋運用手順（トークン発行、再インストール時の注意）

各段階で実Slack接続は不要（Boltのハンドラを直接呼ぶテストで足りる）。実機確認はHX90＋テストチャンネルで最後に1回。

## 未決定

- user_idをそのまま記録するかハッシュ化するか
- 検索ログ・フィードバックの保持期間
- メンション／DM／メッセージショートカット対応をv2に入れるか
- Google Chat（Pub/Sub経由）はSlackで利用実績を作ってから
