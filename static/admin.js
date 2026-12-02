/**
 * Barber Admin Dashboard logic.
 */
const adminState = {
  pin: sessionStorage.getItem("barber_admin_pin") || "",
  activeTab: "bookings",
  filterMode: "today",
  filterDate: "",
  filterStatus: "all",
  settings: null,
  bookings: [],
  todayStats: null,
  services: [],
  hours: [],
  blocks: [],
};

function todayIso() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showAlert(msg, type = "success") {
  const el = document.getElementById("adminAlert");
  el.className = `alert alert-${type}`;
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3500);
}

async function apiFetch(url, options = {}) {
  const headers = {
    ...(options.headers || {}),
    "X-Admin-Pin": adminState.pin,
  };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const resp = await fetch(url, { ...options, headers });
  if (resp.status === 401) {
    sessionStorage.removeItem("barber_admin_pin");
    adminState.pin = "";
    showLoginScreen();
    throw new Error("Unauthorized");
  }
  return resp;
}

function applyAdminTranslations() {
  const lang = getLang();
  document.title = t("adminTitle");
  document.getElementById("adminHeaderTitle").textContent = t("adminTitle");
  document.getElementById("langBtn").textContent = t("langToggle");
  document.getElementById("customerLink").textContent = t("customerLink");
  document.getElementById("logoutBtn").textContent = t("logoutBtn");
  document.getElementById("loginTitle").textContent = t("adminLoginTitle");
  document.getElementById("pinHint").textContent = t("adminPinHint");
  document.getElementById("lblPin").textContent = t("adminPinLabel");
  document.getElementById("loginBtn").textContent = t("loginBtn");

  document.getElementById("tabBookingsBtn").textContent = t("tabBookings");
  document.getElementById("tabWalkinBtn").textContent = t("tabWalkin");
  document.getElementById("tabServicesBtn").textContent = t("tabServices");
  document.getElementById("tabHoursBtn").textContent = t("tabHours");
  document.getElementById("tabSettingsBtn").textContent = t("tabSettings");

  document.getElementById("fltToday").textContent = t("filterToday");
  document.getElementById("fltUpcoming").textContent = t("filterUpcoming");
  document.getElementById("fltAll").textContent = t("filterAll");

  const statusSel = document.getElementById("fltStatusSelect");
  statusSel.options[0].textContent = t("filterAll");
  statusSel.options[1].textContent = I18N[lang].statusLabels.confirmed;
  statusSel.options[2].textContent = I18N[lang].statusLabels.completed;
  statusSel.options[3].textContent = I18N[lang].statusLabels.cancelled;
  statusSel.options[4].textContent = I18N[lang].statusLabels.no_show;

  document.getElementById("walkinTitle").textContent = t("addWalkinTitle");
  document.getElementById("lblWalkinService").textContent = t("service");
  document.getElementById("lblWalkinDate").textContent = t("date");
  document.getElementById("lblWalkinTime").textContent = t("time");
  document.getElementById("lblWalkinName").textContent = t("customerName");
  document.getElementById("lblWalkinPhone").textContent = t("customerPhone");
  document.getElementById("lblWalkinNotes").textContent = t("notes");
  document.getElementById("walkinSubmitBtn").textContent = t("confirmBookingBtn");

  document.getElementById("servicesPaneTitle").textContent = t("tabServices");
  document.getElementById("lblSvcNameAr").textContent = t("serviceNameAr");
  document.getElementById("lblSvcNameEn").textContent = t("serviceNameEn");
  document.getElementById("lblSvcDuration").textContent = t("serviceDuration");
  document.getElementById("lblSvcPrice").textContent = t("servicePrice");
  document.getElementById("lblSvcDescAr").textContent = t("serviceDescAr");
  document.getElementById("lblSvcDescEn").textContent = t("serviceDescEn");
  document.getElementById("lblSvcActive").textContent = t("serviceActive");
  document.getElementById("svcSaveBtn").textContent = t("saveBtn");
  document.getElementById("svcCancelEditBtn").textContent = t("cancelEditBtn");

  document.getElementById("hoursPaneTitle").textContent = t("workingHoursTitle");
  document.getElementById("saveHoursBtn").textContent = t("saveHoursBtn");
  document.getElementById("blocksPaneTitle").textContent = t("blocksTitle");
  document.getElementById("lblBlockDate").textContent = t("blockDate");
  document.getElementById("lblBlockAllDay").textContent = t("allDayBlock");
  document.getElementById("lblBlockStart").textContent = t("openTime");
  document.getElementById("lblBlockEnd").textContent = t("closeTime");
  document.getElementById("lblBlockReason").textContent = t("blockReason");
  document.getElementById("addBlockBtn").textContent = t("addBlockBtn");

  document.getElementById("settingsPaneTitle").textContent = t("settingsTitle");
  document.getElementById("lblShopNameAr").textContent = t("shopNameAr");
  document.getElementById("lblShopNameEn").textContent = t("shopNameEn");
  document.getElementById("lblBarberNameAr").textContent = t("barberNameAr");
  document.getElementById("lblBarberNameEn").textContent = t("barberNameEn");
  document.getElementById("lblBarberPhone").textContent = t("barberPhone");
  document.getElementById("lblCurrency").textContent = t("currency");
  document.getElementById("lblSlotStep").textContent = t("slotStep");
  document.getElementById("lblMaxDays").textContent = t("maxAdvanceDays");
  document.getElementById("lblNewPin").textContent = t("newPinLabel");
  document.getElementById("saveSettingsBtn").textContent = t("saveBtn");

  if (adminState.settings) {
    const s = adminState.settings;
    document.getElementById("adminShopSubtitle").textContent =
      lang === "ar" ? `${s.shop_name_ar} • ${s.barber_name_ar}` : `${s.shop_name_en} • ${s.barber_name_en}`;
  }
}

function showLoginScreen() {
  document.getElementById("loginPanel").classList.remove("hidden");
  document.getElementById("dashboard").classList.add("hidden");
  document.getElementById("logoutBtn").classList.add("hidden");
}

function showDashboard() {
  document.getElementById("loginPanel").classList.add("hidden");
  document.getElementById("dashboard").classList.remove("hidden");
  document.getElementById("logoutBtn").classList.remove("hidden");
}

function renderStats() {
  const stats = adminState.todayStats;
  if (!stats) return;
  const currency = adminState.settings?.currency || "";
  document.getElementById("statsGrid").innerHTML = `
    <div class="stat-card">
      <div class="stat-label">${t("todayConfirmed")}</div>
      <div class="stat-value">${stats.confirmed}</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">${t("todayCompleted")}</div>
      <div class="stat-value" style="color: var(--green);">${stats.completed}</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">${t("todayRevenue")}</div>
      <div class="stat-value">${escapeHtml(formatPrice(stats.expected_revenue, currency))}</div>
    </div>
  `;
}

function renderBookings() {
  const list = document.getElementById("adminBookingsList");
  list.innerHTML = "";
  if (adminState.bookings.length === 0) {
    list.innerHTML = `<p class="muted">${t("noBookings")}</p>`;
    return;
  }

  const lang = getLang();
  const currency = adminState.settings?.currency || "";

  for (const bk of adminState.bookings) {
    const row = document.createElement("div");
    row.className = "booking-item";
    const svcName = lang === "ar" ? bk.service_name_ar : bk.service_name_en;
    const statusText = I18N[lang].statusLabels[bk.status] || bk.status;

    const waText = lang === "ar"
      ? `مرحباً ${bk.customer_name}، تذكير بموعد الحلاقة (${svcName}) يوم ${bk.booking_date} الساعة ${formatTime12h(bk.start_time)}. رمز الحجز: ${bk.booking_code}`
      : `Hello ${bk.customer_name}, reminder for your haircut (${svcName}) on ${bk.booking_date} at ${formatTime12h(bk.start_time)}. Code: ${bk.booking_code}`;
    const waUrl = buildWhatsAppUrl(bk.customer_phone, waText);

    row.innerHTML = `
      <div class="booking-info">
        <h4>
          <span class="code-pill" style="font-size: 0.85rem; padding: 2px 10px;">${escapeHtml(bk.booking_code)}</span>
          <span class="status-badge status-${bk.status}">${statusText}</span>
          <span>${escapeHtml(bk.customer_name)}</span>
        </h4>
        <p>✂ ${escapeHtml(svcName)} (${bk.duration_minutes} ${t("minutes")}) • 💰 ${escapeHtml(formatPrice(bk.price, currency))}</p>
        <p>📅 <span dir="ltr">${bk.booking_date}</span> • 🕒 ${formatTime12h(bk.start_time)} - ${formatTime12h(bk.end_time)} • 📞 <span dir="ltr">${escapeHtml(bk.customer_phone)}</span></p>
        ${bk.notes ? `<p>📝 ${escapeHtml(bk.notes)}</p>` : ""}
      </div>
      <div class="booking-actions"></div>
    `;

    const actions = row.querySelector(".booking-actions");
    if (bk.status === "confirmed") {
      const compBtn = document.createElement("button");
      compBtn.className = "btn btn-success btn-sm";
      compBtn.textContent = t("markCompleted");
      compBtn.onclick = () => updateBookingStatus(bk.id, "completed");

      const noShowBtn = document.createElement("button");
      noShowBtn.className = "btn btn-sm";
      noShowBtn.textContent = t("markNoShow");
      noShowBtn.onclick = () => updateBookingStatus(bk.id, "no_show");

      const cancelBtn = document.createElement("button");
      cancelBtn.className = "btn btn-danger btn-sm";
      cancelBtn.textContent = t("cancelBtn");
      cancelBtn.onclick = () => updateBookingStatus(bk.id, "cancelled");

      actions.append(compBtn, noShowBtn, cancelBtn);
    }

    if (waUrl) {
      const waBtn = document.createElement("a");
      waBtn.className = "btn btn-whatsapp btn-sm";
      waBtn.href = waUrl;
      waBtn.target = "_blank";
      waBtn.rel = "noopener";
      waBtn.textContent = t("whatsappRemind");
      actions.appendChild(waBtn);
    }

    const delBtn = document.createElement("button");
    delBtn.className = "btn btn-sm";
    delBtn.textContent = t("deleteBtn");
    delBtn.onclick = () => deleteBooking(bk.id);
    actions.appendChild(delBtn);

    list.appendChild(row);
  }
}

async function updateBookingStatus(id, status) {
  await apiFetch(`/api/admin/bookings/${id}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
  await loadBookings();
}

async function deleteBooking(id) {
  await apiFetch(`/api/admin/bookings/${id}`, { method: "DELETE" });
  await loadBookings();
}

async function loadBookings() {
  const params = new URLSearchParams();
  if (adminState.filterMode === "today") params.set("date", todayIso());
  else if (adminState.filterMode === "upcoming") params.set("upcoming", "1");
  else if (adminState.filterMode === "date" && adminState.filterDate) params.set("date", adminState.filterDate);
  if (adminState.filterStatus !== "all") params.set("status", adminState.filterStatus);

  const resp = await apiFetch(`/api/admin/bookings?${params.toString()}`);
  const data = await resp.json();
  adminState.bookings = data.bookings || [];
  adminState.todayStats = data.today_stats;
  renderStats();
  renderBookings();
}

async function loadServices() {
  const resp = await apiFetch("/api/admin/services");
  const data = await resp.json();
  adminState.services = data.services || [];
  renderServicesList();
  populateWalkinServices();
}

function populateWalkinServices() {
  const sel = document.getElementById("walkinService");
  const lang = getLang();
  sel.innerHTML = "";
  for (const s of adminState.services.filter((x) => x.active)) {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = `${lang === "ar" ? s.name_ar : s.name_en} (${s.duration_minutes} ${t("minutes")})`;
    sel.appendChild(opt);
  }
}

async function refreshWalkinTimes() {
  const serviceId = document.getElementById("walkinService").value;
  const dateVal = document.getElementById("walkinDate").value;
  const sel = document.getElementById("walkinTime");
  sel.innerHTML = "";
  if (!serviceId || !dateVal) return;

  const resp = await fetch(`/api/availability?service_id=${serviceId}&date=${encodeURIComponent(dateVal)}`);
  const data = await resp.json();
  const openSlots = (data.slots || []).filter((s) => s.available);
  if (openSlots.length === 0) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = t("noSlotsOpen");
    sel.appendChild(opt);
    return;
  }
  for (const s of openSlots) {
    const opt = document.createElement("option");
    opt.value = s.start_time;
    opt.textContent = formatTime12h(s.start_time);
    sel.appendChild(opt);
  }
}

function renderServicesList() {
  const list = document.getElementById("adminServicesList");
  list.innerHTML = "";
  const currency = adminState.settings?.currency || "";
  const lang = getLang();

  for (const s of adminState.services) {
    const item = document.createElement("div");
    item.className = "booking-item";
    item.innerHTML = `
      <div class="booking-info">
        <h4>
          <span>${escapeHtml(lang === "ar" ? s.name_ar : s.name_en)}</span>
          <span class="status-badge ${s.active ? "status-completed" : "status-cancelled"}">${s.active ? "Active" : "Hidden"}</span>
        </h4>
        <p>${escapeHtml(lang === "ar" ? s.description_ar : s.description_en)}</p>
        <p>⏱ ${s.duration_minutes} ${t("minutes")} • 💰 ${escapeHtml(formatPrice(s.price, currency))}</p>
      </div>
      <div class="booking-actions">
        <button class="btn btn-sm edit-svc-btn" type="button">Edit</button>
        <button class="btn btn-danger btn-sm del-svc-btn" type="button">${t("deleteBtn")}</button>
      </div>
    `;
    item.querySelector(".edit-svc-btn").onclick = () => {
      document.getElementById("svcId").value = s.id;
      document.getElementById("svcNameAr").value = s.name_ar;
      document.getElementById("svcNameEn").value = s.name_en;
      document.getElementById("svcDescAr").value = s.description_ar;
      document.getElementById("svcDescEn").value = s.description_en;
      document.getElementById("svcDuration").value = s.duration_minutes;
      document.getElementById("svcPrice").value = s.price;
      document.getElementById("svcActive").checked = Boolean(s.active);
      document.getElementById("svcCancelEditBtn").classList.remove("hidden");
    };
    item.querySelector(".del-svc-btn").onclick = async () => {
      await apiFetch(`/api/admin/services/${s.id}`, { method: "DELETE" });
      await loadServices();
    };
    list.appendChild(item);
  }
}

async function loadHoursAndBlocks() {
  const [hResp, bResp] = await Promise.all([
    apiFetch("/api/admin/hours"),
    apiFetch("/api/admin/blocks"),
  ]);
  adminState.hours = (await hResp.json()).working_hours || [];
  adminState.blocks = (await bResp.json()).blocks || [];
  renderHoursRows();
  renderBlocksList();
}

function renderHoursRows() {
  const container = document.getElementById("hoursRows");
  container.innerHTML = "";
  const names = I18N[getLang()].weekdaysFull;

  for (const h of adminState.hours) {
    const row = document.createElement("div");
    row.className = "hours-row";
    row.dataset.weekday = h.weekday;
    row.innerHTML = `
      <strong>${names[h.weekday]}</strong>
      <label class="toggle-label">
        <input type="checkbox" class="hr-open" ${h.is_open ? "checked" : ""} />
        <span>${t("dayOpen")}</span>
      </label>
      <div class="field"><label>${t("openTime")}</label><input type="time" class="input hr-start" value="${h.open_time}" /></div>
      <div class="field"><label>${t("closeTime")}</label><input type="time" class="input hr-end" value="${h.close_time}" /></div>
      <div class="field"><label>${t("breakStart")}</label><input type="time" class="input hr-bstart" value="${h.break_start || ""}" /></div>
      <div class="field"><label>${t("breakEnd")}</label><input type="time" class="input hr-bend" value="${h.break_end || ""}" /></div>
    `;
    container.appendChild(row);
  }
}

function renderBlocksList() {
  const list = document.getElementById("blocksList");
  list.innerHTML = "";
  if (adminState.blocks.length === 0) {
    list.innerHTML = `<p class="muted">${t("noBlocks")}</p>`;
    return;
  }
  for (const b of adminState.blocks) {
    const item = document.createElement("div");
    item.className = "booking-item";
    const timeRange = b.all_day ? t("allDayBlock") : `${formatTime12h(b.start_time)} - ${formatTime12h(b.end_time)}`;
    item.innerHTML = `
      <div class="booking-info">
        <h4><span dir="ltr">${b.block_date}</span> • ${timeRange}</h4>
        ${b.reason ? `<p>${escapeHtml(b.reason)}</p>` : ""}
      </div>
      <div class="booking-actions">
        <button class="btn btn-danger btn-sm" type="button">${t("deleteBtn")}</button>
      </div>
    `;
    item.querySelector("button").onclick = async () => {
      await apiFetch(`/api/admin/blocks/${b.id}`, { method: "DELETE" });
      await loadHoursAndBlocks();
    };
    list.appendChild(item);
  }
}

async function loadSettings() {
  const resp = await apiFetch("/api/admin/settings");
  const data = await resp.json();
  adminState.settings = data.settings;
  const s = adminState.settings;
  document.getElementById("setShopNameAr").value = s.shop_name_ar;
  document.getElementById("setShopNameEn").value = s.shop_name_en;
  document.getElementById("setBarberNameAr").value = s.barber_name_ar;
  document.getElementById("setBarberNameEn").value = s.barber_name_en;
  document.getElementById("setBarberPhone").value = s.barber_phone;
  document.getElementById("setCurrency").value = s.currency;
  document.getElementById("setSlotStep").value = String(s.slot_step_minutes);
  document.getElementById("setMaxDays").value = String(s.max_advance_days);
  document.getElementById("setAdminPin").value = s.admin_pin;
  applyAdminTranslations();
}

async function loadAllDashboardData() {
  showDashboard();
  await loadSettings();
  await Promise.all([loadBookings(), loadServices(), loadHoursAndBlocks()]);
  document.getElementById("walkinDate").value = todayIso();
  document.getElementById("blockDate").value = todayIso();
  await refreshWalkinTimes();
}

function switchAdminTab(tab) {
  adminState.activeTab = tab;
  document.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tab);
  });
  ["bookings", "walkin", "services", "hours", "settings"].forEach((name) => {
    document.getElementById(`pane-${name}`).classList.toggle("hidden", name !== tab);
  });
}

async function init() {
  setLang(getLang());
  applyAdminTranslations();

  document.getElementById("langBtn").addEventListener("click", () => {
    setLang(getLang() === "ar" ? "en" : "ar");
    applyAdminTranslations();
    renderStats();
    renderBookings();
    renderServicesList();
    populateWalkinServices();
    renderHoursRows();
    renderBlocksList();
  });

  document.getElementById("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const pin = document.getElementById("pinInput").value.trim();
    const errEl = document.getElementById("loginError");
    errEl.classList.add("hidden");
    const resp = await fetch("/api/admin/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    });
    if (!resp.ok) {
      errEl.textContent = t("wrongPin");
      errEl.classList.remove("hidden");
      return;
    }
    adminState.pin = pin;
    sessionStorage.setItem("barber_admin_pin", pin);
    await loadAllDashboardData();
  });

  document.getElementById("logoutBtn").addEventListener("click", () => {
    sessionStorage.removeItem("barber_admin_pin");
    adminState.pin = "";
    showLoginScreen();
  });

  document.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchAdminTab(btn.dataset.tab));
  });

  // Booking filters
  ["today", "upcoming", "all"].forEach((mode) => {
    const btnId = mode === "today" ? "fltToday" : mode === "upcoming" ? "fltUpcoming" : "fltAll";
    document.getElementById(btnId).addEventListener("click", async () => {
      adminState.filterMode = mode;
      document.getElementById("fltDateInput").value = "";
      ["fltToday", "fltUpcoming", "fltAll"].forEach((id) =>
        document.getElementById(id).classList.toggle("btn-primary", id === btnId)
      );
      await loadBookings();
    });
  });

  document.getElementById("fltDateInput").addEventListener("change", async (e) => {
    if (!e.target.value) return;
    adminState.filterMode = "date";
    adminState.filterDate = e.target.value;
    ["fltToday", "fltUpcoming", "fltAll"].forEach((id) =>
      document.getElementById(id).classList.remove("btn-primary")
    );
    await loadBookings();
  });

  document.getElementById("fltStatusSelect").addEventListener("change", async (e) => {
    adminState.filterStatus = e.target.value;
    await loadBookings();
  });

  // Walk-in form
  document.getElementById("walkinService").addEventListener("change", refreshWalkinTimes);
  document.getElementById("walkinDate").addEventListener("change", refreshWalkinTimes);
  document.getElementById("walkinForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const startTime = document.getElementById("walkinTime").value;
    if (!startTime) return;
    const resp = await apiFetch("/api/admin/bookings", {
      method: "POST",
      body: JSON.stringify({
        service_id: Number(document.getElementById("walkinService").value),
        booking_date: document.getElementById("walkinDate").value,
        start_time: startTime,
        customer_name: document.getElementById("walkinName").value.trim(),
        customer_phone: document.getElementById("walkinPhone").value.trim(),
        notes: document.getElementById("walkinNotes").value.trim(),
      }),
    });
    if (resp.ok) {
      showAlert(t("savedSuccess"));
      document.getElementById("walkinName").value = "";
      document.getElementById("walkinPhone").value = "";
      document.getElementById("walkinNotes").value = "";
      await Promise.all([loadBookings(), refreshWalkinTimes()]);
    } else {
      showAlert(t("slotTakenError"), "error");
    }
  });

  // Service form
  document.getElementById("svcCancelEditBtn").addEventListener("click", () => {
    document.getElementById("serviceForm").reset();
    document.getElementById("svcId").value = "";
    document.getElementById("svcActive").checked = true;
    document.getElementById("svcCancelEditBtn").classList.add("hidden");
  });

  document.getElementById("serviceForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const svcId = document.getElementById("svcId").value;
    const payload = {
      name_ar: document.getElementById("svcNameAr").value.trim(),
      name_en: document.getElementById("svcNameEn").value.trim(),
      description_ar: document.getElementById("svcDescAr").value.trim(),
      description_en: document.getElementById("svcDescEn").value.trim(),
      duration_minutes: Number(document.getElementById("svcDuration").value),
      price: Number(document.getElementById("svcPrice").value),
      active: document.getElementById("svcActive").checked,
    };
    const url = svcId ? `/api/admin/services/${svcId}` : "/api/admin/services";
    const method = svcId ? "PUT" : "POST";
    const resp = await apiFetch(url, { method, body: JSON.stringify(payload) });
    if (resp.ok) {
      showAlert(t("savedSuccess"));
      document.getElementById("serviceForm").reset();
      document.getElementById("svcId").value = "";
      document.getElementById("svcActive").checked = true;
      document.getElementById("svcCancelEditBtn").classList.add("hidden");
      await loadServices();
    }
  });

  // Working hours form
  document.getElementById("hoursForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const rows = Array.from(document.querySelectorAll("#hoursRows .hours-row"));
    const working_hours = rows.map((r) => ({
      weekday: Number(r.dataset.weekday),
      is_open: r.querySelector(".hr-open").checked,
      open_time: r.querySelector(".hr-start").value,
      close_time: r.querySelector(".hr-end").value,
      break_start: r.querySelector(".hr-bstart").value,
      break_end: r.querySelector(".hr-bend").value,
    }));
    const resp = await apiFetch("/api/admin/hours", {
      method: "PUT",
      body: JSON.stringify({ working_hours }),
    });
    if (resp.ok) showAlert(t("savedSuccess"));
  });

  // Block form
  document.getElementById("blockAllDay").addEventListener("change", (e) => {
    document.querySelectorAll(".block-time-field").forEach((el) => {
      el.classList.toggle("hidden", e.target.checked);
    });
  });

  document.getElementById("blockForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const all_day = document.getElementById("blockAllDay").checked;
    const resp = await apiFetch("/api/admin/blocks", {
      method: "POST",
      body: JSON.stringify({
        block_date: document.getElementById("blockDate").value,
        all_day,
        start_time: all_day ? "" : document.getElementById("blockStart").value,
        end_time: all_day ? "" : document.getElementById("blockEnd").value,
        reason: document.getElementById("blockReason").value.trim(),
      }),
    });
    if (resp.ok) {
      showAlert(t("savedSuccess"));
      document.getElementById("blockReason").value = "";
      await loadHoursAndBlocks();
    }
  });

  // Settings form
  document.getElementById("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const newPin = document.getElementById("setAdminPin").value.trim();
    const resp = await apiFetch("/api/admin/settings", {
      method: "PUT",
      body: JSON.stringify({
        shop_name_ar: document.getElementById("setShopNameAr").value.trim(),
        shop_name_en: document.getElementById("setShopNameEn").value.trim(),
        barber_name_ar: document.getElementById("setBarberNameAr").value.trim(),
        barber_name_en: document.getElementById("setBarberNameEn").value.trim(),
        barber_phone: document.getElementById("setBarberPhone").value.trim(),
        currency: document.getElementById("setCurrency").value.trim(),
        slot_step_minutes: Number(document.getElementById("setSlotStep").value),
        max_advance_days: Number(document.getElementById("setMaxDays").value),
        admin_pin: newPin,
      }),
    });
    if (resp.ok) {
      adminState.pin = newPin;
      sessionStorage.setItem("barber_admin_pin", newPin);
      showAlert(t("savedSuccess"));
      await loadSettings();
    }
  });

  if (adminState.pin) {
    try {
      await loadAllDashboardData();
    } catch {
      showLoginScreen();
    }
  } else {
    showLoginScreen();
  }
}

init();
