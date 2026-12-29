'use strict';
const restored = new Map();
for (const button of document.querySelectorAll('[data-copy]')) {
  const label = button.querySelector('span');
  const original = label.textContent;
  button.addEventListener('click', async event => {
    event.preventDefault();
    const target = document.getElementById(button.dataset.copy);
    let msg;
    try {
      await navigator.clipboard.writeText(target.textContent);
      msg = 'Copied!';
    } catch {
      target.scrollIntoView({block:'center'});
      const range = document.createRange();
      range.selectNodeContents(target);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      msg = 'Select and copy';
    }
    label.textContent = msg;
    document.getElementById('notice').textContent = msg;
    clearTimeout(restored.get(button));
    restored.set(button, setTimeout(() => {
      label.textContent = original;
      document.getElementById('notice').textContent = '';
    }, 2400));
  });
}
