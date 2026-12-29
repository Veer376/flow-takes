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

// The film has native controls without JavaScript. Only a deliberate play starts it.
const film = el('film');
const start = el('film-start');
const score = el('score');
const tabs = [...document.querySelectorAll('.film-tabs [role="tab"]')];

function showPoster() {
  start.hidden = false;
  if (document.activeElement === film) start.focus({preventScroll:true});
  film.controls = false;
}

showPoster();
start.addEventListener('click', async () => {
  film.controls = true;
  start.hidden = true;
  el('film-error').hidden = true;
  film.focus({preventScroll:true});
  try {
    await film.play();
  } catch (error) {
    if (error.name !== 'AbortError') el('film-error').hidden = false;
  }
});
film.addEventListener('ended', () => {
  showPoster();
  film.load();
});

const layers = [...document.querySelectorAll('.layers img')];
const layerNames = ['Sky', 'Distant hills', 'Forest', 'Near trees', 'Ferns'];
function setDepth() {
  const depth = el('depth').valueAsNumber;
  layers.forEach((image, i) => image.classList.toggle('peeled', i >= depth));
  const label = depth + ' / ' + layers.length + ' · ' + layerNames[depth - 1];
  el('depth-value').textContent = label;
  el('depth').setAttribute('aria-valuetext', label);
}
el('depth').addEventListener('input', setDepth);
setDepth();

function retitle() {
  const title = el('fox-lettering');
  title.textContent = el('poster-title').value;
  title.ownerSVGElement.setAttribute('aria-label', 'A fox under a crescent moon. ' + title.textContent);
  title.setAttribute('font-size', '72');
  const width = title.getComputedTextLength();
  if (width > 936) title.setAttribute('font-size', 72 * 936 / width);
}
el('poster-title').addEventListener('input', retitle);
document.fonts.ready.then(() => {
  if (!el('svg-panel').hidden) retitle();
});

function showTab(tab, navigate = false) {
  if (tab.id !== 'fox-film') film.pause();
  if (tab.id === 'fox-music') score.preload = 'metadata';
  else score.pause();
  for (const button of tabs) {
    const active = button === tab;
    button.tabIndex = active ? 0 : -1;
    button.setAttribute('aria-selected', String(active));
    el(button.getAttribute('aria-controls')).hidden = !active;
  }
  if (tab.id === 'fox-svg') retitle();
  if (navigate) {
    tab.focus({preventScroll:true});
    if (tab.getBoundingClientRect().top < 0) el('fox').scrollIntoView();
    history.replaceState(null, '', tab.id === 'fox-film' ? '#fox' : '#' + tab.id);
  }
}

document.querySelector('.film-tabs').hidden = false;
for (const button of document.querySelectorAll('[data-next]')) {
  button.hidden = false;
  button.addEventListener('click', () => showTab(el(button.dataset.next), true));
}
tabs.forEach((tab, i) => {
  tab.addEventListener('click', () => showTab(tab, true));
  tab.addEventListener('keydown', event => {
    const indices = {ArrowRight:i+1, ArrowLeft:i-1, Home:0, End:tabs.length-1};
    const index = indices[event.key];
    if (typeof index !== 'number') return;
    event.preventDefault();
    showTab(tabs[(index + tabs.length) % tabs.length], true);
  });
});

function readTabLink() {
  const id = location.hash.slice(1);
  const tab = id === 'fox' ? tabs[0] : tabs.find(button => button.id === id);
  if (tab) showTab(tab);
}
window.addEventListener('hashchange', readTabLink);
readTabLink();
