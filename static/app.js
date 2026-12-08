/* 康谣智鉴 · 前端交互
   所有动态文本均通过 textContent 写入，避免把模型输出当 HTML 执行。 */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const state = {
    result: null,
    samples: [],
    running: false,
    activeTab: "overview",
  };

  const DEFAULT_LABELS = new Set(["无伪装（普通自媒体）", "无明确牟利", "无", "普通大众", "其他"]);
  const TONE_BY_LABEL = {
    谣言: "critical",
    误导: "serious",
    存疑: "warning",
    可信: "good",
    非健康: "neutral",
    重大: "critical",
    较大: "serious",
    一般: "warning",
    低: "good",
  };
  const ICON_BY_TONE = { critical: "!", serious: "!", warning: "?", good: "✓", neutral: "i" };
  const VERDICT_TITLE = {
    谣言: "该内容与权威事实冲突",
    误导: "该内容存在明显夸大或偷换",
    存疑: "证据不足，暂需核实",
    可信: "未发现明显失实",
    非健康: "与健康主题无关",
  };
  const SOURCE_LABEL = {
    rag: "知识库检索",
    rules: "规则研判",
    "llm+rules": "大模型 + 规则",
    "rules+llm_review": "规则 + 大模型复核",
    "claims+local_kb": "主张 + 本地知识库",
    "claims+model_knowledge": "主张 + 模型内部知识",
    "claims+rules": "主张 + 规则",
    "claims+mixed": "主张 + 混合证据",
  };
  const CLAIM_SOURCE_LABEL = {
    local_kb: "知识库",
    model_knowledge: "模型内部知识",
    rules: "规则",
    metadata: "标注",
    web_search: "外部搜索",
  };
  const DIM_SOURCE = {
    rules: "规则",
    metadata: "标注",
    inference: "推断",
    llm: "AI",
  };

  const textInput = $("textInput");
  const charCount = $("charCount");
  const analyzeBtn = $("analyzeBtn");
  const clearBtn = $("clearBtn");
  const resultPanel = $("resultPanel");
  const result = $("result");
  const emptyState = $("emptyState");
  const tooltip = $("tooltip");
  const toast = $("toast");

  // ------------------------------------------------------------- utilities
  function pct(value) {
    const n = Number(value || 0);
    return `${Math.round(n * 100)}%`;
  }

  function compact(n) {
    return Number(n || 0).toLocaleString("zh-CN");
  }

  function tone(label) {
    return TONE_BY_LABEL[label] || "neutral";
  }

  function icon(t) {
    return ICON_BY_TONE[t] || "i";
  }

  function setTone(node, t) {
    if (!node) return;
    node.classList.remove("tone-critical", "tone-serious", "tone-warning", "tone-good", "tone-neutral");
    node.classList.add(`tone-${t}`);
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function safeUrl(url) {
    try {
      const parsed = new URL(url, window.location.origin);
      return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
    } catch (_) {
      return null;
    }
  }

  function sourceLabel(source) {
    const title = String(source.title || "").trim();
    const titleText = title.startsWith("《") ? title : `《${title}》`;
    return `${source.org || ""}${titleText}`;
  }

  async function fetchJson(url, options) {
    const response = await fetch(url, options);
    let data = null;
    try {
      data = await response.json();
    } catch (_) {
      data = null;
    }
    if (!response.ok) {
      throw new Error((data && data.error) || `请求失败（HTTP ${response.status}）`);
    }
    return data;
  }

  let toastTimer = 0;
  function showToast(message, isError = false) {
    toast.textContent = message;
    toast.classList.toggle("is-error", Boolean(isError));
    toast.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      toast.hidden = true;
    }, 3400);
  }

  function showTooltip(text, target) {
    tooltip.textContent = text;
    tooltip.hidden = false;
    const rect = target.getBoundingClientRect();
    const width = tooltip.offsetWidth;
    const height = tooltip.offsetHeight;
    let left = rect.left + rect.width / 2 - width / 2;
    left = Math.max(8, Math.min(window.innerWidth - width - 8, left));
    let top = rect.top - height - 8;
    if (top < 8) top = rect.bottom + 8;
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  function hideTooltip() {
    tooltip.hidden = true;
  }

  // ---------------------------------------------------------------- theme
  function initTheme() {
    const button = $("themeToggle");
    const meta = document.querySelector('meta[name="theme-color"]');
    const apply = (theme) => {
      document.documentElement.dataset.theme = theme;
      try {
        localStorage.setItem("hrg-theme", theme);
      } catch (_) {
        /* ignore */
      }
      if (meta) meta.setAttribute("content", theme === "dark" ? "#0b0b0b" : "#f9f9f9");
      button.setAttribute("aria-label", theme === "dark" ? "切换到浅色主题" : "切换到深色主题");
    };
    const urlTheme = new URLSearchParams(window.location.search).get("theme");
    if (urlTheme === "dark" || urlTheme === "light") {
      apply(urlTheme);
    } else {
      apply(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
    }
    button.addEventListener("click", () => {
      apply(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
    });
  }

  // ---------------------------------------------------------------- meta UI
  function renderCheckGroup(container, items, name) {
    clear(container);
    items.forEach((item) => {
      const label = el("label", "check-option");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.name = name;
      input.value = item;
      label.appendChild(input);
      label.appendChild(el("span", "", item));
      container.appendChild(label);
    });
  }

  function setSelectValue(select, value) {
    const exists = Array.from(select.options).some((option) => option.value === value);
    if (!exists && value) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      select.appendChild(option);
    }
    select.value = value || "其他";
  }

  function collectMeta() {
    return {
      platform: $("platformSelect").value || "其他",
      account_count: Number($("accountInput").value || 1),
      views: Number($("viewsInput").value || 0),
      techniques: Array.from(document.querySelectorAll('input[name="technique"]:checked')).map((x) => x.value),
      declared_audience: Array.from(document.querySelectorAll('input[name="audience"]:checked')).map((x) => x.value),
    };
  }

  function resetMeta() {
    setSelectValue($("platformSelect"), "其他");
    $("accountInput").value = "1";
    $("viewsInput").value = "0";
    document.querySelectorAll('input[name="technique"], input[name="audience"]').forEach((input) => {
      input.checked = false;
    });
  }

  // --------------------------------------------------------------- samples
  function renderSamples(samples) {
    const container = $("sampleChips");
    clear(container);
    samples.forEach((sample) => {
      const button = el("button", "sample-chip", sample.title || sample.id);
      button.type = "button";
      button.title = sample.note || sample.title || "";
      button.addEventListener("click", () => applySample(sample));
      container.appendChild(button);
    });
  }

  function applySample(sample) {
    textInput.value = sample.text || "";
    updateCharCount();
    const meta = sample.meta || {};
    setSelectValue($("platformSelect"), meta.platform || "其他");
    $("accountInput").value = meta.account_count || 1;
    $("viewsInput").value = meta.views || 0;
    const techniques = new Set(meta.techniques || []);
    const audiences = new Set(meta.declared_audience || []);
    document.querySelectorAll('input[name="technique"]').forEach((input) => {
      input.checked = techniques.has(input.value);
    });
    document.querySelectorAll('input[name="audience"]').forEach((input) => {
      input.checked = audiences.has(input.value);
    });
    if (techniques.size || audiences.size) {
      document.querySelector(".advanced").open = true;
    }
    analyze();
  }

  // -------------------------------------------------------------- analyze
  function updateCharCount() {
    charCount.textContent = `${textInput.value.length} / 4000`;
  }

  function setLoading(loading) {
    analyzeBtn.disabled = loading;
    analyzeBtn.classList.toggle("is-loading", loading);
    analyzeBtn.querySelector(".btn-label").textContent = loading ? "研判中…" : "开始研判";
    resultPanel.setAttribute("aria-busy", loading ? "true" : "false");
  }

  async function analyze() {
    if (state.running) return;
    const text = textInput.value.trim();
    if (!text) {
      showToast("请先输入需要研判的内容", true);
      textInput.focus();
      return;
    }
    state.running = true;
    setLoading(true);
    try {
      const data = await fetchJson("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, meta: collectMeta() }),
      });
      state.result = data;
      renderResult(data);
      emptyState.hidden = true;
      result.hidden = false;
      activateTab("overview");
      resultPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      showToast(error.message || "研判失败，请稍后重试", true);
    } finally {
      state.running = false;
      setLoading(false);
    }
  }

  // -------------------------------------------------------------- results
  function renderResult(data) {
    const verdict = data.verdict || {};
    const risk = data.risk || {};
    const vTone = tone(verdict.label);
    const rTone = tone(risk.level);

    const badge = $("verdictBadge");
    setTone(badge, vTone);
    $("verdictIcon").textContent = icon(vTone);
    $("verdictLabel").textContent = verdict.label || "存疑";
    $("verdictTitle").textContent = VERDICT_TITLE[verdict.label] || "研判结论";
    $("verdictSummary").textContent = verdict.summary || "";
    $("verdictConfidence").textContent = pct(verdict.confidence);
    $("verdictSource").textContent = SOURCE_LABEL[verdict.source] || verdict.source || "规则";
    $("caseId").textContent = data.case_id || "--";

    const levelPill = $("riskLevelPill");
    setTone(levelPill, rTone);
    $("riskIcon").textContent = icon(rTone);
    $("riskLevelText").textContent = risk.level || "--";
    $("riskScore").textContent = String(risk.score ?? "--");

    const meter = $("riskMeter");
    setTone(meter, rTone);
    const score = Math.max(0, Math.min(100, Number(risk.score || 0)));
    $("riskMeterFill").style.width = `${score}%`;
    meter.setAttribute("aria-valuenow", String(score));
    meter.setAttribute("aria-valuetext", `风险评分 ${score} 分，等级${risk.level || "未知"}`);
    $("riskResponse").textContent = risk.response || "";

    $("kpiConfidence").textContent = risk.confidence || "--";
    $("kpiLabels").textContent = `${countLabels(data)} 个`;
    $("kpiEvidence").textContent = `${(data.evidence?.matched || []).length} 张`;
    $("kpiTime").textContent = `${data.meta?.elapsed_ms ?? "--"} ms`;

    $("narrative").textContent = data.explanation?.narrative || "";
    const bullets = $("narrativeBullets");
    clear(bullets);
    (data.explanation?.bullets || []).forEach((item) => bullets.appendChild(el("li", "", item)));

    const llmComment = data.explanation?.llm_comment || "";
    const llmWrap = $("llmCommentWrap");
    llmWrap.hidden = !llmComment;
    $("llmComment").textContent = llmComment;
    if (llmComment) {
      const llm = data.llm || {};
      const suggestion = llm.verdict_suggestion;
      const parts = [llm.model || "LLM"];
      if (suggestion) parts.push(`建议 ${suggestion.label} ${pct(suggestion.confidence)}`);
      if (llm.elapsed_ms !== undefined) parts.push(`${llm.elapsed_ms} ms`);
      $("llmCommentMeta").textContent = parts.join(" · ");
    }

    renderRiskBars(risk);
    renderAdjustments(risk);
    renderDimensions(data.dimensions || {});
    renderClaimLedger(data);
    renderEvidence(data);
    renderRouting(data);
    renderScienceCard(data);
    $("jsonView").textContent = JSON.stringify(data, null, 2);
    $("disclaimer").textContent = data.meta?.disclaimer || "";
  }

  function countLabels(data) {
    const labels = new Set();
    Object.entries(data.dimensions || {}).forEach(([code, dim]) => {
      if (!["C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10"].includes(code)) return;
      (dim.labels || []).forEach((item) => {
        if (!DEFAULT_LABELS.has(item.label)) labels.add(item.label);
      });
    });
    return labels.size;
  }

  function renderRiskBars(risk) {
    const container = $("riskBars");
    clear(container);
    const factors = (risk.factors || []).filter((item) => Number(item.points) > 0).slice(0, 8);
    if (!factors.length) {
      container.appendChild(el("p", "empty-inline", "暂无可计分标签。"));
    } else {
      const max = Math.max(...factors.map((item) => Number(item.points) || 0), 1);
      factors.forEach((factor, index) => {
        const row = el("div", "bar-row");
        row.tabIndex = 0;
        row.setAttribute("role", "listitem");
        const tip = `${factor.code} ${factor.name} · ${factor.label}：+${factor.points} 分${factor.note ? `（${factor.note}）` : ""}`;
        row.setAttribute("aria-label", tip);
        row.appendChild(el("div", "bar-label", factor.label));
        const track = el("div", "bar-track");
        const fill = el("div", `bar-fill${index === 0 ? " is-top" : ""}`);
        fill.style.width = `${Math.max(2, (Number(factor.points) / max) * 100)}%`;
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el("div", "bar-value", String(factor.points)));
        row.addEventListener("mouseenter", () => showTooltip(tip, row));
        row.addEventListener("mouseleave", hideTooltip);
        row.addEventListener("focus", () => showTooltip(tip, row));
        row.addEventListener("blur", hideTooltip);
        container.appendChild(row);
      });
    }

    const tbody = $("riskTableBody");
    clear(tbody);
    (risk.factors || []).forEach((factor) => {
      const tr = document.createElement("tr");
      tr.appendChild(el("td", "", `${factor.code} ${factor.name}`));
      tr.appendChild(el("td", "", factor.label));
      tr.appendChild(el("td", "num", String(factor.points)));
      tbody.appendChild(tr);
    });
    if (!risk.factors || !risk.factors.length) {
      const tr = document.createElement("tr");
      const td = el("td", "", "无");
      td.colSpan = 3;
      tr.appendChild(td);
      tbody.appendChild(tr);
    }

    const spread = risk.spread || {};
    const parts = [
      `基础分 ${risk.base_score ?? "--"} × 判定系数 ${risk.verdict_factor ?? "--"}`,
      `维度封顶后合计 ${risk.dimension_scores?.reduce((sum, item) => sum + (Number(item.points) || 0), 0) ?? "--"} 分`,
    ];
    if (spread.points) parts.push(`传播放大 +${spread.points}`);
    $("riskFootnote").textContent = parts.join("；") + "。";
  }

  function renderAdjustments(risk) {
    const card = $("adjustmentCard");
    const list = $("adjustmentList");
    clear(list);
    const adjustments = risk.adjustments || [];
    card.hidden = adjustments.length === 0;
    adjustments.forEach((item) => {
      const stateText = item.effective ? "已生效" : "已满足阈值，未改变分值";
      list.appendChild(el("li", "", `${item.rule} · ${stateText}：${item.reason}（阈值 ${item.value} 分）`));
    });
  }

  function renderDimensions(dimensions) {
    const grid = $("dimensionGrid");
    clear(grid);
    const order = ["C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10", "C11", "C12"];
    order.forEach((code) => {
      const dim = dimensions[code];
      if (!dim) return;
      const card = el("article", `dimension-card${code === "C12" ? " is-routing" : ""}`);
      const head = el("div", "dimension-head");
      head.appendChild(el("span", "dimension-code", code));
      head.appendChild(el("span", "muted", code === "C12" ? "归口" : "多标签"));
      card.appendChild(head);
      card.appendChild(el("h3", "dimension-name", dim.name));
      card.appendChild(el("p", "dimension-question", dim.question || ""));

      const labels = el("div", "dim-labels");
      if (!dim.labels || !dim.labels.length) {
        labels.appendChild(el("span", "dim-label is-default", "未命中"));
      } else {
        dim.labels.forEach((item) => {
          const isDefault = DEFAULT_LABELS.has(item.label);
          const pill = el("span", `dim-label${isDefault ? " is-default" : ""}`);
          pill.appendChild(el("span", "", item.label));
          if (!isDefault && item.confidence) {
            pill.appendChild(el("span", "conf", pct(item.confidence)));
          }
          if (item.source && item.source !== "rules") {
            pill.appendChild(el("span", "dim-source", DIM_SOURCE[item.source] || item.source));
          }
          labels.appendChild(pill);
        });
      }
      card.appendChild(labels);

      const evidence = [];
      (dim.labels || []).forEach((item) => {
        (item.evidence || []).forEach((span) => {
          if (span && !evidence.includes(span) && evidence.length < 3) evidence.push(span);
        });
      });
      if (evidence.length) {
        const line = el("p", "dim-evidence");
        line.appendChild(el("span", "", "依据："));
        line.appendChild(document.createTextNode(evidence.join("；")));
        card.appendChild(line);
      }
      grid.appendChild(card);
    });
  }

  function renderEvidence(data) {
    const list = $("evidenceList");
    clear(list);
    const matches = data.evidence?.matched || [];
    $("evidenceCount").textContent = `${matches.length} 条`;
    if (!matches.length) {
      list.appendChild(el("p", "empty-inline", "未命中直接冲突或支持证据；结论主要来自规则研判，建议人工复核。"));
      return;
    }
    matches.forEach((item) => {
      const box = el("article", "evidence-item");
      const top = el("div", "evidence-top");
      top.appendChild(el("h4", "evidence-title", `${item.id} · ${item.title}`));
      const badges = el("div", "evidence-badges");
      const matchType = item.match_type === "support" ? "support" : item.match_type === "misinfo" ? "match" : "";
      badges.appendChild(el("span", `pill ${matchType}`, item.match_type === "support" ? "支持证据" : item.match_type === "misinfo" ? "冲突命中" : "相关"));
      badges.appendChild(el("span", "pill", `相关度 ${pct(item.score)}`));
      top.appendChild(badges);
      box.appendChild(top);
      box.appendChild(el("p", "evidence-fact", item.fact || ""));
      if (item.matched_spans?.length) {
        box.appendChild(el("p", "evidence-spans", `命中表述：${item.matched_spans.join("、")}`));
      } else if (item.support_spans?.length) {
        box.appendChild(el("p", "evidence-spans", `支持表述：${item.support_spans.join("、")}`));
      }
      if (item.sources?.length) {
        const sources = el("div", "evidence-sources");
        item.sources.forEach((source) => {
          const href = safeUrl(source.url);
          const label = sourceLabel(source);
          if (href) {
            const link = el("a", "", label);
            link.href = href;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            sources.appendChild(link);
          } else {
            sources.appendChild(el("span", "", label));
          }
        });
        box.appendChild(sources);
      }
      list.appendChild(box);
    });
  }

  function renderClaimLedger(data) {
    const list = $("claimList");
    const notices = $("claimNotices");
    if (!list) return;
    clear(list);
    clear(notices);
    const ledger = data.claim_ledger;
    if (!ledger || !Array.isArray(ledger.claims) || !ledger.claims.length) {
      $("claimCount").textContent = "0 条";
      list.appendChild(el("p", "empty-inline", "当前结果没有主张-证据账本；可切换 HRG_CLAIM_MODE=claims/always 后重试。"));
      return;
    }
    $("claimCount").textContent = `${ledger.claims.length} 条`;
    const verdicts = new Map((ledger.claim_verdicts || []).map((item) => [item.claim_id, item]));
    const evidence = new Map((ledger.evidence || []).map((item) => [item.claim_id, item.spans || []]));
    ledger.claims.forEach((claim) => {
      const box = el("article", "claim-item");
      const top = el("div", "claim-top");
      top.appendChild(el("h4", "claim-text", claim.text || ""));
      const verdict = verdicts.get(claim.id) || {};
      const pill = el("span", "pill", `${verdict.label || "存疑"} ${pct(verdict.confidence)}`);
      setTone(pill, tone(verdict.label));
      top.appendChild(pill);
      box.appendChild(top);
      const meta = el("div", "claim-meta");
      meta.appendChild(el("span", "mini-pill", `类型 ${claim.claim_type || "other"}`));
      meta.appendChild(el("span", "mini-pill", `语境 ${claim.stance || "unclear"}`));
      if (claim.negated) meta.appendChild(el("span", "mini-pill", "否定"));
      if (claim.quoted) meta.appendChild(el("span", "mini-pill", "转述"));
      meta.appendChild(el("span", "mini-pill", `中心度 ${pct(claim.centrality)}`));
      box.appendChild(meta);
      if (verdict.reasoning) box.appendChild(el("p", "claim-reason", verdict.reasoning));
      const spans = evidence.get(claim.id) || [];
      if (spans.length) {
        const spanBox = el("div", "claim-evidence");
        spans.slice(0, 6).forEach((span) => {
          const row = el("div", "claim-evidence-row");
          row.appendChild(el("span", "mini-pill", CLAIM_SOURCE_LABEL[span.source_kind] || span.source_kind || "证据"));
          if (span.fact_id) row.appendChild(el("span", "claim-fact-id", span.fact_id));
          row.appendChild(el("span", "claim-evidence-title", span.title || ""));
          const detail = el("p", "claim-evidence-detail", span.snippet || "");
          row.appendChild(detail);
          if (span.source_kind === "model_knowledge") {
            row.appendChild(el("p", "claim-warning", "模型内部知识，未经外部检索核实，不构成权威引用。"));
          }
          if (span.citation && Array.isArray(span.sources) && span.sources.length) {
            const sources = el("div", "evidence-sources");
            span.sources.forEach((source) => {
              const href = safeUrl(source.url);
              const label = sourceLabel(source);
              if (href) {
                const link = el("a", "", label);
                link.href = href;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                sources.appendChild(link);
              } else {
                sources.appendChild(el("span", "", label));
              }
            });
            row.appendChild(sources);
          }
          spanBox.appendChild(row);
        });
        box.appendChild(spanBox);
      } else {
        box.appendChild(el("p", "empty-inline", "该主张没有可用证据。"));
      }
      list.appendChild(box);
    });
    (ledger.notices || []).forEach((note) => notices.appendChild(el("p", "claim-warning", note)));
  }

  function renderRouting(data) {
    const list = $("routingList");
    const actions = $("actionList");
    clear(list);
    clear(actions);
    const routing = data.routing || [];
    if (!routing.length) {
      list.appendChild(el("p", "empty-inline", "未触发监管转办条件。"));
    } else {
      routing.forEach((item) => {
        const box = el("article", "routing-item");
        const top = el("div", "routing-top");
        top.appendChild(el("h4", "routing-agency", item.agency || item.short || ""));
        top.appendChild(el("span", "pill", `${item.priority || "中"}优先级`));
        box.appendChild(top);
        box.appendChild(el("p", "routing-reasons", `理由：${(item.reasons || []).join("；")}`));
        if (item.actions?.length) {
          box.appendChild(el("p", "routing-actions", `建议：${item.actions.join("；")}`));
        }
        list.appendChild(box);
      });
    }
    (data.actions || []).forEach((item) => actions.appendChild(el("li", "", item)));
    if (!(data.actions || []).length) {
      actions.appendChild(el("li", "", "暂无额外处置建议。"));
    }
  }

  function renderScienceCard(data) {
    const card = data.science_card || {};
    $("cardTitle").textContent = card.title || "辟谣科普卡";
    $("cardClaim").textContent = card.claim || "";
    $("cardTruth").textContent = card.truth || "";
    const whyWrap = $("cardWhyWrap");
    whyWrap.hidden = !card.why;
    $("cardWhy").textContent = card.why || "";

    const advice = $("cardAdvice");
    clear(advice);
    (card.advice || []).forEach((item) => advice.appendChild(el("li", "", item)));

    const sourcesWrap = $("cardSourcesWrap");
    const sources = $("cardSources");
    clear(sources);
    const sourceItems = card.sources || [];
    sourcesWrap.hidden = sourceItems.length === 0;
    sourceItems.forEach((source) => {
      const li = document.createElement("li");
      const href = safeUrl(source.url);
      const label = sourceLabel(source);
      if (href) {
        const link = el("a", "", label);
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        li.appendChild(link);
      } else {
        li.appendChild(document.createTextNode(label));
      }
      sources.appendChild(li);
    });

    const pill = $("cardRiskPill");
    setTone(pill, tone(card.risk_level));
    pill.textContent = `${card.risk_level || "--"} · ${data.risk?.score ?? "--"}/100`;
  }

  // ----------------------------------------------------------------- tabs
  function activateTab(name) {
    state.activeTab = name;
    document.querySelectorAll(".tab").forEach((button) => {
      const active = button.dataset.tab === name;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-selected", active ? "true" : "false");
      button.tabIndex = active ? 0 : -1;
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      const active = panel.id === `tab-${name}`;
      panel.classList.toggle("is-active", active);
      panel.setAttribute("aria-hidden", active ? "false" : "true");
    });
  }

  function initTabs() {
    const tabs = Array.from(document.querySelectorAll(".tab"));
    tabs.forEach((button, index) => {
      button.setAttribute("role", "tab");
      button.setAttribute("aria-controls", `tab-${button.dataset.tab}`);
      button.addEventListener("click", () => activateTab(button.dataset.tab));
      button.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
        event.preventDefault();
        const direction = event.key === "ArrowRight" ? 1 : -1;
        const next = tabs[(index + direction + tabs.length) % tabs.length];
        next.focus();
        next.click();
      });
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-hidden", panel.classList.contains("is-active") ? "false" : "true");
    });
  }

  // -------------------------------------------------------------- clipboard
  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      showToast("已复制到剪贴板");
    } catch (_) {
      const area = document.createElement("textarea");
      area.value = text;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try {
        document.execCommand("copy");
        showToast("已复制到剪贴板");
      } catch (error) {
        showToast("复制失败，请手动选择文本", true);
      }
      document.body.removeChild(area);
    }
  }

  function download(filename, text, type) {
    const blob = new Blob([text], { type: type || "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // ---------------------------------------------------------------- boot
  async function loadBootstrap() {
    renderCheckGroup(
      $("techniquesGroup"),
      ["AI换脸", "AIGC短视频/数字人", "拼接剪辑配音", "图文合成"],
      "technique"
    );
    renderCheckGroup(
      $("audienceGroup"),
      ["老年群体", "慢性病患者", "肿瘤患者", "孕产妇婴幼儿家长"],
      "audience"
    );

    const badge = $("modeBadge");
    try {
      const health = await fetchJson("/api/health");
      if (health.llm_enabled) {
        badge.textContent = "LLM + 规则 + RAG";
        badge.classList.remove("is-warning");
        badge.title = `模型：${health.llm_model} · ${health.knowledge_facts} 张知识卡 · 分类体系 v${health.taxonomy_version}`;
      } else if (health.llm_required === false) {
        badge.textContent = "降级模式（仅测试）";
        badge.classList.add("is-warning");
        badge.title = "当前未启用大模型，仅规则 + RAG；正式运行请配置 HRG_LLM_*";
      } else {
        badge.textContent = "LLM 未就绪";
        badge.classList.add("is-warning");
        badge.title = health.error || "大模型未配置";
      }
    } catch (error) {
      badge.textContent = "LLM 未就绪";
      badge.classList.add("is-warning");
      badge.title = error.message || "无法连接服务";
    }

    try {
      const meta = await fetchJson("/api/meta");
      if (meta.techniques?.length) renderCheckGroup($("techniquesGroup"), meta.techniques, "technique");
      if (meta.audiences?.length) {
        const audiences = meta.audiences.filter((item) => item !== "普通大众");
        renderCheckGroup($("audienceGroup"), audiences, "audience");
      }
    } catch (_) {
      /* 使用内置选项 */
    }

    try {
      const samples = await fetchJson("/api/samples");
      state.samples = Array.isArray(samples) ? samples : [];
      renderSamples(state.samples);
      const params = new URLSearchParams(window.location.search);
      const sampleId = params.get("sample");
      const presetText = params.get("text");
      if (sampleId) {
        const sample = state.samples.find((item) => item.id === sampleId);
        if (sample) window.setTimeout(() => applySample(sample), 60);
      } else if (presetText) {
        textInput.value = presetText;
        updateCharCount();
      }
    } catch (_) {
      $("sampleChips").appendChild(el("span", "muted", "示例加载失败，可直接粘贴内容。"));
    }
  }

  function init() {
    initTheme();
    initTabs();
    updateCharCount();
    textInput.addEventListener("input", updateCharCount);
    analyzeBtn.addEventListener("click", analyze);
    clearBtn.addEventListener("click", () => {
      textInput.value = "";
      updateCharCount();
      resetMeta();
      result.hidden = true;
      emptyState.hidden = false;
      textInput.focus();
    });
    textInput.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
        event.preventDefault();
        analyze();
      }
    });
    $("copyCardBtn").addEventListener("click", () => {
      if (state.result?.science_card?.markdown) copyText(state.result.science_card.markdown);
    });
    $("downloadCardBtn").addEventListener("click", () => {
      if (!state.result?.science_card?.markdown) return;
      const id = state.result.case_id || "case";
      download(`康谣智鉴-辟谣卡-${id}.md`, state.result.science_card.markdown, "text/markdown;charset=utf-8");
      showToast("已下载辟谣卡");
    });
    $("downloadJsonBtn").addEventListener("click", () => {
      if (!state.result) return;
      const id = state.result.case_id || "case";
      download(`康谣智鉴-研判结果-${id}.json`, JSON.stringify(state.result, null, 2), "application/json;charset=utf-8");
      showToast("已下载 JSON");
    });
    window.addEventListener("scroll", hideTooltip, { passive: true });
    window.addEventListener("resize", hideTooltip);
    loadBootstrap();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
