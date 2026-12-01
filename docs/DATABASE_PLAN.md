# 雲端儲存設計草案（尚未建立，等待確認）

用途：登入後保存自選股、研究筆記、學習進度、測驗紀錄。使用 Supabase（Postgres + Auth）。**目前程式沒有連接任何資料庫。**

## 資料表

| 資料表 | 欄位 | 說明 |
|---|---|---|
| `watchlist` | `user_id`, `symbol`（TW:2330）, `note`, `added_at` | 自選股；同一人同一檔只有一筆 |
| `saved_research` | `id`, `user_id`, `symbol`, `title`, `my_note`, `snapshot`（jsonb）, `created_at` | 存下當時的總覽訊號與自己的看法，之後可以對照 |
| `learn_progress` | `user_id`, `symbol`, `step`（1–7）, `done_at` | 學習進度 |
| `quiz_attempts` | `id`, `user_id`, `symbol`, `item_id`, `step`, `question`, `choice`, `answer`, `correct`, `as_of`, `created_at` | 測驗紀錄 |

不存：AI 對話內容、持股數量、金額、任何金融帳戶資料。

## 安全

- 每張表都開啟 Row Level Security，規則是 `user_id = auth.uid()`：只能讀寫自己的資料。
- 網站只用 Supabase 的公開金鑰（publishable／anon key）加上使用者自己的登入憑證；**不使用 service role key**。
- 網址與金鑰放在 `.env` 與 Streamlit Secrets，由使用者自己填。
- 不設定或連不上時，網站照常運作，只是不能保存。

## 待確認

1. 誰可以註冊：只有自己（建議，關閉公開註冊），或任何人。
2. 登入方式：Email 驗證碼（建議，不用記密碼），或 Email＋密碼。
3. 上面的資料表與欄位是否可以。
