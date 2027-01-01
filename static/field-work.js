(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const SESSION_KEY = 'field-session';
  let profile = null, position = null, stream = null, syncing = false, taking = false;
  let currentOrder = null, watchId = null, warningResolve = null, lastWarning = 0, locationNote = '';
  let captureContext = null, previewURL = null, database = null, installPrompt = null;
  let identityReady = false;
  let farSamples = 0;
  let initialOrder = new URLSearchParams(location.search).get('order_id');
  let cameraSelection = null, bootstrapGeneration = 0;
  let cameraFacing = 'environment', switchingCamera = false;
  let faultPhotos = [], nameplateBlob = null, faultBlob = null, nameplatePreview = null, nameplateDrawnUrl = '';
  let nameplateRetryOptions = {};
  let recognizeAbort = null, recognizeTimer = null, recognizeKind = 'nameplate', recognizeCancelled = false, captureLockSnapshot = null;
  const captureControls = ['recognizeDevice','scanRepairFault','openCamera','shutterButton','cameraAlbumButton','deviceInfoAlbum','cameraBarAlbumButton','albumFileWithWatermark','albumFileWithoutWatermark','repairAfterPhoto','repairAlbumButton','takePhoto','readRepairFault'];
  let activeRepair = null, pendingRepairRows = [], repairStartId = null;
  let deviceSession = null, scanTimer = null, ocrTimer = null, ocrStartTimer = null, ocrBusy = false, detector = null;
  let manualUploadInProgress = false;
  let batch = null, timeAuthorized = false, useSystemTime = true, draftSelection = null;
  let ledgerPhotos = [], ledgerPhotoIndex = 0, ledgerTouchStart = null;
  let ledgerQuery = null, ledgerLoading = false, ledgerTruncated = false;
  let ledgerRequestNumber = 0, ledgerGalleryOpen = false, ledgerZipBusy = false;
  const ledgerSelection = new Set();
  let cachedQueuePhotos = [], draftPhotoIndex = 0, draftSwipable = false;
  let captureMode = 'camera', deviceStatusText = '', groupTimeResolve = null;
  let uploadWatermark = false, pendingUploadWatermark = false, wmItems = [], wmBusy = false;
  let deletingDrafts = false, deleteDraftSnapshot = null;
  let cameraStripSession = null;
  const queueViews = new Map();
  let queueRenderGeneration = 0, uploadingPhotoId = null, uploadIndex = 0, uploadTotal = 0, uploadPhase = '';
  function uploadProgressText() {
    if (uploadPhase === 'checking') return fieldText('正在检查上传条件…');
    return uploadTotal > 0 ? `${fieldText('正在上传')} ${uploadIndex}/${uploadTotal}` : fieldText('正在准备上传…');
  }
  let processingFiles = false, processingTotal = 0, processingDone = 0;
  const fieldText = value => window.fieldTranslate ? window.fieldTranslate(value) : value;
  const FAULT_TEXT_LIMIT = Number($('repairFault').dataset.maxChars) || 4000;
  const PHOTO_TAG_LABEL_LIMIT = 20, PHOTO_TAG_MAX = 5;
  function normalizePhotoTags(raw) {
    if (raw == null) return [];
    const parts = Array.isArray(raw) ? raw : String(raw || '').split(/[,，;；、\n]/);
    const tags = [], seen = new Set();
    for (const part of parts) {
      const label = String(part || '').trim().slice(0, PHOTO_TAG_LABEL_LIMIT);
      if (!label) continue;
      const key = label.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key); tags.push(label);
      if (tags.length >= PHOTO_TAG_MAX) break;
    }
    return tags;
  }
  function tagsToStorage(tags) {
    const cleaned = normalizePhotoTags(tags);
    return cleaned ? ',' + cleaned.join(',') + ',' : '';
  }
  function tagsFromStorage(stored) {
    if (!stored) return [];
    return String(stored).split(',').filter(Boolean);
  }
  let accountTags = [];
  function iso6346Ok(value) {
    const token = String(value || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (!/^[A-Z]{4}\d{7}$/.test(token)) return false;
    const values = {};
    let next = 10;
    for (const letter of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') {
      values[letter] = next;
      next += 1;
      if (next % 11 === 0) next += 1;
    }
    let total = 0;
    for (let index = 0; index < 10; index += 1) {
      const character = token[index];
      total += (values[character] ?? Number(character)) * (1 << index);
    }
    const remainder = total % 11;
    return token[10] === (remainder === 10 ? '0' : String(remainder));
  }
  let groupConfirmResolve = null;
  function limitFaultField() {
    const field = $('repairFault');
    // Rewriting value while an IME is composing cancels the Chinese character.
    if (field.dataset.composing === '1') return;
    if (field.value.length > FAULT_TEXT_LIMIT) field.value = field.value.slice(0, FAULT_TEXT_LIMIT);
    if (activeRepair && !$('fieldRepairDetails').hidden) $('fieldReportFault').value = field.value;
    field.style.height = 'auto';
    field.style.height = Math.min(Math.max(field.scrollHeight, 136), 360) + 'px';
  }
  async function requestAPI(url, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), options.timeoutMs || (options.method === 'POST' ? 60000 : 15000));
    if (options.signal) {
      if (options.signal.aborted) controller.abort();
      else options.signal.addEventListener('abort', () => controller.abort(), {once:true});
    }
    const request = {...options};
    delete request.signal;
    delete request.timeoutMs;
    try {
      if (request.body instanceof FormData) {
        // Materialize multipart bytes once, including their matching boundary.
        // This avoids relying on a restored iOS File during fetch serialization.
        const encoded = new Response(request.body);
        const headers = new Headers(request.headers);
        headers.set('Content-Type', encoded.headers.get('Content-Type'));
        request.headers = headers;
        request.body = await encoded.blob();
      }
      return await fetch(url, {...request, signal:controller.signal});
    }
    finally { clearTimeout(timer); }
  }
  let noticeTimer = null;
  async function loadAccountTags() {
    if (!identityReady || !profile) return;
    try {
      const r = await requestAPI('/api/field/photo-tags', {cache:'no-store'});
      if (r.ok) { const j = await r.json(); accountTags = j.tags || []; }
    } catch (_) { /* 离线时保留本地缓存标签 */ }
  }
  async function persistAccountTags(payload) {
    if (!profile) return false;
    try {
      const r = await requestAPI('/api/field/photo-tags', {method:'POST', headers:{'X-Field-Token':profile.csrf,'Content-Type':'application/json'}, body:JSON.stringify(payload)});
      if (r.ok) { const j = await r.json(); accountTags = j.tags || []; return true; }
    } catch (_) {}
    return false;
  }
  async function restoreAccountTag(id) {
    if (!profile) return;
    try {
      const r = await requestAPI(`/api/field/photo-tags/${id}/restore`, {method:'POST', headers:{'X-Field-Token':profile.csrf}});
      if (r.ok) { const j = await r.json(); accountTags = j.tags || []; }
    } catch (_) {}
  }
  async function closeAccountTag(id) {
    if (!profile) return;
    try {
      const r = await requestAPI(`/api/field/photo-tags/${id}`, {method:'DELETE', headers:{'X-Field-Token':profile.csrf}});
      if (r.ok) { const j = await r.json(); accountTags = j.tags || []; }
    } catch (_) {}
  }
  async function renameAccountTag(id, label) {
    if (!profile) return false;
    try {
      const r = await requestAPI(`/api/field/photo-tags/${id}`, {method:'PATCH', headers:{'X-Field-Token':profile.csrf,'Content-Type':'application/json'}, body:JSON.stringify({label})});
      if (r.ok) { const j = await r.json(); accountTags = j.tags || []; return true; }
    } catch (_) {}
    return false;
  }
  const noticeHome = document.createComment('notice location');
  $('notice').before(noticeHome);
  function moveNoticeToCamera() { $('cameraView').prepend($('notice')); }
  function restoreNotice() { noticeHome.after($('notice')); }
  function clearDistanceNotice() {
    const el = $('notice');
    if (!el.classList.contains('distance-banner')) return;
    el.textContent = '';
    el.classList.remove('distance-banner', 'error');
  }
  const notice = (text, error = false) => {
    const el = $('notice');
    el.textContent = fieldText(text);
    el.classList.toggle('error', error);
    const distance = /公里|定位精度|还没有坐标|距离所选工单/.test(String(text || ''));
    el.classList.toggle('distance-banner', distance);
    clearTimeout(noticeTimer);
    if (distance) noticeTimer = setTimeout(clearDistanceNotice, 4500);
  };
  $('notice').addEventListener('click', clearDistanceNotice);
  const textNode = (tag, text, className = '') => { const el = document.createElement(tag); el.textContent = fieldText(text); el.className = className; return el; };
  // 人工输入内容（标签、备注等）原文直出，不经过多语言翻译。
  const rawNode = (tag, text, className = '') => { const el = document.createElement(tag); el.textContent = text; el.className = className; return el; };
  const setFieldText = (id, text) => {
    if (id === 'deviceStatus') {
      deviceStatusText = text;
      if (captureMode === 'upload') text = text.replaceAll('打开相机', '选择照片上传');
    }
    $(id).textContent = fieldText(text);
  };
  const key = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
  const orderStorageKey = () => 'field-order-' + profile.user.id + '-' + new Date().toLocaleDateString('en-CA');

  function setCaptureMode(mode) {
    if (taking || processingFiles || captureContext || syncing) return;
    stopCamera();
    captureMode = mode;
    if (deviceStatusText) setFieldText('deviceStatus', deviceStatusText);
    $('cameraView').hidden = mode !== 'camera';
    $('uploadControls').hidden = mode !== 'upload';
    $('captureDetails').hidden = false;
    $('uploadHeader').hidden = mode !== 'upload';
    $('timeSettings').hidden = mode !== 'camera';
    $('captureNote').hidden = mode !== 'camera';
    if (mode !== 'upload') setUploadWatermark(false);
    refreshUploadControls();
    for (const value of ['camera', 'upload']) {
      $(value + 'Mode').classList.toggle('primary', value === mode);
      $(value + 'Mode').setAttribute('aria-pressed', String(value === mode));
    }
  }
  function resetDevice() {
    deviceSession = null;
    if (activeRepair) return;
    clearNameplatePreview();
    $('equipmentNumber').closest('fieldset').classList.remove('locked');
    $('equipmentNumber').value = ''; $('equipmentModel').value = '';
    $('positionNumber').value = '';
    $('containerNumber').value = '';
    $('noEquipmentNumber').checked = false;
    $('equipmentNumber').disabled = false;
    $('equipmentNumber').required = true;
    setFieldText('deviceStatus', '新设备：请扫描或输入编号，然后点击“打开相机”。');
    refreshCaptureAvailability();
  }
  function confirmDevice() {
    if (activeRepair && activeRepair.order_id === chosenOrder()?.id) {
      deviceSession = {...activeRepair, no_equipment_number:!activeRepair.equipment_number};
      renderCameraDeviceInfo();
      return true;
    }
    const number = $('equipmentNumber').value.trim(), noNumberChecked = $('noEquipmentNumber').checked;
    // 现场先拍后补：未填编号且未勾无编号时，按无编号会话先锁定，信息后续补录。
    const noNumber = noNumberChecked || !number;
    if (!number && !noNumberChecked) notice('设备编号暂未填，先上传待后续补录。', false);
    deviceSession = {id:key(), equipment_number:noNumber ? '' : number,
      position_number:$('positionNumber').value.trim().toUpperCase(), container_number:$('containerNumber').value.trim().toUpperCase(),
      no_equipment_number:noNumber};
    $('equipmentNumber').closest('fieldset').classList.add('locked');
    $('equipmentNumber').value = deviceSession.equipment_number;
    $('equipmentNumber').disabled = noNumber;
    setFieldText('deviceStatus', `已锁定：${number || '无铭牌号'}${deviceSession.position_number ? ' · 位置 '+deviceSession.position_number : ''}${deviceSession.container_number ? ' · 集装箱 '+deviceSession.container_number : ''}。后续照片沿用；换设备请点“清除”。`);
    renderCameraDeviceInfo();
    return true;
  }
  async function backfillRecognizedDraft(number, model) {
    if (!batch) return;
    const photos = await queued(batch.id);
    for (const photo of photos) {
      if (!photo.pending_device) continue;
      await storePhoto({...photo,
        equipment_number: number || photo.equipment_number || '',
        equipment_model: model || photo.equipment_model || ''});
    }
    await renderQueue();
  }
  function applyRecognizedDevice(number, model) {
    const num = String(number || '').trim(), mdl = String(model || '').trim();
    if (num) { $('equipmentNumber').disabled = false; $('noEquipmentNumber').checked = false; $('equipmentNumber').value = num; }
    if (mdl) $('equipmentModel').value = mdl;
    updateDeviceGuide();
    deviceSession = null;
    void backfillRecognizedDraft(num, mdl);
    renderCameraDeviceInfo();
  }
  function requireDeviceFields() {
    if (batch?.type !== 'equipment') return true;
    if (activeRepair && activeRepair.order_id === chosenOrder()?.id) return true;
    const number = $('equipmentNumber').value.trim(), noNumber = $('noEquipmentNumber').checked;
    const model = $('equipmentModel').value.trim();
    // 现场先拍后补：编号/型号缺失不再硬拦，照片先按待补批次入库，后续按设备归并补录并重绘水印。
    if (!number && !noNumber && !model) { notice('设备编号、型号暂未填，先上传待后续补录。', false); }
    else if (!number && !noNumber) { notice('设备编号暂未填，先上传待后续补录。', false); }
    else if (!model) { notice('设备型号暂未填，先上传待后续补录。', false); }
    return true;
  }

  function clearDeviceInputs() {
    if (activeRepair) return;
    // 新一组/换类型：清空设备输入框，避免残留上一张照片的设备信息。
    $('equipmentNumber').value = ''; $('equipmentModel').value = ''; $('positionNumber').value = ''; $('containerNumber').value = '';
    $('noEquipmentNumber').checked = false; $('equipmentNumber').disabled = false; $('equipmentNumber').required = true;
  }
  function currentDeviceInfoText() {
    const src = (activeRepair && activeRepair.order_id === chosenOrder()?.id) ? activeRepair : (deviceSession || {});
    const pairs = [
      ['编号', src.equipment_number || $('equipmentNumber').value.trim()],
      ['型号', src.equipment_model || $('equipmentModel').value.trim()],
      ['集装箱', src.container_number || $('containerNumber').value.trim()],
    ];
    return pairs.filter(([, value]) => value).map(([label, value]) => label + ' ' + value).join(' · ');
  }
  function renderCameraDeviceInfo() {
    const el = $('cameraDeviceInfo');
    if (!el) return;
    const text = batch && batch.type === 'equipment' ? currentDeviceInfoText() : '';
    const step = activeRepair?.service_steps?.find(item => item.id === activeServiceStep);
    const header = [text, step?.text || (step ? '维修步骤' : '')].filter(Boolean).join(' · ');
    el.textContent = fieldText(header);
    el.hidden = !header;
    renderPreviewWatermark();
  }
  let previewWatermarkGen = 0;
  // 预览用的水印上下文：取值与 makeContext 一致，但跳过定位与校验，供取景窗实时核对设备信息。
  function previewContext() {
    const selected = chosenOrder();
    const tech = profile?.technicians?.find(p => String(p.id) === $('technicianSelect').value) || {id: profile?.user.id, name: profile?.user.name};
    const device = activeRepair?.order_id === selected?.id ? activeRepair : deviceSession;
    const group = batch?.pending || {};
    const now = new Date();
    const watermark = captureWatermarkTime(now);
    const tz = $('timezoneName').value.trim() || 'UTC';
    const photoType = batch?.type || 'equipment';
    const loc = position || {};
    const ctx = {
      employee_name: tech.name || '', technician_user_id: tech.id,
      order_id: selected?.id, order_number: selected?.order_number,
      site_name: selected?.client_name, site_address: selected?.site_address,
      captured_at: now.toISOString(), watermark_at: Number.isNaN(watermark.getTime()) ? now.toISOString() : watermark.toISOString(),
      batch_id: batch?.id, photo_type: photoType, timezone_name: tz,
      latitude: Number(loc.latitude) || 0, longitude: Number(loc.longitude) || 0, accuracy: Number(loc.accuracy) || 100000,
      location_verified: false, note: $('photoNote').value.trim(), location_note: '', source: 'camera', error: '',
      tags:tagsToStorage([...captureTags]),
    };
    if (photoType === 'equipment') {
      Object.assign(ctx, {
        equipment_number: device?.equipment_number || group.equipment_number || $('equipmentNumber').value.trim(),
        equipment_model: device?.equipment_model || group.equipment_model || $('equipmentModel').value.trim(),
        position_number: device?.position_number || group.position_number || $('positionNumber').value.trim(),
        container_number: device?.container_number || group.container_number || $('containerNumber').value.trim(),
        fault_note: group.fault || device?.fault || $('repairFault').value.trim() || '',
        equipment_session: device?.id || batch?.id,
        repair_phase: activeRepair?.repair_phase || device?.repair_phase || '',
        work_content: '',
        no_equipment_number: device ? !!device.no_equipment_number : !group.equipment_number,
      });
    }
    return ctx;
  }
  async function renderPreviewWatermark() {
    const stage = $('cameraStage'), canvas = $('previewWatermark');
    if (!stage || !canvas) return;
    if (stage.hidden || document.body.classList.contains('recognition-mode')) {
      canvas.hidden = true;
      const c = canvas.getContext('2d'); if (c) c.clearRect(0, 0, canvas.width, canvas.height);
      return;
    }
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
    canvas.hidden = false;
    const gen = ++previewWatermarkGen;
    const c2 = canvas.getContext('2d');
    c2.setTransform(dpr, 0, 0, dpr, 0, 0);
    c2.clearRect(0, 0, w, h);
    await window.PrasinosWatermark.draw(c2, w, h, previewContext());
    if (gen !== previewWatermarkGen) return;
  }

  const KIND_LABEL = {equipment:'设备',arrival:'进场',departure:'离场',safety:'自检',general:'非设备',legacy:'历史'};
  let kindChangeGeneration = 0;
  function photoTypeLabel(t){return KIND_LABEL[t]||t||'-';}
  function inferredPhotoType() {
    if (batch?.type) return batch.type;
    const hasDeviceWork = Boolean(activeRepair || orderJobMode()
      || Number.parseInt($('fieldRepairCount')?.textContent || '0', 10)
      || Number.parseInt($('fieldBatchCount')?.textContent || '0', 10));
    return hasDeviceWork ? 'equipment' : null;
  }
  function setKindChoiceActive(type) {
    // 拍照与上传共用同一行照片类型分段按钮：进场 / 离场 / 自检 / 设备
    for (const kind of ['arrival','departure','safety','equipment']) $(kind+'Kind').setAttribute('aria-pressed',String(kind===type));
    if (typeof refreshUploadControls === 'function') refreshUploadControls();
  }
  async function chooseKind(type) {
    const generation = ++kindChangeGeneration;
    if (taking || processingFiles || syncing || captureContext) {
      notice('正在处理照片，请完成后再切换照片类型。',true);
      return;
    }
    // Reopening the non-equipment choices preserves an already selected subtype.
    if (type === 'general' && ['arrival','departure','safety'].includes(batch?.type)) {
      startKind(batch.type);
      return;
    }
    if (batch?.type && batch.type !== type) {
      const currentBatch = batch;
      let items;
      try { items = await queued(currentBatch.id); }
      catch (_) {
        if (generation === kindChangeGeneration) notice('无法检查待上传照片，照片类型未切换，请重试。',true);
        return;
      }
      if (generation !== kindChangeGeneration || batch !== currentBatch) return;
      if (items.length) {
        notice('当前仍为「'+photoTypeLabel(currentBatch.type)+'」照片；请先完成上传或删除当前组照片，再切换类型。',true);
        return;
      }
    }
    if (taking || processingFiles || syncing || captureContext) {
      notice('正在处理照片，请完成后再切换照片类型。',true);
      return;
    }
    // Update highlighted choices only after the change has been accepted.
    startKind(type);
  }
  function startKind(type) {
    const previousType = batch?.type;
    batch ||= {id:key(), type, actual_start:Date.now(), watermark_start:null};
    const typeChanged = previousType && previousType !== type;
    batch.type = type;
    if (typeChanged && stream) stopCamera();
    if (typeChanged && !(deviceSession && type === 'equipment')) clearDeviceInputs();  // 换组：不残留上一组的设备信息
    $('deviceNoteSlot').append($('captureNote'));
    // 只有设备照片需要设备信息与维修字段；进场 / 离场 / 自检 不显示这一块。
    $('deviceSession').hidden = type !== 'equipment';
    setKindChoiceActive(type);
    $('timeSettings').hidden = typeof captureMode !== 'undefined' && captureMode !== 'camera';
    if (type !== 'equipment') deviceSession = null;  // 非设备照片不建立设备 session
    else if (previousType !== 'equipment') resetDevice();
    renderQueue();
  }
  async function verifyTimePassword() {
    const response = await requestAPI('/api/field/verify-watermark-password',{method:'POST',headers:{'Content-Type':'application/json','X-Field-Token':profile.csrf},body:JSON.stringify({password:$('watermarkPassword').value})});
    timeAuthorized = response.ok;
    if (!timeAuthorized) {
      setFieldText('passwordStatus','密码错误，请重试。');
      notice('水印时间调整密码错误。',true);
      return;
    }
    $('watermarkPasswordDialog').close();
    if (groupTimeResolve) { const resolve = groupTimeResolve; groupTimeResolve = null; resolve(true); return; }
    if (pendingUploadWatermark) { pendingUploadWatermark = false; setUploadWatermark(true); return; }
    openWatermarkTimeDialog();
  }
  function openWatermarkDialog() {
    ensureSession();
    if (timeAuthorized) { openWatermarkTimeDialog(); return; }  // 本组已验证过密码：直接进入时间设定
    $('watermarkPassword').value = '';
    setFieldText('passwordStatus','请输入水印时间调整密码。');
    $('watermarkPasswordDialog').showModal();
    $('watermarkPassword').focus();
  }
  function openWatermarkTimeDialog() {
    if (!$('watermarkStart').value) {
      const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
      $('watermarkStart').value = d.toISOString().slice(0,16);  // 分钟精度，秒数由确认时随机生成
    }
    $('watermarkStart').disabled = false;
    setFieldText('timeStatus', useSystemTime ? '设置后本组照片使用该时间；上传完成后自动恢复系统时间。' : '密码已通过，可修改本组水印时间。');
    $('watermarkTimeDialog').showModal();
  }
  function confirmWatermarkTime() {
    const start = $('watermarkStart').value;
    if (!timeAuthorized) { notice('请先验证水印时间调整密码。',true); return; }
    const anchor = new Date(start);
    if (!start || Number.isNaN(anchor.getTime())) { notice('请选择有效的水印开始时间。',true); $('watermarkStart').focus(); return; }
    anchor.setSeconds(Math.floor(Math.random()*60), 0);  // 输入只到分钟，随机附加秒数避免每张都是 :00
    useSystemTime = false;
    batch.watermark_anchor_ms = anchor.getTime();
    batch.first_adjusted_shot_at = null;
    const display = start.replace('T',' ');
    $('watermarkModeText').textContent = fieldText('水印时间：' + display);
    setFieldText('timeStatus','水印时间已设置为 ' + display + '（秒数已随机），本组照片使用该时间；上传完成后恢复系统时间。');
    $('watermarkTimeDialog').close();
  }
  function cancelWatermarkTime() { $('watermarkTimeDialog').close(); }
  function cancelWatermarkPassword() {
    pendingUploadWatermark = false;
    $('watermarkPasswordDialog').close();
    if (groupTimeResolve) { const resolve = groupTimeResolve; groupTimeResolve = null; resolve(false); }
  }
  function requestTimePassword() {
    if (timeAuthorized) return Promise.resolve(true);
    return new Promise(resolve => {
      groupTimeResolve = resolve;
      $('watermarkPassword').value = '';
      setFieldText('passwordStatus','修改水印时间需要验证密码。');
      $('watermarkPasswordDialog').showModal();
      $('watermarkPassword').focus();
    });
  }
  async function scanDevice() {
    if (!stream || deviceSession || !('BarcodeDetector' in window)) return;
    try {
      detector ||= new BarcodeDetector();
      const results = await detector.detect($('viewfinder'));
      const value = results.map(item => item.rawValue?.trim()).find(Boolean);
      if (value) { $('equipmentNumber').value = value.slice(0,200); setFieldText('deviceStatus', '自动识别到：'+value+'。请核对后点击“打开相机”。'); }
    } catch (_) {}
  }
  function canvasStill(video, aspectRatio = null) {
    const canvas = document.createElement('canvas');
    const width = video.videoWidth || video.width;
    const height = video.videoHeight || video.height;
    const cropWidth = aspectRatio ? Math.round(Math.min(width, height * aspectRatio)) : width;
    const cropHeight = aspectRatio ? Math.round(Math.min(height, width / aspectRatio)) : height;
    canvas.width = cropWidth;
    canvas.height = cropHeight;
    canvas.getContext('2d').drawImage(video, (width - cropWidth) / 2, (height - cropHeight) / 2,
      cropWidth, cropHeight, 0, 0, cropWidth, cropHeight);
    return new Promise((resolve, reject) => canvas.toBlob(value => value ? resolve(value) : reject(new Error('无法读取相机画面')), 'image/jpeg', 0.92));
  }
  async function captureStill(video) {
    const track = stream?.getVideoTracks?.()[0];
    if (track && typeof ImageCapture === 'function') {
      try {
        const photo = await new ImageCapture(track).takePhoto();
        if (photo && photo.size && photo.size <= 10 * 1024 * 1024) return photo;
        if (photo && photo.size) {
          const bitmap = await createImageBitmap(photo);
          const still = await canvasStill(bitmap);
          bitmap.close?.();
          return still;
        }
      } catch (_) {}
    }
    return canvasStill(video);
  }
  async function uprightDrawable(file) {
    const draw = async (source, width, height, close) => {
      const canvas = document.createElement('canvas');
      canvas.width = width; canvas.height = height;
      canvas.getContext('2d').drawImage(source, 0, 0, width, height);
      close?.();
      const blob = await new Promise((resolve, reject) => canvas.toBlob(value => value ? resolve(value) : reject(new Error('无法读取照片')), 'image/jpeg', 0.92));
      const url = URL.createObjectURL(blob);
      const image = new Image(); image.src = url; await image.decode();
      return {image, url, blob};
    };
    if (typeof createImageBitmap === 'function') {
      try {
        const bitmap = await createImageBitmap(file, {imageOrientation: 'from-image'});
        return await draw(bitmap, bitmap.width, bitmap.height, () => bitmap.close?.());
      } catch (_) {}
    }
    const url = URL.createObjectURL(file);
    try {
      const image = new Image(); image.src = url; await image.decode();
      return await draw(image, image.naturalWidth, image.naturalHeight, () => URL.revokeObjectURL(url));
    } catch (_) {
      URL.revokeObjectURL(url);
      throw new Error('无法读取这张照片。iPhone 相册里的 HEIC 请直接选择，或先导出为 JPEG。');
    }
  }
  function chosenFiles(input) {
    const files = Array.from(input.files || []);
    input.value = '';
    return files;
  }
  function lockCapture(locked) {
    if (locked) {
      if (captureLockSnapshot) return;
      captureLockSnapshot = captureControls.map(id => [id, Boolean($(id)?.disabled)]);
      for (const id of captureControls) { const el = $(id); if (el) el.disabled = true; }
      return;
    }
    if (!captureLockSnapshot) return;
    for (const [id, was] of captureLockSnapshot) { const el = $(id); if (el) el.disabled = was; }
    captureLockSnapshot = null;
    refreshCaptureAvailability();
  }
  function openDialogHost() {
    const dialogs = Array.from(document.querySelectorAll('dialog[open]'));
    return dialogs.length ? dialogs[dialogs.length - 1] : null;
  }
  function dialogRecognizeBar() { return $('recognizeDialogBar'); }
  function buildDialogRecognizeBar(host) {
    let bar = dialogRecognizeBar();
    if (bar && bar.parentElement === host) return bar;
    bar?.remove();
    bar = document.createElement('div');
    bar.id = 'recognizeDialogBar';
    bar.className = 'recognize-dialog-bar';
    bar.setAttribute('role', 'status');
    bar.setAttribute('aria-live', 'polite');
    const spinner = document.createElement('span');
    spinner.className = 'recognize-spinner';
    spinner.setAttribute('aria-hidden', 'true');
    const body = document.createElement('div');
    body.className = 'recognize-dialog-body';
    const text = document.createElement('strong');
    text.className = 'recognize-dialog-text';
    const elapsed = document.createElement('span');
    elapsed.className = 'recognize-dialog-elapsed';
    body.append(text, elapsed);
    const action = document.createElement('button');
    action.type = 'button';
    action.className = 'recognize-dialog-action';
    action.textContent = fieldText('取消');
    action.addEventListener('click', () => {
      if (bar.dataset.state === 'busy') { recognizeCancelled = true; recognizeAbort?.abort(); hideRecognizeProgress(); }
      else { bar.remove(); }
    });
    bar.append(spinner, body, action);
    host.append(bar);
    return bar;
  }
  function removeDialogRecognizeBar() { dialogRecognizeBar()?.remove(); }
  function showRecognizeProgress(kind, previewUrl) {
    recognizeKind = kind;
    recognizeCancelled = false;
    const progressText = {fault:'正在识别手操器屏幕，请稍候…', container:'正在识别集装箱号，请稍候…', position:'正在识别位置号，请稍候…'};
    const message = progressText[kind] || '正在识别铭牌，请稍候…';
    const started = Date.now();
    const tick = () => {
      const elapsedText = fieldText('已等待') + Math.floor((Date.now() - started) / 1000) + fieldText('秒');
      if (!$('recognizeOverlay').hidden) $('recognizeOverlayElapsed').textContent = elapsedText;
      const bar = dialogRecognizeBar();
      if (bar) bar.querySelector('.recognize-dialog-elapsed').textContent = elapsedText;
    };
    lockCapture(true);
    clearInterval(recognizeTimer);
    recognizeTimer = setInterval(tick, 250);
    const host = openDialogHost();
    if (host) {
      // A native modal dialog sits in the top layer, so the page overlay would be hidden behind it.
      $('recognizeOverlay').hidden = true;
      const bar = buildDialogRecognizeBar(host);
      bar.dataset.state = 'busy';
      bar.querySelector('.recognize-spinner').hidden = false;
      bar.querySelector('.recognize-dialog-text').textContent = fieldText(message);
      bar.querySelector('.recognize-dialog-elapsed').hidden = false;
      bar.querySelector('.recognize-dialog-action').textContent = fieldText('取消');
      bar.hidden = false;
      tick();
      return;
    }
    $('recognizeOverlayThumb').src = previewUrl || '';
    $('recognizeOverlayText').textContent = fieldText(message);
    $('recognizeOverlayError').hidden = true;
    $('recognizeSpinner').hidden = false;
    $('recognizeOverlayElapsed').hidden = false;
    $('overlayRetry').hidden = true;
    $('overlayManual').hidden = true;
    $('cancelRecognize').hidden = false;
    $('cancelRecognize').textContent = fieldText('取消');
    $('recognizeOverlayElapsed').textContent = fieldText('已等待 0 秒');
    $('recognizeOverlay').hidden = false;
  }
  function showRecognizeFailure(message) {
    clearInterval(recognizeTimer); recognizeTimer = null;
    lockCapture(false);
    const bar = dialogRecognizeBar();
    if (bar && bar.closest('dialog')?.open) {
      bar.dataset.state = 'error';
      bar.querySelector('.recognize-spinner').hidden = true;
      bar.querySelector('.recognize-dialog-elapsed').hidden = true;
      bar.querySelector('.recognize-dialog-text').textContent = fieldText((recognizeKind === 'fault' ? '手操器屏幕没有识别出来：' : '铭牌没有识别出来：') + message);
      bar.querySelector('.recognize-dialog-action').textContent = fieldText('关闭');
      bar.hidden = false;
      return;
    }
    $('recognizeSpinner').hidden = true;
    $('recognizeOverlayElapsed').hidden = true;
    $('recognizeOverlayText').textContent = fieldText(recognizeKind === 'fault' ? '故障屏幕没有识别出来' : '铭牌没有识别出来');
    $('recognizeOverlayError').hidden = false;
    $('recognizeOverlayError').textContent = fieldText(message);
    $('overlayRetry').hidden = false;
    $('overlayManual').hidden = false;
    $('cancelRecognize').textContent = fieldText('关闭');
    $('recognizeOverlay').hidden = false;
  }
  function hideRecognizeProgress() {
    clearInterval(recognizeTimer); recognizeTimer = null;
    recognizeAbort = null;
    $('recognizeOverlay').hidden = true;
    removeDialogRecognizeBar();
    lockCapture(false);
  }
  function recognitionFailure(error) {
    if (recognizeCancelled) return;
    const timedOut = error?.name === 'AbortError';
    showRecognizeFailure(timedOut ? '识别超时，请换一张更清晰的照片，或手工输入。' : (error?.message || '识别失败'));
  }
  const nameplateDrafts = new WeakSet();
  const isDeviceInfoPhoto = photo => ['nameplate', 'device_info'].includes(photo.photo_role);
  const addingDevice = () => !$('repairEquipment').hidden && !activeRepair;
  // 旧会话遗留、被采集流程锁住、且属于当前工单的草稿。补救入口可把它们归并到当前设备组后上传。
  // 草稿归属工单的宽松匹配：旧会话草稿可能只存了工单号（order_number）而未存数字 id。
  function draftMatchesOrder(photo, order) {
    if (!photo || !order) return false;
    if (photo.order_id != null && String(photo.order_id) === String(order.id)) return true;
    if (photo.order_number && String(photo.order_number) === String(order.order_number)) return true;
    return false;
  }
  function isStuckDraft(photo) {
    if (!photo) return false;
    if (photo.user_id != null && photo.user_id !== profile?.user_id) return false;
    const order = chosenOrder();
    if (!draftMatchesOrder(photo, order)) return false;
    // 已挂在当前打开的维修记录上的，走结案流程，不在此归并。
    if (activeRepair && photo.equipment_session === activeRepair.id) return false;
    // 已在当前批次内的，走本组流程，不需要归并。
    if (inCurrentDeviceBatch(photo)) return false;
    // 本工单下未归位的本机草稿（无论卡在哪一步）都可由本入口归并到当前设备组。
    return true;
  }
  // 草稿在列表里的待办状态：被锁住的照片要说明卡在哪一步，而不是笼统显示“本机草稿”。
  function draftStatusLabel(photo) {
    if (photo.pending_device) return '待保存设备记录';
    if (isDeviceInfoPhoto(photo)) return '设备素材照，待归入设备组';
    const inActiveRepair = activeRepair && photo.equipment_session === activeRepair.id;
    if (photo.repair_phase) return inActiveRepair ? '待结案上传' : '待上传';
    return '本机草稿';
  }
  function deviceInfoContext(context, role) {
    return {...context, photo_role:role, repair_phase:'', fault_note:'', work_content:'', note:'', pending_device:true};
  }
  async function keepNameplateDraft(file, source, context) {
    if (!context || nameplateDrafts.has(file)) return;
    const draft = deviceInfoContext(fileUploadContext(context, file), 'nameplate');
    if (draft.watermark_opt_out) await keepOriginalFile(file, draft);
    else await keepCapture(source, draft);
    nameplateDrafts.add(file);
  }
  function clearNameplatePreview() {
    for (const url of [nameplatePreview, nameplateDrawnUrl]) if (url) URL.revokeObjectURL(url);
    nameplatePreview = null;
    nameplateDrawnUrl = '';
    nameplateBlob = null;
    nameplateRetryOptions = {};
    $('nameplateThumb').removeAttribute('src');
    $('nameplatePending').hidden = true;
    $('nameplatePendingConfirm').hidden = true;
    $('retryPendingNameplate').hidden = true;
  }
  function openRecognitionPage() {
    const dialog = $('recognitionDialog');
    const image = $('recognitionPageImage');
    const source = nameplateDrawnUrl || nameplatePreview;
    image.hidden = !source;
    if (source) image.src = source;
    else image.removeAttribute('src');
    if (!dialog.open) dialog.showModal();
  }

  function showPendingNameplate(file, options = {}) {
    clearNameplatePreview();
    nameplateBlob = file;
    nameplateRetryOptions = options;
    nameplatePreview = URL.createObjectURL(file);
    $('nameplateThumb').src = nameplatePreview;
    $('nameplatePending').hidden = false;
    $('nameplateStatus').textContent = fieldText('正在识别铭牌，请稍候…');
  }
  function nameplateFailureText(error, saved) {
    const explanation = error?.name === 'AbortError' ? '铭牌识别超时。'
      : error instanceof TypeError ? '无法连接铭牌识别服务。'
      : error?.message || '铭牌识别失败。';
    return explanation + (saved ? '照片已暂存，可点缩略图预览或重新识别。' : '可点缩略图预览或重新识别。');
  }
  function showPendingNameplateFailure(error, saved) {
    $('nameplateStatus').textContent = fieldText(nameplateFailureText(error, saved));
    $('nameplatePendingConfirm').hidden = true;
    $('retryPendingNameplate').hidden = false;
  }
  function retryPendingNameplate() {
    if (!nameplateBlob || ocrBusy || activeRepair) return;
    const dialog = $('nameplatePreviewDialog');
    if (dialog.open) dialog.close();
    recognizeNameplateFile(nameplateBlob, nameplateRetryOptions);
  }
  async function recognizeNameplateFile(file, options = {}) {
    const addWatermark = typeof options === 'boolean' ? options : options.addWatermark !== false;
    const saveDraft = options.saveDraft !== false;
    if (ocrBusy) return;
    ocrBusy = true;
    showPendingNameplate(file, {addWatermark, saveDraft});
    showRecognizeProgress('nameplate', nameplatePreview);
    stopCamera();
    ocrBusy = true;
    recognizeAbort = new AbortController();
    try {
      const drawn = await uprightDrawable(file);
      if (nameplateDrawnUrl) URL.revokeObjectURL(nameplateDrawnUrl);
      nameplateDrawnUrl = drawn.url;
      $('recognizeOverlayThumb').src = drawn.url;
      $('nameplateThumb').src = drawn.url;
      const context = await makeContext('file', {order:{...chosenOrder()}, userId:profile.user.id, watermarkSource:'system'});
      const exif = await readPhotoExifDate(file);
      if (context && exif) {
        context.captured_at = exif.toISOString();
        context.filename_time = photoFilenameTime(exif);
        if (useSystemTime) context.watermark_at = context.captured_at;
      }
      if (context && !addWatermark) Object.assign(context, originalAlbumContext());
      if (saveDraft) await keepNameplateDraft(file, drawn.image, context);
      const data = new FormData(); data.append('photo', drawn.blob, 'nameplate.jpg');
      const response = await requestAPI('/api/field/recognize-equipment', {method:'POST', headers:{'X-Field-Token':profile.csrf}, body:data, signal:recognizeAbort.signal});
      const result = await response.json().catch(()=>({}));
      if (recognizeCancelled) return;
      if (!response.ok) throw new Error(result.error || '铭牌识别失败');
      if (!result.candidates?.length && !result.equipment_model) throw new Error('未识别到设备编号或型号，请重试或手工输入。');
      $('recognizedNumber').textContent = result.candidates?.[0] || '';
      $('recognizedModel').textContent = result.equipment_model || '';
      applyRecognizedDevice(result.candidates?.[0], result.equipment_model);
      $('nameplateStatus').textContent = fieldText('识别完成，请核对。');
      $('nameplatePendingConfirm').hidden = false;
      hideRecognizeProgress();
      openRecognitionPage();
    } catch (error) {
      if (!recognizeCancelled) {
        showPendingNameplateFailure(error, !saveDraft || nameplateDrafts.has(file));
        hideRecognizeProgress();
      }
    } finally { ocrBusy = false; }
  }
  function showFaultAlbumStatus(message) {
    const status = $('faultAlbumStatus');
    status.textContent = fieldText(message);
    status.hidden = !message;
  }
  function readyForController() {
    const missing = ['equipmentNumber','equipmentModel','positionNumber','containerNumber'].find(id => !$(id).value.trim());
    if (missing) {
      const message = '请先填齐设备编号、型号、位置号和集装箱号。';
      showFaultAlbumStatus(message);
      notice(message,true);
      $(missing).focus();
      return false;
    }
    return confirmDevice();
  }
  function addFaultPhoto(drawn, context, file) {
    const photo = {file, canvas:drawn.image, context:fileUploadContext(context, file), preview:drawn.url, blob:drawn.blob};
    faultPhotos.push(photo);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'fault-thumbnail';
    button.setAttribute('aria-label', fieldText('放大屏幕照片'));
    const thumbnail = new Image();
    thumbnail.src = drawn.url;
    thumbnail.alt = fieldText('手操器故障照片');
    button.append(thumbnail);
    button.addEventListener('click', () => openDraft({...context, blob:photo.blob, stagedFault:photo}, true));
    $('repairFaultPhotos').append(button);
    $('repairFaultPhotos').hidden = false;
    return photo;
  }
  function appendFaultRecognition(photo, text) {
    const field = $('repairFault');
    const current = field.value.trimEnd();
    const result = String(text || '').trim();
    if (!result || (photo.recognizedFault === result && current.includes(result))) return;
    const offset = photo.faultOffset;
    if (Number.isInteger(offset) && current.slice(offset, offset + photo.recognizedFault.length) === photo.recognizedFault) {
      field.value = current.slice(0, offset) + result + current.slice(offset + photo.recognizedFault.length);
      const shift = result.length - photo.recognizedFault.length;
      for (const other of faultPhotos) {
        if (other.faultOffset > offset) other.faultOffset += shift;
      }
    } else {
      photo.faultOffset = current ? current.length + 2 : 0;
      field.value = [current, result].filter(Boolean).join('\n\n');
    }
    photo.recognizedFault = result;
    limitFaultField();
    if (batch?.pending) batch.pending.fault = field.value;
  }
  $('clearRepairFault').addEventListener('click', () => {
    if (activeRepair || ocrBusy) return;
    $('repairFault').value = '';
    if (batch?.pending) batch.pending.fault = '';
    showFaultAlbumStatus('');
    limitFaultField();
    $('repairFault').focus();
  });
  let visionIssueTimer = null;
  function showControllerVisionIssue(result) {
    const message = {
      vision_timeout: '视觉模型调用超时',
      vision_call_error: '视觉模型调用报错'
    }[result.reason];
    if (!message) return;
    const dialog = $('controllerVisionIssue');
    setFieldText('controllerVisionMessage', message);
    setFieldText('controllerVisionFallback', result.fault_text
      ? '已使用备用文字识别，请核对结果。'
      : '备用文字识别未读出可靠结果，请重拍或手工填写。');
    if (!dialog.open) dialog.showModal();
    clearTimeout(visionIssueTimer);
    visionIssueTimer = setTimeout(() => { if (dialog.open) dialog.close(); }, 3000);
  }
  $('controllerVisionIssue').addEventListener('close', () => {
    if (!$('controllerVisionIssue').open) clearTimeout(visionIssueTimer);
  });
  async function recognizeFaultFile(file, addWatermark = true, capturedAt = null) {
    if (ocrBusy) { showFaultAlbumStatus('正在识别另一张照片，请稍候。'); return; }

    const existing = faultPhotos.find(photo => photo.file === file);
    if (!capturedAt && !existing && !readyForController()) return;
    showFaultAlbumStatus('正在保存故障照片…');
    ocrBusy = true;
    faultBlob = file;
    let photo = existing;
    let drawableUrl = '';
    try {
      if (!photo) {
        const context = capturedAt
          ? await makeContext('camera', null, capturedAt)
          : await makeContext('file', {order:{...chosenOrder()}, userId:profile.user.id, watermarkSource:'system'});
        if (!context) throw new Error('请先选择工单和施工员。');
        if (!capturedAt) {
          const exif = await readPhotoExifDate(file);
          if (exif) {
            context.captured_at = exif.toISOString();
            context.filename_time = photoFilenameTime(exif);
            if (useSystemTime) context.watermark_at = context.captured_at;
          }
        }
        Object.assign(fileUploadContext(context, file), {
          photo_type:'equipment', photo_role:'controller',
          pending_device:!activeRepair, repair_phase:activeRepair ? 'before' : '',
          ...(addWatermark ? {watermark_source:'system'} : originalAlbumContext())
        });
        const drawn = await uprightDrawable(file);
        drawableUrl = drawn.url;
        if (context.watermark_opt_out) await keepOriginalFile(file, context);
        else await keepCapture(drawn.image, context);
        photo = addFaultPhoto(drawn, context, file);
        drawableUrl = '';
      }
      stopCamera();
      ocrBusy = true;
      showRecognizeProgress('fault', photo.preview);
      recognizeAbort = new AbortController();
      showFaultAlbumStatus('故障照片已保存到本机，正在识别手操器屏幕…');
      if (!navigator.onLine) throw new Error('当前离线，可联网后重试或手工填写故障信息。');
      const data = new FormData(); data.append('photo', photo.blob, 'fault.jpg'); data.append('mode', 'controller_fault');
      let response;
      try {
        // Allow time for vision and both server-side OCR passes.
        response = await requestAPI('/api/field/recognize-equipment', {method:'POST', headers:{'X-Field-Token':profile.csrf}, body:data, signal:recognizeAbort.signal, timeoutMs:80000});
      } catch (error) {
        if (error.name === 'AbortError') throw error;
        throw new Error('无法连接识别服务，请检查网络后重试。');
      }
      const result = await response.json().catch(()=>({}));
      if (recognizeCancelled) {
        showFaultAlbumStatus('已取消识别，照片已保留，可手工填写故障信息。');
        return;
      }
      showControllerVisionIssue(result);
      if (!response.ok) throw new Error(result.error || ('识别服务返回错误（HTTP ' + response.status + '），请稍后重试。'));
      if (!result.fault_text) throw new Error('没有读到屏幕文字，请换一张更清晰的照片，或手工输入。');
      const field = $('repairFault');
      const truncated = field.value.length + result.fault_text.length + 2 > FAULT_TEXT_LIMIT;
      appendFaultRecognition(photo, result.fault_text);
      hideRecognizeProgress();
      field.focus();
      showFaultAlbumStatus('已识别，请对照缩略图核对故障代码和告警内容。');
      notice(truncated ? '识别结果较长，已保留前 4000 字，请核对。' : '识别结果已填入，请核对报码和提示文字。');
    } catch (error) {
      if (!photo) {
        const message = '故障照片未保存：' + error.message;
        showFaultAlbumStatus(message);
        notice(message, true);
      } else if (recognizeCancelled) {
        showFaultAlbumStatus('已取消识别，照片已保存到本机，可手工填写故障信息。');
      } else {
        const detail = error.name === 'AbortError' ? '识别请求超时，请重试或手工填写。' : error.message;
        const message = '故障照片已保存到本机。' + detail;
        showFaultAlbumStatus(message);
        showRecognizeFailure(message);
      }
    } finally {
      if (drawableUrl) URL.revokeObjectURL(drawableUrl);
      ocrBusy = false;
    }
  }
  function originalAlbumContext() {
    return {watermark_source:'original', watermark_opt_out:true};
  }
  // Uploaded photos keep the filename chosen on the phone, whether or not a
  // watermark is generated. The server uses it directly as the archived name.
  function fileUploadContext(context, file) {
    if (context?.source === 'file' && file?.name) context.original_filename = file.name;
    return context;
  }
  async function saveAlbumLikeCamera(files, addWatermark = true, deviceInfo = false) {
    if (!files.length || taking) return;
    if (!deviceInfo && !addingDevice() && !equipmentCaptureReady()) { refreshCaptureAvailability(); return; }
    ensureSession();
    if (!UPLOAD_TYPES.includes(batch?.type)) { notice('请先选择照片类型：进场、离场、自检或设备。', true); return; }
    taking = true;
    try {
      const base = await makeContext('file', {order:{...chosenOrder()}, userId:profile.user.id, watermarkSource:'system'});
      if (!base) return;
      base.watermark_source = 'system';
      for (const file of files) {
        const exif = await readPhotoExifDate(file);
        let context = fileUploadContext({...base, client_id:key()}, file);
        if (deviceInfo) context = deviceInfoContext(context, 'device_info');
        if (exif) {
          context.captured_at = exif.toISOString();
          context.filename_time = photoFilenameTime(exif);
          if (useSystemTime) context.watermark_at = exif.toISOString();
        }
        if (!addWatermark) {
          Object.assign(context, originalAlbumContext());
          applyPhotoRole(context, deviceInfo ? 'device_info' : batch.type === 'equipment' ? 'other' : batch.type);
          await keepOriginalFile(file, context);
          continue;
        }
        const drawn = await uprightDrawable(file);
        try { await captureRawAndClassify(drawn.image, context); }
        finally { URL.revokeObjectURL(drawn.url); }
      }
    } catch (error) { notice('照片未保存：'+error.message, true); }
    finally { taking = false; await renderQueue(); }
  }
  async function recognizeDevice(automatic = false, faultMode = false) {
    if (automatic && (batch?.type !== 'equipment' || deviceSession || !document.body.classList.contains('recognition-mode'))) return;
    if (!stream || !$('viewfinder').videoWidth) {
      if (faultMode) { notice('相机尚未准备好，请稍后再试。', true); return; }
      await openCamera(true);
      if (stream) notice('请拍全铭牌，系统会识别设备编号和型号。');
      return;
    }
    if (ocrBusy) return;
    ocrBusy = true;
    const button = $(faultMode ? 'readRepairFault' : 'recognizeDevice'); button.disabled = true;
    const captureStream = stream;
    let preview = '';
    try {
      const video = $('viewfinder');
      const takenAt = new Date();
      const blob = faultMode ? await canvasStill(video, 16 / 9) : await captureStill(video);
      if (faultMode) {
        ocrBusy = false;
        await recognizeFaultFile(blob, true, takenAt);
        return;
      }
      if (!automatic) showPendingNameplate(blob);
      preview = URL.createObjectURL(blob);
      if (!automatic) showRecognizeProgress(faultMode ? 'fault' : 'nameplate', preview);
      if (!faultMode && !automatic) {
        const context = await makeContext('camera', null, takenAt);
        if (!context || stream !== captureStream) { hideRecognizeProgress(); return; }
        const drawn = await uprightDrawable(blob);
        try { await keepNameplateDraft(blob, drawn.image, context); }
        finally { URL.revokeObjectURL(drawn.url); }
      }
      recognizeAbort = new AbortController();
      const data = new FormData(); data.append('photo',blob,'nameplate.jpg');
      const response = await requestAPI('/api/field/recognize-equipment',{method:'POST',headers:{'X-Field-Token':profile.csrf},body:data,signal:recognizeAbort.signal});
      const result = await response.json().catch(()=>({}));
      if (recognizeCancelled || stream !== captureStream) { hideRecognizeProgress(); return; }
      if (!response.ok) throw new Error(result.error || '铭牌识别失败');
      if (!result.candidates?.length && !result.equipment_model) {
        if (automatic) { hideRecognizeProgress(); notice('自动识别中，请保持整张铭牌清晰。'); return; }
        throw new Error('未识别到设备编号或型号，请重试或手工输入。');
      }
      const context = await makeContext('camera', null, takenAt);
      if (!context || stream !== captureStream) { hideRecognizeProgress(); return; }
      const drawn = await uprightDrawable(blob);
      try { await keepNameplateDraft(blob, drawn.image, context); }
      finally { URL.revokeObjectURL(drawn.url); }
      hideRecognizeProgress();
      stopCamera();
      if (automatic) showPendingNameplate(blob);
      $('recognizedNumber').textContent = result.candidates?.[0] || '';
      $('recognizedModel').textContent = result.equipment_model || '';
      applyRecognizedDevice(result.candidates?.[0], result.equipment_model);
      $('nameplateStatus').textContent = fieldText('识别完成，请核对。');
      $('nameplatePendingConfirm').hidden = false;
      openRecognitionPage();
    } catch(error) {
      if (!automatic && !faultMode && nameplateBlob && !recognizeCancelled) {
        showPendingNameplateFailure(error, nameplateDrafts.has(nameplateBlob));
        hideRecognizeProgress();
        stopCamera();
      } else if (!automatic) recognitionFailure(error);
    }
    finally { if (preview) URL.revokeObjectURL(preview); ocrBusy = false; button.disabled = false; }
  }

  // iOS 会在页面进入后台或数据库版本变化时关闭连接。句柄一旦失效就作废缓存，
  // 下次访问自动重连；这里只清缓存，不主动关闭仍在使用的事务。
  function invalidateDB() { database = null; }
  function isStaleDatabaseError(error) {
    return !!error && (error.name === 'InvalidStateError' || error.name === 'NotFoundError');
  }
  function openDB() {
    if (database) return database;
    const opening = new Promise((resolve, reject) => {
      const request = indexedDB.open('prasinos-field-photos', 1);
      request.onupgradeneeded = () => request.result.createObjectStore('photos', {keyPath:'client_id'});
      request.onsuccess = () => {
        const db = request.result;
        db.onclose = () => { if (database === opening) database = null; };
        db.onversionchange = () => { db.close(); if (database === opening) database = null; };
        resolve(db);
      };
      request.onerror = () => { if (database === opening) database = null; reject(request.error); };
    });
    database = opening;
    return opening;
  }
  async function withDB(operation) {
    // 连接已被浏览器关闭时（InvalidStateError / NotFoundError）作废缓存、重连并重试一次。
    try { return await operation(await openDB()); }
    catch (error) {
      if (!isStaleDatabaseError(error)) throw error;
      invalidateDB();
      return operation(await openDB());
    }
  }
  async function storePhoto(photo, remove = false) {
    // ArrayBuffer is structured-cloned into IDB instead of retaining an iOS File handle.
    // On failure keep the original draft intact, including its error message.
    let saved = photo;
    if (!remove && photo.blob instanceof Blob) {
      try {
        saved = {...photo, blob:await photo.blob.arrayBuffer(), blob_type:photo.blob.type};
        if (photo.original_blob instanceof Blob) {
          saved.original_blob = await photo.original_blob.arrayBuffer();
          saved.original_blob_type = photo.original_blob.type;
        }
      }
      catch (error) { if (!photo.error) throw error; }
    }
    return withDB(db => new Promise((resolve, reject) => {
      const tx = db.transaction('photos', 'readwrite');
      const store = tx.objectStore('photos');
      if (remove) store.delete(photo.client_id); else store.put(saved);
      tx.oncomplete = () => {
        if (!remove && photo.service_step && activeRepair?.id === photo.equipment_session) {
          activeRepair.service_step_photos ||= {};
          activeRepair.service_step_photos[photo.client_id] = photo.service_step;
          saveRepairDraft();
        }
        resolve();
      };
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error || new Error('手机存储写入失败'));
    }));
  }
  async function queued(batchId = null) {
    if (!profile || !identityReady) return [];
    return withDB(db => new Promise((resolve, reject) => {
      const request = db.transaction('photos').objectStore('photos').getAll();
      request.onsuccess = () => resolve(request.result.filter(item => item.user_id === profile.user.id && (!batchId || item.batch_id === batchId)).sort((a,b) => a.captured_at.localeCompare(b.captured_at)).map(item => {
        const photo = item.blob instanceof ArrayBuffer ? {...item, blob:new Blob([item.blob], {type:item.blob_type || item.content_type || 'image/jpeg'})} : {...item};
        if (photo.original_blob instanceof ArrayBuffer) photo.original_blob = new Blob([photo.original_blob], {type:photo.original_blob_type || 'image/jpeg'});
        return photo;
      }));
      request.onerror = () => reject(request.error);
    }));
  }
  const profilePages = new Map([
    ['#profile', 'profile'],
    ['#profile/settings', 'profileSettings'],
    ['#profile/photo-tags', 'profilePhotoTags'],
    ['#profile/management', 'profileManagement'],
    ['#profile/hours', 'profileHours'],
    ['#profile/calendar', 'profileCalendar'],
    ['#profile/expenses', 'profileSelfService'],
    ['#profile/pay', 'profileSelfService'],
    ['#profile/info', 'profileSelfService'],
    ['#ledger/repairs', 'ledgerRepairs'],
  ]);

  function updateProfileAddress(hash, push = false) {
    const url = new URL(window.location.href);
    if (url.hash === hash) return;
    url.hash = hash;
    const state = { ...history.state, fieldProfileChild: push };
    if (push) history.pushState(state, '', url);
    else history.replaceState(state, '', url);
  }

  function showProfilePageFromAddress() {
    const name = profilePages.get(window.location.hash);
    if (!name || !identityReady) return;
    panel(name);
    const activePanel = document.body.dataset.panel;
    const heading = document.querySelector('[data-panel="' + activePanel + '"] :is(h1,h2)');
    heading?.setAttribute('tabindex', '-1');
    heading?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  function panel(name) {
    const managementShortcut = ['profileHours', 'profileCalendar'].includes(name);
    const shortcut = managementShortcut
      ? document.querySelector('[data-profile-page="' + name + '"][data-workspace-route]')
      : null;
    if (managementShortcut && !shortcut) name = 'profile';
    const activePanel = shortcut ? 'profileManagement' : name;
    if (name === 'profile') updateProfileAddress('#profile');
    else if (!name.startsWith('profile') && name !== 'ledgerRepairs' && profilePages.has(window.location.hash)) updateProfileAddress('');
    document.body.dataset.panel = activePanel;
    document.querySelectorAll('[data-panel]').forEach(el => { el.hidden = el.dataset.panel !== activePanel; });
    document.querySelectorAll('[data-tab]').forEach(el => el.setAttribute('aria-current', el.dataset.tab === (name.startsWith('profile') ? 'profile' : name === 'ledgerRepairs' ? 'ledger' : name) ? 'page':'false'));
    if (activePanel === 'profileManagement') {
      const frame = $('fieldManagementFrame');
      const url = new URL(frame.dataset.src, window.location.origin);
      if (shortcut) url.hash = encodeURIComponent(shortcut.dataset.workspaceRoute);
      if (frame.src !== url.href) frame.src = url.href;
    }
    if (name !== 'camera') stopCamera();
    if (name === 'orders') renderOrders();
    if (name === 'ledger') { seedLedgerDateDefaults(); loadLedger(); }
    if (name === 'profile') renderManageTags();
    if (name === 'camera') autoRefreshPendingRepairs();
    if (name === 'profileSelfService') {
      const kind = window.location.hash === '#profile/pay' ? 'pay' : window.location.hash === '#profile/expenses' ? 'expenses' : 'info';
      window.fieldOpenSelfService?.(kind);
    }
    const repairFrame = $('ledgerRepairFrame');
    if (name === 'ledgerRepairs') {
      const target = history.state?.fieldRepairUrl || $('repairReport').getAttribute('href');
      if (repairFrame.getAttribute('src') !== target) repairFrame.setAttribute('src', target);
    } else {
      repairFrame.removeAttribute('src');
    }
  }
  // 台账不筛选直接查询会返回全部照片（图片多，手机端很卡）。
  // 进入台账时给日期填上「仅今天」的默认范围，只拉当天照片。
  // 只填空字段：用户自己填过的日期不覆盖。
  function seedLedgerDateDefaults() {
    const form = $('ledgerFilter');
    if (!form) return;
    const today = localDateString(new Date());
    const from = form.elements.date_from, to = form.elements.date_to;
    if (from && !from.value) from.value = today;
    if (to && !to.value) to.value = today;
  }
  // 用本地时区取 YYYY-MM-DD；toISOString() 是 UTC，跨时区会差一天。
  function localDateString(date) {
    const pad = value => String(value).padStart(2, '0');
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate());
  }
  function lock(message) {
    $('fieldManagementFrame').removeAttribute('src');
    $('ledgerRepairFrame').removeAttribute('src');
    bootstrapGeneration++;
    ledgerRequestNumber++;
    ledgerLoading = false;
    ledgerQuery = null;
    ledgerPhotos = [];
    ledgerSelection.clear();
    if ($('ledgerShareDialog')?.open) $('ledgerShareDialog').close();
    if ($('captureDateDialog').open) finishCaptureDate(null);
    deleteDraftSnapshot = null; $('deleteAllDraftsDialog').close();
    identityReady = false;
    profile = null;
    currentOrder = null;
    captureContext = null;
    $('timezoneName').value = '';
    clearPreview();
    localStorage.removeItem(SESSION_KEY);
    stopCamera();
    if (watchId !== null) navigator.geolocation.clearWatch(watchId);
    watchId = null;
    $('workspace').hidden = true;
    $('loginPanel').hidden = false;
    clearQueueViews();
    $('ledgerList').replaceChildren();
    setFieldText('networkStatus', '请登录');
    notice(message, true);
  }
  async function bootstrap() {
    const generation = ++bootstrapGeneration;
    try {
      const response = await requestAPI('/api/field/session', {cache:'no-store'});
      if (response.status === 401 || response.status === 403) { lock('请使用有工单权限的员工账号登录。'); return; }
      if (!response.ok) throw new Error('服务器暂时不可用');
      const next = await response.json();
      if (generation !== bootstrapGeneration) return;
      if (profile && profile.user.id !== next.user.id) { $('fieldManagementFrame').removeAttribute('src'); $('ledgerRepairFrame').removeAttribute('src'); showRepair(null); resetDevice(); batch = null; clearFaultPhotos(); stopCamera(); clearPreview(); clearRecentCaptures(); currentOrder = null; captureContext = null; $('timezoneName').value = ''; $('ledgerList').replaceChildren(); }
      profile = next;
      try { localStorage.setItem(SESSION_KEY, JSON.stringify(profile)); }
      catch (_) { notice('无法保存离线登录资料，请检查手机存储空间。',true); }
      setFieldText('networkStatus', '在线');
    } catch (error) {
      if (generation !== bootstrapGeneration) return;
      try { profile = JSON.parse(localStorage.getItem(SESSION_KEY)); } catch (_) { profile = null; }
      if (!profile) { lock('首次使用需要联网登录。'); return; }
      setFieldText('networkStatus', '离线暂存');
      notice('服务器暂未响应或连接不稳定。使用最近同步的工单，照片先保存在本机。');
    }
    identityReady = true;
    $('loginPanel').hidden = true;
    $('workspace').hidden = false;
    // 首屏补上 panel 状态：拍照页的扁平样式依赖 body[data-panel="camera"]。
    // 只在首次初始化时设置，避免回到前台/网络恢复时把用户从其它 tab 踢回拍照。
    if (!document.body.dataset.panel) panel(profilePages.get(window.location.hash) || 'camera');
    $('operatorName').textContent = profile.user.name;
    $('profileName').textContent = profile.user.name;
    $('headerVersion').textContent = profile.version ? 'V' + profile.version : '';
    const technicians = profile.technicians?.length ? profile.technicians : [profile.user];
    profile.technicians = technicians;
    const technicianId = $('technicianSelect').value || String(profile.user.id);
    $('technicianSelect').replaceChildren(...technicians.map(person => new Option(person.name, String(person.id))));
    $('technicianSelect').value = technicians.some(person => String(person.id) === technicianId)
      ? technicianId : String(profile.user.id);
    if (!$('timezoneName').value) $('timezoneName').value = localStorage.getItem('field-timezone-' + profile.user.id) || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    $('createOrder').hidden = !profile.create_order_url;
    if (profile.create_order_url) $('createOrder').href = '/workspace?source=field#'+encodeURIComponent(profile.create_order_url);
    refreshCaptureAvailability();
    $('fileCapture').classList.toggle('disabled', !profile.can_capture);
    $('fileCapture').setAttribute('aria-disabled', profile.can_capture ? 'false' : 'true');
    renderSelect();
    renderOrders();
    loadAccountTags();
    await renderQueue();
    locate().catch(() => {});
    if (watchId === null && navigator.geolocation) {
      watchId = navigator.geolocation.watchPosition(updatePosition, () => {}, {enableHighAccuracy:true,maximumAge:15000,timeout:15000});
    }
  }
  function renderSelect() {
    // iOS native pickers may still be committing their input when visibility resumes.
    // Never reset the control underneath an open picker or an active camera session.
    if (document.activeElement === $('orderSelect') || cameraSelection || captureContext || taking) return;
    const selected = currentOrder?.id || initialOrder || localStorage.getItem(orderStorageKey());
    // A launch link is only an initial selection, never a permanent override on reload.
    initialOrder = null;
    const url = new URL(location.href);
    if (url.searchParams.has('order_id')) { url.searchParams.delete('order_id'); history.replaceState(history.state, '', url); }
    const options = [['', fieldText('请选择工单')], ...profile.orders.map(order => [String(order.id), order.order_number + ' · ' + order.client_name])];
    const existing = Array.from($('orderSelect').options, option => [option.value, option.text]);
    // Foreground refresh must not rebuild a native phone picker while it is open.
    if (JSON.stringify(existing) !== JSON.stringify(options)) {
      $('orderSelect').replaceChildren(...options.map(([value, label]) => new Option(label, value)));
    }
    $('orderSelect').value = String(selected || '');
    chooseOrder($('orderSelect').value);
    const ledgerValue = $('ledgerOrder').value;
    $('ledgerOrder').replaceChildren(new Option(fieldText('全部工单'), ''), ...(profile.ledger_orders||profile.orders).map(order => new Option(order.order_number + ' · ' + order.client_name, String(order.id))));
    $('ledgerOrder').value = ledgerValue;
  }
  function chooseOrder(id) {
    if (cameraSelection || taking || (faultPhotos.length && String(id) !== String(currentOrder?.id || ''))) { $('orderSelect').value = String(currentOrder?.id || ''); return; }
    const previous = currentOrder?.id;
    currentOrder = profile?.orders.find(order => String(order.id) === String(id)) || null;
    $('orderSelect').value = currentOrder ? String(currentOrder.id) : '';
    $('captureSource').hidden = true;
    $('cameraOrder').textContent = currentOrder ? currentOrder.order_number + ' · ' + currentOrder.client_name : '';
    if (profile) localStorage.setItem(orderStorageKey(), String(currentOrder?.id || ''));
    if (previous !== currentOrder?.id) {
      saveRepairDraft();
      $('fieldReportDownloads').replaceChildren();
      clearReportProgress();
      collapseReportFiles();
      showRepair(null);
      batch = null;
      clearFaultPhotos();
      $('repairFault').value = '';
      resetDevice();
      refreshPendingRepairs().catch(() => {});
      autoLoadChillerReports(true);
      setCaptureMode('camera');
      locationNote = '';
      lastWarning = 0;
      farSamples = 0;
    }
  }
  function chosenOrder() {
    const ids = [$('orderSelect').value, currentOrder?.id, profile && localStorage.getItem(orderStorageKey())];
    for (const id of ids) {
      const order = profile?.orders.find(item => String(item.id) === String(id));
      if (order) return order;
    }
    return null;
  }
  function distance(order) {
    if (!position || order.latitude === null || order.longitude === null) return null;
    const rad = x => x * Math.PI / 180;
    const a = Math.sin(rad(order.latitude-position.latitude)/2)**2 + Math.cos(rad(position.latitude))*Math.cos(rad(order.latitude))*Math.sin(rad(order.longitude-position.longitude)/2)**2;
    return 6371000 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0,1-a)));
  }
  function sortedOrders() { return [...(profile?.orders || [])].sort((a,b) => (distance(a) ?? Infinity) - (distance(b) ?? Infinity)); }
  function orderButton(order, callback, includeAddress = true) {
    const button = textNode('button', '', 'order-card'); button.type = 'button';
    button.append(rawNode('strong', order.order_number + ' · ' + order.client_name));
    const d = distance(order);
    button.append(rawNode('span', [order.customer_name, d === null ? fieldText('站点坐标未设置') : (d/1000).toFixed(2)+' km', includeAddress ? order.site_address : null].filter(Boolean).join(' · ')));
    button.addEventListener('click', () => callback(order)); return button;
  }
  function orderAddressActions(address) {
    const row = document.createElement('div');
    row.className = 'field-order-address';
    const map = document.createElement('a');
    map.textContent = address;
    map.href = 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(address);
    map.target = '_blank';
    map.rel = 'noopener noreferrer';
    const copy = document.createElement('button');
    copy.type = 'button';
    copy.className = 'field-touch-action field-address-copy';
    copy.setAttribute('aria-label', fieldText('复制地址'));
    copy.title = fieldText('复制地址');
    copy.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>';
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(address);
        if ($('notice').textContent === fieldText('无法复制地址，请长按地址手动复制。')) notice('');
      } catch {
        notice('无法复制地址，请长按地址手动复制。', true);
      }
    });
    row.append(map, copy);
    return row;
  }

  function renderOrderContact(order) {
    const contact = textNode('div', '', 'field-order-contact');
    const name = String(order.contact_name || '').trim();
    const details = String(order.contact_details || '').trim();
    const email = String(order.contact_email || '').trim();
    if (name) contact.append(rawNode('div', fieldText('联系人：') + name));
    if (details) {
      const row = rawNode('div', fieldText('联系方式：'));
      details.split(/([,，;；/|\n]+)/).forEach(part => {
        const phone = part.trim().match(/^(?:tel\s*:\s*)?(\+?[\d(). -]+)(?:\s*(?:ext\.?|x|转)\s*(\d+))?$/i);
        const digits = phone?.[1].replace(/\D/g, '') || '';
        if (digits.length < 7 || digits.length > 15) {
          row.append(part);
          return;
        }
        const link = rawNode('a', part.trim());
        const prefix = phone[1].startsWith('+') ? '+' : '';
        const extension = phone[2] ? ';ext=' + phone[2] : '';
        link.href = 'tel:' + prefix + digits + extension;
        row.append(link);
      });
      contact.append(row);
    }
    if (email) contact.append(rawNode('div', fieldText('邮箱：') + email));
    return contact.childElementCount ? contact : null;
  }

  function renderOrders() {
    const search = $('orderSearch').value.trim().toLowerCase();
    $('orderList').replaceChildren();
    sortedOrders().filter(order => [order.order_number,order.client_name,order.customer_name].join(' ').toLowerCase().includes(search)).forEach(order => {
      const card = document.createElement('article');
      card.className = 'order-card field-order-card';
      card.append(orderButton(order, item => { chooseOrder(item.id); panel('camera'); }, false));
      const address = String(order.site_address || '').trim();
      if (address) card.append(orderAddressActions(address));
      const contact = renderOrderContact(order);
      if (contact) card.append(contact);
      $('orderList').append(card);
    });
    if (!$('orderList').children.length) $('orderList').append(textNode('p','没有符合条件的工单，请新建或申请。','muted'));
  }
  function updatePosition(result) {
    position = {latitude:result.coords.latitude,longitude:result.coords.longitude,accuracy:result.coords.accuracy,timestamp:result.timestamp};
    $('locationStatus').textContent = `${position.latitude.toFixed(5)}, ${position.longitude.toFixed(5)} · ±${Math.round(position.accuracy)}m`;
    if (identityReady && currentOrder && !taking && !document.hidden && Date.now()-lastWarning > 120000 && position.accuracy <= 100) {
      const d = distance(currentOrder);
      farSamples = d !== null && d - position.accuracy > profile.distance_limit ? farSamples + 1 : 0;
      if (farSamples >= 2) checkLocation(false).catch(() => {});
    }
  }
  async function locate() {
    if (!navigator.geolocation) { notice('设备不支持定位。',true); throw new Error('定位不可用'); }
    setFieldText('locationStatus', '正在检查位置…');
    return new Promise((resolve,reject) => navigator.geolocation.getCurrentPosition(result => {
      updatePosition(result); resolve(position);
    }, () => { position = null; setFieldText('locationStatus', '定位失败，请允许定位后重试'); reject(new Error('请允许定位，并重新检查位置。')); }, {enableHighAccuracy:true,timeout:15000,maximumAge:0}));
  }
  async function checkLocation(forCapture, selected = chosenOrder()) {
    if (!selected) return false;
    if (!position || Date.now()-position.timestamp > 30000) await locate();
    const d = distance(selected);
    const warning = position.accuracy > 100 ? fieldText(`当前定位精度较低（±${Math.round(position.accuracy)}米）。`) : d === null ? fieldText('当前工单的站点还没有坐标。') : d-position.accuracy > profile.distance_limit ? fieldText(`当前位置距离所选工单站点约 ${(d/1000).toFixed(2)} 公里。`) : '';
    if (!warning) { locationNote = ''; return true; }
    lastWarning = Date.now();
    locationNote = warning + ' 系统保留员工明确选择的工单。';
    if (position.accuracy > 100 || d === null) {
      notice(warning + fieldText(' 照片仍保存到 ') + selected.order_number + fieldText('；如需更换，请先关闭相机。'));
    }
    return true;
  }
  function finishWarning(result) { $('locationDialog').close(); const resolve = warningResolve; warningResolve = null; resolve?.(result); }
  $('keepOrder').addEventListener('click', () => { const reason = $('locationReason').value.trim(); if (!reason) { $('locationReason').focus(); $('locationReason').setCustomValidity(fieldText('请填写确认原因')); $('locationReason').reportValidity(); return; } locationNote = $('locationWarning').textContent + ' ' + reason; finishWarning(true); });
  $('locationReason').addEventListener('input', () => $('locationReason').setCustomValidity(''));
  $('switchOrder').addEventListener('click', () => { finishWarning(false); panel('orders'); });
  $('cancelLocation').addEventListener('click', () => finishWarning(false));
  $('locationDialog').addEventListener('cancel', event => { event.preventDefault(); finishWarning(false); });

  function clearPreview() {
    if (previewURL) URL.revokeObjectURL(previewURL);
    previewURL = null;
  }
  let cameraClockTimer = null;
  function captureWatermarkTime(actual, commit = false) {
    if (useSystemTime) return actual;
    const firstShot = batch.first_adjusted_shot_at ?? actual.getTime();
    if (commit) batch.first_adjusted_shot_at = firstShot;
    const anchor = batch.watermark_anchor_ms ?? new Date($('watermarkStart').value).getTime();
    return new Date(anchor + actual.getTime() - firstShot);
  }
  function showCameraClock() {
    let displayTime;
    try {
      displayTime = new Intl.DateTimeFormat('zh-CN', {
        timeZone:$('timezoneName').value.trim() || 'UTC',
        year:'numeric',month:'2-digit',day:'2-digit',
        hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'
      });
    } catch (_) {
      displayTime = new Intl.DateTimeFormat('zh-CN', {dateStyle:'short',timeStyle:'medium'});
    }
    const clock = $('cameraWatermarkClock'), time = $('cameraClockTime');
    const stage = $('cameraStage');
    if (document.body.classList.contains('nameplate-camera')) $('ocrGuide').append(clock);
    else stage.before(clock);
    clock.hidden = false;
    clock.classList.toggle('camera-clock-adjusted', !useSystemTime);
    setFieldText('cameraClockMode', useSystemTime ? '水印 · 系统时间' : '水印 · 已调整');
    let lastPreviewDraw = 0;
    const tick = () => {
      const shown = captureWatermarkTime(new Date());
      if (Number.isNaN(shown.getTime())) {
        time.removeAttribute('datetime');
        setFieldText('cameraClockTime','请检查水印时间');
      } else {
        time.dateTime = shown.toISOString();
        time.textContent = displayTime.format(shown);
      }
      const nowMs = Date.now();
      if (nowMs - lastPreviewDraw >= 1000) { lastPreviewDraw = nowMs; renderPreviewWatermark(); }
    };
    clearInterval(cameraClockTimer);
    tick();
    cameraClockTimer = setInterval(tick, 250);
  }
  function stopCamera() {
    activeServiceStep = '';
    clearInterval(cameraClockTimer);
    cameraClockTimer = null;
    $('cameraWatermarkClock').hidden = true;
    const deviceInfo = $('cameraDeviceInfo'); if (deviceInfo) { deviceInfo.hidden = true; deviceInfo.textContent = ''; }
    previewWatermarkGen++;
    const previewCanvas = $('previewWatermark'); if (previewCanvas) { previewCanvas.hidden = true; const pc = previewCanvas.getContext('2d'); if (pc) pc.clearRect(0, 0, previewCanvas.width, previewCanvas.height); }
    const phaseBar = $('cameraRepairPhase'); if (phaseBar) phaseBar.hidden = true;
    $('cameraTagBar').hidden = true;
    cameraStripSession = null;
    clearInterval(scanTimer); scanTimer = null;
    clearInterval(ocrTimer); ocrTimer = null; ocrBusy = false;
    clearTimeout(ocrStartTimer); ocrStartTimer = null;
    cameraSelection = null;
    $('flipSafetyCamera').hidden = true;
    $('flipSafetyCamera').disabled = false;
    document.body.classList.remove('camera-active');
    restoreNotice();
    document.body.classList.remove('recognition-mode', 'controller-camera', 'nameplate-camera');
    $('ocrGuide').hidden = true;
    $('readRepairFault').hidden = true;
    stream?.getTracks().forEach(track => track.stop()); stream = null;
    $('viewfinder').srcObject = null; $('viewfinder').hidden = true;
    $('openCamera').hidden = true; $('cameraBar').hidden = true; $('takePhoto').hidden = true; $('closeCamera').hidden = true;
    $('cameraStage').hidden = true;
    $('cameraView').hidden = captureMode !== 'camera';
  }
  async function attachCamera(selection, facingMode) {
    const next = await navigator.mediaDevices.getUserMedia({
      video:{facingMode,width:{ideal:3840},height:{ideal:2160}},audio:false
    });
    if (cameraSelection !== selection) {
      next.getTracks().forEach(track => track.stop());
      return false;
    }
    stream = next;
    $('viewfinder').srcObject = next;
    await $('viewfinder').play();
    return cameraSelection === selection;
  }
  async function flipSafetyCamera() {
    const button = $('flipSafetyCamera'), selection = cameraSelection;
    if (button.hidden || !selection || !stream || switchingCamera || taking || ocrBusy || syncing || processingFiles) return;
    const shutter = $('takePhoto');
    const previous = cameraFacing;
    const next = previous === 'environment' ? 'user' : 'environment';
    switchingCamera = true;
    button.disabled = shutter.disabled = true;
    try {
      // iOS may only allow access to one camera at a time.
      stream.getTracks().forEach(track => track.stop());
      stream = null;
      if (await attachCamera(selection, {exact:next})) {
        cameraFacing = next;
        button.textContent = fieldText(next === 'user' ? '后置' : '前置');
        button.setAttribute('aria-label', fieldText(next === 'user' ? '切换到后置摄像头' : '切换到前置摄像头'));
      }
    } catch (error) {
      if (cameraSelection !== selection) return;
      stream?.getTracks().forEach(track => track.stop());
      stream = null;
      try {
        if (await attachCamera(selection, {ideal:previous})) notice('无法切换摄像头，已恢复原摄像头。',true);
      } catch (restoreError) {
        if (cameraSelection === selection) {
          stopCamera();
          notice('无法切换摄像头，请重新打开相机。',true);
        }
      }
    } finally {
      switchingCamera = false;
      button.disabled = shutter.disabled = false;
    }
  }
  function equipmentCaptureReady(photoType = batch?.type || 'equipment') {
    if (photoType !== 'equipment') return true;
    return Boolean((activeRepair && activeRepair.order_id === chosenOrder()?.id) || deviceSession);
  }
  function refreshCaptureAvailability() {
    if (captureLockSnapshot) return;
    const disabled = !profile?.can_capture || !equipmentCaptureReady();
    for (const id of ['openCamera', 'shutterButton', 'cameraAlbumButton']) {
      $(id).disabled = disabled;
    }
  }
  async function openCamera(recognitionOnly = false, faultMode = false) {
    if (!identityReady || !profile?.can_capture || taking || ocrBusy || syncing || switchingCamera) return;
    if (!recognitionOnly && captureMode !== 'camera') return;
    const selectedKind = document.querySelector('#photoTypeSeg button[aria-pressed="true"]')?.dataset.kind;
    if (!recognitionOnly && selectedKind && selectedKind !== batch?.type) {
      await chooseKind(selectedKind);
      if (batch?.type !== selectedKind) return;
    }
    ensureSession();
    const selectedOrder = chosenOrder();
    const lockedDevice = activeRepair && activeRepair.order_id === selectedOrder?.id ? activeRepair : deviceSession;
    const groupPending = batch?.pending || {};
    if (!recognitionOnly && !equipmentCaptureReady() && !addingDevice()) {
      refreshCaptureAvailability();
      return;
    }
    if (!useSystemTime && !timeAuthorized) { notice('请先验证水印时间调整密码。',true); return; }
    const selected = selectedOrder;
    if (!selected) { notice('请先在上方选择工单。',true); $('orderSelect').focus(); return; }
    const selection = {order:{...selected}, userId:profile.user.id, photoType:batch.type};
    try {
      currentOrder = selected;
      cameraSelection = selection;
      stream?.getTracks().forEach(track => track.stop());
      stream = null;
      $('cameraView').hidden = false;
      $('cameraStage').hidden = false;
      $('viewfinder').hidden = false;
      if (!(await attachCamera(selection, {ideal:'environment'}))) return;
      cameraFacing = stream.getVideoTracks()[0]?.getSettings?.().facingMode || 'environment';
      // 阶段切换（初始状态/处置结果）已下线：相机顶部不再显示这组按钮。
      const phaseBar = $('cameraRepairPhase'); if (phaseBar) phaseBar.hidden = true;
      updateRepairPhase();
      const locationNumber = lockedDevice?.position_number || groupPending.position_number || $('positionNumber').value.trim();
      const equipmentNumber = lockedDevice?.equipment_number || groupPending.equipment_number || $('equipmentNumber').value.trim();
      if (batch.type === 'equipment' && locationNumber) {
        $('cameraOrder').textContent = `${locationNumber} · ${equipmentNumber}`;
      } else {
        $('cameraOrder').textContent = selected.order_number + ' · ' + selected.client_name;
      }
      renderCameraDeviceInfo();
      renderCameraTags();
      if (recognitionOnly) $('cameraTagBar').hidden = true;
      const flip = $('flipSafetyCamera');
      flip.hidden = recognitionOnly || batch.type !== 'safety';
      flip.textContent = fieldText(cameraFacing === 'user' ? '后置' : '前置');
      flip.setAttribute('aria-label', fieldText(cameraFacing === 'user' ? '切换到后置摄像头' : '切换到前置摄像头'));
      clearRecentCaptures();
      cameraStripSession = recognitionOnly ? null : {batchId:batch.id, ids:new Set()};
      document.body.classList.add('camera-active');
      moveNoticeToCamera();
      document.body.classList.toggle('recognition-mode', recognitionOnly);
      document.body.classList.toggle('controller-camera', faultMode);
      const nameplate = recognitionOnly && !faultMode;
      document.body.classList.toggle('nameplate-camera', nameplate);
      if (nameplate && !$('notice').matches('.error, .distance-banner')) notice('');
      window.scrollTo({left:0, top:window.scrollY, behavior:'instant'});
      $('ocrGuide').hidden = !recognitionOnly;
      $('ocrGuide').querySelector('span').textContent = fieldText(faultMode ? '对齐屏幕四角' : '将整张铭牌放入框内');
      $('readRepairFault').hidden = !faultMode;
      showCameraClock();
      $('openCamera').hidden = true; $('cameraBar').hidden = false; $('takePhoto').hidden = faultMode; $('closeCamera').hidden = false;
      await renderQueue();
      if (cameraSelection === selection && !faultMode) { scanDevice(); scanTimer = setInterval(scanDevice, 800); }
    } catch (error) {
      if (cameraSelection === selection) {
        notice('无法打开相机，请检查相机权限，或切换到“上传”选择照片。',true);
        stopCamera();
      }
    }
  }
  // ---- 0.1.467 上传方式（不生成水印 / 生成水印）与 EXIF 时间批量调整 ----
  const UPLOAD_TYPES = ['arrival','departure','safety','equipment'];
  const pad2 = n => String(n).padStart(2,'0');
  const localInput = d => `${d.getFullYear()}-${pad2(d.getMonth()+1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  const localText = d => `${d.getFullYear()}-${pad2(d.getMonth()+1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  const shortText = d => `${pad2(d.getMonth()+1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  function refreshUploadControls() {
    refreshCaptureAvailability();
    const photoType = inferredPhotoType();
    const typed = UPLOAD_TYPES.includes(photoType);
    $('fileCapture').classList.toggle('disabled', !typed || wmBusy);
    $('photoFile').disabled = !typed || wmBusy;
    $('uploadKeepMode').setAttribute('aria-pressed', String(!uploadWatermark));
    $('uploadWatermarkMode').setAttribute('aria-pressed', String(uploadWatermark));
    setFieldText('uploadModeNote', uploadWatermark ? '支持相册多选。按每张照片的 EXIF 拍摄时间生成水印，可整体调整时间。' : '支持相册多选。保留照片原样，点击完成后上传原文件，由服务器压缩归档。');
  }
  function setUploadWatermark(on) {
    uploadWatermark = Boolean(on);
    if (!uploadWatermark) clearWatermarkItems();
    refreshUploadControls();
  }
  function photoFilenameTime(date) {
    const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString();
    return local.slice(0, 19).replace(/[-:]/g, '').replace('T', '_');
  }
  function readExifDate(buffer) {
    try {
      const v = new DataView(buffer);
      if (v.byteLength >= 12 && v.getUint32(0) === 0x89504E47 && v.getUint32(4) === 0x0D0A1A0A) {
        for (let o = 8; o + 12 <= v.byteLength;) {
          const length = v.getUint32(o);
          if (o + 12 + length > v.byteLength) return null;
          if (v.getUint32(o + 4) === 0x65584966) return exifTiffDate(v, o + 8);
          o += 12 + length;
        }
      }
      if (v.byteLength >= 12 && v.getUint32(0) === 0x52494646 && v.getUint32(8) === 0x57454250) {
        for (let o = 12; o + 8 <= v.byteLength;) {
          const length = v.getUint32(o + 4, true);
          if (o + 8 + length > v.byteLength) return null;
          if (v.getUint32(o) === 0x45584946 && length >= 8) {
            const start = o + 8;
            return exifTiffDate(v, start + (v.getUint32(start) === 0x45786966 ? 6 : 0));
          }
          o += 8 + length + (length % 2);
        }
      }
      if (v.byteLength < 4 || v.getUint16(0) !== 0xFFD8) return null;
      let o = 2;
      while (o + 4 <= v.byteLength) {
        const marker = v.getUint16(o);
        if ((marker & 0xFF00) !== 0xFF00 || marker === 0xFFDA) return null;
        const length = v.getUint16(o + 2);
        if (marker === 0xFFE1 && o + 10 <= v.byteLength && v.getUint32(o + 4) === 0x45786966) return exifTiffDate(v, o + 10);
        o += 2 + length;
      }
    } catch (_) {}
    return null;
  }
  function exifTiffDate(v, t) {
    const le = v.getUint16(t) === 0x4949;
    const u16 = p => v.getUint16(p, le), u32 = p => v.getUint32(p, le);
    const entries = ifd => {
      const out = {}, count = u16(ifd);
      for (let i = 0; i < count; i++) { const e = ifd + 2 + i * 12; out[u16(e)] = {count:u32(e + 4), at:e + 8}; }
      return out;
    };
    const text = entry => {
      if (!entry || entry.count < 19) return null;
      const start = entry.count > 4 ? t + u32(entry.at) : entry.at;
      let s = ''; for (let i = 0; i < 19; i++) s += String.fromCharCode(v.getUint8(start + i));
      const m = /^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})$/.exec(s);
      if (!m) return null;
      const d = new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]);
      return d.getFullYear() >= 2000 && photoFilenameTime(d) === m.slice(1, 4).join('') + '_' + m.slice(4).join('') ? d : null;
    };
    const ifd0 = entries(t + u32(t + 4));
    let exif = {};
    if (ifd0[0x8769]) exif = entries(t + u32(ifd0[0x8769].at));
    return text(exif[0x9003]) || text(exif[0x9004]) || text(ifd0[0x0132]);
  }
  const isHeif = file => /\.(heic|heif)$/i.test(file.name || '') || /^image\/hei[cf]/i.test(file.type || '');
  function heifExifLocation(v) {
    // ISOBMFF: meta → iinf（找 Exif 项）+ iloc（该项在文件中的偏移和长度）
    const type = p => String.fromCharCode(v.getUint8(p), v.getUint8(p + 1), v.getUint8(p + 2), v.getUint8(p + 3));
    const boxes = (start, end) => {
      const out = [];
      for (let p = start; p + 8 <= end;) {
        let size = v.getUint32(p), header = 8;
        if (size === 1) { size = v.getUint32(p + 8) * 4294967296 + v.getUint32(p + 12); header = 16; }
        else if (size === 0) size = end - p;
        if (size < header) break;
        out.push({type:type(p + 4), body:p + header, end:Math.min(p + size, end)});
        p += size;
      }
      return out;
    };
    const meta = boxes(0, v.byteLength).find(box => box.type === 'meta');
    if (!meta) return null;
    const children = boxes(meta.body + 4, meta.end);
    const iinf = children.find(box => box.type === 'iinf'), iloc = children.find(box => box.type === 'iloc');
    if (!iinf || !iloc) return null;
    const iinfVersion = v.getUint8(iinf.body);
    let exifId = null;
    for (const infe of boxes(iinf.body + 4 + (iinfVersion === 0 ? 2 : 4), iinf.end)) {
      if (infe.type !== 'infe') continue;
      const version = v.getUint8(infe.body);
      if (version < 2) continue;
      const id = version === 2 ? v.getUint16(infe.body + 4) : v.getUint32(infe.body + 4);
      if (type(infe.body + 4 + (version === 2 ? 2 : 4) + 2) === 'Exif') { exifId = id; break; }
    }
    if (exifId == null) return null;
    let p = iloc.body;
    const version = v.getUint8(p); p += 4;
    const sizes = v.getUint16(p); p += 2;
    const offsetSize = sizes >> 12, lengthSize = (sizes >> 8) & 15, baseSize = (sizes >> 4) & 15, indexSize = version ? sizes & 15 : 0;
    const read = n => { let value = 0; for (let i = 0; i < n; i++) value = value * 256 + v.getUint8(p + i); p += n; return value; };
    const count = version < 2 ? read(2) : read(4);
    for (let i = 0; i < count; i++) {
      const id = version < 2 ? read(2) : read(4);
      const method = version ? read(2) & 15 : 0;
      read(2);
      const base = read(baseSize), extents = read(2);
      let first = null;
      for (let e = 0; e < extents; e++) { read(indexSize); const offset = read(offsetSize), length = read(lengthSize); first ||= {offset:base + offset, length}; }
      if (id === exifId) return method === 0 && first ? first : null;
    }
    return null;
  }
  async function readPhotoExifDate(file) {
    try {
      const head = await file.slice(0, 1024 * 1024).arrayBuffer();
      if (!isHeif(file)) return readExifDate(head);
      const location = heifExifLocation(new DataView(head));
      if (!location || !location.length || location.length > 4 * 1024 * 1024) return null;
      const exif = new DataView(await file.slice(location.offset, location.offset + location.length).arrayBuffer());
      const tiff = 4 + exif.getUint32(0);
      return tiff + 8 <= exif.byteLength ? exifTiffDate(exif, tiff) : null;
    } catch (_) { return null; }
  }
  let heicLoader = null;
  function loadHeicDecoder() {
    heicLoader ||= new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = '/static/vendor/heic2any/heic2any.min.js';
      script.onload = () => window.heic2any ? resolve(window.heic2any) : reject(new Error('HEIC 解码器加载失败'));
      script.onerror = () => { heicLoader = null; reject(new Error('HEIC 解码器加载失败，请检查网络')); };
      document.head.append(script);
    });
    return heicLoader;
  }
  async function decodableUrl(file) {
    // Safari 可直接解码 HEIC；其他浏览器转为 JPEG 后用于缩略图和绘制水印。
    const url = URL.createObjectURL(file);
    if (!isHeif(file)) return url;
    try { const probe = new Image(); probe.src = url; await probe.decode(); return url; }
    catch (_) { URL.revokeObjectURL(url); }
    const heic2any = await loadHeicDecoder();
    const converted = await heic2any({blob:file, toType:'image/jpeg', quality:0.92});
    return URL.createObjectURL(Array.isArray(converted) ? converted[0] : converted);
  }
  function clearWatermarkItems() {
    for (const item of wmItems) URL.revokeObjectURL(item.url);
    wmItems = [];
    $('wmAdjust').value = '';
    $('wmProgress').hidden = true;
    renderWatermarkPanel();
  }
  async function stageWatermarkFiles(files) {
    clearWatermarkItems();
    setFieldText('photoProcessStatus', `正在读取 ${files.length} 张照片的 EXIF 拍摄时间…`);
    const items = [];
    let index = 0;
    for (const file of files) {
      index++;
      const exif = await readPhotoExifDate(file);
      let url;
      try {
        if (isHeif(file)) setFieldText('photoProcessStatus', `正在转换 HEIC 照片 ${index}/${files.length}…`);
        url = await decodableUrl(file);
      } catch (error) { notice(`照片 ${file.name || index} 无法读取：${error.message}`,true); continue; }
      items.push({id:key(), file, exif, url, state:'pending'});
    }
    items.sort((a, b) => (a.exif ? a.exif.getTime() : Infinity) - (b.exif ? b.exif.getTime() : Infinity));
    wmItems = items;
    const base = wmBase();
    $('wmAdjust').value = base ? localInput(base) : localInput(new Date());
    setFieldText('photoProcessStatus', `已选择 ${items.length} 张照片，请确认水印时间后上传。`);
    renderWatermarkPanel();
  }
  const wmBase = () => wmItems.find(item => item.exif)?.exif || null;
  const wmManual = () => wmItems.length === 1 && !wmItems[0].exif;
  function wmOffsetMs() {
    const base = wmBase(), adjusted = new Date($('wmAdjust').value);
    if (!base || Number.isNaN(adjusted.getTime())) return 0;
    const baseMinute = new Date(base); baseMinute.setSeconds(0, 0);
    return adjusted.getTime() - baseMinute.getTime();
  }
  function offsetText(ms) {
    if (!ms) return '时间不调整';
    const minutes = Math.round(Math.abs(ms) / 60000);
    return `整体${ms < 0 ? '提前' : '推后'} ${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分`;
  }
  function renderWatermarkPanel() {
    $('wmPanel').hidden = !uploadWatermark || !wmItems.length;
    if ($('wmPanel').hidden) return;
    const base = wmBase(), manual = wmManual(), offset = wmOffsetMs();
    const missing = manual ? 0 : wmItems.filter(item => !item.exif).length;
    setFieldText('wmCount', `· 已选 ${wmItems.length} 张`);
    setFieldText('wmBaseLabel', manual ? '该照片没有 EXIF 拍摄时间' : '基准照片（最早 EXIF 拍摄时间）');
    setFieldText('wmBaseTime', base ? localText(base) : '请手动输入水印时间');
    setFieldText('wmAdjustLabel', manual ? '水印时间' : '调整为');
    $('wmAdjust').disabled = wmBusy || (!base && !manual);
    $('wmOffset').parentElement.hidden = manual || !base;
    setFieldText('wmOffset', offsetText(offset));
    const grid = $('wmGrid'); grid.replaceChildren();
    wmItems.forEach((item, index) => {
      const card = document.createElement('div');
      card.className = 'wm-thumb' + (!item.exif && !manual ? ' no-exif' : '');
      card.dataset.state = item.state;
      const img = document.createElement('img'); img.src = item.url; img.alt = item.file.name || ''; img.loading = 'lazy';
      card.append(img);
      if (index === 0 && base && item.exif) card.append(textNode('span', '基准', 'wm-tag'));
      if (item.state !== 'pending') card.append(textNode('span', item.state === 'done' ? '✓' : item.state === 'error' ? '!' : '…', 'wm-state'));
      const meta = document.createElement('div'); meta.className = 'wm-meta';
      if (item.exif) {
        meta.append(textNode('span','原始 '), textNode('s', shortText(item.exif)), textNode('span',' → '), textNode('b', shortText(new Date(item.exif.getTime() + offset))));
      } else if (manual) {
        const value = new Date($('wmAdjust').value);
        meta.append(textNode('span','无 EXIF · 水印 '), textNode('b', Number.isNaN(value.getTime()) ? '-' : shortText(value)));
      } else {
        meta.append(textNode('span','⚠ 无 EXIF 时间'));
        const remove = textNode('button','剔除','wm-remove'); remove.type = 'button'; remove.disabled = wmBusy;
        remove.addEventListener('click', () => { URL.revokeObjectURL(item.url); wmItems = wmItems.filter(other => other !== item); if (!wmItems.length) clearWatermarkItems(); else renderWatermarkPanel(); });
        meta.append(remove);
      }
      card.append(meta); grid.append(card);
    });
    $('wmWarn').hidden = !missing;
    if (missing) setFieldText('wmWarn', `还有 ${missing} 张照片缺少 EXIF 时间，请先剔除`);
    const ready = wmItems.length - missing;
    const validTime = !Number.isNaN(new Date($('wmAdjust').value).getTime());
    $('wmUpload').disabled = wmBusy || Boolean(missing) || !ready || !validTime;
    setFieldText('wmUpload', wmBusy ? '上传中，请勿关闭页面' : `上传 ${ready} 张并生成水印`);
  }
  function setWatermarkProgress(text, done, total) {
    $('wmProgress').hidden = false;
    setFieldText('wmProgressText', text);
    setFieldText('wmProgressCount', total ? `${done} / ${total}` : '');
    $('wmBar').style.width = total ? `${Math.round(done / total * 100)}%` : '100%';
  }
  async function uploadWatermarkItems() {
    if (wmBusy || taking || processingFiles || syncing) return;
    if (!timeAuthorized) { notice('请先验证水印时间调整密码。',true); return; }
    if (!UPLOAD_TYPES.includes(batch?.type)) { notice('请先选择照片类型。',true); return; }
    const manual = wmManual();
    if (!manual && wmItems.some(item => !item.exif)) { notice('还有照片缺少 EXIF 时间，请先剔除。',true); return; }
    const adjusted = new Date($('wmAdjust').value);
    if (Number.isNaN(adjusted.getTime())) { notice('请选择有效的水印时间。',true); $('wmAdjust').focus(); return; }
    if (batch.type === 'equipment' && (!requireDeviceFields() || (!deviceSession && !confirmDevice()))) return;
    const selected = chosenOrder();
    if (!selected) { notice('请先在上方选择工单。',true); return; }
    const items = wmItems.slice(), offset = manual ? 0 : wmOffsetMs();
    wmBusy = true; taking = true; processingFiles = true; processingTotal = items.length; processingDone = 0;
    refreshUploadControls(); renderWatermarkPanel();
    let saved = 0;
    try {
      setWatermarkProgress('正在准备照片…', 0, items.length);
      const baseContext = await makeContext('file', {order:{...selected}, userId:profile.user.id, watermarkSource:'system'});
      if (baseContext) baseContext.watermark_source = 'system';
      for (const item of baseContext ? items : []) {
        item.state = 'processing'; renderWatermarkPanel();
        setWatermarkProgress('正在生成水印…', processingDone, items.length);
        try {
          const shot = manual ? new Date() : item.exif;
          const watermark = manual ? new Date(adjusted.getTime() + Math.floor(Math.random() * 60) * 1000) : new Date(item.exif.getTime() + offset);
          const context = {...baseContext, client_id:key(), captured_at:shot.toISOString(), watermark_at:watermark.toISOString(),
            filename_time:item.exif ? photoFilenameTime(item.exif) : '',
            original_filename:item.file.name || '',
            watermark_offset_minutes:Math.round(offset / 60000)};
          const image = new Image(); image.src = item.url; await image.decode();
          await keepCapture(image, context);
          item.state = 'done'; saved++;
        } catch (error) { item.state = 'error'; notice(`照片 ${item.file.name || processingDone + 1} 未保存：${error.message}。`,true); }
        processingDone++;
        renderWatermarkPanel();
      }
      if (saved) setWatermarkProgress('已生成水印，正在上传…', saved, items.length);
    } catch (error) {
      notice('照片未保存：'+error.message+'。请保留原照片后重试。',true);
    } finally {
      taking = false; processingFiles = false; processingTotal = 0; processingDone = 0;
    }
    try {
      if (saved) {
        await completeBatch();
        const remaining = batch ? (await queued(batch.id)).length : 0;
        if (remaining) setWatermarkProgress(`已上传 ${saved - remaining} 张，${remaining} 张待重试`, saved - remaining, saved);
        else $('wmProgress').hidden = true;
      }
    } finally {
      wmBusy = false;
      // 已保存为草稿的照片不再留在面板中，避免重复生成；未上传的草稿用「重试上传」继续。
      for (const item of items) if (item.state === 'done') URL.revokeObjectURL(item.url);
      wmItems = wmItems.filter(item => item.state !== 'done');
      for (const item of wmItems) item.state = 'pending';
      if (!wmItems.length) $('wmProgress').hidden = true;
      refreshUploadControls(); renderWatermarkPanel(); await renderQueue();
    }
  }
  async function makeContext(source, lockedSelection = null, actual = new Date()) {
    const resolved = chosenOrder();
    if (!identityReady || !profile?.can_capture || !resolved) throw new Error('请先在上方选择工单。');
    const selected = lockedSelection?.order || cameraSelection?.order || {...resolved};
    const afterWork = batch?.type === 'equipment' && activeRepair?.repair_phase === 'after' ? $('repairWork').value.trim() : '';
    if (source === 'file' && lockedSelection?.watermarkSource === 'original') {
      if (!batch || lockedSelection.userId !== profile.user.id) throw new Error('照片功能尚未准备好，请稍后重试。');
      if (!UPLOAD_TYPES.includes(batch.type)) throw new Error('请先选择照片类型。');
      const originalDevice = batch.type === 'equipment' ? (deviceSession ? {...deviceSession} : null) : null;
      if (batch.type === 'equipment' && !originalDevice) throw new Error('请先确认设备信息。');
      const originalTech = profile.technicians?.find(person => String(person.id) === $('technicianSelect').value) || {id:profile.user.id, name:profile.user.name};
      const actual = new Date().toISOString();
      const timezoneName = $('timezoneName').value.trim() || 'UTC';
      new Intl.DateTimeFormat('en', {timeZone:timezoneName}).format();
      return {client_id:key(),user_id:profile.user.id,employee_name:originalTech.name,technician_user_id:originalTech.id,
        order_id:selected.id,order_number:selected.order_number,site_name:selected.client_name,site_address:selected.site_address,
        captured_at:actual,watermark_at:actual,batch_id:batch.id,photo_type:batch.type,timezone_name:timezoneName,
        latitude:0,longitude:0,accuracy:100000,location_verified:false,note:'',
        location_note:'原图已有水印，未检查拍摄位置。',source,error:'',
        ...(originalDevice ? {equipment_number:originalDevice.equipment_number,position_number:originalDevice.position_number,
        container_number:originalDevice.container_number,equipment_session:originalDevice.id,repair_phase:originalDevice.repair_phase || '',no_equipment_number:originalDevice.no_equipment_number} : {})};
    }
    if (!batch) batch = {id:key(), type:'equipment', actual_start:Date.now(), watermark_start:null, session_id:null};
    if (!batch.session_id) batch.session_id = batch.id;
    if (batch.type === 'general') throw new Error('请先选择进场、离场或自检照片。');
    // Freeze the shutter-time metadata before asynchronous location checks.
    const photoType = (source === 'camera' ? cameraSelection?.photoType : null) || batch.type, captureBatchId = batch.id;
    const device = activeRepair?.order_id === selected.id ? activeRepair : deviceSession;
    const captureDevice = device ? {...device} : null;
    const group = batch?.pending || {};
    const selectedId = selected.id, selectedUser = lockedSelection?.userId || cameraSelection?.userId || profile.user.id;
    const keepsOriginalWatermark = source === 'file' && lockedSelection?.watermarkSource === 'original';
    // Current phone location does not prove where an imported photo was taken:
    // every selected-file upload (keep original or generate watermark) skips the location check.
    const skipsLocation = source === 'file';
    if (!skipsLocation) {
      await locate();
      if (!(await checkLocation(true, selected))) return null;
    }
    if (!identityReady || profile?.user.id !== selectedUser) throw new Error('账号已改变，请重新拍照。');
    const timezoneName = $('timezoneName').value.trim() || 'UTC';
    new Intl.DateTimeFormat('en', {timeZone:timezoneName}).format();
    localStorage.setItem('field-timezone-' + profile.user.id, timezoneName);
    const watermark = captureWatermarkTime(actual, true);
    if (Number.isNaN(watermark.getTime())) throw new Error('请选择有效的水印开始时间。');
    const technician = profile.technicians.find(person => String(person.id) === $('technicianSelect').value);
    if (!technician) throw new Error('请选择施工员。');
    return {client_id:key(),service_step:activeServiceStep,user_id:profile.user.id,employee_name:technician.name,technician_user_id:technician.id,
      order_id:selected.id,order_number:selected.order_number,site_name:selected.client_name,site_address:selected.site_address,
      filename_time:source === 'camera' ? photoFilenameTime(actual) : '',
      captured_at:actual.toISOString(),watermark_at:watermark.toISOString(),batch_id:captureBatchId,photo_type:photoType,timezone_name:timezoneName,
      latitude:skipsLocation ? 0 : position.latitude,longitude:skipsLocation ? 0 : position.longitude,accuracy:skipsLocation ? 100000 : position.accuracy,
      location_verified:!skipsLocation,note:afterWork ? '' : $('photoNote').value.trim(),location_note:keepsOriginalWatermark ? '原图已有水印，未检查拍摄位置。' : skipsLocation ? '选图上传，未检查拍摄位置。' : locationNote,source,error:'',
      tags:tagsToStorage([...captureTags]),
      ...(photoType === 'equipment' ? {equipment_number:captureDevice?.equipment_number || group.equipment_number || $('equipmentNumber').value.trim(),
      equipment_model:captureDevice?.equipment_model || group.equipment_model || $('equipmentModel').value.trim(), position_number:captureDevice?.position_number || group.position_number || $('positionNumber').value.trim(),
      container_number:captureDevice?.container_number || group.container_number || $('containerNumber').value.trim(), fault_note:group.fault || captureDevice?.fault || $('repairFault').value.trim() || '',
      equipment_session:captureDevice?.id || captureBatchId, repair_phase:captureDevice?.repair_phase || '',
      work_content:afterWork,
      no_equipment_number:captureDevice ? !!captureDevice.no_equipment_number : !group.equipment_number} : {})};
  }
  async function processedPhoto(source, context) {
    const width = source.videoWidth || source.naturalWidth || source.width;
    const height = source.videoHeight || source.naturalHeight || source.height;
    if (!width || !height) throw new Error('相机尚未准备好，请重试。');
    const scale = Math.min(1,1800/Math.max(width,height));
    const canvas = document.createElement('canvas'); canvas.width = Math.round(width*scale); canvas.height = Math.round(height*scale);
    const ctx = canvas.getContext('2d'); ctx.drawImage(source,0,0,canvas.width,canvas.height);
    if (context.watermark_source !== 'original') await window.PrasinosWatermark.draw(ctx,canvas.width,canvas.height,context);
    return new Promise((resolve,reject) => canvas.toBlob(blob => blob ? resolve(blob):reject(new Error('照片压缩失败')),'image/jpeg',.82));
  }
  async function keepCapture(source, context) {
    if (!context || context.user_id !== profile?.user.id || !identityReady) throw new Error('账号已改变，请重新拍照。');
    const stripSession = cameraStripSession;
    const photo = {...context,blob:await processedPhoto(source,context)};
    if (context.watermark_source !== 'original') {
      photo.original_blob = await processedPhoto(source,{...context,watermark_source:'original'});
    }
    // Do not report success or clear the capture until the IDB transaction commits.
    await storePhoto(photo);
    if (stripSession && stripSession === cameraStripSession && photo.source === 'camera' && photo.batch_id === stripSession.batchId) stripSession.ids.add(photo.client_id);
    await renderQueue();
  }
  async function keepOriginalFile(file, context) {
    if (!context || context.user_id !== profile?.user.id || !identityReady) throw new Error('账号已改变，请重新选择照片。');
    const bytes = await file.arrayBuffer();
    if (!bytes.byteLength || bytes.byteLength !== file.size) throw new Error('无法完整读取照片，请从相册重新选择');
    const photo = {...context, blob:new Blob([bytes], {type:file.type || 'application/octet-stream'}), original_filename:file.name || '', content_type:file.type || 'application/octet-stream'};
    await storePhoto(photo);
    await renderQueue();
  }
  function ensureGroupPending() {
    if (!batch.pending) batch.pending = {equipment_number:'', equipment_model:'', container_number:'', position_number:'', fault:'', sources:{}};
    return batch.pending;
  }
  const ROLE_PHOTO_TYPE = {arrival:'arrival', departure:'departure', safety:'safety', nameplate:'equipment', container:'equipment', position:'equipment', controller:'equipment', other:'equipment', none:'equipment'};
  const ROLE_LABEL = {arrival:'进场', departure:'离场', safety:'自检', nameplate:'铭牌', container:'集装箱号', position:'位置号', controller:'手操器', other:'其他设备', none:'其他设备'};
  const RECOGNIZE_ROLES = new Set(['nameplate', 'container', 'position', 'controller']);
  function ensureSession() {
    if (!batch) batch = {id:key(), type:'equipment', actual_start:Date.now(), watermark_start:null};
    if (!batch.session_id) batch.session_id = batch.id;
    return batch;
  }
  function roleToPhotoType(role) { return ROLE_PHOTO_TYPE[role] || 'equipment'; }
  function applyPhotoRole(photo, role) {
    const session = ensureSession();
    photo.photo_role = role === 'none' ? 'other' : role;
    photo.photo_type = roleToPhotoType(photo.photo_role);
    photo.capture_session = session.session_id;
    photo.batch_id = session.session_id + ':' + photo.photo_type;
    session.type = photo.photo_type;
    // 类型在拍照前由顶部分段按钮决定，这里只负责同步界面：非设备类型隐藏设备信息区。
    $('deviceSession').hidden = session.type !== 'equipment';
    setKindChoiceActive(session.type);
  }

  let tagDialogResolve = null, tagSelected = new Set(), tagPhoto = null;
  // 批次级标签：拍照前在取景框选好，随每张照片写入 tags 与水印，拍完不再弹窗。
  let captureTags = new Set();
  const activeAccountTags = () => accountTags.filter(tag => tag.active !== false);
  function renderCameraTags() {
    const bar = $('cameraTagBar'); if (!bar) return;
    const show = batch?.type === 'equipment';
    bar.hidden = !show;
    const list = $('cameraTagChips'); list.replaceChildren();
    const labels = [...new Set([...activeAccountTags().map(tag => tag.label), ...captureTags])];
    labels.forEach(label => {
      const selected = captureTags.has(label);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tag-chip' + (selected ? ' selected' : '');
      btn.setAttribute('aria-pressed', String(selected));
      btn.textContent = label;
      btn.addEventListener('click', () => toggleCameraTag(label));
      list.append(btn);
    });
    const newBtn = document.createElement('button');
    newBtn.type = 'button';
    newBtn.className = 'tag-chip tag-new-btn';
    newBtn.textContent = fieldText('＋ 新标签');
    newBtn.addEventListener('click', () => {
      const inputRow = $('cameraTagInputRow'); if (!inputRow) return;
      inputRow.hidden = !inputRow.hidden;
      if (!inputRow.hidden) $('cameraTagInput').focus();
    });
    list.append(newBtn);
    $('cameraTagCount').textContent = fieldText(`标签 ${captureTags.size}/${PHOTO_TAG_MAX}`);
    renderPreviewWatermark();
  }
  function toggleCameraTag(label) {
    if (captureTags.has(label)) captureTags.delete(label);
    else {
      if (captureTags.size >= PHOTO_TAG_MAX) { notice(`最多 ${PHOTO_TAG_MAX} 个标签`, true); return; }
      captureTags.add(label);
    }
    renderCameraTags();
  }
  function renderTagChips() {
    const list = $('tagChipList'); list.replaceChildren();
    activeAccountTags().forEach(tag => {
      const label = tag.label;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tag-chip' + (tagSelected.has(label) ? ' selected' : '');
      btn.textContent = label;
      btn.addEventListener('click', () => toggleTag(label));
      list.append(btn);
    });
    if (!activeAccountTags().length && !tagSelected.size) {
      list.append(textNode('p', '还没有标签，请到「我的 → 照片标签」里添加。', 'muted'));
    }
    $('tagCount').textContent = fieldText(`已选 ${tagSelected.size}/${PHOTO_TAG_MAX}`);
  }
  function toggleTag(label) {
    if (tagSelected.has(label)) tagSelected.delete(label);
    else {
      if (tagSelected.size >= PHOTO_TAG_MAX) { notice(`最多 ${PHOTO_TAG_MAX} 个标签`, true); return; }
      tagSelected.add(label);
    }
    renderTagChips();
  }
  // 标签的新增只在「我的 → 照片标签」里做，拍照流程只负责选择已有标签。
  async function addManagedTag() {
    const input = $('manageTagInput'); if (!input) return;
    const label = input.value.trim().slice(0, PHOTO_TAG_LABEL_LIMIT);
    if (!label) return;
    if (accountTags.some(tag => tag.active !== false && tag.label === label)) {
      notice('已经有这个标签了。', true); input.value = ''; return;
    }
    const ok = await persistAccountTags({label});
    if (!ok) { notice('新增标签失败，请检查网络后重试。', true); return; }
    input.value = '';
    renderManageTags();
    renderCameraTags();
  }
  async function addCameraTag() {
    const input = $('cameraTagInput'); if (!input) return;
    const label = input.value.trim().slice(0, PHOTO_TAG_LABEL_LIMIT);
    if (!label) return;
    if (!captureTags.has(label) && captureTags.size >= PHOTO_TAG_MAX) { notice(`最多 ${PHOTO_TAG_MAX} 个标签`, true); return; }
    if (!accountTags.some(tag => tag.active !== false && tag.label === label)) {
      const ok = await persistAccountTags({label});
      if (!ok) { notice('新增标签失败，请检查网络后重试。', true); return; }
    }
    captureTags.add(label);
    input.value = '';
    const inputRow = $('cameraTagInputRow'); if (inputRow) inputRow.hidden = true;
    renderCameraTags();
    renderManageTags();
  }
  function openTagDialog(photo) {
    tagPhoto = photo;
    tagSelected = new Set(tagsFromStorage(photo.tags));
    renderTagChips();
    return new Promise(resolve => { tagDialogResolve = resolve; $('tagDialog').showModal(); });
  }
  function closeTagDialog(confirm) {
    $('tagDialog').close();
    const resolve = tagDialogResolve; tagDialogResolve = null;
    if (confirm && tagPhoto) tagPhoto.tags = tagsToStorage([...tagSelected]);
    resolve?.();
  }
  function renderManageTags() {
    const active = accountTags.filter(tag => tag.active !== false);
    const act = $('manageActiveTags'); act.replaceChildren();
    active.forEach(tag => {
      const row = document.createElement('div'); row.className = 'tag-manage-row';
      const label = document.createElement('span'); label.textContent = tag.label;
      const tagAction = (className, name, icon) => {
        const button = document.createElement('button');
        button.type = 'button'; button.className = className;
        button.title = fieldText(name); button.setAttribute('aria-label', fieldText(name));
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('viewBox', '0 0 24 24');
        const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
        use.setAttribute('href', '#' + icon); svg.append(use); button.append(svg);
        return button;
      };
      const edit = tagAction('tag-edit', '编辑', 'field-edit-icon');
      const rm = tagAction('tag-delete', '删除标签', 'field-delete-icon');
      let input = null, committing = false;
      const exit = () => { if (input) { input.replaceWith(label); input = null; } };
      const commit = async () => {
        if (committing || !input) return;
        const value = input.value.trim();
        if (!value || value === tag.label) { exit(); return; }
        committing = true;
        const ok = await renameAccountTag(tag.id, value);
        committing = false;
        if (ok) renderManageTags(); else { notice('改名失败，标签未改动。', true); exit(); }
      };
      const enterEdit = () => {
        if (input) return;
        input = document.createElement('input'); input.className = 'tag-rename-input'; input.value = tag.label; input.maxLength = 20;
        label.replaceWith(input); input.focus(); input.select();
        input.addEventListener('keydown', e => { if (e.key === 'Enter') commit(); else if (e.key === 'Escape') exit(); });
        input.addEventListener('blur', commit);
      };
      edit.addEventListener('click', enterEdit);
      rm.addEventListener('click', async () => {
        if (!window.confirm(fieldText('删除标签「') + tag.label + fieldText('」？历史照片上已打的标签不会改动。'))) return;
        await closeAccountTag(tag.id); renderManageTags();
      });
      row.append(label, edit, rm); act.append(row);
    });
    act.hidden = !active.length;
    const emptyHint = $('manageTagsEmpty'); if (emptyHint) emptyHint.hidden = !!active.length;
    const clo = $('manageClosedTags'); if (clo) { clo.replaceChildren(); clo.hidden = true; }
  }
  async function blobImage(blob) {
    const url = URL.createObjectURL(blob);
    const image = new Image();
    image.src = url;
    await image.decode();
    return {image, url};
  }
  async function captureRawAndClassify(source, context) {
    const raw = await processedPhoto(source, {...context, watermark_source:'original'});
    // Stamp a preview immediately so a freshly shot photo already shows its watermark.
    // The raw original is kept and redrawn on group confirmation, once the batch fields
    // and watermark time are final.
    let stamped;
    try { stamped = await processedPhoto(source, {...context, watermark_source:'system'}); }
    catch (_) { stamped = raw; }
    // 沿用拍照前在顶部选定的类型，拍完不再弹出“这张照片是什么”二次选择；
    // 普通设备照片沿用当前设备和拍摄阶段，铭牌通过独立识别入口采集。
    const role = ['arrival', 'departure', 'safety'].includes(context.photo_type)
      ? context.photo_type : context.photo_role === 'device_info' ? 'device_info' : 'other';
    const photo = {...context, blob:stamped, original_blob:raw, awaiting_watermark:stamped === raw, watermark_source:'system', photo_role:role, recognition_status:''};
    applyPhotoRole(photo, role);
    await storePhoto(photo);
    if (cameraStripSession && photo.source === 'camera' && photo.batch_id === cameraStripSession.batchId) cameraStripSession.ids.add(photo.client_id);
    await renderQueue();
    if (!RECOGNIZE_ROLES.has(photo.photo_role)) {
      photo.recognition_status = 'skipped';
      await storePhoto(photo);
      return;
    }
    if (!navigator.onLine) {
      photo.recognition_status = 'offline';
      await storePhoto(photo);
      notice('已记下照片类型，联网后会自动识别。');
      return;
    }
    await runRoleRecognition(photo);
  }
  async function runRoleRecognition(photo) {
    if (ocrBusy) return;
    const raw = photo.original_blob || photo.blob;
    const preview = URL.createObjectURL(raw);
    const kind = photo.photo_role === 'controller' ? 'fault' : photo.photo_role;
    showRecognizeProgress(kind, preview);
    recognizeAbort = new AbortController();
    ocrBusy = true;
    try {
      const drawn = await uprightDrawable(raw);
      const data = new FormData();
      data.append('photo', drawn.blob, 'photo.jpg');
      const mode = {container:'container', position:'position', controller:'controller_fault'}[photo.photo_role] || '';
      if (mode) data.append('mode', mode);
      const response = await requestAPI('/api/field/recognize-equipment', {method:'POST', headers:{'X-Field-Token':profile.csrf}, body:data, signal:recognizeAbort.signal});
      const result = await response.json().catch(() => ({}));
      if (recognizeCancelled) return;
      if (photo.photo_role === 'controller') showControllerVisionIssue(result);
      if (!response.ok) throw new Error(result.error || '识别失败');
      const pending = ensureGroupPending();
      pending.sources[photo.photo_role] = photo.client_id;
      if (photo.photo_role === 'nameplate') {
        pending.equipment_number = result.candidates?.[0] || pending.equipment_number;
        pending.equipment_model = result.equipment_model || pending.equipment_model;
        photo.recognized_number = pending.equipment_number;
        photo.recognized_model = pending.equipment_model;
        $('recognizedNumber').textContent = pending.equipment_number;
        $('recognizedModel').textContent = pending.equipment_model;
        applyRecognizedDevice(pending.equipment_number, pending.equipment_model);
        showPendingNameplate(raw, {saveDraft:false});
        $('nameplateStatus').textContent = fieldText('识别完成，请确认。');
        $('nameplatePending').hidden = false;
        $('nameplatePendingConfirm').hidden = false;
        hideRecognizeProgress();
        openRecognitionPage();
      } else if (photo.photo_role === 'container') {
        pending.container_number = result.container_number || '';
        photo.recognized_container = pending.container_number;
        photo.container_number = pending.container_number;
        if (!pending.container_number) photo.position_number = photo.recognized_position || '';
        hideRecognizeProgress();
        notice(result.check_digit_ok ? '集装箱号已读出，保存前请再确认。' : '集装箱号校验位不一致，保存前请核对。', !result.check_digit_ok);
      } else if (photo.photo_role === 'position') {
        pending.position_number = result.position_number || '';
        photo.recognized_position = pending.position_number;
        hideRecognizeProgress();
        notice(pending.position_number ? '位置号已读出，保存前请再确认。' : '没有读到位置号，可以保存时手工填写。', !pending.position_number);
      } else if (photo.photo_role === 'controller') {
        appendFaultRecognition(photo, result.fault_text);
        hideRecognizeProgress();
        if (!pending.fault) notice('没有读到屏幕文字，可以保存时手工填写。', true);
        else if (result.source === 'ocr') notice('这次是本地 OCR 读的，屏幕文字可能不准。在“系统设置 → 大模型”里给“现场手操器故障识别”选一个支持视觉的模型后会自动改用它。', true);
        else notice('故障文字已读出，保存前请再确认。');
      }
      photo.recognition_status = 'done';
      await storePhoto(photo);
      URL.revokeObjectURL(drawn.url);
    } catch (error) {
      photo.recognition_status = navigator.onLine ? 'failed' : 'offline';
      await storePhoto(photo);
      recognitionFailure(error);
    } finally { URL.revokeObjectURL(preview); ocrBusy = false; }
  }
  function unionGroupFields(photos) {
    const fields = {equipment_number:'', equipment_model:'', container_number:'', position_number:'', fault:'', sources:{}};
    for (const photo of photos || []) {
      const role = photo.photo_role || '';
      const number = photo.recognized_number || (role === 'nameplate' ? photo.equipment_number : '') || '';
      const model = photo.recognized_model || (role === 'nameplate' ? (photo.photo_model || photo.equipment_model) : '') || '';
      const container = photo.recognized_container || (role === 'container' ? photo.container_number : '') || '';
      const position = photo.recognized_position || (role === 'position' ? photo.position_number : '') || '';
      const fault = photo.recognized_fault || (role === 'controller' ? photo.fault_note : '') || '';
      if (number) { fields.equipment_number = number; fields.sources.nameplate = photo.client_id || photo.id; }
      if (model) fields.equipment_model = model;
      if (container) { fields.container_number = container; fields.sources.container = photo.client_id || photo.id; }
      if (position) { fields.position_number = position; fields.sources.position = photo.client_id || photo.id; }
      if (fault) { fields.fault = fault; fields.sources.controller = photo.client_id || photo.id; }
      // A container photo must not own the position. If 62-S1 was stored there, offer it as the position.
      if (role === 'container' && !container && photo.position_number && !/^[A-Z]{4}\d{7}$/.test(String(photo.position_number).toUpperCase()) && !fields.position_number) {
        fields.position_number = photo.position_number;
      }
      if (!role) {
        if (!fields.equipment_number && photo.equipment_number) fields.equipment_number = photo.equipment_number;
        if (!fields.equipment_model && (photo.photo_model || photo.equipment_model)) fields.equipment_model = photo.photo_model || photo.equipment_model;
        if (!fields.container_number && photo.container_number) fields.container_number = photo.container_number;
        if (!fields.position_number && photo.position_number) fields.position_number = photo.position_number;
        if (!fields.fault && photo.fault_note) fields.fault = photo.fault_note;
      }
    }
    return fields;
  }
  function groupFieldsFrom(photos, inheritTyped = true) {
    const fields = unionGroupFields(photos);
    // Values already entered on the capture screen must not come back blank.
    const pending = (batch && batch.pending) || {};
    const typed = inheritTyped ? {
      equipment_number: ($('noEquipmentNumber')?.checked ? '' : ($('equipmentNumber')?.value || '')).trim(),
      equipment_model: ($('equipmentModel')?.value || '').trim(),
      container_number: ($('containerNumber')?.value || '').trim(),
      position_number: ($('positionNumber')?.value || '').trim(),
      fault: ($('repairFault')?.value || '').trim(),
    } : {};
    for (const key of Object.keys(typed)) {
      if (fields[key]) continue;
      fields[key] = pending[key] || typed[key];
    }
    if (batch) batch.pending = fields;
    return fields;
  }
  function showGroupConfirm(photos, {inheritTyped = true, closingRepair = false} = {}) {
    const fields = groupFieldsFrom(photos, inheritTyped);
    if (closingRepair) fields.fault = $('repairFault').value.trim();
    const specs = [
      ['equipment_number', '设备编号', 'nameplate'],
      ['equipment_model', '设备型号', 'nameplate'],
      ['container_number', '集装箱号', 'container'],
      ['position_number', '位置号', 'position'],
      ['fault', '故障信息', 'controller']
    ];
    const root = $('groupConfirmFields');
    root.replaceChildren();
    $('confirmGroupSave').textContent = fieldText(closingRepair ? '确认结案并上传' : '确认并保存');
    if (closingRepair) {
      const summary = document.createElement('div');
      summary.append(rawNode('p', fieldText('故障现象及处理：') + $('repairWork').value),
        rawNode('p', fieldText('复测结果或待处理事项：') + $('repairResult').value));
      for (const [phase, label] of [['', '设备信息照片'], ['before', '初始状态'], ['after', '处置结果']]) {
        const section = document.createElement('section');
        section.append(textNode('strong', label));
        for (const photo of photos.filter(item => phase ? item.repair_phase === phase : isDeviceInfoPhoto(item))) {
          const thumb = document.createElement('button');
          thumb.type = 'button';
          const image = new Image();
          const url = URL.createObjectURL(photo.blob);
          image.src = url;
          image.alt = label + '照片';
          $('groupConfirmDialog').addEventListener('close', () => URL.revokeObjectURL(url), {once:true});
          thumb.append(image);
          thumb.addEventListener('click', () => openDraft(photo, true));
          section.append(thumb);
        }
        summary.append(section);
      }
      root.append(summary);
    }
    for (const [key, label, role] of specs) {
      const source = photos.find(photo => photo.client_id === fields.sources[role]) || photos.find(photo => photo.photo_role === role);
      const row = document.createElement('label');
      row.className = 'group-field';
      const title = document.createElement('span');
      title.textContent = fieldText(label);
      const input = document.createElement(key === 'fault' ? 'textarea' : 'input');
      input.value = fields[key] || '';
      input.addEventListener('input', () => {
        fields[key] = input.value;
        // 现场集装箱号/位置号为“数字-序号”“字母数字-序号”格式，不套用 ISO 6346（4字母+7数字）红框；
        // 仅设备编号保留 13 位字母数字格式提示。
        const bad = (key === 'equipment_number' && input.value && !/^[A-Za-z0-9]{13}$/.test(input.value));
        input.classList.toggle('invalid-field', bad);
      });
      input.dispatchEvent(new Event('input'));
      row.append(title, input);
      if (source) {
        const thumb = document.createElement('img');
        thumb.alt = label;
        thumb.src = URL.createObjectURL(source.original_blob || source.blob);
        row.append(thumb);
        const again = document.createElement('button');
        again.type = 'button';
        again.textContent = fieldText('用这张再识别');
        again.addEventListener('click', () => runRoleRecognition({...source, photo_role: role}));
        const launch = document.createElement('span');
        launch.className = 'album-launch';
        const fresh = document.createElement('button');
        fresh.type = 'button';
        fresh.textContent = fieldText('换一张');
        const file = document.createElement('input');
        file.type = 'file';
        file.className = 'ios-file-input';
        file.accept = 'image/*,.heic,.heif,.avif';
        // No capture attribute: iPhone then offers 拍照 / 照片图库 instead of camera only.
        file.addEventListener('change', async () => {
          const [picked] = chosenFiles(file);
          if (!picked) return;
          source.original_blob = picked;
          source.photo_role = role;
          await runRoleRecognition(source);
          input.value = fields[key] || '';
          input.dispatchEvent(new Event('input'));
        });
        launch.append(fresh, file);
        row.append(again, launch);
      }
      root.append(row);
    }
    const earliest = photos.reduce((min, photo) => {
      const instant = new Date(photo.watermark_at || photo.captured_at);
      return !Number.isNaN(instant.getTime()) && instant < min ? instant : min;
    }, new Date(8640000000000000));
    const timeRow = document.createElement('label');
    timeRow.className = 'group-time';
    const timeTitle = document.createElement('span');
    timeTitle.textContent = fieldText('水印时间');
    const timeInput = document.createElement('input');
    timeInput.id = 'groupWatermarkTime';
    timeInput.type = 'datetime-local';
    timeInput.step = '60';
    if (earliest.getTime() < 8640000000000000) {
      const pad = n => String(n).padStart(2, '0');
      timeInput.value = `${earliest.getFullYear()}-${pad(earliest.getMonth()+1)}-${pad(earliest.getDate())}T${pad(earliest.getHours())}:${pad(earliest.getMinutes())}`;
    }
    timeInput.dataset.baseline = timeInput.value;
    const timeHint = document.createElement('small');
    timeHint.className = 'muted';
    timeHint.textContent = fieldText('默认是这组最早的拍摄或 EXIF 时间。改动后整组按同样的分钟差平移，并需要验证密码。');
    timeRow.append(timeTitle, timeInput, timeHint);
    root.append(timeRow);
    return new Promise(resolve => { groupConfirmResolve = resolve; $('groupConfirmDialog').showModal(); });
  }
  async function acceptGroupTime() {
    const input = $('groupWatermarkTime');
    if (!input || !batch?.pending) return true;
    // 时间框留空表示不调整整组水印时间，不应拦截结案/保存；仅填了值但解析失败才提示。
    if (!input.value) { batch.pending.watermark_start = ''; return true; }
    const chosen = new Date(input.value);
    if (Number.isNaN(chosen.getTime())) { notice('请选择有效的水印时间。', true); return false; }
    if (input.value === input.dataset.baseline) { batch.pending.watermark_start = ''; return true; }
    const allowed = await requestTimePassword();
    if (!allowed) return false;
    batch.pending.watermark_start = chosen.toISOString();
    return true;
  }
  async function applyGroupWatermark(photos, fields) {
    fields = fields || ensureGroupPending();
    if (fields.watermark_start) {
      const chosen = new Date(fields.watermark_start);
      const times = photos.map(photo => new Date(photo.watermark_at || photo.captured_at).getTime()).filter(time => !Number.isNaN(time));
      if (!Number.isNaN(chosen.getTime()) && times.length) {
        const earliest = new Date(Math.min(...times));
        const start = new Date(earliest); start.setSeconds(0, 0);
        const target = new Date(chosen); target.setSeconds(0, 0);
        const delta = target.getTime() - start.getTime();
        for (const photo of photos) {
          const base = new Date(photo.watermark_at || photo.captured_at).getTime();
          if (!Number.isNaN(base)) photo.watermark_at = new Date(base + delta).toISOString();
        }
      }
    }
    for (const photo of photos) {
      const optOut = photo.source === 'file' && photo.watermark_opt_out === true;
      photo.equipment_number = fields.equipment_number;
      photo.equipment_model = fields.equipment_model;
      photo.container_number = fields.container_number;
      photo.position_number = fields.position_number;
      photo.fault_note = isDeviceInfoPhoto(photo) || photo.repair_phase === 'after' ? '' : fields.fault;
      photo.work_content = !isDeviceInfoPhoto(photo) && photo.repair_phase === 'after' ? fields.work_content || '' : '';
      if (optOut) {
        photo.awaiting_watermark = false;
        photo.watermark_source = 'original';
        photo.watermark_opt_out = true;
        photo.blob = photo.original_blob || photo.blob;
        await storePhoto(photo);
        continue;
      }
      photo.watermark_opt_out = false;
      const raw = photo.original_blob || photo.blob;
      let loaded;
      try {
        loaded = await blobImage(raw);
        const context = {...photo, equipment_number:fields.equipment_number, equipment_model:fields.equipment_model,
          container_number:fields.container_number, position_number:fields.position_number, fault_note:photo.fault_note,
          photo_type_label:photoTypeLabel(photo.photo_type), watermark_source:'system'};
        photo.blob = await processedPhoto(loaded.image, context);
        photo.original_blob = raw;
        photo.awaiting_watermark = false;
        photo.watermark_source = 'system';
        await storePhoto(photo);
      } catch (error) {
        photo.awaiting_watermark = true;
        await storePhoto(photo);
      } finally { if (loaded) URL.revokeObjectURL(loaded.url); }
    }
  }
  $('recognizeDevice').addEventListener('click', () => { if (requireDeviceLocation()) openCamera(true); });
  $('takePhoto').addEventListener('click', async () => {
    if (document.body.classList.contains('recognition-mode')) {
      if (!document.body.classList.contains('controller-camera')) await recognizeDevice();
      return;
    }
    if (taking || switchingCamera || !stream) return;
    if (!requireDeviceFields()) return;
    taking = true; $('takePhoto').disabled = true;
    try { const context = await makeContext('camera'); if (context) await captureRawAndClassify($('viewfinder'), context.photo_type === 'equipment' && addingDevice() ? deviceInfoContext(context, 'device_info') : context); }
    catch (error) { notice('照片未保存：'+error.message,true); }
    finally { taking = false; $('takePhoto').disabled = false; await renderQueue(); }
  });
  $('photoFile').addEventListener('click', event => {
    const reject = message => { event.preventDefault(); captureContext = null; notice(message,true); };
    if (captureMode !== 'upload') { event.preventDefault(); return; }
    if (taking || !identityReady || !profile?.can_capture) { reject('照片功能尚未准备好，请稍后重试。'); return; }

    const selected = chosenOrder();
    if (!selected) { reject('请先在上方选择工单。'); $('orderSelect').focus(); return; }
    // This handler runs on the native file input itself. iPhone/PWA therefore
    // receives a direct trusted user gesture instead of a scripted input click.
    if (!UPLOAD_TYPES.includes(batch?.type)) { reject('请先选择照片类型：进场、离场、自检或设备。'); return; }
    if (wmBusy) { reject('正在上传，请稍候。'); return; }
    if (uploadWatermark && !timeAuthorized) { reject('请先验证水印时间调整密码。'); return; }
    captureContext = {order:{...selected}, userId:profile.user.id, watermarkSource:uploadWatermark ? 'system' : 'original'};
  });
  $('photoFile').addEventListener('change', async () => {
    const files = Array.from($('photoFile').files || []), selection = captureContext; captureContext = null;
    if (!files.length || !selection) return;
    if (selection.watermarkSource === 'system') { $('photoFile').value = ''; await stageWatermarkFiles(files); return; }
    taking = true; processingFiles = true; processingTotal = files.length; processingDone = 0;
    setFieldText('photoProcessStatus', selection.watermarkSource === 'original'
      ? `已跳过位置检查，正在准备处理 ${files.length} 张照片…`
      : `正在检查位置并准备处理 ${files.length} 张照片…`);
    await renderQueue();
    try {
      const baseContext = await makeContext('file', selection);
      if (!baseContext) return;
      baseContext.watermark_source = selection.watermarkSource;
      let saved = 0;
      for (const file of files) {
        setFieldText('photoProcessStatus', `正在处理第 ${processingDone + 1}/${processingTotal} 张：${file.name || '照片'}…`);
        const url = URL.createObjectURL(file);
        try {
          const context = {...baseContext, client_id:key(), captured_at:new Date().toISOString(),
            original_filename:file.name || ''};
          if (selection.watermarkSource === 'original') await keepOriginalFile(file,context);
          else { const image = new Image(); image.src = url; await image.decode(); await keepCapture(image,context); }
          saved++;
        } catch(error) { const message=`照片 ${file.name || processingDone + 1} 未保存：${error.message}。`; notice(message,true); setFieldText('photoProcessStatus', message); }
        finally { URL.revokeObjectURL(url); }
        processingDone++;
      }
      if (saved) { const message=`已保存 ${saved}/${files.length} 张本机草稿，请点击下方完成按钮上传。`; notice(message); setFieldText('photoProcessStatus', message); }
    }
    catch(error) { const message='照片未保存：'+error.message+'。请保留原照片后重试。'; notice(message,true); setFieldText('photoProcessStatus', message); }
    finally { taking = false; processingFiles = false; processingTotal = 0; processingDone = 0; $('photoFile').value = ''; await renderQueue(); }
  });
  $('photoFile').addEventListener('cancel', () => { captureContext = null; });
  function clearQueueViews() {
    clearRecentCaptures();
    queueRenderGeneration++;
    for (const view of queueViews.values()) URL.revokeObjectURL(view.url);
    queueViews.clear();
    $('queueList').replaceChildren();
  }
  // Only photos saved during this camera opening and in its locked batch belong here.
  const recentCaptureViews = new Map();
  function clearRecentCaptures() {
    for (const view of recentCaptureViews.values()) URL.revokeObjectURL(view.url);
    recentCaptureViews.clear();
    $('recentCaptures').replaceChildren();
    $('recentCaptures').hidden = true;
  }
  function renderRecentCaptures(photos) {
    const session = batch?.session_id;
    if (!session) { clearRecentCaptures(); return; }
    photos = photos.filter(photo => photo.capture_session === session || photo.batch_id === session || String(photo.batch_id || '').startsWith(session + ':'));
    const pending = new Map(photos.map(photo => [photo.client_id, photo]));
    for (const [id, view] of recentCaptureViews) {
      if (view.photo.user_id !== profile?.user.id || (!pending.has(id) && !view.uploaded)) {
        URL.revokeObjectURL(view.url); recentCaptureViews.delete(id);
      }
    }
    for (const photo of photos) {
      if (!recentCaptureViews.has(photo.client_id)) {
        recentCaptureViews.set(photo.client_id, {photo, url:URL.createObjectURL(photo.blob), uploaded:false});
      } else recentCaptureViews.get(photo.client_id).photo = photo;
    }
    const ordered = [...recentCaptureViews.entries()].sort((a,b) => a[1].photo.captured_at.localeCompare(b[1].photo.captured_at));
    const strip = $('recentCaptures'), previousLast = strip.lastElementChild?.dataset.photoId, previousScroll = strip.scrollLeft;
    strip.replaceChildren();
    const orderId = chosenOrder()?.id;
    for (const [id, view] of ordered) {
      if (String(view.photo.order_id) !== String(orderId)) continue;
      const button = document.createElement('button'); button.type = 'button';
      button.className = 'recent-capture'; button.dataset.photoId = id;
      const image = document.createElement('img'); image.src = view.url; image.alt = fieldText('照片预览');
      const status = textNode('span', ROLE_LABEL[view.photo.photo_role] || '未分类', 'role-badge');
      button.title = fieldText('查看照片');
      button.append(image, status);
      image.onerror = () => { image.hidden = true; };
      button.addEventListener('click', () => openDraft(view.photo, view.uploaded));
      strip.append(button);
    }
    strip.hidden = !strip.children.length;
    strip.scrollLeft = previousLast !== strip.lastElementChild?.dataset.photoId ? strip.scrollWidth : previousScroll;
  }
  const deviceInfoPreviewUrls = [];
  function inCurrentDeviceBatch(photo) {
    return batch && (photo.batch_id === batch.id || photo.capture_session === (batch.session_id || batch.id));
  }
  function renderDeviceInfoPhotos(photos) {
    const strip = $('deviceInfoPhotos');
    for (const url of deviceInfoPreviewUrls.splice(0)) URL.revokeObjectURL(url);
    strip.replaceChildren();
    for (const photo of photos.filter(photo => addingDevice() && isDeviceInfoPhoto(photo)
      && photo.order_id === chosenOrder()?.id && inCurrentDeviceBatch(photo))) {
      const button = document.createElement('button');
      button.type = 'button';
      const image = new Image(), url = URL.createObjectURL(photo.blob);
      deviceInfoPreviewUrls.push(url);
      image.src = url;
      image.alt = '查看设备照片';
      button.append(image);
      button.addEventListener('click', () => openDraft(photo));
      strip.append(button);
    }
    strip.hidden = !strip.children.length;
  }
  async function renderQueue() {
    const generation = ++queueRenderGeneration;
    try {
      const photos = await queued();
      cachedQueuePhotos = photos;
      if (generation !== queueRenderGeneration) return;
      renderRecentCaptures(photos);
      renderDeviceInfoPhotos(photos);
      $('queueCount').textContent = String(photos.length);
      const ids = new Set(photos.map(photo => photo.client_id));
      for (const [id, view] of queueViews) {
        if (!ids.has(id)) { view.row.remove(); URL.revokeObjectURL(view.url); queueViews.delete(id); }
      }
      $('draftCard').classList.toggle('has-drafts',photos.length > 0);
      photos.forEach((photo, index) => {
        let view = queueViews.get(photo.client_id);
        if (!view) {
          const row = textNode('div','','queue-item draft-item');
          const thumb = document.createElement('img'), url = URL.createObjectURL(photo.blob);
          view = {row, url, photo, title:textNode('strong',''), date:textNode('small',''), watermark:textNode('span',''), tag:textNode('span',''), status:textNode('span','')};
          queueViews.set(photo.client_id, view);
          thumb.src = url; thumb.alt = fieldText('草稿照片');
          thumb.onerror = () => {
            const fallback = textNode('div','原图','original-photo-placeholder');
            fallback.addEventListener('click',()=>openDraft(view.photo)); thumb.replaceWith(fallback);
          };
          thumb.addEventListener('click',()=>openDraft(view.photo));
          const save = textNode('button','保存/分享'); save.type = 'button';
          save.addEventListener('click',()=>savePhotoToAlbum(view.photo));
          const remove = textNode('button','删除这张','danger'); remove.type = 'button';
          remove.addEventListener('click',()=>deleteLocalDraft(view.photo));
          const actions = document.createElement('div'); actions.className = 'draft-item-actions';
          actions.append(save, remove);
          view.remove = remove;
          const details = document.createElement('div');
          details.className = 'draft-item-details';
          details.append(view.title, view.date, view.watermark, view.tag, view.status, actions);
          row.append(thumb, details);
        }
        view.photo = photo;
        view.remove.disabled = syncing || taking || processingFiles || deletingDrafts;
        const update = (node, text) => { const translated = fieldText(text); if (node.textContent !== translated) node.textContent = translated; };
        update(view.title,photoTypeLabel(photo.photo_type) + (photo.photo_type === 'equipment' ? ' · ' + fieldText('位置号') + ' ' + (photo.position_number || '—') : ''));
        view.tag.textContent = photo.tags ? fieldText('标签：') + photo.tags : '';
        update(view.date,photo.source === 'file' || photo.watermark_source === 'original' ? (photo.manual_capture_date || '上传时识别拍摄日期') : new Date(photo.captured_at).toLocaleString());
        update(view.watermark,photo.watermark_source === 'original' ? '保留原图水印' : '系统生成水印');
        update(view.status,uploadingPhotoId === photo.client_id ? `${fieldText('正在上传')} ${uploadIndex}/${uploadTotal}` : photo.error || (draftStatusLabel(photo) === '待结案上传' ? '' : fieldText(draftStatusLabel(photo))));
        const current = $('queueList').children[index];
        if (current !== view.row) $('queueList').insertBefore(view.row,current || null);
      });
      $('draftCard').hidden = photos.length === 0;
      $('retryUpload').disabled = syncing || deletingDrafts;
      $('deleteAllDrafts').disabled = syncing || taking || processingFiles || deletingDrafts;
      setFieldText('retryUpload', syncing ? uploadProgressText() : '上传照片');
      updateDeviceGuide();
      const stuckCount = photos.filter(isStuckDraft).length;
      $('reconcileDrafts').hidden = stuckCount === 0;
      $('reconcileDrafts').disabled = syncing || deletingDrafts || taking || processingFiles;
      setFieldText('reconcileDrafts', stuckCount ? `归并旧草稿（${stuckCount} 张）` : '归并旧草稿');
      $('retryUpload').disabled ||= taking || processingFiles;
    } catch(error) { notice('无法读取本机照片存储：'+error.message,true); }
  }
  async function savePhotoToAlbum(photo) {
    const position = photo.photo_type === 'equipment'
      ? (photo.position_number || '').replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 100) : '';
    const stamp = photo.filename_time;
    const stem = stamp ? [position, stamp].filter(Boolean).join('_') : photo.order_number+'-'+photo.client_id;
    const extension = /\.[A-Za-z0-9]{1,8}$/.exec(photo.original_filename || '')?.[0] || '.jpg';
    const name = stem + extension;
    const file = new File([photo.blob], name, {type:photo.blob.type || 'image/jpeg'});
    try {
      if (navigator.share && (!navigator.canShare || navigator.canShare({files:[file]}))) {
        await navigator.share({files:[file], title:name});
        notice('请在系统菜单中选择“存储图像”或“保存到照片”。');
        return;
      }
      const href = URL.createObjectURL(photo.blob), link = document.createElement('a');
      link.href = href; link.download = name; link.click(); setTimeout(() => URL.revokeObjectURL(href),10000);
      notice('照片已交给手机保存；请在“下载”中确认并移入相册。');
    } catch(error) { if (error.name !== 'AbortError') notice('无法打开手机保存菜单：'+error.message,true); }
  }
  const draftPhotoImage = $('draftLarge');
  const draftPhotoStage = $('draftPhotoStage');
  let draftPhotoZoom = null;
  function draftPhotoFit() {
    return Math.min(1, draftPhotoStage.clientWidth / draftPhotoImage.naturalWidth,
      draftPhotoStage.clientHeight / draftPhotoImage.naturalHeight);
  }
  function renderDraftPhotoZoom() {
    if (!draftPhotoImage.naturalWidth || !$('draftDialog').open) return;
    const scale = draftPhotoZoom ?? draftPhotoFit();
    draftPhotoImage.classList.toggle('is-fit', draftPhotoZoom === null);
    draftPhotoImage.classList.toggle('is-zoomed', draftPhotoZoom !== null);
    draftPhotoImage.style.width = `${draftPhotoImage.naturalWidth * scale}px`;
    draftPhotoImage.style.height = `${draftPhotoImage.naturalHeight * scale}px`;
  }
  draftPhotoImage.addEventListener('load', renderDraftPhotoZoom);
  new ResizeObserver(renderDraftPhotoZoom).observe(draftPhotoStage);
  for (const button of $('draftDialog').querySelectorAll('[data-draft-zoom]')) {
    button.addEventListener('click', () => {
      if (!draftPhotoImage.naturalWidth) return;
      const fit = draftPhotoFit();
      const current = draftPhotoZoom ?? fit;
      switch (button.dataset.draftZoom) {
        case 'fit': draftPhotoZoom = null; break;
        case 'original': draftPhotoZoom = 1; break;
        case 'out': draftPhotoZoom = Math.max(fit / 4, current / 1.25); break;
        case 'in': draftPhotoZoom = Math.min(4, current * 1.25); break;
      }
      renderDraftPhotoZoom();
    });
  }
  function openDraft(photo, uploaded = false) {
    const idx = cachedQueuePhotos.findIndex(p => p.client_id === photo.client_id);
    draftPhotoIndex = idx >= 0 ? idx : 0;
    draftSwipable = idx >= 0;
    draftPhotoZoom = null;
    draftPhotoImage.style.removeProperty('width');
    draftPhotoImage.style.removeProperty('height');
    draftPhotoStage.scrollTo(0, 0);
    $('draftDialog').classList.toggle('controller-photo-preview', Boolean(photo.stagedFault));
    $('retryFaultDraft').hidden = !photo.stagedFault || Boolean(activeRepair);
    $('retryNameplateDraft').hidden = uploaded || !isDeviceInfoPhoto(photo) || !addingDevice()
      || photo.order_id !== chosenOrder()?.id || !inCurrentDeviceBatch(photo);
    $('deleteDraft').hidden = uploaded;
    const stepPicker = $('fieldDraftStep');
    const steps = activeRepair?.id === photo.equipment_session ? activeRepair?.service_steps || [] : [];
    stepPicker.replaceChildren(new Option(fieldText('只归本台设备'), ''), ...steps.map((step, index) => new Option(fieldText('步骤') + ' ' + (index + 1) + ' · ' + step.text, step.id)));
    stepPicker.value = activeRepair?.service_step_photos?.[photo.client_id] || '';
    $('fieldDraftStepLabel').hidden = !steps.length;
    draftSelection=photo; if (previewURL) URL.revokeObjectURL(previewURL); previewURL=URL.createObjectURL(photo.blob);
    const statusLabel = uploaded ? '' : draftStatusLabel(photo);
    const statusPart = statusLabel && statusLabel !== '本机草稿' ? ' · ' + fieldText(statusLabel) : '';
    $('draftLarge').src=previewURL; setFieldText('draftDetail',(photo.equipment_number||'非设备照片')+' · '+new Date(photo.captured_at).toLocaleString()+' · '+(photo.watermark_source === 'original' ? '保留原图水印' : '系统生成水印')+statusPart); $('draftDialog').showModal();
  }
  function openDraftAt(index) {
    if (!cachedQueuePhotos.length) return;
    openDraft(cachedQueuePhotos[(index + cachedQueuePhotos.length) % cachedQueuePhotos.length]);
  }
  let captureDateResolve = null, captureDateURL = null;
  function finishCaptureDate(value) {
    const resolve = captureDateResolve; captureDateResolve = null;
    $('captureDateDialog').close();
    if (captureDateURL) URL.revokeObjectURL(captureDateURL);
    captureDateURL = null; $('captureDateImage').removeAttribute('src');
    resolve?.(value);
  }
  function chooseCaptureDate(photo, candidates) {
    captureDateURL = URL.createObjectURL(photo.blob);
    $('captureDateImage').src = captureDateURL;
    $('captureDateFilename').textContent = photo.original_filename || photo.order_number;
    $('captureDateCandidates').textContent = (candidates || []).join(' / ');
    $('captureDateInput').value = photo.manual_capture_date || '';
    $('captureDateDialog').showModal();
    return new Promise(resolve => { captureDateResolve = resolve; });
  }
  $('captureDateForm').addEventListener('submit', event => { event.preventDefault(); if ($('captureDateForm').reportValidity()) finishCaptureDate($('captureDateInput').value); });
  $('cancelCaptureDate').addEventListener('click', () => finishCaptureDate(null));
  $('captureDateDialog').addEventListener('cancel', event => { event.preventDefault(); finishCaptureDate(null); });
  async function syncQueue(batchId = null, repairId = null) {
    if (deletingDrafts || $('deleteAllDraftsDialog').open || syncing || !navigator.onLine || !profile || !identityReady) return;
    syncing = true; uploadIndex = 0; uploadTotal = 0; uploadPhase = 'checking';
    try {
      const pending = (await queued(batchId)).filter(photo => {
        if (photo.pending_device) return false;
        return !repairId || photo.equipment_session === repairId;
      });
      uploadTotal = pending.length;
      await renderQueue();
      if (!pending.length) return;
      const sessionResponse = await requestAPI('/api/field/session',{cache:'no-store'});
      if (sessionResponse.status === 401 || sessionResponse.status === 403) { lock('登录已过期或权限已改变。照片仍留在本机，请重新登录拍摄账号。'); return; }
      if (!sessionResponse.ok) throw new Error('登录状态检查失败（HTTP '+sessionResponse.status+'），请稍后重试。');
      const live = await sessionResponse.json();
      if (live.user.id !== profile.user.id) { lock('账号已改变，已暂停原账号的照片上传。'); return; }
      profile.csrf = live.csrf;
      setFieldText('networkStatus', '在线');
      uploadPhase = 'uploading';
      for (const photo of pending) {
        if (!identityReady || photo.user_id !== profile?.user.id) break;
        uploadingPhotoId = photo.client_id; uploadIndex++;
        try {
          if (photo.watermark_source === 'original' && photo.source !== 'file') {
            photo.source = 'file'; await storePhoto(photo);
          }
          await renderQueue();
          // Rebuild legacy IDB File/Blob records from readable bytes before multipart encoding.
          let uploadBytes;
          try {
            uploadBytes = await photo.blob.arrayBuffer();
            if (!uploadBytes.byteLength || uploadBytes.byteLength !== photo.blob.size) throw new Error('incomplete');
          } catch (_) {
            throw new Error('无法读取本机照片文件，请从相册重新选择这张照片。原草稿仍保留。');
          }
          photo.blob = new Blob([uploadBytes], {type:photo.blob.type || photo.content_type || 'application/octet-stream'});
          photo.error = '';
          await storePhoto(photo);
          const data = new FormData();
          const skip = new Set(['blob','error','original_blob','original_blob_type','sources','recognized_number','recognized_model','recognized_container','recognized_position','recognized_fault','watermark_opt_out']);
          Object.entries(photo).forEach(([k,v]) => { if (!skip.has(k) && v != null && typeof v !== 'object') data.append(k,String(v)); });
          data.append('photo',photo.blob,photo.original_filename || photo.client_id+'.jpg');
          const optOut = photo.source === 'file' && photo.watermark_opt_out === true;
          data.append('client_watermarked', String(!optOut && photo.awaiting_watermark !== true));
          data.append('watermark_opt_out', optOut ? 'true' : 'false');
          if (photo.source === 'file') notice('正在识别水印和 EXIF 拍摄日期…');
          let response = await requestAPI('/api/field/photos',{method:'POST',headers:{'X-Field-Token':profile.csrf},body:data});
          if (response.status === 401) { lock('登录已过期，照片仍留在本机。请重新登录后补传。'); break; }
          let result = await response.json().catch(() => ({}));
          if (result.needs_capture_date) {
            const selectedDate = await chooseCaptureDate(photo, result.date_candidates);
            if (!selectedDate) { photo.error = fieldText('请选择照片的拍摄日期。'); await storePhoto(photo); break; }
            if (!identityReady || photo.user_id !== profile?.user.id) break;
            photo.manual_capture_date = selectedDate;
            await storePhoto(photo);
            data.set('manual_capture_date', selectedDate);
            response = await requestAPI('/api/field/photos',{method:'POST',headers:{'X-Field-Token':profile.csrf},body:data});
            result = await response.json().catch(() => ({}));
          }
          if (!response.ok || !result.ok) throw new Error((result.error || '上传未成功，照片仍保留')+' [HTTP '+response.status+' / '+(response.headers.get('X-Field-Version') || '未知服务版本')+']');
          await storePhoto(photo,true);
          const recent = recentCaptureViews.get(photo.client_id);
          if (recent) { recent.uploaded = true; recent.photo = photo; }
          renderCameraDeviceInfo();
        } catch(error) {
          photo.error = error instanceof TypeError || error.name === 'AbortError'
            ? fieldText('网络连接失败，照片已保留，请重试上传。') : error.message;
          await storePhoto(photo);
          if (!navigator.onLine || error instanceof TypeError) break;
        }
        uploadingPhotoId = null;
        await renderQueue();
      }
    } catch(error) {
      const reason = error instanceof TypeError || error.name === 'AbortError'
        ? '网络连接失败，请检查网络后重试。' : error.message;
      notice('暂时无法上传：'+reason+' 照片仍保留在本机。',true);
    }
    finally { syncing = false; uploadingPhotoId = null; uploadPhase = ''; await renderQueue(); }
  }
  async function pushGroupFieldsToRepair(fields) {
    // The repair ledger row is created before the shots, so corrections made in the
    // group confirm sheet have to be written back or the ledger keeps showing blanks.
    if (!activeRepair || !fields) return;
    const order = chosenOrder();
    if (!order || activeRepair.order_id !== order.id || activeRepair.completed_date) return;
    try {
      await repairRequest(order, {id: activeRepair.id, action: 'update_device',
        equipment_number: fields.equipment_number || '', equipment_model: fields.equipment_model || '',
        position_number: fields.position_number || '', container_number: fields.container_number || '',
        fault: fields.fault || ''});
      Object.assign(activeRepair, {
        equipment_number: fields.equipment_number || '', equipment_model: fields.equipment_model || '',
        position_number: fields.position_number || '', container_number: fields.container_number || '',
        fault: fields.fault || activeRepair.fault});
    } catch (_) {}
  }
  // 补救：把旧会话遗留、卡在当前工单的素材草稿归并到当前设备组，解锁后随组上传。
  async function reconcileStuckDrafts() {
    if (deletingDrafts || syncing || taking || processingFiles || captureContext) return;
    const order = chosenOrder();
    if (!order) { notice('请先选择工单。', true); return; }
    const photos = (await queued()).filter(isStuckDraft);
    if (!photos.length) { notice('没有需要归并的旧草稿。'); return; }
    ensureSession();
    batch.type = 'equipment';
    groupFieldsFrom(photos, false);
    const accepted = await showGroupConfirm(photos, {inheritTyped: false});
    if (!accepted) return;
    const fields = batch.pending || {};
    for (const photo of photos) {
      Object.assign(photo, {
        order_id: order.id, order_number: order.order_number,
        site_name: order.client_name, site_address: order.site_address,
        batch_id: batch.id, capture_session: batch.session_id || batch.id,
        pending_device: false, photo_role: 'other', photo_type: 'equipment',
        repair_phase: '', work_content: '', equipment_session: '',
        equipment_number: fields.equipment_number || '', equipment_model: fields.equipment_model || '',
        position_number: fields.position_number || '', container_number: fields.container_number || '',
        no_equipment_number: !fields.equipment_number, fault_note: fields.fault || '',
        awaiting_watermark: true});
      await storePhoto(photo);
    }
    await applyGroupWatermark(photos, fields);
    await syncQueue(batch.id);
    if ((await queued(batch.id)).length) notice('部分旧草稿尚未上传，请检查网络后重试。', true);
    await renderQueue();
  }
  async function completeBatch() {
    if (addingDevice() || (activeRepair && batch?.type === 'equipment')) return uploadDevicePhotos();
    if (!batch) return;
    const session = batch.session_id || batch.id;
    const inSession = photo => photo.capture_session === session || photo.batch_id === session || String(photo.batch_id || '').startsWith(session + ':');
    let groupPhotos = (await queued()).filter(inSession);
    // 先拍后补：铭牌等暂未关联设备的草稿也随组先上传，编号/型号/位置/集装箱与维修记录后续按批次补录并重绘水印。
    if (navigator.onLine) {
      for (const photo of groupPhotos) {
        if (photo.recognition_status === 'offline' && RECOGNIZE_ROLES.has(photo.photo_role)) {
          try { await runRoleRecognition(photo); } catch (_) {}
        }
      }
      groupPhotos = (await queued()).filter(inSession);
    }
    if (groupPhotos.length) {
      // 进场 / 离场 / 自检 组没有设备字段可填，直接用水印时间归档，不再弹确认窗口。
      const deviceGroup = groupPhotos.some(photo => (photo.photo_type || 'equipment') === 'equipment');
      if (deviceGroup) {
        const accepted = await showGroupConfirm(groupPhotos);
        if (!accepted) return;
      } else {
        ensureGroupPending();
      }
      await applyGroupWatermark(groupPhotos);
      await pushGroupFieldsToRepair(batch && batch.pending);
    }
    for (const batchId of [...new Set(groupPhotos.map(photo => photo.batch_id))]) await syncQueue(batchId);
    if ((await queued()).filter(inSession).length) { notice('部分照片尚未上传，请检查网络后重试。',true); return; }
    stopCamera(); batch=null; deviceSession=null; timeAuthorized=false; useSystemTime=true; $('timeSettings').hidden=false; $('deviceSession').hidden=false; $('watermarkModeText').textContent=''; $('watermarkStart').value=''; $('watermarkPassword').value=''; setFieldText('passwordStatus',''); if ($('watermarkTimeDialog').open) $('watermarkTimeDialog').close(); if ($('watermarkPasswordDialog').open) $('watermarkPasswordDialog').close();
    clearDeviceInputs();  // 本组结束：清空设备输入框，下一组不得残留本组设备信息
    captureTags = new Set();
    const tagInputRow = $('cameraTagInputRow'); if (tagInputRow) tagInputRow.hidden = true;
    setKindChoiceActive(null); $('photoNote').value=''; resizePhotoNote(); setUploadWatermark(false);
    await renderQueue();
  }
  function updateLedgerSelection() {
    const count = ledgerSelection.size;
    $('ledgerSelectionCount').textContent = fieldText('已选') + ' ' + count + ' ' + fieldText('张');
    $('ledgerSelectAll').disabled = ledgerLoading || ledgerTruncated || count === ledgerPhotos.length;
    $('ledgerClearSelection').disabled = ledgerLoading || !count;
    $('ledgerShareSelected').disabled = ledgerLoading || !count;
    $('ledgerZipSelected').disabled = ledgerLoading || !count || ledgerZipBusy;
    $('ledgerGalleryGrid').querySelectorAll('input[type="checkbox"]').forEach(input => {
      input.checked = ledgerSelection.has(Number(input.value));
    });
  }
  function setLedgerGallery(open) {
    ledgerGalleryOpen = open;
    $('ledgerGalleryToggle').setAttribute('aria-pressed', String(open));
    $('ledgerGalleryToggle').textContent = fieldText(open ? '返回台账' : '相册模式');
    $('ledgerGallery').hidden = !open;
    $('ledgerList').hidden = open;
    if (open) renderLedgerGallery();
  }
  function renderLedgerGallery() {
    const status = $('ledgerGalleryStatus');
    status.textContent = fieldText(ledgerLoading ? '正在查询照片…' : ledgerQuery === null
      ? '照片未加载，请重新查询。' : ledgerTruncated
      ? '只显示前 2000 张。请缩小筛选范围后全选。' : ledgerPhotos.length ? '' : '没有符合条件的照片。');
    status.hidden = !status.textContent;
    const cards = ledgerPhotos.map((photo, index) => {
      const card = textNode('div', '', 'ledger-gallery-card');
      const thumbnail = document.createElement('button');
      thumbnail.type = 'button';
      thumbnail.className = 'ledger-gallery-thumbnail';
      const time = window.formatPhotoTime(photo.captured_at, photo.timezone_name);
      const description = [photo.position_number, time].filter(Boolean).join(' · ');
      thumbnail.setAttribute('aria-label', fieldText('查看照片') + ' ' + description);
      thumbnail.addEventListener('click', () => openLedgerPhoto(index));
      const image = document.createElement('img');
      image.src = photo.thumbnail;
      image.alt = '';
      image.loading = 'lazy';
      thumbnail.append(image);
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = photo.id;
      checkbox.disabled = ledgerLoading;
      checkbox.setAttribute('aria-label', fieldText('选择照片') + ' ' + description);
      checkbox.addEventListener('change', () => {
        if (checkbox.checked) ledgerSelection.add(Number(photo.id));
        else ledgerSelection.delete(Number(photo.id));
        updateLedgerSelection();
      });
      card.append(thumbnail, checkbox, rawNode('span', description, 'ledger-gallery-caption'));
      return card;
    });
    $('ledgerGalleryGrid').replaceChildren(...cards);
    updateLedgerSelection();
  }
  async function downloadLedgerSelection(query, photos) {
    if (ledgerZipBusy || !photos.length) return;
    ledgerZipBusy = true;
    updateLedgerSelection();
    try {
      const response = await requestAPI('/api/field/photos.zip?' + query, {
        method: 'POST',
        headers: {'Content-Type':'application/json', 'X-Field-Token':profile.csrf},
        body: JSON.stringify({photo_ids:photos.map(photo => Number(photo.id))}),
      });
      if (!response.ok || !response.headers.get('Content-Type')?.startsWith('application/zip')) {
        const result = await response.json().catch(() => ({}));
        throw new Error(result.error || '无法下载所选照片，请重新查询后重试。');
      }
      const href = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = href;
      link.download = 'selected-field-photos.zip';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(href), 10000);
    } finally {
      ledgerZipBusy = false;
      updateLedgerSelection();
    }
  }
  const ledgerDateInputs = document.querySelectorAll('.field-ledger-dates .field-date-native');
  function updateLedgerDateLabel(input) {
    input.previousElementSibling.lastElementChild.textContent = input.value || '—';
  }
  for (const input of ledgerDateInputs) {
    input.addEventListener('change', () => updateLedgerDateLabel(input));
  }
  async function loadLedger() {
    ledgerDateInputs.forEach(updateLedgerDateLabel);
    if (!identityReady) return;
    const requestNumber = ++ledgerRequestNumber;
    const params = new URLSearchParams(new FormData($('ledgerFilter')));
    const query = params.toString();
    if (ledgerQuery !== query) ledgerSelection.clear();
    ledgerLoading = true;
    ledgerPhotos = [];
    if (ledgerGalleryOpen) renderLedgerGallery();
    $('exportLedger').href = '/api/field/photos.xlsx?'+params;
    $('repairReport').href = '/reports/field-repairs?'+params;
    try {
      const response = await requestAPI('/api/field/photos?'+params,{cache:'no-store'});
      if (requestNumber !== ledgerRequestNumber) return;
      if (response.status === 401 || response.status === 403) { lock('请重新登录后查询台账。'); return; }
      if (!response.ok) throw new Error('查询失败');
      const result = await response.json();
      if (requestNumber !== ledgerRequestNumber) return;
      ledgerPhotos = result.rows;
      ledgerQuery = query;
      ledgerTruncated = result.truncated;
      const available = new Set(ledgerPhotos.map(photo => Number(photo.id)));
      for (const id of ledgerSelection) if (!available.has(id)) ledgerSelection.delete(id);
      $('ledgerList').replaceChildren();
      const table = document.createElement('table'); table.className = 'ledger-table';
      const thead = document.createElement('thead'), headerRow = document.createElement('tr');
      ['照片','照片类型','工单','客户','站点','铭牌号','位置号','集装箱号','施工员','实际拍摄账号','拍摄时间','接收时间','水印','现场位置','标签','备注','来源'].forEach(label => headerRow.append(textNode('th',fieldText(label))));
      thead.append(headerRow); const tbody = document.createElement('tbody'); table.append(thead,tbody); $('ledgerList').append(table);
      result.rows.forEach((photo, photoIndex) => {
        const captureTime=window.formatPhotoTime(photo.captured_at,photo.timezone_name);
        const receiveTime=window.formatPhotoTime(photo.received_at,photo.timezone_name);
        const card = textNode('article','','photo-card'), link = document.createElement('a'), image = document.createElement('img');
        link.href = photo.preview; image.src = photo.thumbnail; image.alt = fieldText('工单照片'); image.loading = 'lazy'; link.append(image);
        link.addEventListener('click',event=>{event.preventDefault();openLedgerPhoto(photoIndex);});
        const detail = document.createElement('div');
        const map=document.createElement(photo.location_verified ? 'a' : 'span');
        if (photo.location_verified) { map.href=`https://www.google.com/maps?q=${photo.latitude},${photo.longitude}`; map.target='_blank'; map.rel='noopener'; map.textContent=fieldText(`坐标：${Number(photo.latitude).toFixed(5)}, ${Number(photo.longitude).toFixed(5)}`); }
        else map.textContent=fieldText('坐标：未检查');
        const address=document.createElement(photo.location_verified ? 'a' : 'span');
        if (photo.location_verified) { address.href=map.href; address.target='_blank'; address.rel='noopener'; }
        address.textContent=fieldText('现场地址：')+(photo.site_address||photo.site_name);
        const deviceDetail = [fieldText('铭牌号：')+(photo.equipment_number || fieldText('无')), photo.equipment_model ? fieldText('型号：')+photo.equipment_model : '', photo.position_number ? fieldText('位置号：')+photo.position_number : '', photo.container_number ? fieldText('集装箱号：')+photo.container_number : '', ''].filter(Boolean).join(' · ');
        const watermarkDetail = photo.watermark_source === 'original' ? fieldText('水印：保留原图水印') : fieldText('水印：系统生成')+' · '+window.formatPhotoTime(photo.watermark_at||photo.captured_at,photo.timezone_name);
        detail.append(rawNode('strong',photo.order_number+' · '+photo.site_name),textNode('p','照片类型：'+photoTypeLabel(photo.photo_type)),rawNode('p',deviceDetail),...(photo.tags ? [rawNode('p', fieldText('标签：') + photo.tags)] : []),textNode('p','拍摄：'+window.formatPhotoTime(photo.captured_at,photo.timezone_name)+' · '+watermarkDetail),rawNode('p',fieldText('施工员：')+(photo.technician_name||photo.employee_name)+' · '+fieldText('实际拍摄：')+photo.employee_name+' · '+fieldText('接收：')+receiveTime),...(photo.note ? [rawNode('p', photo.note)] : []),address,textNode('br',''),map,textNode('p',photo.source === 'camera' ? '现场相机':'系统相机 / 选图'));
        card.append(link,detail); $('ledgerList').append(card);
        const row = document.createElement('tr');
        const imageCell = document.createElement('td'), tableLink = link.cloneNode(false), tableImage = image.cloneNode(false);
        tableLink.append(tableImage); tableLink.addEventListener('click',event=>{event.preventDefault();openLedgerPhoto(photoIndex);}); imageCell.append(tableLink); row.append(imageCell);
        const values = [fieldText(photoTypeLabel(photo.photo_type)), photo.order_number, photo.customer_name||'—', photo.site_name, photo.equipment_number||'—',photo.position_number||'—',photo.container_number||'—',
          photo.technician_name||photo.employee_name,photo.employee_name,
          captureTime,receiveTime, watermarkDetail,
          (photo.site_address||photo.site_name)+(photo.location_verified ? `\n${Number(photo.latitude).toFixed(5)}, ${Number(photo.longitude).toFixed(5)}` : '\n'+fieldText('未检查坐标')),
          photo.tags || '', photo.note || '', fieldText(photo.source === 'camera' ? '现场相机':'系统相机 / 选图')];
        values.forEach((value,index) => { const cell=document.createElement('td'); cell.textContent=value;
          if(index===10 && photo.location_verified){const locationLink=document.createElement('a');locationLink.href=`https://www.google.com/maps?q=${photo.latitude},${photo.longitude}`;locationLink.target='_blank';locationLink.rel='noopener';locationLink.textContent=cell.textContent;cell.replaceChildren(locationLink);} row.append(cell); });
        tbody.append(row);
      });
    } catch(error) {
      if (requestNumber !== ledgerRequestNumber) return;
      ledgerQuery = null;
      ledgerSelection.clear();
      setFieldText('ledgerList', '台账需要联网查看。待上传照片请到“拍照”页面查看。');
    } finally {
      if (requestNumber === ledgerRequestNumber) {
        ledgerLoading = false;
        if (ledgerGalleryOpen) renderLedgerGallery();
      }
    }
  }
  function openLedgerPhoto(index) {
    if (!ledgerPhotos.length) return;
    ledgerPhotoIndex = (index + ledgerPhotos.length) % ledgerPhotos.length;
    const photo = ledgerPhotos[ledgerPhotoIndex];
    $('ledgerPhotoImage').src = photo.preview;
    setImageAttachmentPreviewFit();
    $('ledgerPhotoTitle').textContent = photo.order_number+' · '+photo.site_name;
    $('ledgerPhotoCounter').textContent = `${ledgerPhotoIndex + 1} / ${ledgerPhotos.length}`;
    const detailParts = [
      photo.equipment_model ? fieldText('型号：') + photo.equipment_model : '',
      photo.equipment_number ? fieldText('铭牌号：')+photo.equipment_number : '',
      photo.position_number ? fieldText('位置号：')+photo.position_number : '',
      photo.container_number ? fieldText('集装箱号：')+photo.container_number : '',
      photo.tags ? fieldText('标签：') + photo.tags : '',
      fieldText('拍摄：') + window.formatPhotoTime(photo.captured_at,photo.timezone_name),
      (photo.technician_name||photo.employee_name) ? fieldText('施工员：') + (photo.technician_name||photo.employee_name) : '',
      photo.note||''
    ].filter(Boolean);
    // 编号类字段沿用原整段翻译；标签、备注为人工输入，原文直出。
    $('ledgerPhotoDetail').textContent = detailParts.join(' · ');
    const typeSelect = $('ledgerPhotoTypeSelect');
    typeSelect.replaceChildren();
    const currentType = photo.photo_type;
    if (!['equipment','arrival','departure','safety'].includes(currentType)) {
      const placeholder = document.createElement('option');
      placeholder.value = ''; placeholder.disabled = true; placeholder.selected = true;
      placeholder.textContent = fieldText(photoTypeLabel(currentType) || '未分类');
      typeSelect.append(placeholder);
    }
    ['equipment','arrival','departure','safety'].forEach(t => {
      const option = document.createElement('option');
      option.value = t; option.textContent = fieldText(photoTypeLabel(t));
      if (t === currentType) option.selected = true;
      typeSelect.append(option);
    });
    $('ledgerPhotoTypeEdit').hidden = false;
    $('saveLedgerPhotoType').disabled = false;
    $('deleteLedgerPhoto').hidden = !photo.can_delete;
    $('deleteLedgerPhoto').disabled = false;
    $('previousLedgerPhoto').disabled = ledgerPhotos.length < 2; $('nextLedgerPhoto').disabled = ledgerPhotos.length < 2;
    if (!$('ledgerPhotoDialog').open) $('ledgerPhotoDialog').showModal();
  }
  $('requestOrder').addEventListener('click', () => {
    if (!navigator.onLine) { notice('新建工单申请需要联网。',true); return; }
    $('requestDetail').value = position ? `现场坐标：${position.latitude}, ${position.longitude}\n站点：\n工作说明：` : '';
    $('requestDialog').showModal();
  });
  $('requestForm').addEventListener('submit', async event => {
    event.preventDefault(); const button = event.submitter; button.disabled = true;
    try { const response = await requestAPI('/api/field/order-request',{method:'POST',headers:{'Content-Type':'application/json','X-Field-Token':profile.csrf},body:JSON.stringify({detail:$('requestDetail').value})}); if (!response.ok) throw new Error('提交失败，请确认登录和网络后重试。'); $('requestDialog').close(); notice('申请已发送给管理员和经理。'); }
    catch(error) { notice(error.message,true); } finally { button.disabled = false; }
  });
  $('cancelRequest').addEventListener('click', () => $('requestDialog').close());
  const serviceFields = {
    analysis: 'fieldReportAnalysis', product_model: 'fieldReportProductModel', parts: 'fieldReportParts',
    warranty: 'fieldReportWarranty'
  };
  function localDate() {
    const date = new Date();
    return [date.getFullYear(), date.getMonth() + 1, date.getDate()]
      .map(value => String(value).padStart(2, '0')).join('-');
  }
  function manufacturerWarrantySelection(equipmentNumber, warrantyYears, repairDate) {
    if (warrantyYears === null || warrantyYears === undefined || warrantyYears === '') return 'Pending confirmation';
    const code = String(equipmentNumber || '').slice(4, 8);
    if (!/^\d{4}$/.test(code)) return 'Pending confirmation';
    const yearPart = Number(code.slice(0, 2)), month = Number(code.slice(2));
    const years = Number(warrantyYears);
    if (month < 1 || month > 12 || !Number.isInteger(years) || years <= 0) return 'Pending confirmation';
    const productionYear = (yearPart <= 49 ? 2000 : 1900) + yearPart;
    const repair = new Date(`${repairDate || localDate()}T12:00:00`);
    if (Number.isNaN(repair.getTime())) return 'Pending confirmation';
    const expiry = new Date(productionYear + years, month, 0, 23, 59, 59, 999);
    return repair <= expiry ? 'Within warranty' : 'Beyond warranty';
  }
  function updateWarrantySelection(repair = activeRepair) {
    if (repair?.job_mode !== 'repair') return;
    const years = repair.manufacturer_warranty_years ?? chosenOrder()?.manufacturer_warranty_years;
    $('fieldReportWarranty').value = manufacturerWarrantySelection(
      $('equipmentNumber').value.trim(), years, repair.maintenance_date || localDate(),
    );
  }
  let activeServiceStep = '';
  function renderServiceSteps() {
    const list = $('fieldReportSteps');
    list.replaceChildren();
    const steps = activeRepair?.service_steps || [];
    steps.forEach((step, index) => {
      const card = document.createElement('div');
      card.className = 'field-step-card';
      const description = document.createElement('textarea');
      description.rows = 2;
      description.maxLength = 500;
      description.setAttribute('aria-label', fieldText('步骤') + ' ' + (index + 1));
      description.placeholder = fieldText('步骤 ' + (index + 1));
      description.value = step.text;
      description.addEventListener('input', () => { step.text = description.value; saveRepairDraft(); });
      const actions = document.createElement('div');
      actions.className = 'field-step-actions';
      const action = (label, handler, disabled = false) => {
        const button = textNode('button', label);
        button.type = 'button';
        button.disabled = disabled;
        button.addEventListener('click', handler);
        actions.append(button);
      };
      action('拍这一步', () => {
        if (taking || processingFiles || captureContext || syncing) return;
        setCaptureMode('camera');
        activeServiceStep = step.id;
        openCamera().catch(() => { activeServiceStep = ''; });
      });
      action('上移', () => {
        [steps[index - 1], steps[index]] = [steps[index], steps[index - 1]];
        renderServiceSteps();
        saveRepairDraft();
      }, index === 0);
      action('删除步骤', () => {
        if (!window.confirm(fieldText('删除此步骤？照片会保留在本台设备。'))) return;
        steps.splice(index, 1);
        renderServiceSteps();
        saveRepairDraft();
        updateCloseGuide();
      });
      card.append(description, actions);
      list.append(card);
    });
  }
  $('fieldAddStep').addEventListener('click', () => {
    if (!activeRepair) return;
    activeRepair.service_steps ||= [];
    if (activeRepair.service_steps.length >= 30) return;
    activeRepair.service_steps.push({id:key(), text:''});
    renderServiceSteps();
    saveRepairDraft();
    $('fieldReportSteps').querySelector('.field-step-card:last-child textarea')?.focus();
  });
  function serviceDetails() {
    const mode = activeRepair ? activeRepair.job_mode || '' : orderJobMode();
    if (!mode) return {};
    const steps = (activeRepair?.service_steps || []).filter(step => step.text.trim());
    const selected = new Set(steps.map(step => step.id));
    return {mode,
      steps:steps.map(step => step.text.trim()).join('\n'),
      step_photos:Object.fromEntries(Object.entries(activeRepair?.service_step_photos || {})
        .filter(([, stepId]) => selected.has(stepId)).map(([photoId, stepId]) =>
          [photoId, 'Step ' + (steps.findIndex(step => step.id === stepId) + 1)])),
      ...Object.fromEntries(Object.entries(serviceFields).map(([name, id]) => [name, $(id).value.trim()]))};
  }
  function syncReportDate() {
    const input = $('fieldReportDate');
    if (!input.value) input.value = localDate();
    $('fieldReportDateText').textContent = input.value;
    return input.value;
  }
  function showActionGuide(id, message, {error = false, focus = null} = {}) {
    const box = $(id);
    box.textContent = fieldText(message);
    box.hidden = !message;
    box.classList.toggle('field-action-error', error);
    if (focus && message) {
      const target = typeof focus === 'string' ? $(focus) : focus;
      target?.scrollIntoView({block:'center', behavior:'smooth'});
      target?.focus({preventScroll:true});
    }
  }
  function missingDeviceFields() {
    return [
      ['positionNumber', '位置号', $('positionNumber').value.trim()],
      ['containerNumber', '集装箱号', $('containerNumber').value.trim()],
      ['equipmentNumber', '铭牌号', $('equipmentNumber').value.trim() || $('noEquipmentNumber').checked],
      ['equipmentModel', '型号', $('equipmentModel').value.trim()],
    ].filter(([, , value]) => !value);
  }
  function paintMissingDeviceFields(missingIds) {
    for (const id of ['positionNumber', 'containerNumber', 'equipmentNumber', 'equipmentModel']) {
      const input = $(id);
      const missing = missingIds.has(id);
      input.setAttribute('aria-invalid', String(missing));
      for (const label of input.labels) label.classList.toggle('device-field-missing', missing);
    }
  }
  function updateDeviceGuide() {
    if (!addingDevice()) return;
    paintMissingDeviceFields(new Set(missingDeviceFields().map(([id]) => id)));
  }
  function requireDeviceLocation() {
    if (!addingDevice()) return true;
    const missing = missingDeviceFields().find(([id]) => id === 'positionNumber' || id === 'containerNumber');
    if (!missing) return true;
    updateDeviceGuide();
    $(missing[0]).focus();
    return false;
  }
  function orderJobMode(order = chosenOrder()) {
    const types = [order?.order_type_code, order?.order_type_name, order?.order_type_name_en]
      .map(value => String(value || '').trim().toLowerCase().replace(/[_-]+/g, ' '));
    if (types.some(type => ['batch', 'retrofit', '批改', '批改任务', '批量整改'].includes(type))) return 'batch';
    if (types.some(type => ['repair', 'fault repair', 'accident repair', 'corrective maintenance', '事故维修', '故障维修', '设备维修', '维修'].includes(type))) return 'repair';
    return '';
  }
  function plannedSiteUnits(siteSize) {
    const match = String(siteSize || '').trim().match(/^([1-9]\d*)(?:\s*(?:台(?:设备|机组)?|units?))?$/i);
    const total = Number(match?.[1]);
    return Number.isSafeInteger(total) ? total : 0;
  }
  function clearReportProgress() {
    $('fieldBatchCount').textContent = '';
    $('fieldRepairCount').textContent = '';
    $('fieldBatchBar').hidden = true;
  }
  function setReportProgressMode(mode) {
    $('fieldBatchProgress').hidden = mode !== 'batch';
    $('fieldRepairProgress').hidden = mode !== 'repair';
  }
  function updateJobMode() {
    const mode = activeRepair ? activeRepair.job_mode || '' : orderJobMode();
    setReportProgressMode(mode);
    $('fieldReportLinks').hidden = mode === '';
    $('fieldRepairDetails').hidden = !activeRepair || mode !== 'repair';
    if (!batch?.type && mode) setKindChoiceActive('equipment');
    syncReportDate();
    $('completeRepair').textContent = fieldText(mode === 'batch' ? '标记为完成' : '结案');
  }
  let reportLoadNumber = 0;
  async function loadChillerReports(showLinks = true, silent = false, auto = false, latest = false) {
    const requestNumber = ++reportLoadNumber;
    const order = chosenOrder();
    if (!order) {
      if (showLinks && !silent) $('fieldReportDownloads').textContent = fieldText('请先选择工单，再查看维修报告。');
      return;
    }
    const date = syncReportDate();
    const url = '/api/field/orders/' + order.id + '/chiller-reports?date=' + encodeURIComponent(date) + (latest ? '&latest=1' : '');
    const response = await requestAPI(url, {cache:'no-store'});
    const data = await response.json().catch(() => null);
    if (requestNumber !== reportLoadNumber) return;
    if (response.status === 401) throw new Error('登录已过期，请重新登录后查看。');
    if (response.status === 403) throw new Error('没有查看该工单报告的权限。');
    if (!response.ok || !data || !Array.isArray(data.rows)) {
      throw new Error(data?.error || '无法读取所选日期的维修报告，请稍后重试。');
    }
    if (chosenOrder()?.id !== order.id || $('fieldReportDate').value !== date) return;
    if (latest && data.report_date && data.report_date !== date) {
      $('fieldReportDate').value = data.report_date;
      syncReportDate();
    }
    const mode = activeRepair?.job_mode || orderJobMode(order);
    setReportProgressMode(mode);
    if (mode === 'batch') {
      const total = plannedSiteUnits(order.site_size);
      $('fieldBatchCount').textContent = fieldText(total ? data.batch_count + ' / ' + total + ' 台' : data.batch_count + ' 台');
      $('fieldBatchBar').hidden = !total;
      if (total) {
        $('fieldBatchBar').max = total;
        $('fieldBatchBar').value = Math.min(data.batch_count, total);
      }
    } else if (mode === 'repair') {
      $('fieldRepairCount').textContent = data.rows.length;
    } else {
      // Some legacy orders determine the photo type from existing reports.
      $('fieldBatchCount').textContent = data.batch_count;
      $('fieldRepairCount').textContent = data.rows.length;
    }
    if (batch?.type) setKindChoiceActive(batch.type);
    else if (data.batch_count || data.rows.length || orderJobMode() || activeRepair) setKindChoiceActive('equipment');
    if (!showLinks) return;
    if (auto && orderJobMode() !== 'repair') return;
    const list = $('fieldReportDownloads');
    list.replaceChildren();
    for (const row of data.rows) {
      const item = document.createElement('div');
      item.className = 'field-report-row';
      const label = document.createElement('span');
      label.className = 'field-report-row-name';
      // 同一台设备当天多次结案时只占一行，记录条数写在设备名后面。
      label.textContent = row.count > 1 ? row.label + ' · ' + row.count + ' 条记录' : row.label;
      item.append(label);
      // 合并后仍逐条保留删除入口，用拍摄时间区分是哪一次出的报告。
      const records = Array.isArray(row.records) && row.records.length ? row.records : [row];
      for (const record of records) {
        if (!record.delete_token) continue;
        const del = document.createElement('button');
        del.type = 'button';
        del.className = 'field-touch-action danger field-report-delete';
        del.textContent = fieldText(records.length > 1 && record.time ? record.time + ' 删除' : '删除');
        del.setAttribute('aria-label', fieldText('删除') + ' ' + (record.label || row.label) +
          (records.length > 1 && record.time ? ' ' + record.time : ''));
        del.addEventListener('click', () => confirmDeleteRepairRecord(record.delete_token, record.label || row.label, date));
        item.append(del);
      }
      list.append(item);
    }
    if (data.rows.length) {
      const controls = document.createElement('div');
      controls.className = 'field-report-export-controls';
      const language = document.createElement('select');
      language.className = 'field-report-language';
      language.setAttribute('aria-label', fieldText('导出语言'));
      [['original', '原语言'], ['english', 'AI 翻译成英文']].forEach(([value, label]) => {
        const option = document.createElement('option');
        option.value = value;
        option.textContent = fieldText(label);
        language.append(option);
      });
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'field-touch-action field-report-export';
      button.textContent = fieldText('生成并下载合并维修日报 Excel') + ' · ' + (data.record_count ?? data.rows.length);
      button.addEventListener('click', async () => {
        if (button.disabled) return;
        button.disabled = true;
        language.disabled = true;
        button.textContent = fieldText('正在创建下载任务…');
        try {
          const exportUrl = '/api/field/orders/' + order.id + '/chiller-reports/export-jobs';
          const startTask = () => requestAPI(exportUrl, {
            method:'POST', headers:{'Content-Type':'application/json', 'X-Field-Token':profile.csrf},
            body:JSON.stringify({date, language:language.value}),
          });
          let started = await startTask();
          let task = await started.json().catch(() => ({}));
          if (started.status === 403 && task.code === 'csrf_expired') {
            const sessionResponse = await requestAPI('/api/field/session', {cache:'no-store'});
            const live = sessionResponse.ok ? await sessionResponse.json().catch(() => null) : null;
            if (!live || live.user?.id !== profile.user.id) throw new Error('登录已过期，请重新登录后导出。');
            profile.csrf = live.csrf;
            try { localStorage.setItem(SESSION_KEY, JSON.stringify(profile)); } catch (_) {}
            started = await startTask();
            task = await started.json().catch(() => ({}));
          }
          if (started.status === 401 || started.redirected) throw new Error('登录已过期，请重新登录后导出。');
          if (started.status === 403) throw new Error(task.error || '没有该工单的导出权限，请重新登录或联系管理员。');
          if (!started.ok || !task.status_url || !task.download_url) throw new Error(task.error || '下载任务服务暂时不可用，请稍后重试。');
          button.textContent = fieldText('正在生成合并 Excel…') + ' 0%';
          while (true) {
            await new Promise(resolve => window.setTimeout(resolve, 1800));
            const response = await requestAPI(task.status_url);
            const state = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(state.error || '读取下载进度失败。');
            if (state.status === 'failed') throw new Error(state.error || '维修日报生成失败。');
            if (state.status === 'completed') {
              const link = document.createElement('a');
              link.className = 'field-touch-action field-report-export';
              link.href = task.download_url;
              link.textContent = fieldText('维修日报已生成，点击下载 Excel');
              button.replaceWith(link);
              return;
            }
            button.textContent = fieldText('正在生成合并 Excel…') + ' ' + (state.progress || 0) + '%';
          }
        } catch (error) {
          button.disabled = false;
          language.disabled = false;
          button.textContent = fieldText('生成并下载合并维修日报 Excel') + ' · ' + (data.record_count ?? data.rows.length);
          window.alert(fieldText(error.message || '维修日报生成失败，请稍后重试。'));
        }
      });
      controls.append(language, button);
      list.append(controls);
    } else list.textContent = fieldText('所选日期暂无可导出的维修报告。');
  }
  let pendingDeleteRepair = null;
  function confirmDeleteRepairRecord(token, label, date) {
    if ($('confirmDeleteRepairRecord').disabled || $('deleteRepairRecordDialog').open) return;
    pendingDeleteRepair = {token, orderId:chosenOrder()?.id, date};
    $('deleteRepairRecordLabel').textContent = label;
    $('deleteRepairRecordDate').textContent = date;
    $('deleteRepairRecordDialog').showModal();
  }
  let pendingDeleteOpenRepair = null;
  $('deletePendingRepair').addEventListener('click', () => {
    const repair = pendingRepairRows.find(row => row.id === $('pendingRepairs').value);
    if (!repair || taking || processingFiles || syncing) return;
    pendingDeleteOpenRepair = repair;
    $('deletePendingRepairLabel').textContent = [repair.position_number, repair.equipment_number, repair.container_number].filter(Boolean).join(' · ') || repair.id.slice(0, 8);
    $('deletePendingRepairDialog').showModal();
  });
  $('cancelDeletePendingRepair').addEventListener('click', () => $('deletePendingRepairDialog').close());
  $('confirmDeletePendingRepair').addEventListener('click', async () => {
    const repair = pendingDeleteOpenRepair, order = chosenOrder();
    if (!repair || !order) return;
    const button = $('confirmDeletePendingRepair');
    button.disabled = true;
    try {
      const response = await requestAPI('/api/field/orders/' + order.id + '/repair-records', {
        method:'POST', headers:{'Content-Type':'application/json', 'X-Field-Token':profile.csrf},
        body:JSON.stringify({id:repair.id, action:'delete_pending'}),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) throw new Error(result.error || '删除失败，请刷新后重试。');
      const drafts = (await queued()).filter(photo => photo.order_id === order.id && photo.equipment_session === repair.id);
      if (drafts.length) await withDB(db => new Promise((resolve, reject) => {
        const tx = db.transaction('photos', 'readwrite'), store = tx.objectStore('photos');
        for (const photo of drafts) store.delete(photo.client_id);
        tx.oncomplete = resolve; tx.onerror = () => reject(tx.error); tx.onabort = () => reject(tx.error || new Error('本机照片删除失败'));
      }));
      for (const photo of drafts) if (photo.preview_url) URL.revokeObjectURL(photo.preview_url);
      localStorage.removeItem(repairDraftKey(repair));
      if (activeRepair?.id === repair.id) {
        showRepair(null);
        resetDevice();
        batch = null;
        setKindChoiceActive(null);
      }
      $('deletePendingRepairDialog').close();
      pendingDeleteOpenRepair = null;
      notice(''); // 列表刷新即为成功反馈，不占用顶部空间。
      await refreshPendingRepairs();
      await renderQueue();
    } catch (error) {
      notice(error.message, true);
    } finally {
      button.disabled = false;
    }
  });
  function closeDeleteRepairRecord() {
    pendingDeleteRepair = null;
    $('deleteRepairRecordDialog').close();
  }
  $('cancelDeleteRepairRecord').addEventListener('click', closeDeleteRepairRecord);
  $('deleteRepairRecordDialog').addEventListener('cancel', event => {
    if ($('confirmDeleteRepairRecord').disabled) event.preventDefault();
    else pendingDeleteRepair = null;
  });
  $('confirmDeleteRepairRecord').addEventListener('click', async () => {
    const selection = pendingDeleteRepair;
    const button = $('confirmDeleteRepairRecord');
    const cancel = $('cancelDeleteRepairRecord');
    if (!selection || button.disabled) return;
    button.disabled = cancel.disabled = true;
    try {
      const response = await requestAPI('/api/field/repairs/record/delete', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Field-Token': profile.csrf},
        body: JSON.stringify({token:selection.token}),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) throw new Error(result.error || '删除失败，请刷新后重试。');
      closeDeleteRepairRecord();
      notice('');
      // The old progress-only refresh left the stale delete button and export
      // count visible. Invalidate any older GET and redraw the actual list.
      if (chosenOrder()?.id === selection.orderId && $('fieldReportDate').value === selection.date) {
        const list = $('fieldReportDownloads');
        list.textContent = fieldText('正在查询维修报告…');
        try {
          await loadChillerReports(true);
        } catch (error) {
          if (chosenOrder()?.id === selection.orderId && $('fieldReportDate').value === selection.date) {
            list.textContent = fieldText(error.message);
          }
        }
      }
    } catch (error) {
      notice(error.message, true);
    } finally {
      button.disabled = cancel.disabled = false;
    }
  });
  function autoLoadChillerReports(latest = false) {
    if (!chosenOrder()) return;
    loadChillerReports(false, true, true, latest).catch(() => {});
  }
  function collapseReportFiles() {
    $('fieldReportDownloads').hidden = true;
    $('fieldReportList').setAttribute('aria-expanded', 'false');
    $('fieldReportList').textContent = fieldText('展开文件');
  }
  function changeReportDate() {
    if (!$('fieldReportDate').value) return;
    $('fieldReportDateText').textContent = $('fieldReportDate').value;
    $('fieldReportDownloads').replaceChildren();
    clearReportProgress();
    collapseReportFiles();
    autoLoadChillerReports();
  }
  $('fieldReportDate').addEventListener('change', changeReportDate);
  $('fieldReportList').addEventListener('click', async () => {
    const button = $('fieldReportList');
    const list = $('fieldReportDownloads');
    if (!list.hidden) { collapseReportFiles(); return; }
    list.hidden = false;
    button.setAttribute('aria-expanded', 'true');
    button.textContent = fieldText('收起文件');
    const orderId = chosenOrder()?.id;
    const date = syncReportDate();
    button.disabled = true;
    list.textContent = fieldText('正在查询维修报告…');
    try {
      await loadChillerReports();
    } catch (error) {
      if (chosenOrder()?.id === orderId && $('fieldReportDate').value === date) {
        list.textContent = error.message;
      }
    } finally {
      button.disabled = false;
    }
  });
  $('fieldReportAlarm').addEventListener('click', () => {
    $('repairFault').value = $('fieldReportFault').value;
    if (readyForController()) openCamera(true, true);
  });
  $('fieldReportFault').addEventListener('input', () => {
    $('repairFault').value = $('fieldReportFault').value;
    saveRepairDraft();
  });
  $('fieldReportResult').addEventListener('input', () => {
    $('repairResult').value = $('fieldReportResult').value;
    saveRepairDraft();
  });
  for (const id of Object.values(serviceFields)) $(id).addEventListener('input', saveRepairDraft);

  function showRepair(repair, phase = 'before') {
    const previousRepairId = activeRepair?.id;
    const typedWork = $('repairWork').value.trim();
    const typedResult = $('repairResult').value.trim();
    activeRepair = repair ? {...repair, repair_phase:phase} : null;
    // Older repair sessions may have been saved before their order type was recognized.
    if (activeRepair && !activeRepair.job_mode && orderJobMode() === 'repair') {
      activeRepair.job_mode = 'repair';
    }
    repairStartId = null;
    deviceSession = null;
    $('repairEquipment').hidden = true;
    document.body.classList.remove('device-entry-open');
    const phasePicker = $('repairPhasePicker'); if (phasePicker) phasePicker.hidden = !repair;
    $('repairResultFields').hidden = !repair;
    $('repairSummaryPosition').textContent = repair?.position_number || '—';
    $('repairSummaryContainer').textContent = repair?.container_number || '—';
    $('repairSummaryNumber').textContent = repair?.equipment_number || '—';
    $('repairSummaryModel').textContent = repair?.equipment_model || '—';
    $('repairSummaryWarrantyInfo').textContent = repair?.manufacturer_warranty_info || chosenOrder()?.manufacturer_warranty_info || '—';
    $('startRepair').disabled = false;
    $('scanRepairFault').disabled = false;
    $('clearRepairFault').disabled = false;
    for (const id of ['equipmentNumber','equipmentModel','positionNumber','containerNumber','repairFault']) {
      $(id).readOnly = id !== 'repairFault' && Boolean(repair);
    }
    $('noEquipmentNumber').disabled = Boolean(repair);
    $('recognizeDevice').disabled = Boolean(repair);

    $('completeRepair').disabled = !repair;
    // 重新拍摄同一台设备的照片时不能清空已输入的工作内容；换记录时显示这条记录已保存的内容。
    const sameRepair = Boolean(repair && previousRepairId && repair.id === previousRepairId);
    // 结案整句优先；老记录没有时用原工作内容回填，历史数据仍可读。
    const storedHandling = repair?.fault_handling || repair?.work_content || '';
    $('repairWork').value = sameRepair && typedWork ? typedWork : storedHandling;
    $('repairResult').value = sameRepair && typedResult ? typedResult : (repair?.result || '');
    if (repair) $('repairFault').value = repair.fault || '';
    if (!sameRepair) {
      activeServiceStep = '';
      renderServiceSteps();
      for (const [name, id] of Object.entries(serviceFields)) $(id).value = repair?.service_details?.[name] || (name === 'product_model' ? '15Kw' : '');
    }
    $('fieldReportFault').value = repair ? $('repairFault').value : '';
    $('fieldReportResult').value = repair ? $('repairResult').value : '';
    updateRepairPhase();
    updateJobMode();
    updateCloseGuide();
    if (repair) {
      $('equipmentNumber').closest('fieldset').classList.remove('locked');
      $('equipmentNumber').value = repair.equipment_number;
      $('equipmentModel').value = repair.equipment_model;
      $('positionNumber').value = repair.position_number;
      $('containerNumber').value = repair.container_number;
      $('noEquipmentNumber').checked = !repair.equipment_number;
      $('equipmentNumber').disabled = false;
      // 接手别人未完成的维修时，施工员（维修人）默认用当前登录的新维修人；
      // 用户如果已经主动选了其他施工员，则保留用户的选择。
      if (repair.is_mine === false && (!$('technicianSelect').value || $('technicianSelect').value === String(repair.user_id))) {
        $('technicianSelect').value = String(profile.user.id);
      }
    }
    updateWarrantySelection(activeRepair);
    renderCameraDeviceInfo();
    refreshCaptureAvailability();
  }
  function clearFaultPhotos() {
    for (const photo of faultPhotos) URL.revokeObjectURL(photo.preview);
    faultPhotos = [];
    showFaultAlbumStatus('');
    $('repairFaultPhotos').replaceChildren();
    $('repairFaultPhotos').hidden = true;
  }
  function updateRepairPhase() {
    const phase = activeRepair?.repair_phase || 'before';
    const camBefore = $('repairBefore'); if (camBefore) camBefore.setAttribute('aria-pressed', String(phase === 'before'));
    const camAfter = $('repairAfter'); if (camAfter) camAfter.setAttribute('aria-pressed', String(phase === 'after'));
    const formBefore = $('formRepairBefore'); if (formBefore) formBefore.setAttribute('aria-pressed', String(phase === 'before'));
    const formAfter = $('formRepairAfter'); if (formAfter) formAfter.setAttribute('aria-pressed', String(phase === 'after'));
    // 「初始状态」故障录入整块（含 T 识别手操器）已下线，不再显示。
    const repairControls = $('repairControls'); if (repairControls) repairControls.hidden = true;
    $('repairOutcomeFields').hidden = phase !== 'after';
    $('repairStage').textContent = fieldText(phase === 'after' ? '当前拍摄：处置结果' : '当前拍摄：初始状态');
  }
  function setRepairPhase(phase) {
    if (!activeRepair || taking || processingFiles || syncing || ocrBusy) return false;
    activeRepair.repair_phase = phase;
    if (deviceSession) deviceSession.repair_phase = phase;
    updateRepairPhase();
    saveRepairDraft();
    return true;
  }
  const camBefore = $('repairBefore'); if (camBefore) camBefore.addEventListener('click', () => setRepairPhase('before'));
  const camAfter = $('repairAfter'); if (camAfter) camAfter.addEventListener('click', () => setRepairPhase('after'));
  const formBefore = $('formRepairBefore'); if (formBefore) formBefore.addEventListener('click', () => setRepairPhase('before'));
  const formAfter = $('formRepairAfter'); if (formAfter) formAfter.addEventListener('click', () => setRepairPhase('after'));
  const afterPhotoBtn = $('repairAfterPhoto'); if (afterPhotoBtn) afterPhotoBtn.addEventListener('click', () => {
    if (activeRepair) { setCaptureMode('camera'); openCamera(); }
  });
  async function repairRequest(order, body) {
    const options = body ? {method:'POST', headers:{'Content-Type':'application/json','X-Field-Token':profile.csrf},
      body:JSON.stringify(body)} : {cache:'no-store'};
    const response = await requestAPI('/api/field/orders/'+order.id+'/repair-records', options);
    const result = await response.json().catch(()=>({}));
    if (!response.ok) throw new Error(result.error || '无法保存或读取维修记录，请检查网络。');
    return result;
  }
  let pendingRepairRequestNumber = 0, pendingRepairsLoading = 0, pendingRepairOrderKey = '';
  const pendingRepairRefreshMs = 15000;
  function canRefreshPendingRepairs() {
    return identityReady && profile && chosenOrder() && navigator.onLine && !document.hidden &&
      document.body.dataset.panel === 'camera' && !cameraSelection && !taking && !processingFiles &&
      !captureContext && !syncing && !ocrBusy && !manualUploadInProgress && !repairClosing &&
      !faultPhotos.length && !$('startRepair').disabled && !$('saveDevice').disabled &&
      !document.querySelector('dialog[open]') && document.activeElement !== $('pendingRepairs');
  }
  function autoRefreshPendingRepairs() {
    if (!canRefreshPendingRepairs() || pendingRepairsLoading) return;
    refreshPendingRepairs({background:true}).catch(() => {});
  }
  async function refreshPendingRepairs({background=false} = {}) {
    const order = chosenOrder();
    const requestNumber = ++pendingRepairRequestNumber;
    const accountId = profile?.user.id;
    const orderKey = order && profile ? accountId + ':' + order.id : '';
    const picker = $('pendingRepairs');
    if (pendingRepairOrderKey !== orderKey) {
      pendingRepairOrderKey = orderKey;
      pendingRepairRows = [];
      picker.replaceChildren(new Option(fieldText('选择维修记录'),''));
      $('emptyRepairList').hidden = true;
      $('deletePendingRepair').disabled = true;
    }
    if (!order || !profile) return;
    const prefix = 'field-repair:' + orderKey + ':';
    const localDrafts = Object.keys(localStorage).filter(key => key.startsWith(prefix))
      .map(key => { try { return JSON.parse(localStorage.getItem(key)); } catch (_) { return null; } })
      .filter(draft => draft?.repair);
    let rows = localDrafts.filter(draft => !draft.no_longer_pending).map(draft => draft.repair);
    let authoritative = false;
    pendingRepairsLoading++;
    try {
      if (navigator.onLine) {
        try {
          const result = await repairRequest(order);
          if (!Array.isArray(result.rows)) throw new Error('无法保存或读取维修记录，请检查网络。');
          rows = result.rows;
          authoritative = true;
        } catch (error) {
          // Background failures must never replace a live list with stale drafts.
          if (background || !rows.length) throw error;
        }
      }
      if (requestNumber !== pendingRepairRequestNumber || profile?.user.id !== accountId ||
          chosenOrder()?.id !== order.id || (background && !canRefreshPendingRepairs())) return;
      const selected = activeRepair?.id || picker.value;
      const options = [['', fieldText('选择维修记录')], ...rows.map(row => {
        const label = [row.position_number,row.equipment_number,row.container_number].filter(Boolean).join(' · ') || row.id.slice(0,8);
        const owner = row.is_mine === false && row.owner_name ? ' · ' + fieldText('维修人员') + ' ' + row.owner_name : '';
        return [row.id,label + owner];
      })];
      const existing = Array.from(picker.options, option => [option.value,option.text]);
      pendingRepairRows = rows;
      if (JSON.stringify(existing) !== JSON.stringify(options)) {
        picker.replaceChildren(...options.map(([id,label]) => new Option(label,id)));
      }
      picker.value = rows.some(row => row.id === selected) ? selected : '';
      $('emptyRepairList').hidden = rows.length > 0;
      const selectedRepair = rows.find(row => row.id === picker.value);
      $('deletePendingRepair').disabled = !selectedRepair || selectedRepair.can_delete === false;
      // A record absent from a successful server response is no longer open.
      // Preserve local report/photo drafts; do not restore it from an offline cache.
      if (authoritative) {
        const active = activeRepair;
        if (active && active.order_id === order.id && !rows.some(row => row.id === active.id) && canRefreshPendingRepairs() &&
            !document.activeElement?.matches('input, textarea, select, [contenteditable="true"]')) {
          if (await switchRepair(null)) notice('当前设备已不在维修中，本机草稿已保留。', true);
        }
        const known = new Set(rows.map(row => row.id));
        for (const id of new Set([...localDrafts.map(draft => draft.repair.id), active?.id].filter(Boolean))) {
          if (known.has(id)) continue;
          const key = prefix + id;
          try {
            const draft = JSON.parse(localStorage.getItem(key) || 'null');
            if (draft && !draft.no_longer_pending) localStorage.setItem(key, JSON.stringify({...draft, no_longer_pending:true}));
          } catch (_) { /* Leave an unreadable draft untouched. */ }
        }
      }
    } finally {
      pendingRepairsLoading--;
    }
  }
  $('loadPendingRepairs').addEventListener('click', () => refreshPendingRepairs().catch(error=>notice(error.message,true)));
  $('pendingRepairs').addEventListener('change', () => {
    $('pendingRepairs').blur();
    const selectedRepair = pendingRepairRows.find(row => row.id === $('pendingRepairs').value);
    $('deletePendingRepair').disabled = !selectedRepair || selectedRepair.can_delete === false;
    if (taking || processingFiles || captureContext || syncing) return;
    const repair = pendingRepairRows.find(row=>row.id === $('pendingRepairs').value);
    stopCamera();
    switchRepair(repair ? {...repair,order_id:chosenOrder().id} : null).then(switched => {
      if (!switched) $('pendingRepairs').value = activeRepair?.id || '';
      const current = pendingRepairRows.find(row => row.id === $('pendingRepairs').value);
      $('deletePendingRepair').disabled = !current || current.can_delete === false;
    });
  });
  async function saveRepair(initialSetup = false) {
    const order = chosenOrder();
    if (!order || !profile || $('startRepair').disabled || taking || processingFiles || captureContext || syncing) return;
    const missing = missingDeviceFields();
    if (missing.length) {
      updateDeviceGuide();
      $(missing[0][0]).focus();
      return false;
    }
    const repair = {job_mode: activeRepair ? activeRepair.job_mode || '' : orderJobMode(), id:activeRepair?.id || repairStartId || (repairStartId = key()), order_id:order.id,
      equipment_number:$('equipmentNumber').value.trim(), equipment_model:$('equipmentModel').value.trim(),
      position_number:$('positionNumber').value.trim(), container_number:$('containerNumber').value.trim(),
      fault:$('repairFault').value.trim(), no_equipment_number:$('noEquipmentNumber').checked,
      manufacturer_warranty_years:order.manufacturer_warranty_years, maintenance_date:activeRepair?.maintenance_date || localDate()};
    // 故障现象可在结案时随「故障现象及处理」一次填写，初始状态不再强制。
    const button = $(initialSetup ? 'saveDevice' : 'startRepair');
    if (button.disabled) return; button.disabled = true;
    try {
      const result = await repairRequest(order, activeRepair ? {...repair, action:'update_device'} : {...repair, action:'start_device'});
      if (result.id && result.id !== repair.id) repair.id = result.id;
      if (chosenOrder()?.id !== order.id) return;
      stopCamera();
      for (const photo of (await queued()).filter(item => item.photo_type === 'equipment' && !item.repair_phase && item.order_id === order.id && inCurrentDeviceBatch(item))) {
        await storePhoto({...photo, pending_device:false, equipment_session:repair.id, repair_phase:isDeviceInfoPhoto(photo) ? '' : 'before', awaiting_watermark:true,
          equipment_number:repair.equipment_number, equipment_model:repair.equipment_model,
          position_number:repair.position_number, container_number:repair.container_number, no_equipment_number:repair.no_equipment_number});
      }
      clearFaultPhotos();
      showRepair({...activeRepair, ...repair}, activeRepair?.repair_phase || 'before');
      if (initialSetup) {
        clearNameplatePreview();
        const next = repair.job_mode === 'repair' ? $('fieldReportFault') : $('shutterButton');
        next.focus();
      }
      saveRepairDraft();
      notice('');
      await renderQueue();
      refreshPendingRepairs().catch(() => {});
      return true;
    } catch(error) {
      showActionGuide(initialSetup ? 'fieldDeviceGuide' : 'fieldCloseGuide', error.message, {error:true});
      return false;
    } finally { button.disabled = false; }
  }
  $('startRepair').addEventListener('click', () => saveRepair());
  $('saveDevice').addEventListener('click', () => uploadDevicePhotos({save:true}));
  $('repairEquipment').addEventListener('input', updateDeviceGuide);
  $('repairEquipment').addEventListener('change', updateDeviceGuide);
  async function uploadDevicePhotos({save = false, includeOther = false} = {}) {
    if (manualUploadInProgress || syncing || taking || processingFiles || repairClosing) return;
    manualUploadInProgress = true;
    const guide = $('draftCard').hidden ? 'fieldCloseGuide' : 'fieldUploadGuide';
    try {
      const order = chosenOrder();
      const drafts = await queued();
      const current = drafts.filter(photo => photo.pending_device && order
        && photo.order_id === order.id && inCurrentDeviceBatch(photo));
      if (save || (addingDevice() && current.length)) {
        if (!await saveRepair(true)) return;
      }
      const repair = activeRepair;
      const ready = (await queued()).filter(photo => !photo.pending_device
        && (includeOther || (repair && photo.equipment_session === repair.id)));
      if (!ready.length) {
        if (drafts.some(photo => photo.pending_device) && !(save && !current.length)) {
          showActionGuide(guide, '有设备照片尚未保存设备。请回到原工单，补齐并保存设备后上传。', {error:true});
        }
        return;
      }
      if (!navigator.onLine) {
        showActionGuide(guide, '照片已保存在手机，联网后点「上传照片」。', {error:true});
        return;
      }
      showActionGuide(guide, '正在上传照片，请稍候。');
      const devicePhotos = repair ? ready.filter(photo => photo.equipment_session === repair.id && photo.awaiting_watermark) : [];
      if (devicePhotos.length) await applyGroupWatermark(devicePhotos, repair);
      await syncQueue(null, includeOther ? null : repair.id);
      const before = new Set(ready.map(photo => photo.client_id));
      const left = (await queued()).filter(photo => before.has(photo.client_id));
      if (left.length) {
        showActionGuide(guide, left.find(photo => photo.error)?.error || '照片仍保存在手机，请重试上传。', {error:true});
      } else {
        showActionGuide(guide, '');
      }
    } catch (error) {
      showActionGuide(guide, '照片仍保存在手机。' + error.message, {error:true});
    } finally {
      manualUploadInProgress = false;
    }
  }
  function repairDraftKey(repair) {
    return 'field-repair:' + profile.user.id + ':' + repair.order_id + ':' + repair.id;
  }
  function saveRepairDraft() {
    if (!activeRepair || !profile) return;
    const draft = {batch, repair: {...activeRepair, fault:$('repairFault').value,
      fault_handling:$('repairWork').value, work_content:$('repairWork').value, result:$('repairResult').value, service_details:serviceDetails()}};
    localStorage.setItem(repairDraftKey(activeRepair), JSON.stringify(draft));
  }
  for (const id of ['repairFault', 'repairWork', 'repairResult']) {
    $(id).addEventListener('input', saveRepairDraft);
  }
  async function switchRepair(repair) {
    if (taking || processingFiles || syncing || ocrBusy || $('startRepair').disabled || $('saveDevice').disabled || repairClosing) return false;
    if (!activeRepair && batch?.type === 'equipment' && (await queued(batch.id)).length) {
      notice('请先保存或处理当前设备的草稿照片。', true);
      return false;
    }
    clearFaultPhotos();
    saveRepairDraft();
    stopCamera();
    clearRecentCaptures();
    const saved = repair && JSON.parse(localStorage.getItem(repairDraftKey(repair)) || 'null');
    batch = saved?.batch || {id:key(), type:'equipment', actual_start:Date.now(), watermark_start:null};
    const current = saved?.repair || repair;
    showRepair(current, current?.repair_phase || 'before');
    setKindChoiceActive(current ? batch.type : null);
    if (!current) { resetDevice(); $('repairFault').value = ''; }
    $('pendingRepairs').value = current?.id || '';
    renderQueue();
    return true;
  }
  function missingRepairFields(details, result) {
    return [
      ['fieldReportFault', '故障现象', $('repairFault').value.trim()],
      ['fieldReportAnalysis', '分析与方案', details.analysis],
      [$('fieldReportSteps').querySelector('textarea') || $('fieldAddStep'), '维修步骤', details.steps],
      ['fieldReportResult', '试机结果或无法复测的原因', result],
      ['fieldReportWarranty', '质保初判', details.warranty],
    ].filter(([, , value]) => !value);
  }
  function markMissingRepairFields(missing) {
    document.querySelectorAll('#fieldRepairDetails .field-required-missing').forEach(label => label.classList.remove('field-required-missing'));
    const labelFor = {
      '故障现象': () => document.querySelector('label[for="fieldReportFault"]'),
      '分析与方案': () => $('fieldReportAnalysis').closest('label'),
      '试机结果或无法复测的原因': () => $('fieldReportResult').closest('label'),
      '质保初判': () => $('fieldReportWarranty').closest('label'),
      '维修步骤': () => $('fieldReportStepsLabel'),
    };
    for (const [, title] of missing) labelFor[title]?.()?.classList.add('field-required-missing');
  }
  function updateCloseGuide() {
    if (activeRepair?.job_mode !== 'repair') {
      markMissingRepairFields([]);
      showActionGuide('fieldCloseGuide', '');
      return;
    }
    const required = missingRepairFields(serviceDetails(), $('repairResult').value.trim());
    markMissingRepairFields(required);
    showActionGuide('fieldCloseGuide', '');
  }
  $('fieldRepairDetails').addEventListener('input', updateCloseGuide);
  $('fieldRepairDetails').addEventListener('change', updateCloseGuide);
  let repairClosing = false;
  async function closeRepairGroup() {
    const repair = activeRepair, order = chosenOrder(), button = $('completeRepair');
    if (!repair || !order || taking || processingFiles || syncing || button.disabled) return;
    const mode = activeRepair.job_mode || '';
    const details = serviceDetails();
    const handling = mode === 'batch' ? '更换 5 个保险丝' : mode === 'repair'
      ? [details.analysis, details.steps].filter(Boolean).join('\n') : $('repairWork').value.trim();
    const result = $('repairResult').value.trim();
    const required = missingRepairFields(details, result);
    if (mode === 'repair' && required.length) {
      markMissingRepairFields(required);
      required[0][0]?.scrollIntoView?.({block:'center', behavior:'smooth'});
      required[0][0]?.focus?.({preventScroll:true});
      return;
    }
    markMissingRepairFields([]);
    showActionGuide('fieldCloseGuide', '');
    if (mode === 'repair') $('repairWork').value = handling;
    repairClosing = true;
    button.disabled = true;
    try {
      const photos = (await queued()).filter(photo => photo.order_id === order.id && photo.equipment_session === repair.id);
      if (!(await showGroupConfirm(photos, {closingRepair:true}))) return;
      const fields = {...ensureGroupPending(), fault_handling:handling, work_content:handling};
      await repairRequest(order, {...fields, id:repair.id, action:'update_device'});
      Object.assign(repair, {equipment_number:fields.equipment_number, equipment_model:fields.equipment_model,
        position_number:fields.position_number, container_number:fields.container_number, fault:fields.fault});
      $('repairFault').value = fields.fault;
      saveRepairDraft();
      await applyGroupWatermark(photos, fields);
      // 结案是状态动作，不要求本组照片全部传完：先尝试上传本组草稿，未传成功的留在本机，
      // 稍后随普通上传通道（重试上传）补传，后端按会话挂回这条记录，结案不影响后续上传。
      await syncQueue(null, repair.id);
      if (mode === 'repair' && (await queued()).some(photo => photo.equipment_session === repair.id)) {
        showActionGuide('fieldCloseGuide', '维修记录已暂存。请先完成照片上传，再结案。', {error:true});
        return;
      }
      await repairRequest(order, {id:repair.id, action:'complete', fault:fields.fault, fault_handling:handling, work_content:handling, result, service_report:details});
      localStorage.removeItem(repairDraftKey(repair));
      showRepair(null);
      batch = null;
      resetDevice();
      captureTags = new Set();
      const tagInputRow = $('cameraTagInputRow'); if (tagInputRow) tagInputRow.hidden = true;
      $('repairFault').value = '';
      await refreshPendingRepairs();
      if (mode) {
        try { await loadChillerReports(mode === 'repair'); }
        catch (error) { notice(error.message, true); }
      }
      if (mode === 'batch') $('nextDevice').click();
    } catch (error) { showActionGuide('fieldCloseGuide', error.message, {error:true}); }
    finally { repairClosing = false; button.disabled = !activeRepair; }
  }
  $('completeRepair').addEventListener('click', closeRepairGroup);
  $('scanRepairFault').addEventListener('click', () => { if (readyForController()) openCamera(true, true); });
  $('readRepairFault').addEventListener('click', () => recognizeDevice(false, true));

  $('cancelRecognize').addEventListener('click', () => { recognizeCancelled = true; recognizeAbort?.abort(); hideRecognizeProgress(); });
  $('overlayRetry').addEventListener('click', () => { const file = recognizeKind === 'fault' ? faultBlob : nameplateBlob; if (file) (recognizeKind === 'fault' ? recognizeFaultFile : recognizeNameplateFile)(file); });
  $('overlayManual').addEventListener('click', () => { hideRecognizeProgress(); if (recognizeKind === 'fault') $('repairFault').focus(); else { $('equipmentNumber').disabled = false; $('equipmentNumber').focus(); } });
  $('confirmRecognizedNumber').addEventListener('click', () => {
    const value = $('recognizedNumber').textContent.trim();
    if (value) {
      $('equipmentNumber').disabled = false; $('noEquipmentNumber').checked = false;
      $('equipmentNumber').value = value;
    }
    const model = $('recognizedModel').textContent.trim();
    if (model) $('equipmentModel').value = model;
    deviceSession = null; $('recognitionDialog').close();
    $('nameplatePending').hidden = true; $('nameplatePendingConfirm').hidden = true;
    updateDeviceGuide();
    notice(value && model ? '已填入设备编号和型号，请核对。' : '已填入识别结果，请补充另一项。');
  });
  $('openNameplatePreview').addEventListener('click', () => {
    const src = nameplateDrawnUrl || nameplatePreview;
    if (!src) return;
    $('nameplatePreviewImage').src = src;
    $('retryPreviewNameplate').disabled = !nameplateBlob || Boolean(activeRepair);
    $('nameplatePreviewDialog').showModal();
  });
  $('closeNameplatePreview').addEventListener('click', () => $('nameplatePreviewDialog').close());
  $('retryPendingNameplate').addEventListener('click', retryPendingNameplate);
  $('retryPreviewNameplate').addEventListener('click', retryPendingNameplate);
  $('nameplatePendingConfirm').addEventListener('click', () => {
    if ($('recognitionDialog').open) return;
    if (!$('recognizedNumber').textContent.trim() && nameplateBlob) { recognizeNameplateFile(nameplateBlob); return; }
    openRecognitionPage();
  });
  $('retryRecognitionFile').addEventListener('change', () => { const [file] = chosenFiles($('retryRecognitionFile')); $('recognitionDialog').close(); if (file) recognizeNameplateFile(file); });
  $('retrySamePhoto').addEventListener('click', () => {
    $('recognitionDialog').close();
    retryPendingNameplate();
  });
  $('retryAlbumFile').addEventListener('change', () => { const [file] = chosenFiles($('retryAlbumFile')); $('recognitionDialog').close(); if (file) recognizeNameplateFile(file); });
  let albumDestination = '';
  function chooseAlbumWatermark(destination) {
    if (taking || ocrBusy || syncing || !identityReady || !profile?.can_capture) return;
    if (destination === 'general' && !equipmentCaptureReady()) { refreshCaptureAvailability(); return; }
    albumDestination = destination;
    for (const id of ['albumFileWithWatermark','albumFileWithoutWatermark']) {
      $(id).multiple = destination === 'general' || destination === 'repair' || destination === 'device-info';
    }
    $('albumWatermarkChoice').showModal();
  }
  $('shutterButton').addEventListener('click', () => openCamera(false));
  $('cameraAlbumButton').addEventListener('click', () => chooseAlbumWatermark('general'));
  const repairAlbumBtn = $('repairAlbumButton'); if (repairAlbumBtn) repairAlbumBtn.addEventListener('click', () => chooseAlbumWatermark('repair'));
  $('cameraBarAlbumButton').addEventListener('click', () => {
    if (document.body.classList.contains('controller-camera')) chooseAlbumWatermark('fault');
    else if (document.body.classList.contains('recognition-mode')) chooseAlbumWatermark('nameplate');
    else chooseAlbumWatermark(addingDevice() ? 'device-info' : 'general');
  });
  for (const [id, addWatermark] of [['albumFileWithWatermark',true],['albumFileWithoutWatermark',false]]) {
    $(id).addEventListener('change', () => {
      const files = chosenFiles($(id)), destination = albumDestination;
      if (!files.length || !$('albumWatermarkChoice').open) return;
      $('albumWatermarkChoice').close();
      if (destination === 'fault') recognizeFaultFile(files[0], addWatermark);
      else if (destination === 'nameplate') recognizeNameplateFile(files[0], addWatermark);
      else if (destination === 'device-info') saveAlbumLikeCamera(files, addWatermark, true);
      else if (destination === 'general' || (destination === 'repair' && activeRepair)) saveAlbumLikeCamera(files, addWatermark);
    });
  }
  $('tagCancel').addEventListener('click', () => closeTagDialog(false));
  $('tagConfirm').addEventListener('click', () => closeTagDialog(true));
  $('manageTagAdd').addEventListener('click', addManagedTag);
  $('manageTagInput').addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); addManagedTag(); } });
  $('cameraTagAdd').addEventListener('click', addCameraTag);
  $('cameraTagInput').addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); addCameraTag(); } });
  $('tagDialog').addEventListener('cancel', event => { event.preventDefault(); closeTagDialog(false); });
  $('cancelGroupConfirm').addEventListener('click', () => { $('groupConfirmDialog').close(); groupConfirmResolve?.(false); groupConfirmResolve = null; });
  $('confirmGroupSave').addEventListener('click', async () => {
    if ($('confirmGroupSave').disabled) return;
    $('confirmGroupSave').disabled = true;
    try {
      const accepted = await acceptGroupTime();
      if (!accepted) return;
      $('groupConfirmDialog').close();
      groupConfirmResolve?.(true);
      groupConfirmResolve = null;
    } finally { $('confirmGroupSave').disabled = false; }
  });
  $('groupConfirmDialog').addEventListener('cancel', event => { event.preventDefault(); $('cancelGroupConfirm').click(); });
  $('manualRecognition').addEventListener('click', () => { $('recognitionDialog').close(); $('nameplatePending').hidden = true; $('nameplatePendingConfirm').hidden = true; $('equipmentNumber').focus(); });
  $('editGroupWatermark').addEventListener('click', async () => {
    const photo = ledgerPhotos[ledgerPhotoIndex];
    if (!photo?.batch_id) { notice('这张照片没有分组，不能整组重做水印。', true); return; }
    const sessionKey = String(photo.batch_id).split(':')[0];
    const group = ledgerPhotos.filter(item => item.batch_id && (item.batch_id === photo.batch_id || String(item.batch_id).split(':')[0] === sessionKey));
    const savedBatch = batch;
    batch = {id:photo.batch_id, session_id:sessionKey, type:photo.photo_type || 'equipment', pending:unionGroupFields(group.length ? group : [photo])};
    const accepted = await showGroupConfirm(group.length ? group : [photo], {inheritTyped: false});
    const fields = {...batch.pending};
    batch = savedBatch;
    if (!accepted) return;
    const response = await requestAPI('/api/field/photos/rewatermark', {method:'POST', headers:{'Content-Type':'application/json','X-Field-Token':profile.csrf}, body:JSON.stringify({batch_id:photo.batch_id, equipment_number:fields.equipment_number, equipment_model:fields.equipment_model, container_number:fields.container_number, position_number:fields.position_number, fault:fields.fault, watermark_start:fields.watermark_start || ''})});
    const result = await response.json().catch(() => ({}));
    if (!response.ok) { notice(result.error || '水印没有更新。', true); return; }
    notice('');
    await loadLedger();
  });
  $('saveLedgerPhotoType').addEventListener('click', async () => {
    const photo = ledgerPhotos[ledgerPhotoIndex];
    const select = $('ledgerPhotoTypeSelect');
    const value = select.value;
    if (!photo || !photo.id || !value) return;
    const button = $('saveLedgerPhotoType'); button.disabled = true;
    try {
      const payload = {};
      payload.photo_type = value;
      const response = await requestAPI('/api/field/photos/' + photo.id + '/type', {method:'POST', headers:{'Content-Type':'application/json','X-Field-Token':profile.csrf}, body:JSON.stringify(payload)});
      if (response.status === 401 || response.status === 403) { notice('没有权限修改照片类型。', true); return; }
      if (!response.ok) { const data = await response.json().catch(() => ({})); throw new Error(data.error || '保存失败，请稍后重试。'); }
      const data = await response.json();
      photo.photo_type = data.photo_type;
      notice('');
      openLedgerPhoto(ledgerPhotoIndex);
      loadLedger();
    } catch (error) { notice(error.message || '保存失败，请稍后重试。', true); }
    finally { button.disabled = false; }
  });
  $('deleteLedgerPhoto').addEventListener('click', async () => {
    const photo = ledgerPhotos[ledgerPhotoIndex];
    if (!photo || !photo.can_delete || !photo.delete_token) return;
    if (!window.confirm(fieldText('确定删除这张照片吗？删除后不可恢复。'))) return;
    const button = $('deleteLedgerPhoto'); button.disabled = true;
    try {
      const payload = {};
      payload.token = photo.delete_token;
      const response = await requestAPI('/api/field/photos/delete', {method:'POST', headers:{'Content-Type':'application/json','X-Field-Token':profile.csrf}, body:JSON.stringify(payload)});
      if (response.status === 401 || response.status === 403) { notice('没有权限删除照片。', true); return; }
      if (!response.ok) { const data = await response.json().catch(() => ({})); throw new Error(data.error || '删除失败，请稍后重试。'); }
      notice('');
      ledgerPhotos.splice(ledgerPhotoIndex, 1);
      if (!ledgerPhotos.length) { $('ledgerPhotoDialog').close(); }
      else { openLedgerPhoto(ledgerPhotoIndex); }
      loadLedger();
    } catch (error) { notice(error.message || '删除失败，请稍后重试。', true); }
    finally { button.disabled = false; }
  });
  async function saveLedgerPhotoToAlbum() {
    const photo = ledgerPhotos[ledgerPhotoIndex];
    if (!photo) return;
    try {
      const resp = await fetch(photo.preview);
      if (!resp.ok) throw new Error('load failed');
      const blob = await resp.blob();
      const ext = /\.[A-Za-z0-9]{1,8}$/.exec(String(photo.preview).split('?')[0])?.[0] || '.jpg';
      const name = (photo.order_number || 'photo') + '-' + (photo.id || ledgerPhotoIndex) + ext;
      const file = new File([blob], name, {type: blob.type || 'image/jpeg'});
      if (navigator.share && (!navigator.canShare || navigator.canShare({files: [file]}))) {
        await navigator.share({files: [file], title: name});
        notice('请在系统菜单中选择“存储图像”或“保存到照片”。');
        return;
      }
      const href = URL.createObjectURL(blob);
      const link = document.createElement('a'); link.href = href; link.download = name; link.click();
      setTimeout(() => URL.revokeObjectURL(href), 10000);
      notice('照片已交给手机保存；请在“下载”中确认并移入相册。');
    } catch (error) { if (error.name !== 'AbortError') notice('无法保存照片：' + error.message, true); }
  }
  $('saveLedgerPhoto').addEventListener('click', saveLedgerPhotoToAlbum);
  $('nextDevice').addEventListener('click', async () => {
    if (addingDevice()) return;
    const order = chosenOrder();
    if (!order) {
      showActionGuide('fieldJobGuide', '先选工单，再添加设备。', {error:true, focus:'orderSelect'});
      return;
    }
    if (await switchRepair(null)) {
      setCaptureMode('camera');
      clearNameplatePreview();
      $('repairEquipment').hidden = false;
      document.body.classList.add('device-entry-open');
      showActionGuide('fieldDeviceGuide', '');
      updateDeviceGuide();
      $('positionNumber').focus();
    }
  });
  $('deviceInfoAlbum').addEventListener('click', () => {
    if (requireDeviceLocation()) chooseAlbumWatermark('nameplate');
  });
  $('cancelDevice').addEventListener('click', () => {
    if (!addingDevice() || taking || processingFiles || ocrBusy || manualUploadInProgress) return;
    $('leaveDeviceDialog').showModal();
    $('saveDeviceAndLeave').focus();
  });
  $('saveDeviceAndLeave').addEventListener('click', () => {
    $('leaveDeviceDialog').close();
    void uploadDevicePhotos({save:true});
  });
  $('discardDeviceChanges').addEventListener('click', async () => {
    const discard = $('discardDeviceChanges');
    const save = $('saveDeviceAndLeave');
    const orderId = chosenOrder()?.id;
    discard.disabled = save.disabled = true;
    try {
      const photos = (await queued()).filter(photo => isDeviceInfoPhoto(photo)
        && photo.pending_device && photo.order_id === orderId && inCurrentDeviceBatch(photo));
      for (const photo of photos) await storePhoto(photo, true);
      $('leaveDeviceDialog').close();
      clearNameplatePreview();
      showRepair(null);
      resetDevice();
      $('nextDevice').focus();
      await renderQueue();
    } catch (error) {
      $('leaveDeviceDialog').close();
      showActionGuide('fieldDeviceGuide', error.message, {error:true});
    } finally {
      discard.disabled = save.disabled = false;
    }
  });
  $('leaveDeviceDialog').addEventListener('cancel', event => {
    if ($('discardDeviceChanges').disabled) event.preventDefault();
  });
  $('noEquipmentNumber').addEventListener('change', () => { $('equipmentNumber').disabled = $('noEquipmentNumber').checked; $('equipmentNumber').required = !$('noEquipmentNumber').checked; if ($('noEquipmentNumber').checked) $('equipmentNumber').value=''; deviceSession=null; });
  function resizePhotoNote() {
    const note = $('photoNote');
    if (!note.getClientRects().length) return;
    note.style.height = 'auto';
    const border = note.offsetHeight - note.clientHeight;
    note.style.height = note.scrollHeight + border + 'px';
  }
  $('photoNote').addEventListener('input', resizePhotoNote);
  window.addEventListener('resize', resizePhotoNote);
  $('repairFault').addEventListener('compositionstart', () => { $('repairFault').dataset.composing = '1'; });
  $('repairFault').addEventListener('compositionend', () => { delete $('repairFault').dataset.composing; limitFaultField(); });
  $('repairFault').addEventListener('input', limitFaultField);
  $('repairFault').addEventListener('blur', limitFaultField);
  $('equipmentNumber').addEventListener('input', () => { deviceSession=null; updateWarrantySelection(); setFieldText('deviceStatus','编号已修改，请点击“打开相机”确认。'); });
  $('positionNumber').addEventListener('input', () => { deviceSession=null; setFieldText('deviceStatus','位置号已修改，请点击“打开相机”确认。'); });
  $('containerNumber').addEventListener('input', () => { deviceSession=null; setFieldText('deviceStatus','集装箱号已修改，请点击“打开相机”确认。'); });
  $('orderSelect').addEventListener('input', () => chooseOrder($('orderSelect').value));
  $('orderSelect').addEventListener('change', () => chooseOrder($('orderSelect').value));
  $('orderSearch').addEventListener('input',renderOrders);
  $('refreshLocation').addEventListener('click', () => locate().catch(error => notice(error.message,true)));
  $('cameraMode').addEventListener('click', () => setCaptureMode('camera'));
  $('uploadMode').addEventListener('click', () => setCaptureMode('upload'));
  $('uploadKeepMode').addEventListener('click', () => { if (!wmBusy) setUploadWatermark(false); });
  $('uploadWatermarkMode').addEventListener('click', () => {
    if (wmBusy || taking || processingFiles) return;
    if (timeAuthorized) { setUploadWatermark(true); return; }
    pendingUploadWatermark = true;
    $('watermarkPassword').value = '';
    setFieldText('passwordStatus','请输入水印时间调整密码。');
    $('watermarkPasswordDialog').showModal();
    $('watermarkPassword').focus();
  });
  $('wmAdjust').addEventListener('input', renderWatermarkPanel);
  $('wmClear').addEventListener('click', () => { if (!wmBusy) clearWatermarkItems(); });
  $('wmUpload').addEventListener('click', uploadWatermarkItems);
  $('openCamera').addEventListener('click',()=>openCamera(false)); $('closeCamera').addEventListener('click',stopCamera);
  $('flipSafetyCamera').addEventListener('click',flipSafetyCamera);
  $('deleteAllDrafts').addEventListener('click', async () => {
    if (syncing || taking || processingFiles || deletingDrafts || !identityReady) return;
    const userId = profile.user.id;
    try {
      const photos = await queued();
      if (!photos.length || !identityReady || profile?.user.id !== userId || syncing || taking || processingFiles) return;
      deleteDraftSnapshot = {userId, ids:new Set(photos.map(photo => photo.client_id))};
      $('deleteAllDraftsCount').textContent = String(photos.length);
      $('confirmDeleteAllDrafts').disabled = false;
      $('deleteAllDraftsDialog').showModal();
    } catch(error) { notice('无法读取本机照片存储：'+error.message,true); }
  });
  $('cancelDeleteAllDrafts').addEventListener('click', () => { deleteDraftSnapshot = null; $('deleteAllDraftsDialog').close(); });
  $('deleteAllDraftsDialog').addEventListener('cancel', () => { deleteDraftSnapshot = null; });
  $('confirmDeleteAllDrafts').addEventListener('click', async () => {
    const snapshot = deleteDraftSnapshot;
    if (!snapshot || deletingDrafts || syncing || taking || processingFiles || !identityReady || profile?.user.id !== snapshot.userId) return;
    deletingDrafts = true; $('confirmDeleteAllDrafts').disabled = true;
    try {
      await withDB(async db => {
        if (!identityReady || profile?.user.id !== snapshot.userId) throw new Error('账号已改变，请重试。');
        await new Promise((resolve, reject) => {
          const tx = db.transaction('photos','readwrite'), storage = tx.objectStore('photos');
          const request = storage.openCursor();
          request.onsuccess = () => {
            const cursor = request.result;
            if (!cursor) return;
            if (cursor.value.user_id === snapshot.userId && snapshot.ids.has(cursor.value.client_id)) cursor.delete();
            cursor.continue();
          };
          tx.oncomplete = resolve; tx.onerror = () => reject(tx.error); tx.onabort = () => reject(tx.error || new Error('删除失败'));
        });
      });
      deleteDraftSnapshot = null; $('deleteAllDraftsDialog').close();
      if (draftSelection && snapshot.ids.has(draftSelection.client_id)) { draftSelection = null; $('draftDialog').close(); clearPreview(); }
    } catch(error) { notice('删除失败：'+error.message,true); $('confirmDeleteAllDrafts').disabled = false; }
    finally { deletingDrafts = false; await renderQueue(); }
  });
  let queueUploadRequested = false;
  $('retryUpload').addEventListener('click', async () => {
    if (queueUploadRequested || taking || processingFiles || syncing || deletingDrafts) return;
    queueUploadRequested = true;
    try {
      if (batch && !activeRepair && !addingDevice() && (await queued()).some(inCurrentDeviceBatch)) {
        await completeBatch();
        if (batch) return;
      }
      await uploadDevicePhotos({includeOther:true});
    } catch (error) {
      showActionGuide('fieldUploadGuide', error.message, {error:true});
    } finally {
      queueUploadRequested = false;
    }
  });
  $('reconcileDrafts').addEventListener('click', () => { reconcileStuckDrafts(); });
  $('reloadOrders').addEventListener('click',bootstrap);
  $('equipmentKind').addEventListener('click',()=>chooseKind('equipment'));
  $('arrivalKind').addEventListener('click',()=>chooseKind('arrival')); $('departureKind').addEventListener('click',()=>chooseKind('departure')); $('safetyKind').addEventListener('click',()=>chooseKind('safety'));
  $('adjustWatermarkTime').addEventListener('click',openWatermarkDialog);
  $('adjustDeviceWatermarkTime').addEventListener('click',openWatermarkDialog);
  $('verifyTimePassword').addEventListener('click',verifyTimePassword);
  $('confirmWatermarkTime').addEventListener('click',confirmWatermarkTime);
  $('watermarkPasswordForm').addEventListener('submit',event=>{event.preventDefault();verifyTimePassword();});
  $('cancelWatermarkPassword').addEventListener('click',cancelWatermarkPassword);
  $('watermarkPasswordDialog').addEventListener('cancel',event=>{event.preventDefault();cancelWatermarkPassword();});
  $('watermarkTimeForm').addEventListener('submit',event=>{event.preventDefault();});
  $('cancelWatermarkTime').addEventListener('click',cancelWatermarkTime);
  $('watermarkTimeDialog').addEventListener('cancel',event=>{event.preventDefault();cancelWatermarkTime();});
  $('retryFaultDraft').addEventListener('click', () => {
    const file = draftSelection?.stagedFault?.file;
    if (!file || activeRepair || ocrBusy) return;
    $('draftDialog').close();
    recognizeFaultFile(file);
  });
  $('retryNameplateDraft').addEventListener('click', () => {
    const photo = draftSelection;
    if (!photo || $('retryNameplateDraft').hidden || ocrBusy) return;
    const blob = photo.original_blob || photo.blob;
    if (!(blob instanceof Blob)) return;
    $('draftDialog').close();
    recognizeNameplateFile(blob, {saveDraft:false});
  });
  $('closeDraft').addEventListener('click',()=>$('draftDialog').close());
  async function deleteLocalDraft(photo) {
    if (!photo || syncing || taking || processingFiles || deletingDrafts || photo.user_id !== profile?.user.id) return;
    if (!window.confirm(fieldText('确认删除这张本机草稿照片？'))) return;
    deletingDrafts = true;
    try {
      await storePhoto(photo, true);
      if (draftSelection?.client_id === photo.client_id) {
        draftSelection = null;
        if ($('draftDialog').open) $('draftDialog').close();
      }
    } catch (error) { notice('删除失败：'+error.message, true); }
    finally { deletingDrafts = false; await renderQueue(); }
  }
  $('deleteDraft').addEventListener('click',()=>{ if (!$('deleteDraft').hidden) deleteLocalDraft(draftSelection); });
  $('fieldDraftStep').addEventListener('change', async event => {
    const photo = draftSelection;
    if (!photo || activeRepair?.id !== photo.equipment_session) return;
    const replacement = {...photo, service_step:event.currentTarget.value};
    try {
      await storePhoto(replacement);
      if (!replacement.service_step && activeRepair?.service_step_photos) {
        delete activeRepair.service_step_photos[photo.client_id];
        saveRepairDraft();
      }
      draftSelection = replacement;
    } catch (error) { notice(error.message, true); }
  });
  $('shareDraft').addEventListener('click',()=>{ if(draftSelection) savePhotoToAlbum(draftSelection); });

  // 通用双指捏合缩放：按两指距离比在当前基准缩放上乘算，回调各自的缩放模型。
  function attachPinchZoom(stage, getScale, applyScale) {
    if (!stage) return;
    const pts = new Map();
    let startDist = 0, startScale = 1;
    const distance = () => { const [a, b] = [...pts.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };
    stage.addEventListener('pointerdown', event => {
      pts.set(event.pointerId, {x: event.clientX, y: event.clientY});
      if (pts.size === 2) { startDist = distance(); startScale = getScale(); }
    });
    stage.addEventListener('pointermove', event => {
      if (!pts.has(event.pointerId)) return;
      pts.set(event.pointerId, {x: event.clientX, y: event.clientY});
      if (pts.size === 2 && startDist > 0) {
        event.preventDefault();
        applyScale(startScale * (distance() / startDist));
      }
    });
    const release = event => { pts.delete(event.pointerId); if (pts.size < 2) { startDist = 0; startScale = 1; } };
    stage.addEventListener('pointerup', release);
    stage.addEventListener('pointercancel', release);
  }

  // 草稿预览：未放大时左右滑动切换相邻草稿，双指捏合缩放，双击在自适应与放大间切换。
  let draftTouchStart = null;
  draftPhotoStage.addEventListener('touchstart', event => { draftTouchStart = event.changedTouches[0].clientX; }, {passive:true});
  draftPhotoStage.addEventListener('touchend', event => {
    if (draftTouchStart === null) return;
    if (!draftSwipable || draftPhotoZoom !== null) { draftTouchStart = null; return; }
    const distance = event.changedTouches[0].clientX - draftTouchStart;
    draftTouchStart = null;
    if (Math.abs(distance) > 45) openDraftAt(draftPhotoIndex + (distance < 0 ? 1 : -1));
  }, {passive:true});
  attachPinchZoom(draftPhotoStage,
    () => draftPhotoZoom ?? draftPhotoFit(),
    scale => { const fit = draftPhotoFit(); if (fit === null) return; draftPhotoZoom = Math.max(fit / 4, Math.min(scale, 4)); renderDraftPhotoZoom(); });
  draftPhotoImage.addEventListener('dblclick', () => {
    if (!draftPhotoImage.naturalWidth) return;
    const fit = draftPhotoFit(); if (fit === null) return;
    draftPhotoZoom = draftPhotoZoom === null ? Math.min(4, fit * 2) : null;
    renderDraftPhotoZoom();
  });
  $('closeLedgerPhoto').addEventListener('click',()=>$('ledgerPhotoDialog').close());
  $('previousLedgerPhoto').addEventListener('click',()=>openLedgerPhoto(ledgerPhotoIndex-1));
  $('nextLedgerPhoto').addEventListener('click',()=>openLedgerPhoto(ledgerPhotoIndex+1));
  $('ledgerPhotoStage').addEventListener('touchstart',event=>{ledgerTouchStart=event.changedTouches[0].clientX;},{passive:true});
  $('ledgerPhotoStage').addEventListener('touchend',event=>{if(ledgerTouchStart===null)return;if(imageAttachmentPreviewMode!=='fit'){ledgerTouchStart=null;return;}const distance=event.changedTouches[0].clientX-ledgerTouchStart;ledgerTouchStart=null;if(Math.abs(distance)>45)openLedgerPhoto(ledgerPhotoIndex+(distance<0?1:-1));},{passive:true});
  attachPinchZoom($('ledgerPhotoStage'),
    () => imageAttachmentPreviewMode === 'fit' ? imageAttachmentFitScale() : imageAttachmentPreviewZoom,
    scale => setImageAttachmentPreviewZoom(scale));
  document.addEventListener('keydown',event=>{if(!$('ledgerPhotoDialog').open)return;if(event.key==='ArrowLeft')openLedgerPhoto(ledgerPhotoIndex-1);if(event.key==='ArrowRight')openLedgerPhoto(ledgerPhotoIndex+1);});
  $('ledgerFilter').addEventListener('submit', event => { event.preventDefault(); loadLedger(); });
  $('ledgerFilter').elements.position_number.addEventListener('input', () => {
    $('ledgerFilter').elements.position_exact.value = '';
  });
  $('ledgerGalleryToggle').addEventListener('click', () => {
    setLedgerGallery(!ledgerGalleryOpen);
    $(ledgerGalleryOpen ? 'ledgerGallery' : 'ledgerFilter').scrollIntoView({block:'start'});
  });
  $('ledgerSelectAll').addEventListener('click', () => {
    for (const photo of ledgerPhotos) ledgerSelection.add(Number(photo.id));
    updateLedgerSelection();
  });
  $('ledgerClearSelection').addEventListener('click', () => {
    ledgerSelection.clear();
    updateLedgerSelection();
  });
  $('ledgerShareSelected').addEventListener('click', () => {
    const photos = ledgerPhotos.filter(photo => ledgerSelection.has(Number(photo.id)));
    const query = ledgerQuery;
    if (!photos.length || query === null) return;
    $('ledgerGallery').dispatchEvent(new CustomEvent('field:share-selected', {
      detail: {photos, download: () => downloadLedgerSelection(query, photos)},
    }));
  });
  $('ledgerZipSelected').addEventListener('click', async () => {
    const photos = ledgerPhotos.filter(photo => ledgerSelection.has(Number(photo.id)));
    try {
      await downloadLedgerSelection(ledgerQuery, photos);
    } catch (error) {
      $('ledgerGalleryStatus').textContent = fieldText(error.message);
      $('ledgerGalleryStatus').hidden = false;
    }
  });
  $('viewDevicePhotos').addEventListener('click', () => {
    const repair = activeRepair;
    const order = chosenOrder();
    if (!repair || !order || !repair.position_number) return;
    const form = $('ledgerFilter');
    const orderSelect = $('ledgerOrder');
    if (![...orderSelect.options].some(option => option.value === String(order.id))) {
      orderSelect.add(new Option(order.order_number + ' · ' + order.client_name, order.id));
    }
    orderSelect.value = String(order.id);
    form.elements.photo_type.value = 'equipment';
    form.elements.position_number.value = repair.position_number;
    form.elements.position_exact.value = '1';
    form.elements.equipment_number.value = '';
    form.elements.container_number.value = '';
    form.elements.date_from.value = repair.maintenance_date || localDateString(new Date());
    form.elements.date_to.value = form.elements.date_from.value;
    panel('ledger');
    setLedgerGallery(true);
    $('ledgerGallery').scrollIntoView({block:'start'});
  });
  document.querySelectorAll('[data-tab]').forEach(button => button.addEventListener('click', () => panel(button.dataset.tab)));
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!link) return;
    const href = link.getAttribute('href') || '';
    if (href.startsWith('/reports/field-repairs')) {
      event.preventDefault();
      updateProfileAddress('#ledger/repairs', true);
      history.replaceState({...history.state, fieldRepairUrl:href}, '');
      showProfilePageFromAddress();
    }
  });
  $('profileOrders').addEventListener('click', () => {
    panel('orders');
    $('orderSearch').focus();
  });
  document.querySelectorAll('[data-self-service]').forEach(button => {
    button.addEventListener('click', () => {
      const kind = button.dataset.selfService;
      const hash = kind === 'pay' ? '#profile/pay' : kind === 'expenses' ? '#profile/expenses' : '#profile/info';
      updateProfileAddress(hash, true);
      showProfilePageFromAddress();
    });
  });
  $('returnFromLedgerRepairs')?.addEventListener('click', () => {
    updateProfileAddress('');
    panel('ledger');
  });
  document.querySelectorAll('[data-profile-page]').forEach(button => {
    button.addEventListener('click', () => {
      const next = button.dataset.profilePage;
      if (next === 'profile' && history.state?.fieldProfileChild) {
        history.back();
        return;
      }
      const hash = [...profilePages].find(([, name]) => name === next)?.[0];
      if (!hash) return;
      updateProfileAddress(hash, next !== 'profile');
      showProfilePageFromAddress();
    });
  });
  function returnFromFieldManagement() {
    const fromSettings = window.location.hash === '#profile/management';
    updateProfileAddress(fromSettings ? '#profile/settings' : '#profile');
    showProfilePageFromAddress();
  }
  $('returnFromFieldManagement').addEventListener('click', returnFromFieldManagement);
  window.addEventListener('message', event => {
    if (event.origin !== window.location.origin || event.source !== $('fieldManagementFrame').contentWindow) return;
    if (event.data?.type === 'workspace:return-to-field' && document.body.dataset.panel === 'profileManagement') {
      returnFromFieldManagement();
    }
  });
  window.addEventListener('hashchange', showProfilePageFromAddress);
  $('fieldLogout').addEventListener('click', () => { localStorage.removeItem(SESSION_KEY); identityReady = false; stopCamera(); });
  window.addEventListener('storage', event => { if (event.key === SESSION_KEY && event.newValue === null) lock('账号已退出，请重新登录。'); });
  // 页面重新可见或从缓存恢复时，缓存的 IDB 句柄可能已被系统关闭：只作废缓存，下次访问自动重连。
  document.addEventListener('visibilitychange', () => { if (document.hidden) stopCamera(); else { invalidateDB(); if (!taking) bootstrap().then(autoRefreshPendingRepairs); } });
  window.setInterval(autoRefreshPendingRepairs, pendingRepairRefreshMs);
  window.addEventListener('online', () => bootstrap().then(autoRefreshPendingRepairs)); window.addEventListener('offline', () => { setFieldText('networkStatus', '离线暂存'); });
  window.addEventListener('pagehide',stopCamera);
  window.addEventListener('pageshow',() => { invalidateDB(); });
  window.addEventListener('beforeinstallprompt', event => { event.preventDefault(); installPrompt = event; $('installApp').hidden = false; });
  $('installApp').addEventListener('click', async () => { await installPrompt?.prompt(); installPrompt = null; $('installApp').hidden = true; });
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/field/sw.js', {scope:'/field/', updateViaCache:'none'}).then(reg => reg.update().catch(() => {})).catch(() => notice('离线界面尚未准备好，请联网重新打开一次。',true));
  navigator.storage?.persist?.().catch(() => {});
  bootstrap().catch(error => notice('无法准备现场工作界面：'+error.message,true));
})();
