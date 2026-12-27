(function () {
  try {
    if (window.__ppNativeEnhanceStarted) {
      if (window.__ppApplyNativeEnhancements) window.__ppApplyNativeEnhancements();
      return;
    }
    window.__ppNativeEnhanceStarted = true;

    var applying = false;
    var sessionRequested = false;
    var userId = null;
    var lastLanguage = '';
    var labels = {
      expenses: { 'zh-CN': '我的报销', en: 'My Expenses', es: 'Mis gastos' },
      pay: { 'zh-CN': '我的工资', en: 'My Pay', es: 'Mi nómina' },
      info: { 'zh-CN': '我的信息', en: 'My Profile', es: 'Mi perfil' }
    };

    function languageCode(raw) {
      var lang = String(raw || '').toLowerCase();
      if (lang.indexOf('es') === 0) return 'es';
      if (lang.indexOf('en') === 0) return 'en';
      if (lang.indexOf('zh') === 0) return 'zh-CN';
      return '';
    }

    function detectLanguage() {
      var select = document.querySelector('form[action="/language"] select[name="language"]')
        || document.querySelector('select[name="language"]');
      var fromSelect = select && languageCode(select.value);
      if (fromSelect) return fromSelect;
      var fromHtml = languageCode(document.documentElement.lang);
      if (fromHtml) return fromHtml;
      try {
        var stored = languageCode(window.localStorage && (localStorage.getItem('language') || localStorage.getItem('ui-language')));
        if (stored) return stored;
      } catch (error) {}
      var text = (document.body && document.body.innerText) || '';
      if (text.indexOf('现场工作') >= 0 || text.indexOf('我的工单') >= 0 || text.indexOf('当前工单') >= 0 || text.indexOf('系统设置') >= 0) return 'zh-CN';
      if (text.indexOf('Trabajo de campo') >= 0 || text.indexOf('Mis trabajos') >= 0 || text.indexOf('Mi perfil') >= 0) return 'es';
      if (text.indexOf('Field Work') >= 0 || text.indexOf('My jobs') >= 0 || text.indexOf('Current job') >= 0) return 'en';
      return '';
    }

    function postLanguage() {
      var language = detectLanguage();
      if (!language || language === lastLanguage) return;
      window.PPFieldLanguage = language;
      try {
        window.webkit.messageHandlers.ppLanguage.postMessage(language);
        lastLanguage = language;
      } catch (error) {}
    }

    function headerElement() {
      var header = document.querySelector('header.fw-header, .fw-header');
      if (header) return header;
      var names = document.querySelectorAll('strong, b, span, div');
      for (var i = 0; i < names.length; i += 1) {
        if ((names[i].textContent || '').trim() === 'Prasinos Power') {
          return names[i].closest('header, .fw-header, div') || names[i].parentElement;
        }
      }
      return null;
    }

    function applyLogo() {
      var uri = window.PPFieldLogoDataURI || '';
      var header = headerElement();
      if (!uri || !header) return;
      var img = header.querySelector('img');
      if (!img) {
        img = document.createElement('img');
        header.insertBefore(img, header.firstChild);
      }
      if (img.getAttribute('src') !== uri) img.src = uri;
      img.alt = '';
      img.width = 36;
      img.height = 36;
      img.style.width = '36px';
      img.style.height = '36px';
      img.style.borderRadius = '22%';
      img.setAttribute('data-pp-official-logo', '1');
      Array.prototype.slice.call(header.querySelectorAll('svg')).forEach(function (svg) {
        if (svg && svg.parentNode) svg.parentNode.removeChild(svg);
      });
    }

    function findMenu() {
      var menu = document.querySelector('.field-profile-menu, [data-panel="profile"] ul');
      if (menu) return menu;
      var nodes = document.querySelectorAll('button, a, span');
      for (var i = 0; i < nodes.length; i += 1) {
        var text = (nodes[i].textContent || '').trim();
        if (text === '我的工单' || text === 'My jobs' || text === 'My Jobs' || text === 'Mis trabajos') {
          return nodes[i].closest('ul, .card, .field-profile-menu');
        }
      }
      return null;
    }

    function labelFor(key) {
      var lang = languageCode(window.PPFieldLanguage || detectLanguage()) || 'zh-CN';
      return (labels[key] && (labels[key][lang] || labels[key]['zh-CN'])) || '';
    }

    function iconHref(kind) {
      if (kind === 'pay') return '#tab-ledger';
      if (kind === 'info') return '#tab-profile';
      return '#pt-other';
    }

    function copy() {
      var lang = languageCode(window.PPFieldLanguage || detectLanguage()) || 'zh-CN';
      var table = {
        'zh-CN': { back: '返回', expenses: '我的报销', pay: '我的工资', info: '我的信息', emptyExpenses: '暂无报销记录', emptyPay: '暂无工资记录', emptyInfo: '暂无个人信息', emptyPayments: '暂无付款记录', currentPay: '本期工资', historyPay: '历史工资', payDetails: '工资明细', payments: '付款记录', closed: '暂未开放', ownOnly: '仅限本人查看', loading: '正在加载', failed: '无法打开本人页面', name: '姓名', email: '邮箱', phone: '电话', address: '地址', certificates: '个人证书管理', password: '密码修改', newPassword: '新密码', confirmPassword: '确认新密码', save: '保存', upload: '上传证书', remove: '删除', view: '查看', emptyCerts: '暂无证书', saved: '已保存', saveFailed: '保存失败', passwordShort: '密码至少 8 位', passwordMismatch: '两次密码不一致', missing: '未填写', finance: '员工财务与资产', whatsapp: 'WhatsApp - PP Field AI', generateCode: '生成绑定码', unbind: '解除绑定', expiry: '到期日', category: '类别' },
        en: { back: 'Back', expenses: 'My Expenses', pay: 'My Pay', info: 'My Profile', emptyExpenses: 'No expenses yet', emptyPay: 'No pay records yet', emptyInfo: 'No profile details yet', emptyPayments: 'No payment records yet', currentPay: 'Current period', historyPay: 'Pay history', payDetails: 'Pay details', payments: 'Payment history', closed: 'Not available yet', ownOnly: 'Only your own records', loading: 'Loading', failed: 'Could not open your page', name: 'Name', email: 'Email', phone: 'Phone', address: 'Address', certificates: 'Personal certificates', password: 'Change password', newPassword: 'New password', confirmPassword: 'Confirm password', save: 'Save', upload: 'Upload certificate', remove: 'Delete', view: 'View', emptyCerts: 'No certificates yet', saved: 'Saved', saveFailed: 'Could not save', passwordShort: 'Password must be at least 8 characters', passwordMismatch: 'Passwords do not match', missing: 'Not filled in', finance: 'Employee finance and assets', whatsapp: 'WhatsApp - PP Field AI', generateCode: 'Generate binding code', unbind: 'Unbind WhatsApp', expiry: 'Expiry', category: 'Category' },
        es: { back: 'Volver', expenses: 'Mis gastos', pay: 'Mi nómina', info: 'Mi perfil', emptyExpenses: 'Aún no hay gastos', emptyPay: 'Aún no hay nómina', emptyInfo: 'Aún no hay datos personales', emptyPayments: 'Aún no hay pagos', currentPay: 'Periodo actual', historyPay: 'Historial de nómina', payDetails: 'Detalle de nómina', payments: 'Historial de pagos', closed: 'Aún no disponible', ownOnly: 'Solo sus propios registros', loading: 'Cargando', failed: 'No se pudo abrir su página', name: 'Nombre', email: 'Correo', phone: 'Teléfono', address: 'Dirección', certificates: 'Certificados personales', password: 'Cambiar contraseña', newPassword: 'Nueva contraseña', confirmPassword: 'Confirmar contraseña', save: 'Guardar', upload: 'Subir certificado', remove: 'Eliminar', view: 'Ver', emptyCerts: 'Aún no hay certificados', saved: 'Guardado', saveFailed: 'No se pudo guardar', passwordShort: 'La contraseña debe tener al menos 8 caracteres', passwordMismatch: 'Las contraseñas no coinciden', missing: 'Sin completar', finance: 'Finanzas y activos', whatsapp: 'WhatsApp - PP Field AI', generateCode: 'Generar código', unbind: 'Desvincular WhatsApp', expiry: 'Vencimiento', category: 'Categoría' }
      };
      return table[lang] || table['zh-CN'];
    }

    function responsePath(url) {
      try {
        return new URL(url || '', window.location.origin).pathname;
      } catch (error) {
        return '';
      }
    }

    function overviewPage(doc, url) {
      var path = responsePath(url);
      if (path === '/' || path === '/workspace') return true;
      var root = doc && (doc.querySelector('.erp-app, main, #userDetailsForm') || doc.body);
      var text = textOf(root);
      return text.indexOf('开票概览') >= 0 && text.indexOf('未付工资金额') >= 0;
    }

    function expectedPath(kind, id) {
      if (kind === 'expenses') return '/reports/expenses';
      if (kind === 'pay') return '/reports/payroll';
      return '/users/' + encodeURIComponent(id) + '/edit';
    }

    function landedOnOwnPage(kind, id, url, html) {
      var path = responsePath(url);
      if (path && path === expectedPath(kind, id)) return true;
      var source = String(html || '');
      if (kind === 'expenses') return source.indexOf('报销明细') >= 0 || source.indexOf('name="person_id"') >= 0;
      if (kind === 'pay') return source.indexOf('薪酬统计') >= 0 || source.indexOf('合计工资') >= 0;
      return source.indexOf('userDetailsForm') >= 0 || source.indexOf('name="address"') >= 0;
    }

    function ensurePanel() {
      var panel = document.getElementById('pp-self-service');
      if (panel) return panel;
      panel = document.createElement('section');
      panel.id = 'pp-self-service';
      panel.setAttribute('hidden', '');
      panel.style.cssText = 'position:fixed;inset:0;z-index:80;background:#f3f7f6;overflow:auto;padding:16px;';
      panel.innerHTML = '<button type="button" id="pp-self-back" style="position:sticky;top:0;z-index:2;min-height:44px;padding:8px 14px;border-radius:12px;border:1px solid #dce6e2;background:#fff;"></button><h1 id="pp-self-title" style="font-size:22px;margin:16px 0 8px;"></h1><p id="pp-self-note" style="color:#60736e;"></p><div id="pp-self-body"></div>';
      panel.querySelector('#pp-self-back').addEventListener('click', function () {
        panel.setAttribute('hidden', '');
      });
      document.body.appendChild(panel);
      return panel;
    }

    function showPanel(title, note, html) {
      var panel = ensurePanel();
      var words = copy();
      panel.querySelector('#pp-self-back').textContent = words.back;
      panel.querySelector('#pp-self-title').textContent = title;
      panel.querySelector('#pp-self-note').textContent = note || words.ownOnly;
      panel.querySelector('#pp-self-body').innerHTML = html || '';
      panel.removeAttribute('hidden');
      try { window.scrollTo(0, 0); } catch (error) {}
    }

    function escapeHtml(value) {
      return String(value || '').replace(/[&<>"']/g, function (ch) {
        return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
      });
    }

    function card(lines) {
      return '<article style="background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;margin:8px 0;">' + lines.map(function (line) {
        return '<div>' + escapeHtml(line) + '</div>';
      }).join('') + '</article>';
    }

    function textOf(node) {
      return (node && node.textContent || '').replace(/\s+/g, ' ').trim();
    }

    function tableRows(doc) {
      return Array.prototype.slice.call(doc.querySelectorAll('table tbody tr')).filter(function (row) {
        var text = textOf(row);
        return text && text.indexOf('没有符合条件') < 0 && text.indexOf('没有薪酬记录') < 0;
      });
    }

    function cellTexts(row) {
      return Array.prototype.slice.call(row.querySelectorAll('td')).map(textOf);
    }

    function renderExpenses(doc, ownerName) {
      var cards = [];
      tableRows(doc).forEach(function (row) {
        if (row.querySelector('[colspan]')) return;
        var cells = cellTexts(row);
        if (cells.length < 10) return;
        var beneficiary = cells[9] || '';
        if (ownerName && beneficiary && beneficiary !== ownerName) return;
        cards.push(card([
          cells[0] || '',
          cells[8] || '',
          cells[5] || '',
          cells[7] || '',
          cells[11] || '',
          cells[12] || '',
          cells[13] || '',
          beneficiary
        ].filter(Boolean)));
      });
      if (!cards.length) {
        Array.prototype.slice.call(doc.querySelectorAll('.erp-cards .erp-card')).forEach(function (article) {
          var text = textOf(article);
          if (!text || text.indexOf('没有符合条件') >= 0) return;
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

    function addDays(iso, days) {
      var parts = String(iso || '').split('-');
      if (parts.length !== 3) return '';
      var date = new Date(Date.UTC(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2])));
      if (isNaN(date.getTime())) return '';
      date.setUTCDate(date.getUTCDate() + days);
      return date.toISOString().slice(0, 10);
    }

    function fetchPage(url) {
      return fetch(url, { cache: 'no-store', credentials: 'same-origin' }).then(function (response) {
        return response.text().then(function (html) {
          return {
            response: response,
            html: html,
            doc: new DOMParser().parseFromString(html, 'text/html')
          };
        });
      });
    }

    function headerLabels(table) {
      return Array.prototype.slice.call((table && table.querySelectorAll('thead th')) || []).map(textOf);
    }

    function tableWithHeader(doc, label) {
      var tables = Array.prototype.slice.call(doc.querySelectorAll('table'));
      for (var i = 0; i < tables.length; i += 1) {
        if (headerLabels(tables[i]).indexOf(label) >= 0) return tables[i];
      }
      return null;
    }

    function columnIndex(headers, label) {
      return headers.indexOf(label);
    }

    function ownNamedRows(doc, ownerName, headerLabel) {
      var table = tableWithHeader(doc, headerLabel);
      if (!table) return [];
      var headers = headerLabels(table);
      var nameIndex = columnIndex(headers, headerLabel);
      var rows = Array.prototype.slice.call(table.querySelectorAll('tbody tr')).filter(function (row) {
        return !row.querySelector('[colspan]') && textOf(row);
      });
      var names = rows.map(function (row) { return cellTexts(row)[nameIndex] || ''; }).filter(Boolean);
      var unique = names.filter(function (name, index) { return names.indexOf(name) === index; });
      return rows.filter(function (row) {
        var name = cellTexts(row)[nameIndex] || '';
        if (ownerName && name === ownerName) return true;
        return unique.length === 1 && name === unique[0];
      }).map(function (row) {
        return { headers: headers, cells: cellTexts(row) };
      });
    }

    function cellByHeader(row, label) {
      var index = columnIndex(row.headers, label);
      return index >= 0 ? (row.cells[index] || '') : '';
    }

    function payrollPeriod(doc) {
      var start = doc.querySelector('input[name="period_start"]');
      var end = doc.querySelector('input[name="period_end"]');
      return {
        start: start ? start.value : '',
        end: end ? end.value : ''
      };
    }

    function summaryLines(doc) {
      var summary = doc.querySelector('.erp-summary');
      if (!summary) return [];
      var items = Array.prototype.slice.call(summary.querySelectorAll('.erp-summary-item'));
      if (items.length) {
        return items.map(function (item) {
          var label = textOf(item.querySelector('span'));
          var value = textOf(item.querySelector('strong'));
          return (label && value) ? (label + ' ' + value) : textOf(item);
        }).filter(Boolean);
      }
      return [textOf(summary)].filter(Boolean);
    }

    function renderPaySummary(doc, ownerName, heading) {
      var words = copy();
      var period = payrollPeriod(doc);
      var rows = ownNamedRows(doc, ownerName, '员工');
      var html = '<section style="background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;margin:8px 0;">';
      html += '<h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(heading) + '</h2>';
      if (period.start || period.end) html += '<div>' + escapeHtml((period.start || '') + ' ~ ' + (period.end || '')) + '</div>';
      summaryLines(doc).forEach(function (line) {
        html += '<div>' + escapeHtml(line) + '</div>';
      });
      if (!rows.length) {
        html += '<p>' + escapeHtml(words.emptyPay) + '</p></section>';
        return { html: html, count: 0 };
      }
      rows.forEach(function (row) {
        html += '<div style="margin-top:8px;">' + escapeHtml([
          cellByHeader(row, '员工'),
          cellByHeader(row, '员工等级'),
          cellByHeader(row, '基本工资') ? ('基本工资: ' + cellByHeader(row, '基本工资')) : '',
          cellByHeader(row, '出勤天数') ? ('出勤天数: ' + cellByHeader(row, '出勤天数')) : '',
          cellByHeader(row, '合计工资') ? ('合计工资: ' + cellByHeader(row, '合计工资')) : ''
        ].filter(Boolean).join(' · ')) + '</div>';
      });
      html += '</section>';
      return { html: html, count: rows.length };
    }

    function renderPayDetails(doc, ownerName) {
      var words = copy();
      var rows = ownNamedRows(doc, ownerName, '员工');
      var html = '<section style="background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;margin:8px 0;">';
      html += '<h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.payDetails) + '</h2>';
      if (!rows.length) {
        html += '<p>' + escapeHtml(words.emptyPay) + '</p></section>';
        return { html: html, count: 0 };
      }
      rows.forEach(function (row) {
        html += card([
          cellByHeader(row, '日期'),
          cellByHeader(row, '工单'),
          cellByHeader(row, '站点'),
          cellByHeader(row, '基本工资') ? ('基本工资: ' + cellByHeader(row, '基本工资')) : '',
          cellByHeader(row, '合计工资') ? ('合计工资: ' + cellByHeader(row, '合计工资')) : ''
        ].filter(Boolean));
      });
      html += '</section>';
      return { html: html, count: rows.length };
    }

    function renderPayments(doc, ownerName) {
      var words = copy();
      var rows = ownNamedRows(doc, ownerName, '员工');
      var html = '<section style="background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;margin:8px 0;">';
      html += '<h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.payments) + '</h2>';
      if (!rows.length) {
        html += '<p>' + escapeHtml(words.emptyPayments) + '</p></section>';
        return { html: html, count: 0 };
      }
      rows.forEach(function (row) {
        html += card([
          cellByHeader(row, '付款单'),
          cellByHeader(row, '类型'),
          cellByHeader(row, '实付') ? ('实付: ' + cellByHeader(row, '实付')) : '',
          cellByHeader(row, '状态'),
          cellByHeader(row, '创建时间')
        ].filter(Boolean));
      });
      html += '</section>';
      return { html: html, count: rows.length };
    }

    function renderPayFinance(doc) {
      var words = copy();
      var finance = doc.querySelector('.user-fact-grid');
      if (!finance) return '';
      var html = '<section style="background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;margin:8px 0;">';
      html += '<h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.finance) + '</h2>';
      Array.prototype.slice.call(finance.querySelectorAll('p')).forEach(function (row) {
        html += '<div>' + escapeHtml(textOf(row)) + '</div>';
      });
      html += '</section>';
      return html;
    }

    function renderPay(doc, ownerName) {
      return renderPaySummary(doc, ownerName, copy().currentPay);
    }

    function loadOwnPay(id, ownerName) {
      var words = copy();
      var currentUrl = '/reports/payroll?worker_id=' + encodeURIComponent(id);
      return fetchPage(currentUrl).then(function (current) {
        if (!current.response.ok) throw new Error('HTTP ' + current.response.status);
        if (!landedOnOwnPage('pay', id, current.response.url, current.html) || overviewPage(current.doc, current.response.url)) {
          throw new Error('HTTP ' + current.response.status + ' ' + responsePath(current.response.url));
        }
        var period = payrollPeriod(current.doc);
        var historyStart = addDays(period.end || period.start, -370) || period.start;
        var historyEnd = period.end || period.start;
        var historyUrl = '/reports/payroll?worker_id=' + encodeURIComponent(id)
          + (historyStart ? '&period_start=' + encodeURIComponent(historyStart) : '')
          + (historyEnd ? '&period_end=' + encodeURIComponent(historyEnd) : '');
        var detailUrl = '/reports/payroll-details?worker_id=' + encodeURIComponent(id)
          + (historyStart ? '&date_from=' + encodeURIComponent(historyStart) : '')
          + (historyEnd ? '&date_to=' + encodeURIComponent(historyEnd) : '');
        var paymentUrl = '/employee-payments?employee_id=' + encodeURIComponent(id);
        var profileUrl = '/users/' + encodeURIComponent(id) + '/edit';
        return Promise.all([
          fetchPage(historyUrl).catch(function () { return null; }),
          fetchPage(detailUrl).catch(function () { return null; }),
          fetchPage(paymentUrl).catch(function () { return null; }),
          fetchPage(profileUrl).catch(function () { return null; })
        ]).then(function (pages) {
          var history = pages[0];
          var details = pages[1];
          var payments = pages[2];
          var profile = pages[3];
          var currentBlock = renderPaySummary(current.doc, ownerName, words.currentPay);
          var historyBlock = history && history.response.ok && !overviewPage(history.doc, history.response.url)
            ? renderPaySummary(history.doc, ownerName, words.historyPay)
            : { html: '', count: 0 };
          var detailBlock = details && details.response.ok && !overviewPage(details.doc, details.response.url)
            ? renderPayDetails(details.doc, ownerName)
            : { html: '', count: 0 };
          var paymentBlock = payments && payments.response.ok && !overviewPage(payments.doc, payments.response.url)
            ? renderPayments(payments.doc, ownerName)
            : { html: '<section style="background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;margin:8px 0;"><h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.payments) + '</h2><p>' + escapeHtml(words.emptyPayments) + '</p></section>', count: 0 };
          var finance = profile && profile.response.ok ? renderPayFinance(profile.doc) : '';
          var html = currentBlock.html + historyBlock.html + detailBlock.html + paymentBlock.html + finance;
          if (!currentBlock.count && !historyBlock.count && !detailBlock.count && !paymentBlock.count) {
            html = '<p>' + escapeHtml(words.emptyPay) + '</p>' + paymentBlock.html + finance;
          }
          return html;
        });
      });
    }

    function ownContent(doc) {
      var root = doc.querySelector('.erp-app') || doc.querySelector('main') || doc.body;
      if (!root) return '';
      var clone = root.cloneNode(true);
      Array.prototype.slice.call(clone.querySelectorAll('script, #topnav, .mobile-menu-toggle, .erp-toolbar, .user-fact-grid, .user-fact-actions, a[href*="/workspace"]')).forEach(function (node) {
        if (node && node.parentNode) node.parentNode.removeChild(node);
      });
      return '<div class="pp-own-oa">' + clone.innerHTML + '</div>';
    }

    function fieldValue(doc, name) {
      var nodes = Array.prototype.slice.call(doc.querySelectorAll('#userDetailsForm [name="' + name + '"], [name="' + name + '"]'));
      for (var i = 0; i < nodes.length; i += 1) {
        var value = controlValue(nodes[i]);
        if (value) return value;
      }
      return '';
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
      var clone = label.cloneNode(true);
      Array.prototype.slice.call(clone.querySelectorAll('input, select, textarea, a, button')).forEach(function (node) {
        if (node && node.parentNode) node.parentNode.removeChild(node);
      });
      return textOf(clone).replace(/\*$/, '').trim();
    }

    function profileCertificates(doc) {
      var rows = Array.prototype.slice.call(doc.querySelectorAll('#userDetailsForm [data-attachment-row], [data-user-attachments] [data-attachment-row], [data-attachment-row]'));
      if (!rows.length) {
        rows = Array.prototype.slice.call(doc.querySelectorAll('a[href*="user-attachments"]')).map(function (link) {
          return link.closest('[data-attachment-row], .attachment-row, li, div') || link;
        });
      }
      var seen = {};
      return rows.map(function (row) {
        var link = row.matches && row.matches('a[href*="attachment"]') ? row : (row.querySelector && row.querySelector('a[href*="user-attachments"], a[href*="attachment"]'));
        var del = row.querySelector && row.querySelector('[data-delete-user-attachment]');
        var preview = link ? link.getAttribute('href') : '';
        var name = (link && (link.getAttribute('data-preview-name') || textOf(link))) || textOf(row);
        name = String(name || '').replace(/^证书附件[:：]\s*/, '').replace(/删除$/, '').trim();
        var attachmentId = String(preview || '').match(/user-attachments\/(\d+)/);
        var remove = del ? del.getAttribute('data-delete-user-attachment') : '';
        if (!remove && attachmentId) remove = '/user-attachments/' + attachmentId[1] + '/delete';
        if (!preview && attachmentId) preview = '/user-attachments/' + attachmentId[1] + '/preview';
        var extra = textOf(row);
        var category = row.getAttribute && (row.getAttribute('data-category') || row.getAttribute('data-label') || '');
        var expiry = row.getAttribute && (row.getAttribute('data-expiry') || row.getAttribute('data-expires') || '');
        if (!category) {
          var categoryNode = row.querySelector && row.querySelector('[data-category], .cert-category, .attachment-category');
          if (categoryNode) category = textOf(categoryNode);
        }
        if (!expiry) {
          var expiryNode = row.querySelector && row.querySelector('[data-expiry], .cert-expiry, time');
          if (expiryNode) expiry = expiryNode.getAttribute('datetime') || textOf(expiryNode);
        }
        if (!expiry) {
          var expiryMatch = extra.match(/(?:到期日?|expiry|expires|vencimiento)[:：\s]*([0-9]{4}[-/.][0-9]{1,2}[-/.][0-9]{1,2})/i);
          if (expiryMatch) expiry = expiryMatch[1];
        }
        return {
          name: name,
          preview: preview,
          remove: remove,
          category: category,
          expiry: expiry
        };
      }).filter(function (item) {
        if (!item.name || seen[item.preview || item.name]) return false;
        seen[item.preview || item.name] = true;
        return true;
      });
    }

    function renderControl(el, inputStyle) {
      var name = el.getAttribute('name') || '';
      var readonly = el.hasAttribute('readonly') || el.hasAttribute('disabled');
      var attrs = (name ? ' name="' + escapeHtml(name) + '"' : '') + (readonly ? ' readonly' : '');
      if (el.tagName === 'TEXTAREA') {
        return '<textarea' + attrs + ' rows="3" style="' + inputStyle + '">' + escapeHtml(controlValue(el) || el.textContent || '') + '</textarea>';
      }
      if (el.tagName === 'SELECT') {
        var html = '<select' + attrs + ' style="' + inputStyle + '">';
        Array.prototype.slice.call(el.options || []).forEach(function (opt) {
          html += '<option value="' + escapeHtml(opt.value) + '"' + (opt.selected ? ' selected' : '') + '>' + escapeHtml(textOf(opt)) + '</option>';
        });
        html += '</select>';
        return html;
      }
      if (el.type === 'file') {
        return '<input type="file"' + (name ? ' name="' + escapeHtml(name) + '"' : ' name="attachments"') + (el.multiple ? ' multiple' : ' multiple') + ' style="' + inputStyle + '">';
      }
      if (el.type === 'checkbox') {
        return '<input type="checkbox"' + attrs + ' value="' + escapeHtml(el.value || '') + '"' + (el.checked ? ' checked' : '') + '>';
      }
      var type = el.type === 'password' || el.type === 'email' || el.type === 'tel' ? el.type : 'text';
      var extra = type === 'password' ? ' minlength="8" autocomplete="new-password" placeholder="' + escapeHtml(el.getAttribute('placeholder') || '') + '"' : '';
      return '<input type="' + type + '"' + attrs + extra + ' value="' + escapeHtml(type === 'password' ? '' : controlValue(el)) + '" style="' + inputStyle + '">';
    }

    function renderInfo(doc) {
      var words = copy();
      var form = doc.querySelector('#userDetailsForm');
      if (!form) return [];
      var inputStyle = 'display:block;width:100%;min-height:44px;margin-top:6px;padding:8px 10px;border:1px solid #dce6e2;border-radius:12px;background:#fff;box-sizing:border-box;';
      var cardStyle = 'display:block;background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;';
      var html = '';
      var finance = doc.querySelector('.user-fact-grid');
      if (finance) {
        html += '<section style="' + cardStyle + 'margin-bottom:12px;"><h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.finance) + '</h2>';
        Array.prototype.slice.call(finance.querySelectorAll('p')).forEach(function (row) {
          html += '<div>' + escapeHtml(textOf(row)) + '</div>';
        });
        html += '</section>';
      }
      html += '<form id="pp-profile-form" method="post" enctype="multipart/form-data" novalidate action="/users/' + escapeHtml(String((doc.querySelector('[data-whatsapp-binding]') || {}).getAttribute && doc.querySelector('[data-whatsapp-binding]').getAttribute('data-user-id') || '')) + '/edit" style="display:grid;gap:12px;">';
      Array.prototype.slice.call(form.querySelectorAll('input[type="hidden"][name]')).forEach(function (hidden) {
        html += '<input type="hidden" name="' + escapeHtml(hidden.name) + '" value="' + escapeHtml(hidden.value || '') + '">';
      });
      var csrf = form.querySelector('[name="csrf_token"], [name="csrf"], input[name*="csrf"]');
      if (csrf && csrf.name) html += '<input type="hidden" name="' + escapeHtml(csrf.name) + '" value="' + escapeHtml(csrf.value || '') + '">';
      var renderedPassword = false;
      var renderedUpload = false;
      Array.prototype.slice.call(form.querySelectorAll('label')).forEach(function (label) {
        if (label.closest('[data-whatsapp-binding], .assignment-table, [data-user-attachments]')) return;
        var control = label.querySelector('input, select, textarea');
        var caption = labelCaption(label) || textOf(label);
        if (!control) {
          if (caption) html += '<label style="' + cardStyle + '">' + escapeHtml(caption) + '<input value="' + escapeHtml(textOf(label).replace(caption, '').replace('查看税务身份历史', '').trim()) + '" readonly style="' + inputStyle + '"></label>';
          return;
        }
        if (control.type === 'file' || control.name === 'attachments') {
          renderedUpload = true;
          return;
        }
        if (control.name === 'password' || control.type === 'password') {
          renderedPassword = true;
          html += '<section style="' + cardStyle + '"><h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.password) + '</h2>';
          html += '<label style="display:block;">' + escapeHtml(caption || words.newPassword) + renderControl(control, inputStyle) + '</label>';
          html += '<label style="display:block;margin-top:8px;">' + escapeHtml(words.confirmPassword) + '<input type="password" id="pp-password-confirm" minlength="8" autocomplete="new-password" style="' + inputStyle + '"></label></section>';
          return;
        }
        html += '<label style="' + cardStyle + '">' + escapeHtml(caption) + renderControl(control, inputStyle) + '</label>';
      });
      ['name', 'english_name', 'email', 'phone', 'address', 'role', 'client_id', 'country_code', 'default_language', 'employee_grade_id'].forEach(function (fieldName) {
        if (html.indexOf('name="' + fieldName + '"') >= 0) return;
        var missing = form.querySelector('[name="' + fieldName + '"]');
        if (!missing) return;
        html += '<label style="' + cardStyle + '">' + escapeHtml(fieldName) + renderControl(missing, inputStyle) + '</label>';
      });
      html += '<section style="' + cardStyle + '" data-pp-whatsapp="1"><h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.whatsapp) + '</h2>';
      html += '<p data-pp-whatsapp-status>' + escapeHtml(words.loading) + '</p>';
      html += '<button type="button" data-pp-whatsapp-generate style="min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid #dce6e2;background:#fff;margin-right:8px;">' + escapeHtml(words.generateCode) + '</button>';
      html += '<button type="button" data-pp-whatsapp-unbind hidden style="min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid #dce6e2;background:#fff;">' + escapeHtml(words.unbind) + '</button>';
      html += '<p data-pp-whatsapp-code hidden style="font-size:20px;font-weight:700;"></p></section>';
      var assignmentBoxes = Array.prototype.slice.call(form.querySelectorAll('input[name="service_order_id"]'));
      if (assignmentBoxes.length) {
        html += '<section style="' + cardStyle + '"><h2 style="font-size:18px;margin:0 0 8px;">外部员工工单授权</h2>';
        assignmentBoxes.forEach(function (box) {
          var row = box.closest('tr');
          html += '<label style="display:flex;gap:8px;align-items:center;margin:6px 0;"><input type="checkbox" name="service_order_id" value="' + escapeHtml(box.value) + '"' + (box.checked ? ' checked' : '') + '> ' + escapeHtml(textOf(row) || box.value) + '</label>';
        });
        html += '</section>';
      }
      html += '<section style="' + cardStyle + '"><h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.certificates) + '</h2>';
      var certs = profileCertificates(doc);
      if (!certs.length) html += '<p>' + escapeHtml(words.emptyCerts) + '</p>';
      certs.forEach(function (cert) {
        html += '<div style="display:flex;gap:8px;align-items:center;margin:8px 0;flex-wrap:wrap;"><span style="flex:1;">' + escapeHtml(cert.name);
        if (cert.category) html += ' · ' + escapeHtml(words.category) + ' ' + escapeHtml(cert.category);
        if (cert.expiry) html += ' · ' + escapeHtml(words.expiry) + ' ' + escapeHtml(cert.expiry);
        html += '</span>';
        if (cert.preview) html += '<button type="button" data-pp-cert-view="' + escapeHtml(cert.preview) + '" style="min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid #dce6e2;background:#fff;">' + escapeHtml(words.view) + '</button>';
        if (cert.remove) html += '<button type="button" data-pp-cert-delete="' + escapeHtml(cert.remove) + '" style="min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid #dce6e2;background:#fff;">' + escapeHtml(words.remove) + '</button>';
        html += '</div>';
      });
      html += '<label style="display:block;margin-top:8px;">' + escapeHtml(words.upload) + '<input type="file" name="attachments" multiple style="' + inputStyle + '"></label></section>';
      if (!renderedPassword) {
        html += '<section style="' + cardStyle + '"><h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.password) + '</h2>';
        html += '<label style="display:block;">' + escapeHtml(words.newPassword) + '<input type="password" name="password" minlength="8" autocomplete="new-password" style="' + inputStyle + '"></label>';
        html += '<label style="display:block;margin-top:8px;">' + escapeHtml(words.confirmPassword) + '<input type="password" id="pp-password-confirm" minlength="8" autocomplete="new-password" style="' + inputStyle + '"></label></section>';
      }
      html += '<p id="pp-profile-status" style="color:#60736e;"></p>';
      html += '<button type="submit" style="min-height:48px;border:0;border-radius:12px;background:#0f766e;color:#fff;">' + escapeHtml(words.save) + '</button></form>';
      html += '<div id="pp-cert-preview" hidden style="margin-top:12px;"><button type="button" id="pp-cert-preview-close" style="min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid #dce6e2;background:#fff;">' + escapeHtml(words.back) + '</button><div id="pp-cert-preview-frame" style="width:100%;min-height:360px;border:1px solid #dce6e2;border-radius:12px;background:#fff;margin-top:8px;overflow:auto;"></div></div>';
      return [html];
    }

    function bindWhatsApp(userId) {
      var words = copy();
      var status = document.querySelector('[data-pp-whatsapp-status]');
      var generate = document.querySelector('[data-pp-whatsapp-generate]');
      var unbind = document.querySelector('[data-pp-whatsapp-unbind]');
      var codeBox = document.querySelector('[data-pp-whatsapp-code]');
      if (!status || !userId) return;
      function refresh() {
        fetch('/api/v1/users/' + encodeURIComponent(userId) + '/whatsapp', { credentials: 'same-origin', cache: 'no-store' })
          .then(function (response) { return response.ok ? response.json() : Promise.reject(new Error('HTTP ' + response.status)); })
          .then(function (data) {
            if (data && data.bound) {
              status.textContent = 'Bound ' + (data.phone_number || '');
              if (unbind) unbind.hidden = false;
            } else {
              status.textContent = 'Not bound';
              if (unbind) unbind.hidden = true;
            }
          })
          .catch(function () { status.textContent = 'Unable to load'; });
      }
      if (generate) generate.addEventListener('click', function () {
        fetch('/api/v1/users/' + encodeURIComponent(userId) + '/whatsapp/binding-code', { method: 'POST', credentials: 'same-origin' })
          .then(function (response) { return response.ok ? response.json() : Promise.reject(new Error('HTTP ' + response.status)); })
          .then(function (data) {
            if (codeBox) {
              codeBox.hidden = false;
              codeBox.textContent = data.code || '';
            }
          })
          .catch(function () { status.textContent = words.saveFailed; });
      });
      if (unbind) unbind.addEventListener('click', function () {
        fetch('/api/v1/users/' + encodeURIComponent(userId) + '/whatsapp/unbind', { method: 'POST', credentials: 'same-origin' })
          .then(function (response) {
            if (!response.ok) throw new Error('unbind-failed');
            if (codeBox) codeBox.hidden = true;
            refresh();
          })
          .catch(function () { status.textContent = words.saveFailed; });
      });
      refresh();
    }

    function bindProfile(userId, sourceDoc) {
      var words = copy();
      var form = document.getElementById('pp-profile-form');
      var status = document.getElementById('pp-profile-status');
      if (!form) return;
      form.setAttribute('action', '/users/' + encodeURIComponent(userId) + '/edit');
      form.setAttribute('novalidate', 'novalidate');
      function saveProfile(event) {
        if (event) event.preventDefault();
        var passwordInput = form.querySelector('[name="password"]');
        var confirmInput = document.getElementById('pp-password-confirm');
        var password = passwordInput ? passwordInput.value || '' : '';
        var confirm = confirmInput ? confirmInput.value || '' : '';
        if (password || confirm) {
          if (password.length < 8) {
            status.textContent = words.passwordShort;
            return;
          }
          if (password !== confirm) {
            status.textContent = words.passwordMismatch;
            return;
          }
        }
        var data = new FormData(form);
        if (!password) data.delete('password');
        status.textContent = words.loading;
        fetch('/users/' + encodeURIComponent(userId) + '/edit', {
          method: 'POST',
          body: data,
          credentials: 'same-origin',
          redirect: 'follow'
        })
          .then(function (response) {
            return response.text().then(function (html) {
              var doc = new DOMParser().parseFromString(html, 'text/html');
              var err = doc.querySelector('.flash.error .flash-message, .flash.warning .flash-message, .flash-message');
              if (!response.ok) throw new Error('HTTP ' + response.status);
              if (err && textOf(err)) throw new Error(textOf(err));
              openSelfService('info');
              window.setTimeout(function () {
                var note = document.getElementById('pp-profile-status');
                if (note) note.textContent = words.saved;
              }, 600);
            });
          })
          .catch(function (error) {
            status.textContent = (error && error.message) || words.saveFailed;
          });
      }
      form.addEventListener('submit', saveProfile);
      var saveButton = form.querySelector('button[type="submit"]');
      if (saveButton) saveButton.addEventListener('click', saveProfile);
      form.querySelectorAll('[data-pp-cert-delete]').forEach(function (button) {
        button.addEventListener('click', function () {
          fetch(button.getAttribute('data-pp-cert-delete'), {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' }
          }).then(function (response) {
            if (!response.ok) throw new Error('delete-failed');
            openSelfService('info');
          }).catch(function () {
            status.textContent = words.saveFailed;
          });
        });
      });
      form.querySelectorAll('[data-pp-cert-view]').forEach(function (button) {
        button.addEventListener('click', function () {
          var preview = document.getElementById('pp-cert-preview');
          var frame = document.getElementById('pp-cert-preview-frame');
          var url = button.getAttribute('data-pp-cert-view');
          if (!preview || !frame || !url) return;
          preview.removeAttribute('hidden');
          frame.innerHTML = '';
          fetch(url, { credentials: 'same-origin', cache: 'no-store' })
            .then(function (response) {
              if (!response.ok) throw new Error('HTTP ' + response.status);
              return response.blob();
            })
            .then(function (blob) {
              if (frame.dataset.ppObjectUrl) URL.revokeObjectURL(frame.dataset.ppObjectUrl);
              var objectUrl = URL.createObjectURL(blob);
              frame.dataset.ppObjectUrl = objectUrl;
              if ((blob.type || '').indexOf('image/') === 0) {
                frame.innerHTML = '<img alt="" src="' + objectUrl + '" style="width:100%;height:auto;display:block;">';
              } else {
                frame.innerHTML = '<embed src="' + objectUrl + '" type="' + (blob.type || 'application/pdf') + '" style="width:100%;min-height:360px;">';
              }
            })
            .catch(function (error) {
              frame.textContent = (error && error.message) || words.failed;
            });
        });
      });
      var closePreview = document.getElementById('pp-cert-preview-close');
      if (closePreview) closePreview.addEventListener('click', function () {
        var preview = document.getElementById('pp-cert-preview');
        var frame = document.getElementById('pp-cert-preview-frame');
        if (frame) {
          if (frame.dataset.ppObjectUrl) URL.revokeObjectURL(frame.dataset.ppObjectUrl);
          frame.innerHTML = '';
        }
        if (preview) preview.setAttribute('hidden', '');
      });
      bindWhatsApp(userId);
    }

    function openSelfService(kind) {
      var words = copy();
      var title = words[kind] || words.info;
      showPanel(title, words.loading, '');
      var sessionUrl = '/api/field/session';
      fetch(sessionUrl, { cache: 'no-store', credentials: 'same-origin' })
        .then(function (response) {
          if (!response.ok) throw new Error('HTTP ' + response.status);
          return response.json();
        })
        .then(function (session) {
          var id = session && session.user && session.user.id;
          var ownerName = session && session.user && session.user.name;
          if (!id) throw new Error('session missing user.id');
          if (kind === 'pay') {
            return loadOwnPay(id, ownerName).then(function (html) {
              showPanel(title, words.ownOnly, html);
              return null;
            });
          }
          var route = kind === 'expenses'
            ? '/reports/expenses?person_id=' + encodeURIComponent(id)
            : '/users/' + encodeURIComponent(id) + '/edit';
          return fetch(route, { cache: 'no-store', credentials: 'same-origin' }).then(function (response) {
            return response.text().then(function (html) {
              return { response: response, html: html, route: route, id: id, ownerName: ownerName };
            });
          });
        })
        .then(function (result) {
          if (!result) return;
          if (!result.response.ok) {
            showError(title, 'HTTP ' + result.response.status, kind);
            return;
          }
          var doc = new DOMParser().parseFromString(result.html, 'text/html');
          if (!landedOnOwnPage(kind, result.id, result.response.url, result.html) || overviewPage(doc, result.response.url)) {
            showError(title, 'HTTP ' + result.response.status + ' ' + responsePath(result.response.url), kind);
            return;
          }
          var cards = kind === 'expenses' ? renderExpenses(doc, result.ownerName) : renderInfo(doc);
          var empty = kind === 'expenses' ? words.emptyExpenses : words.emptyInfo;
          var emptyMarker = kind === 'expenses' ? '没有符合条件' : '';
          var html = '';
          if (cards && cards.length) html = cards.join('');
          else if (kind !== 'info' && emptyMarker && result.html.indexOf(emptyMarker) >= 0) html = '<p>' + empty + '</p>';
          else html = ownContent(doc) || ('<p>' + empty + '</p>');
          showPanel(title, words.ownOnly, html);
          if (kind === 'info') bindProfile(result.id, doc);
        })
        .catch(function (error) {
          showError(title, error && error.message ? error.message : words.failed, kind);
        });
    }

    function showError(title, reason, kind) {
      var words = copy();
      showPanel(title, reason, '<button type="button" id="pp-self-retry" style="min-height:44px;padding:8px 14px;border-radius:12px;border:1px solid #dce6e2;background:#fff;">重试</button>');
      var retry = document.getElementById('pp-self-retry');
      if (retry) retry.addEventListener('click', function () { openSelfService(kind); });
    }

    function openWorkspace(route) {
      if (!route) return;
      if (route.indexOf('expenses') >= 0) openSelfService('expenses');
      else if (route.indexOf('payroll') >= 0) openSelfService('pay');
      else openSelfService('info');
    }

    function refreshLabels() {
      document.querySelectorAll('[data-pp-profile-entry]').forEach(function (button) {
        var span = button.querySelector('span');
        var next = labelFor(button.getAttribute('data-pp-profile-entry'));
        if (span && next && span.textContent !== next) span.textContent = next;
      });
    }

    function ensureRows() {
      var list = findMenu();
      if (!list) return;
      if (list.querySelector('[data-self-service], [data-profile-page="profileExpenses"]')) {
        refreshLabels();
        return;
      }
      var injectedPay = list.querySelector('[data-pp-profile-entry="pay"]');
      if (injectedPay) {
        refreshLabels();
        return;
      }
      var settings = list.querySelector('[data-profile-page="profileSettings"]');
      var anchor = settings ? settings.closest('li') : null;
      var entries = ['expenses', 'pay', 'info'];
      entries.forEach(function (key) {
        var item = document.createElement('li');
        var button = document.createElement('button');
        button.type = 'button';
        button.setAttribute('data-pp-profile-entry', key);
        button.setAttribute('data-self-service', key);
        button.innerHTML = '<svg aria-hidden="true"><use href="' + iconHref(key) + '"/></svg><span></span><span aria-hidden="true">›</span>';
        button.querySelector('span').textContent = labelFor(key);
        button.addEventListener('click', function () {
          openSelfService(key);
        });
        item.appendChild(button);
        if (anchor) list.insertBefore(item, anchor);
        else list.appendChild(item);
      });
    }

    function requestSession() {
      if (sessionRequested) return;
      sessionRequested = true;
      fetch('/api/field/session', { cache: 'no-store', credentials: 'same-origin' })
        .then(function (response) { return response.ok ? response.json() : null; })
        .then(function (session) {
          if (session && session.user && session.user.id) userId = session.user.id;
          applyAll();
        })
        .catch(function () {});
    }

    function bindLanguageSelect() {
      var select = document.querySelector('form[action="/language"] select[name="language"]')
        || document.querySelector('select[name="language"]');
      if (!select || select.dataset.ppLanguageBound) return;
      select.dataset.ppLanguageBound = '1';
      select.addEventListener('change', function () {
        window.PPFieldLanguage = select.value;
        if (window.ppApplyFieldLanguage) window.ppApplyFieldLanguage(select.value);
        postLanguage();
        refreshLabels();
      }, true);
      if (!select.querySelector('option[value="es"]')) {
        var option = document.createElement('option');
        option.value = 'es';
        option.textContent = 'Español';
        select.appendChild(option);
      }
    }

    function applyAll() {
      if (applying) return;
      applying = true;
      try {
        bindLanguageSelect();
        applyLogo();
        postLanguage();
        requestSession();
        ensureRows();
      } finally {
        applying = false;
      }
    }

    window.__ppOpenSelfService = openSelfService;
    window.__ppApplyNativeEnhancements = applyAll;
    window.__ppNativeEnhanceObserver = new MutationObserver(function () {
      if (!applying) applyAll();
    });
    window.__ppNativeEnhanceObserver.observe(document.documentElement, { childList: true, subtree: true });

    var ticks = 0;
    var timer = window.setInterval(function () {
      ticks += 1;
      applyAll();
      if (ticks >= 40) window.clearInterval(timer);
    }, 250);

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', applyAll);
    window.addEventListener('load', applyAll);
    applyAll();
  } catch (err) {
    console.error('[PPFieldAI]', err);
  }
})();
