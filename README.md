# 📡 AI Radar — Google AI Pro & Claude Pro 更新雷達

全自動追蹤 **Google AI Pro**、**Claude Pro** 細部功能異動與 **AI 圈重大資訊**，零外部 Python 套件依賴、免費透過 GitHub Actions 雲端排程執行，同時產出：

1. **個人網頁儀表板**（GitHub Pages，手機/電腦隨時分類篩選與搜尋歷史）
2. **每日快訊 + 每週總整理 Markdown 報告**（`reports/daily/`、`reports/weekly/`）
3. **Notion 自動同步**（將每日/每週彙報自動建立成 Notion 頁面）

---

## 本機快速測試

```bash
# 執行抓取 + 產出今日快訊與本週總整理
python src/main.py --mode both

# 啟動本機預覽伺服器（打開 http://localhost:8000）
python -m http.server 8000 --directory docs
```

---

## 雲端免開機部署（GitHub Actions + GitHub Pages）

1. 在 GitHub 建立一個新 Repository（例如 `ai-radar`），把此資料夾推上去。
2. 前往 Repo 的 **Settings → Pages**：
   - **Source** 選擇 `Deploy from a branch`
   - **Branch** 選擇 `main`，資料夾選擇 `/docs` → 儲存。
3. 前往 Repo 的 **Settings → Actions → General → Workflow permissions**：
   - 勾選 `Read and write permissions` → 儲存。
4. 系統即會在**每天台北時間 08:00** 自動更新日報、**每週日 20:00** 自動更新週報，你也可以在 **Actions** 頁籤隨時手動一鍵觸發。

---

## 串接 Notion 自動同步

1. 前往 [Notion Integrations](https://www.notion.so/profile/integrations) 建立一個新的 Internal Integration，複製 **Internal Integration Secret**（`ntn_...`）。
2. 在你的 Notion 建立一個 Database（或任意父頁面），點擊右上角 `...` → **Connections** → 加入剛剛建立的 Integration。
3. 取得該 Database 的 ID（網址中 `notion.so/` 後面、問號 `?v=` 前面的 32 碼英數）。
4. 到 GitHub Repo 的 **Settings → Secrets and variables → Actions → New repository secret** 新增：
   - `NOTION_TOKEN`：貼上你的 Integration Secret
   - `NOTION_DATABASE_ID`：貼上你的 Database ID（若想直接建在某個頁面底下，也可改設 `NOTION_PARENT_PAGE_ID`）

完成後，每次 GitHub Actions 執行完就會自動在你的 Notion 建好排版完整的日報 / 週報頁面！

---

## 未來選配：升級 AI 深度繁中摘要

系統預設使用**免 API Key 的規則整理引擎**。未來若想升級成 AI 繁體中文深度摘要，只需在 GitHub Secrets 新增：
- `GEMINI_API_KEY`

系統會自動偵測並切換為 Gemini 摘要模式，無需修改任何程式碼。
