(() => {
  const normalizePosition = value => String(value || '').normalize('NFKC').toUpperCase()
    .replace(/[\s\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF]/g, '')
    .replace(/[‐‑‒–—―−﹣－]/g, '-');
  window.normalizeFieldPosition = normalizePosition;
  const selector = '#positionNumber, #containerNumber, input[name="position_number"], input[name="container_number"]';
  const normalize = input => {
    const value = input.matches('#positionNumber, input[name="position_number"]')
      ? normalizePosition(input.value) : input.value.trim().toUpperCase();
    if (value !== input.value) input.value = value;
  };
  for (const input of document.querySelectorAll(selector)) {
    input.autocapitalize = 'characters';
    input.spellcheck = false;
    normalize(input);
    input.addEventListener('input', event => { if (!event.isComposing) normalize(input); });
    input.addEventListener('compositionend', () => normalize(input));
    input.addEventListener('blur', () => normalize(input));
  }
})();
