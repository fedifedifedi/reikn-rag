// Démo Gradio : effets visuels de app.py (inséré dans la page via demo.launch(head=...)).
// 1. Fond : halos « aurore » flous (CSS) et constellation de points (les pages des documents) sur un canvas 2D.
//    Pendant le traitement d'une question (frise avec une étape .active), quelques points s'allument en doré
//    et des lignes se tracent vers la frise (la recherche des extraits) ; tout se calme quand la réponse arrive.
// 2. Compteurs (0 -> valeur) et barres dorées de l'onglet Évaluation, lancés quand ils deviennent visibles.
// 3. Cartes de questions : info-bulle (question complète) et carte active.
// Rien n'est chargé depuis l'extérieur ; si le système demande « réduire les animations », image fixe et valeurs finales.
(() => {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---------- 1. Constellation ----------
  const GOLD = [200, 169, 106], BLUE = [122, 152, 214];
  const FRAME_MS = 1000 / 30;       // 30 images/s au plus
  let busy = false;                 // une question est en cours de traitement (mis à jour par watchNew)

  function addBackground() {
    if (document.getElementById("rk-bg")) return;
    const bg = document.createElement("div");
    bg.id = "rk-bg";
    bg.setAttribute("aria-hidden", "true");
    bg.innerHTML = '<div class="aurora a1"></div><div class="aurora a2"></div>' +
                   '<div class="aurora a3"></div><div class="aurora a4"></div><canvas></canvas>';
    document.body.prepend(bg);
    startConstellation(bg, bg.querySelector("canvas"));
  }

  function startConstellation(bg, canvas) {
    const ctx = canvas.getContext("2d");
    let width = 0, height = 0, points = [], last = 0, raf = 0;
    let busyLevel = 0, nextSwap = 0;                         // 0 = calme, 1 = recherche en cours
    const mouse = { x: 0, y: 0, tx: 0, ty: 0 };              // parallaxe : position lissée de la souris (-1..1)

    function makePoint(i) {
      const depth = 0.35 + Math.random() * 0.65;             // profondeur : taille, vitesse et parallaxe
      const angle = Math.random() * Math.PI * 2, speed = (3 + Math.random() * 7) * depth;  // px/s : très lent
      return { x: Math.random() * width, y: Math.random() * height, vx: Math.cos(angle) * speed,
               vy: Math.sin(angle) * speed, depth, r: 0.7 + depth * 1.4, phase: Math.random() * 6.3,
               color: i % 3 === 0 ? BLUE : GOLD, lit: 0, litTarget: 0, litAt: 0 };
    }

    function resize() {
      const ratio = Math.min(window.devicePixelRatio || 1, 1.5);
      const oldW = width || window.innerWidth, oldH = height || window.innerHeight;
      width = window.innerWidth; height = window.innerHeight;
      canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      const count = width < 700 ? 34 : width < 1200 ? 58 : 80;   // moins de points sur petit écran
      points.forEach((p) => { p.x *= width / oldW; p.y *= height / oldH; });
      while (points.length < count) points.push(makePoint(points.length));
      points.length = count;
      if (reduceMotion) draw(performance.now(), 0);            // image fixe
    }

    // Cible des lignes pendant le traitement : la frise, sinon le centre de l'écran.
    function target() {
      const card = document.querySelector(".rk-step.active");
      const box = card && card.closest(".rk-card");
      const r = box && box.getBoundingClientRect();
      return r && r.width ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : { x: width / 2, y: height / 2 };
    }

    // Pendant le traitement : une dizaine de points allumés, renouvelés par petits groupes (la recherche « balaie »).
    function updateLit(now) {
      const want = busy && !reduceMotion;
      if (!want) { points.forEach((p) => { p.litTarget = 0; }); return; }
      if (now < nextSwap) return;
      nextSwap = now + 1400;
      const lit = points.filter((p) => p.litTarget);
      lit.slice(0, lit.length >= 10 ? 3 : 0).forEach((p) => { p.litTarget = 0; });
      const idle = points.filter((p) => !p.litTarget && p.lit < 0.05);
      for (let k = lit.length >= 10 ? 3 : 10 - lit.length; k > 0 && idle.length; k--) {
        const p = idle.splice(Math.floor(Math.random() * idle.length), 1)[0];
        p.litTarget = 1; p.litAt = now + Math.random() * 500;   // départs décalés
      }
    }

    function draw(now, dt) {
      ctx.clearRect(0, 0, width, height);
      mouse.x += (mouse.tx - mouse.x) * Math.min(1, dt * 2);
      mouse.y += (mouse.ty - mouse.y) * Math.min(1, dt * 2);
      busyLevel += ((busy && !reduceMotion ? 1 : 0) - busyLevel) * Math.min(1, dt * (busy ? 1.6 : 0.8));
      const linkDist = Math.min(150, Math.max(100, width / 11)), t = now / 1000;

      // positions affichées (avec parallaxe), puis déplacement lent et rebouclage aux bords
      for (const p of points) {
        p.x += p.vx * dt; p.y += p.vy * dt;
        if (p.x < -20) p.x = width + 20; else if (p.x > width + 20) p.x = -20;
        if (p.y < -20) p.y = height + 20; else if (p.y > height + 20) p.y = -20;
        p.sx = p.x - mouse.x * 22 * p.depth; p.sy = p.y - mouse.y * 16 * p.depth;
        p.lit += (p.litTarget - p.lit) * Math.min(1, dt * (p.litTarget ? 2.2 : 0.9));
      }

      // liens entre points proches
      ctx.lineWidth = 0.6;
      for (let i = 0; i < points.length; i++) {
        const a = points[i];
        for (let j = i + 1; j < points.length; j++) {
          const b = points[j], dx = a.sx - b.sx, dy = a.sy - b.sy, d2 = dx * dx + dy * dy;
          if (d2 > linkDist * linkDist) continue;
          const alpha = (1 - Math.sqrt(d2) / linkDist) * 0.2 * Math.min(a.depth, b.depth) * 1.6;
          ctx.strokeStyle = `rgba(${GOLD.join(",")},${alpha.toFixed(3)})`;
          ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();
        }
      }

      // traitement en cours : lignes qui se tracent des points allumés vers la frise, avec un éclat qui y court
      const lit = points.filter((p) => p.lit > 0.02);
      if (lit.length) {
        const c = target();
        for (const p of lit) {
          const grow = Math.max(0, Math.min(1, (now - p.litAt) / 1100));
          if (!grow) continue;
          const ease = 1 - Math.pow(1 - grow, 3), ex = p.sx + (c.x - p.sx) * ease, ey = p.sy + (c.y - p.sy) * ease;
          const grad = ctx.createLinearGradient(p.sx, p.sy, ex, ey);
          grad.addColorStop(0, `rgba(232,207,152,${(0.42 * p.lit).toFixed(3)})`);
          grad.addColorStop(1, "rgba(200,169,106,0)");
          ctx.strokeStyle = grad; ctx.lineWidth = 0.9;
          ctx.beginPath(); ctx.moveTo(p.sx, p.sy); ctx.lineTo(ex, ey); ctx.stroke();
          const k = ((now - p.litAt) / 1600) % 1;              // éclat qui part du point vers la frise
          ctx.fillStyle = `rgba(243,217,162,${(0.55 * p.lit * (1 - k)).toFixed(3)})`;
          ctx.beginPath(); ctx.arc(p.sx + (ex - p.sx) * k, p.sy + (ey - p.sy) * k, 1.3, 0, 6.283); ctx.fill();
        }
      }

      // points : scintillement lent ; halo doré pour les points allumés
      for (const p of points) {
        const twinkle = 0.7 + 0.3 * Math.sin(t * 0.5 + p.phase);
        const col = p.lit > 0.02 ? GOLD : p.color;
        if (p.lit > 0.02) {
          const halo = ctx.createRadialGradient(p.sx, p.sy, 0, p.sx, p.sy, 14);
          halo.addColorStop(0, `rgba(232,207,152,${(0.35 * p.lit).toFixed(3)})`);
          halo.addColorStop(1, "rgba(232,207,152,0)");
          ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(p.sx, p.sy, 14, 0, 6.283); ctx.fill();
        }
        ctx.fillStyle = `rgba(${col.join(",")},${((0.35 + 0.4 * p.depth) * twinkle + 0.4 * p.lit).toFixed(3)})`;
        ctx.beginPath(); ctx.arc(p.sx, p.sy, p.r + p.lit * 1.3, 0, 6.283); ctx.fill();
      }
      bg.classList.toggle("busy", busyLevel > 0.5);
    }

    function frame(now) {
      raf = requestAnimationFrame(frame);
      if (now - last < FRAME_MS - 1) return;                   // plafond de 30 images/s
      const dt = last ? Math.min(0.1, (now - last) / 1000) : 0;
      last = now;
      updateLit(now);
      draw(now, dt);
    }

    function play() { if (!raf && !reduceMotion) { last = 0; raf = requestAnimationFrame(frame); } }
    function pause() { cancelAnimationFrame(raf); raf = 0; }

    window.addEventListener("resize", resize);
    if (!reduceMotion) {
      window.addEventListener("pointermove", (e) => {
        mouse.tx = e.clientX / window.innerWidth * 2 - 1; mouse.ty = e.clientY / window.innerHeight * 2 - 1;
      }, { passive: true });
      document.addEventListener("visibilitychange", () => (document.hidden ? pause() : play()));  // onglet caché
    }
    resize();
    if (!document.hidden) play();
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
    busy = !!document.querySelector(".rk-step.active");  // frise en cours : le fond réagit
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
