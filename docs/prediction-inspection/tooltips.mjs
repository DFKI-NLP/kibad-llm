/** Show contextual help for the described elements in the extraction details pane. */

const VIEWPORT_MARGIN = 8;

export function tooltipPosition(anchor, tooltip, viewport) {
  const belowFits = anchor.bottom + tooltip.height + VIEWPORT_MARGIN <= viewport.height;
  return {
    left: Math.max(VIEWPORT_MARGIN, Math.min(anchor.left, viewport.width - tooltip.width - VIEWPORT_MARGIN)),
    top: belowFits ? anchor.bottom : Math.max(VIEWPORT_MARGIN, anchor.top - tooltip.height),
  };
}

export function installTooltips(pane) {
  const tooltip = document.createElement("div");
  tooltip.className = "detail-tooltip";
  // The target provides the description to assistive technology.
  tooltip.setAttribute("aria-hidden", "true");
  tooltip.hidden = true;
  document.body.append(tooltip);

  let hovered = null;
  let focused = null;
  let active = null;

  function targetFor(node) {
    const target = node instanceof Element ? node.closest("[aria-description]") : null;
    return target && pane.contains(target) ? target : null;
  }

  function refresh() {
    if (!active) return;
    const anchor = active.getBoundingClientRect();
    const viewport = { width: document.documentElement.clientWidth, height: window.innerHeight };
    if (!active.getClientRects().length || anchor.bottom <= 0 || anchor.top >= viewport.height) {
      if (hovered === active) hovered = null;
      if (focused === active) focused = null;
      show(null);
      return;
    }
    const position = tooltipPosition(anchor, {
      width: tooltip.offsetWidth,
      height: tooltip.offsetHeight,
    }, viewport);
    tooltip.style.left = `${position.left}px`;
    tooltip.style.top = `${position.top}px`;
  }

  function show(target) {
    active = target;
    tooltip.hidden = !target;
    if (target) {
      tooltip.textContent = target.getAttribute("aria-description");
      refresh();
    }
  }

  function setHovered(target) {
    if (target === hovered) return;
    const previous = hovered;
    hovered = target;
    if (target || active === previous) show(target ?? focused);
  }

  // Dismissing a tooltip can expose another target under a stationary pointer.
  document.addEventListener("pointermove", (event) => {
    if (event.pointerType !== "touch" && event.target !== tooltip) {
      setHovered(targetFor(event.target));
    }
  });
  document.addEventListener("pointerout", (event) => {
    if (hovered && event.relatedTarget !== tooltip && targetFor(event.relatedTarget) !== hovered) {
      setHovered(null);
    }
  });
  pane.addEventListener("focusin", (event) => {
    focused = event.target.matches(":focus-visible") ? targetFor(event.target) : null;
    if (focused) show(focused);
  });
  pane.addEventListener("focusout", () => {
    const previous = focused;
    focused = null;
    if (previous && active === previous) show(hovered);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && active) show(null);
  });
  window.addEventListener("resize", refresh);
  window.addEventListener("scroll", refresh, { capture: true, passive: true });

  return refresh;
}
