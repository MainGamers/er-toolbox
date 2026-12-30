/* Lightweight i18n helper synced with Python er_toolbox.i18n */
window.I18N = {
  locale: 'zh-CN',
  preference: 'system',
  strings: {},

  apply(payload) {
    if (!payload) return;
    this.locale = payload.locale || 'en';
    this.preference = payload.preference || 'system';
    this.strings = payload.strings || {};
    document.documentElement.lang = payload.html_lang || 'en';

    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const key = el.getAttribute('data-i18n');
      if (key && this.strings[key] !== undefined) el.textContent = this.strings[key];
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      const key = el.getAttribute('data-i18n-placeholder');
      if (key && this.strings[key] !== undefined) el.setAttribute('placeholder', this.strings[key]);
    });
    document.querySelectorAll('[data-i18n-title]').forEach((el) => {
      const key = el.getAttribute('data-i18n-title');
      if (key && this.strings[key] !== undefined) el.setAttribute('title', this.strings[key]);
    });
    document.querySelectorAll('[data-i18n-aria]').forEach((el) => {
      const key = el.getAttribute('data-i18n-aria');
      if (key && this.strings[key] !== undefined) el.setAttribute('aria-label', this.strings[key]);
    });
  },

  t(key, vars) {
    let text = this.strings[key] !== undefined ? this.strings[key] : key;
    if (vars) {
      Object.keys(vars).forEach((k) => {
        text = text.replace(new RegExp('\\{' + k + '\\}', 'g'), String(vars[k]));
      });
    }
    return text;
  },
};
