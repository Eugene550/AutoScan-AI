const form = document.getElementById("inspectionForm");
const statusBox = document.getElementById("status");
const submitButton = document.getElementById("submitBtn");

const plateInput = document.getElementById("plate");
const modelInput = document.getElementById("model");
const inspectionTypeSelect = document.getElementById("inspectionType");
const plateCheckHint = document.getElementById("plateCheckHint");

const zoneProgressText = document.getElementById("zoneProgressText");
const zoneProgressBar = document.getElementById("zoneProgressBar");

const historySearchForm = document.getElementById("historySearchForm");
const historyPlateInput = document.getElementById("historyPlateInput");
const historyList = document.getElementById("historyList");
const historyDetail = document.getElementById("historyDetail");
const refreshHistoryBtn = document.getElementById("refreshHistoryBtn");

const lightbox = document.getElementById("lightbox");
const lightboxImg = document.getElementById("lightboxImg");
const lightboxCaption = document.getElementById("lightboxCaption");
const lightboxClose = document.getElementById("lightboxClose");

const zones = ["front", "left", "right", "rear", "upper"];

function escapeHtml(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function formatDateTime(isoString) {
    if (!isoString) return "Just now";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return isoString;
    return date.toLocaleString();
}

function formatFileSize(bytes) {
    if (!bytes) return "";
    const mb = bytes / (1024 * 1024);
    return mb >= 1 ? `${mb.toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function getStatusClass(status) {
    if (status === "Pass") return "status-pass";
    if (status === "Minor Wear") return "status-minor";
    return "status-flagged";
}

function getTierClass(tier) {
    switch ((tier || "").toLowerCase()) {
        case "critical": return "tier-critical";
        case "severe": return "tier-severe";
        case "moderate": return "tier-moderate";
        default: return "tier-minor";
    }
}

/* ---------------- Tab Switching ---------------- */
document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
        document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));

        btn.classList.add("active");
        const target = document.getElementById(btn.dataset.tab);
        if (target) target.classList.add("active");

        if (btn.dataset.tab === "historyTab") {
            loadRecentInspections();
        }
    });
});

/* ---------------- 5-Zone Upload Progress ---------------- */
function updateZoneProgress() {
    let readyCount = 0;

    zones.forEach(zone => {
        const input = form.querySelector(`input[name="${zone}"]`);
        const card = form.querySelector(`[data-zone-card="${zone}"]`);
        const statusEl = form.querySelector(`[data-zone-status="${zone}"]`);
        const fileEl = form.querySelector(`[data-zone-file="${zone}"]`);

        const file = input && input.files && input.files[0];
        if (file) {
            readyCount += 1;
            card.classList.add("ready");
            statusEl.textContent = "Ready";
            fileEl.textContent = `${file.name} (${formatFileSize(file.size)})`;
        } else {
            card.classList.remove("ready");
            statusEl.textContent = "Pending";
            fileEl.textContent = "Tap to record or upload";
        }
    });

    zoneProgressText.textContent = `${readyCount} / ${zones.length} Ready`;
    zoneProgressBar.style.width = `${(readyCount / zones.length) * 100}%`;
}

zones.forEach(zone => {
    const input = form.querySelector(`input[name="${zone}"]`);
    if (input) {
        input.addEventListener("change", updateZoneProgress);
    }
});

/* ---------------- Early Plate Check on Return ---------------- */
async function checkReturnPlate() {
    const type = inspectionTypeSelect.value;
    const plate = plateInput.value.trim().toUpperCase();

    if (type !== "return" || !plate) {
        plateCheckHint.className = "plate-hint hidden";
        plateCheckHint.textContent = "";
        return;
    }

    plateCheckHint.className = "plate-hint info";
    plateCheckHint.textContent = `Checking checkout record for ${plate}...`;

    try {
        const res = await fetch(`/api/history/${encodeURIComponent(plate)}`);
        if (!res.ok) {
            plateCheckHint.className = "plate-hint warn";
            plateCheckHint.textContent =
                `Plate "${plate}" was not found. Please enter a previously checked-out plate or run a Checkout Inspection first.`;
            return;
        }

        const data = await res.json();
        const hasCheckout = (data.inspections || []).some(i => i.inspection_type === "checkout");

        if (!hasCheckout) {
            plateCheckHint.className = "plate-hint warn";
            plateCheckHint.textContent =
                `No prior Checkout Inspection found for "${plate}". Complete a Checkout Inspection first.`;
            return;
        }

        const savedModel = data.vehicle && data.vehicle.car_model ? data.vehicle.car_model : "";
        if (savedModel && !modelInput.value.trim()) {
            modelInput.value = savedModel;
        }

        plateCheckHint.className = "plate-hint ok";
        plateCheckHint.textContent =
            `Checkout baseline verified for ${plate}${savedModel ? " (" + savedModel + ")" : ""}. Ready for Return Inspection.`;
    } catch {
        plateCheckHint.className = "plate-hint hidden";
    }
}

inspectionTypeSelect.addEventListener("change", checkReturnPlate);
plateInput.addEventListener("blur", checkReturnPlate);

/* ---------------- Shared Report Renderer ---------------- */
function renderInspectionReport(data, title = "AI Inspection Report") {
    const plate = data.plate || data.plate_number || "N/A";
    const model = data.model || data.car_model || "N/A";
    const inspType = (data.inspection_type || "").toLowerCase();
    const overallStatus = data.overall_status || "Pass";
    const overallSeverity = Number(data.overall_severity || 0).toFixed(2);
    const zoneList = data.results || data.zones || [];

    const totalAccepted = data.total_frames != null
        ? Number(data.total_frames)
        : zoneList.reduce((acc, z) => acc + Number(z.accepted || 0), 0);
    const totalRejected = data.total_rejected != null
        ? Number(data.total_rejected)
        : zoneList.reduce((acc, z) => acc + Number(z.rejected || 0), 0);

    const newDamageCount = data.new_damage_count != null
        ? Number(data.new_damage_count)
        : zoneList.reduce(
            (acc, z) => acc + (z.defects || []).filter(d => d.is_new_damage).length,
            0
        );

    let comparisonBanner = "";
    if (inspType === "return") {
        if (data.comparison_note) {
            comparisonBanner = `
                <div class="alert-banner warn">
                    <strong>Comparison Note:</strong> ${escapeHtml(data.comparison_note)}
                </div>
            `;
        } else if (newDamageCount > 0) {
            comparisonBanner = `
                <div class="alert-banner danger">
                    <strong>Return Alert:</strong> ${newDamageCount} new or worsened defect(s) flagged compared to checkout baseline.
                </div>
            `;
        } else {
            comparisonBanner = `
                <div class="alert-banner ok">
                    <strong>Return Verified:</strong> No new or worsened damage detected compared to checkout baseline.
                </div>
            `;
        }
    }

    const zoneCardsHtml = zones.map(zoneName => {
        const item = zoneList.find(z => z.zone === zoneName);
        if (!item) return "";

        const defectsHtml = (item.defects && item.defects.length > 0)
            ? `
                <div class="table-wrap">
                    <table class="results-table">
                        <thead>
                            <tr>
                                <th>Damage</th>
                                <th>Severity</th>
                                <th>Tier</th>
                                <th>Area %</th>
                                <th>Status</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${item.defects.map(d => `
                                <tr>
                                    <td><strong>${escapeHtml(d.damage_type)}</strong></td>
                                    <td><strong>${Number(d.severity_score).toFixed(2)}</strong></td>
                                    <td>
                                        <span class="tier-badge ${getTierClass(d.severity_tier)}">
                                            ${escapeHtml(d.severity_tier)}
                                        </span>
                                    </td>
                                    <td>${Number(d.area_percentage).toFixed(2)}%</td>
                                    <td>
                                        ${d.is_new_damage
                                            ? '<span class="new-badge">NEW / WORSENED DAMAGE</span>'
                                            : '<span class="muted">Baseline</span>'}
                                    </td>
                                </tr>
                            `).join("")}
                        </tbody>
                    </table>
                </div>
            `
            : `<div class="clean-zone-msg">No damage detected in this zone.</div>`;

        const imgHtml = item.annotated_image_path
            ? `
                <div class="preview-box">
                    <img src="${escapeHtml(item.annotated_image_path)}"
                         alt="${escapeHtml(zoneName)} annotated preview"
                         data-zoom-src="${escapeHtml(item.annotated_image_path)}"
                         data-zoom-caption="${escapeHtml(plate)} — ${zoneName.toUpperCase()} ZONE">
                    <p class="preview-caption">Tap image to enlarge</p>
                </div>
            `
            : "";

        return `
            <div class="zone-report-card">
                <div class="zone-report-head">
                    <h3>${zoneName.toUpperCase()} ZONE</h3>
                    <span class="frame-stats">
                        Accepted: <strong>${Number(item.accepted || 0)}</strong> &bull;
                        Rejected: <strong>${Number(item.rejected || 0)}</strong>
                    </span>
                </div>
                <div class="zone-report-body">
                    <div>${defectsHtml}</div>
                    ${imgHtml}
                </div>
            </div>
        `;
    }).join("");

    return `
        <div class="report-shell">
            <div class="report-header">
                <div>
                    <h2>${escapeHtml(title)}</h2>
                    <p class="history-sub">
                        Inspection ID: ${escapeHtml(data.inspection_id || "N/A")}
                        ${data.created_at ? " &bull; " + escapeHtml(formatDateTime(data.created_at)) : ""}
                    </p>
                </div>
                <button type="button" class="btn-ghost print-report-btn">
                    Print / Save PDF
                </button>
            </div>

            <div class="report-meta">
                <div class="metric-box">
                    <div class="metric-label">Vehicle</div>
                    <div class="metric-value">${escapeHtml(plate)}</div>
                    <div class="history-sub">${escapeHtml(model)}</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Inspection Type</div>
                    <div class="metric-value amber">${escapeHtml(inspType.toUpperCase())}</div>
                    <div class="history-sub">${totalAccepted} frames accepted (${totalRejected} rejected)</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Overall Severity</div>
                    <div class="metric-value">${overallSeverity} / 1.00</div>
                    <div class="history-sub">Scale: 0.00 (Clean) – 1.00</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Overall Status</div>
                    <div class="metric-value">
                        <span class="status-pill ${getStatusClass(overallStatus)}">
                            ${escapeHtml(overallStatus)}
                        </span>
                    </div>
                </div>
            </div>

            ${comparisonBanner}

            <div class="zone-report-grid">
                ${zoneCardsHtml}
            </div>
            ${inspType === "return" ? `<section class="card valuation-section" style="margin-top:16px" data-inspection-id="${escapeHtml(data.inspection_id)}"><h2>Repair Cost Estimation</h2><p class="muted">Confirm body panels and measured damage areas. Estimates are not final repair quotations.</p><button type="button" class="btn-secondary valuation-load">Load Repair Assessment</button><div class="valuation-content"></div></section>` : ""}
        </div>
    `;
}

/* ---------------- Submit Inspection ---------------- */
form.addEventListener("submit", async function (event) {
    event.preventDefault();

    const formData = new FormData(form);

    for (const zone of zones) {
        const video = formData.get(zone);
        if (!video || video.size === 0) {
            statusBox.innerHTML = `
                <div class="error-card">
                    <strong>Missing Video:</strong> Please upload or record a video for the <strong>${zone.toUpperCase()}</strong> zone.
                </div>
            `;
            return;
        }
    }

    submitButton.disabled = true;
    submitButton.textContent = "Analyzing Vehicle...";
    statusBox.innerHTML = `
        <div class="loading-card">
            <div class="spinner"></div>
            <div>
                <strong>Running AutoScan AI Pipeline</strong>
                <p class="history-sub">Extracting quality-checked frames and running YOLO11m-seg across all 5 zones...</p>
            </div>
        </div>
    `;

    try {
        const response = await fetch("/inspect", {
            method: "POST",
            body: formData
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.message || "Processing failed.");
        }

        statusBox.innerHTML = renderInspectionReport(result, "AI Inspection Report");
        statusBox.scrollIntoView({ behavior: "smooth", block: "start" });

    } catch (error) {
        statusBox.innerHTML = `
            <div class="error-card">
                <strong>Inspection Stopped:</strong> ${escapeHtml(error.message)}
            </div>
        `;
    } finally {
        submitButton.disabled = false;
        submitButton.textContent = "Start AI Inspection";
    }
});

/* ---------------- Inspection History ---------------- */
function renderHistoryItems(inspections) {
    if (!inspections || inspections.length === 0) {
        historyList.innerHTML = `<p class="muted">No inspection records found.</p>`;
        return;
    }

    historyList.innerHTML = inspections.map((insp, idx) => `
        <div class="history-item" data-history-idx="${idx}">
            <div>
                <div class="history-title">
                    ${escapeHtml(insp.plate_number)}
                    <span class="type-tag">${escapeHtml(insp.inspection_type)}</span>
                </div>
                <div class="history-sub">
                    ${escapeHtml(insp.car_model)} &bull; ${escapeHtml(formatDateTime(insp.created_at))}
                </div>
            </div>
            <div style="text-align: right;">
                <span class="status-pill ${getStatusClass(insp.overall_status)}">
                    ${escapeHtml(insp.overall_status)}
                </span>
                <div class="history-sub" style="margin-top: 4px;">
                    Severity: <strong>${Number(insp.overall_severity || 0).toFixed(2)}</strong>
                </div>
            </div>
        </div>
    `).join("");

    historyList.querySelectorAll(".history-item").forEach(el => {
        el.addEventListener("click", () => {
            const insp = inspections[Number(el.dataset.historyIdx)];
            historyDetail.innerHTML = renderInspectionReport(
                insp,
                `Saved Report — ${insp.plate_number}`
            );
            historyDetail.scrollIntoView({ behavior: "smooth", block: "start" });
        });
    });
}

async function loadRecentInspections() {
    historyList.innerHTML = `<p class="muted">Loading recent inspections...</p>`;
    try {
        const res = await fetch("/api/inspections");
        const data = await res.json();
        renderHistoryItems(data.inspections || []);
    } catch {
        historyList.innerHTML = `<p class="muted">Unable to load inspection history.</p>`;
    }
}

historySearchForm.addEventListener("submit", async function (event) {
    event.preventDefault();
    const plate = historyPlateInput.value.trim().toUpperCase();

    if (!plate) {
        loadRecentInspections();
        return;
    }

    historyDetail.innerHTML = "";
    historyList.innerHTML = `<p class="muted">Searching records for ${escapeHtml(plate)}...</p>`;

    try {
        const res = await fetch(`/api/history/${encodeURIComponent(plate)}`);
        const data = await res.json();

        if (!res.ok) {
            historyList.innerHTML = `<div class="error-card">${escapeHtml(data.message || "No records found.")}</div>`;
            return;
        }

        renderHistoryItems(data.inspections || []);
    } catch {
        historyList.innerHTML = `<div class="error-card">Search request failed.</div>`;
    }
});

refreshHistoryBtn.addEventListener("click", () => {
    historyPlateInput.value = "";
    historyDetail.innerHTML = "";
    loadRecentInspections();
});

/* ---------------- Lightbox & Print Delegation ---------------- */
document.addEventListener("click", event => {
    const img = event.target.closest("img[data-zoom-src]");
    if (img) {
        lightboxImg.src = img.dataset.zoomSrc;
        lightboxCaption.textContent = img.dataset.zoomCaption || "";
        lightbox.classList.remove("hidden");
        return;
    }

    if (event.target.closest(".print-report-btn")) {
        window.print();
    }
});

lightboxClose.addEventListener("click", () => lightbox.classList.add("hidden"));
lightbox.addEventListener("click", event => {
    if (event.target === lightbox) lightbox.classList.add("hidden");
});

/* Module 4 valuation */
async function valuationJson(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || "Request failed.");
    return data;
}

document.addEventListener("click", async event => {
    const button = event.target.closest(".valuation-load");
    if (!button) return;
    const section = button.closest(".valuation-section");
    const content = section.querySelector(".valuation-content");
    const id = encodeURIComponent(section.dataset.inspectionId);
    button.disabled = true;
    content.textContent = "Loading assessment...";
    try {
        const [assessment, catalog] = await Promise.all([
            valuationJson(`/api/valuation/${id}`),
            valuationJson("/api/body-panels")
        ]);
        const defects = assessment.defects;
        content.innerHTML = `<form class="stack-lg valuation-form" style="margin-top:16px">
            ${defects.length ? defects.map(d => `<div class="zone-report-card" data-defect-id="${Number(d.defect_id)}">
                <h3>${escapeHtml(d.zone_name.toUpperCase())} — ${escapeHtml(d.defect_type)}</h3>
                <p class="muted">AI image area: ${Number(d.area_percentage).toFixed(2)}% (not cm²)</p>
                <label class="field">Confirmed body panel<select class="valuation-panel" required><option value="">Select panel</option>${catalog.panels.filter(p => p.zone_name === d.zone_name).map(p => `<option value="${Number(p.panel_id)}">${escapeHtml(p.panel_name.replace(/_/g," "))} — RM ${Number(p.part_value).toFixed(2)}</option>`).join("")}</select></label>
                <label class="field">Measured damage area (cm²)<input class="valuation-area" type="number" min="0.1" max="500" step="any" required></label>
            </div>`).join("") : '<p class="clean-zone-msg">No new or worsened damage flagged.</p>'}
            <button type="submit" class="btn-primary">Calculate Repair Cost</button>
            <div class="valuation-result" role="status"></div>
            <button type="button" class="btn-secondary valuation-download" disabled>Download Inspection Certificate</button>
        </form>`;
        const form = content.querySelector("form");
        const result = form.querySelector(".valuation-result");
        const download = form.querySelector(".valuation-download");
        const calculate = form.querySelector('[type="submit"]');
        let confirmed = null;
        let revision = 0;
        form.addEventListener("input", () => {
            revision++; confirmed = null; download.disabled = true; result.textContent = "";
        });
        form.addEventListener("submit", async e => {
            e.preventDefault();
            const current = revision;
            const payload = {defects: [...form.querySelectorAll("[data-defect-id]")].map(row => ({
                defect_id: Number(row.dataset.defectId),
                panel_id: Number(row.querySelector(".valuation-panel").value),
                surface_area_cm2: Number(row.querySelector(".valuation-area").value)
            }))};
            confirmed = null; download.disabled = true; calculate.disabled = true;
            result.textContent = "Calculating...";
            try {
                const data = await valuationJson(`/api/valuation/${id}`, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)});
                if (revision !== current) return;
                result.innerHTML = `<div class="metric-box"><h3>Total estimated repair cost</h3><strong class="amber">${escapeHtml(data.total_cost_range)}</strong>${data.defects.map(d => `<p>${escapeHtml(d.panel_name)} — ${escapeHtml(d.defect_type)}: ${escapeHtml(d.cost_range_str)} (${escapeHtml(d.severity_level)})</p>`).join("")}<p class="muted">Based on manually confirmed inputs; not saved permanently.</p></div>`;
                confirmed = payload; download.disabled = false;
            } catch (error) { result.textContent = error.message; }
            finally { calculate.disabled = false; }
        });
        download.addEventListener("click", async () => {
            if (!confirmed) return;
            download.disabled = true;
            try {
                const response = await fetch(`/api/certificate/${id}`, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(confirmed)});
                if (!response.ok) { const error = await response.json(); throw new Error(error.message || "PDF generation failed."); }
                const url = URL.createObjectURL(await response.blob());
                const link = document.createElement("a"); link.href = url; link.download = `AutoScan-${section.dataset.inspectionId}.pdf`;
                document.body.appendChild(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
            } catch(error) { result.textContent = error.message; }
            finally { download.disabled = !confirmed; }
        });
    } catch(error) { content.textContent = error.message; }
    finally { button.disabled = false; }
});
