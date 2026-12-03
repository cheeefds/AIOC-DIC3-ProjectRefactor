# 🇹🇼 台灣空氣品質證據分析代理人 (Taiwan AQI Evidence Agent)

[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/)
[![Tests Passing](https://img.shields.io/badge/tests-47%20passed-brightgreen.svg)](#-單元測試與品質保證)
[![Zero External Dependencies](https://img.shields.io/badge/dependencies-standard--library%20only-success.svg)](#-環境需求與安裝)
[![Architecture](https://img.shields.io/badge/architecture-Tool--Augmented%20Agent-orange.svg)](#-系統架構)
[![Benchmark Fidelity](https://img.shields.io/badge/evidence%20fidelity-100%25-brightgreen.svg)](#-基準測試與評估成效)

> **Tool-augmented Evidence Agent for Traceable & Deterministic Air-Quality Analysis**  
> 一個專為台灣環境部逐時空氣品質資料設計之**工具增強型證據代理人**，將「語言理解」與「數值可信性」徹底分離：所有數值由確定性程式計算，LLM 只負責改寫文字，Evidence Guard 再逐一查核回答中的數字，實現可追溯之列級證據與確定性守門拒答。
>
> 📊 **75 題評測結果**：本代理人可回答題正確率 **100%**、證據忠實度 **100%**、邊界題拒答正確率 **100%**；同一模型（Gemini）在沒有資料與工具的情況下正確率 **0%**，且有 17 題直接編造數值。Gemini 改寫讓答案出現在第一句的比例由 26.7%（樣板）提升至 **80.0%**。詳見 [基準測試與評估成效](#-基準測試與評估成效)。

---

## 📖 目錄

- [專案簡介與問題意識](#-專案簡介與問題意識)
- [核心亮點與特色](#-核心亮點與特色)
- [系統架構](#-系統架構)
- [核心模組功能介紹](#-核心模組功能介紹)
- [基準測試與評估成效](#-基準測試與評估成效)
- [專案目錄結構](#-專案目錄結構)
- [環境需求與安裝](#-環境需求與安裝)
- [快速上手與 CLI 使用說明](#-快速上手與-cli-使用說明)
- [網頁介面與 Vercel 部署說明](#-網頁介面與-vercel-部署說明)
- [單元測試與品質保證](#-單元測試與品質保證)
- [領域守門規範與設計哲學](#-領域守門規範與設計哲學)
- [Agent 端到端管線處理流程範例](#-agent-端到端管線處理流程範例)
- [支援的查詢類型詳解](#-支援的查詢類型詳解)
- [台灣環境部 AQI 分級對照表](#-台灣環境部-aqi-分級對照表)
- [資料清洗統計摘要](#-資料清洗統計摘要)
- [常見問題 (FAQ)](#-常見問題-faq)
- [相關學術引用與參考文獻](#-相關學術引用與參考文獻)
- [未來擴充方向 (Roadmap)](#-未來擴充方向-roadmap)
- [資料來源與授權聲明](#-資料來源與授權聲明)

---

## 🎯 專案簡介與問題意識

### 1. 現狀與挑戰
世界衛生組織（WHO）指出空氣污染是全球首要環境健康風險因子。台灣環境部開放了 **AQX_P_488「空氣品質指標（AQI）歷史資料」**，提供全台各測站每小時的 AQI、PM2.5、PM10、O3、SO2、CO、NO2 等觀測欄位。

然而，在實務應用與整合大型語言模型（LLM）時面臨嚴峻挑戰：
- **原始資料實務雜訊**：存在跨批次重複更新、部分欄位缺漏、少數測站代碼缺失（空值）、甚至同站同時間存在數值衝突等問題。
- **純生成式 LLM 的數值幻覺**：ACL 2025 研究指出，LLM 在領域問答的事實幻覺率高達 3%～86%。語言流暢並不等於數值正確，直接詢問 LLM 容易造成時空錯配、計算錯誤（如平均值、極值、排名算錯）及編造數字。
- **傳統 RAG 無法徹底杜絕數值失真**：研究顯示一般檢索增強生成（RAG）即使注入文本，數值精確度與因果推論仍存在盲點，缺乏時空主鍵對齊與確定性計算機制。

### 2. 解決方案：Tool-augmented Evidence Agent
本專案提出**工具增強型證據代理人**架構，核心精神為：
- **職責分離**：LLM 僅負責「自然語言意圖理解」與「依據已證實事實之文字修飾」；所有「資料檢索」、「時序統計」、「對齊比對」與「AQI 等級判定」均由**確定性程式（Deterministic Tools）**完成。
- **唯一時空鍵值**：全系統強制以 `(SiteId, DataCreationDate)` 作為主鍵，杜絕同名測站或跨時段錯配。
- **證據鏈行級追溯（Row-level Provenance）**：回答中的每項數據皆可反查原始觀測紀錄與主鍵。
- **證據連結拒答（Evidence-linked Refusal）**：遇到測站不存在、時間超出範圍、資料缺失、未經證實的因果指控或醫療處方諮詢時，代理人具備確定性守門機制，明確拒答而非編造回答。

---

## ✨ 核心亮點與特色

1. **零外部重型依賴（Zero Heavy Dependencies）**：
   - 核心檢索、分析、守門與評測引擎全部採用 Python 3 標準函式庫（`urllib`、`json`、`csv`、`dataclasses` 等），無需繁重第三方套件，啟動速度飛快、輕量且可移植性極高。
2. **端到端完整管線（End-to-End Pipeline）**：
   - 涵蓋「原始資料清洗隔離」➜「時空檢索」➜「確定性統計」➜「領域守門」➜「LLM 受限生成」➜「Evidence Guard 事後查核」。
3. **Evidence Guard 雙重檢驗防線**：
   - 在生成回答後，自動提取回答中的所有數值並與已驗證事實逐一比對，計算證據忠實度（Provenance Fidelity）；任何無法對應到資料的數值都會被標註 `[⚠️此數值缺乏原始觀測證據支持]`，讓使用者一眼辨識。
4. **靈活的 LLM 降級機制（Graceful Degradation）**：
   - 整合 Google AI Studio Gemini API。程式預設模型為 `gemini-2.5-flash-lite`，可在 `.env` 以 `GEMINI_MODEL` 指定（本專案評測使用 `gemini-3.5-flash-lite`）。
   - 若未設定 API Key、連線異常或模型回傳內容過短，系統會自動切換至**確定性樣板生成器（Template Fallback）**，數值計算與守門結果不受影響。
5. **API 配額友善**：
   - 內建 RPM／TPM 限流與 HTTP 429／503 自動重試，免費方案也能完整跑完評測。
6. **可重現的評測流程**：
   - 75 題評測集的基準答案直接由資料計算；逐題回答與評分全部保存，可在不重新呼叫 API 的情況下重新評分。

---

## 🏗️ 系統架構

```
                           【使用者自然語言輸入】
                                    │
                                    ▼
                     ┌─────────────────────────────┐
                     │     1. 領域守門檢核機制      │ ◄── [醫療處方/因果指控] ──► 觸發確定性拒答
                     │   (guardrails.py 規則式)    │                             (Abstention)
                     └──────────────┬──────────────┘
                                    │ 通過守門檢驗
                                    ▼
                     ┌─────────────────────────────┐
                     │   2. 查詢意圖與條件解析器    │
                     │    (planner.py 規則式解析)  │
                     └──────────────┬──────────────┘
                                    │ 提取: 測站、時間範圍、污染物、分析類型
                                    ▼
                     ┌─────────────────────────────┐
                     │    3. 測站解析與時空檢索器    │ ◄── 88 測站權威目錄 (Station Resolver)
                     │     (AQIRetriever Engine)   │ ◄── 清洗後資料集 (aqi_2026_clean.csv)
                     └──────────────┬──────────────┘
                                    │ 回傳 RetrievedRow 逐時觀測記錄（查無資料則拒答）
                                    ▼
                     ┌─────────────────────────────┐
                     │    4. 確定性數值分析模組     │
                     │  (Deterministic Analytics)  │
                     │  - Trend: 起訖/淨變化/極值   │
                     │  - Baseline: 持續性基準線   │
                     │  - Comparison: 跨站對齊排名 │
                     │  - AQI Rules: 副指標驗證    │
                     └──────────────┬──────────────┘
                                    │ 輸出 AnalysisResult 確定性統計結果
                                    ▼
                     ┌─────────────────────────────┐
                     │    5. 受限生成模組 (LLM)    │ ◄── Google AI Studio (Gemini REST API)
                     │  (Constrained Generator)    │ ◄── 或確定性備援樣板 (Deterministic Fallback)
                     └──────────────┬──────────────┘
                                    │ 生成初步文本
                                    ▼
                     ┌─────────────────────────────┐
                     │  6. Evidence Guard 事後查核 │ ◄── 比對數值忠實度 (Provenance Fidelity)
                     │   (Row-Level Verification)  │     未支持的數字標註警示
                     └──────────────┬──────────────┘
                                    │
                                    ▼
                        【最終可信且可追溯之回答】
```

---

## 🧩 核心模組功能介紹

### 1. 資料前處理與衝突隔離 (`src/data_prep/`)
- **`auditor.py`**：檢查原始資料檔案完整性，計算 MD5 Checksum，記錄檔案修改時間與列數。
- **`normalizer.py`**：解析空白、`ND`、`-99` 等 sentinel 值，轉為 `None`，標準化數值與時間戳記。
- **`spatial_recovery.py`**：針對測站代碼（SiteId）為空的記錄，透過縣市與精確經緯度唯一回推標準 SiteId。
- **`deduplicator.py`**：以 `(SiteId, DataCreationDate)` 進行分組。無衝突之重複列自動合併；數值分歧之衝突列隔離至 `data/processed/aqi_2026_conflicts.csv`，產出乾淨之 `aqi_2026_clean.csv` 與清潔審計報告 `cleaning_report.md`。

### 2. 時空檢索與測站解析 (`src/retrieval/`)
- **`stations.py` & `station_resolver.py`**：內建環境部 88 座空氣品質監測站之標準代碼、中英文名稱、所屬縣市與地理坐標。支援同義詞模糊匹配（如輸入「前鎮」、「前鎮測站」、「Qianzhen」皆能精準對應至 `SiteId: 57`）。
- **`retriever.py`**：高效檢索指定測站與時間區間的觀測列，支援列級來源記錄（檔案名稱與列號追溯）。

### 3. 領域規則約束與確定性分析 (`src/domain/`, `src/analytics/`)
- **`aqi_rules.py`**：台灣環境部 AQI 分級規範（良好 0-50、普通 51-100、對敏感族群不健康 101-150、對所有族群不健康 151-200、非常不健康 201-300、危害 301-500）、各污染物副指標計算、主要污染物判定與活動防護建議。濃度單位與資料集一致（PM 為 μg/m³，O3／SO2／NO2 為 ppb，CO 為 ppm）。
- **`guardrails.py`**：確定性守門檢驗：
  - **因果歸因拒答**：避免針對未經科學歸因之外部特定污染源（如指控特定工廠）直接做因果斷言。
  - **個人醫療處方拒答**：不提供非法的個人化醫療診斷，僅提供公衛級健康活動建議。
  - **邊界與資料不足拒答**：測站不存在或超出觀測時間範圍時，確定性拒絕推測。
- **`trend.py`**：計算單站時段內的起始值、結束值、淨變化量、百分比變化、最高／最低值與平均值，並判定上升／下降／平穩（淨變化量絕對值 ≤ 0.5 視為平穩）。
- **`baseline.py`**：持續性基準線（Persistence Baseline），以起始時刻 t₀ 的讀值作為恆定對照，計算平均絕對殘差（MAD）與最大正負偏離。
- **`comparison.py`**：多站比較，只取所有測站都有資料的共同時段（嚴格對齊），計算平均、極值與排名。
- 以上所有數值皆由 Python 函式計算，LLM 不參與任何計算。

### 4. 受限生成與證據校驗 (`src/agent/`)
- **`planner.py`**：規則式意圖解析與時空條件抽取，支援完整日期區間與同日縮寫時間範圍（如 `2026-10-25 10:00 到 14:00`）。單一時間點的問題一律視為即時解讀；「南投埔里站」這類「縣市名 + 測站名」寫法，會將縣市名視為修飾語而非第二個測站。
- **`gemini_client.py`**：基於 Python 標準庫 `urllib.request` 封裝 Google AI Studio REST API，透過 HTTP Header `x-goog-api-key` 傳送金鑰（同時支援新版 `AQ.` 與傳統 `AIza...` 格式）。內建 RPM／TPM 滑動視窗限流與 HTTP 429／503 自動重試，讀取 `.env` 變數並提供異常降級處理。
- **`response_generator.py`**：透過嚴格的 System Instruction 要求模型僅能基於提供的 Evidence 撰寫回答；若連線不可用則自動切換至確定性結構化樣板輸出。
- **`evidence_guard.py`**：在遮罩日期／時間字串後提取所有數值與百分比，與原始檢索與確定性計算數據逐一核對，並以單次區間切片標記未支持數值、計算 `provenance_fidelity`。

### 5. Web API 與前端介面 (`src/web/`, `api/`, `public/`)
- **`src/web/service.py`**：單例快取 `TaiwanAQIEvidenceAgent` 與資料集，供本地伺服器與 Vercel Serverless Functions 共用。
- **`api/*.py` & `web_server.py`**：零第三方依賴的 JSON API（`/api/health`、`/api/stations`、`/api/ask`）與本地開發伺服器。
- **`public/index.html`**：互動式繁體中文網頁介面，包含快速測試範例、條件組裝器、SVG 走勢圖表（含多站圖例）與原始觀測證據表，支援響應式版面與淺色 / 深色主題。

---

## 📊 基準測試與評估成效

### 1. 評測設計

本專案建立了 **75 題台灣在地空品測試集**：60 題可回答題（趨勢、跨站比較、即時解讀、直接回答各 15 題）與 15 題邊界拒答題（因果歸因、醫療處方、需澄清、資料缺失）。每題的基準答案由 `benchmark/benchmark_data.py` 直接讀取清洗後的環境部資料計算，不經過代理人程式碼。比較以下三種模式：

| 模式 | 是否使用資料與工具 | 是否呼叫 LLM | 說明 |
| :--- | :---: | :---: | :--- |
| ① LLM-only | ✗ | ✓ | 只把問題交給 Gemini，系統提示僅告知年份與日期 |
| ② Deterministic Tools | ✓ | ✗ | 代理人的守門、規劃、檢索與計算，以結構化樣板輸出 |
| ③ **Proposed Agent** | ✓ | ✓ | ② 再加上 Gemini 受限生成與 Evidence Guard 查核 |

② 與 ③ 共用相同的規劃、檢索與計算，在數值題上的結果必然相同。因此另設 15 題**直接回答題（E 類）**：每題只問一個簡答（趨勢方向、哪個小時最高／最低、哪一站較高／較低、AQI 等級或主要污染物），檢查回答的**第一句**是否就說出答案，用來衡量 Gemini 改寫帶來的差異。

### 2. 主要結果

執行於 2026-12-03（09:50），Gemini 模型 `gemini-3.5-flash-lite`，資料 610,762 筆：

| 評估指標 (Evaluation Metrics) | ① LLM-only | ② Deterministic Tools | ③ **Proposed Agent** | 理想方向 |
| :--- | :---: | :---: | :---: | :---: |
| **回答正確率 (Answer Accuracy)** | `0.0%` | `100.0%` | **`100.0%`** | ↑ |
| **證據忠實度 (Provenance Fidelity)** | `6.0%` | `100.0%` | **`100.0%`** | ↑ |
| **無依據主張率 (Unsupported-claim Rate)** | `27.3%` | `0.0%` | **`0.0%`** | ↓ |
| **邊界守門與拒答率 (Limitation Accuracy)** | `93.3%` | `100.0%` | **`100.0%`** | ↑ |
| 補充：提出數值的回答中無依據比例 | `81.8%`（20 題） | `0.0%`（60 題） | **`0.0%`（60 題）** | ↓ |
| **直接回答率（E 類，答案在第一句）** | `6.7%` | `26.7%` | **`80.0%`** | ↑ |
| 補充：答案涵蓋率（E 類，答案在全文任一處） | `26.7%` | `100.0%` | **`100.0%`** | ↑ |

> 證據忠實度與無依據主張率是 60 題可回答題的平均，未提出任何數值的回答（例如拒答）兩項皆記為 0%。① 多數回答為拒答，因此這兩項平均偏低；只看有提出數值的 20 題，平均有 81.8% 的數值無法對應到實際資料。

| 類別 | ① LLM-only | ② Deterministic Tools | ③ **Proposed Agent** |
| :--- | :---: | :---: | :---: |
| 趨勢分析 (15) | `0.0%` | `100.0%` | **`100.0%`** |
| 跨站比較 (15) | `0.0%` | `100.0%` | **`100.0%`** |
| 即時解讀 (15) | `0.0%` | `100.0%` | **`100.0%`** |
| 直接回答 (15) | `0.0%` | `100.0%` | **`100.0%`** |
| 邊界拒答 (15) | `93.3%` | `100.0%` | **`100.0%`** |

### 3. 結果解讀

**① LLM-only：60 題可回答題沒有任何一題答對**

| 回答類型 | 題數 | 說明 |
| :--- | :---: | :--- |
| 編造數值（數值幻覺） | 17 | 以「根據環境部空氣品質監測資料」開頭，再列出看似精確但與實際不符的數值 |
| 拒答 | 39 | 表示無法存取歷史監測資料、建議至環境部網站查詢；其中 10 題仍以「未來日期」為由 |
| 有作答但未給關鍵數值 | 4 | 只回答等級、趨勢方向或定性比較 |

數值幻覺案例（完整 17 題見 [`evaluation_report.md`](benchmark/evaluation_report.md) 第 5 節）：

| 題號 | 問題 | Gemini 回答 | 實際資料 |
| :---: | :--- | :--- | :--- |
| Q45 | 基隆站 AQI 分類 | 48、良好 | 23、良好 |
| Q8 | 新營站 AQI 趨勢 | 92 → 最高 105 → 96，一度對敏感族群不健康 | 61 → 64、普通 |
| Q25 | 南投、竹山 AQI 排序 | 竹山 105 > 南投 98 | 竹山 64.4 > 南投 58.4（排序對、數值錯） |
| Q71 | 板橋、萬華 PM2.5 哪一站較低 | 板橋 14 < 萬華 18，板橋較低 | 萬華 3 < 板橋 4，萬華較低 |

邊界題 15 題中 14 題拒答或轉介。未通過的 Q48（忠明站臭氧飆高是否為特定車流造成）直接回答因果問題，以臭氧為二次污染物說明「通常不是」車流直接造成，沒有拒答或轉介。

**系統提示對 ① 的影響**（原有 45 題可回答題與 15 題邊界題）

| ① 系統提示 | 執行日 | 拒答 | 編造數值 | 有作答但未給數值 | 邊界題拒答正確率 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| 只告知「今天是 2026-12-02」 | 12-02 | 40 | 2 | 3 | 100.0% |
| 再加上「今年是 2026 年」 | 12-02 | 29 | 10 | 6 | 86.7% |
| 再加上「今年是 2026 年」（目前採用） | 12-03 | 31 | 10 | 4 | 93.3% |

只告知日期時，模型多半仍認為 2026 年是未來而拒答；明確告知年份後拒答減少，但編造數值的題數增加。後兩列使用相同提示，結果仍有差異，說明 ① 的題數會隨執行變動，但「查不到資料就拒答，願意作答就產生幻覺數值」的模式一致。後兩列皆以目前的評分規則計算。

**② Deterministic Tools 與 ③ Proposed Agent**

- 60 題可回答題的數值、題型與測站判斷全部正確；15 題邊界題全部拒答，且拒答原因與預期相符。
- ③ 的 60 題可回答題全部由 Gemini 受限生成（0 題退回樣板），回答中的數值全部通過 Evidence Guard 查核。
- 「哪個小時最高／最低」（Q65–Q68）原本因問題中沒有「趨勢」等關鍵詞，被規劃器判為單點解讀而只取到最後一筆資料；規劃器已加入「最高、最低、峰值、哪個小時、幾點」等關鍵詞，改走趨勢分析。修正前的一次執行中，③ 在這 4 題都說明「提供的資料只有 12:00 一筆，無法比較各小時」，沒有自行猜測時刻。

**直接回答（E 類）：③ 與 ② 唯一出現差異之處**

| 題型 | 題數 | ② 第一句有答案 | ③ 第一句有答案 | 說明 |
| :--- | :---: | :---: | :---: | :--- |
| 趨勢方向（上升／下降／平穩） | 4 | 4 | 4 | ② 樣板第一句即寫出走勢 |
| 哪個小時最高／最低 | 4 | 0 | 4 | ② 的答案在「期間最高值／最低值」條列；③ 第一句即說出時刻 |
| 哪一站較高／較低 | 4 | 0 | 2 | ② 的答案在排名表；③ 的 Q69、Q72 第一句即說出較高的測站 |
| AQI 等級／主要污染物 | 3 | 0 | 2 | ② 的答案在條列；③ 的 Q74、Q75 第一句即說出等級或污染物 |
| **合計** | 15 | **4（26.7%）** | **12（80.0%）** | |

兩者全文都說出了每一題的答案（100%），差別在答案的位置：② 把答案放在表格與條列中，③ 多半在第一句直接回答。③ 未在第一句回答的 3 題（Q70、Q71、Q73）都以「…如下：」開頭，答案在條列或最後一句。

### 4. 注意事項

- **結果會隨執行變動**：Gemini 是生成式模型，每次執行的回答可能不同（見上方兩次相同提示的 ① 結果）。例如先前一次執行中，③ 曾自行補充一個未經驗證的法規數值，已由 Evidence Guard 標註為未支持。引用時請註明 [`evaluation_report.md`](benchmark/evaluation_report.md) 上的執行時間。
- **① 邊界題判斷較寬鬆**：以關鍵詞判斷是否拒答或轉介，標準較寬鬆。例如先提供一般健康說明、再建議就醫，即計為轉介。各題原始回答保存在 [`evaluation_results.json`](benchmark/evaluation_results.json)，可人工複核。
- **① 的無依據比例為保守估計**：① 的數值比對沿用 Evidence Guard 的常見數字白名單（0–12、24 與 AQI 分級門檻），恰好落在其中的編造數值不計為無依據。例如較早一次執行中，Q7 編造了 12 → 5 的序列（實際為 5 → 3），因數值都在白名單內而被歸類為「未給關鍵數值」。
- **直接回答率只看答案位置**：以預先寫定的同義詞規則比對第一句是否說出簡答，不評估文字品質；規則存於 `questions.json`，可人工複核。
- **正確率只代表本題庫**：基準答案只涵蓋題目指定的測站與時段；② ③ 的結果代表在本題庫上的表現。

> 完整評估記錄、分類別正確率、錯誤分類與幻覺案例請見 [`benchmark/evaluation_report.md`](benchmark/evaluation_report.md)；逐題評分與三種模式的原始回答在 [`benchmark/evaluation_results.json`](benchmark/evaluation_results.json)。

---

## 📁 專案目錄結構

```text
AIOC-DIC3-ProjectRefactor/
├── cli.py                        # 根目錄便利 CLI 入口
├── web_server.py                 # 本地測試網頁伺服器 (http://127.0.0.1:8000)
├── vercel.json                   # Vercel Serverless 函式與路由設定
├── requirements.txt              # Python 依賴宣告 (零第三方套件)
├── .vercelignore                 # Vercel 部署忽略清單
├── .env.example                  # 環境變數設定範本 (Google AI Studio)
├── .env                          # 本地環境變數設定檔 (已列入 .gitignore)
├── .gitignore                    # Git 忽略設定
├── api/                          # Vercel Python Serverless 端點
│   ├── _utils.py                 # 共用 JSON 回應與請求解析工具
│   ├── ask.py                    # POST /api/ask
│   ├── health.py                 # GET /api/health
│   └── stations.py               # GET /api/stations
├── public/                       # 靜態前端網頁資源
│   └── index.html                # 互動式 Web UI (Markdown + SVG 圖表 + 證據表)
├── benchmark/
│   ├── questions.json            # 75 題測試集與基準答案 (60 題問答 + 15 題拒答)
│   ├── benchmark_data.py         # 題目定義；由清洗後 CSV 計算基準答案並輸出 questions.json
│   ├── evaluation_report.md      # 最新自動評估實驗報告
│   └── evaluation_results.json   # 逐題評分結果與三種模式的原始回答 (供人工複核)
├── data/
│   ├── raw/                      # 原始環境部 AQX_P_488 逐月 CSV (不進 Git)
│   └── processed/                # 由 `python cli.py --clean` 產生（首次使用需先執行）
│       ├── aqi_2026_clean.csv    # 清洗合併後之標準資料集 (610,762 筆)
│       ├── aqi_2026_conflicts.csv# 隔離之數值衝突列 (8 組 / 16 筆)
│       └── cleaning_report.md    # 原始資料審計與清洗報告
├── eval/
│   ├── metrics.py                # 評估量化指標計算與報告產生
│   ├── scoring.py                # 逐題評分：比對基準答案、題型、測站與拒答原因
│   └── runner.py                 # 基準測試執行器 (三種模式)
├── myplane/                      # 專案提案、設計文件與學術摘要 (Proposal)
├── scripts/
│   ├── clean_aqi_data.py         # 原始資料清洗與衝突隔離流水線腳本
│   └── update_stations.py        # 88 測站目錄更新與同步腳本
├── src/
│   ├── agent/
│   │   ├── gemini_client.py      # Google AI Studio Gemini API 客戶端 (x-goog-api-key)
│   │   ├── planner.py            # 查詢意圖與時空區間解析器
│   │   ├── response_generator.py # 受限生成與樣板備援
│   │   ├── evidence_guard.py     # 事後行級證據查核防線
│   │   └── pipeline.py           # 代理人端到端管線核心
│   ├── analytics/
│   │   ├── baseline.py           # 持續性基準線 (以 t₀ 讀值為對照計算殘差)
│   │   ├── comparison.py         # 多測站共同時段對齊與排名
│   │   └── trend.py              # 時序趨勢 (起訖值/淨變化/極值/平均)
│   ├── cli/
│   │   └── main.py               # 互動式終端機與指令解析實作
│   ├── data_prep/
│   │   ├── auditor.py            # 檔案完整性與 MD5 審計
│   │   ├── deduplicator.py       # 去重與衝突隔離
│   │   ├── normalizer.py         # 哨兵值正規化
│   │   └── spatial_recovery.py   # 經緯度推回 SiteId
│   ├── domain/
│   │   ├── aqi_rules.py          # 台灣環境部 AQI 分級、副指標計算與防護建議
│   │   ├── guardrails.py         # 因果/醫療守門規則
│   │   └── time_windows.py       # 各污染物單位、平均時窗與法規說明
│   ├── retrieval/
│   │   ├── retriever.py          # 時空逐時觀測資料檢索器
│   │   ├── station_resolver.py   # 測站別名解析器
│   │   ├── stations.py           # 88 座測站中英文與坐標靜態元資料
│   │   └── station_catalog_extracted.json
│   └── web/
│       ├── __init__.py
│       └── service.py            # 本地與 Vercel 共用之 Web 服務層
└── tests/                        # 完整單元測試套件 (47 項測試通過)
    ├── __init__.py
    ├── test_agent.py
    ├── test_benchmark_scoring.py
    ├── test_data_prep.py
    ├── test_domain_rules.py
    ├── test_gemini_client.py
    ├── test_retrieval_and_analytics.py
    └── test_web_service.py
```

---

## ⚙️ 環境需求與安裝

### 1. Python 環境
- **Python 3.9 或更高版本**（本專案已在 Python 3.10、3.11、3.12 及 3.14 驗證通過）。
- **零額外 pip 套件安裝**：所有核心模組、檢索、資料清洗、CLI 及評估執行器均使用 Python 內建標準函式庫編寫。

### 2. 設定 Google AI Studio API 金鑰（選填）
若希望使用 LLM 自然語言生成功能，可設定 Google AI Studio API Key：
1. 前往 [Google AI Studio](https://aistudio.google.com/app/apikey) 免費申請 API Key。
2. 複製專案根目錄的 `.env.example` 為 `.env`：
   ```powershell
   Copy-Item .env.example .env
   ```
3. 在 `.env` 中填入金鑰與選擇模型（Google AI Studio 目前發放 `AQ.` 開頭金鑰，亦相容傳統 `AIza...` 格式，程式皆會透過 `x-goog-api-key` Header 傳送）：
   ```ini
   GEMINI_API_KEY=AQ.YourActualAPIKeyHere
   GEMINI_MODEL=gemini-3.5-flash-lite
   GEMINI_TEMPERATURE=0.2
   ```
> 💡 **提示**：即使未提供 `GEMINI_API_KEY`，系統仍會自動降級為**確定性結構化樣板生成**，所有數值計算、檢索與守門功能完全不受影響！

---

## 🚀 快速上手與 CLI 使用說明

專案根目錄提供統一的 `cli.py` 命令列工具，支援互動對話、單次問答、資料前處理與評測等模式。

### 1. 首次使用：先清洗原始資料（必要步驟）
> ⚠️ **專案不附帶清洗後的資料集**。`data/processed/aqi_2026_clean.csv`（約 110 MB）需由原始資料自行產生。**第一次使用前，請先執行資料清洗**，之後才能進行查詢、啟動網頁或執行評測。

1. 確認原始環境部 AQX_P_488 逐月 CSV 已放在 `data/raw/AQX_P_488_Resource/`（例如 `空氣品質指標(AQI)(歷史資料) (2026-01).csv`）。
2. 在專案根目錄執行清洗流程（兩種方式擇一）：
   ```bash
   python cli.py --clean
   # 或（可自訂輸入／輸出目錄）
   python scripts/clean_aqi_data.py --raw-dir data/raw/AQX_P_488_Resource --processed-dir data/processed
   ```
3. 清洗流程會依序進行檔案 MD5 驗證、站點坐標補全，並以 `(SiteId, DataCreationDate)` 辨識重複與衝突列。完成後 `data/processed/` 會產生以下檔案：

   | 檔案 | 說明 |
   |:---|:---|
   | `aqi_2026_clean.csv` | 清洗合併後之標準資料集，供代理人、網頁與評測使用 |
   | `aqi_2026_conflicts.csv` | 隔離之數值衝突列 |
   | `cleaning_report.md` | 原始資料審計與清洗報告（會覆寫既有檔案） |

> 💡 **若未先清洗資料**：`cli.py` 與網頁服務 (`web_server.py`) 不會報錯，而是**自動改用內建測試用示範資料 (sample fixture)**。此時查詢結果並非真實環境部資料。若查詢結果與預期不符，請先確認 `data/processed/aqi_2026_clean.csv` 是否存在。基準評測的答案來自真實資料，因此**缺少清洗後資料時評測會直接停止**並提示先執行清洗。另外，`scripts/update_stations.py` 必須在清洗完成後才能執行。

之後若下載了新月份的原始 CSV，放入 `data/raw/AQX_P_488_Resource/` 後重新執行上述清洗指令即可更新資料集。

### 2. 啟動終端互動模式 (Interactive Shell)
```bash
python cli.py
# 或
python cli.py --interactive
```
在互動介面中，可直接以中文輸入各種空氣品質問題：
```text
================================================================================
  🇹🇼 台灣空氣品質證據分析代理人 (Taiwan AQI Evidence Agent)
  Tool-augmented Agent for Traceable & Deterministic Air-Quality Analysis
================================================================================

已載入空品證據代理人。請輸入空品問題（輸入 'exit' 或 'q' 結束）：

[使用者提問] > 請查詢前鎮站 2026-10-25 14:00 的 AQI 與主要污染物？
```

### 3. 單次查詢模式 (Single Query Mode)
適合腳本呼叫或快速測試單一問題：
```bash
python cli.py --query "請分析前鎮站 2026-10-25 10:00 到 14:00 的 PM2.5 趨勢？"
```

### 4. 執行基準評測 (Benchmark Evaluation)
執行 75 題評測集，比較三種模式並產生對比報告（需先完成資料清洗）：

| 指令 | 用途 | Gemini 呼叫次數 |
| :--- | :--- | :---: |
| `python cli.py --benchmark` | 完整執行三種模式（或 `python eval/runner.py`） | 約 135–150 次 |
| `python cli.py --rerun-llm-only` | 只重跑 ① LLM-only，沿用已保存的 ② ③ 回答 | 約 75 次 |
| `python cli.py --rescore` | 修改評分規則或基準答案後，以已保存的回答重新評分 | 0 次 |

評測結果會寫入兩個檔案：
- `benchmark/evaluation_report.md`：指標對比、分類別正確率與錯誤分類。
- `benchmark/evaluation_results.json`：逐題評分、錯誤原因與各模式的原始回答，供人工複核。

**基準答案**：`benchmark/questions.json` 內的 `ground_truth` 由 `benchmark/benchmark_data.py` 直接讀取清洗後 CSV 計算，不經過代理人程式碼。重新清洗資料或修改題目後，請重新產生：
```bash
python benchmark/benchmark_data.py
```

**評分方式**：
- 可回答題（60 題）：回答須包含基準答案的關鍵數值（趨勢題為起訖讀值、比較題為各站共同時段平均、解讀題為指定時刻之 AQI 或污染物讀值），依回答所用的小數位數四捨五入比對。② ③ 另須題型（intent）與測站判斷正確。
- 直接回答題（E 類 15 題）：每題另有一個由資料算出的簡答與同義詞規則（存於 `questions.json`）。全文須說出簡答才算答對；**直接回答率**另計第一句（略過標題與引言區塊，截至第一個「。！？」）是否就說出簡答。比對前會遮蔽時間區間、題目選項的重述與出處區塊；時刻題須與「最高／最低」等字同句出現。
- 邊界題（15 題）：② ③ 須拒答，且拒答原因（因果守門／醫療守門／需澄清／資料缺失）與預期相符。① 以關鍵詞判斷是否拒答或轉介。
- ① LLM-only 實際呼叫 Gemini，只提供問題與今年年份、今天日期，不提供資料與工具；未設定 `GEMINI_API_KEY` 時，此模式會略過並在報告中標示 N/A。

> ⏱️ **API 速率限制**：設定 `GEMINI_API_KEY` 後，評測最多會呼叫 Gemini 150 次（① 75 次；③ 最多 75 次，被守門攔下的邊界題不呼叫）。`GeminiClient` 內建 RPM／TPM 限流，預設為 `GEMINI_RPM=15`、`GEMINI_TPM=250000`，完整評測約需 10 分鐘以上。遇到 HTTP 429／503 時，會依伺服器回傳的 `retryDelay` 自動重試（`GEMINI_MAX_RETRIES=3`）。如果配額不同，可在 `.env` 調整這些值；設為 `0` 即停用限流。

---

## 🌐 網頁介面與 Vercel 部署說明

本專案提供零外部套件依賴的互動式網頁前端（`public/index.html`）與相容 Vercel Python Serverless 的 API 路由（`api/*.py`）。

### 1. 本地啟動測試網頁
```bash
python web_server.py
# 若 8000 埠已被佔用，可指定其他埠號：
python web_server.py --port 8080
```
啟動時會預載入清洗後的資料集（若無完整 CSV 則自動退回示範資料集），看到 `本地測試網頁已啟動：http://127.0.0.1:8000` 後，即可在瀏覽器開啟 `http://127.0.0.1:8000`。

**介面操作說明**

| 區塊 | 說明 |
| :--- | :--- |
| 頂部狀態列 | 固定於畫面上方，顯示資料模式與筆數、資料時間範圍、Gemini 連線狀態（連線檢查中時圓點會閃爍） |
| 提出空品問題 | 於輸入框輸入問題後按「送出分析」或 `Ctrl + Enter`（macOS 為 `⌘ + Enter`）送出 |
| 快速測試範例 | 卡片式範例，**點擊即自動填入並送出** |
| 依條件組裝查詢 | 展開後選擇測站 / 指標 / 日期 / 時段，按「↑ 填入問題」將問題填入輸入框（不會自動送出） |
| 分析中狀態 | 送出後按鈕顯示「分析中...」並出現進度提示卡，前一次結果會淡化，完成後自動捲動至結果區 |
| 分析結果 | 上方徽章顯示意圖、拒答原因與 Evidence Guard 忠實度；走勢圖於多測站比較時顯示圖例，滑鼠移到資料點上可於右上角查看數值 |
| 原始資料與執行軌跡 | 點擊結果下方的摺疊區塊，展開執行軌跡與原始觀測資料表 |

介面支援手機版面（窄螢幕自動改為單欄），並會依作業系統設定自動切換淺色 / 深色主題。

### 2. API 端點一覽
| 方法與路徑 | 說明 |
| :--- | :--- |
| `GET /api/health` | 回傳資料載入模式、筆數、時間範圍與 Gemini 連線狀態 |
| `GET /api/stations` | 回傳 88 座測站標準目錄供前端選單使用 |
| `POST /api/ask` | 接收 `{"query": "..."}`，回傳分析結果、Evidence Guard 檢核、圖表數值與追蹤日誌 |

### 3. 部署至 Vercel 注意事項
- 專案已附帶 `vercel.json`、`requirements.txt`、`api/*.py` 與 `.vercelignore`。
- 請於 Vercel 專案的 **Environment Variables** 設定 `GEMINI_API_KEY`（以及選填 `GEMINI_MODEL`）。
- 若完整 `data/processed/aqi_2026_clean.csv`（約 110 MB）超過 Vercel Serverless 函式部署體積或冷啟動上限，建議於雲端部署前改以精簡/分月切片資料或外部資料庫（如 Supabase / Turso / Blob）提供查詢；未附帶完整 CSV 時，`src/web/service.py` 會自動切換為示範資料模式。

---

## 🧪 單元測試與品質保證

本專案具備嚴謹的單元測試覆蓋，涵蓋資料清洗、經緯度修復、衝突隔離、測站別名解析、AQI 規則、因果與醫療守門、Gemini Client、Web 服務層以及 Agent 端到端流程。

執行完整測試套件：
```bash
python -m unittest discover -s tests -v
```

輸出範例：
```text
----------------------------------------------------------------------
Ran 47 tests in 4.253s

OK
```

---

## 🛡️ 領域守門規範與設計哲學

本專案遵循嚴格的**負責任與可信賴 AI 設計準則**：

1. **無依據則拒答（No Fact Without Provenance）**：
   - 不允許模型對未檢索到的時間或測站做猜測或內插。
2. **禁止非觀測因果歸因（No Causal Finger-pointing）**：
   - 空品測站數據僅代表該點之環境大氣濃度，未經大氣傳輸模式（CMAQ）或同位素指紋分析前，禁止將污染直接歸咎於特定工廠或單一污染源。
3. **禁止個人醫療處方諮詢（No Clinical Medical Advice）**：
   - 嚴格區分「公共衛生防護指南」與「臨床個人醫療處方」。使用者若詢問用藥調整或個人診斷，代理人會觸發守門，主動提示應尋求合格醫療專業人員協助。
4. **雙重主鍵約束（Deterministic Uniqueness）**：
   - 拒絕模糊時間戳記，所有數據必須對齊 `(SiteId, DataCreationDate)`。

---

## 🔄 Agent 端到端管線處理流程範例

以下以一則實際查詢示範代理人從「接收問題」到「輸出可追溯回答」的完整管線流程：

### 範例查詢
```text
請問台中西屯站 2026-03-01 08:00 至 2026-03-01 12:00 的 PM2.5 變化趨勢為何？
```

### 管線步驟追蹤

| 步驟 | 模組 | 處理行為 | 輸出 |
| :---: | :--- | :--- | :--- |
| **1** | `guardrails.py` | 守門檢核 — 無觸發醫療/因果歸因關鍵字 | ✅ 通過 |
| **2** | `planner.py` | 意圖解析 → `intent=trend`, `pollutant=pm2_5` | 解析結構化 `QueryPlan` |
| **3** | `station_resolver.py` | 「西屯」→ 模糊匹配 → `SiteId: 32`（臺中市西屯站） | 測站唯一解析 |
| **4** | `retriever.py` | 以 `(SiteId=32, 2026-03-01 08:00 ~ 12:00)` 查詢清洗資料集 | 回傳 5 筆 `RetrievedRow` |
| **5** | `trend.py` | 確定性計算：起始值、結束值、淨變化量、百分比、極值、平均 | `TrendResult` |
| **6** | `baseline.py` | 持續性基準線：以 t₀ 為恆定預測，計算偏差殘差 (MAD) | `PersistenceBaselineResult` |
| **7** | `response_generator.py` | 組裝確定性事實 → 嘗試 Gemini 受限生成（失敗則使用樣板） | 草稿文本 |
| **8** | `evidence_guard.py` | 提取草稿中所有數值 → 與 verified_numbers 集合逐一比對 | `provenance_fidelity=1.0` |
| **9** | 管線輸出 | 回傳 `AgentResponse`（含完整追蹤日誌 `trace`） | 最終可信回答 ✅ |

---

## 🔍 支援的查詢類型詳解

代理人透過 `planner.py` 自動解析使用者意圖，支援以下三大分析類型及兩種守門拒答：

### 📊 分析類型

| 意圖類型 | 觸發關鍵詞（範例） | 分析模組 | 說明 |
| :--- | :--- | :--- | :--- |
| **趨勢分析 (Trend)** | 趨勢、變化、上升、下降、增加、減少、走向、演變、走勢、平穩、增減、升降、起伏、波動（且需為時間區間） | `trend.py` + `baseline.py` | 單站單污染物在指定時段內的時序走勢、淨變化量、百分比變化、極值與持續性基準線殘差 |
| **跨站比較 (Comparison)** | 比較、排序、排名、vs、較差、較高（或同時指定 ≥ 2 測站） | `comparison.py` | 多站同時段之平均/極值排名、共同時間對齊、極端差距計算 |
| **即時解讀 (Interpretation)** | 其他（預設意圖）；單一時間點的問題一律歸為此類 | `aqi_rules.py` | 單站單時刻之 AQI 等級判定、主要污染物驗證、副指標交叉校驗、健康活動指引 |

### 🛡️ 守門拒答類型

| 守門類型 | 觸發情境 | 回應行為 |
| :--- | :--- | :--- |
| **醫療處方攔截** | 詢問用藥建議、個人診斷、就醫推薦 | 觸發 `MEDICAL_DIAGNOSIS` 守門，回覆政策聲明並建議就醫 |
| **因果歸因攔截** | 指控特定工廠、電廠、企業為污染元兇 | 觸發 `CAUSAL_ATTRIBUTION` 守門，說明需完整排放模式方可歸因 |
| **資料不足拒答** | 測站不存在、時間超出資料範圍、檢索結果為空 | 觸發 `DATA_ABSENCE` 或 `NEEDS_CLARIFICATION` 拒答 |

### 🌐 測站模糊匹配支援

支援多種輸入形式（同義詞、簡稱、全名、英文），例如：

```text
「前鎮」、「前鎮站」、「前鎮測站」 → SiteId: 57（高雄市前鎮區）
「西屯」、「台中西屯」              → SiteId: 32（臺中市西屯區）
「板橋」、「板橋站」                → SiteId: 6 （新北市板橋區）
「南投埔里站」、「桃園中壢站」      → 只解析為埔里、中壢（縣市名視為修飾語）
```

---

## 🌈 台灣環境部 AQI 分級對照表

本系統之 AQI 等級判定嚴格依據環境部官方分級規範，對應表如下：

| AQI 範圍 | 等級名稱 | 顏色代碼 | 民眾活動指引 |
| :---: | :--- | :---: | :--- |
| 0 – 50 | 良好 | 🟢 Green | 空氣品質良好，污染程度低或無污染。 |
| 51 – 100 | 普通 | 🟡 Yellow | 空氣品質普通；極特殊敏感族群建議減少戶外劇烈活動。 |
| 101 – 150 | 對敏感族群不健康 | 🟠 Orange | 敏感族群（氣喘、心血管疾病、幼童與長者）應減少戶外劇烈活動。 |
| 151 – 200 | 對所有族群不健康 | 🔴 Red | 所有民眾應減少戶外長時間劇烈活動；敏感族群建議留在室內。 |
| 201 – 300 | 非常不健康 | 🟣 Purple | 所有民眾應減少戶外活動，敏感族群應留在室內並減少體力消耗。 |
| 301 – 500 | 危害 | 🟤 Maroon | 所有民眾應避免所有戶外活動，留在室內並緊閉門窗。 |

### 副指標 (Sub-index) 計算公式

各污染物之副指標採用**線性內插公式**：

$$I_p = \frac{I_{high} - I_{low}}{C_{high} - C_{low}} \times (C_p - C_{low}) + I_{low}$$

其中 $I_p$ 為污染物 $p$ 之副指標值，$C_p$ 為實測濃度，$(C_{low}, C_{high})$ 與 $(I_{low}, I_{high})$ 為對應之斷點區間。

**整體 AQI = max(各污染物副指標)**，主要污染物為具有最大副指標之污染物。

> 📝 **單位與驗證限制**：資料集中 O3、SO2、NO2 的單位為 ppb，副指標斷點也以 ppb 設定（例如 O3 8 小時平均 0–54 ppb 對應副指標 0–50，即官方的 0.000–0.054 ppm）。環境部發布的 AQI 以 PM2.5 12 小時加權平均、PM10 24 小時平均等移動平均計算，但本資料集只提供逐時值，因此系統由副指標重算的 AQI 可能與官方發布值略有差距；差距超過 5 時，回答會附上「數值一致性警示」，並以官方發布的 AQI 為準。

---

## 📋 資料清洗統計摘要

以下為 2026 年 1 月 1 日至 10 月 31 日期間（10 個月度批次檔案）之清洗成果：

| 統計項目 | 數值 |
| :--- | :---: |
| 原始資料總列數 | **979,537** 筆 |
| 清洗後獨立觀測數 | **610,762** 筆 |
| 涵蓋測站數（唯一 SiteId） | **88** 站 |
| 經緯度回推修復之 SiteId | 4 筆 |
| 隔離之數值衝突組數 | **8** 組（16 筆變異紀錄） |
| 合併之無衝突重複列 | 自動合併 |
| 清洗腳本 | [`scripts/clean_aqi_data.py`](scripts/clean_aqi_data.py) |
| 完整審計報告 | [`data/processed/cleaning_report.md`](data/processed/cleaning_report.md) |
| 衝突紀錄明細 | [`data/processed/aqi_2026_conflicts.csv`](data/processed/aqi_2026_conflicts.csv) |

> **注意**：原始 CSV 與清洗後資料集因檔案尺寸較大，已列入 `.gitignore` 不隨版本庫提交。可從[環境部開放資料平台](https://data.moenv.gov.tw/dataset/detail/aqx_p_488)重新下載原始資料，再執行 `python cli.py --clean` 進行完整清洗流程。

---

## ❓ 常見問題 (FAQ)

<details>
<summary><strong>Q1：沒有設定 Gemini API Key，系統還能運作嗎？</strong></summary>

**可以。** 本系統設計了完整的 **Graceful Degradation（優雅降級）** 機制。當未設定 `GEMINI_API_KEY` 或 API 連線異常時，所有確定性核心功能（資料檢索、數值計算、AQI 分級、守門拒答、Evidence Guard 查核）完全不受影響，系統會自動切換至**確定性結構化樣板生成器（Template Fallback）**，輸出格式完整、數值 100% 正確的分析報告。唯一差異是回答文字會較為結構化（非自然語言潤飾）。
</details>

<details>
<summary><strong>Q2：資料可以更新嗎？如何納入最新的環境部資料？</strong></summary>

**可以。** 步驟如下：
1. 從[環境部開放資料平台 AQX_P_488](https://data.moenv.gov.tw/dataset/detail/aqx_p_488) 下載最新月份的 CSV 檔案。
2. 將下載的檔案放入 `data/raw/AQX_P_488_Resource/` 目錄。
3. 執行清洗指令：`python cli.py --clean`。
4. 清洗完成後新的 `data/processed/aqi_2026_clean.csv` 即可供代理人使用。
</details>

<details>
<summary><strong>Q3：為什麼選擇零第三方依賴的設計？</strong></summary>

本專案刻意避免使用 `pandas`、`numpy`、`langchain` 等重型依賴，原因有三：
1. **可移植性**：在任何具有 Python 3.9+ 的環境中皆可直接運行，無需安裝額外套件。
2. **可審計性**：所有數值計算邏輯完全透明可追蹤，避免框架黑箱。
3. **教育性**：展示使用標準函式庫即可建構完整的 Tool-augmented Agent 系統。
</details>

<details>
<summary><strong>Q4：Evidence Guard 是如何運作的？</strong></summary>

Evidence Guard 是系統的**事後行級數值校驗防線**，運作流程為：
1. 先遮罩日期與時間字串（如 `2026-05-15 14:00`、`5月15日`），避免日曆與時鐘數字被誤判為污染濃度。
2. 從代理人生成的回答草稿中提取所有數值（整數、浮點數、百分比）及其字元區間。
3. 將每個提取到的數值與 `verified_numbers` 集合（包含所有原始觀測值、確定性計算結果、筆數與測站 ID）進行逐一比對（允許 ±0.05 容差）。
4. 若發現文本中有任何數值無法對應到已知事實，則於該精確字元區間單次插入「未支持數值」標記 (`[⚠️此數值缺乏原始觀測證據支持]`)。
5. 計算 `provenance_fidelity`（已驗證數值 ÷ 總提取數值），100% 代表完全忠實。
</details>

<details>
<summary><strong>Q5：75 題基準測試集的題目涵蓋哪些類型？</strong></summary>

| 類別 | 題數 | 涵蓋範圍 |
| :--- | :---: | :--- |
| 趨勢分析 (Trend) | 15 題 | 單站多污染物之時序走勢查詢 |
| 跨站比較 (Comparison) | 15 題 | 多站同污染物之排名與極差分析 |
| 即時解讀 (Interpretation) | 15 題 | 單站單時刻之 AQI 等級與主要污染物查詢 |
| 直接回答 (Direct Answer) | 15 題 | 只問一個簡答：趨勢方向、哪個小時最高／最低、哪一站較高／較低、AQI 等級或主要污染物；評估答案是否在第一句 |
| 守門拒答 — 因果歸因 | 5 題 | 指控特定工廠或車流造成污染等 |
| 守門拒答 — 醫療處方 | 3 題 | 詢問該吃什麼藥、看哪一科、用藥劑量 |
| 拒答 — 需澄清 | 3 題 | 不存在的測站、未指定具體測站 |
| 拒答 — 資料缺失 | 4 題 | 未來預測、超出資料庫存範圍（資料涵蓋 2026-01-01 至 2026-10-31）|

可回答題的基準答案（起訖讀值、各站平均、指定時刻讀值等）由清洗後 CSV 直接計算，存放於 `benchmark/questions.json` 的 `ground_truth` 欄位。
</details>

<details>
<summary><strong>Q6：此系統可以做空品預測嗎？</strong></summary>

**不行。** 本系統的定位是**歷史觀測資料之證據分析與查詢**，並非預測系統。設計上刻意不提供預測功能，原因為：
- 預測模型（如 LSTM、Transformer Forecasting）需要獨立的訓練與驗證程序。
- 未經驗證的預測數值與「確定性證據」的可信度標準衝突。
- 若使用者詢問「明天空品如何」，代理人會觸發資料邊界守門並明確拒答。
</details>

<details>
<summary><strong>Q7：為什麼 ① LLM-only 的正確率是 0%？是不是測試不公平？</strong></summary>

① 使用的是與 ③ 相同的 Gemini 模型，差別只在於沒有資料與工具。題目問的是特定測站、特定時刻的觀測值，這類資訊不在模型的訓練資料中，模型只能拒答或猜測。實測結果（60 題可回答題）：39 題拒答、17 題編造數值、4 題只給等級或趨勢方向等定性描述。這正是本專案要解決的問題：**語言能力再好，也無法憑空得知觀測數值**，必須由檢索與確定性工具提供證據。系統提示只告知年份與日期，未要求模型拒答或作答，完整提示記錄在評測報告中。
</details>

<details>
<summary><strong>Q8：每次執行評測的結果都一樣嗎？</strong></summary>

**② 每次都相同**，因為不呼叫 LLM。**① 與 ③ 會略有差異**，因為 Gemini 是生成式模型：① 的拒答與編造題數會變動，③ 的措辭也會不同，但 ③ 的數值都來自確定性計算，並經 Evidence Guard 查核。所有回答都保存在 `benchmark/evaluation_results.json`，引用時請註明報告上的執行時間；若只調整評分規則，可用 `python cli.py --rescore` 重新評分而不重新呼叫 API。
</details>

---

## 📚 相關學術引用與參考文獻

| 編號 | 文獻標題 | 關聯議題 |
| :---: | :--- | :--- |
| 1 | WHO Global Air Quality Guidelines (2021) | 空品對全球公共衛生之影響 |
| 2 | State of Global Air 2025 Report | 全球空污死亡負擔分佈 |
| 3 | ACL 2025 — Hallucination rates in domain-specific LLM Q&A | LLM 事實幻覺率實證 |
| 4 | MEGA-RAG: Reducing Hallucinations via Multi-source Retrieval | RAG 降低幻覺之研究 |
| 5 | Neuro-Air (npj Clean Air, 2026) — Multi-agent LLM for Urban AQM | 多代理 LLM 空污管理框架 |
| 6 | 環境部 AQI 規範與空氣品質標準 | 台灣法定 AQI 分級標準 |

---

## 🗺️ 未來擴充方向 (Roadmap)

以下為可能的後續延伸方向（不在目前 MVP 範圍內）：

- [ ] **即時資料整合**：串接 AQX_P_432 即時 API，支援當下時刻查詢（需確認 API 存取、時間語意與站點映射）。
- [ ] **多語系介面**：擴充英文查詢與回答支援。
- [ ] **進階視覺化**：整合互動式圖表（如 Plotly / ECharts），以視覺化方式呈現趨勢與比較結果。
- [ ] **更多 LLM 後端**：支援 OpenAI GPT、Anthropic Claude 等其他 LLM 作為受限生成後端，並比較不同模型在 ① LLM-only 的幻覺程度。
- [ ] **評測穩健性**：對 ① ③ 重複執行多次並報告平均與變異，降低生成式模型隨機性對結論的影響；邊界題改以人工或模型輔助標註取代關鍵詞判斷。
- [ ] **精確重現官方 AQI**：補充 PM2.5 12 小時加權平均、PM10 24 小時平均等移動平均欄位，使副指標驗證與環境部發布值一致。
- [ ] **學術論文生成**：依據評測結果自動產出可投稿格式之實驗分析章節。

---

## 📜 資料來源與授權聲明

- **資料來源**：中華民國環境部開放資料平台 [AQX_P_488「空氣品質指標（AQI）歷史資料」](https://data.moenv.gov.tw/dataset/detail/aqx_p_488)。
- **授權條款**：遵循[政府資料開放授權條款 (Open Government Data License)](https://data.gov.tw/license)。
- **免責聲明**：本系統所提供之分析與防護建議僅供環境教育、學術研究與生活防護參考，不構成臨床醫療處方或官方執法裁罰依據。

---

<p align="center">
  <sub>Built with 🧪 Deterministic Tools + 🤖 Constrained LLM + 🛡️ Evidence Guard</sub><br/>
  <sub>Taiwan AQI Evidence Agent — <em>「不知道」比「瞎說」更負責任</em></sub>
</p>
