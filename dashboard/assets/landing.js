/* iSigma landing page: scroll reveals, parallax, 3D tilt, the live free health check and the 3D globe. */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const FINE = matchMedia("(pointer: fine)").matches;
  $("#yr").textContent = new Date().getFullYear();

  // ---------------------------------------------------------------- nav
  const nav = $("#nav");
  $("#burger").onclick = () => nav.classList.toggle("open");
  $$(".links a").forEach((a) => (a.onclick = () => nav.classList.remove("open")));

  // ---------------------------------------------------------------- reveal on scroll, counters, rings
  const io = new IntersectionObserver((es) => es.forEach((e) => {
    if (!e.isIntersecting) return;
    const el = e.target; el.classList.add("in"); io.unobserve(el);
    $$("[data-count]", el).forEach(count);
    $$(".ring", el).forEach((r) => r.classList.add("in"));
    if (el.classList.contains("fixcard")) playFix();
  }), { threshold: 0.15, rootMargin: "0px 0px -60px 0px" });
  $$(".reveal").forEach((el) => io.observe(el));
  function count(el) {
    const to = +el.dataset.count, suf = el.dataset.suffix || "", t0 = performance.now(), dur = REDUCED ? 0 : 1400;
    const step = (t) => { const k = dur ? Math.min(1, (t - t0) / dur) : 1; el.textContent = Math.round(to * (1 - Math.pow(1 - k, 3))) + suf; if (k < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  }

  // ---------------------------------------------------------------- scroll: progress, parallax, 3D device, steps line
  const device = $("#device"), stage = $("#stage"), fill = $("#lineFill"), steps = $("#steps");
  const par = $$("[data-speed]");
  let mx = 0, my = 0, sy = 0, ticking = false;
  function frame() {
    ticking = false;
    const h = document.documentElement.scrollHeight - innerHeight;
    $("#progress").style.width = (h > 0 ? (sy / h) * 100 : 0) + "%";
    nav.classList.toggle("solid", sy > 40);
    if (!REDUCED) {
      par.forEach((el) => { const r = el.parentElement.getBoundingClientRect(); el.style.transform = `translate3d(0, ${(-r.top) * +el.dataset.speed}px, 0)`; });
      if (device) {
        const k = Math.min(1, Math.max(0, sy / (innerHeight * 0.7)));
        device.style.transform = `rotateX(${24 * (1 - k) + my * -4}deg) rotateY(${mx * 6}deg) scale(${0.94 + 0.06 * k})`;
        $$(".float", stage).forEach((f) => { const d = +f.dataset.depth; f.style.transform = `translate3d(${mx * d * 0.4}px, ${my * d * 0.3 - k * d * 0.6}px, 0)`; });
      }
      const pp = $("#papers");
      if (pp) { const r = pp.getBoundingClientRect(), c = (r.top + r.height / 2 - innerHeight / 2) / innerHeight;
        $$("[data-depth]", pp).forEach((el) => { el.style.translate = `${mx * +el.dataset.depth * 0.3}px ${c * +el.dataset.depth}px`; }); }
    }
    if (steps && fill) { const r = steps.getBoundingClientRect(); const k = Math.min(1, Math.max(0, (innerHeight * 0.6 - r.top) / r.height)); fill.style.height = k * 100 + "%"; }
  }
  const req = () => { if (!ticking) { ticking = true; requestAnimationFrame(frame); } };
  addEventListener("scroll", () => { sy = scrollY; req(); }, { passive: true });
  addEventListener("resize", req);
  if (FINE) addEventListener("mousemove", (e) => { mx = e.clientX / innerWidth - 0.5; my = e.clientY / innerHeight - 0.5; req(); }, { passive: true });
  frame();

  // ---------------------------------------------------------------- 3D tilt cards with a light that follows the pointer
  if (FINE && !REDUCED) $$("[data-tilt]").forEach((el) => {
    el.addEventListener("mousemove", (e) => {
      const r = el.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
      el.style.transform = `perspective(900px) rotateX(${(0.5 - y) * 8}deg) rotateY(${(x - 0.5) * 10}deg) translateZ(0)`;
      el.style.setProperty("--mx", x * 100 + "%"); el.style.setProperty("--my", y * 100 + "%");
    });
    el.addEventListener("mouseleave", () => { el.style.transition = "transform .6s cubic-bezier(.2,.7,.2,1)"; el.style.transform = ""; setTimeout(() => (el.style.transition = ""), 600); });
  });

  // ---------------------------------------------------------------- the fix timeline plays step by step
  let fixTimer = null;
  function playFix() {
    const st = $$(".fx-step"); let i = 0;
    clearInterval(fixTimer);
    st.forEach((s) => s.classList.remove("on"));
    fixTimer = setInterval(() => { if (i < st.length) st[i++].classList.add("on"); else { i = 0; st.forEach((s) => s.classList.remove("on")); } }, REDUCED ? 99999 : 900);
    if (REDUCED) st.forEach((s) => s.classList.add("on"));
  }

  // ---------------------------------------------------------------- orbit of platforms (3D ellipse with depth)
  const orbit = $(".orbit"), wrap = $(".orbit-wrap");
  if (orbit && wrap) {
    const items = $$(".ring span", orbit).map((s) => {
      const lab = document.createElement("div"); lab.className = "orbit-label"; lab.textContent = s.textContent; wrap.appendChild(lab);
      return { lab, a: parseFloat(getComputedStyle(s).getPropertyValue("--a")) * Math.PI / 180, R: s.parentElement.classList.contains("r1") ? 150 : 240, dir: s.parentElement.classList.contains("r1") ? 1 : -0.66 };
    });
    const tilt = Math.cos(58 * Math.PI / 180);
    const spin = (t) => {
      const scale = innerWidth < 680 ? 0.66 : 1, cx = wrap.clientWidth / 2, cy = wrap.clientHeight / 2;
      items.forEach((it) => {
        const ang = it.a + (REDUCED ? 0 : t / 1000 * 0.157 * it.dir);
        const x = Math.cos(ang) * it.R * scale, y = Math.sin(ang) * it.R * scale * tilt, depth = (Math.sin(ang) + 1) / 2;
        it.lab.style.transform = `translate(${cx + x}px, ${cy + y}px) translate(-50%, -50%) scale(${0.82 + depth * 0.3})`;
        it.lab.style.zIndex = Math.round(depth * 10) + (Math.sin(ang) > 0 ? 10 : 0);
        it.lab.style.opacity = 0.55 + depth * 0.45;
      });
      requestAnimationFrame(spin);
    };
    requestAnimationFrame(spin);
  }

  // ---------------------------------------------------------------- Admin / Developer switch
  $$(".mode-switch button").forEach((b) => (b.onclick = () => {
    $$(".mode-switch button").forEach((x) => x.classList.toggle("on", x === b));
    $(".mode-switch").classList.toggle("dev", b.dataset.m === "dev");
    $$(".mv").forEach((v) => v.classList.toggle("on", v.classList.contains(b.dataset.m)));
  }));

  // ---------------------------------------------------------------- pricing (from the server, so it always matches checkout)
  const FALLBACK = { symbol: "₹", period: "month", plans: {
    starter: { name: "Starter", price: 1999, tagline: "For a business with a few websites", features: ["5 websites", "Daily health checks + 24/7 uptime monitoring", "Scheduled PDF reports by email", "One-click fixes for WordPress", "Email support"] },
    growth: { name: "Growth", price: 4999, popular: true, tagline: "For agencies and growing teams", features: ["25 websites", "Everything in Starter", "Autopilot fixes with automatic rollback", "Malware scan, firewall and login protection", "Client-ready monthly care reports", "Priority support"] },
    enterprise: { name: "Enterprise", price: 14999, tagline: "For large fleets and enterprises", features: ["Unlimited websites", "Everything in Growth", "Database analysis and clean-up", "Staging-first fixes", "Dedicated success manager", "Custom SLAs"] } } };
  const drawPrices = (P) => {
    $("#prices").innerHTML = Object.entries(P.plans).map(([k, v], i) => `<div class="price ${v.popular ? "pop" : ""} reveal ${["", "d1", "d2"][i] || ""}">${v.popular ? '<span class="badge">Most popular</span>' : ""}
      <h3>${esc(v.name)}</h3><div class="tag">${esc(v.tagline || "")}</div><div class="amt">${esc(P.symbol)}${Number(v.price).toLocaleString()}<small> / ${esc(P.period)}</small></div>
      <ul>${v.features.map((f) => `<li>${esc(f)}</li>`).join("")}</ul><a class="btn" href="/register?plan=${k}">Choose ${esc(v.name)}</a></div>`).join("");
    $$("#prices .reveal").forEach((el) => io.observe(el));
  };
  fetch("/api/public/plans").then((r) => (r.ok ? r.json() : FALLBACK)).then(drawPrices).catch(() => drawPrices(FALLBACK));

  // ---------------------------------------------------------------- the free health check, right in the hero
  const form = $("#check"), out = $("#result");
  const GRADE = (s) => (s >= 90 ? "A" : s >= 80 ? "B" : s >= 70 ? "C" : s >= 60 ? "D" : "F");
  const SAY = { A: "Your website is in great shape", B: "Your website is doing well", C: "Your website works, with room to improve", D: "Your website needs a little care", F: "Your website needs a little care" };
  $("#toCheck").onclick = (e) => { e.preventDefault(); scrollTo({ top: 0, behavior: REDUCED ? "auto" : "smooth" }); setTimeout(() => form.url.focus(), 500); };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const btn = $("button", form), url = form.url.value.trim();
    if (!url) return;
    btn.disabled = true; btn.textContent = "Checking…";
    out.hidden = false;
    out.innerHTML = `<div class="r-top"><div class="r-grade" style="background:#e6f0fa;color:#1f6fb2">…</div><div><b>Checking ${esc(url)}</b><br><small id="rstep">Starting</small></div></div><div class="bar"><i id="rbar" style="width:4%"></i></div>`;
    try {
      const r = await fetch("/api/check", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "The check could not start");
      let s;
      for (let i = 0; i < 120; i++) {
        await new Promise((ok) => setTimeout(ok, 1500));
        s = await (await fetch("/api/scans/" + d.id)).json();
        if (s.status !== "running") break;
        const st = $("#rstep"), bar = $("#rbar"); if (st) st.textContent = s.step || "Checking"; if (bar) bar.style.width = Math.max(4, s.progress || 0) + "%";
      }
      if (!s || s.status !== "done") throw new Error((s && s.error) || "The check took too long. Try again in a minute.");
      if (s.reachable === false) {
        out.innerHTML = `<div class="r-top"><div class="r-grade gD">!</div><div><b>We could not check this site</b><br><small>${esc((s.findings[0] || {}).detail || "No answer from the server.")}</small></div></div>`;
      } else {
        const g = GRADE(s.score.overall), real = s.findings.filter((f) => f.severity !== "info");
        out.innerHTML = `<div class="r-top"><div class="r-grade g${g}">${g}</div><div><b>${SAY[g]}</b><br><small>${esc(new URL(s.url).hostname)} · ${s.score.overall}/100 · ${real.length} thing${real.length === 1 ? "" : "s"} to improve</small></div></div>
          ${real.length ? `<ul>${real.slice(0, 3).map((f) => `<li><b>${esc(f.title)}</b></li>`).join("")}</ul>` : "<p>Nothing to improve. 🎉</p>"}
          <div class="r-acts"><a href="/api/scans/${esc(s.id)}/report.html" target="_blank" rel="noopener">Open the full report →</a><a href="/api/scans/${esc(s.id)}/report.pdf?download=1">Download the PDF</a><a href="/register">Fix these with iSigma →</a></div>`;
      }
    } catch (err) {
      out.innerHTML = `<div class="r-top"><div class="r-grade gF">!</div><div><b>${esc(err.message)}</b></div></div>`;
    } finally { btn.disabled = false; btn.textContent = "Run a free health check"; }
  };

  // ---------------------------------------------------------------- 3D globe (called by the module script once three.js loads)
  window.ISIGMA_GLOBE = (THREE) => {
    const canvas = $("#globe"), hero = $(".hero");
    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
    camera.position.set(0, 0, 9);
    const world = new THREE.Group(); scene.add(world);
    const R = 2.6, N = innerWidth < 700 ? 900 : 1700;
    // nodes on a sphere (Fibonacci lattice): every dot is a website
    const pos = new Float32Array(N * 3), col = new Float32Array(N * 3), pts = [];
    const cA = new THREE.Color("#4aa3ec"), cB = new THREE.Color("#7ee08a"), cC = new THREE.Color("#f08a4b");
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), th = i * Math.PI * (3 - Math.sqrt(5));
      const v = new THREE.Vector3(Math.cos(th) * r, y, Math.sin(th) * r).multiplyScalar(R);
      pts.push(v); v.toArray(pos, i * 3);
      const c = Math.random() < 0.06 ? cC : Math.random() < 0.35 ? cB : cA; c.toArray(col, i * 3);
    }
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    const dot = document.createElement("canvas"); dot.width = dot.height = 64; const dc = dot.getContext("2d");
    const grd = dc.createRadialGradient(32, 32, 0, 32, 32, 32); grd.addColorStop(0, "rgba(255,255,255,1)"); grd.addColorStop(0.3, "rgba(255,255,255,.8)"); grd.addColorStop(1, "rgba(255,255,255,0)"); dc.fillStyle = grd; dc.fillRect(0, 0, 64, 64);
    world.add(new THREE.Points(g, new THREE.PointsMaterial({ size: 0.07, map: new THREE.CanvasTexture(dot), vertexColors: true, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending })));
    // a faint inner shell
    world.add(new THREE.Mesh(new THREE.SphereGeometry(R * 0.985, 48, 48), new THREE.MeshBasicMaterial({ color: 0x0b2a52, transparent: true, opacity: 0.35 })));
    // arcs between sites with a travelling pulse: checks and fixes flowing through the network
    const arcs = [];
    for (let i = 0; i < 26; i++) {
      const a = pts[(Math.random() * N) | 0], b = pts[(Math.random() * N) | 0];
      if (a.distanceTo(b) < 1.4) continue;
      const mid = a.clone().add(b).multiplyScalar(0.5).normalize().multiplyScalar(R + a.distanceTo(b) * 0.45);
      const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
      const color = i % 5 === 0 ? 0xf08a4b : i % 2 ? 0x7ee08a : 0x6cc3ff;
      world.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(60)), new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.28, blending: THREE.AdditiveBlending })));
      const p = new THREE.Mesh(new THREE.SphereGeometry(0.028, 12, 12), new THREE.MeshBasicMaterial({ color, blending: THREE.AdditiveBlending, transparent: true }));
      world.add(p); arcs.push({ curve, p, t: Math.random(), s: 0.12 + Math.random() * 0.25 });
    }
    // orbit rings around the globe
    const ringMat = (c, o) => new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: o, blending: THREE.AdditiveBlending, side: THREE.DoubleSide });
    const r1 = new THREE.Mesh(new THREE.TorusGeometry(R * 1.32, 0.008, 8, 200), ringMat(0x6cc3ff, 0.32)); r1.rotation.x = Math.PI / 2.3; scene.add(r1);
    const r2 = new THREE.Mesh(new THREE.TorusGeometry(R * 1.55, 0.006, 8, 200), ringMat(0x7ee08a, 0.22)); r2.rotation.x = Math.PI / 1.8; r2.rotation.y = 0.4; scene.add(r2);
    const sat = new THREE.Mesh(new THREE.SphereGeometry(0.05, 16, 16), ringMat(0xffffff, 1)); scene.add(sat);
    // starfield
    const sN = 600, sp = new Float32Array(sN * 3);
    for (let i = 0; i < sN * 3; i++) sp[i] = (Math.random() - 0.5) * 40;
    const sg = new THREE.BufferGeometry(); sg.setAttribute("position", new THREE.BufferAttribute(sp, 3));
    const stars = new THREE.Points(sg, new THREE.PointsMaterial({ size: 0.03, color: 0x9db1cf, transparent: true, opacity: 0.6 })); scene.add(stars);

    const size = () => {
      const w = hero.clientWidth, h = hero.clientHeight;
      renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
      // keep the globe behind the headline on wide screens, centred and smaller on phones
      world.position.set(0, w > 900 ? -3.35 : -2.6, 0); world.scale.setScalar(w > 900 ? 1.6 : 1.0);
      r1.position.copy(world.position); r2.position.copy(world.position); r1.scale.setScalar(world.scale.x); r2.scale.setScalar(world.scale.x);
    };
    size(); addEventListener("resize", size);
    let visible = true;
    new IntersectionObserver((e) => (visible = e[0].isIntersecting)).observe(hero);
    const clock = new THREE.Clock();
    const loop = () => {
      requestAnimationFrame(loop);
      if (!visible) return;
      const dt = Math.min(clock.getDelta(), 0.05), t = clock.elapsedTime;
      if (!REDUCED) {
        world.rotation.y += dt * 0.08; world.rotation.x += ((my * 0.3) - world.rotation.x) * 0.04;
        r1.rotation.z += dt * 0.12; r2.rotation.z -= dt * 0.08; stars.rotation.y += dt * 0.004;
        camera.position.x += (mx * 1.2 - camera.position.x) * 0.04; camera.position.y += (-my * 0.8 - camera.position.y) * 0.04; camera.lookAt(0, 0, 0);
        arcs.forEach((a) => { a.t = (a.t + dt * a.s) % 1; a.p.position.copy(a.curve.getPoint(a.t)); a.p.scale.setScalar(0.5 + Math.sin(a.t * Math.PI) * 0.7); });
        const st = t * 0.5; sat.position.set(Math.cos(st) * R * 1.32 * world.scale.x, 0, Math.sin(st) * R * 1.32 * world.scale.x).applyEuler(r1.rotation).add(world.position);
        // the hero fades the globe slightly as you scroll away
        canvas.style.opacity = String(Math.max(0, 0.95 - sy / (innerHeight * 1.2)));
      }
      renderer.render(scene, camera);
    };
    loop();
  };
})();
