// Holzman "Dusk" page behaviour, shared by every page. Content never depends on this file:
// without it, everything is simply visible and still.
(function () {
  var root = document.documentElement;
  var reveals = [].slice.call(document.querySelectorAll('.reveal'));
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!reduce && 'IntersectionObserver' in window && reveals.length) {
    // Anything already on the first screen shows at once; only content below it animates in.
    var fold = window.innerHeight;
    reveals.forEach(function (el) { if (el.getBoundingClientRect().top < fold) el.classList.add('in'); });
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
    reveals.forEach(function (el) { if (!el.classList.contains('in')) io.observe(el); });
    root.classList.add('js');
  }
  // Seamless marquee: the track is copied until the copies cover the strip on any screen width
  // (each copy moves by its own width plus the gap). Copies are hidden from screen readers.
  [].forEach.call(document.querySelectorAll('[data-marquee]'), function (track) {
    var strip = track.parentNode, w = track.getBoundingClientRect().width || 1;
    var n = Math.max(1, Math.ceil(strip.getBoundingClientRect().width / w));
    for (var i = 0; i < n; i++) {
      var copy = track.cloneNode(true);
      copy.setAttribute('aria-hidden', 'true'); copy.removeAttribute('data-marquee');
      [].forEach.call(copy.querySelectorAll('a,button'), function (el) { el.setAttribute('tabindex', '-1'); });
      strip.appendChild(copy);
    }
  });
  // A star on a letter reads as a typo: hide any star that lands on the hero's text lines,
  // nav or buttons. Re-checked after fonts load and on resize, since the text re-wraps.
  var skies = [].slice.call(document.querySelectorAll('.dusk'));
  var clearStars = function () {
    skies.forEach(function (sky) {
      var boxes = [];
      [].forEach.call(sky.querySelectorAll('.dusk-copy h1, .dusk-copy p'), function (el) {
        var range = document.createRange(); range.selectNodeContents(el);
        [].push.apply(boxes, [].slice.call(range.getClientRects()));
      });
      [].forEach.call(sky.querySelectorAll('.dusk-copy .btn'), function (el) { boxes.push(el.getBoundingClientRect()); });
      [].forEach.call(document.querySelectorAll('.site-bar .dusk-nav a, .site-bar .dusk-nav button'), function (el) { boxes.push(el.getBoundingClientRect()); });
      [].forEach.call(sky.querySelectorAll('.stars circle'), function (c) {
        var r = c.getBoundingClientRect();
        var hit = boxes.some(function (b) { return r.right > b.left - 8 && r.left < b.right + 8 && r.bottom > b.top - 6 && r.top < b.bottom + 6; });
        c.style.visibility = hit ? 'hidden' : '';
      });
    });
  };
  if (skies.length) {
    clearStars();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(clearStars);
    var starTimer;
    window.addEventListener('resize', function () { clearTimeout(starTimer); starTimer = setTimeout(clearStars, 150); });
  }
  // Site bar: see-through over the top of the sky, solid with a soft shadow once the page moves.
  var bar = document.querySelector('.site-bar');
  if (bar) {
    var barQueued = false;
    var setBar = function () {
      barQueued = false;
      var atTop = (window.scrollY || window.pageYOffset || 0) < 4;
      bar.classList.toggle('at-top', atTop);
      bar.classList.toggle('scrolled', !atTop);
    };
    setBar();
    window.addEventListener('scroll', function () {
      if (!barQueued) { barQueued = true; window.requestAnimationFrame(setBar); }
    }, { passive: true });
  }
  // Phones (HOLZMAN-522): the Menu button opens the same links the wide menu shows, in a panel
  // under the bar. Escape, choosing a link or a tap outside closes it. The button stays hidden
  // without this script, and wide screens never show it.
  var menuBtn = bar && bar.querySelector('.nav-toggle');
  var menu = menuBtn && document.getElementById(menuBtn.getAttribute('aria-controls'));
  if (menuBtn && menu) {
    var isOpen = function () { return menuBtn.getAttribute('aria-expanded') === 'true'; };
    var setMenu = function (open) {
      menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
      bar.classList.toggle('menu-open', open);
    };
    menuBtn.hidden = false;
    menuBtn.addEventListener('click', function () { setMenu(!isOpen()); });
    document.addEventListener('keydown', function (e) {
      if (!isOpen() || (e.key !== 'Escape' && e.key !== 'Esc')) return;
      var inside = bar.contains(document.activeElement);
      setMenu(false);
      if (inside) menuBtn.focus();
    });
    menu.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('a')) setMenu(false); });
    document.addEventListener('click', function (e) { if (isOpen() && !bar.contains(e.target)) setMenu(false); });
    // Tabbing on past the last link leaves the menu: close it so it doesn't cover the page.
    bar.addEventListener('focusout', function (e) { if (isOpen() && e.relatedTarget && !bar.contains(e.relatedTarget)) setMenu(false); });
    // Widening the window past the phone layout closes the panel, so it isn't open on return.
    var wide = window.matchMedia && window.matchMedia('(min-width: 901px)');
    var onWide = function () { if (wide.matches) setMenu(false); };
    if (wide && wide.addEventListener) wide.addEventListener('change', onWide);
    else if (wide && wide.addListener) wide.addListener(onWide);
  }
  // WCAG 2.2.2 (Pause, Stop, Hide): one switch in the footer pauses every looping animation.
  // The label names the action (no aria-pressed, which would contradict a changing label).
  // Hidden when the visitor's system already asks for reduced motion (nothing loops then).
  var toggle = document.querySelector('.motion-toggle');
  if (toggle && !reduce) {
    var still = false;
    try { still = localStorage.getItem('holzman-motion') === 'paused'; } catch (e) {}
    var apply = function () {
      root.classList.toggle('still', still);
      toggle.textContent = still ? 'Play animations' : 'Pause animations';
    };
    toggle.hidden = false; apply();
    toggle.addEventListener('click', function () {
      still = !still; apply();
      try { localStorage.setItem('holzman-motion', still ? 'paused' : 'playing'); } catch (e) {}
    });
  }
})();
