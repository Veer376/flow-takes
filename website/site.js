'use strict';
const el = id => document.getElementById(id);
const shots = [...document.querySelectorAll('[data-shot]')];
const names = ['harbor', 'flight', 'island'];
const descriptions = [
  'The seaplane takes off from a harbor at sunrise.',
  'A red mail plane crossing a turquoise bay in daylight.',
  'The little plane approaches the island lighthouse at sunset.'
];
let night = false;

function select(index) {
  const isNight = night && index === 1;
  el('live').src = 'media/' + names[index] + '.svg';
  el('live').alt = isNight ? 'The same plane crossing the bay by moonlight.' : descriptions[index];
  el('scene').classList.toggle('moon', isNight);
  el('current').textContent = '0' + (index+1) + ' / ' + names[index].toUpperCase();
  el('take').textContent = isNight ? 'TAKE 02' : 'TAKE 01';
  shots.forEach((b,i) => b.setAttribute('aria-pressed', String(index === i)));
  el('outcome').textContent = isNight ? 'Take 02 · 01 and 03 unchanged'
    : index === 1 ? 'Daylight · First take' : 'Shot 0' + (index+1) + ' · Original take';
}

shots.forEach((b,i) => b.addEventListener('click', () => select(i)));
el('flip').addEventListener('click', () => {
  night = !night;
  el('thumb').src = night ? 'media/night.svg' : 'media/flight.svg';
  el('flip').querySelector('span').textContent = night ? 'See the first take' : 'Retake 02 at night';
  select(1);
});

const restored = new Map();
for (const button of document.querySelectorAll('[data-copy]')) {
  const label = button.querySelector('span');
  const original = label.textContent;
  button.addEventListener('click', async event => {
    event.preventDefault();
    const target = el(button.dataset.copy);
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
    el('notice').textContent = msg;
    clearTimeout(restored.get(button));
    restored.set(button, setTimeout(() => {
      label.textContent = original;
      el('notice').textContent = '';
    }, 2400));
  });
}
