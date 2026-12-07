/** Keep the inspector's tabs, panels, and keyboard focus in sync. */

/** Install mouse and keyboard tab navigation and return the tab activator. */
export function installTabs(tabList, onChange) {
  const tabs = [...tabList.querySelectorAll('button[role="tab"]')];

  function activate(selected) {
    for (const tab of tabs) {
      const active = tab === selected;
      tab.tabIndex = active ? 0 : -1;
      tab.setAttribute("aria-selected", String(active));
      document.getElementById(tab.getAttribute("aria-controls")).hidden = !active;
    }
    selected.focus();
    onChange();
  }

  for (const tab of tabs) tab.addEventListener("click", () => activate(tab));
  tabList.addEventListener("keydown", (event) => {
    const enabled = tabs.filter((tab) => !tab.disabled);
    const current = enabled.indexOf(event.target);
    if (current < 0) return;
    let next;
    switch (event.key) {
      case "ArrowLeft": next = enabled.at(current - 1); break;
      case "ArrowRight": next = enabled[(current + 1) % enabled.length]; break;
      case "Home": next = enabled[0]; break;
      case "End": next = enabled.at(-1); break;
      default: return;
    }
    event.preventDefault();
    activate(next);
  });
  return activate;
}
