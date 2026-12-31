function clonePartRow(tableId) {
  const table = document.getElementById(tableId);
  if (!table) return;
  const lastRow = table.querySelector("tbody tr:last-child");
  if (!lastRow) return;
  const nextRow = lastRow.cloneNode(true);
  nextRow.querySelectorAll("input").forEach((input) => {
    input.value = "";
  });
  nextRow.querySelectorAll("select").forEach((select) => {
    select.selectedIndex = 0;
  });
  table.querySelector("tbody").appendChild(nextRow);
}

const nasDialog = document.getElementById("nasPhotoDialog");
const nasBrowser = document.getElementById("nasPhotoBrowser");
const nasCurrentPath = document.getElementById("nasCurrentPath");
const nasSelectionCount = document.getElementById("nasSelectionCount");
const nasProcessingStatus = document.getElementById("nasProcessingStatus");
const nasPhotoFolders = document.getElementById("nasPhotoFolders");
let activeNasCategory = "";
let currentNasPath = "";
let currentNasImages = [];
let currentNasDay = "";
let currentNasFolders = [];
let nasRefreshTimer = null;
const nasSelections = new Map();
const pendingNasSelection = new Map();
const localPhotoSelections = new Map();
const localPhotoUrls = new Map();
const serviceReportForm = document.getElementById("serviceReportForm");
let serviceReportSubmitting = false;

function parseReportNumber(value) {
  const number = Number.parseFloat(value);
  return Number.isFinite(number) ? number : 0;
}

function formatReportNumber(value) {
  return Number(value.toFixed(2)).toString();
}

function selectedReportTime(prefix) {
  const hour = serviceReportForm?.elements[`${prefix}_hour`]?.value;
  const minute = serviceReportForm?.elements[`${prefix}_minute`]?.value;
  if (!hour || !minute) return null;
  return Number.parseInt(hour, 10) * 60 + Number.parseInt(minute, 10);
}

function calculateRoundedServiceHours() {
  const arrival = selectedReportTime("arrival_time");
  const departure = selectedReportTime("departure_time");
  if (arrival === null || departure === null || departure <= arrival) return 0;
  const durationMinutes = departure - arrival;
  let roundedMinutes = Math.floor(durationMinutes / 15) * 15;
  if (durationMinutes % 15 > 7) roundedMinutes += 15;
  return roundedMinutes / 60;
}

function serviceWorkerRows() {
  return Array.from(document.querySelectorAll("#serviceWorkersTable tbody tr"));
}

function serviceWorkerRowValues(row) {
  return {
    userId: row.querySelector("[name='worker_user_id']")?.value || "",
    mode: row.querySelector("[name='worker_travel_mode']")?.value || "self_drive",
    miles: parseReportNumber(row.querySelector("[name='worker_driving_miles']")?.value),
    travelHours: parseReportNumber(row.querySelector("[name='worker_travel_hours']")?.value),
    publicHours: parseReportNumber(row.querySelector("[name='worker_public_transport_hours']")?.value),
  };
}

function calculateWorkerDrivingMiles() {
  const method = serviceReportForm?.elements.mileage_billing_method?.value || "per_person";
  return serviceWorkerRows().reduce((total, row) => {
    const worker = serviceWorkerRowValues(row);
    if (worker.mode === "flight" || worker.mode === "rental_drive") return total;
    if (method === "per_vehicle" && worker.mode !== "self_drive") return total;
    return total + worker.miles;
  }, 0);
}

function updateWorkerTravelFields(row) {
  const mode = row.querySelector("[name='worker_travel_mode']")?.value;
  const miles = row.querySelector("[name='worker_driving_miles']");
  const travel = row.querySelector("[name='worker_travel_hours']");
  const publicHours = row.querySelector("[name='worker_public_transport_hours']");
  const flightRentalHours = row.querySelector("[name='worker_flight_rental_hours']");
  const flightRentalMiles = row.querySelector("[name='worker_flight_rental_miles']");
  const isFlight = mode === "flight";
  // 里程 / 交通时长留空时，保存会按 Google 路线自动回填（与辅助填写/里程佐证同口径），
  // 因此不再强制必填；飞机出行仍需手填公共交通时长。
  // 落地后租车时长和里程只在飞机出行时可填，飞行本身的驾车栏保持空白。
  if (miles) { miles.readOnly = isFlight; miles.required = false; if (isFlight) miles.value = ""; }
  if (travel) { travel.readOnly = isFlight; travel.required = false; if (isFlight) travel.value = ""; }
  if (publicHours) { publicHours.readOnly = !isFlight; publicHours.required = isFlight; if (!isFlight) publicHours.value = ""; }
  if (flightRentalHours) { flightRentalHours.readOnly = !isFlight; if (!isFlight) flightRentalHours.value = ""; }
  if (flightRentalMiles) { flightRentalMiles.readOnly = !isFlight; if (!isFlight) flightRentalMiles.value = ""; }
}

function updateReportCalculatedFields() {
  if (!serviceReportForm) return;
  const totalServiceInput = serviceReportForm.elements.total_service_hours;
  const travelInput = serviceReportForm.elements.travel_hours;
  const publicTransportInput = serviceReportForm.elements.public_transport_hours;
  const totalTimeInput = serviceReportForm.elements.total_time;
  const drivingMilesInput = serviceReportForm.elements.driving_miles;
  const rows = serviceWorkerRows();
  const workerCount = rows.filter((row) => serviceWorkerRowValues(row).userId).length;
  const travelHours = rows.reduce((total, row) => total + serviceWorkerRowValues(row).travelHours, 0);
  const publicHours = rows.reduce((total, row) => total + serviceWorkerRowValues(row).publicHours, 0);
  if (totalServiceInput) {
    totalServiceInput.value = formatReportNumber(calculateRoundedServiceHours() * workerCount);
  }
  if (drivingMilesInput) {
    drivingMilesInput.value = formatReportNumber(calculateWorkerDrivingMiles());
  }
  if (travelInput) travelInput.value = formatReportNumber(travelHours);
  if (publicTransportInput) publicTransportInput.value = formatReportNumber(publicHours);
  if (totalTimeInput) {
    totalTimeInput.value = formatReportNumber(
      parseReportNumber(travelInput?.value) + parseReportNumber(publicTransportInput?.value)
    );
  }
}

function reportText(value) {
  if (document.documentElement.lang === "zh-CN" || window.uiLanguage === "zh-CN") return value;
  return window.uiTranslate?.(value) || value;
}

function updateNasSelectionCount() {
  nasSelectionCount.textContent = reportText(`已选择 ${pendingNasSelection.size} 张`);
}

// 照片预览统一走全站共享的附件预览弹窗（base.html #imageAttachmentPreviewDialog，
// 由 attachment-preview.js 提供），与 AI 日报、报销等页面的预览保持同一套外观与交互。
function openNasPhotoPreview(image) {
  const src = image.preview || image.thumbnail;
  if (!src) return;
  if (typeof window.openAttachmentImagePreview === "function") {
    window.openAttachmentImagePreview(src, image.name || reportText("照片预览"));
    return;
  }
  if (!window.PrasinosIosPwa?.openInternalPreview(src)) window.open(src, "_blank");
}

function renderNasProcessingStatus(status = {}) {
  const waiting = Number(status.waiting || 0);
  const processing = Number(status.processing || 0);
  const completed = Number(status.completed || 0);
  const failed = Number(status.failed || 0);
  const active = waiting + processing;
  const parts = [];
  if (active) {
    if (waiting) parts.push(`${waiting} ${reportText("张等待处理")}`);
    if (processing) parts.push(`${processing} ${reportText("张正在处理")}`);
    if (completed) parts.push(`${completed} ${reportText("张已处理成功")}`);
    if (failed) parts.push(`${failed} ${reportText("张处理失败")}`);
  } else if (completed || failed) {
    parts.push(`${completed} ${reportText("张已处理成功")}`);
    parts.push(`${failed} ${reportText("张处理失败")}`);
  }
  const separator = window.uiLanguage === "zh-CN" ? "，" : ", ";
  const sentenceSeparator = window.uiLanguage === "zh-CN" ? "。" : ". ";
  nasProcessingStatus.hidden = parts.length === 0;
  nasProcessingStatus.textContent = parts.length
    ? `${parts.join(separator)}${active ? `${sentenceSeparator}${reportText("窗口会自动刷新。")}` : ""}`
    : "";
}

function renderNasBrowser(data) {
  nasBrowser.replaceChildren();
  currentNasPath = data.current || "";
  currentNasDay = data.selected_day || "";
  currentNasImages = data.images || [];
  nasCurrentPath.textContent = currentNasPath || nasDialog.dataset.orderNumber;
  renderNasProcessingStatus(data.status);
  const activeProcessing = Number(data.status?.waiting || 0) + Number(data.status?.processing || 0);
  if (!activeProcessing && nasRefreshTimer) {
    window.clearInterval(nasRefreshTimer);
    nasRefreshTimer = null;
  }
  if (nasPhotoFolders) {
    nasPhotoFolders.replaceChildren();
    const returnedFolders = Array.isArray(data.folders) ? data.folders : [];
    if (returnedFolders.length) {
      currentNasFolders = returnedFolders;
    } else if (!data.available || data.folder_exists === false) {
      currentNasFolders = [];
    }
    const folders = currentNasFolders;
    const folderChoices = [{ name: "", count: Number(data.status?.completed || 0), label: reportText("全部照片") }, ...folders];
    folderChoices.forEach((folder) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "small";
      button.classList.toggle("active", (data.selected_day || "") === folder.name);
      button.textContent = `${folder.label || folder.name} (${Number(folder.count || 0)})`;
      button.addEventListener("click", () => {
        currentNasDay = folder.name;
        loadNasFolder(nasDialog.dataset.orderNumber, true, currentNasDay);
      });
      nasPhotoFolders.appendChild(button);
    });
    nasPhotoFolders.hidden = !folders.length;
  }
  if (!data.available) {
    const message = document.createElement("p");
    message.className = "empty";
    message.textContent = reportText("共享照片目录尚未挂载或不可访问。");
    nasBrowser.appendChild(message);
    return;
  }
  if (data.folder_exists === false) {
    const message = document.createElement("p");
    message.className = "empty nas-folder-warning";
    message.textContent = reportText("请先创建与工单同名的文件夹，并上传图片");
    nasBrowser.appendChild(message);
    return;
  }
  currentNasImages.forEach((image) => {
    const label = document.createElement("label");
    label.className = "nas-photo-option";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.dataset.path = image.path;
    checkbox.checked = pendingNasSelection.has(image.path);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) {
        pendingNasSelection.set(image.path, image);
      } else {
        pendingNasSelection.delete(image.path);
      }
      updateNasSelectionCount();
    });
    const thumbnail = document.createElement("img");
    thumbnail.src = image.thumbnail;
    thumbnail.alt = image.name;
    thumbnail.loading = "lazy";
    thumbnail.title = reportText("点击放大查看");
    thumbnail.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      openNasPhotoPreview(image);
    });
    const caption = document.createElement("span");
    caption.textContent = image.name;
    label.append(checkbox, thumbnail, caption);
    nasBrowser.appendChild(label);
  });
  if (!currentNasImages.length) {
    const message = document.createElement("p");
    message.className = "empty";
    const status = data.status || {};
    if (Number(status.waiting || 0) + Number(status.processing || 0) > 0) {
      message.textContent = reportText("新照片正在等待处理，完成后会自动显示。");
    } else if (data.selected_day && Number(status.completed || 0) > 0) {
      message.textContent = reportText("所选日期没有照片，请选择其他日期或全部照片。");
    } else {
      message.textContent = reportText("这个工单还没有处理完成的照片。");
    }
    nasBrowser.appendChild(message);
  }
}

async function loadNasFolder(path = "", showLoading = true, day = currentNasDay) {
  currentNasImages = [];
  if (showLoading) nasBrowser.innerHTML = `<p class="empty">${reportText("正在读取照片...")}</p>`;
  const url = new URL(nasDialog.dataset.browseUrl, window.location.origin);
  url.searchParams.set("path", path);
  if (day) url.searchParams.set("day", day);
  let response;
  try {
    response = await fetch(url);
  } catch (error) {
    nasBrowser.innerHTML = `<p class="empty">${reportText("无法读取这个照片目录。")}</p>`;
    return;
  }
  if (!response.ok) {
    nasBrowser.innerHTML = `<p class="empty">${reportText("无法读取这个照片目录。")}</p>`;
    return;
  }
  renderNasBrowser(await response.json());
}

function updateVisibleNasSelection(mode) {
  currentNasImages.forEach((image) => {
    const selected = pendingNasSelection.has(image.path);
    if (mode === "select" || (mode === "invert" && !selected)) {
      pendingNasSelection.set(image.path, image);
    } else if (mode === "clear" || (mode === "invert" && selected)) {
      pendingNasSelection.delete(image.path);
    }
  });
  nasBrowser.querySelectorAll(".nas-photo-option input[type='checkbox']").forEach((checkbox) => {
    checkbox.checked = pendingNasSelection.has(checkbox.dataset.path);
  });
  updateNasSelectionCount();
}

function downloadSelectedNasPhotos() {
  if (!pendingNasSelection.size) {
    window.alert(reportText("请先选择要下载的照片。"));
    return;
  }
  const form = document.createElement("form");
  form.method = "post";
  form.action = nasDialog.dataset.downloadUrl;
  form.target = "_blank";
  pendingNasSelection.forEach((image, path) => {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = "path";
    input.value = path;
    form.appendChild(input);
  });
  document.body.appendChild(form);
  form.submit();
  form.remove();
}

function pendingPhotoPreviewButton(thumbnail, image) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "selected-photo-preview";
  button.title = reportText("点击放大查看");
  button.setAttribute("aria-label", `${reportText("预览")} ${image.name}`);
  button.appendChild(thumbnail);
  button.addEventListener("click", () => openNasPhotoPreview(image));
  return button;
}

function renderSelectedNasPhotos(category) {
  const container = document.querySelector(`[data-nas-list="${category}"]`);
  container.replaceChildren();
  document.querySelectorAll(`input[data-shared-category="${category}"]`).forEach((input) => input.remove());
  const selected = nasSelections.get(category);
  if (!(selected instanceof Map)) return;
  selected.forEach((image, path) => {
    const card = document.createElement("figure");
    card.className = "selected-photo-card";
    const thumbnail = document.createElement("img");
    thumbnail.src = image.thumbnail;
    thumbnail.alt = image.name;
    const caption = document.createElement("figcaption");
    caption.textContent = image.name;
    const removeButton = document.createElement("button");
    removeButton.type = "button";
    removeButton.className = "danger small";
    removeButton.textContent = reportText("移除");
    removeButton.addEventListener("click", () => {
      selected.delete(path);
      renderSelectedNasPhotos(category);
    });
    card.append(pendingPhotoPreviewButton(thumbnail, image), caption, removeButton);
    container.appendChild(card);
    const hidden = document.createElement("input");
    hidden.type = "hidden";
    hidden.name = `shared_photo_${category}`;
    hidden.value = path;
    hidden.dataset.sharedCategory = category;
    document.getElementById("serviceReportForm").appendChild(hidden);
  });
}

function localFileKey(file) {
  return `${file.name}:${file.size}:${file.lastModified}`;
}

function syncLocalPhotoInput(category) {
  const input = document.querySelector(`[data-local-photo="${category}"]`);
  const transfer = new DataTransfer();
  (localPhotoSelections.get(category) || []).forEach((file) => transfer.items.add(file));
  input.files = transfer.files;
}

function renderLocalPhotoPreviews(category) {
  const container = document.querySelector(`[data-local-list="${category}"]`);
  const previousUrls = localPhotoUrls.get(category) || [];
  previousUrls.forEach((url) => URL.revokeObjectURL(url));
  const nextUrls = [];
  container.replaceChildren();
  (localPhotoSelections.get(category) || []).forEach((file, index) => {
    const card = document.createElement("figure");
    card.className = "selected-photo-card";
    const thumbnail = document.createElement("img");
    const objectUrl = URL.createObjectURL(file);
    nextUrls.push(objectUrl);
    thumbnail.src = objectUrl;
    thumbnail.alt = file.name;
    thumbnail.addEventListener("error", () => {
      thumbnail.removeAttribute("src");
      thumbnail.classList.add("preview-unavailable");
      thumbnail.alt = reportText("HEIC 图片将在保存后显示");
    }, { once: true });
    const caption = document.createElement("figcaption");
    caption.textContent = file.name;
    const removeButton = document.createElement("button");
    removeButton.type = "button";
    removeButton.className = "danger small";
    removeButton.textContent = reportText("移除");
    removeButton.addEventListener("click", () => {
      const files = localPhotoSelections.get(category) || [];
      files.splice(index, 1);
      syncLocalPhotoInput(category);
      renderLocalPhotoPreviews(category);
    });
    card.append(pendingPhotoPreviewButton(thumbnail, {preview:objectUrl, name:file.name}), caption, removeButton);
    container.appendChild(card);
  });
  localPhotoUrls.set(category, nextUrls);
}

document.querySelectorAll("[data-local-photo]").forEach((input) => {
  input.addEventListener("change", () => {
    const category = input.dataset.localPhoto;
    const existing = localPhotoSelections.get(category) || [];
    const known = new Set(existing.map(localFileKey));
    Array.from(input.files).forEach((file) => {
      const key = localFileKey(file);
      if (!known.has(key)) {
        existing.push(file);
        known.add(key);
      }
    });
    localPhotoSelections.set(category, existing);
    syncLocalPhotoInput(category);
    renderLocalPhotoPreviews(category);
  });
});

serviceReportForm?.querySelectorAll(
  "[name='arrival_time_hour'], [name='arrival_time_minute'], [name='departure_time_hour'], [name='departure_time_minute'], [name='mileage_billing_method']"
).forEach((input) => {
  input.addEventListener("input", updateReportCalculatedFields);
  input.addEventListener("change", updateReportCalculatedFields);
});
updateReportCalculatedFields();

const hasCustomerReport = document.getElementById("hasCustomerReport");
const customerReportWriterField = document.getElementById("customerReportWriterField");
const customerReportWriter = document.getElementById("customerReportWriter");

function updateCustomerReportWriterField() {
  const isRequired = hasCustomerReport?.value === "yes";
  if (customerReportWriterField) customerReportWriterField.hidden = !isRequired;
  if (customerReportWriter) {
    customerReportWriter.disabled = !isRequired;
    customerReportWriter.required = isRequired;
    if (!isRequired) customerReportWriter.value = "";
  }
}

hasCustomerReport?.addEventListener("change", updateCustomerReportWriterField);
updateCustomerReportWriterField();

const serviceWorkersTable = document.getElementById("serviceWorkersTable");
const addServiceWorkerRow = document.getElementById("addServiceWorkerRow");
const deleteServiceWorkerRow = document.getElementById("deleteServiceWorkerRow");
let selectedServiceWorkerRow = null;

function selectServiceWorkerRow(row) {
  selectedServiceWorkerRow = row;
  serviceWorkerRows().forEach((candidate) => {
    const selected = candidate === row;
    candidate.classList.toggle("is-selected", selected);
    candidate.setAttribute("aria-selected", selected ? "true" : "false");
  });
  if (deleteServiceWorkerRow) deleteServiceWorkerRow.disabled = !row;
}

function initializeServiceWorkerRow(row) {
  updateWorkerTravelFields(row);
  row.addEventListener("click", () => selectServiceWorkerRow(row));
  row.querySelectorAll("input, select").forEach((input) => {
    input.addEventListener("input", updateReportCalculatedFields);
    input.addEventListener("change", () => {
      if (input.name === "worker_travel_mode") updateWorkerTravelFields(row);
      updateReportCalculatedFields();
    });
  });
}

serviceWorkerRows().forEach(initializeServiceWorkerRow);
addServiceWorkerRow?.addEventListener("click", () => {
  const template = document.getElementById("serviceWorkerRowTemplate");
  const row = template?.content.firstElementChild?.cloneNode(true);
  if (!row) return;
  serviceWorkersTable.querySelector("tbody").appendChild(row);
  initializeServiceWorkerRow(row);
  selectServiceWorkerRow(row);
  row.querySelector("select")?.focus();
  updateReportCalculatedFields();
});
deleteServiceWorkerRow?.addEventListener("click", () => {
  if (!selectedServiceWorkerRow) return;
  selectedServiceWorkerRow.remove();
  selectedServiceWorkerRow = null;
  deleteServiceWorkerRow.disabled = true;
  updateReportCalculatedFields();
});
if (!serviceWorkerRows().length) addServiceWorkerRow?.click();

serviceReportForm?.addEventListener("submit", (event) => {
  const submitter = event.submitter;
  if (submitter?.classList.contains("delete-photo")) return;
  updateReportCalculatedFields();
  const workerRows = serviceWorkerRows();
  const workerIds = workerRows.map((row) => serviceWorkerRowValues(row).userId).filter(Boolean);
  const workerError = document.getElementById("serviceWorkersError");
  const invalidWorker = workerRows.find((row) => {
    const worker = serviceWorkerRowValues(row);
    return !worker.userId
      || ((worker.mode === "self_drive" || worker.mode === "following" || worker.mode === "rental_drive") && (worker.miles < 0 || worker.travelHours < 0))
      || (worker.mode === "flight" && worker.publicHours <= 0);
  });
  if (!workerRows.length || invalidWorker || new Set(workerIds).size !== workerIds.length) {
    event.preventDefault();
    workerError.hidden = false;
    invalidWorker?.querySelector("select, input")?.focus();
    return;
  }
  workerError.hidden = true;
  if (serviceReportSubmitting) {
    event.preventDefault();
    return;
  }
  serviceReportSubmitting = true;
  const saveButton = document.getElementById("saveServiceReport");
  if (saveButton) {
    saveButton.disabled = true;
    saveButton.textContent = reportText("保存中...");
    saveButton.setAttribute("aria-busy", "true");
  }
});

document.addEventListener("click", (event) => {
  const nasButton = event.target.closest("[data-open-nas]");
  if (nasButton) {
    activeNasCategory = nasButton.dataset.openNas;
    const savedSelection = nasSelections.get(activeNasCategory);
    pendingNasSelection.clear();
    if (savedSelection instanceof Map) {
      savedSelection.forEach((image, path) => pendingNasSelection.set(path, image));
    }
    updateNasSelectionCount();
    nasDialog.showModal();
    currentNasFolders = [];
    currentNasDay = serviceReportForm?.elements.actual_work_date?.value
      || serviceReportForm?.elements.report_date?.value
      || "";
    loadNasFolder(nasDialog.dataset.orderNumber, true, currentNasDay);
    window.clearInterval(nasRefreshTimer);
    nasRefreshTimer = window.setInterval(() => {
      if (nasDialog.open) loadNasFolder(nasDialog.dataset.orderNumber, false, currentNasDay);
    }, 5000);
    return;
  }
  const addButton = event.target.closest("[data-add-part]");
  if (addButton) {
    clonePartRow(addButton.dataset.addPart);
    return;
  }
  const removeButton = event.target.closest(".remove-part");
  if (!removeButton) {
    return;
  }
  const row = removeButton.closest("tr");
  const body = removeButton.closest("tbody");
  if (!row || !body || body.rows.length <= 1) return;
  row.remove();
});

document.getElementById("closeNasDialog")?.addEventListener("click", () => nasDialog.close());
nasDialog?.addEventListener("close", () => {
  window.clearInterval(nasRefreshTimer);
  nasRefreshTimer = null;
});
document.getElementById("selectAllNasPhotos")?.addEventListener("click", () => updateVisibleNasSelection("select"));
document.getElementById("clearAllNasPhotos")?.addEventListener("click", () => updateVisibleNasSelection("clear"));
document.getElementById("invertNasPhotos")?.addEventListener("click", () => updateVisibleNasSelection("invert"));
document.getElementById("downloadNasSelection")?.addEventListener("click", downloadSelectedNasPhotos);
document.getElementById("confirmNasSelection")?.addEventListener("click", () => {
  const selection = new Map(pendingNasSelection);
  nasSelections.set(activeNasCategory, selection);
  renderSelectedNasPhotos(activeNasCategory);
  nasDialog.close();
});

// ── 里程佐证附件：无刷新就地删除 ────────────────────────────────────────────
// 这些「删除」原本是整张日报表单的 submit 按钮（formaction 指向删除路由），
// 服务端删完再 redirect 回 `edit_service_report + '#report-mileage-proof'`。
// 整页重载会先重绘到顶部、再跳到锚点，用户看到的就是「删一张里程佐证图片，
// 页面滚回最上面」；而且表单里尚未保存的编辑会被一起丢掉。
//
// 改成 fetch 提交后**只把这一行从 DOM 移除**，滚动位置与表单状态都不动。
// 后端按 X-Requested-With 判定返回 JSON（与发票附件删除同一约定）；
// 请求失败时降级成原生表单提交，保证功能不会因为脚本报错而失效。
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-mileage-proof-delete]");
  if (!button || button.disabled) return;
  const url = button.dataset.mileageProofDelete;
  if (!url) return;
  if (!window.fetch || !window.FormData) return;  // 极老浏览器走原生提交
  event.preventDefault();
  // 确认放在这里而不是内联 onclick：内联 handler 的 `return false` 只取消默认
  // 行为、拦不住事件冒泡到 document，取消后仍会发出删除请求。
  const confirmText = button.dataset.confirm || "确定删除这个里程佐证附件吗？";
  const ask = window.uiConfirm || window.confirm;
  if (!ask(confirmText)) return;

  const row = button.closest("tr");
  const table = button.closest("table");
  const tbody = table?.querySelector("tbody");
  const status = document.getElementById("mileageEvidenceStatus");

  button.disabled = true;
  const originalText = button.textContent;

  const payload = new FormData();
  payload.set("redirect_anchor", "#report-mileage-proof");

  fetch(url, {
    method: "POST",
    body: payload,
    headers: { "X-Requested-With": "XMLHttpRequest" },
    credentials: "same-origin",
  })
    .then((response) => {
      if (!response.ok) throw new Error(`删除失败 (${response.status})`);
      return response.json().catch(() => ({ ok: true }));
    })
    .then(() => {
      row?.remove();
      // 删掉的是最后一行时，把「已保存附件」标题与空表一起收掉，
      // 否则会留一个只有表头的空表格。
      if (tbody && tbody.querySelectorAll("tr").length === 0) {
        const heading = table?.previousElementSibling;
        if (heading?.tagName === "H3") heading.remove();
        table?.remove();
      }
      if (status) status.textContent = "已删除 1 个里程佐证附件。";
    })
    .catch((error) => {
      // 降级：恢复按钮，改用原生表单提交（后端仍会 302 回锚点，功能不丢）。
      button.disabled = false;
      button.textContent = originalText;
      if (status) status.textContent = `${error.message}，正在重试…`;
      if (button.form) button.form.submit();
    });
});
