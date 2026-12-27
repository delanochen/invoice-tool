(() => {
  const root = document.getElementById('ledgerGallery');
  if (!root) return;
  const tr = value => window.fieldTranslate ? window.fieldTranslate(value) : value;
  const fmt = (key, values) => tr(key).replace(/\{(\w+)\}/g, (_, name) => String(values[name] ?? ''));
  const dialog = document.createElement('dialog');
  dialog.id = 'ledgerShareDialog';
  dialog.setAttribute('aria-labelledby', 'ledgerShareTitle');
  dialog.style.cssText = 'max-width:var(--ui-size-login-panel);width:calc(100% - 2 * var(--ui-space-24));border:1px solid #ccd6df;border-radius:var(--ui-radius-card);padding:var(--ui-space-20);';
  const title = document.createElement('h2'); title.id = 'ledgerShareTitle'; title.textContent = tr('批量分享照片');
  const status = document.createElement('p'); status.setAttribute('role', 'status');
  const prepare = document.createElement('button'); prepare.type = 'button'; prepare.className = 'field-touch-action'; prepare.textContent = tr('准备照片');
  const share = document.createElement('button'); share.type = 'button'; share.className = 'field-touch-action primary'; share.textContent = tr('分享或保存本批照片'); share.hidden = true;
  const selectedZip = document.createElement('button'); selectedZip.type = 'button'; selectedZip.className = 'field-touch-action'; selectedZip.textContent = tr('下载所选 ZIP'); selectedZip.hidden = true;
  const close = document.createElement('button'); close.type = 'button'; close.className = 'field-touch-action'; close.textContent = tr('关闭');
  const actions = document.createElement('div'); actions.className = 'dialog-actions';
  actions.append(prepare, share, selectedZip, close); dialog.append(title, status, actions); document.body.append(dialog);
  let photos = [], offset = 0, files = [], controller = null, generation = 0;
  const clear = () => { generation++; controller?.abort(); files = []; photos = []; };
  const fail = message => { status.textContent = tr(message); prepare.disabled = false; };
  let downloadSelection = null;
  function openShare(selection) {
    clear(); offset = 0; const version = generation;
    controller = new AbortController();
    share.hidden = true; share.disabled = false; prepare.hidden = true; prepare.disabled = true;
    downloadSelection = selection.download;
    selectedZip.hidden = false;
    selectedZip.disabled = false;
    status.textContent = tr('正在查询照片…'); dialog.showModal();
    try {
      photos = selection.photos;
      if (!photos.length) throw new Error(tr('没有符合条件的照片。'));
      if (!navigator.share || !navigator.canShare?.({files:[new File(['test'], 'test.jpg', {type:'image/jpeg'})]})) {
        status.textContent = fmt('共 {count} 张。此浏览器不支持批量分享图片，请下载 ZIP 后解压保存。', {count:photos.length}); return;
      }
      status.textContent = fmt('共 {count} 张。每批最多 20 张，准备后可通过系统菜单分享给他人，也可选择保存到相册。', {count:photos.length});
      prepare.textContent = tr('准备照片'); prepare.disabled = false; prepare.hidden = false;
      prepare.click();
    } catch (error) { if (version === generation && error.name !== 'AbortError') fail(error.message); }
  }
  root.addEventListener('field:share-selected', event => openShare(event.detail));
  selectedZip.addEventListener('click', async () => {
    const version = generation;
    selectedZip.disabled = true;
    try {
      await downloadSelection?.();
    } catch (error) {
      if (version === generation) status.textContent = tr(error.message);
    } finally {
      if (version === generation) selectedZip.disabled = false;
    }
  });
  prepare.addEventListener('click', async () => {
    const version = generation; const signal = controller.signal;
    prepare.disabled = true; share.hidden = true; files = []; let size = 0;
    try {
      for (let index = offset; index < Math.min(offset + 20, photos.length); index++) {
        status.textContent = fmt('正在准备第 {index}/{count} 张…', {index:index+1,count:photos.length});
        const photo = photos[index];
        const response = await fetch(photo.preview, {cache:'no-store', signal});
        if (!response.ok) throw new Error(fmt('第 {index} 张读取失败，未跳过，请重试或下载 ZIP。', {index:index+1}));
        if (!response.headers.get('Content-Type')?.startsWith('image/')) throw new Error(tr('照片读取失败，请重新登录后再试。'));
        const bytes = await response.arrayBuffer();
        if (version !== generation) return;
        if (files.length && size + bytes.byteLength > 40 * 1024 * 1024) break;
        if (bytes.byteLength > 40 * 1024 * 1024) throw new Error(tr('这张照片过大，请使用 ZIP 下载。'));
        files.push(new File([bytes], `${photo.order_number}-${photo.capture_date}-${photo.id}.jpg`, {type:'image/jpeg'}));
        size += bytes.byteLength;
      }
      if (!navigator.canShare({files})) throw new Error(tr('系统不支持分享这批照片，请使用 ZIP 下载。'));
      status.textContent = fmt('已准备第 {start}–{end} 张，共 {count} 张。点击下方按钮，选择分享目标或保存图片。',{start:offset+1,end:offset+files.length,count:photos.length});
      share.hidden = false;
    } catch (error) { if (version === generation && error.name !== 'AbortError') { files = []; fail(error.message); } }
  });
  share.addEventListener('click', async () => {
    if (!files.length) return;
    const version = generation;
    share.disabled = true;
    try {
      // This click supplies the fresh user gesture required by iOS after downloading.
      await navigator.share({files});
      if (version !== generation) return;
      offset += files.length; files = []; share.hidden = true; prepare.disabled = false;
      prepare.hidden = offset >= photos.length; prepare.textContent = tr('准备下一批');
      status.textContent = offset >= photos.length ? tr('所有批次已交给系统分享菜单。') : fmt('本批已交给系统分享菜单，还有 {count} 张待准备。',{count:photos.length-offset});
    } catch (error) {
      if (version === generation) status.textContent = error.name === 'AbortError' ? tr('已取消，可再次分享本批照片。') : tr('系统未能分享本批照片，请重试或下载 ZIP。');
    } finally { if (version === generation) share.disabled = false; }
  });
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { clear(); downloadSelection = null; });
})();
