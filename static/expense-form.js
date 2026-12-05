const expenseItems = document.querySelector("#expenseItems");
const addExpenseItem = document.querySelector("#addExpenseItem");
const expenseTotal = document.querySelector("#expenseTotal");
const expenseForm = document.querySelector("#expenseForm");
let expenseSubmitting = false;

function escapeExpenseHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

function expenseProjectOptions() {
  return [
    '<option value="">选择报销项目</option>',
    ...(window.expenseProjects || [])
      .filter((project) => project.active)
      .map((project) => `<option value="${project.id}">${escapeExpenseHtml(project.name)}</option>`),
  ].join("");
}

function updateExpenseTotal() {
  const total = Array.from(document.querySelectorAll("[name='item_amount']")).reduce(
    (sum, input) => sum + (Number.parseFloat(input.value) || 0),
    0
  );
  if (expenseTotal) expenseTotal.textContent = total.toFixed(2);
  updateFundingSplit();
}

// 实时分拆：员工垫付 / 公司卡 / 公司直付（口径与后端 funding.split_amounts 一致）
function updateFundingSplit() {
  const split = { employee: 0, company_card: 0, company_direct: 0 };
  document.querySelectorAll(".expense-item-row").forEach((row) => {
    const amount = Number.parseFloat(row.querySelector("[name='item_amount']")?.value) || 0;
    const source = row.querySelector("[name='item_funding_source']")?.value || "employee";
    if (source in split) split[source] += amount;
  });
  const employeeTotal = document.getElementById("expenseEmployeeTotal");
  const cardTotal = document.getElementById("expenseCardTotal");
  const directTotal = document.getElementById("expenseDirectTotal");
  if (employeeTotal) employeeTotal.textContent = split.employee.toFixed(2);
  if (cardTotal) cardTotal.textContent = split.company_card.toFixed(2);
  if (directTotal) directTotal.textContent = split.company_direct.toFixed(2);
}

function expenseProject(projectId) {
  return (window.expenseProjects || []).find((project) => String(project.id) === String(projectId));
}

function newExpenseLineKey() {
  if (window.crypto?.randomUUID) return `line-${window.crypto.randomUUID()}`;
  return `line-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

// 当前归属员工可选的卡：默认只看本人持有的有效卡；admin/finance 可代选全部。
function cardOptionsFor(beneficiaryId) {
  const override = window.expenseCardHolderOverride === true;
  return (window.corporateCards || [])
    .filter((card) => override || String(card.holderUserId) === String(beneficiaryId))
    .map((card) => `<option value="${card.id}">${escapeExpenseHtml(card.nickname)} ••${card.last4}</option>`)
    .join("");
}

function currentBeneficiaryId() {
  return document.querySelector("[name='beneficiary_id']")?.value || "";
}

function syncFundingFields(row) {
  const fundingSelect = row.querySelector("[name='item_funding_source']");
  if (!fundingSelect) return;
  const source = fundingSelect.value || "employee";
  const cardField = row.querySelector(".expense-card-field");
  const cardSelect = row.querySelector("[name='item_card_id']");
  const payeeField = row.querySelector(".expense-payee-field");
  const payeeInput = row.querySelector("[name='item_external_payee']");
  if (cardField) {
    cardField.hidden = source !== "company_card";
    if (source === "company_card") {
      // 持卡人选项随归属员工变化；已是有效选项则保留原选择。
      const current = cardSelect.value;
      cardSelect.innerHTML = '<option value="">选择公司卡</option>' + cardOptionsFor(currentBeneficiaryId());
      if ([...cardSelect.options].some((option) => option.value === current)) cardSelect.value = current;
      cardSelect.required = true;
    } else {
      cardSelect.required = false;
      cardSelect.value = "";
    }
  }
  if (payeeField) {
    payeeField.hidden = source !== "company_direct";
    payeeInput.required = source === "company_direct";
    if (source !== "company_direct") payeeInput.value = "";
  }
  // 个人车油费只能员工垫付（决策 D8）：禁用公司卡/直付选项。
  const projectSelect = row.querySelector(".expense-project-select");
  const isPersonalFuel = Boolean(expenseProject(projectSelect?.value)?.isFuel)
    && row.querySelector("[name='fuel_vehicle_type']")?.value === "personal";
  fundingSelect.querySelectorAll("option").forEach((option) => {
    if (option.value !== "employee") option.disabled = isPersonalFuel;
  });
  if (isPersonalFuel) {
    fundingSelect.value = "employee";
    syncFundingFields(row);
  }
}

function syncFuelVehicleField(row) {
  const projectSelect = row.querySelector(".expense-project-select");
  const field = row.querySelector(".fuel-vehicle-field");
  const vehicleSelect = field?.querySelector('[name="fuel_vehicle_type"]');
  if (!projectSelect || !field || !vehicleSelect) return;
  const isFuel = Boolean(expenseProject(projectSelect.value)?.isFuel);
  field.hidden = !isFuel;
  vehicleSelect.required = isFuel;
  if (!isFuel) vehicleSelect.value = "";
  syncFundingFields(row);
}

function syncLodgingLimitWarning(row) {
  const projectSelect = row.querySelector(".expense-project-select");
  const amountInput = row.querySelector('[name="item_amount"]');
  const warning = row.querySelector(".lodging-limit-warning");
  if (!projectSelect || !amountInput || !warning) return;
  const limit = Number.parseFloat(window.expenseLodgingLimit) || 0;
  const amount = Number.parseFloat(amountInput.value) || 0;
  const showWarning = Boolean(expenseProject(projectSelect.value)?.isLodging) && limit > 0 && amount > limit;
  warning.hidden = !showWarning;
  warning.textContent = showWarning
    ? `提醒：住宿费超过单人参考标准 $${limit.toFixed(2)}；如为多人或连续多日合并订房，可继续提交并在明细说明中注明。`
    : "";
}

// 缺收据提示（只提示不阻止）：住宿任意金额、其他 ≥ $75 且无附件。
function syncReceiptWarning(row) {
  const warning = row.querySelector(".expense-receipt-warning");
  const amountInput = row.querySelector("[name='item_amount']");
  const projectSelect = row.querySelector(".expense-project-select");
  if (!warning || !amountInput) return;
  const amount = Number.parseFloat(amountInput.value) || 0;
  const isLodging = Boolean(expenseProject(projectSelect?.value)?.isLodging);
  const hasSavedAttachment = Boolean(row.querySelector(".saved-item-attachment"));
  const hasPendingFile = Array.from(row.querySelectorAll("input[type='file']")).some(
    (input) => input.files && input.files.length > 0
  );
  const needsReceipt = amount > 0 && (isLodging || amount >= 75);
  const show = needsReceipt && !hasSavedAttachment && !hasPendingFile;
  warning.hidden = !show;
  warning.textContent = show ? (isLodging ? "缺少收据：住宿费任意金额都需要凭证。" : "缺少收据：单行金额 ≥ $75 需要凭证。") : "";
}

function bindExpenseRows() {
  document.querySelectorAll(".remove-expense-item").forEach((button) => {
    button.onclick = () => {
      const rows = document.querySelectorAll(".expense-item-row");
      if (rows.length > 1) {
        if (
          button.closest(".expense-item-row")?.querySelector(".saved-item-attachment")
          && !window.uiConfirm("删除这条明细也会删除其已保存附件，确定继续吗？")
        ) return;
        button.closest(".expense-item-row").remove();
        updateExpenseTotal();
      }
    };
  });
  document.querySelectorAll("[name='item_amount']").forEach((input) => {
    input.oninput = () => {
      updateExpenseTotal();
      const row = input.closest(".expense-item-row");
      syncLodgingLimitWarning(row);
      syncReceiptWarning(row);
    };
  });
  document.querySelectorAll(".expense-item-row").forEach((row) => {
    const projectSelect = row.querySelector(".expense-project-select");
    projectSelect.onchange = () => {
      syncFuelVehicleField(row);
      syncLodgingLimitWarning(row);
      syncReceiptWarning(row);
    };
    const vehicleSelect = row.querySelector("[name='fuel_vehicle_type']");
    vehicleSelect.onchange = () => syncFundingFields(row);
    const fundingSelect = row.querySelector("[name='item_funding_source']");
    fundingSelect.onchange = () => syncFundingFields(row);
    syncFuelVehicleField(row);
    syncLodgingLimitWarning(row);
    syncFundingFields(row);
    syncReceiptWarning(row);
  });
}

// 归属员工变化：重刷每行卡选项（非代选角色只看本人卡）。
document.querySelector("[name='beneficiary_id']")?.addEventListener("change", () => {
  document.querySelectorAll(".expense-item-row").forEach((row) => {
    const cardSelect = row.querySelector("[name='item_card_id']");
    if (cardSelect) {
      const current = cardSelect.value;
      cardSelect.innerHTML = '<option value="">选择公司卡</option>' + cardOptionsFor(currentBeneficiaryId());
      if ([...cardSelect.options].some((option) => option.value === current)) cardSelect.value = current;
    }
  });
});

// 默认付款方式：仅对之后新增的行预选。
document.querySelector("[name='default_funding_source']")?.addEventListener("change", (event) => {
  window.expenseDefaultFundingSource = event.target.value;
});
window.expenseDefaultFundingSource = document.querySelector("[name='default_funding_source']")?.value || "employee";

addExpenseItem?.addEventListener("click", () => {
  const lineKey = newExpenseLineKey();
  const defaultFunding = window.expenseDefaultFundingSource || "employee";
  const row = document.createElement("tr");
  row.className = "expense-item-row";
  row.innerHTML = `
    <td>
      <input type="hidden" name="item_line_key" value="${lineKey}">
      <select name="project_id" class="expense-project-select" aria-label="报销项目" required>
        ${expenseProjectOptions()}
      </select>
      <label class="fuel-vehicle-field" hidden>
        <span>加油车辆 <em class="required-mark">*</em></span>
        <select name="fuel_vehicle_type" aria-label="加油车辆类型">
          <option value="">请选择车辆类型</option>
          <option value="personal">个人／自有车辆（仅员工报销）</option>
          <option value="rental">租赁车辆（可计入工单结算）</option>
        </select>
      </label>
    </td>
    <td>
      <input type="number" step="0.01" min="0.01" name="item_amount" placeholder="金额（USD）" aria-label="金额" required>
      <small class="lodging-limit-warning" hidden></small>
    </td>
    <td class="expense-funding-cell">
      <select name="item_funding_source" aria-label="付款方式" class="expense-funding-select">
        <option value="employee" ${defaultFunding === "employee" ? "selected" : ""}>员工垫付</option>
        <option value="company_card" ${defaultFunding === "company_card" ? "selected" : ""}>公司信用卡</option>
        <option value="company_direct" ${defaultFunding === "company_direct" ? "selected" : ""}>公司直付</option>
      </select>
      <label class="expense-card-field" hidden>
        <span>公司卡 <em class="required-mark">*</em></span>
        <select name="item_card_id" aria-label="公司卡" class="expense-card-select">
          <option value="">选择公司卡</option>
        </select>
      </label>
      <label class="expense-payee-field" hidden>
        <span>付款对象 <em class="required-mark">*</em></span>
        <input name="item_external_payee" placeholder="供应商/旅行社名称" aria-label="付款对象">
      </label>
      <small class="expense-receipt-warning muted-line" hidden></small>
    </td>
    <td><input name="item_description" placeholder="明细说明" aria-label="明细说明"></td>
    <td class="expense-line-attachments-cell">
      <label class="compact-file-picker">
        <span>添加附件</span>
        <input type="file" name="item_attachments_${lineKey}" accept=".doc,.docx,.xls,.xlsx,.pdf,image/*" multiple>
      </label>
    </td>
    <td><button type="button" class="ghost remove-expense-item">删除</button></td>
  `;
  expenseItems.appendChild(row);
  bindExpenseRows();
  window.setupPendingAttachmentInput?.(row.querySelector('input[type="file"]'));
  row.querySelector(".expense-project-select").focus();
});

bindExpenseRows();
updateExpenseTotal();

expenseForm?.addEventListener("submit", (event) => {
  // 提交前前端校验与后端一致（company_card 必须选卡、直付必须填付款对象）。
  for (const row of document.querySelectorAll(".expense-item-row")) {
    const source = row.querySelector("[name='item_funding_source']")?.value || "employee";
    const hasProject = Boolean(row.querySelector("[name='project_id']")?.value);
    if (!hasProject) continue;
    if (source === "company_card" && !row.querySelector("[name='item_card_id']")?.value) {
      event.preventDefault();
      window.uiAlert?.("公司信用卡支付的明细行必须选择一张公司卡。") || alert("公司信用卡支付的明细行必须选择一张公司卡。");
      expenseSubmitting = false;
      document.querySelectorAll("[data-expense-submit]").forEach((button) => {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      });
      return;
    }
    if (source === "company_direct" && !row.querySelector("[name='item_external_payee']")?.value.trim()) {
      event.preventDefault();
      window.uiAlert?.("公司直付的明细行必须填写付款对象。") || alert("公司直付的明细行必须填写付款对象。");
      expenseSubmitting = false;
      document.querySelectorAll("[data-expense-submit]").forEach((button) => {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      });
      return;
    }
  }
  if (expenseSubmitting) {
    event.preventDefault();
    return;
  }
  expenseSubmitting = true;
  const submitter = event.submitter;
  if (submitter?.name === "action") {
    const action = document.createElement("input");
    action.type = "hidden";
    action.name = "action";
    action.value = submitter.value;
    expenseForm.appendChild(action);
  }
  document.querySelectorAll("[data-expense-submit]").forEach((button) => {
    button.disabled = true;
    button.textContent = button === submitter ? "处理中..." : button.textContent;
    button.setAttribute("aria-busy", "true");
  });
});
