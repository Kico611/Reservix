import { afterEach, describe, expect, it, vi } from "vitest";
import { revealModalAlert, watchModalErrors } from "./useModalErrorScroll";

let cleanup;
afterEach(() => { cleanup?.(); cleanup = undefined; vi.restoreAllMocks(); document.body.innerHTML = ""; });

function fixture() {
  const dialog = document.createElement("dialog");
  dialog.setAttribute("open", "");
  document.body.append(dialog);
  Object.defineProperty(dialog, "clientHeight", { value: 300 });
  dialog.scrollTop = 500;
  dialog.getBoundingClientRect = () => ({ top: 100, bottom: 400, height: 300 });
  dialog.scrollTo = vi.fn();
  const alert = document.createElement("p");
  alert.setAttribute("role", "alert");
  alert.textContent = "Termin nije dostupan.";
  alert.getBoundingClientRect = () => ({ top: -200, bottom: -150, height: 50 });
  alert.getClientRects = () => [alert.getBoundingClientRect()];
  const frames = new Map(); let id = 0;
  vi.spyOn(window, "requestAnimationFrame").mockImplementation(fn => { frames.set(++id, fn); return id; });
  vi.spyOn(window, "cancelAnimationFrame").mockImplementation(n => frames.delete(n));
  const flush = async () => { await Promise.resolve(); const pending = [...frames.values()]; frames.clear(); pending.forEach(fn => fn(0)); };
  return { dialog, alert, flush, frames };
}

describe("modal error scrolling", () => {
  it("reveals an error above the visible area inside the dialog", () => {
    const { dialog, alert } = fixture();
    revealModalAlert(dialog, alert);
    expect(dialog.scrollTo).toHaveBeenCalledWith({ top: 188, behavior: "instant" });
  });
  it("leaves a fully visible error in place", () => {
    const { dialog, alert } = fixture();
    alert.getBoundingClientRect = () => ({ top: 150, bottom: 200, height: 50 });
    revealModalAlert(dialog, alert);
    expect(dialog.scrollTo).not.toHaveBeenCalled();
  });
  it("reveals a newly rendered error but does not jump on unrelated changes", async () => {
    const { dialog, alert, flush } = fixture();
    cleanup = watchModalErrors(dialog); await flush();
    dialog.append(alert); await flush();
    expect(dialog.scrollTo).toHaveBeenCalledTimes(1);
    dialog.append(document.createElement("input")); await flush();
    expect(dialog.scrollTo).toHaveBeenCalledTimes(1);
    alert.textContent = "Druga greška"; await flush();
    expect(dialog.scrollTo).toHaveBeenCalledTimes(2);
  });
  it("reveals an unchanged error after another form submit or Apply click", async () => {
    const { dialog, alert, flush } = fixture();
    dialog.append(alert); cleanup = watchModalErrors(dialog); await flush();
    dialog.dispatchEvent(new Event("submit", { bubbles: true })); await flush();
    const button = document.createElement("button"); button.dataset.revealModalError = "true"; dialog.append(button);
    button.click(); await flush();
    expect(dialog.scrollTo).toHaveBeenCalledTimes(3);
  });
  it("ignores hidden errors and stops when the dialog is closed or unmounted", async () => {
    const { dialog, alert, flush } = fixture();
    alert.hidden = true; dialog.append(alert);
    cleanup = watchModalErrors(dialog); await flush();
    expect(dialog.scrollTo).not.toHaveBeenCalled();
    dialog.removeAttribute("open"); alert.hidden = false; await flush();
    expect(dialog.scrollTo).not.toHaveBeenCalled();
    cleanup(); cleanup = undefined;
    dialog.setAttribute("open", ""); await flush();
    expect(dialog.scrollTo).not.toHaveBeenCalled();
  });
});
