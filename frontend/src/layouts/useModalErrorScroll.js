import { useEffect } from "react";

// Work with the dialog's own scroll container; never scroll the page behind it.
export function revealModalAlert(dialog, alert) {
  const container = dialog.getBoundingClientRect();
  const bounds = alert.getBoundingClientRect();
  const top = container.top + dialog.clientTop;
  const bottom = top + dialog.clientHeight;
  if (!dialog.clientHeight || !bounds.height) return;
  if (bounds.top >= top + 8 && bounds.bottom <= bottom - 8) return;
  // Align the beginning of the error even when the message is very long.
  const next = dialog.scrollTop + bounds.top - top - 12;
  // Explicit instant scrolling also works when the site uses smooth scroll CSS.
  if (typeof dialog.scrollTo === "function") {
    dialog.scrollTo({ top: Math.max(0, next), behavior: "instant" });
  } else {
    dialog.scrollTop = Math.max(0, next);
  }
}

export function watchModalErrors(dialog) {
  const win = dialog.ownerDocument.defaultView;
  let frame = null;
  let previous = new Map();
  let retry = false;
  let active = true;

  function visibleAlerts() {
    return [...dialog.querySelectorAll('[role="alert"]')].filter(node => {
      if (node.closest("dialog") !== dialog || !node.textContent.trim()) return false;
      if (node.closest('[hidden], [aria-hidden="true"]')) return false;
      const style = win.getComputedStyle(node);
      return style.visibility !== "hidden" && style.display !== "none" && node.getClientRects().length > 0;
    });
  }
  function check() {
    frame = null;
    if (!active || !dialog.open) { previous = new Map(); retry = false; return; }
    const alerts = visibleAlerts();
    const next = new Map(alerts.map(node => [node, node.textContent.trim()]));
    const changed = alerts.find(node => previous.get(node) !== next.get(node));
    const target = changed || (retry ? alerts[0] : null);
    previous = next;
    retry = false;
    if (target) revealModalAlert(dialog, target);
  }
  function schedule() {
    if (active && frame === null) frame = win.requestAnimationFrame(check);
  }
  function onSubmit() { retry = true; schedule(); }
  function onClick(event) {
    if (event.target.closest?.('[data-reveal-modal-error="true"]')) onSubmit();
  }
  // React can insert, replace or update an existing alert after an async request.
  const observer = new win.MutationObserver(schedule);
  observer.observe(dialog, { childList: true, subtree: true, characterData: true,
    attributes: true, attributeFilter: ["open", "role", "hidden", "aria-hidden", "class", "style"] });
  dialog.addEventListener("submit", onSubmit, true);
  dialog.addEventListener("click", onClick, true);
  schedule();
  return () => {
    active = false;
    observer.disconnect();
    if (frame !== null) win.cancelAnimationFrame(frame);
    dialog.removeEventListener("submit", onSubmit, true);
    dialog.removeEventListener("click", onClick, true);
  };
}

export function useModalErrorScroll(ref) {
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    return watchModalErrors(dialog);
  }, [ref]);
}
