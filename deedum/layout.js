// Run in the page by deedum layout (decision 0019). Returns a list of findings:
// {kind, level, selector, detail, box: {x, y, width, height} in page coordinates}.
// Marks each finding's element with data-deedum-finding="<index>" for the crop.
async () => {
  const TOLERANCE = 1;
  const MIN_OVERLAP = 4;
  const MAX_CULPRITS = 3;
  const UPSCALE = 1.25; // shown this many times bigger than the file: blurry
  const MIN_SHOWN = 0.5; // a cover crop showing less than this share of the image
  const MIN_SIDE = 48; // smaller boxes are icons, not photos
  const width = window.innerWidth;
  const findings = [];

  const ignored = (el) => el.closest("[data-deedum-ignore]") !== null;
  // checkVisibility knows display, visibility, opacity and content-visibility
  // (the closed part of a <details>, for one).
  const shown = (el) =>
    el.getClientRects().length > 0 &&
    el.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true });

  const selector = (el) => {
    const parts = [];
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      if (e.id) {
        parts.unshift(/^[A-Za-z][\w-]*$/.test(e.id) ? `#${e.id}` : `[id="${CSS.escape(e.id)}"]`);
        break;
      }
      let part = e.localName;
      part += [...e.classList]
        .slice(0, 2)
        .map((c) => `.${CSS.escape(c)}`)
        .join("");
      const parent = e.parentElement;
      if (parent && parent !== document.documentElement) {
        const same = [...parent.children].filter((c) => c.localName === e.localName);
        if (same.length > 1) part += `:nth-of-type(${same.indexOf(e) + 1})`;
      }
      parts.unshift(part);
    }
    return parts.join(" > ");
  };

  const pageBox = (rect, extraWidth = 0, extraHeight = 0) => ({
    x: rect.left + window.scrollX,
    y: rect.top + window.scrollY,
    width: rect.width + extraWidth,
    height: rect.height + extraHeight,
  });

  const add = (el, finding) => {
    if (el) el.setAttribute("data-deedum-finding", String(findings.length));
    findings.push(finding);
  };

  const elements = [...document.body.querySelectorAll("*")].filter(
    (el) => el instanceof HTMLElement && !ignored(el) && shown(el),
  );

  // 1. Content spilling out of its box: overflow is visible and the content is
  // bigger than the box. Keep the innermost such element only.
  const spills = [];
  for (const el of elements) {
    const style = getComputedStyle(el);
    if (style.display === "inline" || el.localName === "html") continue;
    if (el.clientWidth === 0 && el.clientHeight === 0) continue;
    const right = style.overflowX === "visible" ? el.scrollWidth - el.clientWidth : 0;
    let down = style.overflowY === "visible" ? el.scrollHeight - el.clientHeight : 0;
    // Glyphs taller than a tight line-height poke out by part of a line: not a bug.
    if (down < Number.parseFloat(style.fontSize) / 2) down = 0;
    if (right > TOLERANCE || down > TOLERANCE) spills.push({ el, right, down });
  }
  for (const { el, right, down } of spills) {
    if (spills.some((other) => other.el !== el && el.contains(other.el))) continue;
    const sides = [];
    if (right > TOLERANCE) sides.push(`${right} px past the right edge`);
    if (down > TOLERANCE) sides.push(`${down} px past the bottom`);
    add(el, {
      kind: "overflow",
      level: "error",
      selector: selector(el),
      detail: `content spills ${sides.join(" and ")} of a ${el.clientWidth}x${el.clientHeight} px box`,
      box: pageBox(el.getBoundingClientRect(), Math.max(right, 0), Math.max(down, 0)),
    });
  }

  // 2. The page scrolls sideways. Culprits: the outermost elements reaching past
  // the right edge of the viewport.
  const pageWidth = document.documentElement.scrollWidth;
  if (pageWidth > width + TOLERANCE) {
    const culprits = elements.filter((el) => {
      if (el.getBoundingClientRect().right <= width + TOLERANCE) return false;
      const parent = el.parentElement;
      return (
        !parent ||
        parent === document.body ||
        parent.getBoundingClientRect().right <= width + TOLERANCE
      );
    });
    const first = culprits[0] || document.body;
    const names = culprits.slice(0, MAX_CULPRITS).map(selector);
    const more = culprits.length > MAX_CULPRITS ? ` and ${culprits.length - MAX_CULPRITS} more` : "";
    add(culprits[0], {
      kind: "page-scroll",
      level: "error",
      selector: selector(first),
      detail:
        `page is ${pageWidth} px wide in a ${width} px viewport` +
        (names.length ? `; wider: ${names.join(", ")}${more}` : ""),
      box: pageBox(first.getBoundingClientRect()),
    });
  }

  // 3. Text drawn over other text: line boxes of different text nodes intersecting.
  // The part of the viewport an element's content can show: intersect the boxes
  // of every ancestor that clips its overflow.
  const windows = new Map();
  const windowOf = (el) => {
    if (!el || el === document.documentElement) return { left: -Infinity, top: -Infinity, right: Infinity, bottom: Infinity };
    if (windows.has(el)) return windows.get(el);
    const outer = windowOf(el.parentElement);
    const style = getComputedStyle(el);
    let own = outer;
    if (style.overflowX !== "visible" || style.overflowY !== "visible") {
      const r = el.getBoundingClientRect();
      own = {
        left: style.overflowX === "visible" ? outer.left : Math.max(outer.left, r.left),
        right: style.overflowX === "visible" ? outer.right : Math.min(outer.right, r.right),
        top: style.overflowY === "visible" ? outer.top : Math.max(outer.top, r.top),
        bottom: style.overflowY === "visible" ? outer.bottom : Math.min(outer.bottom, r.bottom),
      };
    }
    windows.set(el, own);
    return own;
  };

  const lines = [];
  for (const el of elements) {
    const view = windowOf(el);
    for (const node of el.childNodes) {
      if (node.nodeType !== Node.TEXT_NODE || !node.textContent.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      for (const r of range.getClientRects()) {
        const left = Math.max(r.left, view.left);
        const right = Math.min(r.right, view.right);
        const top = Math.max(r.top, view.top);
        const bottom = Math.min(r.bottom, view.bottom);
        if (right <= left || bottom <= top) continue;
        const rect = { left, right, top, bottom, width: right - left, height: bottom - top };
        lines.push({ el, node, rect });
      }
    }
  }
  lines.sort((a, b) => a.rect.top - b.rect.top);
  const reported = new Set();
  for (let i = 0; i < lines.length; i++) {
    const a = lines[i];
    for (let j = i + 1; j < lines.length && lines[j].rect.top < a.rect.bottom; j++) {
      const b = lines[j];
      if (a.node === b.node) continue;
      const across = Math.min(a.rect.right, b.rect.right) - Math.max(a.rect.left, b.rect.left);
      const down = Math.min(a.rect.bottom, b.rect.bottom) - Math.max(a.rect.top, b.rect.top);
      const shorter = Math.min(a.rect.height, b.rect.height);
      if (across < MIN_OVERLAP || down < Math.max(MIN_OVERLAP, shorter * 0.3)) continue;
      const key = `${selector(a.el)}|${selector(b.el)}`;
      if (reported.has(key)) continue;
      reported.add(key);
      const top = Math.min(a.rect.top, b.rect.top);
      const left = Math.min(a.rect.left, b.rect.left);
      add(a.el, {
        kind: "overlap",
        level: "warning",
        selector: selector(a.el),
        detail: `text overlaps text of ${selector(b.el)}`,
        box: pageBox({
          left,
          top,
          width: Math.max(a.rect.right, b.rect.right) - left,
          height: Math.max(a.rect.bottom, b.rect.bottom) - top,
        }),
      });
    }
  }

  // 4. Images that finished loading without a picture.
  for (const img of document.images) {
    if (ignored(img) || !img.complete || img.naturalWidth > 0 || !img.currentSrc) continue;
    add(img, {
      kind: "broken-image",
      level: "error",
      selector: selector(img),
      detail: `image did not load: ${img.getAttribute("src") || img.currentSrc}`,
      box: pageBox(img.getBoundingClientRect()),
    });
  }

  // 5. Photos shown bigger than their file, or cover-cropped to a small part of it.
  // Measured in CSS px; a 2x screen needs twice the file to look sharp.
  const size = (url) =>
    new Promise((resolve) => {
      const probe = new Image();
      probe.onload = () => resolve([probe.naturalWidth, probe.naturalHeight]);
      probe.onerror = () => resolve(null);
      probe.src = url;
    });
  const vector = (url) => /\.svg(\?|#|$)/i.test(url) || url.startsWith("data:image/svg");
  const pictures = [];
  for (const img of document.images) {
    const url = img.currentSrc || img.src;
    if (ignored(img) || !shown(img) || !img.naturalWidth || !url || vector(url)) continue;
    const fit = getComputedStyle(img).objectFit;
    const mode = fit === "cover" ? "cover" : fit === "none" ? "none" : ["contain", "scale-down"].includes(fit) ? "contain" : "fill";
    pictures.push({ el: img, name: img.getAttribute("src") || url, natural: [img.naturalWidth, img.naturalHeight], mode });
  }
  for (const el of elements) {
    const style = getComputedStyle(el);
    const found = /url\(["']?([^"')]+)["']?\)/.exec(style.backgroundImage);
    if (!found || vector(found[1])) continue;
    const mode = style.backgroundSize === "cover" ? "cover" : style.backgroundSize === "contain" ? "contain" : "";
    if (!mode) continue; // tiled or sized patterns are decoration
    const natural = await size(found[1]);
    if (natural && natural[0]) pictures.push({ el, name: found[1].replace(location.origin, ""), natural, mode });
  }
  for (const { el, name, natural, mode } of pictures) {
    const r = el.getBoundingClientRect();
    if (r.width < MIN_SIDE || r.height < MIN_SIDE) continue;
    const [w, h] = natural;
    const across = r.width / w;
    const down = r.height / h;
    const scale = mode === "cover" ? Math.max(across, down) : mode === "contain" ? Math.min(across, down) : mode === "none" ? 1 : Math.max(across, down);
    const file = `${w}x${h} px`;
    const box = `${Math.round(r.width)}x${Math.round(r.height)} px`;
    if (scale > UPSCALE) {
      add(el, {
        kind: "upscaled-image",
        level: "warning",
        selector: selector(el),
        detail: `${name}: a ${file} image shown ${scale.toFixed(1)}x enlarged in a ${box} box, blurry; use a bigger file`,
        box: pageBox(r),
      });
    }
    const shownShare = mode === "cover" ? (r.width * r.height) / (w * scale * h * scale) : 1;
    if (shownShare < MIN_SHOWN) {
      add(el, {
        kind: "cropped-image",
        level: "warning",
        selector: selector(el),
        detail: `${name}: the ${box} box shows ${Math.round(shownShare * 100)}% of the ${file} image; check the subject is in frame`,
        box: pageBox(r),
      });
    }
  }

  return findings;
};
