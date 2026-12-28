(() => {
  'use strict';

  const fieldText = value => (window.fieldTranslate ? window.fieldTranslate(value) : value);
  const $ = id => document.getElementById(id);

  function languageCode() {
    const lang = String(document.documentElement.lang || '').toLowerCase();
    if (lang.startsWith('es')) return 'es';
    if (lang.startsWith('en')) return 'en';
    return 'zh-CN';
  }

  function copy() {
    const lang = languageCode();
    const table = {
      'zh-CN': { back: '返回', expenses: '我的报销', pay: '我的工资', info: '我的信息', emptyExpenses: '暂无报销记录', emptyPay: '暂无工资记录', emptyInfo: '暂无个人信息', emptyPayments: '暂无付款记录', currentPay: '本期工资', historyPay: '历史工资', payDetails: '工资明细', payments: '付款记录', ownOnly: '仅限本人查看', loading: '正在加载', failed: '无法打开本人页面', certificates: '个人证书管理', password: '密码修改', newPassword: '新密码', confirmPassword: '确认新密码', save: '保存', upload: '上传证书', remove: '删除', view: '查看', emptyCerts: '暂无证书', saved: '已保存', saveFailed: '保存失败', passwordShort: '密码至少 8 位', passwordMismatch: '两次密码不一致', finance: '员工财务与资产', whatsapp: 'WhatsApp - PP Field AI', generateCode: '生成绑定码', unbind: '解除绑定', expiry: '到期日', category: '类别', repairs: '维修清单', emptyRepairs: '没有符合条件的设备照片。', retry: '重试' },
      en: { back: 'Back', expenses: 'My Expenses', pay: 'My Pay', info: 'My Profile', emptyExpenses: 'No expenses yet', emptyPay: 'No pay records yet', emptyInfo: 'No profile details yet', emptyPayments: 'No payment records yet', currentPay: 'Current period', historyPay: 'Pay history', payDetails: 'Pay details', payments: 'Payment history', ownOnly: 'Only your own records', loading: 'Loading', failed: 'Could not open your page', certificates: 'Personal certificates', password: 'Change password', newPassword: 'New password', confirmPassword: 'Confirm password', save: 'Save', upload: 'Upload certificate', remove: 'Delete', view: 'View', emptyCerts: 'No certificates yet', saved: 'Saved', saveFailed: 'Could not save', passwordShort: 'Password must be at least 8 characters', passwordMismatch: 'Passwords do not match', finance: 'Employee finance and assets', whatsapp: 'WhatsApp - PP Field AI', generateCode: 'Generate binding code', unbind: 'Unbind WhatsApp', expiry: 'Expiry', category: 'Category', repairs: 'Repair list', emptyRepairs: 'No matching equipment photos.', retry: 'Retry' },
      es: { back: 'Volver', expenses: 'Mis gastos', pay: 'Mi nómina', info: 'Mi perfil', emptyExpenses: 'Aún no hay gastos', emptyPay: 'Aún no hay nómina', emptyInfo: 'Aún no hay datos personales', emptyPayments: 'Aún no hay pagos', currentPay: 'Periodo actual', historyPay: 'Historial de nómina', payDetails: 'Detalle de nómina', payments: 'Historial de pagos', ownOnly: 'Solo sus propios registros', loading: 'Cargando', failed: 'No se pudo abrir su página', certificates: 'Certificados personales', password: 'Cambiar contraseña', newPassword: 'Nueva contraseña', confirmPassword: 'Confirmar contraseña', save: 'Guardar', upload: 'Subir certificado', remove: 'Eliminar', view: 'Ver', emptyCerts: 'Aún no hay certificados', saved: 'Guardado', saveFailed: 'No se pudo guardar', passwordShort: 'La contraseña debe tener al menos 8 caracteres', passwordMismatch: 'Las contraseñas no coinciden', finance: 'Finanzas y activos', whatsapp: 'WhatsApp - PP Field AI', generateCode: 'Generar código', unbind: 'Desvincular WhatsApp', expiry: 'Vencimiento', category: 'Categoría', repairs: 'Lista de reparaciones', emptyRepairs: 'No hay fotos de equipo que coincidan.', retry: 'Reintentar' }
    };
    return table[lang] || table['zh-CN'];
  }

  function escapeHtml(value) {
    return String(value || '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  function textOf(node) {
    return (node && node.textContent || '').replace(/\s+/g, ' ').trim();
  }

  function responsePath(url) {
    try { return new URL(url || '', window.location.origin).pathname; }
    catch (_) { return ''; }
  }

  function overviewPage(doc, url) {
    const path = responsePath(url);
    if (path === '/' || path === '/workspace') return true;
    const root = doc && (doc.querySelector('.erp-app, main, #userDetailsForm') || doc.body);
    const text = textOf(root);
    return text.includes('开票概览') && text.includes('未付工资金额');
  }

  function expectedPath(kind, id) {
    if (kind === 'expenses') return '/reports/expenses';
    if (kind === 'pay') return '/reports/payroll';
    return '/users/' + encodeURIComponent(id) + '/edit';
  }

  function landedOnOwnPage(kind, id, url, html) {
    const path = responsePath(url);
    if (path && path === expectedPath(kind, id)) return true;
    const source = String(html || '');
    if (kind === 'expenses') return source.includes('报销明细') || source.includes('name="person_id"');
    if (kind === 'pay') return source.includes('薪酬统计') || source.includes('合计工资');
    return source.includes('userDetailsForm') || source.includes('name="address"');
  }

  function card(lines) {
    return '<article class="field-self-card">' + lines.map(line => '<div>' + escapeHtml(line) + '</div>').join('') + '</article>';
  }

  function tableRows(doc) {
    return [...doc.querySelectorAll('table tbody tr')].filter(row => {
      const text = textOf(row);
      return text && !text.includes('没有符合条件') && !text.includes('没有薪酬记录');
    });
  }

  function cellTexts(row) {
    return [...row.querySelectorAll('td')].map(textOf);
  }

  function headerLabels(table) {
    return [...((table && table.querySelectorAll('thead th')) || [])].map(textOf);
  }

  function tableWithHeader(doc, label) {
    return [...doc.querySelectorAll('table')].find(table => headerLabels(table).includes(label)) || null;
  }

  function ownNamedRows(doc, ownerName, headerLabel) {
    const table = tableWithHeader(doc, headerLabel);
    if (!table) return [];
    const headers = headerLabels(table);
    const nameIndex = headers.indexOf(headerLabel);
    const rows = [...table.querySelectorAll('tbody tr')].filter(row => !row.querySelector('[colspan]') && textOf(row));
    const names = rows.map(row => cellTexts(row)[nameIndex] || '').filter(Boolean);
    const unique = names.filter((name, index) => names.indexOf(name) === index);
    return rows.filter(row => {
      const name = cellTexts(row)[nameIndex] || '';
      if (ownerName && name === ownerName) return true;
      return unique.length === 1 && name === unique[0];
    }).map(row => ({ headers, cells: cellTexts(row) }));
  }

  function cellByHeader(row, label) {
    const index = row.headers.indexOf(label);
    return index >= 0 ? (row.cells[index] || '') : '';
  }

  function payrollPeriod(doc) {
    const start = doc.querySelector('input[name="period_start"]');
    const end = doc.querySelector('input[name="period_end"]');
    return { start: start ? start.value : '', end: end ? end.value : '' };
  }

  function summaryLines(doc) {
    const summary = doc.querySelector('.erp-summary');
    if (!summary) return [];
    const items = [...summary.querySelectorAll('.erp-summary-item')];
    if (items.length) {
      return items.map(item => {
        const label = textOf(item.querySelector('span'));
        const value = textOf(item.querySelector('strong'));
        return (label && value) ? (label + ' ' + value) : textOf(item);
      }).filter(Boolean);
    }
    return [textOf(summary)].filter(Boolean);
  }

  function addDays(iso, days) {
    const parts = String(iso || '').split('-');
    if (parts.length !== 3) return '';
    const date = new Date(Date.UTC(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2])));
    if (Number.isNaN(date.getTime())) return '';
    date.setUTCDate(date.getUTCDate() + days);
    return date.toISOString().slice(0, 10);
  }

  async function fetchPage(url) {
    const response = await fetch(url, { cache: 'no-store', credentials: 'same-origin' });
    const html = await response.text();
    return { response, html, doc: new DOMParser().parseFromString(html, 'text/html') };
  }

  function renderExpenses(doc, ownerName) {
    const cards = [];
    tableRows(doc).forEach(row => {
      if (row.querySelector('[colspan]')) return;
      const cells = cellTexts(row);
      if (cells.length < 10) return;
      const beneficiary = cells[9] || '';
      if (ownerName && beneficiary && beneficiary !== ownerName) return;
      cards.push(card([cells[0], cells[8], cells[5], cells[7], cells[11], cells[12], cells[13], beneficiary].filter(Boolean)));
    });
    if (!cards.length) {
      [...doc.querySelectorAll('.erp-cards .erp-card')].forEach(article => {
        const text = textOf(article);
        if (!text || text.includes('没有符合条件')) return;
        cards.push(card([
          textOf(article.querySelector('.erp-card-code')),
          textOf(article.querySelector('.erp-card-sub')),
          textOf(article.querySelector('.erp-cert-file')),
          textOf(article.querySelector('.erp-card-metrics'))
        ].filter(Boolean)));
      });
    }
    return cards;
  }

  function renderPaySummary(doc, ownerName, heading) {
    const words = copy();
    const period = payrollPeriod(doc);
    const rows = ownNamedRows(doc, ownerName, '员工');
    let html = '<section class="field-self-card"><h2>' + escapeHtml(heading) + '</h2>';
    if (period.start || period.end) html += '<div>' + escapeHtml((period.start || '') + ' ~ ' + (period.end || '')) + '</div>';
    summaryLines(doc).forEach(line => { html += '<div>' + escapeHtml(line) + '</div>'; });
    if (!rows.length) {
      html += '<p>' + escapeHtml(words.emptyPay) + '</p></section>';
      return { html, count: 0 };
    }
    rows.forEach(row => {
      html += '<div class="field-self-line">' + escapeHtml([
        cellByHeader(row, '员工'),
        cellByHeader(row, '员工等级'),
        cellByHeader(row, '基本工资') ? ('基本工资: ' + cellByHeader(row, '基本工资')) : '',
        cellByHeader(row, '出勤天数') ? ('出勤天数: ' + cellByHeader(row, '出勤天数')) : '',
        cellByHeader(row, '合计工资') ? ('合计工资: ' + cellByHeader(row, '合计工资')) : ''
      ].filter(Boolean).join(' · ')) + '</div>';
    });
    html += '</section>';
    return { html, count: rows.length };
  }

  function renderPayDetails(doc, ownerName) {
    const words = copy();
    const rows = ownNamedRows(doc, ownerName, '员工');
    let html = '<section class="field-self-card"><h2>' + escapeHtml(words.payDetails) + '</h2>';
    if (!rows.length) {
      html += '<p>' + escapeHtml(words.emptyPay) + '</p></section>';
      return { html, count: 0 };
    }
    rows.forEach(row => {
      html += card([
        cellByHeader(row, '日期'),
        cellByHeader(row, '工单'),
        cellByHeader(row, '站点'),
        cellByHeader(row, '基本工资') ? ('基本工资: ' + cellByHeader(row, '基本工资')) : '',
        cellByHeader(row, '合计工资') ? ('合计工资: ' + cellByHeader(row, '合计工资')) : ''
      ].filter(Boolean));
    });
    html += '</section>';
    return { html, count: rows.length };
  }

  function renderPayments(doc, ownerName) {
    const words = copy();
    const rows = ownNamedRows(doc, ownerName, '员工');
    let html = '<section class="field-self-card"><h2>' + escapeHtml(words.payments) + '</h2>';
    if (!rows.length) {
      html += '<p>' + escapeHtml(words.emptyPayments) + '</p></section>';
      return { html, count: 0 };
    }
    rows.forEach(row => {
      html += card([
        cellByHeader(row, '付款单'),
        cellByHeader(row, '类型'),
        cellByHeader(row, '实付') ? ('实付: ' + cellByHeader(row, '实付')) : '',
        cellByHeader(row, '状态'),
        cellByHeader(row, '创建时间')
      ].filter(Boolean));
    });
    html += '</section>';
    return { html, count: rows.length };
  }

  function renderPayFinance(doc) {
    const words = copy();
    const finance = doc.querySelector('.user-fact-grid');
    if (!finance) return '';
    let html = '<section class="field-self-card"><h2>' + escapeHtml(words.finance) + '</h2>';
    [...finance.querySelectorAll('p')].forEach(row => { html += '<div>' + escapeHtml(textOf(row)) + '</div>'; });
    html += '</section>';
    return html;
  }

  async function loadOwnPay(id, ownerName) {
    const words = copy();
    const current = await fetchPage('/reports/payroll?worker_id=' + encodeURIComponent(id));
    if (!current.response.ok) throw new Error('HTTP ' + current.response.status);
    if (!landedOnOwnPage('pay', id, current.response.url, current.html) || overviewPage(current.doc, current.response.url)) {
      throw new Error('HTTP ' + current.response.status + ' ' + responsePath(current.response.url));
    }
    const period = payrollPeriod(current.doc);
    const historyStart = addDays(period.end || period.start, -370) || period.start;
    const historyEnd = period.end || period.start;
    const historyUrl = '/reports/payroll?worker_id=' + encodeURIComponent(id)
      + (historyStart ? '&period_start=' + encodeURIComponent(historyStart) : '')
      + (historyEnd ? '&period_end=' + encodeURIComponent(historyEnd) : '');
    const detailUrl = '/reports/payroll-details?worker_id=' + encodeURIComponent(id)
      + (historyStart ? '&date_from=' + encodeURIComponent(historyStart) : '')
      + (historyEnd ? '&date_to=' + encodeURIComponent(historyEnd) : '');
    const pages = await Promise.all([
      fetchPage(historyUrl).catch(() => null),
      fetchPage(detailUrl).catch(() => null),
      fetchPage('/employee-payments?employee_id=' + encodeURIComponent(id)).catch(() => null),
      fetchPage('/users/' + encodeURIComponent(id) + '/edit').catch(() => null)
    ]);
    const [history, details, payments, profile] = pages;
    const currentBlock = renderPaySummary(current.doc, ownerName, words.currentPay);
    const historyBlock = history && history.response.ok && !overviewPage(history.doc, history.response.url)
      ? renderPaySummary(history.doc, ownerName, words.historyPay) : { html: '', count: 0 };
    const detailBlock = details && details.response.ok && !overviewPage(details.doc, details.response.url)
      ? renderPayDetails(details.doc, ownerName) : { html: '', count: 0 };
    const paymentBlock = payments && payments.response.ok && !overviewPage(payments.doc, payments.response.url)
      ? renderPayments(payments.doc, ownerName)
      : { html: '<section class="field-self-card"><h2>' + escapeHtml(words.payments) + '</h2><p>' + escapeHtml(words.emptyPayments) + '</p></section>', count: 0 };
    const finance = profile && profile.response.ok ? renderPayFinance(profile.doc) : '';
    let html = currentBlock.html + historyBlock.html + detailBlock.html + paymentBlock.html + finance;
    if (!currentBlock.count && !historyBlock.count && !detailBlock.count && !paymentBlock.count) {
      html = '<p>' + escapeHtml(words.emptyPay) + '</p>' + paymentBlock.html + finance;
    }
    return html;
  }

  function controlValue(el) {
    if (!el) return '';
    if (el.tagName === 'SELECT') {
      if (el.options && el.selectedIndex >= 0) return String(el.options[el.selectedIndex].value || '').trim();
      return String(el.value || '').trim();
    }
    if (el.tagName === 'TEXTAREA') return String(el.value || el.textContent || el.getAttribute('value') || '').trim();
    if (el.type === 'checkbox' || el.type === 'radio') return el.checked ? String(el.value || '1') : '';
    if (el.type === 'file' || el.type === 'password') return '';
    return String(el.value || el.getAttribute('value') || '').trim();
  }

  function labelCaption(label) {
    if (!label) return '';
    const clone = label.cloneNode(true);
    clone.querySelectorAll('input, select, textarea, a, button').forEach(node => node.remove());
    return textOf(clone).replace(/\*$/, '').trim();
  }

  function profileCertificates(doc) {
    let rows = [...doc.querySelectorAll('#userDetailsForm [data-attachment-row], [data-user-attachments] [data-attachment-row], [data-attachment-row]')];
    if (!rows.length) {
      rows = [...doc.querySelectorAll('a[href*="user-attachments"]')].map(link => link.closest('[data-attachment-row], .attachment-row, li, div') || link);
    }
    const seen = {};
    return rows.map(row => {
      const link = row.matches && row.matches('a[href*="attachment"]') ? row : (row.querySelector && row.querySelector('a[href*="user-attachments"], a[href*="attachment"]'));
      const del = row.querySelector && row.querySelector('[data-delete-user-attachment]');
      const preview = link ? link.getAttribute('href') : '';
      let name = (link && (link.getAttribute('data-preview-name') || textOf(link))) || textOf(row);
      name = String(name || '').replace(/^证书附件[:：]\s*/, '').replace(/删除$/, '').trim();
      const attachmentId = String(preview || '').match(/user-attachments\/(\d+)/);
      let remove = del ? del.getAttribute('data-delete-user-attachment') : '';
      if (!remove && attachmentId) remove = '/user-attachments/' + attachmentId[1] + '/delete';
      let previewUrl = preview;
      if (!previewUrl && attachmentId) previewUrl = '/user-attachments/' + attachmentId[1] + '/preview';
      return { name, preview: previewUrl, remove, category: row.getAttribute && (row.getAttribute('data-category') || ''), expiry: row.getAttribute && (row.getAttribute('data-expiry') || '') };
    }).filter(item => {
      if (!item.name || seen[item.preview || item.name]) return false;
      seen[item.preview || item.name] = true;
      return true;
    });
  }

  function renderControl(el) {
    const name = el.getAttribute('name') || '';
    const readonly = el.hasAttribute('readonly') || el.hasAttribute('disabled');
    const attrs = (name ? ' name="' + escapeHtml(name) + '"' : '') + (readonly ? ' readonly' : '');
    if (el.tagName === 'TEXTAREA') {
      return '<textarea' + attrs + ' rows="3">' + escapeHtml(controlValue(el) || el.textContent || '') + '</textarea>';
    }
    if (el.tagName === 'SELECT') {
      let html = '<select' + attrs + '>';
      [...(el.options || [])].forEach(opt => {
        html += '<option value="' + escapeHtml(opt.value) + '"' + (opt.selected ? ' selected' : '') + '>' + escapeHtml(textOf(opt)) + '</option>';
      });
      return html + '</select>';
    }
    if (el.type === 'file') {
      return '<input type="file"' + (name ? ' name="' + escapeHtml(name) + '"' : ' name="attachments"') + ' multiple>';
    }
    if (el.type === 'checkbox') {
      return '<input type="checkbox"' + attrs + ' value="' + escapeHtml(el.value || '') + '"' + (el.checked ? ' checked' : '') + '>';
    }
    const type = el.type === 'password' || el.type === 'email' || el.type === 'tel' ? el.type : 'text';
    const extra = type === 'password' ? ' minlength="8" autocomplete="new-password" placeholder="' + escapeHtml(el.getAttribute('placeholder') || '') + '"' : '';
    return '<input type="' + type + '"' + attrs + extra + ' value="' + escapeHtml(type === 'password' ? '' : controlValue(el)) + '">';
  }

  function renderInfo(doc) {
    const words = copy();
    const form = doc.querySelector('#userDetailsForm');
    if (!form) return '';
    let html = '';
    const finance = doc.querySelector('.user-fact-grid');
    if (finance) {
      html += '<section class="field-self-card"><h2>' + escapeHtml(words.finance) + '</h2>';
      [...finance.querySelectorAll('p')].forEach(row => { html += '<div>' + escapeHtml(textOf(row)) + '</div>'; });
      html += '</section>';
    }
    const userId = (doc.querySelector('[data-whatsapp-binding]') || {}).getAttribute?.('data-user-id') || '';
    html += '<form id="pp-profile-form" method="post" enctype="multipart/form-data" novalidate action="/users/' + escapeHtml(userId) + '/edit" class="field-self-form">';
    [...form.querySelectorAll('input[type="hidden"][name]')].forEach(hidden => {
      html += '<input type="hidden" name="' + escapeHtml(hidden.name) + '" value="' + escapeHtml(hidden.value || '') + '">';
    });
    let renderedPassword = false;
    [...form.querySelectorAll('label')].forEach(label => {
      if (label.closest('[data-whatsapp-binding], .assignment-table, [data-user-attachments]')) return;
      const control = label.querySelector('input, select, textarea');
      const caption = labelCaption(label) || textOf(label);
      if (!control) {
        if (caption) html += '<label class="field-self-card">' + escapeHtml(caption) + '<input value="' + escapeHtml(textOf(label).replace(caption, '').replace('查看税务身份历史', '').trim()) + '" readonly></label>';
        return;
      }
      if (control.type === 'file' || control.name === 'attachments') return;
      if (control.name === 'password' || control.type === 'password') {
        renderedPassword = true;
        html += '<section class="field-self-card"><h2>' + escapeHtml(words.password) + '</h2>';
        html += '<label>' + escapeHtml(caption || words.newPassword) + renderControl(control) + '</label>';
        html += '<label>' + escapeHtml(words.confirmPassword) + '<input type="password" id="pp-password-confirm" minlength="8" autocomplete="new-password"></label></section>';
        return;
      }
      html += '<label class="field-self-card">' + escapeHtml(caption) + renderControl(control) + '</label>';
    });
    ['name', 'english_name', 'email', 'phone', 'address', 'role', 'client_id', 'country_code', 'default_language', 'employee_grade_id'].forEach(fieldName => {
      if (html.includes('name="' + fieldName + '"')) return;
      const missing = form.querySelector('[name="' + fieldName + '"]');
      if (!missing) return;
      html += '<label class="field-self-card">' + escapeHtml(fieldName) + renderControl(missing) + '</label>';
    });
    html += '<section class="field-self-card" data-pp-whatsapp="1"><h2>' + escapeHtml(words.whatsapp) + '</h2>';
    html += '<p data-pp-whatsapp-status>' + escapeHtml(words.loading) + '</p>';
    html += '<button type="button" class="field-touch-action" data-pp-whatsapp-generate>' + escapeHtml(words.generateCode) + '</button> ';
    html += '<button type="button" class="field-touch-action" data-pp-whatsapp-unbind hidden>' + escapeHtml(words.unbind) + '</button>';
    html += '<p data-pp-whatsapp-code hidden class="field-self-code"></p></section>';
    html += '<section class="field-self-card"><h2>' + escapeHtml(words.certificates) + '</h2>';
    const certs = profileCertificates(doc);
    if (!certs.length) html += '<p>' + escapeHtml(words.emptyCerts) + '</p>';
    certs.forEach(cert => {
      html += '<div class="field-self-cert"><span>' + escapeHtml(cert.name);
      if (cert.category) html += ' · ' + escapeHtml(words.category) + ' ' + escapeHtml(cert.category);
      if (cert.expiry) html += ' · ' + escapeHtml(words.expiry) + ' ' + escapeHtml(cert.expiry);
      html += '</span>';
      if (cert.preview) html += '<button type="button" class="field-touch-action" data-pp-cert-view="' + escapeHtml(cert.preview) + '">' + escapeHtml(words.view) + '</button>';
      if (cert.remove) html += '<button type="button" class="field-touch-action" data-pp-cert-delete="' + escapeHtml(cert.remove) + '">' + escapeHtml(words.remove) + '</button>';
      html += '</div>';
    });
    html += '<label>' + escapeHtml(words.upload) + '<input type="file" name="attachments" multiple></label></section>';
    if (!renderedPassword) {
      html += '<section class="field-self-card"><h2>' + escapeHtml(words.password) + '</h2>';
      html += '<label>' + escapeHtml(words.newPassword) + '<input type="password" name="password" minlength="8" autocomplete="new-password"></label>';
      html += '<label>' + escapeHtml(words.confirmPassword) + '<input type="password" id="pp-password-confirm" minlength="8" autocomplete="new-password"></label></section>';
    }
    html += '<p id="pp-profile-status" class="muted"></p>';
    html += '<button type="submit" class="field-touch-action primary">' + escapeHtml(words.save) + '</button></form>';
    html += '<div id="pp-cert-preview" hidden><button type="button" class="field-touch-action" id="pp-cert-preview-close">' + escapeHtml(words.back) + '</button><div id="pp-cert-preview-frame" class="field-self-preview"></div></div>';
    return html;
  }

  function bindWhatsApp(userId) {
    const words = copy();
    const status = document.querySelector('[data-pp-whatsapp-status]');
    const generate = document.querySelector('[data-pp-whatsapp-generate]');
    const unbind = document.querySelector('[data-pp-whatsapp-unbind]');
    const codeBox = document.querySelector('[data-pp-whatsapp-code]');
    if (!status || !userId) return;
    const refresh = () => {
      fetch('/api/v1/users/' + encodeURIComponent(userId) + '/whatsapp', { credentials: 'same-origin', cache: 'no-store' })
        .then(response => response.ok ? response.json() : Promise.reject(new Error('HTTP ' + response.status)))
        .then(data => {
          if (data && data.bound) {
            status.textContent = (data.phone_number || '') + (data.display_name ? ' · ' + data.display_name : '');
            if (unbind) unbind.hidden = false;
          } else {
            status.textContent = fieldText('未绑定');
            if (unbind) unbind.hidden = true;
          }
        })
        .catch(() => { status.textContent = fieldText('无法加载'); });
    };
    if (generate) generate.addEventListener('click', () => {
      fetch('/api/v1/users/' + encodeURIComponent(userId) + '/whatsapp/binding-code', { method: 'POST', credentials: 'same-origin' })
        .then(response => response.ok ? response.json() : Promise.reject(new Error('HTTP ' + response.status)))
        .then(data => {
          if (codeBox) {
            codeBox.hidden = false;
            codeBox.textContent = data.code || '';
          }
        })
        .catch(() => { status.textContent = words.saveFailed; });
    });
    if (unbind) unbind.addEventListener('click', () => {
      fetch('/api/v1/users/' + encodeURIComponent(userId) + '/whatsapp/unbind', { method: 'POST', credentials: 'same-origin' })
        .then(response => {
          if (!response.ok) throw new Error('unbind-failed');
          if (codeBox) codeBox.hidden = true;
          refresh();
        })
        .catch(() => { status.textContent = words.saveFailed; });
    });
    refresh();
  }

  function bindProfile(userId) {
    const words = copy();
    const form = document.getElementById('pp-profile-form');
    const status = document.getElementById('pp-profile-status');
    if (!form) return;
    form.setAttribute('action', '/users/' + encodeURIComponent(userId) + '/edit');
    const saveProfile = event => {
      if (event) event.preventDefault();
      const passwordInput = form.querySelector('[name="password"]');
      const confirmInput = document.getElementById('pp-password-confirm');
      const password = passwordInput ? passwordInput.value || '' : '';
      const confirm = confirmInput ? confirmInput.value || '' : '';
      if (password || confirm) {
        if (password.length < 8) { status.textContent = words.passwordShort; return; }
        if (password !== confirm) { status.textContent = words.passwordMismatch; return; }
      }
      const data = new FormData(form);
      if (!password) data.delete('password');
      status.textContent = words.loading;
      fetch('/users/' + encodeURIComponent(userId) + '/edit', { method: 'POST', body: data, credentials: 'same-origin', redirect: 'follow' })
        .then(response => response.text().then(html => {
          const doc = new DOMParser().parseFromString(html, 'text/html');
          const err = doc.querySelector('.flash.error .flash-message, .flash.warning .flash-message, .flash-message');
          if (!response.ok) throw new Error('HTTP ' + response.status);
          if (err && textOf(err) && /失败|错误|invalid|error/i.test(textOf(err))) throw new Error(textOf(err));
          openSelfService('info');
          window.setTimeout(() => {
            const note = document.getElementById('pp-profile-status');
            if (note) note.textContent = words.saved;
          }, 600);
        }))
        .catch(error => { status.textContent = (error && error.message) || words.saveFailed; });
    };
    form.addEventListener('submit', saveProfile);
    form.querySelectorAll('[data-pp-cert-delete]').forEach(button => {
      button.addEventListener('click', () => {
        fetch(button.getAttribute('data-pp-cert-delete'), {
          method: 'POST', credentials: 'same-origin',
          headers: { 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' }
        }).then(response => {
          if (!response.ok) throw new Error('delete-failed');
          openSelfService('info');
        }).catch(() => { status.textContent = words.saveFailed; });
      });
    });
    form.querySelectorAll('[data-pp-cert-view]').forEach(button => {
      button.addEventListener('click', () => {
        const preview = document.getElementById('pp-cert-preview');
        const frame = document.getElementById('pp-cert-preview-frame');
        const url = button.getAttribute('data-pp-cert-view');
        if (!preview || !frame || !url) return;
        preview.hidden = false;
        frame.innerHTML = '';
        fetch(url, { credentials: 'same-origin', cache: 'no-store' })
          .then(response => {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.blob();
          })
          .then(blob => {
            if (frame.dataset.ppObjectUrl) URL.revokeObjectURL(frame.dataset.ppObjectUrl);
            const objectUrl = URL.createObjectURL(blob);
            frame.dataset.ppObjectUrl = objectUrl;
            if ((blob.type || '').startsWith('image/')) frame.innerHTML = '<img alt="" src="' + objectUrl + '">';
            else frame.innerHTML = '<embed src="' + objectUrl + '" type="' + (blob.type || 'application/pdf') + '">';
          })
          .catch(error => { frame.textContent = (error && error.message) || words.failed; });
      });
    });
    const closePreview = document.getElementById('pp-cert-preview-close');
    if (closePreview) closePreview.addEventListener('click', () => {
      const preview = document.getElementById('pp-cert-preview');
      const frame = document.getElementById('pp-cert-preview-frame');
      if (frame) {
        if (frame.dataset.ppObjectUrl) URL.revokeObjectURL(frame.dataset.ppObjectUrl);
        frame.innerHTML = '';
      }
      if (preview) preview.hidden = true;
    });
    bindWhatsApp(userId);
  }

  function setSelfServiceView(title, note, html) {
    const heading = $('selfServiceTitle');
    const noteEl = $('selfServiceNote');
    const body = $('selfServiceBody');
    if (heading) heading.textContent = title;
    if (noteEl) noteEl.textContent = note || '';
    if (body) body.innerHTML = html || '';
  }

  async function currentSession() {
    const response = await fetch('/api/field/session', { cache: 'no-store', credentials: 'same-origin' });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.json();
  }

  async function openSelfService(kind) {
    const words = copy();
    const title = words[kind] || words.info;
    setSelfServiceView(title, words.loading, '');
    try {
      const session = await currentSession();
      const id = session && session.user && session.user.id;
      const ownerName = session && session.user && session.user.name;
      if (!id) throw new Error('session missing user.id');
      if (kind === 'pay') {
        const html = await loadOwnPay(id, ownerName);
        setSelfServiceView(title, words.ownOnly, html);
        return;
      }
      const route = kind === 'expenses'
        ? '/reports/expenses?person_id=' + encodeURIComponent(id)
        : '/users/' + encodeURIComponent(id) + '/edit';
      const page = await fetchPage(route);
      if (!page.response.ok) throw new Error('HTTP ' + page.response.status);
      if (!landedOnOwnPage(kind, id, page.response.url, page.html) || overviewPage(page.doc, page.response.url)) {
        throw new Error('HTTP ' + page.response.status + ' ' + responsePath(page.response.url));
      }
      if (kind === 'expenses') {
        const cards = renderExpenses(page.doc, ownerName);
        const html = cards.length ? cards.join('') : '<p>' + escapeHtml(words.emptyExpenses) + '</p>';
        setSelfServiceView(title, words.ownOnly, html);
        return;
      }
      const html = renderInfo(page.doc) || ('<p>' + escapeHtml(words.emptyInfo) + '</p>');
      setSelfServiceView(title, words.ownOnly, html);
      bindProfile(id);
    } catch (error) {
      setSelfServiceView(title, (error && error.message) || words.failed, '<button type="button" class="field-touch-action" id="selfServiceRetry">' + escapeHtml(words.retry) + '</button>');
      $('selfServiceRetry')?.addEventListener('click', () => openSelfService(kind));
    }
  }

  function renderRepairRows(doc) {
    const words = copy();
    const cards = [];
    tableRows(doc).forEach(row => {
      if (row.querySelector('[colspan]')) return;
      const cells = cellTexts(row);
      if (cells.length < 6) return;
      cards.push(card(cells.filter(Boolean)));
    });
    if (!cards.length) {
      [...doc.querySelectorAll('.erp-cards .erp-card, .repair-ledger-card')].forEach(article => {
        const text = textOf(article);
        if (!text || text.includes('没有符合条件')) return;
        cards.push(card([text]));
      });
    }
    return cards.length ? cards.join('') : '<p>' + escapeHtml(words.emptyRepairs) + '</p>';
  }

  async function openRepairList() {
    const words = copy();
    const body = $('ledgerRepairBody');
    const note = $('ledgerRepairNote');
    if (note) note.textContent = words.loading;
    if (body) body.innerHTML = '';
    try {
      const page = await fetchPage('/reports/field-repairs');
      if (!page.response.ok || overviewPage(page.doc, page.response.url) || responsePath(page.response.url) === '/workspace') {
        throw new Error(words.failed);
      }
      if (note) note.textContent = '';
      if (body) body.innerHTML = renderRepairRows(page.doc);
    } catch (error) {
      if (note) note.textContent = (error && error.message) || words.failed;
    }
  }

  window.fieldOpenSelfService = openSelfService;
  window.fieldOpenRepairList = openRepairList;
  window.fieldSelfServiceCopy = copy;
})();
