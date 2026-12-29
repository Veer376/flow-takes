'use strict';
const shotElement = id => document.getElementById(id);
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
  shotElement('live').src = 'media/' + names[index] + '.svg';
  shotElement('live').alt = isNight ? 'The same plane crossing the bay by moonlight.' : descriptions[index];
  shotElement('scene').classList.toggle('moon', isNight);
  shotElement('current').textContent = '0' + (index+1) + ' / ' + names[index].toUpperCase();
  shotElement('take').textContent = isNight ? 'TAKE 02' : 'TAKE 01';
  shots.forEach((b,i) => b.setAttribute('aria-pressed', String(index === i)));
  shotElement('outcome').textContent = isNight ? 'Take 02 · 01 and 03 unchanged'
    : index === 1 ? 'Daylight · First take' : 'Shot 0' + (index+1) + ' · Original take';
}

shots.forEach((b,i) => b.addEventListener('click', () => select(i)));
shotElement('flip').addEventListener('click', () => {
  night = !night;
  shotElement('thumb').src = night ? 'media/night.svg' : 'media/flight.svg';
  shotElement('flip').querySelector('span').textContent = night ? 'See the first take' : 'Retake 02 at night';
  select(1);
});
