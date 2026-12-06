// The links and their targets are generated together. Native fragment navigation
// handles clicks and history even when this scroll indicator is unavailable.
(() => {
  const links = [...document.querySelectorAll('.article-toc a[href^="#"]')];
  const sections = [...document.querySelectorAll('.toc-desktop a[href^="#"]')]
    .map(link => document.getElementById(link.getAttribute('href').slice(1)))
    .filter(Boolean);
  if (!sections.length) return;

  let active;
  let frame = 0;
  function update() {
    frame = 0;
    const boundary = parseFloat(getComputedStyle(sections[0]).scrollMarginTop) + 2;
    let current = sections[0];
    for (const section of sections) {
      if (section.getBoundingClientRect().top > boundary) break;
      current = section;
    }
    if (Math.ceil(window.scrollY + window.innerHeight) >= document.documentElement.scrollHeight) {
      // Several short final sections can share the same clamped scroll position.
      const target = document.querySelector(':target');
      if (sections.includes(target) && target.getBoundingClientRect().top >= boundary - 3) {
        current = target;
      } else if (window.scrollY > 0) {
        current = sections[sections.length - 1];
      }
    }
    if (current === active) return;
    active = current;
    for (const link of links) {
      if (link.getAttribute('href').slice(1) === current.id) {
        link.setAttribute('aria-current', 'location');
      } else {
        link.removeAttribute('aria-current');
      }
    }
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(update);
  }
  window.addEventListener('scroll', schedule, {passive: true});
  window.addEventListener('resize', schedule);
  window.addEventListener('pageshow', schedule);
  window.addEventListener('hashchange', schedule);
  window.addEventListener('load', schedule);
  document.querySelector('.toc-mobile')?.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      event.currentTarget.open = false;
    }
  });
  update();
})();
