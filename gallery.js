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
      if (!video.paused) {
        autoplayedDemos.delete(video);
        video.pause();
      }
      continue;
    }
    if (reducedMotion.matches || autoplayedDemos.has(video) || video.closest(".demo-clip").hidden) continue;
    autoplayedDemos.add(video);
    video.play().catch(() => {});
  }
}, { threshold: 0.35 });

for (const viewer of document.querySelectorAll("[data-demo-viewer]")) {
  const panels = Array.from(viewer.querySelectorAll(".demo-clip"));
  const playbackActions = document.createElement("div");
  playbackActions.className = "demo-playback-actions";
  const replay = document.createElement("button");
  replay.className = "demo-replay";
  replay.type = "button";
  replay.textContent = "Replay";
  const playToggle = document.createElement("button");
  playToggle.className = "demo-play-toggle";
  playToggle.type = "button";
  const activePanel = () => panels.find(panel => !panel.hidden);
  const syncPlayback = () => {
    const panel = activePanel();
    const video = panel.querySelector("video");
    const title = panel.querySelector(".demo-title").textContent;
    const action = video.paused ? "Play" : "Pause";
    playToggle.textContent = action;
    playToggle.setAttribute("aria-label", `${action} ${title}`);
    replay.setAttribute("aria-label", `Replay ${title}`);
  };
  playToggle.addEventListener("click", () => {
    const video = activePanel().querySelector("video");
    if (video.paused) video.play().catch(syncPlayback);
    else video.pause();
    syncPlayback();
  });
  replay.addEventListener("click", () => {
    const video = activePanel().querySelector("video");
    video.currentTime = 0;
    video.play().catch(syncPlayback);
    syncPlayback();
  });
  playbackActions.append(replay, playToggle);
  document.getElementById(viewer.dataset.demoViewer).parentElement.append(playbackActions);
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

  const resumeTimes = new WeakMap();
  function stopLoading(video) {
    if (video.networkState !== video.NETWORK_LOADING) return;
    if (video.currentTime > 0) resumeTimes.set(video, video.currentTime);
    video.preload = "none";
    video.load();
  }

  function cancelUnusedLoad(video) {
    if (!video.played.length && video.currentTime === 0) stopLoading(video);
  }

  function select(current, userSelection = false) {
    const changed = panels[current].hidden;
    buttons.forEach((button, index) => {
      const selected = index === current;
      const panel = panels[index];
      button.setAttribute("aria-selected", selected);
      button.tabIndex = selected ? 0 : -1;
      if (!selected) {
        const video = panel.querySelector("video");
        video.pause();
        if (!panel.hidden) stopLoading(video);
        autoplayedDemos.delete(video);
      }
      panel.hidden = !selected;
      if (selected) {
        const video = panel.querySelector("video");
        if (resumeTimes.has(video)) {
          video.currentTime = resumeTimes.get(video);
          resumeTimes.delete(video);
        }
      }
    });
    if (userSelection && changed && !reducedMotion.matches) {
      const video = panels[current].querySelector("video");
      autoplayedDemos.add(video);
      video.play().catch(() => {});
    }
    syncPlayback();
  }

  let lastMouseExit = -Infinity;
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

    let hoverTimer;
    const preloadPreview = () => {
      if (video.preload === "none" && !navigator.connection?.saveData) {
        video.preload = "metadata";
      }
    };
    button.addEventListener("pointerenter", event => {
      if (event.pointerType !== "mouse") return;
      const movingBetweenTabs = performance.now() - lastMouseExit < 200;
      hoverTimer = setTimeout(preloadPreview, movingBetweenTabs ? 350 : 150);
    });
    button.addEventListener("pointerleave", event => {
      if (event.pointerType === "mouse") lastMouseExit = performance.now();
      clearTimeout(hoverTimer);
      if (panel.hidden && document.activeElement !== button) cancelUnusedLoad(video);
    });
    button.addEventListener("focus", preloadPreview);
    button.addEventListener("pointerdown", preloadPreview);
    button.addEventListener("click", () => {
      select(index, true);
      if (!demoSidebar.matches) panel.scrollIntoView({ block: "nearest" });
    });
    button.addEventListener("keydown", event => {
      const direction = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1,
        Home: -index, End: panels.length - 1 - index}[event.key];
      if (direction === undefined) return;
      event.preventDefault();
      const next = (index + direction + panels.length) % panels.length;
      select(next, true);
      buttons[next].focus();
    });
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", button.id);
    tabGroupByPanel.get(panel).append(button);
    return button;
  });

  viewer.prepend(tabs);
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
    video.addEventListener("play", syncPlayback);
    video.addEventListener("pause", syncPlayback);
    const rateBadge = document.createElement("span");
    rateBadge.className = "demo-rate";
    const showRate = () => { rateBadge.textContent = `${video.playbackRate}×`; };
    const loading = document.createElement("span");
    loading.className = "demo-loading";
    loading.setAttribute("role", "status");
    let loadingTimer;
    const clearLoading = () => {
      clearTimeout(loadingTimer);
      loading.textContent = "";
    };
    video.addEventListener("waiting", () => {
      clearLoading();
      loadingTimer = setTimeout(() => {
        if (!panel.hidden && !video.paused && video.readyState < video.HAVE_FUTURE_DATA) {
          loading.textContent = "Loading video…";
        }
      }, 400);
    });
    for (const event of ["playing", "pause", "emptied", "ended", "error"]) {
      video.addEventListener(event, clearLoading);
    }
    video.after(rateBadge, loading);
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
