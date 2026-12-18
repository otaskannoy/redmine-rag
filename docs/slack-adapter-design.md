# redmine-rag Slackアダプタ設計メモ（2026-12-16）

前提: 社内LAN専用PC（Windows 11）で運用中（DB 11,017件、クエリ約94ms）、外部公開なし、UTMあり。
Slack プラン: Free プラン（監査ログ・SSO なし、インテグレーション上限 10 個、履歴保持 90 日、グローバル機械学習モデルへのデータ利用オプトアウト状況を確認・対応する前提）。
方針: Slack Socket Mode（社内PCから外向きWebSocket接続）。ポート開放・トンネル・公開URL不要。セキュリティ最小化方針（最小送信＋タイトル自動マスク＋専用チャンネル限定＋ローカル監査ログ）を採用する。
検索コアは既存FastAPIを再利用し、アダプタは薄い別プロセスにする。Web UIは残す。

## 構成

```
Slack ──Socket Mode(WebSocket, 外向き)──> slack_adapter (Bolt for Python, ローカル常駐)
                                              │ POST http://127.0.0.1:<PORT>/search
                                              v
                                         既存FastAPI検索サーバー
                                              │
                                              v
                                         監査ログ・feedback用SQLite（別ファイル推奨）
```

- アダプタはWinSWで2つ目のサービスとして常駐（検索サーバーとは別サービス。片方が落ちてももう片方は生きる）。2つ目のサービス用の配置物（例: `redmine-rag-slack-service.exe` / `redmine-rag-slack-service.xml`）も `.gitignore` に追加し、XMLテンプレートには実トークンを書かない
- ローカルの `POST http://127.0.0.1:<PORT>/search` 呼び出しには `httpx` の `trust_env=False` を指定し、プロキシ環境変数（`HTTP_PROXY` 等）の影響を受けないようにする
- `slack-bolt` 等の追加依存は `pyproject.toml` の optional dependency（`[project.optional-dependencies] slack = ["slack-bolt>=1.21.0"]`、`uv sync --extra slack`）として分離する（2026-12-17 メンテナー決定）
- トークン・権限制御は環境変数のみ（リポジトリへコミットしない）:
  - `SLACK_BOT_TOKEN`（`xoxb-`）
  - `SLACK_APP_TOKEN`（`xapp-`、`connections:write`）
  - `SLACK_ALLOWED_CHANNEL_IDS`（許可する専用プライベートチャンネル ID のカンマ区切り。未設定・空時は fail-closed で全員拒否。Slack アダプタ側にのみ適用し、既存 Web UI には影響しない）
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

- 権限制御（チャンネル限定）: `SLACK_ALLOWED_CHANNEL_IDS` に含まれないチャンネル（および未設定時）からの `/redmine` 実行・操作は検索を行わず ephemeral で拒否案内を返し、監査ログへ拒否記録（`allowed=0`）を残す（パターン A 採用・2026-12-17 メンテナー決定）
- `/redmine <問い合わせ文>` のみ。引数でのカテゴリ指定・件数切替は入れない（引数解析が問い合わせ文と衝突し、利用者が記法を覚える必要も出るため）
- カテゴリ絞り込みは検索結果上部の入力補完つきコンボボックス（Block Kit の `external_select`＋`GET /categories` の 60 秒キャッシュ）で行う。Web UI と同じく全カテゴリからリアルタイムに候補を絞り込め、選択されたらそのカテゴリで再検索して結果を差し替える（実機確認時のフィードバックにより結果下ボタン方式から変更・2026-12-17 メンテナー決定）
  - ephemeral メッセージは `chat.update` では更新できないため、差し替えには **`response_url`（Bolt の `respond(replace_original=True, ...)`）** を使用する
  - クエリは最大 4,000 文字あるため、セレクトの `block_id`（`category_select:<search_id>`）およびクリアボタン `value` には **`search_id` のみ**を保持し、押下時に `searches` テーブルから `query` を引き直して再検索する
  - 絞り込み後の再検索でも**新しい `search_id`（`category` 付き）**を発行し、セレクト隣の「絞り込み解除」ボタンも配置できるようにする（元の `search_id` と紐付けが混ざって Recall@5 集計がズレるのを防ぐため）
- 結果は実行者のみに見える ephemeral で返す（チケット内容を含むため）
- ハンドラは最初に `ack()` してから検索し、`respond(response_type="ephemeral", ...)` で返す（Slackの3秒制限。検索自体は約0.1秒なので通常は余裕があるが、順序は固定する）
- 空クエリ・4,000文字超は検索せず使い方を ephemeral で返す（API側の422をそのまま見せない）

## 結果の見せ方（Block Kit・セキュリティ最小化方針）

Slack へ送信するデータは **「チケット番号・タイトル（自動マスク済み）・社内 Redmine URL・カテゴリ・類似度・更新日時」のみ** とする。「現象・原因・対応」およびチケット本文は Slack へ一切送信せず、詳細はリンク先の社内 Redmine（社内 LAN 限定・要ログイン）で閲覧させる（2026-12-17 決定）。

候補ごとに1セクション＋ボタン行。上位5件。

```
類似チケット上位5件（問い合わせ: プリンタがオフラインになって印刷できない）

[カテゴリで絞り込み（入力して検索）▼] ([絞り込み解除])
---
1. <#12345へのリンク|#12345 プリンタがオフライン表示になる>
   カテゴリ: 株式会社〇〇 / 類似度0.87 / 更新2026/11/02 15:30 (JST)
   [役に立った]
...
[欲しいチケットがなかった]
```

タイトルの自動マスキング（送信直前に社内 PC 側で正規表現置換）:
- 対象: メールアドレス、電話番号、IP アドレス、パスワード／トークン風の記述、敬称付き個人名（`〇〇様` / `〇〇さん` / `〇〇氏` 等）を `[MASKED]` 等へ置換する
- 対象外: 取引先会社名（カテゴリおよびタイトル中の社名は表示可とするためマスクしない・2026-12-17 メンテナー判断）

制約:
- Web UIの色分けは使えない。見出し＋区切り線で代替
- Block Kitは1メッセージ50ブロックまで、セクション本文は3,000文字まで
- 同一メッセージ内で `action_id` が重複すると Slack API が `invalid_blocks` で拒否するため、`feedback_helpful:<issue_id>` のようにボタンごとに一意の `action_id` を付与し、Bolt 側は正規表現ハンドラで受ける（カテゴリ絞り込みは単一の `external_select`＋`app.options("filter_category_select")` で受ける）
- ボタンラベルは最大 75 文字制限があるため、長いカテゴリ名は切り詰めて表示する
- `text`（プレーンテキストのフォールバック）も必ず付ける（通知・読み上げ用）
- mrkdwnのエスケープ: `&` → `<` → `>` の順でエスケープし、チケットタイトル中の `|` も置換しないとリンク記法が壊れる

## フィードバック収集

- 候補ごとの「役に立った」ボタン（action_id: `feedback_helpful:<issue_id>`、valueに検索ID＋チケットID＋順位）
- 結果全体の「欲しいチケットがなかった」ボタン（action_id: `feedback_missing`）→ モーダルを開き「本当はどのチケットが欲しかったか（番号・任意）」「自由記述（任意）」を入力
  - `views.open` に使う `trigger_id` は 3 秒で失効するため、DB アクセス等を挟まず `ack()` 直後に即座に `views_open` を呼ぶ
- ボタンも3秒以内に `ack()`。記録後に ephemeral で「記録しました」を返す。二重クリックは `PRIMARY KEY (search_id, user_id, kind, issue_id)` で一意化して無視する

### 記録テーブル（監査ログ・feedback用SQLite、検索DBとは別ファイル）

Slack Free プランには監査ログ機能がないため、実行日時・実行者・クエリ・返却チケット番号・許可/拒否のローカル監査ログも同一 SQLite で記録する。

```sql
CREATE TABLE searches (
  search_id    TEXT PRIMARY KEY,              -- UUID
  created_at   TEXT NOT NULL,                 -- ISO8601 JST
  query        TEXT NOT NULL,
  category     TEXT,                          -- 絞り込み検索時のみ指定（未指定はNULL）
  user_id      TEXT NOT NULL,                 -- Slack user ID（監査追跡のため生IDを記録）
  channel_id   TEXT,
  allowed      INTEGER NOT NULL DEFAULT 1,    -- 1: 許可 / 0: 権限外拒否
  results_json TEXT NOT NULL                  -- [{issue_id, rank, score}, ...]（拒否時は '[]'）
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
2. **チケット内容をSlackへ送る社内許可**: 技術面より先に確認。非公開チケット除外・最小送信（番号/タイトル/URL/カテゴリ/類似度/更新日時のみ、「現象・原因・対応」と本文は非送信）・タイトルの個人情報自動マスク・専用プライベートチャンネル限定（`SLACK_ALLOWED_CHANNEL_IDS`）・Free プランの ML オプトアウト確認とローカル監査ログを前提として説明・承認を得る
3. **user_idの記録**: Slack Free プランの監査ログ欠如を補うため、生の Slack `user_id` をローカル SQLite へ記録する方針で確定（2026-12-17）
4. **検索ログ・監査ログの扱い**: 問い合わせ文にも社内情報が含まれうるため、保持期間を決めておく

## 実装の切り方（委譲用）

0. UTM 配下の実行マシンから Slack Socket Mode（外向き WebSocket）が通るかの最小疎通確認（2026-12-17 確認完了：専用プライベートチャンネルで `/redmine テスト` の ephemeral 応答を確認）
1. マニフェスト＋アダプタ雛形（`/redmine` → `SLACK_ALLOWED_CHANNEL_IDS` ホワイトリスト制御（未設定時は全拒否）→ `/search` → ephemeral表示、モックでテスト）
2. Block Kit整形（タイトルの個人情報自動マスク・一意 `action_id`・75文字切り詰め・エスケープの単体テスト）
3. 監査ログ・フィードバック記録（ボタン＋モーダル＋SQLite、カテゴリ絞り込み再検索、feedback集計の簡易CLI）
4. WinSWサービス定義（2つ目）＋ `.gitignore` 更新＋運用手順（トークン発行、再インストール時の注意）

各段階で実Slack接続は不要（Boltのハンドラを直接呼ぶテストで足りる）。実機確認は実行マシン＋テストチャンネルで最後に1回。

## 未決定

- 検索ログ・監査ログ・フィードバックの保持期間
- メンション／DM／メッセージショートカット対応をv2に入れるか
- Google Chat（Pub/Sub経由）はSlackで利用実績を作ってから
