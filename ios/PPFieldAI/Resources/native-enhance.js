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
      var current = header.querySelector('img[data-pp-official-logo="1"]');
      if (current && current.getAttribute('src') === uri) return;
      var img = document.createElement('img');
      img.src = uri;
      img.alt = '';
      img.width = 36;
      img.height = 36;
      img.style.width = '36px';
      img.style.height = '36px';
      img.style.borderRadius = '22%';
      img.setAttribute('data-pp-official-logo', '1');
      var existing = header.querySelector('img, svg');
      if (existing) existing.replaceWith(img);
      else header.insertBefore(img, header.firstChild);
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
        'zh-CN': { back: '返回', expenses: '我的报销', pay: '我的工资', info: '我的信息', emptyExpenses: '暂无报销记录', emptyPay: '暂无工资记录', emptyInfo: '暂无个人信息', closed: '暂未开放', ownOnly: '仅限本人查看', loading: '正在加载', failed: '无法打开本人页面', name: '姓名', email: '邮箱', phone: '电话', address: '地址', certificates: '个人证书管理', password: '密码修改', newPassword: '新密码', confirmPassword: '确认新密码', save: '保存', upload: '上传证书', remove: '删除', view: '查看', emptyCerts: '暂无证书', saved: '已保存', saveFailed: '保存失败', passwordShort: '密码至少 8 位', passwordMismatch: '两次密码不一致', missing: '未填写' },
        en: { back: 'Back', expenses: 'My Expenses', pay: 'My Pay', info: 'My Profile', emptyExpenses: 'No expenses yet', emptyPay: 'No pay records yet', emptyInfo: 'No profile details yet', closed: 'Not available yet', ownOnly: 'Only your own records', loading: 'Loading', failed: 'Could not open your page', name: 'Name', email: 'Email', phone: 'Phone', address: 'Address', certificates: 'Personal certificates', password: 'Change password', newPassword: 'New password', confirmPassword: 'Confirm password', save: 'Save', upload: 'Upload certificate', remove: 'Delete', view: 'View', emptyCerts: 'No certificates yet', saved: 'Saved', saveFailed: 'Could not save', passwordShort: 'Password must be at least 8 characters', passwordMismatch: 'Passwords do not match', missing: 'Not filled in' },
        es: { back: 'Volver', expenses: 'Mis gastos', pay: 'Mi nómina', info: 'Mi perfil', emptyExpenses: 'Aún no hay gastos', emptyPay: 'Aún no hay nómina', emptyInfo: 'Aún no hay datos personales', closed: 'Aún no disponible', ownOnly: 'Solo sus propios registros', loading: 'Cargando', failed: 'No se pudo abrir su página', name: 'Nombre', email: 'Correo', phone: 'Teléfono', address: 'Dirección', certificates: 'Certificados personales', password: 'Cambiar contraseña', newPassword: 'Nueva contraseña', confirmPassword: 'Confirmar contraseña', save: 'Guardar', upload: 'Subir certificado', remove: 'Eliminar', view: 'Ver', emptyCerts: 'Aún no hay certificados', saved: 'Guardado', saveFailed: 'No se pudo guardar', passwordShort: 'La contraseña debe tener al menos 8 caracteres', passwordMismatch: 'Las contraseñas no coinciden', missing: 'Sin completar' }
      };
      return table[lang] || table['zh-CN'];
    }

    function blockedPage(text, url) {
      var haystack = String(text || '') + ' ' + String(url || '');
      return haystack.indexOf('开票概览') >= 0
        || haystack.indexOf('未付工资金额') >= 0
        || haystack.indexOf('开票金额') >= 0
        || haystack.indexOf('/workspace') >= 0
        || haystack.indexOf('≡ 菜单') >= 0;
    }

    function expectedPath(kind, id) {
      if (kind === 'expenses') return '/reports/expenses';
      if (kind === 'pay') return '/reports/payroll';
      return '/users/' + encodeURIComponent(id) + '/edit';
    }

    function landedOnOwnPage(kind, id, url) {
      try {
        var parsed = new URL(url, window.location.origin);
        return parsed.pathname === expectedPath(kind, id);
      } catch (error) {
        return false;
      }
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
      window.scrollTo(0, 0);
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
      var foreign = false;
      tableRows(doc).forEach(function (row) {
        var cells = cellTexts(row);
        if (!cells.length) return;
        var beneficiary = cells[9] || '';
        if (ownerName && beneficiary && beneficiary !== ownerName) foreign = true;
        cards.push(card([
          cells[0] || '',
          cells[8] || '',
          cells[5] || '',
          cells[11] || '',
          cells[12] || '',
          cells[13] || ''
        ].filter(Boolean)));
      });
      return foreign ? null : cards;
    }

    function renderPay(doc, ownerName) {
      var rows = tableRows(doc);
      if (rows.length > 1) return null;
      var cards = [];
      rows.forEach(function (row) {
        var cells = cellTexts(row);
        if (!cells.length) return;
        if (ownerName && cells[0] && cells[0] !== ownerName) return;
        var total = cells[18] || cells[cells.length - 1] || '';
        cards.push(card([
          cells[0] || '',
          cells[1] && cells[1] !== '合计工资' ? cells[1] : '',
          total ? ('合计工资: ' + total) : ''
        ].filter(Boolean)));
      });
      if (ownerName && rows.length === 1 && cellTexts(rows[0])[0] && cellTexts(rows[0])[0] !== ownerName) return null;
      return cards;
    }

    function fieldValue(doc, name) {
      var nodes = Array.prototype.slice.call(doc.querySelectorAll('[name="' + name + '"]'));
      for (var i = 0; i < nodes.length; i += 1) {
        var el = nodes[i];
        var value = '';
        if (el.tagName === 'TEXTAREA') value = el.value || el.textContent || el.getAttribute('value') || '';
        else value = el.value || el.getAttribute('value') || '';
        value = String(value).trim();
        if (value) return value;
      }
      return '';
    }

    function profileCertificates(doc) {
      var rows = Array.prototype.slice.call(doc.querySelectorAll('[data-attachment-row]'));
      if (!rows.length) {
        rows = Array.prototype.slice.call(doc.querySelectorAll('a[href*="attachment"]')).map(function (link) {
          return link.closest('[data-attachment-row], .attachment-row, li, div') || link;
        });
      }
      var deletes = Array.prototype.slice.call(doc.querySelectorAll('[data-delete-user-attachment]'));
      return rows.map(function (row, index) {
        var link = row.matches && row.matches('a[href*="attachment"]') ? row : (row.querySelector && row.querySelector('a[href*="attachment"]'));
        var del = (row.querySelector && row.querySelector('[data-delete-user-attachment]')) || deletes[index];
        var name = textOf(link) || textOf(row);
        var preview = link ? link.getAttribute('href') : '';
        var remove = del ? del.getAttribute('data-delete-user-attachment') : '';
        var attachmentId = String(preview || '').match(/user-attachments\/(\d+)/);
        if (!remove && attachmentId) remove = '/user-attachments/' + attachmentId[1] + '/delete';
        name = name.replace(/^证书附件[:：]\s*/, '');
        return {
          name: name,
          preview: preview,
          remove: remove
        };
      }).filter(function (item) { return item.name; });
    }

    function renderInfo(doc) {
      var words = copy();
      var inputStyle = 'display:block;width:100%;min-height:44px;margin-top:6px;padding:8px 10px;border:1px solid #dce6e2;border-radius:12px;background:#fff;box-sizing:border-box;';
      var html = '<form id="pp-profile-form" style="display:grid;gap:12px;">';
      html += '<label style="display:block;background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;">' + escapeHtml(words.name) + '<input name="name" value="' + escapeHtml(fieldValue(doc, 'name')) + '" style="' + inputStyle + '"></label>';
      html += '<label style="display:block;background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;">' + escapeHtml(words.address) + '<textarea name="address" rows="3" style="' + inputStyle + '">' + escapeHtml(fieldValue(doc, 'address')) + '</textarea></label>';
      html += '<label style="display:block;background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;">' + escapeHtml(words.phone) + '<input name="phone" value="' + escapeHtml(fieldValue(doc, 'phone')) + '" style="' + inputStyle + '"></label>';
      html += '<label style="display:block;background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;">' + escapeHtml(words.email) + '<input name="email" value="' + escapeHtml(fieldValue(doc, 'email')) + '" style="' + inputStyle + '"></label>';
      html += '<section style="background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;"><h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.certificates) + '</h2>';
      var certs = profileCertificates(doc);
      if (!certs.length) html += '<p>' + escapeHtml(words.emptyCerts) + '</p>';
      certs.forEach(function (cert) {
        html += '<div style="display:flex;gap:8px;align-items:center;margin:8px 0;"><span style="flex:1;">' + escapeHtml(cert.name) + '</span>';
        if (cert.preview) html += '<button type="button" data-pp-cert-view="' + escapeHtml(cert.preview) + '" style="min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid #dce6e2;background:#fff;">' + escapeHtml(words.view) + '</button>';
        if (cert.remove) html += '<button type="button" data-pp-cert-delete="' + escapeHtml(cert.remove) + '" style="min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid #dce6e2;background:#fff;">' + escapeHtml(words.remove) + '</button>';
        html += '</div>';
      });
      html += '<label style="display:block;margin-top:8px;">' + escapeHtml(words.upload) + '<input type="file" name="attachments" multiple style="' + inputStyle + '"></label></section>';
      html += '<section style="background:#fff;border:1px solid #dce6e2;border-radius:12px;padding:12px;"><h2 style="font-size:18px;margin:0 0 8px;">' + escapeHtml(words.password) + '</h2>';
      html += '<label style="display:block;">' + escapeHtml(words.newPassword) + '<input type="password" name="password" minlength="8" autocomplete="new-password" style="' + inputStyle + '"></label>';
      html += '<label style="display:block;margin-top:8px;">' + escapeHtml(words.confirmPassword) + '<input type="password" name="password_confirm" minlength="8" autocomplete="new-password" style="' + inputStyle + '"></label></section>';
      html += '<p id="pp-profile-status" style="color:#60736e;"></p>';
      html += '<button type="submit" style="min-height:48px;border:0;border-radius:12px;background:#0f766e;color:#fff;">' + escapeHtml(words.save) + '</button></form>';
      html += '<div id="pp-cert-preview" hidden style="margin-top:12px;"><button type="button" id="pp-cert-preview-close" style="min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid #dce6e2;background:#fff;">' + escapeHtml(words.back) + '</button><iframe id="pp-cert-preview-frame" title="" style="width:100%;min-height:360px;border:1px solid #dce6e2;border-radius:12px;background:#fff;margin-top:8px;"></iframe></div>';
      return [html];
    }

    function preservedProfileFields(doc) {
      var names = ['english_name', 'default_language', 'country_code', 'role', 'client_id', 'employee_grade_id'];
      var values = {};
      names.forEach(function (name) {
        var value = fieldValue(doc, name);
        if (value) values[name] = value;
      });
      return values;
    }

    function bindProfile(userId, sourceDoc) {
      var words = copy();
      var form = document.getElementById('pp-profile-form');
      var status = document.getElementById('pp-profile-status');
      if (!form) return;
      ['name', 'address', 'phone', 'email'].forEach(function (field) {
        if (!form[field]) return;
        form[field].value = fieldValue(sourceDoc, field);
        if (!form[field].value) form[field].placeholder = words.missing;
      });
      form.addEventListener('submit', function (event) {
        event.preventDefault();
        var password = form.password.value || '';
        var confirm = form.password_confirm.value || '';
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
        var data = new FormData();
        var preserved = preservedProfileFields(sourceDoc);
        Object.keys(preserved).forEach(function (key) { data.append(key, preserved[key]); });
        data.append('name', form.name.value || '');
        data.append('email', form.email.value || '');
        data.append('phone', form.phone.value || '');
        data.append('address', form.address.value || '');
        if (password) data.append('password', password);
        Array.prototype.slice.call(form.attachments.files || []).forEach(function (file) {
          data.append('attachments', file);
        });
        status.textContent = words.loading;
        fetch('/users/' + encodeURIComponent(userId) + '/edit', { method: 'POST', body: data, credentials: 'same-origin' })
          .then(function (response) {
            if (!response.ok && response.status !== 302) throw new Error('save-failed');
            openSelfService('info');
            window.setTimeout(function () {
              var note = document.getElementById('pp-profile-status');
              if (note) note.textContent = words.saved;
            }, 600);
          })
          .catch(function () {
            status.textContent = words.saveFailed;
          });
      });
      form.querySelectorAll('[data-pp-cert-delete]').forEach(function (button) {
        button.addEventListener('click', function () {
          fetch(button.getAttribute('data-pp-cert-delete'), {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'X-Requested-With': 'XMLHttpRequest' }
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
          if (!preview || !frame) return;
          frame.src = button.getAttribute('data-pp-cert-view');
          preview.removeAttribute('hidden');
        });
      });
      var closePreview = document.getElementById('pp-cert-preview-close');
      if (closePreview) closePreview.addEventListener('click', function () {
        var preview = document.getElementById('pp-cert-preview');
        var frame = document.getElementById('pp-cert-preview-frame');
        if (frame) frame.src = 'about:blank';
        if (preview) preview.setAttribute('hidden', '');
      });
    }

    function openSelfService(kind) {
      var words = copy();
      var title = words[kind] || words.info;
      showPanel(title, words.loading, '');
      var sessionUrl = '/api/field/session';
      fetch(sessionUrl, { cache: 'no-store', credentials: 'same-origin' })
        .then(function (response) { return response.ok ? response.json() : null; })
        .then(function (session) {
          var id = session && session.user && session.user.id;
          var ownerName = session && session.user && session.user.name;
          if (!id) throw new Error('no-session');
          var route = kind === 'expenses'
            ? '/reports/expenses?person_id=' + encodeURIComponent(id)
            : kind === 'pay'
              ? '/reports/payroll?worker_id=' + encodeURIComponent(id)
              : '/users/' + encodeURIComponent(id) + '/edit';
          return fetch(route, { cache: 'no-store', credentials: 'same-origin' }).then(function (response) {
            return response.text().then(function (html) {
              return { response: response, html: html, route: route, id: id, ownerName: ownerName };
            });
          });
        })
        .then(function (result) {
          if (!result.response.ok || !landedOnOwnPage(kind, result.id, result.response.url) || blockedPage(result.html, result.response.url)) {
            showPanel(title, words.closed + ' · ' + words.ownOnly, '');
            return;
          }
          var doc = new DOMParser().parseFromString(result.html, 'text/html');
          if (blockedPage(textOf(doc.body), result.response.url)) {
            showPanel(title, words.closed + ' · ' + words.ownOnly, '');
            return;
          }
          var cards = kind === 'expenses' ? renderExpenses(doc, result.ownerName) : kind === 'pay' ? renderPay(doc, result.ownerName) : renderInfo(doc);
          if (!cards) {
            showPanel(title, words.closed + ' · ' + words.ownOnly, '');
            return;
          }
          var empty = kind === 'expenses' ? words.emptyExpenses : kind === 'pay' ? words.emptyPay : words.emptyInfo;
          showPanel(title, words.ownOnly, cards.length ? cards.join('') : '<p>' + empty + '</p>');
          if (kind === 'info') bindProfile(result.id, doc);
        })
        .catch(function () {
          showPanel(title, words.failed, '');
        });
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
