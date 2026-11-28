// The Town page's panels: what sits around the town (how it is, its thoughts, what
// it is up to right now, and what it is doing). This has to be JavaScript: the page
// never reloads, or the town drawn beside the panels would flicker, so they are asked
// for and swapped in instead. hearth makes them, escaped as every page is; this only
// puts each one in its place, and stops asking while the tab is hidden. It is loaded
// as a module, so its names are its own and never meet town.js's.

const ASK_PANELS_EVERY_MS = 2000;
// Where each panel goes, by the name hearth gives it.
const PANEL_PLACES = {
  top: "panel-top",
  left: "panel-left",
  right: "panel-right",
  under: "panel-under",
};

// What each panel last showed, so one that has not changed is left alone.
const shownPanels = {};
// The next asking, while one is set, and whether an asking is under way.
let nextAsking = null;
let askingPanels = false;

async function refreshPanels() {
  nextAsking = null;
  askingPanels = true;
  try {
    const response = await fetch("/town/panels.json");
    if (response.ok) {
      const panels = await response.json();
      for (const [name, id] of Object.entries(PANEL_PLACES)) {
        const place = document.getElementById(id);
        const html = panels[name];
        if (place && typeof html === "string" && shownPanels[name] !== html) {
          place.innerHTML = html;
          shownPanels[name] = html;
        }
      }
    }
  } catch (error) {
    // hearth may be restarting: keep what is shown, and ask again.
  } finally {
    askingPanels = false;
  }
  if (!document.hidden) {
    nextAsking = setTimeout(refreshPanels, ASK_PANELS_EVERY_MS);
  }
}

// Asking stops while the tab is hidden, and starts again, at once, when it is shown.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && nextAsking === null && !askingPanels) {
    refreshPanels();
  }
});

nextAsking = setTimeout(refreshPanels, ASK_PANELS_EVERY_MS);
