"use strict";
/* The 3D objects: paper, magnifying glass, booklets and beakers, lit by one lamp.
   Each group sits exactly over a box in the page (a "slot"), so the layout stays in CSS. */
function createScene(canvas) {
  const T = THREE, C = { navy: "#0a1734", blue: "#2a4da8", pearl: "#f3f3f0", coral: "#ff5147" };
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v)), mix = (a, b, t) => a + (b - a) * t;
  const ease = (t) => 1 - (1 - t) ** 3, chance = (n) => { const s = Math.sin(n * 127.1) * 43758.5; return s - Math.floor(s); };
  const FONT = '"Funnel Display", "Segoe UI", sans-serif';

  const renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "high-performance" });
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFShadowMap;
  const world = new T.Scene(), camera = new T.PerspectiveCamera(28, 1, .1, 60);
  camera.position.z = 10;
  const HIGH = 2 * Math.tan(14 * Math.PI / 180) * 10; // world units that fit the window's height

  /* Light: a lamp at the top left, and a small studio that metal and glass can reflect */
  const lamp = new T.DirectionalLight("#fff9f0", 1.95);
  lamp.position.set(-4.5, 6.5, 8); lamp.castShadow = true;
  Object.assign(lamp.shadow.camera, { left: -7, right: 7, top: 5, bottom: -5, near: 1, far: 26 });
  lamp.shadow.mapSize.set(2048, 2048); lamp.shadow.radius = 5; lamp.shadow.bias = -.0004; lamp.shadow.normalBias = .03;
  const fill = new T.DirectionalLight("#dfe8ff", .75); fill.position.set(5, 1, 8);
  world.add(lamp, fill);
  /* The wall behind everything is drawn here too, so that glass has something to show through it */
  const wall = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({ depthWrite: false, depthTest: false, uniforms: { shape: { value: new T.Vector2(1, 1) }, look: { value: 0 }, day: { value: 0 } },
    vertexShader: "varying vec2 at; void main(){ at = position.xy * .5 + .5; gl_Position = vec4(position.xy, 1., 1.); }",
    fragmentShader: `varying vec2 at; uniform vec2 shape; uniform float day; uniform int look; // 0 navy, 1 the menu's coral, 2 nothing
      void main(){
        if (look == 2) discard;
        float d = length((at - vec2(.7, .62)) * shape / vec2(.75, .62));
        vec3 c = mix(vec3(.0212, .0648, .2307), vec3(.0076, .0252, .1022), smoothstep(0., .5, d)); c = mix(c, vec3(.0030, .0086, .0343), smoothstep(.35, 1.05, d));
        vec3 l = mix(vec3(.965, .957, .930), vec3(.855, .863, .863), smoothstep(0., .5, d)); l = mix(l, vec3(.651, .694, .783), smoothstep(.35, 1.05, d));
        c = mix(c, l, day);
        if (look == 1) c = vec3(1., .118, .091);
        gl_FragColor = vec4(c, 1.);
        #include <colorspace_fragment>
        gl_FragColor.rgb += (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) / 200.;
      }` }));
  wall.frustumCulled = false; wall.renderOrder = -1;
  // In the menu the page itself supplies the coral, so the wall is drawn only for what shows through glass.
  wall.onBeforeRender = (r) => { wall.material.uniforms.look.value = !menu ? 0 : r.getRenderTarget() ? 1 : 2; wall.material.uniformsNeedUpdate = true; };
  world.add(wall);
  {
    const studio = new T.Scene(), panel = (color, power, w, h, x, y, z) => {
      const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color(color).multiplyScalar(power), side: T.DoubleSide }));
      m.position.set(x, y, z); m.lookAt(0, 0, 0); studio.add(m);
    };
    studio.add(new T.Mesh(new T.SphereGeometry(20), new T.MeshBasicMaterial({ color: "#80858f", side: T.BackSide })));
    panel("#fff3e2", 9, 7, 4, -7, 8, 7); panel("#ffffff", 5, 2, 9, 10, 2, 4); panel("#9db6ff", 3, 9, 2, 0, -8, 5); panel("#ffffff", 3, 10, 3, 0, 9, -5);
    const maker = new T.PMREMGenerator(renderer);
    world.environment = maker.fromScene(studio, .03).texture;
  }

  /* Pictures drawn onto the objects */
  const drawn = (w, h, draw) => {
    const c = document.createElement("canvas"); c.width = w; c.height = h; draw(c.getContext("2d"), w, h);
    const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8; return t;
  };
  const grain = drawn(256, 256, (g, w, h) => {
    const d = g.createImageData(w, h);
    for (let i = 0; i < w * h; i++) { d.data.fill(150 + chance(i) * 70 + chance(Math.floor(i / 7) + 9e4) * 34, i * 4, i * 4 + 3); d.data[i * 4 + 3] = 255; }
    g.putImageData(d, 0, 0);
  });
  grain.colorSpace = T.NoColorSpace; grain.wrapS = grain.wrapT = T.RepeatWrapping; grain.repeat.set(3, 4);
  function wrap(g, text, x, y, width, line, most = 99) {
    let row = "", n = 0;
    for (const word of text.split(/(?<=[-_ ])/)) {
      if (row && g.measureText((row + word).trimEnd()).width > width) { g.fillText(row.trimEnd(), x, y + n++ * line); row = ""; if (n >= most) return y + n * line; }
      row += word;
    }
    g.fillText(row, x, y + n * line);
    return y + (n + 1) * line;
  }
  const PROSE = [ // what the loose pages say; decoration, but true
    "Ask in your own words. DocLens looks through every passage and table in your PDFs, once by meaning and once by exact words, and keeps the few that fit your question best.",
    "Every fact in an answer carries a number. Follow it to the source: the file, the page and the very passage or table it was taken from, so you can check it yourself.",
    "When your documents do not hold the answer, DocLens says so instead of guessing. Your files stay on this PC. Only the question and the passages found are sent to the AI model.",
  ];
  function pageArt(kind, title) {
    return drawn(1024, 1448, (g, w, h) => {
      const L = 110, W = w - 220;
      g.fillStyle = "#fbfaf6"; g.fillRect(0, 0, w, h);
      g.fillStyle = C.navy; g.textBaseline = "alphabetic";
      g.font = `600 58px ${FONT}`;
      let y = wrap(g, title, L, 170, W, 64, 2) + 14;
      const prose = (i, mark) => {
        g.font = `400 25px ${FONT}`;
        if (mark) { g.fillStyle = "rgba(255,81,71,.42)"; g.beginPath(); g.moveTo(L - 10, y - 25); g.lineTo(L + W * .97, y - 29); g.lineTo(L + W + 4, y + 46); g.lineTo(L - 6, y + 48); g.fill(); }
        g.fillStyle = "#26304a"; y = wrap(g, PROSE[i % 3], L, y, W, 38) + 22;
      };
      const chart = () => {
        const base = y + 390; g.strokeStyle = "#cdd2de"; g.lineWidth = 2;
        for (let k = 1; k < 5; k++) { g.beginPath(); g.moveTo(L + 40, base - k * 88); g.lineTo(L + W, base - k * 88); g.stroke(); }
        [[31, C.coral], [24, C.blue], [12, C.navy]].forEach(([v, c], i) => { g.fillStyle = c; g.fillRect(L + 90 + i * 240, base - v * 8.8, 150, v * 8.8); });
        g.fillStyle = C.navy; g.fillRect(L + 40, base, W - 40, 3); y = base + 90;
      };
      const table = () => {
        const rows = [["Model", "Asked", "Reads"], ["Flash-Lite", "First", "Text, charts"], ["Gemini Flash", "Second", "Text, charts"], ["Groq", "Last", "Text"]];
        rows.forEach((r, i) => { const top = y - 20 + i * 62; if (!i) { g.fillStyle = C.navy; g.fillRect(L, top, W, 62); } r.forEach((t, k) => { g.fillStyle = i ? C.navy : C.pearl; g.font = `${i && k ? 400 : 600} 26px ${FONT}`; g.fillText(t, L + 20 + k * 270, top + 40); }); g.fillStyle = "#cdd2de"; g.fillRect(L, top + 62, W, 2); });
        y += 300;
      };
      if (kind === 0) { prose(0); chart(); prose(1, true); }
      else if (kind === 1) { prose(1); prose(2, true); table(); prose(0); }
      else { prose(2); prose(0, true); prose(1); prose(2); }
      g.fillStyle = "#46547a"; g.font = `400 22px ${FONT}`; g.fillText(String(kind + 4), w / 2, h - 62);
    });
  }

  /* Paper */
  const paperMaterial = (map) => {
    const m = new T.MeshStandardMaterial({ map, bumpMap: grain, bumpScale: .35, roughness: .88, side: T.DoubleSide, envMapIntensity: .5, shadowSide: T.DoubleSide });
    m.onBeforeCompile = (s) => { s.fragmentShader = s.fragmentShader.replace("#include <map_fragment>", "if (gl_FrontFacing) {\n#include <map_fragment>\n}"); }; // the back of a page is blank
    return m;
  };
  const PW = 1.5, PH = 2.12;
  function makeSheet(map) {
    const mesh = new T.Mesh(new T.PlaneGeometry(PW, PH, 22, 30), paperMaterial(map));
    mesh.castShadow = mesh.receiveShadow = true;
    return mesh;
  }
  /** Curl lifts the lower right corner; flex bows the whole sheet as air would. */
  function shape(mesh, curl, flex) {
    const key = `${curl.toFixed(3)},${flex.toFixed(3)}`;
    if (mesh.shapeKey === key) return;
    mesh.shapeKey = key;
    const p = mesh.geometry.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), y = p.getY(i), d = Math.max(0, x * .6 - y * .8 - .72), e = Math.max(0, -x * .7 + y * .72 - .98);
      p.setZ(i, curl * (d * d * 1.5 + e * e * .9) + flex * (.34 * Math.cos(x * 2.1 + y * .8) + .16 * Math.sin(y * 2.6)));
    }
    p.needsUpdate = true; mesh.geometry.computeVertexNormals();
  }
  let footing = 1; // strength of the soft shadow right under an object
  let isLight = false;
  const tint = (m) => { m.material.opacity = m.strength * (isLight ? .5 : 1); m.material.color.set(isLight ? "#1b2a55" : "#01040c"); return m; };
  const shades = []; // shadows, which are paler in light mode
  const shadowCatcher = (size, strength) => { const m = new T.Mesh(new T.PlaneGeometry(size, size), new T.ShadowMaterial()); m.receiveShadow = true; m.strength = strength; shades.push(m); return tint(m); };
  const smudge = drawn(128, 128, (g) => { const r = g.createRadialGradient(64, 64, 6, 64, 64, 64); r.addColorStop(0, "rgba(1,4,12,.75)"); r.addColorStop(.55, "rgba(1,4,12,.32)"); r.addColorStop(1, "rgba(1,4,12,0)"); g.fillStyle = r; g.fillRect(0, 0, 128, 128); });
  const contact = (w, d) => { const m = new T.Mesh(new T.PlaneGeometry(w, d), new T.MeshBasicMaterial({ map: smudge, transparent: true, depthWrite: false, opacity: footing })); m.rotation.x = -Math.PI / 2; m.position.y = .004; return m; };

  /* Magnifying glass */
  const steel = new T.MeshStandardMaterial({ color: "#eceef2", metalness: 1, roughness: .16 });
  const lacquer = new T.MeshPhysicalMaterial({ color: C.coral, roughness: .35, clearcoat: 1, clearcoatRoughness: .08 });
  const clear = (more) => new T.MeshPhysicalMaterial({ color: "#ffffff", roughness: 0, transmission: 1, ior: 1.5, specularIntensity: 1, envMapIntensity: .8, ...more });
  const lathe = (points, material) => { const m = new T.Mesh(new T.LatheGeometry(points.map(([x, y]) => new T.Vector2(x, y)), 72), material); m.castShadow = true; m.receiveShadow = true; return m; };
  function makeLens() {
    const g = new T.Group(), R = .56;
    const rim = lathe([[R, -.07], [R + .05, -.075], [R + .075, -.05], [R + .075, .05], [R + .05, .075], [R, .07], [R - .015, .05], [R - .015, -.05], [R, -.07]], steel); rim.rotation.x = Math.PI / 2;
    const glass = new T.Mesh(new T.SphereGeometry(R, 72, 48), clear({ thickness: .85, envMapIntensity: .55 })); glass.scale.z = .17;
    const handle = new T.Group();
    const neck = lathe([[0, 0], [.055, 0], [.055, .16], [.085, .18], [.085, .27], [.06, .29], [0, .29]], steel);
    const grip = lathe([[0, .28], [.07, .28], [.085, .32], [.07, .5], [.092, .95], [.1, 1.2], [.085, 1.33], [.05, 1.38], [0, 1.39]], lacquer);
    handle.add(neck, grip); handle.position.set(.43, -.45, 0); handle.rotation.z = -Math.PI * .757;
    g.add(rim, glass, handle);
    return g;
  }

  /* Booklet: covers around a block of pages, with a front cover that can open */
  const stripes = (across) => drawn(128, 128, (g) => { for (let i = 0; i < 128; i++) { const v = 205 + Math.floor(chance(i + 3) * 45); g.fillStyle = `rgb(${v},${v - 3},${v - 12})`; across ? g.fillRect(i, 0, 1, 128) : g.fillRect(0, i, 128, 1); } });
  const sides = [stripes(true), stripes(false)].map((map) => new T.MeshStandardMaterial({ map, roughness: .9, envMapIntensity: .5 }));
  const blank = new T.MeshStandardMaterial({ color: "#f7f5ee", roughness: .9, envMapIntensity: .5 });
  const NIGHT = { indexed: [C.pearl, C.navy], pending: [C.blue, C.pearl], failed: [C.coral, C.navy] }, DAY = { ...NIGHT, indexed: ["#132c69", C.pearl] };
  let COVERS = NIGHT;
  function makeBooklet(name, status, label) {
    const [back, ink] = COVERS[status] || COVERS.indexed, W = 1.42, H = 2, D = .12 + Math.min(name.length, 60) / 420, g = new T.Group(), turn = new T.Group();
    const art = drawn(710, 1000, (c, w, h) => {
      c.fillStyle = back; c.fillRect(0, 0, w, h);
      const hinge = c.createLinearGradient(0, 0, 70, 0); hinge.addColorStop(0, "rgba(0,0,0,.16)"); hinge.addColorStop(.55, "rgba(0,0,0,.02)"); hinge.addColorStop(.68, "rgba(0,0,0,.2)"); hinge.addColorStop(1, "rgba(0,0,0,0)");
      c.fillStyle = hinge; c.fillRect(0, 0, 70, h);
      const size = name.length > 60 ? 42 : 66; c.fillStyle = ink; c.font = `600 ${size}px ${FONT}`; wrap(c, name, 100, 140, w - 160, size * 1.08);
      c.font = `500 34px ${FONT}`; c.fillText(label, 100, h - 80);
    });
    const cloth = { bumpMap: grain, bumpScale: .6, roughness: .62, envMapIntensity: .6 };
    const plain = new T.MeshStandardMaterial({ color: back, ...cloth }), face = new T.MeshStandardMaterial({ map: art, ...cloth });
    const box = (w, h, d, m) => { const b = new T.Mesh(new T.BoxGeometry(w, h, d), m); b.castShadow = b.receiveShadow = true; return b; };
    const pages = box(W - .05, H - .06, D, [sides[0], sides[0], sides[1], sides[1], blank, blank]); pages.position.set(-.01, 0, 0);
    const rear = box(W, H, .022, plain); rear.position.z = -D / 2 - .011;
    const spine = box(.022, H, D + .044, plain); spine.position.x = -W / 2 - .011;
    const front = box(W, H, .022, [plain, plain, plain, plain, face, blank]); front.position.x = W / 2;
    turn.position.set(-W / 2, 0, D / 2 + .011); turn.add(front);
    g.add(pages, rear, spine, turn); g.cover = turn; g.position.y = H / 2;
    const stand = new T.Group(), foot = contact(2.1, .9); stand.add(g, foot); stand.book = g; stand.foot = foot;
    return stand;
  }

  /* Beaker with a level of coral ink */
  const etched = new T.MeshBasicMaterial({ color: "#ffffff", transparent: true, opacity: .75 });
  const inkMaterial = new T.MeshPhysicalMaterial({ color: "#ff4137", emissive: "#ff2a1f", emissiveIntensity: .2, roughness: .12, clearcoat: 1, envMapIntensity: .7 });
  function makeBeaker() {
    const g = new T.Group(), R = .5, H = 1.35;
    const glass = lathe([[0, 0], [R - .05, 0], [R - .01, .015], [R, .06], [R, H - .06], [R + .035, H - .01], [R + .03, H], [R + .005, H], [R - .035, H - .06], [R - .038, .11], [R - .07, .08], [0, .08]], clear({ thickness: .12, ior: 1.45, color: "#eef4ff", envMapIntensity: 1.3 }));
    glass.castShadow = false; glass.receiveShadow = false;
    const ink = new T.Mesh(new T.CylinderGeometry(R - .045, R - .045, 1, 64, 1), inkMaterial); ink.castShadow = true;
    ink.home = ink.geometry.attributes.position.clone();
    g.add(glass, ink, contact(1.7, 1.5)); g.ink = ink;
    for (let k = 1; k <= 4; k++) { const tick = new T.Mesh(new T.TorusGeometry(R + .002, .0045, 6, 24, k % 2 ? .28 : .5), etched); tick.rotation.x = Math.PI / 2; tick.rotation.z = 1.05; tick.position.y = .09 + k * .27; g.add(tick); }
    return g;
  }
  function pour(beaker, level, slope) {
    const { ink } = beaker, p = ink.geometry.attributes.position, top = .09 + level * 1.08;
    ink.visible = level > .002;
    for (let i = 0; i < p.count; i++) p.setY(i, ink.home.getY(i) > 0 ? top + ink.home.getX(i) * slope : .085);
    p.needsUpdate = true;
  }
  const standing = (parent, size = 30) => { const floor = shadowCatcher(size, .5); floor.rotation.x = -Math.PI / 2; parent.add(floor); };

  /* Desk: a pile of loose pages with the glass above it */
  const desk = new T.Group(), top = new T.Group(); desk.add(top); world.add(desk);
  top.add(shadowCatcher(16, .55));
  const arts = [pageArt(0, "How DocLens finds an answer"), pageArt(1, "Where each answer comes from"), pageArt(2, "What stays on this PC")];
  const SHEETS = 9, order = Array.from({ length: SHEETS }, (_, i) => {
    const mesh = makeSheet(arts[(SHEETS - 1 - i) % 3]);
    Object.assign(mesh, { dx: (chance(i + 1) - .5) * .5, dy: (chance(i + 20) - .5) * .36, turn: (chance(i + 40) - .5) * .42, curl: 0, fly: -1, born: i });
    if (i === SHEETS - 1) Object.assign(mesh, { dx: 0, dy: 0, turn: .03 });
    top.add(mesh); return mesh;
  });
  const lens = makeLens(); top.add(lens);
  const aim = { x: .1, y: -.55, z: .5 };

  /* Library, beakers and menu objects */
  const shelf = new T.Group(), books = []; standing(shelf); world.add(shelf);
  const lab = new T.Group(), beakers = []; world.add(lab);
  const table = new T.Group(), wheel = new T.Group(); table.add(wheel); standing(table); world.add(table);
  {
    const glass = new T.Group(), g = makeLens(); g.position.y = 2.04; g.rotation.set(-.12, .35, -.82); glass.scale.setScalar(.88); glass.add(g, contact(1, .7));
    const page = new T.Group(), s = makeSheet(arts[0]); s.receiveShadow = false; shape(s, .6, .32); s.position.y = 1.07; s.rotation.x = -.1; page.add(s, contact(1.7, .8));
    const book = makeBooklet("Your library", "pending", ""); book.book.cover.rotation.y = -.3; book.rotation.y = -.35;
    const beaker = makeBeaker(); beaker.scale.setScalar(1.35); pour(beaker, .6, 0);
    [glass, page, book, beaker].forEach((o, i) => { const a = i * Math.PI / 2, arm = new T.Group(); arm.rotation.y = a; o.position.z = 1.55; arm.add(o); wheel.add(arm); });
  }

  let asking = false, flight = 0, born = 0, menu = false, menuFace = 0, menuTurn = 0, menuIn = 0, away = 0, detail = Math.min(devicePixelRatio, 1.75), idleFrame = false;
  function resize() {
    renderer.setPixelRatio(detail); renderer.setSize(innerWidth, innerHeight, false);
    camera.aspect = innerWidth / innerHeight; wall.material.uniforms.shape.value.set(innerWidth, innerHeight).divideScalar(Math.max(innerWidth, innerHeight)); camera.updateProjectionMatrix();
  }
  resize();
  /** Put a group over a box in the page. `size` is how many world units should fit in it. */
  function place(group, box, wide, high) {
    const u = HIGH / innerHeight;
    group.visible = box.width > 0 && box.bottom > -innerHeight * .25 && box.top < innerHeight * 1.25;
    group.position.set(((box.left + box.right) / 2 - innerWidth / 2) * u, (innerHeight / 2 - (box.top + box.bottom) / 2) * u, 0);
    group.scale.setScalar(Math.min(box.width * u / wide, box.height * u / high));
    return group.visible;
  }

  function moveDesk(now, dt, motion, pointer, box) {
    born = motion ? born + dt : 9;
    away = motion ? clamp(-box.top / innerHeight) : 0;
    top.rotation.set(-.72 + away * .3 + pointer.py * .05, pointer.px * .09, .3 - away * .5);
    top.position.set(0, away * .4, away * .8);
    flight -= dt;
    if (asking && motion && flight <= 0 && order.filter((s) => s.fly >= 0).length < 4) { const next = [...order].reverse().find((s) => s.fly < 0); if (next) { next.fly = 0; flight = .34; } }
    for (const s of [...order]) if (s.fly >= 0) { s.fly += dt / 1.15; if (s.fly >= 1) { s.fly = -1; order.splice(order.indexOf(s), 1); order.unshift(s); s.low = -.05; } }
    order.forEach((s, k) => {
      const drop = motion ? ease(clamp((born - s.born * .11) / 1.1)) : 1, f = s.fly >= 0 ? s.fly * s.fly * (2.2 - 1.2 * s.fly) : 0;
      s.low = mix(s.low ?? k * .02, k * .02, .12);
      s.position.set(s.dx + f * 3.4 + (1 - drop) * 1.4, s.dy + Math.sin(f * 2.4) * 1.5 + f * 1.2, .012 + s.low + (1 - drop) * 3.6 + Math.sin(Math.min(f * 1.7, 1.57)) * 1.9 + away * k * .2);
      s.rotation.set(-f * 1.5 + (1 - drop) * .6, f * 1.3 - (1 - drop) * .9, s.turn - f * .9 + (1 - drop) * 1.1);
      s.visible = drop > .001;
      s.curl = mix(s.curl, .04 + .62 * (k / (SHEETS - 1)) ** 3, .1);
      shape(s, s.curl * (1 + away * .6), clamp(Math.sin(Math.min(f * 2.6, 1.57)) * .75 + (1 - drop) * .8));
    });
    // The glass reads along the marked lines, follows the pointer, or sweeps the page during a search.
    const t = now / 1000, near = now - pointer.seen < 2600 && pointer.x > box.left;
    let x = Math.sin(t * .5) * .3 - .05, y = -.62 + Math.sin(t * .9) * .1;
    if (near) { x = clamp((pointer.x - (box.left + box.right) / 2) / box.width * 3.4, -.7, .45); y = clamp(-(pointer.y - (box.top + box.bottom) / 2) / box.height * 3.6, -1.1, .9); }
    if (asking) { x = Math.sin(t * 2.1) * .42; y = Math.sin(t * 1.25) * .7; }
    const k = !motion ? 1 : swing > .2 ? 0 : 1 - Math.exp(-dt * 4.5), // the glass holds still while the light changes
      was = aim.x;
    aim.x = mix(aim.x, motion ? x : .05, k); aim.y = mix(aim.y, motion ? y : -.62, k); aim.z = mix(aim.z, asking ? .95 : .5, k);
    const come = motion ? ease(clamp((born - 1.3) / 1.2)) : 1;
    lens.position.set(aim.x + (1 - come) * 3.5, aim.y - (1 - come) * 1.5, aim.z + (1 - come) * 1.6 + away * 2.2);
    lens.rotation.set(.1 + (y - aim.y) * .15, clamp((aim.x - was) * 6, -.35, .35) - .06, Math.sin(t * .6) * .04 - .1);
  }
  function moveShelf(spot, enter, motion) {
    shelf.rotation.x = .17;
    books.forEach((b, i) => {
      const o = i - spot + enter * 2, n = Math.min(Math.abs(o), 1), more = Math.max(Math.abs(o) - 1, 0), side = Math.sign(o), front = 1 - n;
      b.visible = Math.abs(o) < 4.2;
      b.position.set(side * (n * 1.65 + more * 1.02), 0, .9 - n * 1.5 - more * .55);
      b.rotation.y = -.32 * front - side * n * .3;
      b.book.position.y = 1 + front * .1; b.foot.material.opacity = footing * (1 - front * .45);
      b.book.cover.rotation.y = -front * front * .42 * (motion ? 1 : .5);
    });
  }
  function moveLab(now, dt, motion, boxes) {
    let any = false;
    beakers.forEach((b, i) => {
      if (!boxes[i]) { b.visible = false; return; }
      const on = place(b, boxes[i], 1.7, 1.75); any ||= on; if (!on) return;
      b.position.y -= .72 * b.scale.y; b.rotation.x = .2;
      const pull = (b.share - b.level) * 14 - b.speed * 3.4; // a small spring, so the ink settles
      if (motion) { b.speed += pull * dt; b.level = clamp(b.level + b.speed * dt); } else b.level = b.share;
      pour(b, b.level, motion ? Math.sin(now / 420 + i * 2) * (.012 + Math.abs(b.speed) * .28) : 0);
    });
    lab.visible = any;
  }

  const LAMP = lamp.position.clone(), UP = new T.Vector3(0, 0, 1);
  let swing = 0, printed = null;
  return {
    /** Dark or light mode. The lamp swings across, so every shadow sweeps round with it. */
    setLight(light, motion) {
      wall.material.uniforms.day.value = light ? 1 : 0;
      fill.intensity = light ? 1.15 : .75;
      isLight = light; shades.forEach(tint);
      etched.color.set(light ? C.navy : "#ffffff"); steel.color.set(light ? "#c9ced8" : "#eceef2");
      COVERS = light ? DAY : NIGHT; footing = light ? .45 : 1;
      world.traverse((n) => { if (n.material?.map === smudge) n.material.opacity = footing; });
      swing = motion ? 1 : 0; idleFrame = false;
      if (printed) this.setDocuments(printed);
    },
    setDocuments(documents) {
      printed = documents;
      for (const b of books) { shelf.remove(b); b.traverse((n) => { n.geometry?.dispose(); for (const m of [n.material].flat()) if (m?.map && m.map !== smudge && !sides.includes(m)) { m.map.dispose(); m.dispose(); } }); }
      books.length = 0;
      documents.forEach((d) => { const b = makeBooklet(d.filename, d.status, d.label); books.push(b); shelf.add(b); });
    },
    setUsage(shares) {
      while (beakers.length < shares.length) { const b = makeBeaker(); standing(b, 3.4); Object.assign(b, { level: 0, speed: 0 }); beakers.push(b); lab.add(b); }
      beakers.forEach((b, i) => { b.share = shares[i] ?? 0; });
    },
    /** Draw everything once, unseen, so nothing has to load in the middle of an animation. */
    async warm() {
      const was = []; world.traverse((n) => { was.push([n, n.visible, n.frustumCulled]); n.visible = true; n.frustumCulled = false; });
      if (renderer.compileAsync) await renderer.compileAsync(world, camera);
      renderer.render(world, camera);
      for (const [n, visible, culled] of was) { n.visible = visible; n.frustumCulled = culled; }
      renderer.clear();
    },
    setAsking(value) { asking = value; },
    setMenu(open) { menu = open; menuIn = 0; },
    turnMenu(i) { menuFace = i; },
    resize,
    /** Draw less detail on a slow graphics chip. Returns false when there is nothing left to lower. */
    simpler() { if (detail <= .8) return false; detail = Math.max(.75, detail * .72); resize(); return true; },
    draw(now, dt, { motion, pointer, slots, spot, enter }) {
      swing = motion ? Math.max(0, swing - dt / 1.9) : 0;
      lamp.position.copy(LAMP).applyAxisAngle(UP, -2.1 * swing * swing * (3 - 2 * swing));
      if (menu) {
        desk.visible = shelf.visible = lab.visible = false;
        place(table, slots.menu, 3.6, 3.4);
        menuIn = motion ? Math.min(menuIn + dt / 1.1, 1) : 1;
        const come = ease(clamp(menuIn * 1.5 - .4));
        let gap = (-menuFace * Math.PI / 2 - menuTurn) % (Math.PI * 2); if (gap > Math.PI) gap -= Math.PI * 2; if (gap < -Math.PI) gap += Math.PI * 2;
        menuTurn += gap * (motion ? 1 - Math.exp(-dt * 6) : 1);
        table.rotation.x = .2; table.position.y -= table.scale.y * (1.05 + (1 - come) * 1.5); table.scale.multiplyScalar(Math.max(come, .001));
        wheel.rotation.y = menuTurn + (1 - come) * 2.4 + (motion ? Math.sin(now / 1600) * .06 : 0);
      } else {
        table.visible = false;
        if (place(desk, slots.desk, 3.1, 3.5) && slots.desk.bottom <= 0) desk.visible = false; // it would still cast its shadow on the shelf
        if (desk.visible) moveDesk(now, dt, motion, pointer, slots.desk);
        if (books.length && place(shelf, slots.shelf, innerWidth < 860 ? 2.7 : 4.6, 3.15)) { shelf.position.y -= .98 * shelf.scale.y; moveShelf(spot, enter, motion); } else shelf.visible = false;
        moveLab(now, dt, motion, slots.lab);
      }
      const busy = desk.visible || shelf.visible || lab.visible || table.visible;
      if (busy || !idleFrame) renderer.render(world, camera);
      idleFrame = !busy;
    },
  };
}
