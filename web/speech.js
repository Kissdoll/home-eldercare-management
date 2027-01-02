/* Care mode, Chinese voice synthesis readout, and local booking draft persistence */
const elderSpeech = (() => {
  function supported() {
    return typeof window !== 'undefined' && 'speechSynthesis' in window;
  }
  function stop() {
    if (supported()) window.speechSynthesis.cancel();
  }
  function speak(text) {
    if (!supported()) {
      if (typeof toast === 'function') toast('当前浏览器暂不支持语音朗读。');
      return;
    }
    const clean = String(text || '').trim();
    if (!clean) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(clean);
    utter.lang = 'zh-CN';
    utter.rate = 0.92;
    utter.pitch = 1.0;
    window.speechSynthesis.speak(utter);
    if (typeof toast === 'function') toast('正在语音播报…');
  }
  function button(text, label = '听一听') {
    const escaped = String(text ?? '').replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
    return '<button type="button" class="speak-btn" data-speak="' + escaped + '">🔊 ' + label + '</button>';
  }
  return { supported, speak, stop, button };
})();

const careMode = (() => {
  const KEY = 'eldercare_v2_care_mode';
  function apply(enabled, persist = true) {
    document.documentElement.dataset.careMode = enabled ? 'on' : 'off';
    const btn = document.querySelector('[data-global="care-mode"]');
    if (btn) {
      btn.setAttribute('aria-pressed', enabled ? 'true' : 'false');
      btn.textContent = enabled ? '退出大字' : '关怀大字';
    }
    if (persist) {
      try { localStorage.setItem(KEY, enabled ? 'on' : 'off'); } catch {}
    }
  }
  function initForRole(role) {
    let saved = null;
    try { saved = localStorage.getItem(KEY + '_' + (role || 'guest')); } catch {}
    document.querySelector('[data-global="care-mode"]').hidden = role !== 'elder';
    const shouldEnable = role === 'elder' && saved !== 'off';
    apply(shouldEnable, false);
  }
  function toggle(role) {
    if (role !== 'elder') return;
    const next = document.documentElement.dataset.careMode !== 'on';
    apply(next, false);
    try { localStorage.setItem(KEY + '_' + (role || 'guest'), next ? 'on' : 'off'); } catch {}
    if (typeof toast === 'function') toast(next ? '已开启长辈关怀模式（大字高对比）。' : '已切换为标准显示模式。');
  }
  return { apply, initForRole, toggle };
})();

const bookingDraft = (() => {
  const PREFIX = 'eldercare_v2_booking_draft:';
  const storage = () => globalThis.elderDemo ? sessionStorage : localStorage;
  const key = () => user?.id ? PREFIX + user.role + ':' + user.id + ':' + user.username : null;
  function save(data) {
    try { if (key()) storage().setItem(key(), JSON.stringify(data)); } catch {}
  }
  function load() {
    try { const raw = key() ? storage().getItem(key()) : null; return raw ? JSON.parse(raw) : null; } catch { return null; }
  }
  function clear() { try { if (key()) storage().removeItem(key()); } catch {} }
  function clearDemo() {
    try { if (globalThis.elderDemo) for (let i=sessionStorage.length-1;i>=0;i--) { const k=sessionStorage.key(i); if(k?.startsWith(PREFIX)) sessionStorage.removeItem(k); } } catch {}
  }
  return { save, load, clear, clearDemo };
})();
