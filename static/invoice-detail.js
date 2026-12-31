const attachmentPreviewDialog = document.querySelector("#attachmentPreviewDialog");
const attachmentPreviewFrame = document.querySelector("#attachmentPreviewFrame");
const attachmentPreviewTitle = document.querySelector("#attachmentPreviewTitle");
const attachmentPreviewImage = document.querySelector("#attachmentPreviewImage");
const imagePreviewWrap = document.querySelector("#imagePreviewWrap");
const zoomInBtn = document.querySelector("#zoomInBtn");
const zoomOutBtn = document.querySelector("#zoomOutBtn");
const zoomFitBtn = document.querySelector("#zoomFitBtn");
const zoomOriginalBtn = document.querySelector("#zoomOriginalBtn");
const detailAttachmentsInput = document.querySelector("#detailAttachmentsInput");
const detailAttachmentList = document.querySelector("#detailAttachmentList");
const detailAttachmentForm = document.querySelector("#detailAttachmentForm");
const saveDetailAttachmentsBtn = document.querySelector("#saveDetailAttachmentsBtn");
const detailAttachmentStatus = document.querySelector("#detailAttachmentStatus");
let previewZoom = 1;
let previewMode = "fit";
let detailSelectedFiles = [];
const existingAttachmentNames = new Set(
  Array.from(document.querySelectorAll(".attachment-preview-link")).map((link) =>
    (link.dataset.previewName || link.textContent || "").trim().toLocaleLowerCase()
  )
);

document.querySelectorAll("[data-delete-invoice-attachment]").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!window.uiConfirm("确定删除这个附件吗？")) return;
    const response = await fetch(form.action, {
      method: "POST",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });
    const result = response.headers.get("content-type")?.includes("application/json") ? await response.json() : null;
    if (!response.ok || !result?.ok) {
      window.alert(window.uiTranslate("附件删除失败，请重试。"));
      return;
    }
    document.getElementById(form.dataset.rowId)?.remove();
    document.dispatchEvent(new Event('workspace:saved'));
    const scope = document.querySelector(".attachment-download-scope");
    const remaining = scope?.querySelectorAll("[data-attachment-download]").length || 0;
    if (!remaining && scope) {
      scope.querySelector("[data-download-all-attachments]")?.remove();
      const body = scope.querySelector("tbody");
      if (body && !body.querySelector("[data-empty-attachments]")) {
        body.insertAdjacentHTML("beforeend", '<tr data-empty-attachments><td colspan="4" class="empty">还没有附件。</td></tr>');
      }
    }
  });
});

function applyZoom() {
  attachmentPreviewImage.classList.toggle("is-fit", previewMode === "fit");
  attachmentPreviewImage.classList.toggle("is-original", previewMode === "original");
  attachmentPreviewImage.classList.toggle("is-zoomed", previewMode === "zoom");
  attachmentPreviewImage.style.transform = previewMode === "zoom" ? `scale(${previewZoom})` : "none";
}

function setFitPreview() {
  previewMode = "fit";
  previewZoom = 1;
  applyZoom();
}

function setOriginalPreview() {
  previewMode = "original";
  previewZoom = 1;
  applyZoom();
}

function setZoomPreview(nextZoom) {
  previewMode = "zoom";
  previewZoom = Math.max(0.25, Math.min(nextZoom, 4));
  applyZoom();
}

function closeAttachmentPreview() {
  attachmentPreviewFrame.src = "about:blank";
  attachmentPreviewImage.removeAttribute("src");
  attachmentPreviewDialog.close();
}

function showImagePreview(url) {
  attachmentPreviewFrame.hidden = true;
  imagePreviewWrap.hidden = false;
  zoomInBtn.hidden = false;
  zoomOutBtn.hidden = false;
  zoomFitBtn.hidden = false;
  zoomOriginalBtn.hidden = false;
  attachmentPreviewImage.src = url;
  setFitPreview();
}

function showDocumentPreview(url) {
  attachmentPreviewImage.removeAttribute("src");
  attachmentPreviewFrame.hidden = false;
  imagePreviewWrap.hidden = true;
  zoomInBtn.hidden = true;
  zoomOutBtn.hidden = true;
  zoomFitBtn.hidden = true;
  zoomOriginalBtn.hidden = true;
  attachmentPreviewFrame.src = url;
}

function syncDetailInput() {
  const transfer = new DataTransfer();
  detailSelectedFiles.forEach((file) => transfer.items.add(file));
  detailAttachmentsInput.files = transfer.files;
}

function renderDetailFileList() {
  detailAttachmentList.innerHTML = "";
  detailSelectedFiles.forEach((file, index) => {
    const item = document.createElement("li");
    const name = document.createElement("span");
    const remove = document.createElement("button");
    name.textContent = file.name;
    remove.type = "button";
    remove.className = "danger small";
    remove.textContent = "删除";
    remove.addEventListener("click", () => {
      detailSelectedFiles.splice(index, 1);
      renderDetailFileList();
      syncDetailInput();
    });
    item.append(name, remove);
    detailAttachmentList.appendChild(item);
  });
  if (saveDetailAttachmentsBtn) {
    saveDetailAttachmentsBtn.disabled = detailSelectedFiles.length === 0;
  }
  if (detailAttachmentStatus) {
    detailAttachmentStatus.textContent = detailSelectedFiles.length ? `已选择 ${detailSelectedFiles.length} 个附件` : "请选择要保存的附件。";
  }
}

function fileKey(file) {
  return file.name.trim().toLocaleLowerCase();
}

document.querySelectorAll(".attachment-preview-link:not([data-image-preview])").forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    attachmentPreviewTitle.textContent = link.dataset.previewName || "附件预览";
    if ((link.dataset.contentType || "").startsWith("image/")) {
      if (window.openAttachmentImagePreview?.(link.href, attachmentPreviewTitle.textContent)) return;
      showImagePreview(link.href);
    } else {
      showDocumentPreview(link.href);
    }
    attachmentPreviewDialog.showModal();
  });
});

zoomInBtn?.addEventListener("click", () => setZoomPreview((previewMode === "fit" ? 1 : previewZoom) + 0.25));
zoomOutBtn?.addEventListener("click", () => setZoomPreview((previewMode === "fit" ? 1 : previewZoom) - 0.25));
zoomFitBtn?.addEventListener("click", setFitPreview);
zoomOriginalBtn?.addEventListener("click", setOriginalPreview);

attachmentPreviewImage?.addEventListener("click", () => {
  if (previewMode === "fit") {
    setZoomPreview(2);
  } else {
    setFitPreview();
  }
});

if (detailAttachmentsInput && detailAttachmentList) {
  detailAttachmentsInput.addEventListener("change", () => {
    const existing = new Set([...existingAttachmentNames, ...detailSelectedFiles.map(fileKey)]);
    Array.from(detailAttachmentsInput.files).forEach((file) => {
      const key = fileKey(file);
      if (!existing.has(key)) {
        detailSelectedFiles.push(file);
        existing.add(key);
      }
    });
    renderDetailFileList();
    syncDetailInput();
  });
  renderDetailFileList();
}

detailAttachmentForm?.addEventListener("submit", (event) => {
  syncDetailInput();
  if (!detailSelectedFiles.length) {
    event.preventDefault();
    detailAttachmentsInput?.focus();
    return;
  }
  if (saveDetailAttachmentsBtn) {
    saveDetailAttachmentsBtn.disabled = true;
    saveDetailAttachmentsBtn.textContent = "正在保存…";
  }
});
