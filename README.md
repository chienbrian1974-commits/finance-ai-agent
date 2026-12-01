# 金融市場分析 AI 代理開發環境

用於市場數據分析、財報檢索、技術指標計算與新聞追蹤的 Python 環境。macOS Intel（x86_64），Python 3.12.16（透過 uv 安裝）。

## 專案結構

```
.
├── .venv/              # 虛擬環境（不進 git）
├── .env                # 你的 API Key（不進 git，權限 600）
├── .env.example        # 變數名稱與說明（沒有值）
├── .gitignore
├── .mcp.json           # Claude Code 專案層級 MCP Server 設定（不含 Key 明文）
├── app.py              # Streamlit 網頁 App：側邊導覽與各頁面入口
├── trader_course.py    # 操盤手訓練（內容在 training_content.py，計算在 core/training.py）
├── glossary_ui.py      # 名詞解釋（資料在 glossary_data.py）
├── learn_ui.py         # 學習模式（七步驟）、測驗模式、綜合報告
├── infographic_ui.py   # 財報圖卡
├── chat_ui.py          # 問 AI 家教（需要密碼）
├── indicator_charts.py # 技術指標教學圖
├── overview_ui.py      # 個股研究頁的總覽與體檢圖下載
├── supply_ui.py        # 「供應鏈」分頁與面向
├── packages.txt        # Streamlit Cloud 要安裝的系統套件（中文字型，體檢圖需要）
├── design/             # TradePilot 設計系統：顏色、CSS、共用元件、跳轉
├── .streamlit/config.toml  # 淺色／深色主題（不放密鑰）
├── ai_research.py      # AI 研究中心（集中體檢圖、圖卡、報告、問答）
├── learning_center.py  # 投資學習中心（課程、七步驟、測驗）
├── stock_context.py    # 共用的選股列與價格摘要
├── stock_tabs.py       # 個股研究的分頁內容（技術、基本面、籌碼、新聞、AI 研究報告）
├── stock_chart/        # 互動股價圖元件（TradingView Lightweight Charts，Apache 2.0，見 vendor/NOTICE.md）
├── chart_view.py       # 圖表區塊：互動圖＋備援圖，按 ALL 才抓完整歷史
├── chart_data.py       # 把現有行情與指標整理給互動圖（不做新計算）
├── price_chart.py      # 指標資料準備與 Plotly 備援圖
├── news_sentiment.py   # 英文新聞標題情緒分數
├── focus.py            # 「今日焦點股」分頁（條件篩選，不是投資建議）
├── market_overview.py  # 「儀表板」分頁：台股大盤與美股大盤
├── lessons.py          # 技術分析教學分頁（8 堂課、自動解讀、小測驗）
├── research.py         # 「個股研究」分頁：跨市場搜尋 → 個股研究頁（使用 Provider 層）
├── deep_ui.py          # 個股研究頁的財報與評價、法人與持股、新聞
├── tutor_ui.py         # 個股研究頁的「技術分析教學」區塊（規則式解說＋AI 家教）
├── ui.py               # 儀表板與教學分頁共用的介面：選股、資料狀態列
├── core/               # 跨市場資料層（不依賴 Streamlit）
│   ├── instruments.py  #   統一資料模型 Instrument、代號解析（代號／名稱）
│   ├── symbols_update.py # 從官方來源重建代號主檔
│   ├── marketdata.py   #   抓日 K，產生原始價與還原價
│   ├── validation.py   #   資料驗證：缺值、盤中、過期（含交易所假日）、異常跳動
│   ├── indicators.py   #   技術指標
│   ├── deep_data.py    #   財報、評價、籌碼的資料抓取
│   ├── news_intel.py   #   新聞整理與總經官方公告
│   ├── bundle.py       #   收集一檔股票的所有面向
│   ├── quiz.py         #   測驗題庫（資料題＋觀念題）
│   ├── cases.py        #   學習案例（真實資料）
│   ├── report.py       #   綜合研究報告
│   ├── overview.py     #   個股總覽：各面向的支持／留意訊號（固定規則）
│   ├── infographic.py  #   財報圖卡 PNG
│   ├── report_image.py #   個股綜合體檢圖 PNG
│   ├── supply_chain.py #   供應鏈關係與批次報價
│   ├── screener.py     #   每日篩選：條件、風險排除、歷史檢驗
│   ├── market_index.py #   大盤指數（加權、櫃買、S&P 500、那斯達克、道瓊、費半、VIX）
│   ├── providers/      #   Provider 層：base（統一介面）、sources（各家 API）、registry（台股／美股組合）
│   ├── normalize.py    #   各來源 → 統一欄位（股數、成交金額、UTC 時間、時效類別）
│   ├── quality.py      #   正規化資料的品質檢查
│   ├── search.py       #   跨市場搜尋（代號、名稱、市場篩選）
│   ├── calendars.py    #   交易日曆（台股用 FinMind 交易日清單）
│   ├── net.py          #   限流、重試、快取、logging（遮蔽密鑰）
│   ├── analysis/       #   分析模組：technical（技術面）、fundamental（財報與評價）、ownership（法人與持股）
│   ├── ai/             #   AI 服務：facts（事實清單）、guard（數字查核）、tutor（AI 家教）、llm（廠商抽換）
│   └── config_bridge.py #  從環境變數 / .env 讀 Key（只在伺服器端）
├── data/symbols/       # 代號主檔（證交所、櫃買中心、Nasdaq Trader 官方清單）
├── tests/              # 離線單元測試（pytest）
├── config.py           # 讀取 .env：get_key(name, required=False)
├── requirements.txt    # 固定版本號
├── test_setup.py       # 會連網的環境檢查腳本（不是單元測試）
├── docs/API_KEYS.md    # 各 Key 的申請網址與免費額度
├── data/raw/           # 原始資料（不進 git）
└── outputs/            # 圖表等輸出（不進 git）
```

## 啟用虛擬環境

```bash
source .venv/bin/activate
```

也可以不啟用，直接用 `.venv/bin/python`。要在新電腦重建環境：

```bash
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements.txt
```

## 填寫 .env

```bash
open -e .env
```

各 Key 的申請方式見 [docs/API_KEYS.md](docs/API_KEYS.md)。`SEC_USER_AGENT` 必填，值含空格要加雙引號：`SEC_USER_AGENT="Jane Doe jane@example.com"`。其他 Key 都是選用。

程式中讀取：

```python
from config import get_key
ua = get_key("SEC_USER_AGENT", required=True)   # 缺值會丟出 MissingKeyError，並說明怎麼補
```

## 市場儀表板（網頁 App）

```bash
.venv/bin/streamlit run app.py
```

會自動打開瀏覽器到 http://localhost:8501；要關掉就在終端機按 Ctrl+C。

### 儀表板分頁：台股與美股大盤

- 台股：加權指數、櫃買指數（含成交金額，並與證交所／櫃買中心官方收盤比對）
- 美股：S&P 500、那斯達克綜合、道瓊工業、費城半導體、VIX（Yahoo 的指數成交量口徑不一致，不顯示）
- 各指數可看 K 線、月線、季線；另有台美股走勢比較（起點 = 100）
- 每個指數獨立載入，其中一個來源失敗只會顯示「無法取得」

### 個股總覽與體檢圖

個股研究頁最上面整理技術面、財報與評價、法人與持股、新聞、大盤環境的「支持／要留意／參考」訊號，並可下載成 PNG。
規則寫在 `core/overview.py`；不加總成分數、不給買賣結論，新聞不判斷好壞，拿不到的面向會寫明原因。

### 學習、測驗與 AI 研究

「投資學習中心」分成**課程**（操盤手訓練、技術分析基礎、七步驟、測驗）與**名詞解釋**（85 個名詞的縮寫、英文全名與白話意思）。操盤手訓練依公開資料整理，含期望值模擬、部位計算、歷史盤勢重播與日誌。
七步驟學習（每步有教學、真實數據、重點與小測驗，部分步驟有案例）與測驗；個股研究頁可以一鍵帶著目前的股票過去。
「📋 綜合報告」分成已驗證事實、規則解讀、不確定，可下載 Markdown。「💬 問 AI」需要密碼，買賣與股價預測類問題不交給 AI，改用固定回覆。
學習進度、測驗紀錄、對話目前只保留在這次瀏覽；雲端保存的設計草案在 `docs/DATABASE_PLAN.md`（尚未建立）。

### 互動圖表

簡易模式：K 線、成交量、SMA20、SMA60，放大、縮小、重設、全螢幕與時間區間。進階模式另有 Range Slider、自訂日期、平移、價格軸自動與 SMA50／布林／RSI／MACD。
縮放、平移、指標與模式都在瀏覽器完成；只有按 ALL 才向伺服器要完整歷史。設定存在這次瀏覽的 Session State。載入失敗時改用 Plotly 備援圖。
側邊欄的市場狀態依交易日曆判斷，台股日曆取不到時顯示「未知」。

### 財報圖卡

個股研究頁的「🖼️ 財報圖卡」把最新一期財報畫成直式圖，可下載 PNG。長條長度依數字計算；插圖由程式繪製，不使用照片或商標。
法說會財測與製程占比沒有免費的結構化來源，不會自動產生；財測可由使用者自行輸入並附出處（圖上標明未經系統查證）。

### 設計規則

顏色與元件放在 `design/`，主題在 `.streamlit/config.toml`（淺色、深色）。頁面不寫死色碼、不用 emoji 當圖示；台、日、韓、陸股紅漲綠跌，美股綠漲紅跌。`tests/test_ui_rules.py` 會檢查。

### 供應鏈分頁

資料在 `data/supply_chain/`，每一條關係都有出處（公司文件或媒體報導）；要新增公司，照該資料夾的 README 加一列即可。名單不完整，也不代表股價會一起漲跌。

### 今日焦點股分頁

- 依固定、公開的條件篩選（趨勢偏強、量增上漲、跌深轉強、台股評價偏低），每檔列出符合的條件與風險
- 台股排除官方注意股／處置股，且收盤必須與官方一致；取不到風險名單時不產生名單
- 每個條件附上約 2 年的歷史檢驗，與「同一批股票任意一天」比較
- 這是篩選結果，不是投資建議；美股範圍是 `data/symbols/us_large.csv` 的固定快照

### 個股圖表分頁

- 輸入代號：美股輸入代號（AAPL、NVDA），台股輸入數字（2330、0050；先試上市 `.TW`，再試上櫃 `.TWO`）
- K 線＋SMA20／SMA60、成交量、RSI(14)、MACD；顏色依台股慣例紅漲綠跌
- Yahoo Finance 新聞標題＋VADER 情緒分數（只評英文標題）
- 資料快取 5～15 分鐘（官方收盤 30 分鐘），左側「重新整理資料」可強制更新
- 盤中顯示的是即時價；Yahoo 偶爾會給當天不完整的資料（收盤價空白），這時會顯示前一個完整交易日

### 個股研究分頁

在上方切到「🔎 個股研究」，輸入代號或公司名稱（可限定台股／美股），點「研究 →」進入個股頁：

- 收盤價／最新價、成交量（台股以張與股顯示）、成交金額、資料日期，並標示時效：⚪ 歷史、🟡 延遲、⛔ 無法取得（免費來源都不是即時報價）
- 資料時間同時顯示交易所當地時間與台北時間；資料來源與授權說明
- 品質檢查結果，以及和第二來源的收盤價交叉比對（台股：證交所／櫃買中心官方；美股：FinMind）
- 還原價／原始價 K 線、日 K 資料表
- 四個面向分頁：技術面、財報與評價、法人與持股、新聞（只載入打開的那一個）
- 網址可分享：`?symbol=TW:2330`、`?symbol=US:AAPL`
- **📚 技術分析教學**：K 線、均線、MACD、RSI、KD、布林通道、成交量、支撐壓力。每一段都有原理、這檔股票的真實數據（規則式解讀）、不同可能性、已驗證事實表、小測驗；另有日／週／月多週期比較，以及這檔股票過去發生類似情況的歷史案例
- **🤖 AI 家教**（選用、需要密碼）：設定 `GEMINI_API_KEY` 與 `AI_TUTOR_PASSWORD` 後，輸入密碼即可請 AI 用初學者的語言解釋；回答中的每個數字與日期都會被查核，對不上資料就不顯示。說明與 Gemini 使用限制見 [docs/AI.md](docs/AI.md)

這一頁使用新的 Provider 層（`core/providers`）；「儀表板」與「教學」分頁暫時沿用原本的資料流程，之後再逐頁改接。

### 技術分析教學分頁

在上方切到「🎓 技術分析教學」，輸入要練習的代號（預設 2330），照順序上 8 堂課：

1. K 線　2. 趨勢、支撐與壓力　3. 移動平均線　4. 成交量　5. RSI　6. MACD　7. 布林通道　8. 綜合分析

每一課都是「觀念 → 怎麼畫 → 用你選的股票示範 → 換你判斷（小測驗）」。趨勢、均線、布林通道的圖表右上角有畫線工具，可以自己畫趨勢線練習。解讀文字是依固定規則自動產生的教學範例，不是投資建議。

## 跨市場資料規則

| | 台股（TW） | 美股（US） |
|---|---|---|
| 代號範例 | 2330、6488（上櫃）、00631L、00679B、2881A | AAPL、BRK.B（也可輸入 BRK-B）、SPY |
| 交易所 | TWSE 上市、TPEX 上櫃 | NASDAQ、NYSE、NYSE Arca、Cboe BZX… |
| 幣別／時區 | TWD／Asia/Taipei | USD／America/New_York |
| 交易時段 | 09:00–13:30 | 09:30–16:00 |
| 交易所行事曆 | XTAI | XNYS |

- 代號一律先查官方主檔（`data/symbols/`），名稱、交易所、類型都來自官方清單；主檔查不到時才改問 Yahoo，並標示「未驗證」。
- 也可以輸入公司名稱（例如「台積電」），或用 `TW:`、`US:` 指定市場。
- 圖表和指標預設使用**還原價**（除權息調整），可在側邊欄切換成原始價。
- 每個頁面都會標示：資料來源、抓取時間（台北時間）、最新 K 棒日期（交易所當地日期）、市場狀態；資料不完整、盤中、過期、異常跳動都會明確提示，不會默默修正或補資料。

更新代號主檔（新上市、下市）：

```bash
.venv/bin/python -m core.symbols_update
```

## 單元測試

```bash
.venv/bin/python -m pytest            # 離線測試（預設）
.venv/bin/python -m pytest -m live    # 連網整合測試：2330、0050、AAPL、SPY
```

資料來源、授權、頻率限制與正規化欄位的說明見 [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)。

測試涵蓋：台美股 20 種代號寫法的解析、台股代號分類、還原權值、盤中／過期／交易所假日判斷、異常跳動、台北時間顯示。不需要網路。

## 執行測試

```bash
.venv/bin/python test_setup.py
```

測試項目：美股（AAPL）、台股（2330，與 FinMind 交叉比對）、技術指標（ta 與 pandas_ta 比對）、加密貨幣（ccxt）、SEC 財報、Yahoo RSS 新聞＋VADER 情緒、Alpha Vantage（有 Key 才測）、plotly 圖表（`outputs/test_chart.html`）。任何一項失敗時 exit code 為 1。

## MCP Server（Claude Code，project scope，記錄在 `.mcp.json`）

| 名稱 | 連線 | 驗證方式 |
|---|---|---|
| `alphavantage` | `https://mcp.alphavantage.co/mcp`（官方遠端，HTTP） | OAuth：在 Claude Code 執行 `/mcp` → 選 alphavantage → 在瀏覽器授權頁輸入 Key |
| `fmp` | `https://financialmodelingprep.com/mcp`（官方遠端，HTTP） | Header `X-API-Key: ${FMP_API_KEY}`，啟動時從環境變數展開 |

啟動 Claude Code 前先把 `.env` 載入環境，FMP 才拿得到 Key：

```bash
set -a; source .env; set +a; claude
```

第一次在這個資料夾啟動 `claude` 時，會詢問是否核准 `.mcp.json` 裡的伺服器，選核准即可。用以下指令檢查狀態：

```bash
claude mcp list
```

其他資料來源：

- Yahoo Finance 沒有官方 MCP，改用 `yfinance` 套件。
- 網路新聞搜尋用 Claude Code 內建的 WebSearch / WebFetch。

## 安裝備註

- `ccxt` 依賴的 `cryptography` 最新版（50.x）沒有 Intel Mac 的預編譯 wheel，會改從原始碼編譯（需要 Rust）而失敗。因此改用 `--only-binary cryptography`，裝的是 48.0.1。日後升級時也要加這個參數。
- `mplfinance` 0.12.10b0 用到 `six`，但沒有宣告這個依賴，所以另外補裝了 `six`。
- `pandas_ta` 0.4.71b0 可以正常匯入，與 `ta` 算出的 RSI/MACD 完全一致。
