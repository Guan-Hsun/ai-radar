const state = {
  data: null,
  category: "all",
  tag: "all",
  query: "",
  sort: "latest",
  reportType: "all",
  selectedReportId: null,
};

const CAT_META = {
  google_ai_pro: { label: "Google AI Pro", dot: "dot-google" },
  claude_pro: { label: "Claude Pro", dot: "dot-claude" },
  ai_industry: { label: "AI 圈重大資訊", dot: "dot-industry" },
};

function escapeHtml(str = "") {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatDateShort(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function renderSimpleMarkdown(md = "") {
  const cleaned = md.replace(/^---[\s\S]*?---\s*/, "");
  const lines = cleaned.split(/\r?\n/);
  const out = [];
  let inList = false;

  const inlineFormat = (txt) =>
    escapeHtml(txt)
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
      continue;
    }
    if (line.startsWith("- ")) {
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      out.push(`<li>${inlineFormat(line.slice(2))}</li>`);
      continue;
    }
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
    if (line.startsWith("### ")) out.push(`<h3>${inlineFormat(line.slice(4))}</h3>`);
    else if (line.startsWith("## ")) out.push(`<h2>${inlineFormat(line.slice(3))}</h2>`);
    else if (line.startsWith("# ")) out.push(`<h1>${inlineFormat(line.slice(2))}</h1>`);
    else if (line.startsWith("> ")) out.push(`<blockquote>${inlineFormat(line.slice(2))}</blockquote>`);
    else out.push(`<p>${inlineFormat(line)}</p>`);
  }
  if (inList) out.push("</ul>");
  return out.join("\n");
}

const articleCache = new Map();

function openArticleReader(itemId) {
  if (!state.data) return;
  const item = state.data.items.find((it) => it.id === itemId);
  if (!item) return;

  const backdrop = document.getElementById("reader-backdrop");
  const metaEl = document.getElementById("drawer-meta");
  const titleEl = document.getElementById("drawer-title");
  const origTitleEl = document.getElementById("drawer-orig-title");
  const tagsEl = document.getElementById("drawer-tags");
  const bodyEl = document.getElementById("drawer-body");
  const origLink = document.getElementById("drawer-orig-link");
  const origLinkBottom = document.getElementById("drawer-orig-link-bottom");

  const meta = CAT_META[item.category] || { label: item.category, dot: "dot-industry" };
  const titleZh = item.title_zh || item.title;

  metaEl.innerHTML = `
    <span class="hl-cat"><span class="dot ${meta.dot}"></span>${meta.label}</span>
    <span>·</span>
    <span>${escapeHtml(item.source_name)}</span>
    <span>·</span>
    <span class="mono-meta">${formatDateShort(item.published_at)}</span>
  `;
  titleEl.textContent = titleZh;
  origTitleEl.textContent = item.title && titleZh !== item.title ? `原文標題：${item.title}` : "";
  origTitleEl.style.display = origTitleEl.textContent ? "block" : "none";
  tagsEl.innerHTML = (item.tags || []).map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join("");

  origLink.href = item.url;
  origLinkBottom.href = item.url;

  backdrop.hidden = false;
  document.body.style.overflow = "hidden";

  const renderBody = (contentZh, isFull) => {
    const text = (contentZh || item.summary || "").trim();
    const paras = text
      .split(/\n{2,}/)
      .map((p) => p.trim())
      .filter(Boolean);
    const htmlParas = paras.length
      ? paras.map((p) => `<p>${escapeHtml(p)}</p>`).join("")
      : `<p>此項目暫無詳細內文，請點擊上方「前往原文」查看。</p>`;
    const note = isFull
      ? `<div class="drawer-note">以上為系統自動整理的繁體中文閱讀版；若需查看原始圖片、程式碼區塊或完整互動內容，請點擊「前往原文」。</div>`
      : `<div class="drawer-note">此篇為摘要預覽（來源僅提供簡短摘要或為歷史項目）；點擊「前往原文」可直接閱讀原站完整內容。</div>`;
    bodyEl.innerHTML = htmlParas + note;
  };

  if (!item.has_article) {
    renderBody(item.summary, false);
    return;
  }

  if (articleCache.has(item.id)) {
    renderBody(articleCache.get(item.id).content_zh, true);
    return;
  }

  bodyEl.innerHTML = `<p class="mono-meta">載入繁體中文內文中…</p>`;
  fetch(`data/articles/${encodeURIComponent(item.id)}.json`)
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
    .then((doc) => {
      articleCache.set(item.id, doc);
      renderBody(doc.content_zh, true);
    })
    .catch(() => {
      renderBody(item.summary, false);
    });
}

function closeArticleReader() {
  const backdrop = document.getElementById("reader-backdrop");
  if (!backdrop.hidden) {
    backdrop.hidden = true;
    document.body.style.overflow = "";
  }
}

function renderHighlights() {
  const section = document.getElementById("highlights-section");
  const grid = document.getElementById("highlights-grid");
  if (!state.data) return;

  // Hide highlights when searching so results stay focused
  if (state.query || state.tag !== "all") {
    section.style.display = "none";
    return;
  }
  section.style.display = "block";

  let pool = state.data.items.slice();
  if (state.category !== "all") {
    pool = pool.filter((it) => it.category === state.category);
  }
  pool.sort((a, b) => b.score - a.score || (b.published_at || "").localeCompare(a.published_at || ""));

  // Pick top 3 (if viewing all, try to feature 1 from each category first)
  let top = [];
  if (state.category === "all") {
    for (const cat of ["google_ai_pro", "claude_pro", "ai_industry"]) {
      const match = pool.find((it) => it.category === cat);
      if (match) top.push(match);
    }
  }
  for (const it of pool) {
    if (top.length >= 3) break;
    if (!top.some((x) => x.id === it.id)) top.push(it);
  }

  grid.innerHTML = top
    .map((it) => {
      const meta = CAT_META[it.category] || { label: it.category, dot: "dot-industry" };
      const title = it.title_zh || it.title;
      return `
      <article class="highlight-card">
        <div>
          <div class="hl-meta">
            <span class="hl-cat"><span class="dot ${meta.dot}"></span>${meta.label}</span>
            <span class="mono-meta">${formatDateShort(it.published_at).slice(5, 10)}</span>
          </div>
          <h2 class="hl-title">
            <button type="button" class="reader-trigger" data-open-id="${escapeHtml(it.id)}">${escapeHtml(title)}</button>
          </h2>
          <p class="hl-summary">${escapeHtml(it.summary || "")}</p>
        </div>
      </article>
    `;
    })
    .join("");
}

function renderFeed() {
  const container = document.getElementById("feed-list");
  const countEl = document.getElementById("result-count");
  if (!state.data) return;

  renderHighlights();

  let items = state.data.items.slice();
  if (state.category !== "all") {
    items = items.filter((it) => it.category === state.category);
  }
  if (state.tag !== "all") {
    items = items.filter((it) => (it.tags || []).includes(state.tag));
  }
  if (state.query) {
    const q = state.query.toLowerCase();
    items = items.filter(
      (it) =>
        (it.title_zh || "").toLowerCase().includes(q) ||
        (it.title || "").toLowerCase().includes(q) ||
        (it.summary || "").toLowerCase().includes(q) ||
        (it.source_name || "").toLowerCase().includes(q)
    );
  }

  if (state.sort === "score") {
    items.sort((a, b) => b.score - a.score || (b.published_at || "").localeCompare(a.published_at || ""));
  } else {
    items.sort((a, b) => (b.published_at || "").localeCompare(a.published_at || "") || b.score - a.score);
  }

  countEl.textContent = `${items.length} 則紀錄`;

  if (!items.length) {
    container.innerHTML = `<div class="empty-state">找不到符合條件的更新項目。</div>`;
    return;
  }

  container.innerHTML = items
    .map((it) => {
      const meta = CAT_META[it.category] || { label: it.category, dot: "dot-industry" };
      const titleZh = it.title_zh || it.title;
      const showOrig = it.title && titleZh !== it.title;
      return `
      <article class="stream-row">
        <div class="stream-aside">
          <span class="stream-date">${formatDateShort(it.published_at)}</span>
          <span class="stream-cat"><span class="dot ${meta.dot}"></span>${meta.label}</span>
          <span class="stream-source">${escapeHtml(it.source_name)}</span>
        </div>
        <div class="stream-body">
          <h3 class="stream-title">
            <button type="button" class="reader-trigger" data-open-id="${escapeHtml(it.id)}">
              ${escapeHtml(titleZh)}
            </button>
          </h3>
          ${showOrig ? `<p class="orig-title">${escapeHtml(it.title)}</p>` : ""}
          ${it.summary ? `<p class="stream-summary">${escapeHtml(it.summary)}</p>` : ""}
          <div class="stream-tags">
            ${it.has_article ? `<span class="tag tag-reader">繁中閱讀</span>` : ""}
            ${(it.tags || []).map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join("")}
            <a class="orig-inline-link" href="${escapeHtml(it.url)}" target="_blank" rel="noopener">原文 ↗</a>
            <span class="score-inline">權重 ${it.score}</span>
          </div>
        </div>
      </article>
    `;
    })
    .join("");
}

function renderReports() {
  const listEl = document.getElementById("report-list");
  const titleEl = document.getElementById("report-title");
  const kickerEl = document.getElementById("report-kicker");
  const contentEl = document.getElementById("report-content");
  if (!state.data) return;

  let reports = state.data.reports || [];
  if (state.reportType !== "all") {
    reports = reports.filter((r) => r.type === state.reportType);
  }

  if (!reports.length) {
    listEl.innerHTML = `<div class="empty-state">尚無報告</div>`;
    titleEl.textContent = "尚無報告";
    contentEl.innerHTML = "";
    return;
  }

  if (!reports.some((r) => r.id === state.selectedReportId)) {
    state.selectedReportId = reports[0].id;
  }

  listEl.innerHTML = reports
    .map(
      (r) => `
    <button class="report-nav-item ${r.id === state.selectedReportId ? "active" : ""}" data-rid="${escapeHtml(r.id)}">
      <div>${r.type === "daily" ? "每日快訊" : "每週總整理"} · ${escapeHtml(r.date)}</div>
      <small>${escapeHtml(r.filename)}</small>
    </button>
  `
    )
    .join("");

  listEl.querySelectorAll(".report-nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedReportId = btn.dataset.rid;
      renderReports();
    });
  });

  const active = reports.find((r) => r.id === state.selectedReportId);
  if (active) {
    kickerEl.textContent = active.type === "daily" ? "DAILY BRIEFING" : "WEEKLY DIGEST";
    titleEl.textContent = active.title.replace(/^[^\u4e00-\u9fffA-Za-z0-9]+/, "").trim();
    contentEl.innerHTML = renderSimpleMarkdown(active.markdown);
  }
}

function renderSources() {
  const metaEl = document.getElementById("system-meta");
  const listEl = document.getElementById("sources-list");
  if (!state.data) return;

  metaEl.innerHTML = `
    <div>翻譯與摘要引擎：<strong>${escapeHtml(state.data.summarizer_mode)}</strong></div>
    <div>最後更新：<strong>${formatDateShort(state.data.generated_at)}</strong></div>
    <div>Notion 同步：<strong>${escapeHtml(state.data.notion_status)}</strong></div>
  `;

  listEl.innerHTML = (state.data.sources || [])
    .map((s) => {
      const meta = CAT_META[s.category] || { label: s.category, dot: "dot-industry" };
      return `
      <div class="source-row">
        <div>
          <strong>${escapeHtml(s.name)}</strong>
          ${s.error ? `<div class="status-err">${escapeHtml(s.error)}</div>` : ""}
        </div>
        <div class="stream-cat"><span class="dot ${meta.dot}"></span>${meta.label}</div>
        <div class="${s.status === "ok" ? "status-ok" : "status-err"}">
          ${s.status === "ok" ? `OK · ${s.fetched} 則` : "ERROR"}
        </div>
      </div>
    `;
    })
    .join("");
}

function bindEvents() {
  document.querySelectorAll(".nav-link").forEach((link) => {
    link.addEventListener("click", () => {
      const target = link.dataset.view;
      document.querySelectorAll(".nav-link").forEach((l) => l.classList.toggle("active", l === link));
      document.querySelectorAll(".view-panel").forEach((p) => p.classList.toggle("active", p.id === `view-${target}`));
    });
  });

  document.getElementById("brand-home").addEventListener("click", (e) => {
    e.preventDefault();
    document.querySelector('.nav-link[data-view="feed"]').click();
  });

  document.querySelectorAll(".cat-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.category = tab.dataset.cat;
      document.querySelectorAll(".cat-tab").forEach((t) => t.classList.toggle("active", t === tab));
      renderFeed();
    });
  });

  document.getElementById("search-input").addEventListener("input", (e) => {
    state.query = e.target.value.trim();
    renderFeed();
  });

  document.getElementById("tag-select").addEventListener("change", (e) => {
    state.tag = e.target.value;
    renderFeed();
  });

  document.getElementById("sort-select").addEventListener("change", (e) => {
    state.sort = e.target.value;
    renderFeed();
  });

  document.querySelectorAll("[data-rtype]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.reportType = btn.dataset.rtype;
      document.querySelectorAll("[data-rtype]").forEach((b) => b.classList.toggle("active", b === btn));
      renderReports();
    });
  });

  document.getElementById("copy-md-btn").addEventListener("click", async () => {
    const active = (state.data?.reports || []).find((r) => r.id === state.selectedReportId);
    if (!active) return;
    await navigator.clipboard.writeText(active.markdown);
    const btn = document.getElementById("copy-md-btn");
    const old = btn.textContent;
    btn.textContent = "已複製";
    setTimeout(() => (btn.textContent = old), 1800);
  });

  document.getElementById("download-md-btn").addEventListener("click", () => {
    const active = (state.data?.reports || []).find((r) => r.id === state.selectedReportId);
    if (!active) return;
    const blob = new Blob([active.markdown], { type: "text/markdown;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = active.filename;
    a.click();
    URL.revokeObjectURL(a.href);
  });

  const themeBtn = document.getElementById("theme-toggle");
  themeBtn.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    const next = cur === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    themeBtn.textContent = next === "light" ? "深色" : "淺色";
  });

  // Delegated click handler for opening in-app Traditional Chinese article reader
  document.addEventListener("click", (e) => {
    const trigger = e.target.closest("[data-open-id]");
    if (trigger) {
      openArticleReader(trigger.dataset.openId);
    }
  });

  document.getElementById("drawer-close").addEventListener("click", closeArticleReader);
  document.getElementById("reader-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "reader-backdrop") closeArticleReader();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeArticleReader();
  });
}

async function init() {
  bindEvents();
  try {
    const res = await fetch("data/dashboard.json?t=" + Date.now());
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.data = await res.json();

    document.getElementById("last-updated").textContent = formatDateShort(state.data.generated_at);
    document.getElementById("stat-total").textContent = state.data.stats.total;
    document.getElementById("stat-google").textContent = state.data.stats.google_ai_pro;
    document.getElementById("stat-claude").textContent = state.data.stats.claude_pro;
    document.getElementById("stat-industry").textContent = state.data.stats.ai_industry;

    renderFeed();
    renderReports();
    renderSources();
  } catch (err) {
    document.getElementById("feed-list").innerHTML = `
      <div class="empty-state">尚未載入資料（${escapeHtml(err.message)}）。</div>
    `;
  }
}

init();
