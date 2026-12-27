// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
//
// French or English, for the pages of the extended simulator: the choice is kept
// by the browser. And the name Rocky was given, which the brain reads when it
// starts. data-t: text of an element, data-title: its tooltip.
export const $ = id => document.getElementById(id);
export let lang = localStorage.getItem('language') || (navigator.language.startsWith('fr') ? 'fr' : 'en');
let texts, changed = () => {}, name = 'Rocky';
export const t = k => { const x = texts[lang][k]; return typeof x === 'string' ? x.replaceAll('Rocky', name) : x; };

export function applyLanguage() {
  document.documentElement.lang = $('lang').value = lang;
  document.querySelectorAll('[data-t]').forEach(e => { e.textContent = t(e.dataset.t); });
  document.querySelectorAll('[data-title]').forEach(e => { e.title = t(e.dataset.title); });
  document.title = t('title');
  changed();
}

const readName = async () => (await (await fetch('/sim/name')).json()).name;
const saveName = value => fetch('/sim/name', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: value }) });

/** all: { en, fr }. onChange: the texts that the page writes itself. A page with
 *  a field #name-field also lets the person rename Rocky. */
export async function startLanguage(all, onChange) {
  texts = all; changed = onChange;
  try { name = await readName(); } catch (e) { /* Rocky, then */ }
  applyLanguage();
  $('lang').onchange = e => { lang = e.target.value; localStorage.setItem('language', lang); applyLanguage(); e.target.blur(); };
  const field = $('name-field');
  const show = () => { if (field && document.activeElement !== field) field.value = name; };
  show();
  if (field) {
    field.onkeydown = e => { if (e.key === 'Enter') field.blur(); else if (e.key === 'Escape') { field.value = name; field.blur(); } };
    field.onchange = async () => {
      try {
        const r = await saveName(field.value), answer = await r.json();
        if (r.ok) { name = answer.name; applyLanguage(); }
        toast(r.ok ? t('renamed') : r.status === 400 ? t('bad_name') : t('name_unsaved') + answer.error);
      } catch (err) { toast(t('name_unsaved') + err.message); }
      field.value = name;
    };
  }
  // He can also be renamed elsewhere, by voice for example
  addEventListener('focus', async () => {
    try { const n = await readName(); if (n !== name) { name = n; applyLanguage(); show(); } } catch (e) { /* the page says it when the simulator is gone */ }
  });
}

let toastTimer;
export function toast(text) {
  $('toast').textContent = text; $('toast').style.display = 'block';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { $('toast').style.display = 'none'; }, 5000);
}
