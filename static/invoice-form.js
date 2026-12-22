(() => {
const items = document.querySelector("#items");
const addLine = document.querySelector("#addLine");
const attachmentsInput = document.querySelector("#attachmentsInput");
const attachmentList = document.querySelector("#attachmentList");
const selectedAttachmentDialog = document.querySelector("#selectedAttachmentDialog");
const selectedAttachmentFrame = document.querySelector("#selectedAttachmentFrame");
const selectedAttachmentTitle = document.querySelector("#selectedAttachmentTitle");
const closeSelectedAttachment = document.querySelector("#closeSelectedAttachment");
const invoiceForm = document.querySelector("#invoiceForm");
const invoiceClientId = document.querySelector("#invoiceClientId");
const invoiceIssueDate = document.querySelector("#invoiceIssueDate");
const invoiceDueDate = document.querySelector("#invoiceDueDate");
const invoicePaymentTermHint = document.querySelector("#invoicePaymentTermHint");
let invoiceSubmitting = false;
let selectedAttachmentUrls = [];
let selectedFiles = [];
const existingAttachmentNames = new Set(
  Array.from(document.querySelectorAll(".attachment-preview-link")).map((link) =>
    (link.dataset.previewName || link.textContent || "").trim().toLocaleLowerCase()
  )
);

function localDateFromIso(value) {
  const parts = String(value || "").split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return null;
  return new Date(parts[0], parts[1] - 1, parts[2]);
}

function localIsoDate(value) {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function selectedPaymentTerm() {
  const termId = Number(invoiceClientId?.selectedOptions[0]?.dataset.paymentTermId || 0);
  return (window.invoicePaymentTermRows || []).find((term) => Number(term.id) === termId);
}

function calculatedInvoiceDueDate(issueValue, term) {
  const issue = localDateFromIso(issueValue);
  if (!issue || !term) return "";
  if (term.ruleType === "fixed_days") {
    issue.setDate(issue.getDate() + Number(term.fixedDays || 0));
    return localIsoDate(issue);
  }
  const offset = issue.getDate() <= Number(term.cutoffDay)
    ? Number(term.beforeMonths)
    : Number(term.afterMonths);
  const targetMonthIndex = issue.getFullYear() * 12 + issue.getMonth() + offset;
  const targetYear = Math.floor(targetMonthIndex / 12);
  const targetMonth = targetMonthIndex % 12;
  const finalDay = Math.min(Number(term.dueDay), new Date(targetYear, targetMonth + 1, 0).getDate());
  return localIsoDate(new Date(targetYear, targetMonth, finalDay));
}

function syncInvoiceDueDate(updateValue = true) {
  const term = selectedPaymentTerm();
  const calculated = calculatedInvoiceDueDate(invoiceIssueDate?.value, term);
  if (updateValue && calculated && invoiceDueDate) invoiceDueDate.value = calculated;
  if (invoicePaymentTermHint) {
    invoicePaymentTermHint.textContent = term
      ? `账期：${term.name}；自动到期日 ${calculated || "-"}，可手工调整`
      : "客户未配置账期，可手工维护到期日";
  }
}

invoiceClientId?.addEventListener("change", () => syncInvoiceDueDate(true));
invoiceIssueDate?.addEventListener("change", () => syncInvoiceDueDate(true));
syncInvoiceDueDate(!window.invoiceIsEdit);

// Use the same server-rendered catalog for existing and newly added rows.
const projectOptionTemplates = Array.from(items?.querySelector(".project-select")?.options || [])
  .map(option => option.cloneNode(true));

function applyProjectDefaults(select) {
  const option = select.selectedOptions[0];
  const row = select.closest(".item-row");
  const amount = row.querySelector("[name='amount']");
  const tax = row.querySelector("[name='item_tax_rate']");
  if (row.dataset.deduction === "1") {
    tax.value = "0";
    updateLiveTotal();
    return;
  }
  amount.value = option?.dataset.amount || "0";
  tax.value = option?.dataset.tax || "0";
  if (Number(amount.value) < 0) tax.value = "0";
  updateLiveTotal();
}

function rowAmount(row) {
  const value = Number(row.querySelector("[name='amount']").value);
  return Number.isFinite(value) ? value : NaN;
}

function formatLiveMoney(value) {
  const text = Math.abs(value).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${value < 0 ? "-$" : "$"}${text}`;
}

function updateLiveTotal(message) {
  const target = document.querySelector("#invoiceLiveTotal");
  if (!target) return;
  if (message) {
    target.textContent = message;
    return;
  }
  let net = 0;
  let ready = true;
  items.querySelectorAll(".item-row").forEach((row) => {
    const amount = rowAmount(row);
    if (!Number.isFinite(amount)) {
      ready = false;
      return;
    }
    const tax = Number(row.querySelector("[name='item_tax_rate']").value) || 0;
    net += amount * (1 + tax / 100);
  });
  target.textContent = ready ? `发票合计：${formatLiveMoney(net)}` : "发票合计：请填写每一行金额";
}

function bindAmountInputs() {
  items.querySelectorAll(".item-row [name='amount']").forEach((input) => {
    input.oninput = () => {
      const row = input.closest(".item-row");
      const value = Number(input.value);
      if (row.dataset.deduction === "1" || (Number.isFinite(value) && value < 0)) {
        row.querySelector("[name='item_tax_rate']").value = "0";
      }
      updateLiveTotal();
    };
  });
}

function invoiceLinesValid() {
  const rows = Array.from(items.querySelectorAll(".item-row"));
  if (!rows.length) {
    updateLiveTotal("请至少选择一个项目明细。");
    return false;
  }
  let amountSum = 0;
  for (const [index, row] of rows.entries()) {
    const project = row.querySelector("[name='project_id']");
    if (!project.value) {
      updateLiveTotal(`第 ${index + 1} 行：请选择发票项目，已填写内容保留。`);
      project.focus();
      return false;
    }
    const amount = rowAmount(row);
    if (!Number.isFinite(amount) || amount === 0) {
      updateLiveTotal("发票明细金额不能为 0。");
      return false;
    }
    if (row.dataset.deduction === "1" && amount >= 0) {
      updateLiveTotal("扣款行金额必须小于 0。");
      return false;
    }
    amountSum += amount;
  }
  if (amountSum <= 0) {
    updateLiveTotal("发票金额必须大于 0。");
    return false;
  }
  updateLiveTotal();
  return true;
}

function descriptionField(deduction) {
  if (deduction) {
    return '<input name="item_description" placeholder="扣款原因，例如客户扣款" aria-label="扣款原因" required>';
  }
  return '<input type="hidden" name="item_description" value="">';
}

function appendItemRow(deduction) {
  const row = document.createElement("tr");
  row.className = deduction ? "item-row deduction-line" : "item-row";
  if (deduction) row.dataset.deduction = "1";
  const amountAttrs = deduction
    ? 'placeholder="-1500.00" aria-label="扣款金额" required'
    : 'value="0" aria-label="金额"';
  row.innerHTML = `
    <td>${descriptionField(deduction)}<select name="project_id" class="project-select" required></select></td>
    <td><input name="amount" type="number" step="0.01" ${amountAttrs}></td>
    <td><input name="item_tax_rate" type="number" step="0.01" min="0" value="0" aria-label="税率" readonly></td>
    <td><button type="button" class="ghost remove-line">删除</button></td>
  `;
  const select = row.querySelector(".project-select");
  projectOptionTemplates.forEach(option => select.appendChild(option.cloneNode(true)));
  select.value = "";
  items.appendChild(row);
  bindRemoveButtons();
  bindProjectSelects();
  bindAmountInputs();
  updateLiveTotal();
}

function bindProjectSelects() {
  items.querySelectorAll(".project-select").forEach((select) => {
    select.onchange = () => applyProjectDefaults(select);
  });
}

function bindRemoveButtons() {
  items.querySelectorAll(".remove-line").forEach((button) => {
    button.onclick = () => {
      if (items.querySelectorAll(".item-row").length > 1) {
        button.closest(".item-row").remove();
        updateLiveTotal();
      }
    };
  });
}

function fileKey(file) {
  return file.name.trim().toLocaleLowerCase();
}

function syncAttachmentInput() {
  const transfer = new DataTransfer();
  selectedFiles.forEach((file) => transfer.items.add(file));
  attachmentsInput.files = transfer.files;
}

function revokeSelectedUrls() {
  selectedAttachmentUrls.forEach((url) => URL.revokeObjectURL(url));
  selectedAttachmentUrls = [];
}

function renderAttachmentList() {
  revokeSelectedUrls();
  attachmentList.innerHTML = "";
  selectedFiles.forEach((file, index) => {
    const item = document.createElement("li");
    const link = document.createElement("a");
    const remove = document.createElement("button");
    const url = URL.createObjectURL(file);
    selectedAttachmentUrls.push(url);
    link.href = url;
    link.textContent = file.name;
    if (file.type.startsWith("image/")) {
      link.dataset.imagePreview = "";
    } else {
      link.addEventListener("click", (event) => {
        event.preventDefault();
        selectedAttachmentTitle.textContent = file.name;
        selectedAttachmentFrame.src = url;
        selectedAttachmentDialog.showModal();
      });
    }
    remove.type = "button";
    remove.className = "danger small";
    remove.textContent = "删除";
    remove.addEventListener("click", () => {
      selectedFiles.splice(index, 1);
      renderAttachmentList();
      syncAttachmentInput();
    });
    item.append(link, remove);
    attachmentList.appendChild(item);
  });
}

const addDeduction = document.querySelector("#addDeduction");

addLine?.addEventListener("click", () => appendItemRow(false));
addDeduction?.addEventListener("click", () => appendItemRow(true));

bindRemoveButtons();
bindProjectSelects();
bindAmountInputs();
updateLiveTotal();
if (new URLSearchParams(window.location.search).get("deduction") === "1") {
  appendItemRow(true);
}

if (attachmentsInput && attachmentList) {
  attachmentsInput.addEventListener("change", () => {
    const existing = new Set([...existingAttachmentNames, ...selectedFiles.map(fileKey)]);
    Array.from(attachmentsInput.files).forEach((file) => {
      const key = fileKey(file);
      if (!existing.has(key)) {
        selectedFiles.push(file);
        existing.add(key);
      }
    });
    renderAttachmentList();
    syncAttachmentInput();
  });
}

closeSelectedAttachment?.addEventListener("click", () => {
  selectedAttachmentFrame.src = "about:blank";
  selectedAttachmentDialog.close();
});

invoiceForm?.addEventListener("invalid", (event) => {
  const row = event.target.closest(".item-row");
  if (row && event.target.name === "project_id") {
    updateLiveTotal(`第 ${Array.from(items.rows).indexOf(row) + 1} 行：请选择发票项目，已填写内容保留。`);
  }
}, true);

invoiceForm?.addEventListener("submit", (event) => {
  if (invoiceSubmitting) {
    event.preventDefault();
    return;
  }
  if (!invoiceLinesValid()) {
    event.preventDefault();
    return;
  }
  invoiceSubmitting = true;
  const submitter = event.submitter;
  if (submitter?.name === "action") {
    const action = document.createElement("input");
    action.type = "hidden";
    action.name = "action";
    action.value = submitter.value;
    invoiceForm.appendChild(action);
  }
  document.querySelectorAll("[data-invoice-submit]").forEach((button) => {
    button.disabled = true;
    button.textContent = button === submitter ? "处理中..." : button.textContent;
    button.setAttribute("aria-busy", "true");
  });
});
})();
