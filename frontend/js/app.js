/* ==========================================================================
   江岸区统一预警看板与人工复核闭环 — 前端交互逻辑（零外部依赖，100% 本地离线）
   ========================================================================== */

(() => {
  "use strict";

  const state = {
    today: "",
    sources: [],
    cameras: [],
    alerts: [],
    selectedCameraId: null,
    selectedAlertId: null,
    selectedAlertDetail: null,
    selectedSourceCode: "",
    selectedStatus: "",
    selectedDate: "",
    searchQuery: "",
    module08Enabled: false,
    aiPolishEnabled: false,
    lastReportId: null,
  };

  const $ = (id) => document.getElementById(id);

  // ---------- Utilities ----------
  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  let toastTimer = null;
  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 2800);
  }

  async function apiFetch(url, options = {}) {
    const resp = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        const err = await resp.json();
        detail = err.detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    return resp.json();
  }

  // ---------- Theme Toggle ----------
  function initTheme() {
    const saved = localStorage.getItem("ja_dashboard_theme") || "dark";
    applyTheme(saved);
    $("btnThemeToggle").addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") || "dark";
      const next = current === "dark" ? "light" : "dark";
      applyTheme(next);
      localStorage.setItem("ja_dashboard_theme", next);
      showToast(next === "dark" ? "已切换至大屏暗色指挥主题" : "已切换至日间亮色主题");
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    $("themeIcon").textContent = theme === "dark" ? "☀" : "☾";
  }

  // ---------- Mobile Pane Switcher ----------
  function switchMobilePane(paneName) {
    if (paneName === "report") {
      openReportModal();
      return;
    }
    document.querySelectorAll(".workspace .panel").forEach((p) => {
      p.classList.toggle("active-mobile-pane", p.dataset.pane === paneName);
    });
    document.querySelectorAll(".mobile-tab").forEach((t) => {
      t.classList.toggle("active", t.dataset.target === paneName);
    });
  }

  function isMobileView() {
    return window.innerWidth <= 900;
  }

  // ---------- Bootstrap & Data Loading ----------
  async function bootstrap() {
    const data = await apiFetch("/api/bootstrap");
    state.today = data.today;
    state.sources = data.sources;
    state.cameras = data.cameras;
    state.module08Enabled = !!data.settings.module_08_enabled;
    state.aiPolishEnabled = !!data.settings.ai_polish_enabled;

    $("toggleModule08").checked = state.module08Enabled;
    $("toggleAiPolish").checked = state.aiPolishEnabled;
    $("operatorIdInput").value = data.settings.default_operator_id || "ZB-01";

    // Populate Date Filter
    const dateSel = $("dateFilter");
    dateSel.innerHTML = "";
    const optToday = document.createElement("option");
    optToday.value = data.today;
    optToday.textContent = `${data.today}（今日）`;
    dateSel.appendChild(optToday);

    data.available_dates.forEach((d) => {
      if (d === data.today) return;
      const opt = document.createElement("option");
      opt.value = d;
      opt.textContent = d;
      dateSel.appendChild(opt);
    });
    const optAll = document.createElement("option");
    optAll.value = "";
    optAll.textContent = "全部日期";
    dateSel.appendChild(optAll);

    state.selectedDate = data.today;
    dateSel.value = data.today;
    $("reportDateSelect").value = data.today;

    // Populate Ingest Modal dropdowns
    $("ingestSource").innerHTML = state.sources
      .map((s) => `<option value="${s.code}">${escapeHtml(s.short_name)} - ${escapeHtml(s.name)}</option>`)
      .join("");
    $("ingestCamera").innerHTML = state.cameras
      .map((c) => `<option value="${c.camera_id}">${escapeHtml(c.camera_id)} ${escapeHtml(c.name)}</option>`)
      .join("");

    renderSourceChips();
    await reloadAll(true);
  }

  async function reloadAll(autoSelectFirst = false) {
    const camParams = new URLSearchParams();
    if (state.selectedDate) camParams.set("date", state.selectedDate);
    camParams.set("include_module_08", String(state.module08Enabled));

    const alertParams = new URLSearchParams();
    if (state.selectedDate) alertParams.set("date", state.selectedDate);
    if (state.selectedCameraId) alertParams.set("camera_id", state.selectedCameraId);
    if (state.selectedSourceCode) alertParams.set("source_code", state.selectedSourceCode);
    if (state.selectedStatus) alertParams.set("status", state.selectedStatus);
    if (state.searchQuery) alertParams.set("q", state.searchQuery);
    alertParams.set("include_module_08", String(state.module08Enabled));

    // Also fetch unfiltered-by-status/camera date summary for top KPI strip
    const kpiParams = new URLSearchParams();
    if (state.selectedDate) kpiParams.set("date", state.selectedDate);
    kpiParams.set("include_module_08", String(state.module08Enabled));

    const [cameras, alertResp, kpiResp] = await Promise.all([
      apiFetch(`/api/cameras?${camParams.toString()}`),
      apiFetch(`/api/alerts?${alertParams.toString()}`),
      apiFetch(`/api/alerts?${kpiParams.toString()}`),
    ]);

    state.cameras = cameras;
    state.alerts = alertResp.items;

    renderKpis(kpiResp.summary);
    renderMapPins();
    renderCameraInfoBar();
    renderAlertList();

    // Maintain or pick selected alert for 3-way linkage
    const stillExists = state.alerts.some((a) => a.alert_id === state.selectedAlertId);
    if (!stillExists || autoSelectFirst) {
      if (state.alerts.length > 0) {
        await selectAlert(state.alerts[0].alert_id, { fromMap: false, autoSwitchMobile: false });
      } else {
        state.selectedAlertId = null;
        state.selectedAlertDetail = null;
        renderEmptyDetail();
      }
    } else if (state.selectedAlertId) {
      await selectAlert(state.selectedAlertId, { fromMap: false, autoSwitchMobile: false });
    }
  }

  // ---------- Render KPIs ----------
  function renderKpis(summary) {
    $("kpiTotal").textContent = summary.total ?? 0;
    $("kpiPending").textContent = summary.pending ?? 0;
    $("kpiConfirmed").textContent = summary.confirmed ?? 0;
    $("kpiFalse").textContent = summary.false_positive ?? 0;
    $("kpiResolved").textContent = summary.resolved ?? 0;

    document.querySelectorAll(".kpi-card").forEach((card) => {
      card.classList.toggle("active-kpi", card.dataset.statusFilter === state.selectedStatus);
    });
  }

  // ---------- Render Source Filter Chips ----------
  function renderSourceChips() {
    const container = $("sourceChips");
    const chips = [
      `<button type="button" class="source-chip ${state.selectedSourceCode === "" ? "active" : ""}" data-code="">全部模块</button>`,
    ];
    state.sources.forEach((s) => {
      if (s.code === "08" && !state.module08Enabled) return;
      const active = state.selectedSourceCode === s.code ? "active" : "";
      chips.push(
        `<button type="button" class="source-chip ${active}" data-code="${s.code}">${escapeHtml(s.short_name)}</button>`
      );
    });
    container.innerHTML = chips.join("");
    container.querySelectorAll(".source-chip").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.selectedSourceCode = btn.dataset.code;
        renderSourceChips();
        await reloadAll(true);
      });
    });
  }

  // ---------- Render Offline Interactive SVG Map ----------
  function renderMapPins() {
    const pinsLayer = $("mapPinsLayer");
    const linksLayer = $("mapLinksLayer");
    pinsLayer.innerHTML = "";
    linksLayer.innerHTML = "";

    const activeAlertCamId = state.selectedAlertDetail ? state.selectedAlertDetail.camera_id : null;

    // Optional trajectory dashed link when viewing #07 cross-camera alert
    if (state.selectedAlertDetail && state.selectedAlertDetail.source_code === "07") {
      const idx = state.cameras.findIndex((c) => c.camera_id === activeAlertCamId);
      const nextCam = state.cameras[(idx + 1) % state.cameras.length];
      const currCam = state.cameras[idx];
      if (currCam && nextCam) {
        const line = document.createElementNS("http://www.w3.org/2000/svg", "path");
        line.setAttribute("d", `M ${currCam.map_x} ${currCam.map_y} Q ${(currCam.map_x + nextCam.map_x) / 2} ${Math.min(currCam.map_y, nextCam.map_y) - 45} ${nextCam.map_x} ${nextCam.map_y}`);
        line.setAttribute("fill", "none");
        line.setAttribute("stroke", "#3b82f6");
        line.setAttribute("stroke-width", "2.5");
        line.setAttribute("stroke-dasharray", "6 4");
        linksLayer.appendChild(line);
      }
    }

    state.cameras.forEach((cam) => {
      const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
      g.setAttribute("class", "cam-pin-group");
      g.setAttribute("data-camera-id", cam.camera_id);

      const isSelected = state.selectedCameraId === cam.camera_id;
      const isAlertLinked = activeAlertCamId === cam.camera_id;
      const pending = cam.counts.pending || 0;
      const highPending = cam.counts.high_pending || 0;

      let fill = "#10b981"; // clear
      if (highPending > 0) fill = "#ef4444";
      else if (pending > 0) fill = "#f59e0b";
      if (isSelected || isAlertLinked) {
        // Pulsing halo ring
        const pulse = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        pulse.setAttribute("cx", cam.map_x);
        pulse.setAttribute("cy", cam.map_y);
        pulse.setAttribute("r", "16");
        pulse.setAttribute("stroke", isSelected ? "#3b82f6" : fill);
        pulse.setAttribute("class", "pulse-ring");
        g.appendChild(pulse);
      } else if (highPending > 0) {
        const pulse = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        pulse.setAttribute("cx", cam.map_x);
        pulse.setAttribute("cy", cam.map_y);
        pulse.setAttribute("r", "14");
        pulse.setAttribute("stroke", "#ef4444");
        pulse.setAttribute("class", "pulse-ring");
        g.appendChild(pulse);
      }

      // Main pin circle
      const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("cx", cam.map_x);
      circle.setAttribute("cy", cam.map_y);
      circle.setAttribute("r", isSelected || isAlertLinked ? "14" : "11.5");
      circle.setAttribute("fill", fill);
      circle.setAttribute("stroke", isSelected || isAlertLinked ? "#ffffff" : "rgba(255,255,255,0.65)");
      circle.setAttribute("stroke-width", isSelected || isAlertLinked ? "3" : "1.8");
      if (isSelected || isAlertLinked) {
        circle.setAttribute("filter", "url(#pinGlow)");
      }
      g.appendChild(circle);

      // Count number inside pin
      const badgeTxt = document.createElementNS("http://www.w3.org/2000/svg", "text");
      badgeTxt.setAttribute("x", cam.map_x);
      badgeTxt.setAttribute("y", cam.map_y);
      badgeTxt.setAttribute("class", "pin-badge-text");
      badgeTxt.textContent = pending > 0 ? String(pending) : String(cam.counts.total || 0);
      g.appendChild(badgeTxt);

      // Landmark label below pin
      const lbl = document.createElementNS("http://www.w3.org/2000/svg", "text");
      lbl.setAttribute("x", cam.map_x);
      lbl.setAttribute("y", cam.map_y + 26);
      lbl.setAttribute("class", "pin-label");
      lbl.textContent = cam.landmark;
      g.appendChild(lbl);

      g.addEventListener("click", async () => {
        if (state.selectedCameraId === cam.camera_id) {
          state.selectedCameraId = null;
        } else {
          state.selectedCameraId = cam.camera_id;
        }
        await reloadAll(true);
        showToast(
          state.selectedCameraId
            ? `已联动聚焦点位：${cam.name}（${cam.counts.total} 条提示）`
            : "已恢复显示全区 10 个点位"
        );
      });

      pinsLayer.appendChild(g);
    });
  }

  function renderCameraInfoBar() {
    const btnClear = $("btnClearCamera");
    const cam = state.cameras.find((c) => c.camera_id === state.selectedCameraId)
      || (state.selectedAlertDetail
        ? state.cameras.find((c) => c.camera_id === state.selectedAlertDetail.camera_id)
        : null);

    if (state.selectedCameraId && cam) {
      btnClear.classList.remove("hidden");
      $("mapStatusText").textContent = `当前筛选点位：${cam.camera_id} ${cam.name}`;
      $("selectedCamName").textContent = `${cam.name}（${cam.zone}）`;
      $("selectedCamDesc").textContent = cam.description;
      $("selectedCamBadges").innerHTML = `
        <span class="mini-pill">总提示 ${cam.counts.total}</span>
        <span class="mini-pill">待复核 ${cam.counts.pending}</span>
        <span class="mini-pill">已处置 ${cam.counts.resolved}</span>
      `;
    } else if (cam) {
      btnClear.classList.add("hidden");
      $("mapStatusText").textContent = "点击地图点位可筛选列表；点击列表项可反查点位并切换截图";
      $("selectedCamName").textContent = `联动高亮：${cam.name}（${cam.camera_id}）`;
      $("selectedCamDesc").textContent = `${cam.zone} · ${cam.description}`;
      $("selectedCamBadges").innerHTML = `
        <span class="mini-pill">该点位 ${cam.counts.total} 条</span>
        <span class="mini-pill">待复核 ${cam.counts.pending} 条</span>
      `;
    } else {
      btnClear.classList.add("hidden");
      $("selectedCamName").textContent = `全区 ${state.cameras.length} 个重点点位在线`;
      $("selectedCamDesc").textContent = "点击任意点位图标，列表与右侧画面将同步联动";
      $("selectedCamBadges").innerHTML = "";
    }
  }

  // ---------- Render Alert List ----------
  function renderAlertList() {
    const listEl = $("alertList");
    $("listCountText").textContent = `当前显示 ${state.alerts.length} 条提示${state.selectedCameraId ? `（${state.selectedCameraId}）` : ""}`;

    if (state.alerts.length === 0) {
      listEl.innerHTML = `<div class="empty-state">当前筛选条件下暂无提示记录</div>`;
      return;
    }

    listEl.innerHTML = state.alerts
      .map((a) => {
        const selectedCls = a.alert_id === state.selectedAlertId ? "selected" : "";
        return `
          <article class="alert-item ${selectedCls}" data-alert-id="${escapeHtml(a.alert_id)}" style="border-left-color: ${escapeHtml(a.source_color)}" role="listitem">
            <div class="alert-item-top">
              <span class="source-tag" style="background:${escapeHtml(a.source_color)}">${escapeHtml(a.source_short_name)}</span>
              <span class="status-badge status-${escapeHtml(a.status)}">${escapeHtml(a.status_label)}</span>
            </div>
            <div class="alert-item-title">${escapeHtml(a.title)}</div>
            <div class="alert-item-meta">
              <span>📍 ${escapeHtml(a.camera_name || a.camera_id)}</span>
              <span>${escapeHtml(a.triggered_at.slice(11, 19))}</span>
            </div>
          </article>
        `;
      })
      .join("");

    listEl.querySelectorAll(".alert-item").forEach((card) => {
      card.addEventListener("click", async () => {
        await selectAlert(card.dataset.alertId, { fromMap: false, autoSwitchMobile: true });
      });
    });
  }

  // ---------- Select Alert (3-Way Linkage Core) ----------
  async function selectAlert(alertId, { autoSwitchMobile = false } = {}) {
    state.selectedAlertId = alertId;
    const detail = await apiFetch(`/api/alerts/${encodeURIComponent(alertId)}`);
    state.selectedAlertDetail = detail;

    // Highlight in list
    document.querySelectorAll(".alert-item").forEach((el) => {
      el.classList.toggle("selected", el.dataset.alertId === alertId);
    });

    // Sync map pulse & camera info bar
    renderMapPins();
    renderCameraInfoBar();

    // Populate detail & screenshot panel
    $("detailAlertId").textContent = `${detail.alert_id} · ${detail.camera_zone || "江岸区"}`;
    const badge = $("detailStatusBadge");
    badge.textContent = detail.status_label;
    badge.className = `status-badge status-${detail.status}`;

    $("detailScreenshot").src = detail.screenshot_path;
    $("detailSource").textContent = `${detail.source_short_name}（${detail.source_category}）`;
    $("detailCamera").textContent = `${detail.camera_name} (${detail.camera_id})`;
    $("detailTime").textContent = detail.triggered_at;
    $("detailConf").textContent = `${Math.round((detail.confidence || 0) * 100)}%（仅参考）`;
    $("detailTitle").textContent = detail.title;
    $("detailSummary").textContent = detail.summary;

    renderAuditTimeline(detail.review_actions || []);

    if (autoSwitchMobile && isMobileView()) {
      switchMobilePane("detail");
    }
  }

  function renderEmptyDetail() {
    $("detailAlertId").textContent = "暂无可复核提示";
    $("detailStatusBadge").textContent = "--";
    $("detailStatusBadge").className = "status-badge";
    $("detailScreenshot").src = "";
    $("detailSource").textContent = "--";
    $("detailCamera").textContent = "--";
    $("detailTime").textContent = "--";
    $("detailConf").textContent = "--";
    $("detailTitle").textContent = "当前条件下暂无提示";
    $("detailSummary").textContent = "可切换日期、清空点位筛选或点击右上角“接入提示”模拟新提示。";
    $("auditTimeline").innerHTML = `<div class="empty-state" style="padding:14px;">暂无审计记录</div>`;
    $("auditCount").textContent = "0 条记录";
  }

  function renderAuditTimeline(actions) {
    $("auditCount").textContent = `${actions.length} 条记录`;
    const box = $("auditTimeline");
    if (!actions.length) {
      box.innerHTML = `<div class="empty-state" style="padding:14px;">尚未进行人工复核，请点击上方“确认 / 误报 / 已处置”按钮留痕</div>`;
      return;
    }
    box.innerHTML = actions
      .slice()
      .reverse()
      .map(
        (act) => `
        <div class="audit-entry">
          <div class="audit-entry-head">
            <strong>${escapeHtml(act.from_status_label)} → ${escapeHtml(act.to_status_label)}</strong>
            <span class="audit-hash">SHA:${escapeHtml(act.audit_hash)}</span>
          </div>
          <div class="audit-note">值班员 <strong>${escapeHtml(act.operator_id)}</strong> · ${escapeHtml(act.acted_at)}</div>
          ${act.disposal_measure ? `<div class="audit-note">措施：${escapeHtml(act.disposal_measure)}</div>` : ""}
          ${act.note ? `<div class="audit-note">说明：${escapeHtml(act.note)}</div>` : ""}
        </div>
      `
      )
      .join("");
  }

  // ---------- Human Review Submit ----------
  async function handleReviewAction(actionType) {
    if (!state.selectedAlertId) {
      showToast("请先选择一条提示");
      return;
    }
    const operatorId = ($("operatorIdInput").value || "").trim() || "ZB-01";
    const note = ($("reviewNoteInput").value || "").trim();
    const disposalMeasure = ($("disposalMeasureInput").value || "").trim();

    const defaultNotes = {
      confirmed: "值班员人工核查画面确认情况属实",
      false_positive: "值班员人工核查画面确认为误报",
      resolved: "现场处置核实完毕，已闭环归档",
    };

    try {
      const res = await apiFetch(`/api/alerts/${encodeURIComponent(state.selectedAlertId)}/review`, {
        method: "POST",
        body: JSON.stringify({
          action: actionType,
          operator_id: operatorId,
          note: note || defaultNotes[actionType],
          disposal_measure: disposalMeasure,
        }),
      });
      $("reviewNoteInput").value = "";
      $("disposalMeasureInput").value = "";
      state.selectedAlertDetail = res.alert;
      showToast(`已记录【${res.alert.status_label}】操作（审计哈希 ${res.action.audit_hash}）`);
      await reloadAll(false);
    } catch (err) {
      showToast(`操作失败：${err.message}`);
    }
  }

  // ---------- Daily Report Modal ----------
  async function openReportModal() {
    $("reportModal").classList.remove("hidden");
    const targetDate = $("reportDateSelect").value || state.selectedDate || state.today;
    $("reportDateSelect").value = targetDate;
    await loadReportPreview(targetDate);
    await loadReportArchives();
  }

  async function loadReportPreview(reportDate) {
    const data = await apiFetch(
      `/api/reports/preview?report_date=${encodeURIComponent(reportDate)}&include_disabled_modules=${state.module08Enabled}`
    );
    renderReportStats(data);
  }

  function renderReportStats(s) {
    $("reportKpiGrid").innerHTML = `
      <div class="report-kpi"><div class="rk-label">当日提示总量</div><div class="rk-val">${s.total_alerts}</div></div>
      <div class="report-kpi"><div class="rk-label">人工复核率</div><div class="rk-val">${s.review_rate_pct}%</div></div>
      <div class="report-kpi"><div class="rk-label">误报率（占已复核）</div><div class="rk-val">${s.false_positive_rate_pct}%</div></div>
      <div class="report-kpi"><div class="rk-label">有效处置闭环率</div><div class="rk-val">${s.resolved_rate_pct}%</div></div>
    `;

    const srcTbody = $("reportSourceTable").querySelector("tbody");
    srcTbody.innerHTML = s.by_source
      .map(
        (r) => `
        <tr>
          <td>${escapeHtml(r.short_name)}</td>
          <td><strong>${r.total}</strong></td>
          <td>${r.pending}</td>
          <td>${r.confirmed}</td>
          <td>${r.false_positive}</td>
          <td>${r.resolved}</td>
        </tr>
      `
      )
      .join("");

    const hotTbody = $("reportHotspotTable").querySelector("tbody");
    hotTbody.innerHTML = s.hotspot_cameras.length
      ? s.hotspot_cameras
          .map(
            (c) => `
            <tr>
              <td>${escapeHtml(c.camera_name)}</td>
              <td>${escapeHtml(c.zone)}</td>
              <td><strong>${c.total}</strong></td>
              <td>${c.pending}</td>
              <td>${c.resolved}</td>
            </tr>
          `
          )
          .join("")
      : `<tr><td colspan="5">该日期暂无提示数据</td></tr>`;
  }

  async function loadReportArchives() {
    const list = await apiFetch("/api/reports?limit=8");
    const box = $("reportArchiveList");
    if (!list.length) {
      box.innerHTML = `<div class="empty-state" style="padding:10px;">暂无存档日报，点击上方按钮即可一键生成</div>`;
      return;
    }
    box.innerHTML = list
      .map(
        (r) => `
        <div class="archive-row">
          <div>
            <strong>#${r.report_id} · ${escapeHtml(r.report_date)}</strong>
            <span style="color:var(--text-secondary);margin-left:6px;">${r.total_alerts} 条 · 复核率 ${r.review_rate_pct}%</span>
          </div>
          <div style="display:flex;gap:6px;">
            <a class="btn btn-ghost btn-sm" href="/api/reports/${r.report_id}/export?fmt=md" download>MD</a>
            <a class="btn btn-ghost btn-sm" href="/api/reports/${r.report_id}/export?fmt=csv" download>CSV</a>
            <a class="btn btn-ghost btn-sm" href="/api/reports/${r.report_id}/export?fmt=html" target="_blank">HTML</a>
          </div>
        </div>
      `
      )
      .join("");
  }

  async function generateReport() {
    const reportDate = $("reportDateSelect").value || state.today;
    const useAi = $("toggleAiPolish").checked;
    const operatorId = ($("operatorIdInput").value || "").trim() || "ZB-01";
    try {
      const res = await apiFetch("/api/reports/generate", {
        method: "POST",
        body: JSON.stringify({
          report_date: reportDate,
          operator_id: operatorId,
          use_ai_polish: useAi,
          include_disabled_modules: state.module08Enabled,
        }),
      });
      state.lastReportId = res.report_id;
      renderReportStats(res.summary);

      const aiBanner = $("reportAiStatus");
      if (res.ai_status_note) {
        aiBanner.textContent = `离线安全提示：${res.ai_status_note}`;
        aiBanner.classList.remove("hidden");
      } else {
        aiBanner.classList.add("hidden");
      }

      $("reportArchiveInfo").textContent = `日报 #${res.report_id}（${res.report_date}）已存档 · 生成时间 ${res.generated_at}`;
      $("linkExportMd").href = `/api/reports/${res.report_id}/export?fmt=md`;
      $("linkExportCsv").href = `/api/reports/${res.report_id}/export?fmt=csv`;
      $("linkExportHtml").href = `/api/reports/${res.report_id}/export?fmt=html`;
      $("reportExportBar").classList.remove("hidden");

      await loadReportArchives();
      showToast(`值班日报 #${res.report_id} 已生成并存档`);
    } catch (err) {
      showToast(`日报生成失败：${err.message}`);
    }
  }

  // ---------- Event Bindings ----------
  function bindEvents() {
    $("dateFilter").addEventListener("change", async (e) => {
      state.selectedDate = e.target.value;
      await reloadAll(true);
    });

    $("statusFilter").addEventListener("change", async (e) => {
      state.selectedStatus = e.target.value;
      await reloadAll(true);
    });

    let searchTimer = null;
    $("searchInput").addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(async () => {
        state.searchQuery = e.target.value.trim();
        await reloadAll(true);
      }, 220);
    });

    document.querySelectorAll(".kpi-card").forEach((card) => {
      card.addEventListener("click", async () => {
        state.selectedStatus = card.dataset.statusFilter;
        $("statusFilter").value = state.selectedStatus;
        await reloadAll(true);
      });
    });

    $("btnClearCamera").addEventListener("click", async () => {
      state.selectedCameraId = null;
      await reloadAll(true);
    });

    $("btnRefresh").addEventListener("click", () => reloadAll(false));

    // Module #08 Toggle
    $("toggleModule08").addEventListener("change", async (e) => {
      state.module08Enabled = e.target.checked;
      await apiFetch("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({ module_08_enabled: state.module08Enabled }),
      });
      if (!state.module08Enabled && state.selectedSourceCode === "08") {
        state.selectedSourceCode = "";
      }
      renderSourceChips();
      await reloadAll(true);
      showToast(state.module08Enabled ? "已开启 #08 特殊包裹提示模块" : "已关闭 #08 特殊包裹提示模块（默认关闭）");
    });

    // Review Quick Chips
    $("quickMeasureChips").querySelectorAll(".chip-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("disposalMeasureInput").value = btn.dataset.measure;
      });
    });

    // Review Action Buttons
    $("btnActionConfirm").addEventListener("click", () => handleReviewAction("confirmed"));
    $("btnActionFalse").addEventListener("click", () => handleReviewAction("false_positive"));
    $("btnActionResolved").addEventListener("click", () => handleReviewAction("resolved"));

    // Screenshot Zoom Lightbox
    const openZoom = () => {
      if (!state.selectedAlertDetail) return;
      $("lightboxImg").src = state.selectedAlertDetail.screenshot_path;
      $("lightboxCaption").textContent = `${state.selectedAlertDetail.alert_id} | ${state.selectedAlertDetail.camera_name} | ${state.selectedAlertDetail.title}`;
      $("lightboxModal").classList.remove("hidden");
    };
    $("btnZoomScreenshot").addEventListener("click", openZoom);
    $("detailScreenshot").addEventListener("click", openZoom);
    $("btnCloseLightbox").addEventListener("click", () => $("lightboxModal").classList.add("hidden"));
    $("lightboxModal").addEventListener("click", (e) => {
      if (e.target === $("lightboxModal")) $("lightboxModal").classList.add("hidden");
    });

    // Report Modal
    $("btnOpenReport").addEventListener("click", openReportModal);
    $("btnCloseReport").addEventListener("click", () => $("reportModal").classList.add("hidden"));
    $("reportDateSelect").addEventListener("change", (e) => loadReportPreview(e.target.value));
    $("btnGenerateReport").addEventListener("click", generateReport);
    $("toggleAiPolish").addEventListener("change", async (e) => {
      state.aiPolishEnabled = e.target.checked;
      await apiFetch("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({ ai_polish_enabled: state.aiPolishEnabled }),
      });
    });

    // Ingest Modal
    $("btnOpenIngest").addEventListener("click", () => $("ingestModal").classList.remove("hidden"));
    $("btnCloseIngest").addEventListener("click", () => $("ingestModal").classList.add("hidden"));
    $("btnCancelIngest").addEventListener("click", () => $("ingestModal").classList.add("hidden"));
    $("ingestForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const created = await apiFetch("/api/alerts/ingest", {
          method: "POST",
          body: JSON.stringify({
            source_code: $("ingestSource").value,
            camera_id: $("ingestCamera").value,
            severity: $("ingestSeverity").value,
            confidence: parseFloat($("ingestConfidence").value || "0.85"),
            title: $("ingestTitle").value.trim(),
            summary: $("ingestSummary").value.trim(),
          }),
        });
        $("ingestModal").classList.add("hidden");
        $("ingestForm").reset();
        if (created.source_code === "08" && !state.module08Enabled) {
          state.module08Enabled = true;
          $("toggleModule08").checked = true;
          await apiFetch("/api/settings", { method: "PATCH", body: JSON.stringify({ module_08_enabled: true }) });
          renderSourceChips();
        }
        state.selectedAlertId = created.alert_id;
        await reloadAll(false);
        await selectAlert(created.alert_id);
        showToast(`新提示 ${created.alert_id} 已接入并进入待复核队列`);
      } catch (err) {
        showToast(`接入失败：${err.message}`);
      }
    });

    // Mobile Tabs
    document.querySelectorAll(".mobile-tab").forEach((tab) => {
      tab.addEventListener("click", () => switchMobilePane(tab.dataset.target));
    });
  }

  // ---------- Init ----------
  document.addEventListener("DOMContentLoaded", async () => {
    initTheme();
    bindEvents();
    try {
      await bootstrap();
    } catch (err) {
      showToast(`初始化失败：${err.message}`);
    }
  });
})();
