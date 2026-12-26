// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
//
// French or English, for the pages of the extended simulator: the choice is kept
// by the browser. data-t: text of an element, data-title: its tooltip.
export const $ = id => document.getElementById(id);
export let lang = localStorage.getItem('language') || (navigator.language.startsWith('fr') ? 'fr' : 'en');
let texts, changed = () => {};
export const t = k => texts[lang][k];

export function applyLanguage() {
  document.documentElement.lang = $('lang').value = lang;
  document.querySelectorAll('[data-t]').forEach(e => { e.textContent = t(e.dataset.t); });
  document.querySelectorAll('[data-title]').forEach(e => { e.title = t(e.dataset.title); });
  document.title = t('title');
  changed();
}

/** all: { en, fr }. onChange: the texts that the page writes itself. */
export function startLanguage(all, onChange) {
  texts = all; changed = onChange;
  applyLanguage();
  $('lang').onchange = e => { lang = e.target.value; localStorage.setItem('language', lang); applyLanguage(); e.target.blur(); };
}

let toastTimer;
export function toast(text) {
  $('toast').textContent = text; $('toast').style.display = 'block';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { $('toast').style.display = 'none'; }, 5000);
}
