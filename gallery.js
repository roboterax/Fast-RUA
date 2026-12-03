"use strict";

const contents = document.querySelector(".contents details");
if (contents) {
  const compact = window.matchMedia("(max-width: 850px)");
  const fitContents = () => { contents.open = !compact.matches; };
  compact.addEventListener("change", fitContents);
  fitContents();
  contents.addEventListener("click", event => {
    if (compact.matches && event.target.closest("a")) contents.open = false;
  });
}

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const demoSidebar = window.matchMedia("(min-width: 761px)");
const autoplayedDemos = new WeakSet();
let playingDemo;
const demoVisibility = new IntersectionObserver(entries => {
  for (const { target: video, intersectionRatio } of entries) {
    if (intersectionRatio < 0.35) {
      if (playingDemo === video) video.pause();
      continue;
    }
    if (reducedMotion.matches || autoplayedDemos.has(video) || video.closest(".demo-clip").hidden) continue;
    autoplayedDemos.add(video);
    video.play().catch(() => {});
  }
}, { threshold: 0.35 });

for (const viewer of document.querySelectorAll("[data-demo-viewer]")) {
  const panels = Array.from(viewer.querySelectorAll(".demo-clip"));
  const tabs = document.createElement("div");
  tabs.className = "demo-tabs";
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-labelledby", viewer.dataset.demoViewer);

  const tabGroupByPanel = new Map();
  const firstPanelByGroup = new Map();
  for (const group of viewer.querySelectorAll("[data-demo-group]")) {
    const heading = group.querySelector(".demo-group-title");
    const groupPanels = group.querySelectorAll(".demo-clip");
    const tabGroup = document.createElement("div");
    tabGroup.className = "demo-tab-group";
    tabGroup.setAttribute("role", "group");
    tabGroup.setAttribute("aria-labelledby", heading.id);
    tabGroup.append(heading);
    tabs.append(tabGroup);
    firstPanelByGroup.set(heading.id, groupPanels[0].id);
    for (const panel of groupPanels) {
      tabGroupByPanel.set(panel, tabGroup);
      viewer.append(panel);
    }
    group.remove();
  }

  const updateOrientation = () => {
    tabs.setAttribute("aria-orientation", demoSidebar.matches ? "vertical" : "horizontal");
  };
  demoSidebar.addEventListener("change", updateOrientation);
  updateOrientation();

  function select(current) {
    buttons.forEach((button, index) => {
      const selected = index === current;
      const panel = panels[index];
      button.setAttribute("aria-selected", selected);
      button.tabIndex = selected ? 0 : -1;
      if (!selected) {
        const video = panel.querySelector("video");
        video.pause();
        autoplayedDemos.delete(video);
      }
      panel.hidden = !selected;
    });
  }

  const buttons = panels.map((panel, index) => {
    const button = document.createElement("button");
    button.setAttribute("role", "tab");
    button.className = "demo-tab";
    button.type = "button";
    button.id = panel.id + "-tab";
    const video = panel.querySelector("video");
    const preview = document.createElement("img");
    preview.src = video.dataset.thumbnail || video.poster;
    preview.alt = "";
    preview.decoding = "async";
    preview.width = 294;
    preview.height = 180;

    const label = document.createElement("span");
    label.className = "demo-tab-label";
    const title = document.createElement("span");
    title.textContent = panel.querySelector(".demo-title").textContent;
    label.append(title, panel.querySelector("time").cloneNode(true));
    button.append(preview, label);
    button.setAttribute("aria-controls", panel.id);
    button.addEventListener("click", () => {
      select(index);
      if (!demoSidebar.matches) panel.scrollIntoView({ block: "nearest" });
    });
    button.addEventListener("keydown", event => {
      const direction = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1,
        Home: -index, End: panels.length - 1 - index}[event.key];
      if (direction === undefined) return;
      event.preventDefault();
      const next = (index + direction + panels.length) % panels.length;
      select(next);
      buttons[next].focus();
    });
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", button.id);
    tabGroupByPanel.get(panel).append(button);
    return button;
  });

  viewer.prepend(tabs);
  const portraits = panels.filter(panel => {
    const video = panel.querySelector("video");
    return video.height > video.width;
  });
  if (portraits.length === 2) {
    portraits.forEach((panel, side) => {
      const other = portraits[1 - side];
      const otherTab = document.getElementById(other.getAttribute("aria-labelledby"));
      const preview = document.createElement("button");
      preview.type = "button";
      preview.className = "portrait-preview";
      preview.setAttribute("aria-label", "Watch " + other.querySelector(".demo-title").textContent);
      const still = document.createElement("span");
      still.className = "portrait-still";
      const otherVideo = other.querySelector("video");
      const fullPoster = new Image(otherVideo.width, otherVideo.height);
      fullPoster.src = otherVideo.poster;
      fullPoster.alt = "";
      fullPoster.decoding = "async";
      still.append(fullPoster);
      preview.append(still, otherTab.querySelector(".demo-tab-label").cloneNode(true));
      preview.addEventListener("click", () => {
        otherTab.click();
        otherVideo.focus({ preventScroll: true });
        otherVideo.play().catch(() => {});
      });
      panel.classList.add("portrait-pair");
      if (side === 1) panel.classList.add("portrait-on-right");
      panel.querySelector("figcaption").before(preview);
    });
  }
  const fromAnchor = (anchor = location.hash.slice(1)) => {
    const id = firstPanelByGroup.get(anchor) ?? anchor;
    return panels.findIndex(panel => panel.id === id);
  };
  const initial = fromAnchor(location.hash.slice(1) || new URLSearchParams(location.search).get("demo"));
  select(Math.max(0, initial));
  if (initial >= 0) {
    const scrollTarget = location.hash ? panels[initial] : document.getElementById(viewer.dataset.demoViewer);
    window.addEventListener("load", () => {
      document.fonts.ready.then(() => scrollTarget.scrollIntoView({ block: "start" }));
    }, { once: true });
  }
  for (const panel of panels) {
    const video = panel.querySelector("video");
    const rateBadge = document.createElement("span");
    rateBadge.className = "demo-rate";
    const showRate = () => { rateBadge.textContent = `${video.playbackRate}×`; };
    video.after(rateBadge);
    video.addEventListener("ratechange", showRate);
    showRate();
    video.addEventListener("play", () => {
      if (playingDemo && playingDemo !== video) playingDemo.pause();
      playingDemo = video;
    });
    demoVisibility.observe(video);
  }
  window.addEventListener("hashchange", () => {
    const requested = fromAnchor();
    if (requested >= 0) {
      select(requested);
      panels[requested].scrollIntoView();
    }
  });
}
