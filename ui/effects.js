// Démo Gradio : effets visuels de app.py (inséré dans la page via demo.launch(head=...)).
// 1. Fond décoratif (dégradé, papier millimétré, courbe de cours en SVG, pages stylisées), purement CSS/SVG.
// 2. Compteurs (0 -> valeur) et barres dorées de l'onglet Évaluation, lancés quand ils deviennent visibles.
// 3. Cartes de questions : info-bulle (question complète) et carte active.
// Rien n'est chargé depuis l'extérieur ; si le système demande « réduire les animations », valeurs finales directes.
(() => {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Courbe de cours : marche aléatoire à graine fixe (même dessin à chaque chargement).
  function chartPath() {
    let seed = 7, y = 260;
    const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const points = [];
    for (let x = 0; x <= 1200; x += 20) {
      y = Math.min(360, Math.max(60, y - 2.2 + (rand() - 0.5) * 38));  // tendance haussière légère
      points.push(`${x},${y.toFixed(1)}`);
    }
    return "M" + points.join(" L");
  }

  function addBackground() {
    if (document.getElementById("rk-bg")) return;
    const line = chartPath();
    const bg = document.createElement("div");
    bg.id = "rk-bg";
    bg.setAttribute("aria-hidden", "true");
    bg.innerHTML = `
      <div class="glow"></div><div class="grid"></div>
      <svg class="chart" viewBox="0 0 1200 400" preserveAspectRatio="none">
        <defs><linearGradient id="rk-area" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#c8a96a" stop-opacity=".55"/><stop offset="1" stop-color="#c8a96a" stop-opacity="0"/>
        </linearGradient></defs>
        <path class="chart-area" d="${line} L1200,400 L0,400 Z"/>
        <path class="chart-line" d="${line}" pathLength="1"/>
      </svg>
      <div class="doc d1"></div><div class="doc d2"></div><div class="doc d3"></div>
      <div class="doc d4"></div><div class="doc d5"></div>`;
    document.body.prepend(bg);
  }

  function animateCount(el) {
    const target = Number(el.dataset.to || 0);
    if (reduceMotion) { el.textContent = target; return; }
    const duration = 1600, start = performance.now();
    const tick = (now) => {
      const p = Math.min(1, (now - start) / duration);
      el.textContent = Math.round(target * (1 - Math.pow(1 - p, 3)));  // décélération douce
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  // Les éléments arrivent après coup (rendus par Gradio) : on les repère avec un MutationObserver,
  // puis on attend qu'ils soient visibles (onglet ouvert) pour lancer l'animation.
  const visible = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      visible.unobserve(entry.target);
      if (entry.target.classList.contains("rk-count")) animateCount(entry.target);
      else entry.target.classList.add("rk-go");
    }
  }, { threshold: 0.2 });

  // 3. Cartes de questions : info-bulle = question complète (window.RK_QUESTIONS, écrit par app.py),
  //    et la carte de la question posée reste mise en évidence (clic, ou lien direct ?q=N).
  let pendingActive = (() => {
    const q = new URLSearchParams(window.location.search).get("q");
    return q && /^\d+$/.test(q) ? `rk-q${q}` : null;
  })();

  function setActive(id) {
    document.querySelectorAll(".rk-q.rk-active").forEach((el) => el.classList.remove("rk-active"));
    const el = id && document.getElementById(id);
    if (el) el.classList.add("rk-active");
    return !!el;
  }

  function decorateQuestions() {
    const texts = window.RK_QUESTIONS || {};
    document.querySelectorAll(".rk-q:not([title])").forEach((el) => {
      if (texts[el.id]) el.title = texts[el.id];
    });
    if (pendingActive && setActive(pendingActive)) pendingActive = null;
  }

  document.addEventListener("click", (event) => {
    const card = event.target.closest(".rk-q");
    if (card) setActive(card.id);
    else if (event.target.closest("#rk-clear")) setActive(null);
  });
  document.addEventListener("input", (event) => {  // question modifiée à la main : plus de carte active
    if (event.target.closest("#rk-question")) setActive(null);
  });

  function watchNew() {
    document.querySelectorAll(".rk-count:not([data-seen]), .rk-bar:not([data-seen])").forEach((el) => {
      el.dataset.seen = "1";
      visible.observe(el);
    });
    decorateQuestions();
  }

  function start() {
    addBackground();
    watchNew();
    new MutationObserver(watchNew).observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
