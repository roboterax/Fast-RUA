"use strict";

for (const viewer of document.querySelectorAll("[data-demo-viewer]")) {
  const panels = Array.from(viewer.querySelectorAll(".demo-clip"));
  const tabs = document.createElement("div");
  tabs.className = "demo-tabs";
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-labelledby", viewer.dataset.demoViewer);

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
    button.textContent = panel.querySelector(".demo-title").textContent;
    button.setAttribute("aria-controls", panel.id);
    button.addEventListener("click", () => select(index));
    button.addEventListener("keydown", event => {
      const direction = {ArrowLeft: -1, ArrowRight: 1, Home: -index, End: panels.length - 1 - index}[event.key];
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
