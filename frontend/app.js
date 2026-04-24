/**
 * app.js — All browser-side logic for the Running Tracker
 *
 * This file is responsible for:
 *   1. Tab navigation (switching between Dashboard / Log Workout / Shoes)
 *   2. Fetching data from the backend API and rendering it to the DOM
 *   3. Handling form submissions (log workout, add shoe)
 *   4. Actions like retiring a shoe or deleting a workout
 *
 * Architecture note:
 *   All communication with the backend goes through the `api()` helper at
 *   the bottom of this file. It wraps fetch() and handles errors uniformly.
 *   This means if we ever change how we talk to the backend (e.g. add auth
 *   headers), we change it in one place.
 */

const API = "http://localhost:8000";

let allShoes = [];

// Side panel bounce on scroll
let bounceCooldown = false;
window.addEventListener("scroll", () => {
  if (bounceCooldown) return;
  bounceCooldown = true;
  document.querySelectorAll(".side-panel").forEach(p => p.classList.add("bouncing"));
  setTimeout(() => {
    document.querySelectorAll(".side-panel").forEach(p => p.classList.remove("bouncing"));
    bounceCooldown = false;
  }, 700);
});

function renderWeeklyChart(weeks) {
  const PAD = { top: 15, right: 10, bottom: 28, left: 38 };
  const W = 800, H = 160;
  const chartW = W - PAD.left - PAD.right;
  const chartH = H - PAD.top - PAD.bottom;
  const maxMiles = Math.max(...weeks.map(w => w.miles), 1);
  const barW = chartW / weeks.length;
  const gap = Math.max(barW * 0.15, 1);

  // Round max up to a nice number for y-axis
  const yMax = Math.ceil(maxMiles / 10) * 10;
  const yTicks = [yMax * 0.5, yMax];

  let gridlines = "";
  let yLabels = "";
  for (const tick of yTicks) {
    const y = PAD.top + chartH - (tick / yMax) * chartH;
    gridlines += `<line x1="${PAD.left}" y1="${y}" x2="${W - PAD.right}" y2="${y}" stroke="#ddd" stroke-width="1"/>`;
    yLabels += `<text x="${PAD.left - 4}" y="${y + 4}" text-anchor="end" font-size="10" font-family="Arial" fill="#666">${tick}</text>`;
  }

  let bars = "";
  let xLabels = "";
  let lastMonth = null;
  const today = new Date().toISOString().slice(0, 10);

  weeks.forEach((w, i) => {
    const barH = Math.max((w.miles / yMax) * chartH, w.miles > 0 ? 1 : 0);
    const x = PAD.left + i * barW;
    const y = PAD.top + chartH - barH;
    const isCurrent = w.week === weeks[weeks.length - 1].week;
    bars += `<rect x="${(x + gap / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${(barW - gap).toFixed(1)}" height="${barH.toFixed(1)}" fill="${isCurrent ? "#4a8f42" : "#2d5a27"}" data-miles="${w.miles}" data-week="${w.week}"/>`;

    const d = new Date(w.week + "T00:00:00");
    const month = d.getMonth();
    if (month !== lastMonth) {
      lastMonth = month;
      const label = d.toLocaleString("default", { month: "short" });
      xLabels += `<text x="${(x + barW / 2).toFixed(1)}" y="${H - 4}" text-anchor="middle" font-size="10" font-family="Arial" fill="#666">${label}</text>`;
    }
  });

  // Baseline
  const baseline = `<line x1="${PAD.left}" y1="${PAD.top + chartH}" x2="${W - PAD.right}" y2="${PAD.top + chartH}" stroke="#999" stroke-width="1"/>`;

  const container = document.getElementById("weekly-chart");
  container.innerHTML =
    `<svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block">${gridlines}${baseline}${bars}${yLabels}${xLabels}</svg>`;

  const tooltip = document.getElementById("chart-tooltip");
  const svg = container.querySelector("svg");

  svg.addEventListener("mousemove", e => {
    if (e.target.tagName !== "rect") return;
    const miles = parseFloat(e.target.dataset.miles);
    const week = e.target.dataset.week;
    const d = new Date(week + "T00:00:00");
    const label = d.toLocaleString("default", { month: "short", day: "numeric" });
    tooltip.textContent = `${label}: ${miles.toFixed(1)} mi`;
    tooltip.style.display = "block";
    tooltip.style.left = (e.clientX + 12) + "px";
    tooltip.style.top  = (e.clientY - 28) + "px";
  });

  svg.addEventListener("mouseleave", () => {
    tooltip.style.display = "none";
  });
}

function formatDuration(seconds) {
  if (!seconds) return "";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

function formatTableDuration(seconds) {
  if (!seconds) return "—";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  if (h > 0) return `${h}:${m.toString().padStart(2, "0")}:${s.toString().padStart(2, "0")}`;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

function formatPace(durationSeconds, miles) {
  if (!durationSeconds || !miles) return "—";
  const minutesPerMile = (durationSeconds / 60) / miles;
  const m = Math.floor(minutesPerMile);
  const s = Math.round((minutesPerMile - m) * 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

// Parses "M:SS" or "H:MM:SS" into total seconds, returns null if invalid.
function parseDurationInput(val) {
  if (!val || !val.trim()) return null;
  const parts = val.trim().split(":").map(Number);
  if (parts.some(isNaN)) return null;
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  return null;
}

function shoeBar(miles) {
  const pct = Math.min(miles / 400, 1);
  const coverPct = ((1 - pct) * 100).toFixed(1);
  return `<div class="shoe-miles-bar-wrap"><div class="shoe-miles-bar" style="width:${coverPct}%"></div></div>`;
}

// ---------------------------------------------------------------------------
// Tab navigation
// ---------------------------------------------------------------------------

document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-content").forEach(s => s.classList.remove("active"));

    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");

    // Refresh data when switching to a tab
    if (btn.dataset.tab === "dashboard") loadDashboard();
    if (btn.dataset.tab === "shoes") loadShoes();
    if (btn.dataset.tab === "log-workout") loadShoesIntoSelect();
  });
});

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------

function renderShoeCards(shoes) {
  const activeShoes = shoes.filter(s => s.is_active);
  document.getElementById("dashboard-shoes").innerHTML = activeShoes.length === 0
    ? `<p class="empty">No active shoes — add a pair on the Shoes tab.</p>`
    : activeShoes.map(s => `
        <div class="shoe-card">
          <div class="shoe-name">${s.name}</div>
          <div class="shoe-miles">${s.total_miles.toFixed(1)}</div>
          <div class="shoe-miles-label">miles</div>
          ${shoeBar(s.total_miles)}
        </div>
      `).join("");
}

async function loadDashboard() {
  const [stats, weeklyHistory, workouts, shoes] = await Promise.all([
    api("/stats/weekly"),
    api("/stats/weekly-history"),
    api("/workouts?limit=30"),
    api("/shoes"),
  ]);
  allShoes = shoes;

  loadStravaStatus();
  renderWeeklyChart(weeklyHistory);

  // Weekly stat cards
  for (const [key, el] of [
    ["this_week",  "this-week"],
    ["last_week",  "last-week"],
    ["this_month", "this-month"],
    ["this_year",  "this-year"],
  ]) {
    const s = stats[key];
    document.getElementById(`${el}-miles`).textContent = s.total_miles.toFixed(1) + " mi";
    document.getElementById(`${el}-runs`).textContent = `${s.runs} run${s.runs !== 1 ? "s" : ""}`;
    document.getElementById(`${el}-duration`).textContent = formatDuration(s.duration_seconds);
  }

  renderShoeCards(shoes);

  // Workout table — start on page 0
  loadWorkouts(0);
}

const PAGE_SIZE = 30;
let currentPage = 0;

async function loadWorkouts(page) {
  currentPage = page;
  const offset = page * PAGE_SIZE;
  const workouts = await api(`/workouts?limit=${PAGE_SIZE}&offset=${offset}`);

  const tbody = document.getElementById("workout-rows");
  if (workouts.length === 0 && page === 0) {
    tbody.innerHTML = `<tr><td colspan="10" class="empty">No workouts yet — log your first run!</td></tr>`;
    document.getElementById("workout-pagination").style.display = "none";
    return;
  }

  const typeOptions = ["easy", "long run", "marathon pace", "tempo", "interval", "repetition", "strides", "cutdown", "race", "bike", "elliptical"];

  tbody.innerHTML = workouts.map(w => {
    const escapedNotes = (w.notes || "").replace(/&/g, "&amp;").replace(/"/g, "&quot;");
    const typePill = `<div class="type-pill-wrapper" id="type-wrapper-${w.id}">
      <span class="badge badge-${w.workout_type.replace(/ /g, "-")}"
            onclick="toggleTypeDropdown(${w.id}, event)">
        ${w.workout_type}
      </span>
      <div class="type-dropdown" id="type-dropdown-${w.id}">
        ${typeOptions.map(t => `
          <div class="type-option" onclick="selectType(${w.id}, '${t}', event)">
            <span class="badge badge-${t.replace(/ /g, "-")}">${t}</span>
          </div>
        `).join("")}
      </div>
    </div>`;
    const crossTraining = w.workout_type === "bike" || w.workout_type === "elliptical";
    const shoeSelect = crossTraining
      ? `<span style="color: var(--text-muted)">—</span>`
      : `<select class="inline-select" onchange="updateWorkout(${w.id}, 'shoe_id', this.value)">
          <option value=""${!w.shoe_id ? " selected" : ""}>—</option>
          ${allShoes.map(s => `<option value="${s.id}"${w.shoe_id === s.id ? " selected" : ""}>${s.name}${s.is_active ? "" : " (retired)"}</option>`).join("")}
        </select>`;
    const notesInput = `<textarea class="inline-input inline-notes"
      onblur="updateWorkout(${w.id}, 'notes', this.value)"
      onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();this.blur()}"
      >${escapedNotes}</textarea>`;
    const hrInput = w.avg_heart_rate ? `${w.avg_heart_rate} bpm` : "—";
    return `<tr>
      <td>${formatDate(w.date)}</td>
      <td><strong>${w.miles.toFixed(1)}</strong></td>
      <td style="color: var(--text-muted)">${formatPace(w.duration_seconds, w.miles)}</td>
      <td style="color: var(--text-muted)">${formatTableDuration(w.duration_seconds)}</td>
      <td style="color: var(--text-muted)">${hrInput}</td>
      <td>${typePill}</td>
      <td>${shoeSelect}</td>
      <td style="color: var(--text-muted); font-size: 0.85rem">${w.location || "—"}</td>
      <td>${notesInput}</td>
      <td><button class="btn-delete" onclick="deleteWorkout(${w.id})">✕</button></td>
    </tr>`;
  }).join("");

  document.getElementById("workout-pagination").style.display = "flex";
  document.getElementById("btn-prev-page").disabled = page === 0;
  document.getElementById("btn-next-page").disabled = workouts.length < PAGE_SIZE;
  document.getElementById("page-indicator").textContent = `Page ${page + 1}`;
}

function changePage(delta) {
  loadWorkouts(currentPage + delta);
}

async function deleteWorkout(id) {
  if (!confirm("Delete this workout?")) return;
  await api(`/workouts/${id}`, { method: "DELETE" });
  loadWorkouts(currentPage);
}

async function updateWorkout(id, field, value) {
  const body = {};
  if (field === "shoe_id") {
    body.shoe_id = value === "" ? -1 : parseInt(value);
  } else if (field === "avg_heart_rate") {
    body.avg_heart_rate = value === "" ? 0 : parseInt(value);
  } else {
    body[field] = value;
  }
  await api(`/workouts/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (field === "shoe_id") {
    const shoes = await api("/shoes");
    allShoes = shoes;
    renderShoeCards(shoes);
  }
}

function toggleTypeDropdown(id, event) {
  event.stopPropagation();
  const dropdown = document.getElementById(`type-dropdown-${id}`);
  const isOpen = dropdown.classList.contains("open");
  // Close all open dropdowns first
  document.querySelectorAll(".type-dropdown.open").forEach(d => d.classList.remove("open"));
  if (!isOpen) dropdown.classList.add("open");
}

async function selectType(id, type, event) {
  event.stopPropagation();
  // Close dropdown
  document.getElementById(`type-dropdown-${id}`).classList.remove("open");
  // Update the pill
  const wrapper = document.getElementById(`type-wrapper-${id}`);
  const pill = wrapper.querySelector(".badge");
  pill.textContent = type;
  pill.className = `badge badge-${type.replace(/ /g, "-")}`;
  // Save to backend
  await updateWorkout(id, "workout_type", type);
}

// Close any open type dropdown when clicking outside
document.addEventListener("click", () => {
  document.querySelectorAll(".type-dropdown.open").forEach(d => d.classList.remove("open"));
});

// ---------------------------------------------------------------------------
// Shoes
// ---------------------------------------------------------------------------

async function loadShoes() {
  const shoes = await api("/shoes");
  const container = document.getElementById("shoe-list");

  if (shoes.length === 0) {
    container.innerHTML = `<p class="empty">No shoes yet — add your first pair below.</p>`;
    return;
  }

  container.innerHTML = shoes.map(s => `
    <div class="shoe-card ${s.is_active ? "" : "retired"}" id="shoe-card-${s.id}">
      <div id="shoe-view-${s.id}">
        <div class="shoe-name">${s.name}</div>
        <div class="shoe-meta">${s.brand} ${s.model}${s.color ? " · " + s.color : ""}${s.is_active ? "" : " · Retired"}</div>
        <div class="shoe-miles">${s.total_miles.toFixed(1)}</div>
        <div class="shoe-miles-label">miles</div>
        <div class="shoe-actions">
          <button class="btn-retire" onclick="editShoe(${s.id})">Edit</button>
          ${s.is_active ? `<button class="btn-retire" onclick="retireShoe(${s.id})">Retire</button>` : ""}
          <button class="btn-retire" style="color: var(--danger); border-color: var(--danger)" onclick="deleteShoe(${s.id})">Delete</button>
        </div>
      </div>
      ${shoeBar(s.total_miles)}
      <div id="shoe-edit-${s.id}" style="display:none">
        <label style="font-size:0.8rem;color:var(--text-muted)">Nickname
          <input type="text" id="edit-name-${s.id}" value="${s.name}" style="margin-bottom:0.4rem" />
        </label>
        <label style="font-size:0.8rem;color:var(--text-muted)">Brand
          <input type="text" id="edit-brand-${s.id}" value="${s.brand}" style="margin-bottom:0.4rem" />
        </label>
        <label style="font-size:0.8rem;color:var(--text-muted)">Model
          <input type="text" id="edit-model-${s.id}" value="${s.model}" style="margin-bottom:0.4rem" />
        </label>
        <label style="font-size:0.8rem;color:var(--text-muted)">Color
          <input type="text" id="edit-color-${s.id}" value="${s.color || ""}" style="margin-bottom:0.4rem" />
        </label>
        <label style="font-size:0.8rem;color:var(--text-muted)">Miles
          <input type="number" id="edit-miles-${s.id}" value="${s.total_miles}" step="0.1" min="0" style="margin-bottom:0.6rem" />
        </label>
        <div class="shoe-actions">
          <button class="btn-retire" onclick="saveShoe(${s.id})">Save</button>
          <button class="btn-retire" onclick="cancelEdit(${s.id})">Cancel</button>
        </div>
      </div>
    </div>
  `).join("");
}

async function retireShoe(id) {
  if (!confirm("Mark this shoe as retired?")) return;
  await api(`/shoes/${id}/retire`, { method: "PATCH" });
  loadShoes();
}

function editShoe(id) {
  document.getElementById(`shoe-view-${id}`).style.display = "none";
  document.getElementById(`shoe-edit-${id}`).style.display = "block";
}

function cancelEdit(id) {
  document.getElementById(`shoe-view-${id}`).style.display = "block";
  document.getElementById(`shoe-edit-${id}`).style.display = "none";
}

async function saveShoe(id) {
  const data = {
    name: document.getElementById(`edit-name-${id}`).value,
    brand: document.getElementById(`edit-brand-${id}`).value,
    model: document.getElementById(`edit-model-${id}`).value,
    color: document.getElementById(`edit-color-${id}`).value || null,
    total_miles: parseFloat(document.getElementById(`edit-miles-${id}`).value),
  };
  await api(`/shoes/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  loadShoes();
}

async function deleteShoe(id) {
  if (!confirm("Delete this shoe? This cannot be undone.")) return;
  const result = await api(`/shoes/${id}`, { method: "DELETE" });
  if (result.success) {
    loadShoes();
  } else {
    alert(result.detail || "Could not delete shoe.");
  }
}

async function loadShoesIntoSelect() {
  const shoes = await api("/shoes");
  const select = document.getElementById("workout-shoe-select");
  const active = shoes.filter(s => s.is_active);

  select.innerHTML = `<option value="">Select shoe…</option>` +
    active.map(s => `<option value="${s.id}">${s.name} (${s.total_miles.toFixed(0)} mi)</option>`).join("");
}

// ---------------------------------------------------------------------------
// Forms
// ---------------------------------------------------------------------------

// Set today's date as the default for the workout form
document.getElementById("workout-date").valueAsDate = new Date();

document.getElementById("workout-form").addEventListener("submit", async (e) => {
  e.preventDefault(); // prevent the browser's default full-page form submission
  const msg = document.getElementById("workout-form-msg");

  const f = new FormData(e.target);
  const data = {
    date: f.get("date"),
    miles: parseFloat(f.get("miles")),
    workout_type: f.get("workout_type"),
    notes: f.get("notes") || null,
    shoe_id: f.get("shoe_id") ? parseInt(f.get("shoe_id")) : null,
    duration_seconds: parseDurationInput(f.get("duration")),
    location: f.get("location") || null,
    avg_heart_rate: f.get("avg_heart_rate") ? parseInt(f.get("avg_heart_rate")) : null,
  };

  const result = await api("/workouts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });

  if (result.id) {
    msg.textContent = "Workout saved!";
    msg.className = "form-msg success";
    e.target.reset();
    document.getElementById("workout-date").valueAsDate = new Date();
    loadShoesIntoSelect();
    loadWorkouts(0);
  } else {
    msg.textContent = "Something went wrong.";
    msg.className = "form-msg error";
  }

  setTimeout(() => { msg.textContent = ""; }, 3000);
});

document.getElementById("shoe-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = document.getElementById("shoe-form-msg");

  const f = new FormData(e.target);
  const data = {
    name: f.get("name"),
    brand: f.get("brand"),
    model: f.get("model"),
    color: f.get("color") || null,
    initial_miles: parseFloat(f.get("initial_miles")) || 0,
  };

  console.log("Submitting shoe:", data);
  const result = await api("/shoes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });

  if (result.id) {
    msg.textContent = `${result.name} added!`;
    msg.className = "form-msg success";
    e.target.reset();
    loadShoes();
  } else {
    msg.textContent = "Something went wrong.";
    msg.className = "form-msg error";
  }

  setTimeout(() => { msg.textContent = ""; }, 3000);
});

// ---------------------------------------------------------------------------
// Strava
// ---------------------------------------------------------------------------

async function loadStravaStatus() {
  const status = await api("/strava/status");
  const section = document.getElementById("strava-section");

  if (status.connected) {
    section.innerHTML = `
      <p>Connected as <strong>${status.athlete_name}</strong></p>
      <button onclick="previewImport()">Import Recent Activities</button>
    `;
  } else {
    section.innerHTML = `
      <p style="color: var(--text-muted); font-size: 0.9rem">Not connected.</p>
      <a href="/auth/strava"><button>Connect to Strava</button></a>
    `;
  }
}

let pendingActivities = [];

async function previewImport() {
  const section = document.getElementById("strava-section");
  section.innerHTML = `<p style="color: var(--text-muted)">Fetching activities…</p>`;

  const activities = await api("/strava/activities");

  if (!Array.isArray(activities) || activities.length === 0) {
    section.innerHTML = `
      <p>Connected as <strong>${(await api("/strava/status")).athlete_name}</strong></p>
      <button onclick="previewImport()">Import Recent Activities</button>
      <p style="color: var(--text-muted); font-size:0.9rem; margin-top:0.5rem">No new activities to import since Jan 1, 2026.</p>
    `;
    return;
  }

  pendingActivities = activities;

  document.getElementById("strava-preview-rows").innerHTML = activities.map(a => `
    <tr>
      <td>${formatDate(a.date)}</td>
      <td style="color: var(--text-muted); font-size: 0.85rem">${a.name}</td>
      <td><strong>${a.miles.toFixed(1)}</strong></td>
      <td><span class="badge badge-${a.workout_type.replace(/ /g, "-")}">${a.workout_type}</span></td>
    </tr>
  `).join("");

  document.getElementById("strava-preview").style.display = "block";
  section.innerHTML = `
    <p>Connected as <strong>${(await api("/strava/status")).athlete_name}</strong></p>
    <button onclick="previewImport()">Import Recent Runs</button>
  `;
}

function cancelPreview() {
  document.getElementById("strava-preview").style.display = "none";
  pendingActivities = [];
}

async function confirmImport() {
  const msg = document.getElementById("strava-import-msg");
  msg.textContent = "Importing…";
  msg.className = "form-msg";

  const result = await api("/strava/import", { method: "POST" });

  document.getElementById("strava-preview").style.display = "none";
  pendingActivities = [];

  if (result.imported !== undefined) {
    msg.textContent = "";
    loadDashboard();
  } else {
    msg.textContent = "Import failed.";
    msg.className = "form-msg error";
  }
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/**
 * Wrapper around fetch() for all API calls.
 * Returns parsed JSON on success, or an empty object on error.
 * Centralizing this means we handle auth, base URLs, and error logging once.
 */
async function api(path, options = {}) {
  try {
    const res = await fetch(API + path, options);
    if (!res.ok) {
      console.error(`API error ${res.status} on ${path}`);
      return {};
    }
    return await res.json();
  } catch (err) {
    console.error("Network error:", err);
    return {};
  }
}

/**
 * Format an ISO date string (YYYY-MM-DD) into something readable.
 * We add 'T00:00:00' to force local time interpretation — without it,
 * JavaScript treats the date as UTC and may display the previous day.
 */
function formatDate(dateStr) {
  const d = new Date(dateStr + "T00:00:00");
  return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
}

// ---------------------------------------------------------------------------
// Init — load dashboard data when the page first opens
// ---------------------------------------------------------------------------
loadDashboard();
