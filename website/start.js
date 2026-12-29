'use strict';

// Ordinary anchor links keep every method readable without JavaScript.
const routes = [...document.querySelectorAll('[data-agent]')];
function showInstaller() {
  const chosen = routes.find(section => section.dataset.agent === location.hash.slice(1)) || routes[0];
  for (const section of routes) {
    const active = section === chosen;
    section.hidden = !active;
    const link = document.getElementById(section.dataset.agent);
    if (active) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }
}
window.addEventListener('hashchange', showInstaller);
showInstaller();
