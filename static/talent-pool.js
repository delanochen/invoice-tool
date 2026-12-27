(function () {
  const root = document.querySelector("[data-talent-pool]");
  if (!root) return;

  const checks = () => Array.from(root.querySelectorAll("[data-person-check]"));
  const selectedIds = () => checks().filter((box) => box.checked).map((box) => box.value);
  const countNode = root.querySelector("[data-selected-count]");

  function refreshCount() {
    if (countNode) countNode.textContent = "已选 " + selectedIds().length + " 人";
  }

  root.addEventListener("change", function (event) {
    if (event.target.matches("[data-select-all]")) {
      checks().forEach((box) => {
        box.checked = event.target.checked;
      });
    }
    if (event.target.matches("[data-person-check], [data-select-all]")) refreshCount();
  });

  const bulkForm = root.querySelector("[data-bulk-tag-form]");
  if (bulkForm) {
    bulkForm.addEventListener("submit", function () {
      bulkForm.querySelectorAll("input[name='person_ids']").forEach((node) => node.remove());
      selectedIds().forEach((id) => {
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = "person_ids";
        input.value = id;
        bulkForm.appendChild(input);
      });
    });
  }

  document.querySelectorAll("[data-open-dialog]").forEach((button) => {
    button.addEventListener("click", function () {
      const dialog = document.getElementById(button.getAttribute("data-open-dialog"));
      if (dialog && dialog.showModal) dialog.showModal();
    });
  });
  document.querySelectorAll("[data-close-dialog]").forEach((button) => {
    button.addEventListener("click", function () {
      const dialog = document.getElementById(button.getAttribute("data-close-dialog"));
      if (dialog) dialog.close();
    });
  });

  const dialog = document.getElementById("talentOutreachDialog");
  const form = document.querySelector("[data-outreach-form]");
  if (!dialog || !form) return;

  function currentFilters() {
    const filterForm = root.querySelector("[data-talent-filter]");
    const data = {};
    if (!filterForm) return data;
    new FormData(filterForm).forEach((value, key) => {
      if (key === "tag_id") {
        data.tag_ids = data.tag_ids || [];
        data.tag_ids.push(value);
      } else {
        data[key] = value;
      }
    });
    return data;
  }

  async function refreshPreview(channel) {
    const preview = dialog.querySelector("[data-outreach-preview]");
    const selectFiltered = dialog.querySelector("[data-select-filtered-box]");
    const ids = selectFiltered && selectFiltered.checked ? [] : selectedIds();
    const response = await fetch("/talent-pool/outreach/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        channel: channel,
        person_ids: ids,
        select_filtered: Boolean(selectFiltered && selectFiltered.checked),
        filters: currentFilters(),
      }),
    });
    const payload = await response.json();
    preview.textContent =
      "已选 " + payload.selected + " 人，将发送 " + payload.sendable +
      " 人，跳过 " + payload.skipped + " 人（缺少有效" + (channel === "sms" ? "电话" : "邮箱") + "）。";
    const help = dialog.querySelector("[data-sms-help]");
    const submit = dialog.querySelector("[data-outreach-submit]");
    if (channel === "sms") {
      help.hidden = payload.sms_configured;
      submit.disabled = !payload.sms_configured;
    } else {
      help.hidden = true;
      submit.disabled = false;
    }
    const holder = form.querySelector("[data-outreach-ids]");
    holder.innerHTML = "";
    (payload.sendable_ids || []).concat([]).forEach((id) => {
      const input = document.createElement("input");
      input.type = "hidden";
      input.name = "person_ids";
      input.value = id;
      holder.appendChild(input);
    });
    if (!(selectFiltered && selectFiltered.checked) && !ids.length) {
      preview.textContent = "请先勾选人才，或选择“发送当前筛选结果”。";
    }
  }

  document.querySelectorAll("[data-open-outreach]").forEach((button) => {
    button.addEventListener("click", function () {
      const channel = button.getAttribute("data-open-outreach");
      form.querySelector("[data-outreach-channel]").value = channel;
      dialog.querySelector("[data-outreach-title]").textContent = channel === "sms" ? "批量发短信" : "批量发邮件";
      const subject = form.querySelector("[data-email-subject]");
      subject.hidden = channel === "sms";
      subject.querySelector("input").required = channel !== "sms";
      dialog.querySelector("[data-outreach-submit]").disabled = channel === "sms";
      dialog.showModal();
      refreshPreview(channel);
    });
  });

  const filteredBox = dialog.querySelector("[data-select-filtered-box]");
  if (filteredBox) {
    filteredBox.addEventListener("change", function () {
      form.querySelector("[data-select-filtered]").value = filteredBox.checked ? "1" : "0";
      refreshPreview(form.querySelector("[data-outreach-channel]").value);
    });
  }
})();
