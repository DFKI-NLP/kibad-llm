/** Focus and temporarily emphasize a destination in the source or comparison. */

let clearJumpHighlight;

/** Reveal the first element and briefly emphasize the entire target. */
export function revealJumpTarget(elements) {
  clearJumpHighlight?.();
  elements[0].focus({ preventScroll: true });
  elements[0].scrollIntoView({ block: "center", inline: "nearest" });
  for (const element of elements) element.setAttribute("data-jump-highlight", "");

  function reset() {
    for (const element of elements) element.removeAttribute("data-jump-highlight");
    clearJumpHighlight = undefined;
  }

  const timer = setTimeout(reset, 1700);
  clearJumpHighlight = () => {
    clearTimeout(timer);
    reset();
  };
}
