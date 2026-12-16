// Landing: dibuja el plano del ensayo de ejemplo y anima el sello y la barra del IC al aparecer.
(function () {
  document.documentElement.classList.add("js");
  document.body.classList.add("js");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const NS = "http://www.w3.org/2000/svg";

  // Orden real que sorteó el motor para "Híbridos de maíz" en el lote demo (4 bloques x 3 franjas).
  const BLOCKS = [["A", "B", "C"], ["C", "A", "B"], ["A", "B", "C"], ["B", "C", "A"]];
  const FILL = { C: "url(#hatch-ctrl)", A: "#1F7373", B: "#5B3A7A" };

  function el(name, attrs, parent) {
    const n = document.createElementNS(NS, name);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }

  function drawStrips(g, x0, y0, w, h, gap, labels) {
    const bw = (w - gap * 3) / 4, sw = bw / 3;
    let i = 0;
    BLOCKS.forEach((blk, b) => {
      const bx = x0 + b * (bw + gap);
      blk.forEach((t, s) => {
        const r = el("rect", { x: bx + s * sw, y: y0, width: sw - 1, height: h, fill: FILL[t] }, g);
        if (t !== "C") r.setAttribute("stroke", "rgba(255,255,255,.35)");
        if (!reduce) {
          r.style.transform = "scaleY(0)";
          r.style.transition = `transform 500ms ease-out ${120 + i * 45}ms`;
          requestAnimationFrame(() => requestAnimationFrame(() => (r.style.transform = "scaleY(1)")));
        }
        i++;
      });
      el("rect", { x: bx - 0.5, y: y0, width: bw, height: h, fill: "none", stroke: "#15241B", "stroke-width": labels ? 2 : 1.5 }, g);
      if (labels) {
        el("rect", { x: bx + bw / 2 - 38, y: y0 + 12, width: 76, height: 24, rx: 3, fill: "#fff", stroke: "#15241B", "stroke-width": 1 }, g);
        const tx = el("text", { x: bx + bw / 2, y: y0 + 29, "text-anchor": "middle", class: "svg-strip-label" }, g);
        tx.textContent = "BLOQUE " + (b + 1);
        tx.setAttribute("font-size", "13");
      }
    });
  }

  const strips = document.getElementById("strips");
  if (strips) drawStrips(strips, 36, 65, 440, 340, 12, true);
  const mini = document.getElementById("mini-strips");
  if (mini) drawStrips(mini, 18, 16, 204, 88, 8, false);

  // Aparición: sello, barra del IC y trazo del lote
  const targets = document.querySelectorAll("[data-animate], .l-report, .l-steps li, .l-draw");
  if (reduce || !("IntersectionObserver" in window)) {
    targets.forEach((t) => t.classList.add("in"));
    return;
  }
  const io = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (!e.isIntersecting) return;
      const t = e.target;
      // El sello cae después de que se dibuja la barra (DESIGN.md › Motion)
      const delay = t.classList.contains("stamp") ? (t.closest(".l-report") ? 550 : 900) : 0;
      setTimeout(() => t.classList.add("in"), delay);
      io.unobserve(t);
    });
  }, { threshold: 0.35 });
  targets.forEach((t) => io.observe(t));
})();
