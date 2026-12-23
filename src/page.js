// Runs in LiteMarkdown's private script world. Scripts inside documents never run.
(() => {
  const root = document.documentElement;
  const send = (message) => webkit.messageHandlers.litemarkdown.postMessage(JSON.stringify(message));

  if (globalThis.katex) {
    for (const [family, look, data] of pageFonts) {
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      document.fonts.add(new FontFace(family, bytes, look));
    }
    for (const el of document.querySelectorAll(".math")) {
      const tex = el.textContent;
      el.setAttribute("role", "math");
      el.setAttribute("aria-label", tex);
      // "html" skips KaTeX's hidden MathML copy, whose layout is what makes pages with math open slowly.
      katex.render(tex, el, {
        displayMode: "display" in el.dataset, output: "html", throwOnError: false, errorColor: "inherit",
      });
    }
  }

  const diagrams = [...document.querySelectorAll('.code[data-lang="mermaid"]')].map((block) => {
    block.classList.add("pending");
    return { block, source: block.textContent };
  });

  for (const block of document.querySelectorAll(".code")) {
    const button = document.createElement("button");
    button.className = "copy";
    button.textContent = "Copy";
    button.addEventListener("click", () => {
      send({ copy: block.querySelector("code").textContent.replace(/\n$/, "") });
      button.textContent = "Copied";
      button.classList.add("done");
      setTimeout(() => { button.textContent = "Copy"; button.classList.remove("done"); }, 1400);
    });
    block.append(button);
  }

  const headings = [...document.querySelectorAll("main :is(h1,h2,h3,h4,h5,h6)[id]")];
  let chosen = ""; // the heading just jumped to stays selected until the reader scrolls
  let settled = false; // true once images and fonts are in, so the start position holds
  for (const type of ["wheel", "keydown", "pointerdown"]) {
    addEventListener(type, () => { chosen = ""; settled = true; }, { passive: true, capture: true });
  }
  const report = () => {
    if (!settled) return;
    let current = "";
    if (chosen) {
      current = chosen;
    } else if (innerHeight + scrollY >= root.scrollHeight - 2 && scrollY > 0) {
      const visible = headings.filter((h) => h.getBoundingClientRect().top < innerHeight);
      current = visible.at(-1)?.id ?? "";
    } else {
      for (const h of headings) {
        if (h.getBoundingClientRect().top > 90) break;
        current = h.id;
      }
    }
    send({ y: Math.round(scrollY), heading: current });
  };
  let queued = false;
  addEventListener("scroll", () => {
    if (queued) return;
    queued = true;
    setTimeout(() => { queued = false; report(); }, 80);
  }, { passive: true });

  globalThis.pageGo = (id) => {
    const target = document.getElementById(id) ?? document.getElementsByName(id)[0];
    if (!target) return;
    target.scrollIntoView();
    chosen = headings.includes(target) ? id : "";
    report();
  };

  const place = () => {
    if (settled) return;
    if (root.dataset.anchor) pageGo(root.dataset.anchor);
    else if (root.dataset.y) scrollTo(0, Number(root.dataset.y));
  };
  const settle = () => {
    if (settled) return;
    place();
    settled = true;
    report();
  };
  let drawn = () => {};
  const waitFor = [
    new Promise((done) => (document.readyState === "complete" ? done() : addEventListener("load", done))),
    diagrams.length && new Promise((done) => { drawn = done; }),
  ];
  place();
  document.fonts.ready.then(place);
  Promise.all(waitFor).then(settle);
  setTimeout(settle, diagrams.length ? 5000 : 1500); // don't wait forever on a slow remote image

  // ---- diagrams ----
  // Mermaid is big, so LiteMarkdown sends it over only when asked, once the text is on screen.
  if (diagrams.length) requestAnimationFrame(() => setTimeout(() => send({ diagrams: true })));

  const mermaidLook = (theme) => {
    const probe = document.createElement("div");
    probe.dataset.theme = theme;
    root.append(probe);
    const style = getComputedStyle(probe);
    const c = Object.fromEntries(
      ["page", "text", "strong", "muted", "line", "wash", "accent", "mark", "note", "important", "warning", "caution"]
        .map((name) => [name, style.getPropertyValue(`--${name}`).trim()]),
    );
    probe.remove();
    return {
      startOnLoad: false, securityLevel: "strict", suppressErrorRendering: true, theme: "base",
      fontFamily: "Inter, system-ui, sans-serif",
      // Tighter than Mermaid's defaults: a narrower drawing is shrunk less, so its text stays readable.
      er: { nodeSpacing: 40, rankSpacing: 90 },
      flowchart: { nodeSpacing: 34, rankSpacing: 34, padding: 11 },
      sequence: { wrap: true },
      gantt: { useWidth: 750, fontSize: 13, sectionFontSize: 13, barHeight: 26, barGap: 6, leftPadding: 90 },
      themeVariables: {
        darkMode: theme === "dark", fontFamily: "Inter, system-ui, sans-serif", fontSize: "15px",
        background: c.page, mainBkg: c.wash, nodeBorder: c.muted, lineColor: c.muted,
        primaryColor: c.wash, primaryTextColor: c.text, primaryBorderColor: c.muted,
        secondaryColor: c.mark, secondaryTextColor: c.text, secondaryBorderColor: c.accent,
        tertiaryColor: c.page, tertiaryTextColor: c.text, tertiaryBorderColor: c.line,
        textColor: c.text, titleColor: c.strong, edgeLabelBackground: c.page,
        clusterBkg: c.page, clusterBorder: c.line,
        actorBkg: c.wash, actorBorder: c.muted, actorTextColor: c.text, actorLineColor: c.line,
        signalColor: c.muted, signalTextColor: c.text, labelBoxBkgColor: c.wash, labelBoxBorderColor: c.muted,
        labelTextColor: c.text, loopTextColor: c.text, activationBkgColor: c.mark, activationBorderColor: c.accent,
        noteBkgColor: c.mark, noteTextColor: c.text, noteBorderColor: c.accent,
        sectionBkgColor: c.wash, altSectionBkgColor: c.page, sectionBkgColor2: c.wash, gridColor: c.line,
        taskBkgColor: c.mark, taskBorderColor: c.accent, taskTextColor: c.text, taskTextOutsideColor: c.text,
        taskTextLightColor: c.text, taskTextDarkColor: c.text, activeTaskBkgColor: c.mark, activeTaskBorderColor: c.accent,
        doneTaskBkgColor: c.wash, doneTaskBorderColor: c.muted, critBkgColor: c.page, critBorderColor: c.caution,
        todayLineColor: c.warning, rowOdd: c.page, rowEven: c.wash,
        pie1: c.accent, pie2: c.note, pie3: c.warning, pie4: c.important, pie5: c.caution, pie6: c.muted,
        pieSectionTextColor: c.page, pieStrokeColor: c.page, pieOuterStrokeWidth: "0", pieOpacity: "1",
      },
    };
  };

  // A diagram shrunk to fit opens at full size on click, and scrolls sideways.
  const enlargeOnClick = (figure, width) => {
    const fit = () => figure.classList.toggle("shrunk", !figure.classList.contains("full") && figure.clientWidth < width * 0.95);
    new ResizeObserver(fit).observe(figure);
    figure.addEventListener("click", (event) => {
      if (event.target.closest("a") || String(getSelection())) return;
      if (figure.classList.contains("full")) {
        figure.classList.remove("full");
      } else if (figure.classList.contains("shrunk")) {
        const box = figure.getBoundingClientRect();
        const along = (event.clientX - box.left) / box.width;
        figure.classList.add("full");
        figure.scrollLeft = along * width - figure.clientWidth / 2; // keep the clicked part in view
      }
      fit();
    });
  };

  const show = (diagram, theme, markup) => {
    const pane = document.createElement("div");
    pane.dataset.theme = theme;
    pane.innerHTML = markup;
    const svg = pane.querySelector("svg");
    const [, , width] = svg.getAttribute("viewBox").split(/[\s,]+/).map(Number);
    for (const name of ["style", "width", "height"]) svg.removeAttribute(name);
    if (!diagram.figure) {
      diagram.figure = document.createElement("figure");
      diagram.figure.className = "diagram";
      diagram.figure.style.setProperty("--w", `${Math.ceil(width)}px`);
      const before = diagram.block.getBoundingClientRect();
      diagram.block.replaceWith(diagram.figure);
      diagram.figure.append(pane);
      enlargeOnClick(diagram.figure, width);
      // Drawing above the reader's place must not move the text they are on.
      if (settled && before.bottom < 0) scrollBy(0, diagram.figure.getBoundingClientRect().height - before.height);
    } else {
      diagram.figure.append(pane);
    }
  };

  globalThis.pageDraw = async () => {
    const now = root.dataset.theme;
    // The other theme is drawn too, so switching is instant and printing is always light.
    for (const theme of [now, now === "dark" ? "light" : "dark"]) {
      mermaid.initialize(mermaidLook(theme));
      for (const [i, diagram] of diagrams.entries()) {
        if (diagram.failed) continue;
        try {
          show(diagram, theme, (await mermaid.render(`diagram-${i}-${theme}`, diagram.source)).svg);
        } catch {
          diagram.failed = true;
          diagram.block.classList.remove("pending");
          const note = document.createElement("p");
          note.className = "diagram-note";
          note.textContent = "This diagram couldn’t be drawn, so here is its code.";
          diagram.block.before(note);
        }
      }
      drawn();
      await new Promise((next) => setTimeout(next, 150));
    }
  };
})();
