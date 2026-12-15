"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"})[char]);
}

function formatDate(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("ru-RU", {day:"2-digit", month:"2-digit", year:"numeric", hour:"2-digit", minute:"2-digit"}).format(new Date(value));
}

function showToast(message) {
  const toast = $("#toast");
  if (!toast) return;
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => { toast.hidden = true; }, 4000);
}

async function api(url, options = {}) {
  const config = {...options, headers: {...(options.headers || {})}};
  if (config.body && typeof config.body !== "string") {
    config.headers["Content-Type"] = "application/json";
    config.body = JSON.stringify(config.body);
  }
  const response = await fetch(url, config);
  if (response.status === 401 && document.body.dataset.page !== "login") {
    window.location.href = "/login";
    throw new Error("Требуется вход");
  }
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail) ? detail.map(item => item.msg).join("; ") : (detail || `Ошибка ${response.status}`);
    throw new Error(message);
  }
  return data;
}

function setBusy(form, busy, busyText = "Сохраняем…") {
  const button = $("button[type=submit]", form);
  if (!button) return;
  if (busy) {
    button.dataset.originalText = button.textContent;
    button.textContent = busyText;
  } else {
    button.textContent = button.dataset.originalText || button.textContent;
  }
  button.disabled = busy;
}

function showError(element, error) {
  if (!element) return;
  element.textContent = error instanceof Error ? error.message : String(error);
  element.hidden = false;
}

function initLogin() {
  const form = $("#login-form");
  form?.addEventListener("submit", async event => {
    event.preventDefault();
    $("#login-error").hidden = true;
    setBusy(form, true, "Проверяем…");
    const data = new FormData(form);
    try {
      await api("/api/auth/login", {method:"POST", body:{username:data.get("username"), password:data.get("password")}});
      window.location.href = "/tickets";
    } catch (error) {
      showError($("#login-error"), error);
      setBusy(form, false);
    }
  });
}

function statusBadge(status, label) {
  return `<span class="status status-${escapeHtml(status)}"><span></span>${escapeHtml(label)}</span>`;
}

function initTickets() {
  const form = $("#ticket-filters");
  if (!form) return;
  const state = {page:1, page_size:20, status:"", category_id:"", q:""};
  const params = new URLSearchParams(window.location.search);
  for (const key of ["status", "category_id", "q"]) state[key] = params.get(key) || "";
  state.page = Math.max(1, Number(params.get("page")) || 1);
  form.elements.status.value = state.status;
  form.elements.q.value = state.q;
  let categories = [];

  async function loadCategories() {
    categories = await api("/api/categories");
    for (const select of [$("#category-filter"), $("#new-ticket-category")]) {
      const first = select.options[0].outerHTML;
      select.innerHTML = first + categories.map(c => `<option value="${c.id}">${escapeHtml(c.name)} · ${c.response_minutes} мин</option>`).join("");
    }
    form.elements.category_id.value = state.category_id;
  }

  function updateUrl() {
    const next = new URLSearchParams();
    for (const key of ["status", "category_id", "q"]) if (state[key]) next.set(key, state[key]);
    if (state.page > 1) next.set("page", state.page);
    history.replaceState(null, "", `${location.pathname}${next.size ? `?${next}` : ""}`);
  }

  async function loadTickets() {
    const query = new URLSearchParams({page:String(state.page), page_size:String(state.page_size)});
    for (const key of ["status", "category_id", "q"]) if (state[key]) query.set(key, state[key]);
    $("#ticket-rows").innerHTML = '<tr><td colspan="5" class="empty-state">Загружаем заявки…</td></tr>';
    try {
      const data = await api(`/api/tickets?${query}`);
      $("#ticket-total").textContent = `${data.total} ${data.total % 10 === 1 && data.total % 100 !== 11 ? "заявка" : "заявок"}`;
      $("#query-indicator").textContent = state.q ? `запрос: ${state.q}` : "сортировка: сначала новые";
      $("#page-indicator").textContent = data.pages ? `${data.page} / ${data.pages}` : "0 / 0";
      $("#previous-page").disabled = data.page <= 1;
      $("#next-page").disabled = data.pages === 0 || data.page >= data.pages;
      if (!data.items.length) {
        $("#ticket-rows").innerHTML = '<tr><td colspan="5" class="empty-state">По заданным условиям заявок нет.</td></tr>';
      } else {
        $("#ticket-rows").innerHTML = data.items.map(ticket => `<tr>
          <td>#${ticket.id}</td>
          <td><a class="ticket-title" href="/tickets/${ticket.id}">${escapeHtml(ticket.title)}</a><span class="cell-secondary">${escapeHtml(ticket.author_name)}</span></td>
          <td>${escapeHtml(ticket.category_name)}</td>
          <td>${statusBadge(ticket.status, ticket.status_label)}</td>
          <td class="${ticket.is_overdue ? "due-overdue" : ""}">${formatDate(ticket.response_due_at)}${ticket.is_overdue ? '<span class="cell-secondary">срок нарушен</span>' : ""}</td>
        </tr>`).join("");
      }
      updateUrl();
    } catch (error) {
      $("#ticket-rows").innerHTML = `<tr><td colspan="5" class="empty-state">${escapeHtml(error.message)}</td></tr>`;
    }
  }

  async function loadMiniSummary() {
    const container = $("#mini-summary");
    if (!container) return;
    try {
      const rows = await api("/api/summary");
      container.innerHTML = rows.slice(0, 5).map(row => `<div class="mini-summary-row ${row.violated_count ? "has-violations" : ""}"><div><strong>${escapeHtml(row.name)}</strong><span>${row.open_count}</span></div><small>${row.violated_count} с нарушением · норматив ${row.response_minutes} мин</small></div>`).join("");
    } catch (error) { container.innerHTML = `<p class="muted">${escapeHtml(error.message)}</p>`; }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    state.status = form.elements.status.value;
    state.category_id = form.elements.category_id.value;
    state.q = form.elements.q.value.trim();
    state.page = 1;
    loadTickets();
  });
  $("#reset-filters").addEventListener("click", () => {
    form.reset(); state.status = ""; state.category_id = ""; state.q = ""; state.page = 1; loadTickets();
  });
  $("#previous-page").addEventListener("click", () => { if (state.page > 1) { state.page--; loadTickets(); window.scrollTo({top:0,behavior:"smooth"}); } });
  $("#next-page").addEventListener("click", () => { state.page++; loadTickets(); window.scrollTo({top:0,behavior:"smooth"}); });

  const dialog = $("#new-ticket-dialog");
  $("#open-new-ticket").addEventListener("click", () => dialog.showModal());
  for (const id of ["#close-new-ticket", "#cancel-new-ticket"]) $(id).addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
  const createForm = $("#new-ticket-form");
  createForm.addEventListener("submit", async event => {
    event.preventDefault(); $("#new-ticket-error").hidden = true; setBusy(createForm, true, "Отправляем…");
    const data = new FormData(createForm);
    try {
      const ticket = await api("/api/tickets", {method:"POST", body:{title:data.get("title"), description:data.get("description"), category_id:Number(data.get("category_id"))}});
      window.location.href = `/tickets/${ticket.id}`;
    } catch (error) { showError($("#new-ticket-error"), error); setBusy(createForm, false); }
  });

  Promise.all([loadCategories(), loadTickets(), loadMiniSummary()]).catch(error => showToast(error.message));
}

function initSummary() {
  if (!$("#summary-rows")) return;
  async function loadSummary() {
    const button = $("#refresh-summary"); button.disabled = true;
    try {
      const [rows, health] = await Promise.all([api("/api/summary"), api("/api/health")]);
      const open = rows.reduce((sum, row) => sum + row.open_count, 0);
      const violated = rows.reduce((sum, row) => sum + row.violated_count, 0);
      $("#summary-open").textContent = open;
      $("#summary-violated").textContent = violated;
      $("#summary-share").textContent = open ? `${(violated / open * 100).toFixed(1)} %` : "0 %";
      $("#summary-strategy").textContent = health.summary_strategy;
      $("#summary-rows").innerHTML = rows.map(row => `<tr><td><strong>${escapeHtml(row.name)}</strong></td><td>${row.response_minutes} мин</td><td>${row.open_count}</td><td class="${row.violated_count ? "violation-value" : ""}">${row.violated_count}</td><td>${row.open_count ? (row.violated_count / row.open_count * 100).toFixed(1) : "0.0"} %</td></tr>`).join("");
    } catch (error) { showToast(error.message); }
    finally { button.disabled = false; }
  }
  $("#refresh-summary").addEventListener("click", loadSummary);
  loadSummary();
}

function initTicket() {
  const detail = $(".detail-layout");
  if (!detail) return;
  const ticketId = Number(detail.dataset.ticketId);
  const commentForm = $("#comment-form");
  commentForm?.addEventListener("submit", async event => {
    event.preventDefault(); $("#comment-error").hidden = true; setBusy(commentForm, true, "Отправляем…");
    try {
      await api(`/api/tickets/${ticketId}/comments`, {method:"POST", body:{body:new FormData(commentForm).get("body")}});
      window.location.reload();
    } catch (error) { showError($("#comment-error"), error); setBusy(commentForm, false); }
  });
  const statusForm = $("#status-form");
  statusForm?.addEventListener("submit", async event => {
    event.preventDefault(); $("#status-error").hidden = true; setBusy(statusForm, true, "Сохраняем…");
    try {
      await api(`/api/tickets/${ticketId}/status`, {method:"PATCH", body:{status:new FormData(statusForm).get("status")}});
      showToast("Статус сохранён"); window.location.reload();
    } catch (error) { showError($("#status-error"), error); setBusy(statusForm, false); }
  });
}

$("#logout-button")?.addEventListener("click", async () => {
  try { await api("/api/auth/logout", {method:"POST"}); } finally { window.location.href = "/login"; }
});

initLogin();
initTickets();
initSummary();
initTicket();
