/* Mobile navigation.

   The masthead nav does not fit on a phone. Until now the CSS simply hid every link
   except Join below 420px and put nothing in their place, so an iPhone had no way to
   reach Proposals, Research or Reading List from the top of the page at all.

   This builds a disclosure menu from the links that are already in the markup, so the
   nav stays a single source of truth: add a link to .site-nav and it appears in both.
   The Join call to action stays in the bar, because it is the main thing we want a
   visitor to do and it should never be a tap away behind a menu.

   Progressive enhancement: the stylesheet only hides the inline links once this script
   has set .js-nav on <html>. With JavaScript off the links wrap onto two rows, which is
   ugly but reachable, rather than vanishing. */
(function () {
  var head = document.querySelector('.masthead');
  var nav = head && head.querySelector('.site-nav');
  if (!head || !nav) return;

  var links = nav.querySelectorAll('a:not(.nav-cta)');
  if (!links.length) return;

  document.documentElement.classList.add('js-nav');

  var ICON_OPEN = '<svg class="icon-open" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M3 6h14M3 10h14M3 14h14"/></svg>';
  var ICON_CLOSE = '<svg class="icon-close" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M5 5l10 10M15 5L5 15"/></svg>';

  var panel = document.createElement('nav');
  panel.className = 'site-menu';
  panel.id = 'site-menu';
  panel.setAttribute('aria-label', 'Site');
  Array.prototype.forEach.call(links, function (a) {
    /* A dropdown parent becomes a plain label on phones; its links follow, indented. */
    if (a.classList.contains('nav-parent')) {
      var label = document.createElement('div');
      label.className = 'site-menu-label';
      label.textContent = a.textContent;
      panel.appendChild(label);
      return;
    }
    panel.appendChild(a.cloneNode(true));
  });
  head.appendChild(panel);

  var btn = document.createElement('button');
  btn.className = 'nav-toggle';
  btn.type = 'button';
  btn.setAttribute('aria-expanded', 'false');
  btn.setAttribute('aria-controls', 'site-menu');
  btn.setAttribute('aria-label', 'Menu');
  btn.innerHTML = ICON_OPEN + ICON_CLOSE;
  nav.appendChild(btn);

  function setOpen(open) {
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) { panel.setAttribute('data-open', ''); } else { panel.removeAttribute('data-open'); }
  }

  btn.addEventListener('click', function (e) {
    e.stopPropagation();
    setOpen(btn.getAttribute('aria-expanded') !== 'true');
  });

  /* Close on a link, so a same-page jump like #events does not leave the menu over it. */
  panel.addEventListener('click', function (e) {
    if (e.target.closest('a')) setOpen(false);
  });

  document.addEventListener('click', function (e) {
    if (!head.contains(e.target)) setOpen(false);
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && btn.getAttribute('aria-expanded') === 'true') {
      setOpen(false);
      btn.focus();
    }
  });

  /* Leaving phone width with the menu open would otherwise strand it open. */
  var wide = window.matchMedia('(min-width: 621px)');
  var onChange = function (m) { if (m.matches) setOpen(false); };
  if (wide.addEventListener) { wide.addEventListener('change', onChange); }
  else if (wide.addListener) { wide.addListener(onChange); }
})();
