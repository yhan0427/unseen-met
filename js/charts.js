/* Dot + 95% CI charts: "share of objects on view" for each group,
   with a reference line at the collection-wide share. Plain SVG, no library. */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const tip = () => document.getElementById("tooltip");

  function el(name, attrs, parent) {
    const n = document.createElementNS(NS, name);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  const pct = (x, d = 1) => (x * 100).toFixed(d) + "%";
  const fmt = (n) => n.toLocaleString("en-US");

  function niceMax(v) {
    const steps = [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.8, 1];
    return steps.find((s) => s >= v) || 1;
  }

  function showTip(evt, html) {
    const t = tip();
    t.innerHTML = html;
    t.hidden = false;
    let x, y;
    if (evt && evt.clientX !== undefined && evt.type.startsWith("mouse")) {
      x = evt.clientX; y = evt.clientY;
    } else {
      const r = evt.currentTarget.getBoundingClientRect();
      x = r.left + r.width / 2; y = r.top;
    }
    const w = t.offsetWidth, h = t.offsetHeight;
    t.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, x + 12)) + "px";
    t.style.top = Math.max(8, y - h - 12) + "px";
  }
  function hideTip() { tip().hidden = true; }

  /**
   * rows: [{group, label, share_on_view, ci95:[lo,hi], n_sample, est_objects, est_on_view}]
   */
  function dotCI(fig, { title, sub, rows, overall, caption, labels }) {
    fig.innerHTML = "";
    const h3 = document.createElement("h3"); h3.textContent = title; fig.appendChild(h3);
    if (sub) { const p = document.createElement("p"); p.className = "sub"; p.textContent = sub; fig.appendChild(p); }

    const labelW = 128, padR = 14, rowH = 28, top = 8, axisH = 24;
    const W = 290, H = top + rows.length * rowH + axisH;
    const max = niceMax(Math.max(overall * 1.2, ...rows.map((r) => r.ci95[1])));
    const x = (v) => labelW + (v / max) * (W - labelW - padR);

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": `${title}. ${rows.map((r) => `${r.label}: ${pct(r.share_on_view)} on view`).join("; ")}.` }, fig);

    // grid + axis
    const ticks = [0, max / 2, max];
    const g = el("g", { class: "grid" }, svg);
    const ax = el("g", { class: "axis" }, svg);
    ticks.forEach((t) => {
      el("line", { x1: x(t), x2: x(t), y1: top - 4, y2: H - axisH + 2 }, g);
      const tx = el("text", { x: x(t), y: H - 8, "text-anchor": "middle" }, ax);
      tx.textContent = pct(t, 0);
    });

    // reference line: collection-wide share
    el("line", { class: "ref", x1: x(overall), x2: x(overall), y1: top - 6, y2: H - axisH + 2 }, svg);

    rows.forEach((r, i) => {
      const cy = top + i * rowH + rowH / 2;
      const row = el("g", { class: "row", tabindex: "0", role: "listitem",
        "aria-label": `${r.label}: ${pct(r.share_on_view)} on view, 95% CI ${pct(r.ci95[0])} to ${pct(r.ci95[1])}, ${fmt(r.n_sample)} sampled objects` }, svg);
      el("rect", { class: "hit", x: 0, y: cy - rowH / 2, width: W, height: rowH }, row);
      const lbl = el("text", { class: "lbl", x: labelW - 10, y: cy + 4, "text-anchor": "end" }, row);
      lbl.textContent = r.label;
      el("line", { class: "ci", x1: x(r.ci95[0]), x2: Math.max(x(r.ci95[1]), x(r.ci95[0]) + 0.5), y1: cy, y2: cy }, row);
      el("circle", { class: "dot", cx: x(r.share_on_view), cy, r: 5.5 }, row);

      const html = `<b>${r.label}</b><br>${pct(r.share_on_view)} on view <span style="opacity:.75">(95% CI ${pct(r.ci95[0])}–${pct(r.ci95[1])})</span><br>` +
        `≈ ${fmt(r.est_on_view)} of ${fmt(r.est_objects)} objects<br><span style="opacity:.75">${fmt(r.n_sample)} sampled · ${labels.wallShare} ${pct(r.share_of_wall)} · ${labels.storeShare} ${pct(r.share_of_storage)}</span>`;
      row.addEventListener("mousemove", (e) => showTip(e, html));
      row.addEventListener("mouseleave", hideTip);
      row.addEventListener("focus", (e) => showTip(e, html));
      row.addEventListener("blur", hideTip);
    });
    svg.setAttribute("role", "list");

    const cap = document.createElement("figcaption");
    cap.textContent = caption;
    fig.appendChild(cap);
  }

  function table(container, title, rows, labels) {
    const wrap = document.createElement("div"); wrap.className = "table-wrap";
    const t = document.createElement("table");
    t.innerHTML = `<caption>${title}</caption><thead><tr><th>${labels.group}</th><th>${labels.sampled}</th><th>${labels.onView}</th><th>95% CI</th><th>${labels.wallShare}</th><th>${labels.storeShare}</th></tr></thead>`;
    const tb = document.createElement("tbody");
    rows.forEach((r) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${r.label}</td><td>${fmt(r.n_sample)}</td><td>${pct(r.share_on_view)}</td><td>${pct(r.ci95[0])}–${pct(r.ci95[1])}</td><td>${pct(r.share_of_wall)}</td><td>${pct(r.share_of_storage)}</td>`;
      tb.appendChild(tr);
    });
    t.appendChild(tb); wrap.appendChild(t); container.appendChild(wrap);
  }

  window.UMCharts = { dotCI, table, pct, fmt };
})();
