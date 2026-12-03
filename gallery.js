"use strict";

for (const viewer of document.querySelectorAll("[data-demo-viewer]")) {
  const panels = Array.from(viewer.querySelectorAll(".demo-clip"));
  const showPreviews = viewer.dataset.demoViewer === "reasoning";
  const tabs = document.createElement("div");
  tabs.className = "demo-tabs";
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-labelledby", viewer.dataset.demoViewer);

  if (showPreviews) {
    const desktop = window.matchMedia("(min-width: 761px)");
    const updateOrientation = () => {
      tabs.setAttribute("aria-orientation", desktop.matches ? "vertical" : "horizontal");
    };
    desktop.addEventListener("change", updateOrientation);
    updateOrientation();
  }

  function select(current) {
    buttons.forEach((button, index) => {
      const selected = index === current;
      const panel = panels[index];
      button.setAttribute("aria-selected", selected);
      button.tabIndex = selected ? 0 : -1;
      if (!selected) panel.querySelector("video").pause();
      panel.hidden = !selected;
    });
  }

  const buttons = panels.map((panel, index) => {
    const button = document.createElement("button");
    button.setAttribute("role", "tab");
    button.className = "demo-tab";
    button.type = "button";
    button.id = panel.id + "-tab";
    const title = panel.querySelector(".demo-title").textContent;
    if (showPreviews) {
      const video = panel.querySelector("video");
      const preview = document.createElement("img");
      preview.src = video.poster;
      preview.alt = "";
      preview.decoding = "async";
      preview.width = video.width;
      preview.height = video.height;

      const label = document.createElement("span");
      label.className = "demo-tab-label";
      const titleText = document.createElement("span");
      titleText.textContent = title;
      label.append(titleText, panel.querySelector("time").cloneNode(true));
      button.append(preview, label);
    } else {
      button.textContent = title;
    }
    button.setAttribute("aria-controls", panel.id);
    button.addEventListener("click", () => select(index));
    button.addEventListener("keydown", event => {
      const arrows = {ArrowLeft: -1, ArrowRight: 1, Home: -index, End: panels.length - 1 - index};
      if (showPreviews) {
        arrows.ArrowUp = -1;
        arrows.ArrowDown = 1;
      }
      const direction = arrows[event.key];
      if (direction === undefined) return;
      event.preventDefault();
      const next = (index + direction + panels.length) % panels.length;
      select(next);
      buttons[next].focus();
    });
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", button.id);
    tabs.append(button);
    return button;
  });

  viewer.prepend(tabs);
  const fromAnchor = () => panels.findIndex(panel => "#" + panel.id === location.hash);
  select(Math.max(0, fromAnchor()));
  window.addEventListener("hashchange", () => {
    const requested = fromAnchor();
    if (requested >= 0) {
      select(requested);
      panels[requested].scrollIntoView();
    }
  });
}
