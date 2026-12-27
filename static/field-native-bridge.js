/* Native iOS/Android bridge. Browsers and the installed PWA ignore this file. */
(() => {
  'use strict';

  function replyHandler() {
    return window.webkit?.messageHandlers?.ppNativeReply || null;
  }

  function available() {
    return Boolean(window.PPNativeHost && replyHandler());
  }

  async function call(method, params = {}) {
    const handler = replyHandler();
    if (!handler) throw new Error('native bridge unavailable');
    return handler.postMessage({method, params});
  }

  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || '').split(',')[1] || '');
      reader.onerror = () => reject(reader.error || new Error('read failed'));
      reader.readAsDataURL(blob);
    });
  }

  function base64ToBlob(value, type = 'image/jpeg') {
    const binary = atob(value || '');
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return new Blob([bytes], {type});
  }

  window.PPFieldNative = {
    available,
    call,
    blobToBase64,
    base64ToBlob,
    async persistPhoto(photo) {
      if (!available() || !photo?.client_id) return;
      const payload = {};
      Object.entries(photo).forEach(([key, value]) => {
        if (value == null || typeof value === 'object') return;
        payload[key] = value;
      });
      payload.client_id = photo.client_id;
      payload.order_id = photo.order_id;
      if (photo.original_blob instanceof Blob) payload.original_base64 = await blobToBase64(photo.original_blob);
      else if (photo.original_blob instanceof ArrayBuffer) payload.original_base64 = await blobToBase64(new Blob([photo.original_blob], {type: photo.original_blob_type || 'image/jpeg'}));
      if (photo.blob instanceof Blob) payload.watermarked_base64 = await blobToBase64(photo.blob);
      else if (photo.blob instanceof ArrayBuffer) payload.watermarked_base64 = await blobToBase64(new Blob([photo.blob], {type: photo.blob_type || 'image/jpeg'}));
      await call('persistDraft', payload);
    },
    async restoreDrafts() {
      if (!available()) return [];
      const rows = await call('listDrafts');
      return Array.isArray(rows) ? rows : [];
    },
    async deleteDraft(clientId) {
      if (!available() || !clientId) return;
      await call('deleteDraft', {client_id: clientId});
    },
    async locate() {
      if (!available()) return null;
      return call('locate');
    },
    async capturePhoto(context = {}) {
      if (!available()) return [];
      const result = await call('capturePhoto', context);
      return result?.photos || [];
    },
    async recognize(blob, mode = '') {
      if (!available() || !(blob instanceof Blob)) return null;
      return call('recognize', {jpeg_base64: await blobToBase64(blob), mode});
    }
  };

  if (available()) {
    document.documentElement.classList.add('pp-native-app');
    call('ready').catch(() => {});
  }
})();
