/**
 * Customer Booking & Manage Booking SPA logic.
 */
const state = {
  settings: null,
  services: [],
  selectedServiceId: null,
  selectedDate: null,
  selectedSlot: null,
  summaryDays: [],
  availability: null,
  showUnavailable: false,
  confirmedBooking: null,
  activeTab: "book",
  reschedulingCode: null,
  rescheduleDate: null,
  rescheduleSlots: [],
  rescheduleSelectedTime: null,
};

function todayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function addDaysIso(baseIso, offset) {
  const d = new Date(`${baseIso}T00:00:00`);
  d.setDate(d.getDate() + offset);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function serviceName(svc) {
  return getLang() === "ar" ? svc.name_ar : svc.name_en;
}

function serviceDesc(svc) {
  return getLang() === "ar" ? svc.description_ar : svc.description_en;
}

function getSelectedService() {
  return state.services.find((s) => s.id === state.selectedServiceId) || null;
}

function applyTranslations() {
  const lang = getLang();
  document.title = state.settings
    ? (lang === "ar" ? state.settings.shop_name_ar : state.settings.shop_name_en)
    : t("appTagline");

  if (state.settings) {
    document.getElementById("shopName").textContent =
      lang === "ar" ? state.settings.shop_name_ar : state.settings.shop_name_en;
    const barber = lang === "ar" ? state.settings.barber_name_ar : state.settings.barber_name_en;
    document.getElementById("shopSubtitle").textContent =
      `${t("barberLabel")}: ${barber} • ${t("appTagline")}`;
  }

  document.getElementById("langBtn").textContent = t("langToggle");
  document.getElementById("adminLink").textContent = t("adminLink");
  document.getElementById("tabBookBtn").textContent = t("tabBook");
  document.getElementById("tabManageBtn").textContent = t("tabManage");
  document.getElementById("step1Title").textContent = t("step1Title");
  document.getElementById("step2Title").textContent = t("step2Title");
  document.getElementById("step3Title").textContent = t("step3Title");
  document.getElementById("step4Title").textContent = t("step4Title");
  document.getElementById("showUnavailableLabel").textContent = t("showUnavailable");
  document.getElementById("lblCustomerName").textContent = t("customerName");
  document.getElementById("customerName").placeholder = t("customerNamePlaceholder");
  document.getElementById("lblCustomerPhone").textContent = t("customerPhone");
  document.getElementById("customerPhone").placeholder = t("customerPhonePlaceholder");
  document.getElementById("lblNotes").textContent = t("notes");
  document.getElementById("customerNotes").placeholder = t("notesPlaceholder");
  document.getElementById("confirmBtn").textContent = t("confirmBookingBtn");
  document.getElementById("confirmedTitle").textContent = t("bookingConfirmedTitle");
  document.getElementById("confirmedCodeLabel").textContent = t("bookingCodeLabel");
  document.getElementById("copyCodeBtn").textContent = t("copyCode");
  document.getElementById("whatsappConfirmLink").textContent = t("whatsappConfirmBtn");
  document.getElementById("manageThisBtn").textContent = t("manageThisBooking");
  document.getElementById("bookAnotherBtn").textContent = t("bookAnother");
  document.getElementById("lookupTitle").textContent = t("lookupTitle");
  document.getElementById("lookupHint").textContent = t("lookupHint");
  document.getElementById("lblLookupCode").textContent = t("lookupCodePlaceholder");
  document.getElementById("lookupCode").placeholder = "BRB-XXXXX";
  document.getElementById("lblLookupPhone").textContent = t("lookupPhonePlaceholder");
  document.getElementById("lookupPhone").placeholder = "0770...";
  document.getElementById("searchBtn").textContent = t("searchBtn");
}

function renderServices() {
  const grid = document.getElementById("servicesGrid");
  const currency = state.settings?.currency || "";
  grid.innerHTML = "";
  for (const svc of state.services) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = `service-card${svc.id === state.selectedServiceId ? " selected" : ""}`;
    card.innerHTML = `
      <div>
        <h3 class="service-name">${escapeHtml(serviceName(svc))}</h3>
        <p class="service-desc">${escapeHtml(serviceDesc(svc) || "")}</p>
      </div>
      <div class="service-meta">
        <span class="duration-tag">⏱ ${svc.duration_minutes} ${t("minutes")}</span>
        <span class="price-tag">${escapeHtml(formatPrice(svc.price, currency))}</span>
      </div>
    `;
    card.addEventListener("click", async () => {
      state.selectedServiceId = svc.id;
      state.selectedSlot = null;
      renderServices();
      await loadAvailabilitySummary();
      await loadDayAvailability();
      renderSummary();
    });
    grid.appendChild(card);
  }
}

function renderDateStrip() {
  const strip = document.getElementById("dateStrip");
  strip.innerHTML = "";
  const today = todayIso();
  const tomorrow = addDaysIso(today, 1);
  const weekdays = I18N[getLang()].weekdaysShort;

  for (const d of state.summaryDays) {
    const pill = document.createElement("button");
    pill.type = "button";
    const isSelected = d.date === state.selectedDate;
    pill.className = `date-pill${isSelected ? " selected" : ""}${!d.is_open ? " closed" : ""}`;

    let dayLabel = weekdays[pythonWeekdayFromIso(d.date)];
    if (d.date === today) dayLabel = t("today");
    else if (d.date === tomorrow) dayLabel = t("tomorrow");

    const [, month, dayNum] = d.date.split("-");
    let badgeHtml;
    if (!d.is_open) {
      badgeHtml = `<span class="avail-badge none">${t("closedLabel")}</span>`;
    } else if (d.available_count === 0) {
      badgeHtml = `<span class="avail-badge none">${t("fullLabel")}</span>`;
    } else {
      badgeHtml = `<span class="avail-badge open">${t("availableCount", { n: d.available_count })}</span>`;
    }

    pill.innerHTML = `
      <span class="day-label">${dayLabel}</span>
      <span class="date-num">${dayNum}/${month}</span>
      ${badgeHtml}
    `;
    pill.addEventListener("click", async () => {
      state.selectedDate = d.date;
      state.selectedSlot = null;
      document.getElementById("dateInput").value = d.date;
      renderDateStrip();
      await loadDayAvailability();
      renderSummary();
    });
    strip.appendChild(pill);
  }
}

function renderSlots() {
  const container = document.getElementById("slotsContainer");
  container.innerHTML = "";

  if (!state.selectedServiceId) {
    container.innerHTML = `<p class="muted">${t("selectServiceFirst")}</p>`;
    return;
  }
  if (!state.availability) return;

  if (!state.availability.is_open) {
    const r = state.availability.reason;
    const msg = r === "blocked_day" ? t("blockedDayMsg") : t("closedDayMsg");
    container.innerHTML = `<div class="alert alert-info">${msg}</div>`;
    return;
  }

  const visibleSlots = state.availability.slots.filter(
    (s) => s.available || (state.showUnavailable && s.status !== "past")
  );
  const availableSlots = state.availability.slots.filter((s) => s.available);

  if (availableSlots.length === 0 && !state.showUnavailable) {
    container.innerHTML = `<div class="alert alert-info">${t("noSlotsOpen")}</div>`;
    return;
  }

  const groups = {
    morning: [],
    afternoon: [],
    evening: [],
  };

  for (const s of visibleSlots) {
    const hour = parseInt(s.start_time.split(":")[0], 10);
    if (hour < 12) groups.morning.push(s);
    else if (hour < 17) groups.afternoon.push(s);
    else groups.evening.push(s);
  }

  for (const [groupKey, list] of Object.entries(groups)) {
    if (list.length === 0) continue;
    const groupEl = document.createElement("div");
    groupEl.className = "slots-group";
    groupEl.innerHTML = `<h3 class="slots-group-title">${t(groupKey)}</h3>`;

    const grid = document.createElement("div");
    grid.className = "slots-grid";

    for (const slot of list) {
      const btn = document.createElement("button");
      btn.type = "button";
      const isSelected = state.selectedSlot === slot.start_time;
      btn.className = `slot-btn ${slot.available ? "available" : "unavailable"}${isSelected ? " selected" : ""}`;
      btn.disabled = !slot.available;
      btn.textContent = formatTime12h(slot.start_time);
      btn.addEventListener("click", () => {
        state.selectedSlot = slot.start_time;
        renderSlots();
        renderSummary();
      });
      grid.appendChild(btn);
    }

    groupEl.appendChild(grid);
    container.appendChild(groupEl);
  }
}

function renderSummary() {
  const box = document.getElementById("bookingSummaryBox");
  const svc = getSelectedService();
  if (!svc || !state.selectedDate || !state.selectedSlot) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  const currency = state.settings?.currency || "";
  box.classList.remove("hidden");
  box.innerHTML = `
    <div style="font-weight: 800; margin-bottom: 8px; color: var(--gold-bright);">${t("bookingSummary")}</div>
    <div class="summary-row"><span>${t("service")}</span><strong>${escapeHtml(serviceName(svc))}</strong></div>
    <div class="summary-row"><span>${t("date")}</span><strong dir="ltr">${state.selectedDate}</strong></div>
    <div class="summary-row"><span>${t("time")}</span><strong>${formatTime12h(state.selectedSlot)}</strong></div>
    <div class="summary-row"><span>${t("duration")}</span><strong>${svc.duration_minutes} ${t("minutes")}</strong></div>
    <div class="summary-row"><span>${t("price")}</span><strong class="price-tag">${escapeHtml(formatPrice(svc.price, currency))}</strong></div>
  `;
}

function renderConfirmation(booking) {
  state.confirmedBooking = booking;
  document.getElementById("bookingFormFlow").classList.add("hidden");
  document.getElementById("confirmationView").classList.remove("hidden");
  document.getElementById("confirmedCode").textContent = booking.booking_code;

  const lang = getLang();
  const svcLabel = lang === "ar" ? booking.service_name_ar : booking.service_name_en;
  const currency = state.settings?.currency || "";
  document.getElementById("confirmedDetails").innerHTML = `
    <div class="summary-row"><span>${t("service")}</span><strong>${escapeHtml(svcLabel)}</strong></div>
    <div class="summary-row"><span>${t("date")}</span><strong dir="ltr">${booking.booking_date}</strong></div>
    <div class="summary-row"><span>${t("time")}</span><strong>${formatTime12h(booking.start_time)} - ${formatTime12h(booking.end_time)}</strong></div>
    <div class="summary-row"><span>${t("price")}</span><strong class="price-tag">${escapeHtml(formatPrice(booking.price, currency))}</strong></div>
    <div class="summary-row"><span>${t("customerName")}</span><strong>${escapeHtml(booking.customer_name)}</strong></div>
  `;

  const msg = lang === "ar"
    ? `مرحباً، قمت بحجز موعد حلاقة:\nرمز الحجز: ${booking.booking_code}\nالخدمة: ${svcLabel}\nالتاريخ: ${booking.booking_date}\nالوقت: ${formatTime12h(booking.start_time)}\nالاسم: ${booking.customer_name}`
    : `Hello, I booked an appointment:\nCode: ${booking.booking_code}\nService: ${svcLabel}\nDate: ${booking.booking_date}\nTime: ${formatTime12h(booking.start_time)}\nName: ${booking.customer_name}`;

  const waLink = document.getElementById("whatsappConfirmLink");
  const url = buildWhatsAppUrl(state.settings?.barber_phone, msg);
  if (url) {
    waLink.href = url;
    waLink.classList.remove("hidden");
  } else {
    waLink.classList.add("hidden");
  }
}

async function loadShopInfo() {
  const res = await fetch("/api/shop");
  const data = await res.json();
  state.settings = data.settings;
  state.services = data.services || [];
  if (!state.selectedServiceId && state.services.length > 0) {
    state.selectedServiceId = state.services[0].id;
  }
  const today = todayIso();
  if (!state.selectedDate) state.selectedDate = today;

  const dateInput = document.getElementById("dateInput");
  dateInput.min = today;
  dateInput.max = addDaysIso(today, state.settings?.max_advance_days || 14);
  dateInput.value = state.selectedDate;
}

async function loadAvailabilitySummary() {
  if (!state.selectedServiceId) return;
  const res = await fetch(`/api/availability/summary?service_id=${state.selectedServiceId}&days=14`);
  const data = await res.json();
  state.summaryDays = data.days || [];
  // Auto-advance selectedDate if today has 0 available slots and no slot chosen yet
  const currentDay = state.summaryDays.find((d) => d.date === state.selectedDate);
  if (currentDay && currentDay.available_count === 0) {
    const firstOpen = state.summaryDays.find((d) => d.is_open && d.available_count > 0);
    if (firstOpen) {
      state.selectedDate = firstOpen.date;
      document.getElementById("dateInput").value = firstOpen.date;
    }
  }
  renderDateStrip();
}

async function loadDayAvailability() {
  if (!state.selectedServiceId || !state.selectedDate) return;
  const res = await fetch(
    `/api/availability?date=${encodeURIComponent(state.selectedDate)}&service_id=${state.selectedServiceId}`
  );
  state.availability = await res.json();
  renderSlots();
}

function switchTab(tab) {
  state.activeTab = tab;
  document.getElementById("tabBookBtn").classList.toggle("active", tab === "book");
  document.getElementById("tabManageBtn").classList.toggle("active", tab === "manage");
  document.getElementById("bookView").classList.toggle("hidden", tab !== "book");
  document.getElementById("manageView").classList.toggle("hidden", tab !== "manage");
}

function showManageAlert(message, type = "success") {
  const el = document.getElementById("manageAlert");
  el.className = `alert alert-${type}`;
  el.textContent = message;
  el.classList.remove("hidden");
}

async function performLookup() {
  const code = document.getElementById("lookupCode").value.trim();
  const phone = document.getElementById("lookupPhone").value.trim();
  const resultsEl = document.getElementById("manageResults");
  document.getElementById("manageAlert").classList.add("hidden");

  if (!code && !phone) return;
  const qs = code ? `code=${encodeURIComponent(code)}` : `phone=${encodeURIComponent(phone)}`;
  const res = await fetch(`/api/bookings/lookup?${qs}`);
  const data = await res.json();
  resultsEl.innerHTML = "";

  if (!res.ok || !data.bookings || data.bookings.length === 0) {
    showManageAlert(t("bookingNotFound"), "error");
    return;
  }
  renderManageResults(data.bookings);
}

async function loadRescheduleSlots(booking) {
  const targetDate = state.rescheduleDate || booking.booking_date;
  const res = await fetch(
    `/api/availability?date=${encodeURIComponent(targetDate)}&service_id=${booking.service_id}&exclude_code=${encodeURIComponent(booking.booking_code)}`
  );
  const data = await res.json();
  state.rescheduleSlots = (data.slots || []).filter((s) => s.available);
}

function renderManageResults(bookings) {
  const resultsEl = document.getElementById("manageResults");
  resultsEl.innerHTML = "";
  const lang = getLang();
  const currency = state.settings?.currency || "";

  for (const bk of bookings) {
    const item = document.createElement("div");
    item.className = "panel";
    const svcName = lang === "ar" ? bk.service_name_ar : bk.service_name_en;
    const statusText = I18N[lang].statusLabels[bk.status] || bk.status;

    item.innerHTML = `
      <div class="booking-item" style="border: none; padding: 0; background: transparent;">
        <div class="booking-info">
          <h4>
            <span class="code-pill" style="font-size: 0.9rem; padding: 3px 10px;">${escapeHtml(bk.booking_code)}</span>
            <span class="status-badge status-${bk.status}">${statusText}</span>
            <span>${escapeHtml(svcName)}</span>
          </h4>
          <p>📅 <span dir="ltr">${bk.booking_date}</span> • 🕒 ${formatTime12h(bk.start_time)} - ${formatTime12h(bk.end_time)}</p>
          <p>👤 ${escapeHtml(bk.customer_name)} • 📞 <span dir="ltr">${escapeHtml(bk.customer_phone)}</span> • 💰 ${escapeHtml(formatPrice(bk.price, currency))}</p>
        </div>
        <div class="booking-actions" id="actions-${bk.id}"></div>
      </div>
      <div id="reschedule-box-${bk.id}" class="summary-box hidden"></div>
    `;

    const actionsEl = item.querySelector(`#actions-${bk.id}`);
    if (bk.status === "confirmed") {
      const reschedBtn = document.createElement("button");
      reschedBtn.type = "button";
      reschedBtn.className = "btn btn-sm";
      reschedBtn.textContent = t("rescheduleBtn");
      reschedBtn.addEventListener("click", async () => {
        state.reschedulingCode = bk.booking_code;
        state.rescheduleDate = bk.booking_date;
        state.rescheduleSelectedTime = null;
        await loadRescheduleSlots(bk);
        renderRescheduleBox(item.querySelector(`#reschedule-box-${bk.id}`), bk);
      });

      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = "btn btn-danger btn-sm";
      cancelBtn.textContent = t("cancelBtn");
      cancelBtn.addEventListener("click", async () => {
        if (!window.confirm(t("confirmCancelPrompt"))) return;
        const resp = await fetch(`/api/bookings/${encodeURIComponent(bk.booking_code)}/cancel`, {
          method: "POST",
        });
        if (resp.ok) {
          showManageAlert(t("cancelledSuccess"), "success");
          await performLookup();
          await loadAvailabilitySummary();
          await loadDayAvailability();
        }
      });

      actionsEl.appendChild(reschedBtn);
      actionsEl.appendChild(cancelBtn);
    }

    resultsEl.appendChild(item);
  }
}

function renderRescheduleBox(boxEl, bk) {
  boxEl.classList.remove("hidden");
  const today = todayIso();
  const maxDate = addDaysIso(today, state.settings?.max_advance_days || 14);
  boxEl.innerHTML = `
    <div class="form-grid" style="align-items: end; margin-bottom: 12px;">
      <div class="field">
        <label>${t("date")}</label>
        <input id="reschedDateInput-${bk.id}" class="input" type="date" min="${today}" max="${maxDate}" value="${state.rescheduleDate}" />
      </div>
    </div>
    <div id="reschedSlotsGrid-${bk.id}" class="slots-grid" style="margin-bottom: 14px;"></div>
    <div style="display: flex; gap: 8px; flex-wrap: wrap;">
      <button id="saveResched-${bk.id}" class="btn btn-primary btn-sm" type="button" ${!state.rescheduleSelectedTime ? "disabled" : ""}>${t("saveNewTimeBtn")}</button>
      <button id="cancelResched-${bk.id}" class="btn btn-sm" type="button">${t("cancelEditBtn")}</button>
    </div>
  `;

  const dateEl = boxEl.querySelector(`#reschedDateInput-${bk.id}`);
  dateEl.addEventListener("change", async () => {
    state.rescheduleDate = dateEl.value;
    state.rescheduleSelectedTime = null;
    await loadRescheduleSlots(bk);
    renderRescheduleBox(boxEl, bk);
  });

  const gridEl = boxEl.querySelector(`#reschedSlotsGrid-${bk.id}`);
  if (state.rescheduleSlots.length === 0) {
    gridEl.innerHTML = `<p class="muted" style="grid-column: 1 / -1;">${t("noSlotsOpen")}</p>`;
  } else {
    for (const s of state.rescheduleSlots) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `slot-btn available${state.rescheduleSelectedTime === s.start_time ? " selected" : ""}`;
      btn.textContent = formatTime12h(s.start_time);
      btn.addEventListener("click", () => {
        state.rescheduleSelectedTime = s.start_time;
        renderRescheduleBox(boxEl, bk);
      });
      gridEl.appendChild(btn);
    }
  }

  boxEl.querySelector(`#saveResched-${bk.id}`).addEventListener("click", async () => {
    const resp = await fetch(`/api/bookings/${encodeURIComponent(bk.booking_code)}/reschedule`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        booking_date: state.rescheduleDate,
        start_time: state.rescheduleSelectedTime,
      }),
    });
    if (resp.ok) {
      showManageAlert(t("rescheduledSuccess"), "success");
      await performLookup();
      await loadAvailabilitySummary();
      await loadDayAvailability();
    } else {
      showManageAlert(t("slotTakenError"), "error");
      await loadRescheduleSlots(bk);
      renderRescheduleBox(boxEl, bk);
    }
  });

  boxEl.querySelector(`#cancelResched-${bk.id}`).addEventListener("click", () => {
    boxEl.classList.add("hidden");
  });
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function init() {
  setLang(getLang());
  await loadShopInfo();
  applyTranslations();
  renderServices();
  await loadAvailabilitySummary();
  await loadDayAvailability();
  renderSummary();

  document.getElementById("langBtn").addEventListener("click", () => {
    setLang(getLang() === "ar" ? "en" : "ar");
    applyTranslations();
    renderServices();
    renderDateStrip();
    renderSlots();
    renderSummary();
    if (state.confirmedBooking) renderConfirmation(state.confirmedBooking);
  });

  document.getElementById("tabBookBtn").addEventListener("click", () => switchTab("book"));
  document.getElementById("tabManageBtn").addEventListener("click", () => switchTab("manage"));

  document.getElementById("dateInput").addEventListener("change", async (e) => {
    if (!e.target.value) return;
    state.selectedDate = e.target.value;
    state.selectedSlot = null;
    renderDateStrip();
    await loadDayAvailability();
    renderSummary();
  });

  document.getElementById("showUnavailableChk").addEventListener("change", (e) => {
    state.showUnavailable = e.target.checked;
    renderSlots();
  });

  document.getElementById("bookingForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("bookingError");
    errEl.classList.add("hidden");

    const name = document.getElementById("customerName").value.trim();
    const phone = document.getElementById("customerPhone").value.trim();
    const notes = document.getElementById("customerNotes").value.trim();

    if (!state.selectedServiceId || !state.selectedDate || !state.selectedSlot || name.length < 2 || phone.length < 6) {
      errEl.textContent = t("requiredFieldsError");
      errEl.classList.remove("hidden");
      return;
    }

    const resp = await fetch("/api/bookings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        service_id: state.selectedServiceId,
        booking_date: state.selectedDate,
        start_time: state.selectedSlot,
        customer_name: name,
        customer_phone: phone,
        notes,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      errEl.textContent = resp.status === 409 ? t("slotTakenError") : (data.message || t("requiredFieldsError"));
      errEl.classList.remove("hidden");
      await loadAvailabilitySummary();
      await loadDayAvailability();
      return;
    }

    renderConfirmation(data.booking);
    await loadAvailabilitySummary();
    await loadDayAvailability();
  });

  document.getElementById("copyCodeBtn").addEventListener("click", async () => {
    if (!state.confirmedBooking) return;
    try {
      await navigator.clipboard.writeText(state.confirmedBooking.booking_code);
      const btn = document.getElementById("copyCodeBtn");
      btn.textContent = t("copied");
      setTimeout(() => { btn.textContent = t("copyCode"); }, 1800);
    } catch {
      // Clipboard may be unavailable in non-HTTPS contexts
    }
  });

  document.getElementById("bookAnotherBtn").addEventListener("click", () => {
    state.confirmedBooking = null;
    state.selectedSlot = null;
    document.getElementById("bookingForm").reset();
    document.getElementById("confirmationView").classList.add("hidden");
    document.getElementById("bookingFormFlow").classList.remove("hidden");
    renderSlots();
    renderSummary();
  });

  document.getElementById("manageThisBtn").addEventListener("click", async () => {
    if (!state.confirmedBooking) return;
    document.getElementById("lookupCode").value = state.confirmedBooking.booking_code;
    document.getElementById("lookupPhone").value = "";
    switchTab("manage");
    await performLookup();
  });

  document.getElementById("lookupForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    await performLookup();
  });
}

init();
