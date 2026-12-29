/* Too Radar — Client Controller (Multi-topic, Interactive Chart, Filtering, Archive) */

(() => {
  "use strict";

  const state = {
    manifest: null,
    topicId: null,
    selectedDate: "latest",
    snapshot: null,
    category: "all",
    sentiment: "all",
    search: "",
    activeKeyword: "",
    theme: "light",
    marketColor: "cn", // "cn" = 红涨绿跌, "hk" = 绿涨红跌
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatSigned(val, suffix = "%", decimals = 2) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "--";
    const num = Number(val);
    const sign = num > 0 ? "+" : "";
    return `${sign}${num.toFixed(decimals)}${suffix}`;
  }

  function toneClass(val) {
    if (val === null || val === undefined || Number(val) === 0) return "tone-flat";
    return Number(val) > 0 ? "tone-up" : "tone-down";
  }

  function textToneClass(val) {
    if (val === null || val === undefined || Number(val) === 0) return "";
    return Number(val) > 0 ? "text-up" : "text-down";
  }

  /* Preferences (Theme + CN/HK Color Convention) */
  function initPreferences() {
    const savedTheme = localStorage.getItem("too_radar_theme");
    const prefersDark =
      window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    state.theme = savedTheme || (prefersDark ? "dark" : "light");

    const savedColor = localStorage.getItem("too_radar_market_color");
    state.marketColor = savedColor || "cn";

    applyPreferences();

    $("theme-btn").addEventListener("click", () => {
      state.theme = state.theme === "dark" ? "light" : "dark";
      localStorage.setItem("too_radar_theme", state.theme);
      applyPreferences();
    });

    $("color-mode-btn").addEventListener("click", () => {
      state.marketColor = state.marketColor === "cn" ? "hk" : "cn";
      localStorage.setItem("too_radar_market_color", state.marketColor);
      applyPreferences();
    });
  }

  function applyPreferences() {
    document.documentElement.setAttribute("data-theme", state.theme);
    document.documentElement.setAttribute("data-market-color", state.marketColor);
    $("color-mode-btn").textContent = state.marketColor === "cn" ? "红涨绿跌" : "绿涨红跌";
    $("theme-icon").textContent = state.theme === "dark" ? "☀" : "☾";
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute("content", state.theme === "dark" ? "#0B0F14" : "#F6F4EF");
    }
  }

  /* Data Fetching */
  async function fetchJson(path) {
    const cacheBust = `t=${Math.floor(Date.now() / 60000)}`;
    const sep = path.includes("?") ? "&" : "?";
    const resp = await fetch(`${path}${sep}${cacheBust}`);
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status} loading ${path}`);
    }
    return resp.json();
  }

  function readTopicFromHash(manifest) {
    const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const requested = params.get("topic");
    const validIds = (manifest.topics || []).map((t) => t.id);
    if (requested === "overview") return "overview";
    if (requested && validIds.includes(requested)) return requested;
    const def = manifest.site?.default_topic;
    if (def === "overview" && validIds.length > 1) return "overview";
    if (def && validIds.includes(def)) return def;
    return validIds.length > 1 ? "overview" : validIds[0] || null;
  }

  function navigateTo(nextId) {
    if (!nextId) return;
    state.topicId = nextId;
    state.selectedDate = "latest";
    resetFilters();
    window.location.hash = `topic=${encodeURIComponent(nextId)}`;
    loadCurrentView();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  /* Render Top Topic Tabs (Overview + all stocks) */
  function renderTopicTabs() {
    const container = $("topic-tabs");
    const topics = state.manifest?.topics || [];
    const overviewBtn =
      topics.length > 1
        ? `<button type="button" class="topic-tab ${state.topicId === "overview" ? "active" : ""}" data-topic="overview"><span>全景总览</span></button>`
        : "";

    const topicBtns = topics
      .map((t) => {
        const active = t.id === state.topicId ? "active" : "";
        const delta =
          t.change_pct !== null && t.change_pct !== undefined
            ? `<span class="tab-delta ${textToneClass(t.change_pct)}">${formatSigned(t.change_pct)}</span>`
            : "";
        return `
          <button type="button" class="topic-tab ${active}" data-topic="${escapeHtml(t.id)}">
            <span>${escapeHtml(t.short_name || t.name)}</span>
            ${delta}
          </button>
        `;
      })
      .join("");

    container.innerHTML = overviewBtn + topicBtns;
    container.querySelectorAll(".topic-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextId = btn.dataset.topic;
        if (nextId && nextId !== state.topicId) {
          navigateTo(nextId);
        }
      });
    });

    const activeBtn = container.querySelector(".topic-tab.active");
    if (activeBtn && typeof activeBtn.scrollIntoView === "function") {
      activeBtn.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
    }
  }

  /* V3: Render Multi-Stock Portfolio Overview */
  function renderOverview() {
    const manifest = state.manifest || {};
    const site = manifest.site || {};
    const topics = manifest.topics || [];
    const benchmarks = manifest.benchmarks || [];

    document.documentElement.style.setProperty("--accent", "#d94e28");
    document.title = `全景总览 · ${site.name || "Too Radar"}`;
    $("topic-title").textContent = "港股自选雷达全景";
    $("topic-subtitle").textContent = `每日自动聚合 ${topics.length} 只港股行情、南向北水、回购、披露易公告与 AI 投研简报`;
    $("updated-badge").textContent = `更新于 ${manifest.updated_at || "--"}`;
    $("archive-badge").hidden = true;
    $("warning-banner").hidden = true;

    $("overview-view").hidden = false;
    $("detail-view").hidden = true;
    $("date-select").closest(".select-wrap").hidden = true;

    // Benchmarks Strip
    $("overview-benchmarks").innerHTML = benchmarks
      .map(
        (b) => `
        <div class="ov-bench-card">
          <div class="ov-bench-left">
            <div class="ov-bench-name">${escapeHtml(b.name)}</div>
            <div class="ov-bench-sub mono">近 5 日 ${formatSigned(b.return_5d_pct)}</div>
          </div>
          <div class="ov-bench-right">
            <div class="ov-bench-price mono">${b.price ? Number(b.price).toFixed(1) : "--"}</div>
            <div class="ov-bench-chg mono ${textToneClass(b.change_pct)}">${formatSigned(b.change_pct)}</div>
          </div>
        </div>
      `
      )
      .join("");

    // Stock Radar Cards
    $("overview-grid").innerHTML = topics
      .map((t) => {
        const roleTag = t.role ? `<span class="ov-role-tag">${escapeHtml(t.role)}</span>` : "";
        const sbText =
          t.southbound_5d_yi !== null && t.southbound_5d_yi !== undefined
            ? `${formatSigned(t.southbound_5d_yi, "亿", 2)}`
            : "非港股通";
        const sbCls =
          t.southbound_5d_yi !== null && t.southbound_5d_yi !== undefined
            ? textToneClass(t.southbound_5d_yi)
            : "";
        const sbSub =
          t.southbound_ratio_pct !== null && t.southbound_ratio_pct !== undefined
            ? `占比 ${Number(t.southbound_ratio_pct).toFixed(2)}%`
            : "二次上市";

        const bbVal = t.buybacks_30d_count
          ? `${t.buybacks_30d_count} 次 · ${Number(t.buybacks_30d_yi).toFixed(1)}亿`
          : "近期无回购";

        const peVal = t.pe_ttm ? `${Number(t.pe_ttm).toFixed(1)}x` : "--";
        const turnVal = t.turnover_yi ? `${Number(t.turnover_yi).toFixed(1)}亿` : "--";

        const aiBlock = t.ai_headline
          ? `
            <div class="ov-ai-line">
              <span class="ov-ai-badge">${escapeHtml(t.ai_stance || "AI")}</span>
              <span>${escapeHtml(t.ai_headline)}</span>
            </div>
          `
          : t.hot_keywords && t.hot_keywords.length
          ? `
            <div class="ov-ai-line">
              <span class="ov-ai-badge">热词</span>
              <span>${escapeHtml(t.hot_keywords.join(" · "))}</span>
            </div>
          `
          : "";

        const filingTxt = t.latest_filing
          ? `公告 ${t.latest_filing.date} · ${t.latest_filing.title}`
          : "点击进入查看最新公告与财经资讯流";

        return `
          <button type="button" class="ov-stock-card" data-open-topic="${escapeHtml(t.id)}">
            <div class="ov-card-head">
              <div class="ov-title-group">
                <span class="ov-stock-name">${escapeHtml(t.name)}</span>
                <span class="mono symbol-code" style="color:${escapeHtml(t.accent || "#e05a2b")}">${escapeHtml(t.display_symbol || "")}</span>
                ${roleTag}
              </div>
              <span class="heat-pill level-${escapeHtml(t.heat_level || "normal")}">热度 ${t.heat_score ?? "--"}</span>
            </div>

            <div class="ov-price-row">
              <div class="ov-price-left">
                <span class="ov-price mono">${t.price !== null && t.price !== undefined ? Number(t.price).toFixed(2) : "--"}</span>
                <span class="mono change-pill ${toneClass(t.change_pct)}">${formatSigned(t.change_pct)}</span>
              </div>
              <div class="ov-price-right mono">
                <span>5日 <strong class="${textToneClass(t.returns_5d_pct)}">${formatSigned(t.returns_5d_pct)}</strong></span>
                <span>恒科α <strong class="${textToneClass(t.alpha_hstech_1d_pct)}">${formatSigned(t.alpha_hstech_1d_pct)}</strong></span>
              </div>
            </div>

            <div class="ov-mini-metrics">
              <div class="ov-mini-box">
                <span class="ov-mini-label">北水近 5 日</span>
                <span class="ov-mini-val mono ${sbCls}">${escapeHtml(sbText)}</span>
                <span class="sb-sub mono">${escapeHtml(sbSub)}</span>
              </div>
              <div class="ov-mini-box">
                <span class="ov-mini-label">30 日回购</span>
                <span class="ov-mini-val mono">${escapeHtml(bbVal)}</span>
                <span class="sb-sub mono">${t.buybacks_vs_price_pct !== null && t.buybacks_vs_price_pct !== undefined ? `现价${t.buybacks_vs_price_pct >= 0 ? "+" : ""}${Number(t.buybacks_vs_price_pct).toFixed(1)}%` : "港股通/公告"}</span>
              </div>
              <div class="ov-mini-box">
                <span class="ov-mini-label">PE / 成交额</span>
                <span class="ov-mini-val mono">${escapeHtml(peVal)}</span>
                <span class="sb-sub mono">${escapeHtml(turnVal)}</span>
              </div>
            </div>

            ${aiBlock}

            <div class="ov-card-foot">
              <span class="ov-filing-snip">${escapeHtml(filingTxt)}</span>
              <span class="ov-open-link">深度看板 →</span>
            </div>
          </button>
        `;
      })
      .join("");

    $("overview-grid").querySelectorAll(".ov-stock-card").forEach((card) => {
      card.addEventListener("click", () => {
        navigateTo(card.dataset.openTopic);
      });
    });

    if (site.disclaimer) {
      $("footer-disclaimer").textContent = site.disclaimer;
    }
    if (site.repo) {
      $("repo-link").href = `https://github.com/${site.repo}`;
    }
    const pushChs = manifest.push_summary?.configured_channels || [];
    $("feed-health").textContent = pushChs.length
      ? `推送通道：${pushChs.join(" / ")} · 监控 ${topics.length} 只港股`
      : `监控 ${topics.length} 只港股`;
  }

  function populateDateSelect(dates) {
    const select = $("date-select");
    const options = ['<option value="latest">最新快照</option>'];
    (dates || []).forEach((d) => {
      options.push(`<option value="${escapeHtml(d)}">${escapeHtml(d)}</option>`);
    });
    select.innerHTML = options.join("");
    select.value = state.selectedDate;
  }

  function resetFilters() {
    state.category = "all";
    state.sentiment = "all";
    state.search = "";
    state.activeKeyword = "";
    $("news-search").value = "";
    $("clear-search-btn").hidden = true;
    document.querySelectorAll(".seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.sentiment === "all");
    });
  }

  /* Render Main Snapshot */
  function renderSnapshot(data) {
    const topic = data.topic || {};
    document.documentElement.style.setProperty("--accent", topic.accent || "#e05a2b");
    document.title = `${topic.short_name || topic.name || "Too Radar"} · Too Radar`;

    $("topic-title").textContent = topic.name || "Too Radar";
    $("topic-subtitle").textContent = topic.subtitle || "";
    $("updated-badge").textContent = `更新于 ${data.updated_at || "--"}`;
    $("archive-badge").hidden = state.selectedDate === "latest";

    const warnBanner = $("warning-banner");
    if (data.warnings && data.warnings.length > 0) {
      warnBanner.hidden = false;
      warnBanner.textContent = `部分数据源提示：${data.warnings.join("；")}`;
    } else {
      warnBanner.hidden = true;
    }

    renderBriefing(data.heat);
    renderAiBrief(data.ai_brief);
    renderMarket(data.market, data.fundamentals);
    renderSouthbound(data.southbound);
    renderHeat(data.heat);
    renderHotKeywords(data.heat?.hot_keywords || []);
    renderAnalystSignals(data.heat?.analyst_signals || []);
    renderBuybacks(data.market?.buybacks_30d);
    renderFilings(data.filings || []);
    renderCategoryPills(data.heat?.category_counts || [], data.news || []);
    renderNewsList();
    renderFooter(data);
    syncJumpBarVisibility();
  }

  function syncJumpBarVisibility() {
    const bar = $("section-jump-bar");
    if (!bar) return;
    bar.querySelectorAll("[data-jump]").forEach((chip) => {
      const targetId = chip.dataset.jump;
      const targetEl = targetId ? $(targetId) : null;
      if (targetId === "buyback-section") {
        // Point to filings if buyback section is hidden
        const bbHidden = !targetEl || targetEl.hidden;
        const filEl = $("filings-section");
        if (bbHidden && filEl && !filEl.hidden) {
          chip.setAttribute("href", "#filings-section");
          chip.textContent = "披露易公告";
          chip.hidden = false;
        } else {
          chip.setAttribute("href", "#buyback-section");
          chip.textContent = "回购公告";
          chip.hidden = bbHidden && (!filEl || filEl.hidden);
        }
        return;
      }
      chip.hidden = !targetEl || targetEl.hidden;
    });
  }

  function renderAiBrief(ai) {
    const section = $("ai-brief-section");
    if (!ai) {
      section.hidden = true;
      return;
    }
    section.hidden = false;

    const badge = $("ai-stance-badge");
    const meta = $("ai-model-meta");
    const body = $("ai-brief-body");

    if (ai.status === "ready") {
      const stance = ai.stance || "中性观察";
      badge.textContent = stance;
      badge.className =
        stance.includes("偏多")
          ? "heat-pill level-hot"
          : stance.includes("风险")
          ? "heat-pill level-cool"
          : "heat-pill level-normal";
      meta.textContent = ai.model ? `${ai.model} · ${ai.generated_at || ""}` : "";

      const eventsHtml = (ai.top_events || [])
        .map(
          (ev) => `
          <div class="ai-event-box">
            <div class="ai-event-head">
              <span class="ai-impact-tag">${escapeHtml(ev.impact || "核心事件")}</span>
            </div>
            <h3 class="ai-event-title">${escapeHtml(ev.title)}</h3>
            <p class="ai-event-summary">${escapeHtml(ev.summary)}</p>
          </div>
        `
        )
        .join("");

      const bullsHtml = (ai.bull_points || [])
        .map((p) => `<li>${escapeHtml(p)}</li>`)
        .join("");
      const risksHtml = (ai.risk_points || [])
        .map((p) => `<li>${escapeHtml(p)}</li>`)
        .join("");

      const staleHtml = ai.stale_warning
        ? `<p class="meta-text" style="margin-top:10px;">${escapeHtml(ai.stale_warning)}</p>`
        : "";

      body.innerHTML = `
        <p class="ai-headline">${escapeHtml(ai.headline || "")}</p>
        ${eventsHtml ? `<div class="ai-events-grid">${eventsHtml}</div>` : ""}
        <div class="ai-points-grid">
          <div class="ai-points-col bull">
            <h3>利好与支撑要点</h3>
            <ul>${bullsHtml || "<li>暂无明显新增催化</li>"}</ul>
          </div>
          <div class="ai-points-col risk">
            <h3>风险与核心分歧</h3>
            <ul>${risksHtml || "<li>暂无显著新增风险</li>"}</ul>
          </div>
        </div>
        ${staleHtml}
      `;
    } else if (ai.status === "unconfigured") {
      badge.textContent = "待配置密钥";
      badge.className = "heat-pill level-normal";
      meta.textContent = "支持 Gemini / DeepSeek / OpenAI";
      body.innerHTML = `
        <div class="ai-setup-note">
          <span>${escapeHtml(ai.setup_hint || "在 GitHub Secrets 中配置 GEMINI_API_KEY 或 OPENAI_API_KEY 后自动启用 AI 投研简报。")}</span>
        </div>
      `;
    } else {
      badge.textContent = "暂不可用";
      badge.className = "heat-pill level-normal";
      meta.textContent = ai.generated_at || "";
      body.innerHTML = `<div class="ai-setup-note"><span>AI 简报生成异常：${escapeHtml(ai.error || "请检查密钥与额度")}</span></div>`;
    }
  }

  function renderBriefing(heat) {
    const lines = heat?.summary_lines || [];
    const pill = $("heat-pill-inline");
    if (heat) {
      pill.textContent = `热度 ${heat.score}/100 · ${heat.label}`;
      pill.className = `heat-pill level-${heat.level || "normal"}`;
    }
    $("summary-list").innerHTML = lines.length
      ? lines.map((line) => `<li>${escapeHtml(line)}</li>`).join("")
      : "<li>暂无今日摘要数据。</li>";
  }

  function renderMarket(market, fundamentals) {
    const section = $("market-section");
    if (!market || !market.quote) {
      section.hidden = true;
      return;
    }
    section.hidden = false;

    const q = market.quote;
    const returns = market.returns || {};
    const turnover = market.turnover || {};

    $("market-symbol").textContent = market.display_symbol || q.code || "--";
    $("quote-time").textContent = q.quote_time ? `港股行情 ${q.quote_time}` : "";
    $("market-price").textContent =
      q.price !== null && q.price !== undefined ? Number(q.price).toFixed(2) : "--";
    $("market-currency").textContent = market.currency || "HKD";

    const chgEl = $("market-change");
    const chgVal = q.change !== null && q.change !== undefined ? formatSigned(q.change, "", 2) : "--";
    const chgPct = formatSigned(q.change_pct, "%", 2);
    chgEl.textContent = `${chgVal} (${chgPct})`;
    chgEl.className = `mono change-pill ${toneClass(q.change_pct)}`;

    // Benchmarks
    const benches = market.benchmarks || [];
    $("benchmarks-row").innerHTML = benches
      .map((b) => {
        const alphaTxt =
          b.alpha_1d_pct !== null && b.alpha_1d_pct !== undefined
            ? `相对强弱 ${formatSigned(b.alpha_1d_pct)}`
            : "";
        return `
          <div class="bench-box">
            <div class="bench-head">
              <span>${escapeHtml(b.name)}</span>
              <span class="mono ${textToneClass(b.change_pct)}">${formatSigned(b.change_pct)}</span>
            </div>
            <div class="bench-val mono">${b.price ? Number(b.price).toFixed(1) : "--"}</div>
            <div class="bench-alpha mono">${escapeHtml(alphaTxt)}</div>
          </div>
        `;
      })
      .join("");

    // Metrics Strip
    const cells = [
      {
        label: "成交额",
        val: turnover.latest_yi ? `${Number(turnover.latest_yi).toFixed(2)} 亿` : "--",
      },
      {
        label: "20日量比",
        val: turnover.ratio_20d ? `${Number(turnover.ratio_20d).toFixed(2)}x` : "--",
      },
      {
        label: "总市值",
        val: q.market_cap_yi ? `${Number(q.market_cap_yi).toFixed(0)} 亿` : "--",
      },
      {
        label: "市盈率 TTM",
        val: q.pe_ttm ? `${Number(q.pe_ttm).toFixed(1)}x` : "--",
      },
      {
        label: "近 5 日",
        val: formatSigned(returns.d5_pct),
        cls: textToneClass(returns.d5_pct),
      },
      {
        label: "近 20 日",
        val: formatSigned(returns.d20_pct),
        cls: textToneClass(returns.d20_pct),
      },
    ];
    $("market-metrics").innerHTML = cells
      .map(
        (c) => `
        <div class="metric-cell">
          <span class="metric-label">${escapeHtml(c.label)}</span>
          <span class="metric-val mono ${c.cls || ""}">${escapeHtml(c.val)}</span>
        </div>
      `
      )
      .join("");

    // Fundamentals Strip
    const fStrip = $("fundamentals-strip");
    if (fundamentals && (fundamentals.eps_rmb || fundamentals.bps_rmb)) {
      fStrip.hidden = false;
      fStrip.innerHTML = `
        <span>最新财报口径：<strong>${escapeHtml((fundamentals.report_note || "季报").split("，")[0])}</strong></span>
        <span>每股收益：<strong class="mono">${escapeHtml(fundamentals.eps_rmb || "--")}</strong> RMB</span>
        <span>每股净资产：<strong class="mono">${escapeHtml(fundamentals.bps_rmb || "--")}</strong> RMB</span>
      `;
    } else {
      fStrip.hidden = true;
    }

    // 52-week range
    const rWrap = $("range52-wrap");
    if (q.low_52w && q.high_52w && q.position_52w_pct !== null && q.position_52w_pct !== undefined) {
      rWrap.hidden = false;
      const pct = Math.max(0, Math.min(100, Number(q.position_52w_pct)));
      $("range52-values").textContent =
        `${Number(q.low_52w).toFixed(2)} — ${Number(q.high_52w).toFixed(2)} (当前位于 ${pct.toFixed(0)}%，距高点 ${formatSigned(q.drawdown_52w_pct)})`;
      $("range52-fill").style.width = `${pct}%`;
      $("range52-dot").style.left = `${pct}%`;
    } else {
      rWrap.hidden = true;
    }

    renderKlineChart(market.kline_30d || []);
  }

  /* V2: Southbound Stock Connect Card + Interactive 30-Day Flow Chart */
  function renderSouthbound(sb) {
    const section = $("southbound-section");
    if (!sb || !sb.history || sb.history.length < 2) {
      section.hidden = true;
      return;
    }
    section.hidden = false;

    $("sb-date-meta").textContent = `截至 ${sb.latest_date} · 沪港通 ${sb.sh_shares_yi} 亿股 + 深港通 ${sb.sz_shares_yi} 亿股`;
    const badge = $("sb-trend-badge");
    badge.textContent = sb.trend_label || "--";
    badge.className =
      sb.trend_key && sb.trend_key.startsWith("inflow")
        ? "heat-pill level-hot"
        : sb.trend_key && sb.trend_key.startsWith("outflow")
        ? "heat-pill level-cool"
        : "heat-pill level-normal";

    const f1 = sb.flow_1d || {};
    const f5 = sb.flow_5d || {};
    const f20 = sb.flow_20d || {};

    const boxes = [
      {
        label: "港股通总持股",
        val: `${Number(sb.total_shares_yi).toFixed(2)} 亿股`,
        sub: `占总股本 ${Number(sb.ratio_pct).toFixed(2)}%`,
        cls: "",
      },
      {
        label: "北水持仓市值",
        val: `${Number(sb.market_cap_yi).toFixed(1)} 亿`,
        sub: "港元估算总市值",
        cls: "",
      },
      {
        label: "近 1 日净流向",
        val: `${formatSigned(f1.est_net_flow_yi, " 亿", 2)}`,
        sub: `${formatSigned(f1.net_shares_wan, " 万股", 0)}`,
        cls: textToneClass(f1.est_net_flow_yi),
      },
      {
        label: "近 5 日净流向",
        val: `${formatSigned(f5.est_net_flow_yi, " 亿", 2)}`,
        sub: `${formatSigned(f5.net_shares_wan, " 万股", 0)}`,
        cls: textToneClass(f5.est_net_flow_yi),
      },
      {
        label: "近 20 日净流向",
        val: `${formatSigned(f20.est_net_flow_yi, " 亿", 2)}`,
        sub: `占比 ${formatSigned(f20.ratio_delta_pct, "%", 2)}`,
        cls: textToneClass(f20.est_net_flow_yi),
      },
    ];

    $("sb-metrics").innerHTML = boxes
      .map(
        (b) => `
        <div class="sb-box">
          <span class="metric-label">${escapeHtml(b.label)}</span>
          <span class="metric-val mono ${b.cls}">${escapeHtml(b.val)}</span>
          <span class="sb-sub mono">${escapeHtml(b.sub)}</span>
        </div>
      `
      )
      .join("");

    renderSouthboundChart(sb.history);
  }

  function renderSouthboundChart(history) {
    const container = $("sb-chart-container");
    const inspector = $("sb-hover-info");
    const cw = Math.round(container.clientWidth || (window.innerWidth < 640 ? 340 : 680));
    const isNarrow = cw < 480;
    const W = Math.max(320, Math.min(720, cw));
    const H = isNarrow ? 186 : 190;
    const padL = isNarrow ? 34 : 46;
    const padR = isNarrow ? 38 : 46;
    const padT = 16;
    const padB = 26;
    const labelFont = isNarrow ? 11 : 10;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const flows = history.map((d) => Number(d.est_net_flow_yi || 0));
    const maxAbsFlow = Math.max(0.5, ...flows.map((v) => Math.abs(v)));
    const zeroY = padT + plotH * 0.54;
    const maxBarUp = zeroY - padT - 4;
    const maxBarDown = padT + plotH - zeroY - 4;

    const ratios = history.map((d) => Number(d.ratio_pct || 0));
    const minR = Math.min(...ratios);
    const maxR = Math.max(...ratios);
    const rSpan = Math.max(0.15, maxR - minR);
    const rMin = minR - rSpan * 0.18;
    const rMax = maxR + rSpan * 0.18;

    const stepX = plotW / Math.max(1, history.length);
    const barW = Math.max(3.5, Math.min(14, stepX * 0.58));
    const xFor = (i) => padL + (i + 0.5) * stepX;
    const yRatio = (r) => padT + ((rMax - r) / (rMax - rMin)) * plotH;

    const barsSvg = history
      .map((d, i) => {
        const flow = Number(d.est_net_flow_yi || 0);
        const cx = xFor(i);
        const isPos = flow >= 0;
        const h = isPos
          ? (Math.abs(flow) / maxAbsFlow) * maxBarUp
          : (Math.abs(flow) / maxAbsFlow) * maxBarDown;
        const y = isPos ? zeroY - h : zeroY;
        const fill = isPos ? "var(--up)" : "var(--down)";
        return `<rect x="${(cx - barW / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1.5, h).toFixed(1)}" rx="2" fill="${fill}" fill-opacity="0.76" />`;
      })
      .join("");

    const ratioPath = history
      .map((d, i) => `${i === 0 ? "M" : "L"}${xFor(i).toFixed(1)},${yRatio(Number(d.ratio_pct)).toFixed(1)}`)
      .join(" ");

    const labelIdx = [0, Math.floor(history.length / 2), history.length - 1];
    const xLabels = labelIdx
      .map((idx) => {
        const anchor = idx === 0 ? "start" : idx === history.length - 1 ? "end" : "middle";
        return `<text x="${xFor(idx).toFixed(1)}" y="${H - 6}" text-anchor="${anchor}" fill="currentColor" fill-opacity="0.52" font-size="${labelFont}" font-family="JetBrains Mono, monospace">${escapeHtml(history[idx].date.slice(5))}</text>`;
      })
      .join("");

    container.innerHTML = `
      <svg class="kline-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="南向港股通近30日净流向与持股比例">
        <line x1="${padL}" y1="${zeroY.toFixed(1)}" x2="${W - padR}" y2="${zeroY.toFixed(1)}" stroke="currentColor" stroke-opacity="0.16" stroke-dasharray="3 3" />
        <text x="${padL - 5}" y="${(zeroY + 3).toFixed(1)}" text-anchor="end" fill="currentColor" fill-opacity="0.52" font-size="${labelFont}" font-family="JetBrains Mono, monospace">0亿</text>
        <text x="${W - padR + 5}" y="${padT + 8}" text-anchor="start" fill="var(--info)" fill-opacity="0.9" font-size="${labelFont}" font-family="JetBrains Mono, monospace">${rMax.toFixed(1)}%</text>
        <text x="${W - padR + 5}" y="${padT + plotH}" text-anchor="start" fill="var(--info)" fill-opacity="0.9" font-size="${labelFont}" font-family="JetBrains Mono, monospace">${rMin.toFixed(1)}%</text>
        ${xLabels}
        ${barsSvg}
        <path d="${ratioPath}" fill="none" stroke="var(--info)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
        <line id="sb-crosshair" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="var(--text-muted)" stroke-width="1" stroke-dasharray="3 3" visibility="hidden" />
        <circle id="sb-active-dot" cx="0" cy="0" r="4.5" fill="var(--info)" stroke="var(--surface)" stroke-width="1.8" visibility="hidden" />
        <rect id="sb-hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor: crosshair;" />
      </svg>
    `;

    const svg = container.querySelector("svg");
    const hitArea = svg.querySelector("#sb-hit-area");
    const crosshair = svg.querySelector("#sb-crosshair");
    const activeDot = svg.querySelector("#sb-active-dot");

    function updateSbInspector(idx) {
      const d = history[idx];
      if (!d) return;
      const cx = xFor(idx);
      const cy = yRatio(Number(d.ratio_pct));
      crosshair.setAttribute("x1", cx.toFixed(1));
      crosshair.setAttribute("x2", cx.toFixed(1));
      crosshair.setAttribute("visibility", "visible");
      activeDot.setAttribute("cx", cx.toFixed(1));
      activeDot.setAttribute("cy", cy.toFixed(1));
      activeDot.setAttribute("visibility", "visible");
      inspector.textContent =
        `${d.date} · 持股 ${Number(d.total_shares_yi).toFixed(2)}亿股 (${Number(d.ratio_pct).toFixed(2)}%) · 当日估算 ${formatSigned(d.est_net_flow_yi, "亿", 2)} (${formatSigned(d.net_shares_wan, "万股", 0)})`;
    }

    function handleSbPointer(clientX) {
      const rect = svg.getBoundingClientRect();
      const svgX = ((clientX - rect.left) / rect.width) * W;
      const idx = Math.max(0, Math.min(history.length - 1, Math.floor((svgX - padL) / stepX)));
      updateSbInspector(idx);
    }

    hitArea.addEventListener("mousemove", (e) => handleSbPointer(e.clientX));
    hitArea.addEventListener("click", (e) => handleSbPointer(e.clientX));
    hitArea.addEventListener("touchstart", (e) => { if (e.touches[0]) handleSbPointer(e.touches[0].clientX); }, { passive: true });
    hitArea.addEventListener("touchmove", (e) => { if (e.touches[0]) handleSbPointer(e.touches[0].clientX); }, { passive: true });
    updateSbInspector(history.length - 1);
  }

  /* V2: Analyst Signals Card */
  function renderAnalystSignals(signals) {
    const section = $("analyst-section");
    if (!signals || !signals.length) {
      section.hidden = true;
      return;
    }
    section.hidden = false;

    $("analyst-list").innerHTML = signals
      .slice(0, 6)
      .map((s) => {
        const tpBadge = s.target_price_hkd
          ? `<span class="tp-pill">目标价 ${Number(s.target_price_hkd).toFixed(1)} HKD</span>`
          : "";
        const stanceBadge = s.stance
          ? `<span class="filing-tag">${escapeHtml((s.action || "") + s.stance)}</span>`
          : "";
        return `
          <a class="analyst-item" href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">
            <div class="analyst-head">
              <div class="analyst-badges">
                <span class="filing-tag tag-buyback">${escapeHtml(s.broker)}</span>
                ${stanceBadge}
                ${tpBadge}
              </div>
              <span class="meta-text mono">${escapeHtml((s.published_at || "").slice(5, 16))}</span>
            </div>
            <div class="filing-title">${escapeHtml(s.title)}</div>
          </a>
        `;
      })
      .join("");
  }

  /* Interactive SVG 30-Day Price & Buyback Chart */
  function renderKlineChart(kline) {
    const container = $("kline-chart-container");
    const inspector = $("chart-hover-info");
    if (!kline || kline.length < 2) {
      container.innerHTML = '<div class="empty-state">暂无 K 线数据</div>';
      return;
    }

    const cw = Math.round(container.clientWidth || (window.innerWidth < 640 ? 340 : 680));
    const isNarrow = cw < 480;
    const W = Math.max(320, Math.min(720, cw));
    const H = isNarrow ? 190 : 204;
    const padL = isNarrow ? 38 : 44;
    const padR = 12;
    const padT = 16;
    const padB = 26;
    const labelFont = isNarrow ? 11 : 10;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const closes = kline.map((d) => Number(d.close));
    const minVal = Math.min(...closes);
    const maxVal = Math.max(...closes);
    const span = maxVal - minVal || 1;
    const yMin = minVal - span * 0.14;
    const yMax = maxVal + span * 0.14;

    const xFor = (i) => padL + (i / (kline.length - 1)) * plotW;
    const yFor = (v) => padT + ((yMax - v) / (yMax - yMin)) * plotH;

    const points = kline.map((d, i) => ({
      x: xFor(i),
      y: yFor(Number(d.close)),
      data: d,
    }));

    const linePath = points
      .map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
      .join(" ");
    const areaPath = `${linePath} L${points[points.length - 1].x.toFixed(1)},${(padT + plotH).toFixed(1)} L${points[0].x.toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

    // Horizontal grid lines (3 ticks)
    const ticks = [yMax, (yMax + yMin) / 2, yMin];
    const gridSvg = ticks
      .map((t) => {
        const y = yFor(t).toFixed(1);
        return `
          <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="currentColor" stroke-opacity="0.09" stroke-dasharray="3 3" />
          <text x="${padL - 6}" y="${Number(y) + 3}" text-anchor="end" fill="currentColor" fill-opacity="0.52" font-size="${labelFont}" font-family="JetBrains Mono, monospace">${t.toFixed(1)}</text>
        `;
      })
      .join("");

    // X-axis date labels (first, middle, last)
    const labelIdx = [0, Math.floor(kline.length / 2), kline.length - 1];
    const xLabelsSvg = labelIdx
      .map((idx) => {
        const p = points[idx];
        const anchor = idx === 0 ? "start" : idx === kline.length - 1 ? "end" : "middle";
        return `<text x="${p.x.toFixed(1)}" y="${H - 6}" text-anchor="${anchor}" fill="currentColor" fill-opacity="0.52" font-size="${labelFont}" font-family="JetBrains Mono, monospace">${escapeHtml(p.data.date.slice(5))}</text>`;
      })
      .join("");

    // Buyback markers
    const buybackDots = points
      .filter((p) => p.data.buyback)
      .map(
        (p) =>
          `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.2" fill="#f59e0b" stroke="var(--surface)" stroke-width="1.8" />`
      )
      .join("");

    container.innerHTML = `
      <svg class="kline-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="近30个交易日收盘价与回购节点图">
        <defs>
          <linearGradient id="klineFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="var(--accent)" stop-opacity="0.24" />
            <stop offset="100%" stop-color="var(--accent)" stop-opacity="0.01" />
          </linearGradient>
        </defs>
        ${gridSvg}
        ${xLabelsSvg}
        <path d="${areaPath}" fill="url(#klineFill)" />
        <path d="${linePath}" fill="none" stroke="var(--accent)" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" />
        ${buybackDots}
        <line id="chart-crosshair" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="var(--text-muted)" stroke-width="1" stroke-dasharray="3 3" visibility="hidden" />
        <circle id="chart-active-dot" cx="0" cy="0" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2" visibility="hidden" />
        <rect id="chart-hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor: crosshair;" />
      </svg>
    `;

    const svg = container.querySelector("svg");
    const hitArea = svg.querySelector("#chart-hit-area");
    const crosshair = svg.querySelector("#chart-crosshair");
    const activeDot = svg.querySelector("#chart-active-dot");

    function updateInspector(idx) {
      const p = points[idx];
      if (!p) return;
      crosshair.setAttribute("x1", p.x.toFixed(1));
      crosshair.setAttribute("x2", p.x.toFixed(1));
      crosshair.setAttribute("visibility", "visible");
      activeDot.setAttribute("cx", p.x.toFixed(1));
      activeDot.setAttribute("cy", p.y.toFixed(1));
      activeDot.setAttribute("visibility", "visible");

      const d = p.data;
      const parts = [
        d.date,
        `收 ${Number(d.close).toFixed(2)}`,
        d.change_pct !== null && d.change_pct !== undefined ? formatSigned(d.change_pct) : "",
        d.turnover_yi ? `额 ${Number(d.turnover_yi).toFixed(2)}亿` : "",
      ].filter(Boolean);
      if (d.buyback && d.buyback.text) {
        parts.push(`★ ${d.buyback.text}`);
      }
      inspector.textContent = parts.join(" · ");
    }

    function handlePointer(clientX) {
      const rect = svg.getBoundingClientRect();
      const svgX = ((clientX - rect.left) / rect.width) * W;
      const ratio = (svgX - padL) / plotW;
      const idx = Math.max(0, Math.min(points.length - 1, Math.round(ratio * (points.length - 1))));
      updateInspector(idx);
    }

    hitArea.addEventListener("mousemove", (e) => handlePointer(e.clientX));
    hitArea.addEventListener("click", (e) => handlePointer(e.clientX));
    hitArea.addEventListener(
      "touchstart",
      (e) => {
        if (e.touches[0]) handlePointer(e.touches[0].clientX);
      },
      { passive: true }
    );
    hitArea.addEventListener(
      "touchmove",
      (e) => {
        if (e.touches[0]) handlePointer(e.touches[0].clientX);
      },
      { passive: true }
    );

    // Show latest trading day by default
    updateInspector(points.length - 1);
  }

  /* Render Heat Radar Rail Card */
  function renderHeat(heat) {
    if (!heat) return;
    const score = Number(heat.score || 0);
    const badge = $("heat-level-badge");
    badge.textContent = heat.label || "--";
    badge.className = `heat-pill level-${heat.level || "normal"}`;

    // Circular gauge SVG
    const r = 42;
    const circ = 2 * Math.PI * r;
    const dashOffset = circ * (1 - score / 100);
    $("heat-gauge").innerHTML = `
      <svg viewBox="0 0 106 106" width="106" height="106">
        <circle cx="53" cy="53" r="${r}" fill="none" stroke="var(--surface-subtle)" stroke-width="8.5" />
        <circle cx="53" cy="53" r="${r}" fill="none" stroke="var(--accent)" stroke-width="8.5"
          stroke-linecap="round"
          stroke-dasharray="${circ.toFixed(1)}"
          stroke-dashoffset="${dashOffset.toFixed(1)}"
          transform="rotate(-90 53 53)" />
        <text x="53" y="51" text-anchor="middle" fill="var(--text)" font-family="JetBrains Mono, monospace" font-size="25" font-weight="700">${score}</text>
        <text x="53" y="69" text-anchor="middle" fill="var(--text-muted)" font-size="10.5">热度指数</text>
      </svg>
    `;

    const comps = heat.components || {};
    const rows = [
      { label: "舆情声量", val: comps.news_heat },
      { label: "资金量能", val: comps.volume_heat },
      { label: "回购与公告催化", val: comps.catalyst_heat },
    ].filter((item) => item.val !== null && item.val !== undefined);

    $("heat-breakdown").innerHTML = rows
      .map(
        (row) => `
        <div class="bar-row">
          <div class="bar-row-head">
            <span>${escapeHtml(row.label)}</span>
            <span class="mono">${row.val}/100</span>
          </div>
          <div class="bar-track">
            <div class="bar-fill" style="width:${Math.max(4, row.val)}%"></div>
          </div>
        </div>
      `
      )
      .join("");

    // 7-day buzz bars
    const nm = heat.news_metrics || {};
    $("buzz-24h-label").textContent = `24h: ${nm.count_24h ?? 0} 条 · 日均 ${nm.avg_daily_7d ?? 0}`;
    const buzz = heat.daily_buzz || [];
    const maxCnt = Math.max(1, ...buzz.map((b) => b.count || 0));
    $("daily-buzz-chart").innerHTML = buzz
      .map((b, idx) => {
        const hPct = Math.round(((b.count || 0) / maxCnt) * 100);
        const isToday = idx === buzz.length - 1 ? "is-today" : "";
        return `
          <div class="buzz-col ${isToday}" title="${escapeHtml(b.full_date)}: ${b.count} 条">
            <span class="buzz-count">${b.count}</span>
            <div class="buzz-bar-wrap">
              <div class="buzz-bar" style="height:${Math.max(10, hPct)}%"></div>
            </div>
            <span class="buzz-date">${escapeHtml(b.date)}</span>
          </div>
        `;
      })
      .join("");

    // Sentiment bar
    const sent = heat.sentiment || {};
    const total = Math.max(1, sent.total || 0);
    const posW = ((sent.positive || 0) / total) * 100;
    const neuW = ((sent.neutral || 0) / total) * 100;
    const negW = ((sent.negative || 0) / total) * 100;
    $("sentiment-bias-label").textContent = sent.bias_label || "--";
    $("sentiment-bar").innerHTML = `
      <div class="sent-seg pos" style="width:${posW.toFixed(1)}%"></div>
      <div class="sent-seg neu" style="width:${neuW.toFixed(1)}%"></div>
      <div class="sent-seg neg" style="width:${negW.toFixed(1)}%"></div>
    `;
    $("sentiment-legend").innerHTML = `
      <span>偏利好 <strong class="mono">${sent.positive ?? 0}</strong></span>
      <span>中性 <strong class="mono">${sent.neutral ?? 0}</strong></span>
      <span>风险 <strong class="mono">${sent.negative ?? 0}</strong></span>
    `;
  }

  /* Render Hot Keywords */
  function renderHotKeywords(keywords) {
    const container = $("hot-keywords");
    if (!keywords.length) {
      container.innerHTML = '<span class="meta-text">暂无热词统计</span>';
      return;
    }
    container.innerHTML = keywords
      .map((k) => {
        const active = state.activeKeyword === k.keyword ? "active" : "";
        return `
          <button type="button" class="kw-chip ${active}" data-kw="${escapeHtml(k.keyword)}">
            <span>${escapeHtml(k.keyword)}</span>
            <span class="kw-count">${k.count}</span>
          </button>
        `;
      })
      .join("");

    container.querySelectorAll(".kw-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const kw = btn.dataset.kw || "";
        if (state.activeKeyword === kw) {
          state.activeKeyword = "";
          state.search = "";
        } else {
          state.activeKeyword = kw;
          state.search = kw;
        }
        $("news-search").value = state.search;
        $("clear-search-btn").hidden = !state.search;
        renderHotKeywords(keywords);
        renderNewsList();
        $("news-section").scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
  }

  /* Render Buyback Tracker */
  function renderBuybacks(bb) {
    const section = $("buyback-section");
    if (!bb || !bb.count) {
      section.hidden = true;
      return;
    }
    section.hidden = false;

    const vsEl = $("buyback-vs-price");
    if (bb.vs_current_pct !== null && bb.vs_current_pct !== undefined) {
      const rel = bb.vs_current_pct >= 0 ? "高于均价" : "低于均价";
      vsEl.textContent = `现价${rel} ${Math.abs(bb.vs_current_pct).toFixed(2)}%`;
    } else {
      vsEl.textContent = `近 ${bb.window_trading_days} 交易日`;
    }

    $("buyback-stats").innerHTML = `
      <div class="bb-stat-box">
        <div class="metric-label">回购次数 / 股数</div>
        <div class="bb-stat-val mono">${bb.count} 次 · ${Number(bb.total_shares_wan).toFixed(1)} 万股</div>
      </div>
      <div class="bb-stat-box">
        <div class="metric-label">估算金额 / 加权均价</div>
        <div class="bb-stat-val mono">${Number(bb.total_amount_hkd_yi).toFixed(2)} 亿 · ${bb.weighted_avg_price ? Number(bb.weighted_avg_price).toFixed(2) : "--"}</div>
      </div>
    `;

    $("buyback-list").innerHTML = (bb.items || [])
      .slice(0, 12)
      .map(
        (it) => `
        <div class="bb-row">
          <span class="bb-date mono">${escapeHtml(it.date)}</span>
          <span class="bb-detail mono">${Number(it.shares_wan).toFixed(1)} 万股 @ ${it.avg_price ? Number(it.avg_price).toFixed(2) : "--"}</span>
        </div>
      `
      )
      .join("");
  }

  /* Render HKEX Filings */
  function renderFilings(filings) {
    const section = $("filings-section");
    if (!filings || !filings.length) {
      section.hidden = true;
      return;
    }
    section.hidden = false;

    $("filings-list").innerHTML = filings
      .slice(0, 10)
      .map(
        (f) => `
        <a class="filing-item" href="${escapeHtml(f.url)}" target="_blank" rel="noopener noreferrer">
          <div class="filing-meta">
            <span class="filing-tag tag-${escapeHtml(f.tag || "notice")}">${escapeHtml(f.tag_label || "公告")}</span>
            <span class="meta-text mono">${escapeHtml((f.published_at || "").slice(0, 16))}</span>
          </div>
          <div class="filing-title">${escapeHtml(f.title)}</div>
        </a>
      `
      )
      .join("");
  }

  /* News Filtering & Rendering */
  function renderCategoryPills(categoryCounts, allNews) {
    const pills = [{ id: "all", label: "全部", count: allNews.length }, ...categoryCounts];
    const container = $("category-pills");
    container.innerHTML = pills
      .map((c) => {
        const active = state.category === c.id ? "active" : "";
        return `
          <button type="button" class="cat-pill ${active}" data-cat="${escapeHtml(c.id)}">
            <span>${escapeHtml(c.label)}</span>
            <span class="kw-count">${c.count}</span>
          </button>
        `;
      })
      .join("");

    container.querySelectorAll(".cat-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.category = btn.dataset.cat || "all";
        container.querySelectorAll(".cat-pill").forEach((b) => {
          b.classList.toggle("active", b.dataset.cat === state.category);
        });
        renderNewsList();
      });
    });
  }

  function renderNewsList() {
    const items = state.snapshot?.news || [];
    const q = state.search.trim().toLowerCase();

    const filtered = items.filter((item) => {
      if (state.category !== "all" && !(item.category_ids || []).includes(state.category)) {
        return false;
      }
      if (state.sentiment !== "all" && item.sentiment !== state.sentiment) {
        return false;
      }
      if (q) {
        const hay = `${item.title} ${item.source} ${(item.categories || []).map((c) => c.label).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    $("news-count-meta").textContent = `显示 ${filtered.length} / ${items.length} 条近 7 日去重财经资讯`;
    const listEl = $("news-list");
    const emptyEl = $("news-empty");

    if (!filtered.length) {
      listEl.innerHTML = "";
      emptyEl.hidden = false;
      return;
    }

    emptyEl.hidden = true;
    listEl.innerHTML = filtered
      .map((item) => {
        const catBadges = (item.categories || [])
          .map((c) => `<span class="news-badge">${escapeHtml(c.label)}</span>`)
          .join("");
        const sentBadge =
          item.sentiment && item.sentiment !== "neutral"
            ? `<span class="news-badge sent-${escapeHtml(item.sentiment)}">${escapeHtml(item.sentiment_label)}</span>`
            : "";
        return `
          <a class="news-item" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">
            <h3 class="news-title">${escapeHtml(item.title)}</h3>
            <div class="news-meta-row">
              <div class="news-tags">${sentBadge}${catBadges}</div>
              <span class="news-source-time">
                <span>${escapeHtml(item.source)}</span>
                <span class="mono">${escapeHtml((item.published_at || "").slice(5))}</span>
              </span>
            </div>
          </a>
        `;
      })
      .join("");
  }

  function renderFooter(data) {
    const site = state.manifest?.site || {};
    if (site.disclaimer) {
      $("footer-disclaimer").textContent = site.disclaimer;
    }
    if (site.repo) {
      $("repo-link").href = `https://github.com/${site.repo}`;
    }
    const feeds = data.feed_statuses || [];
    const okCount = feeds.filter((f) => f.status === "ok").length;
    $("feed-health").textContent = feeds.length
      ? `资讯源健康度：${okCount}/${feeds.length} 正常`
      : "数据源状态：正常";
  }

  /* Event Bindings & Boot */
  function bindInteractiveControls() {
    $("date-select").addEventListener("change", (e) => {
      state.selectedDate = e.target.value || "latest";
      loadTopicSnapshot();
    });

    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.sentiment = btn.dataset.sentiment || "all";
        document.querySelectorAll(".seg-btn").forEach((b) => {
          b.classList.toggle("active", b.dataset.sentiment === state.sentiment);
        });
        renderNewsList();
      });
    });

    const searchInput = $("news-search");
    const clearBtn = $("clear-search-btn");
    searchInput.addEventListener("input", () => {
      state.search = searchInput.value;
      if (state.activeKeyword && state.search !== state.activeKeyword) {
        state.activeKeyword = "";
        renderHotKeywords(state.snapshot?.heat?.hot_keywords || []);
      }
      clearBtn.hidden = !state.search;
      renderNewsList();
    });

    clearBtn.addEventListener("click", () => {
      state.search = "";
      state.activeKeyword = "";
      searchInput.value = "";
      clearBtn.hidden = true;
      renderHotKeywords(state.snapshot?.heat?.hot_keywords || []);
      renderNewsList();
    });
  }

  async function loadCurrentView() {
    renderTopicTabs();
    if (state.topicId === "overview") {
      renderOverview();
      return;
    }
    $("overview-view").hidden = true;
    $("detail-view").hidden = false;
    $("date-select").closest(".select-wrap").hidden = false;
    await loadTopicSnapshot();
  }

  async function loadTopicSnapshot() {
    if (!state.topicId || state.topicId === "overview") return;
    renderTopicTabs();
    const path =
      state.selectedDate === "latest"
        ? `./data/${state.topicId}/latest.json`
        : `./data/${state.topicId}/history/${state.selectedDate}.json`;
    try {
      const data = await fetchJson(path);
      state.snapshot = data;
      const manifestTopic = (state.manifest?.topics || []).find((t) => t.id === state.topicId);
      const dates = data.available_dates || manifestTopic?.available_dates || [];
      populateDateSelect(dates);
      renderSnapshot(data);
    } catch (err) {
      $("topic-title").textContent = "加载数据失败";
      $("topic-subtitle").textContent = String(err.message || err);
    }
  }

  async function boot() {
    initPreferences();
    bindInteractiveControls();
    window.addEventListener("hashchange", () => {
      if (!state.manifest) return;
      const next = readTopicFromHash(state.manifest);
      if (next && next !== state.topicId) {
        state.topicId = next;
        state.selectedDate = "latest";
        resetFilters();
        loadCurrentView();
      }
    });
    let resizeTimer = null;
    let lastInnerW = window.innerWidth;
    window.addEventListener("resize", () => {
      if (Math.abs(window.innerWidth - lastInnerW) < 24) return;
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        lastInnerW = window.innerWidth;
        if (state.topicId !== "overview" && state.snapshot) {
          if (state.snapshot.market?.kline_30d) {
            renderKlineChart(state.snapshot.market.kline_30d);
          }
          if (state.snapshot.southbound?.history && state.snapshot.southbound.history.length >= 2) {
            renderSouthboundChart(state.snapshot.southbound.history);
          }
        }
      }, 180);
    });

    try {
      state.manifest = await fetchJson("./data/manifest.json");
      state.topicId = readTopicFromHash(state.manifest);
      await loadCurrentView();
    } catch (err) {
      $("topic-title").textContent = "无法加载 Too Radar 配置";
      $("topic-subtitle").textContent = `请确认数据构建已完成 (${err.message || err})`;
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
