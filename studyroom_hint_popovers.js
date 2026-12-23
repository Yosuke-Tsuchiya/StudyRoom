export default function () {
  if (!("showPopover" in HTMLElement.prototype)) return;

  const listeners = new AbortController();
  const options = { signal: listeners.signal };
  const touch = matchMedia("(hover: none)");
  let active;

  function close() {
    if (!active) return;
    const { panel, trigger } = active;
    active = null;
    if (panel.matches(":popover-open")) panel.hidePopover();
    delete panel.dataset.floating;
    delete panel.dataset.side;
    panel.removeAttribute("popover");
    panel.removeAttribute("style");
    trigger.parentElement?.removeAttribute("open");
  }

  function position() {
    if (!active) return;
    const { trigger, panel } = active;
    if (!trigger.isConnected || !trigger.getClientRects().length) {
      close();
      return;
    }
    const viewport = window.visualViewport;
    const margin = 9;
    const gap = 8;
    const leftEdge = viewport?.offsetLeft ?? 0;
    const topEdge = viewport?.offsetTop ?? 0;
    const rightEdge = leftEdge + (viewport?.width ?? document.documentElement.clientWidth);
    const bottomEdge = topEdge + (viewport?.height ?? window.innerHeight);
    const anchor = trigger.getBoundingClientRect();
    if (anchor.bottom < topEdge || anchor.top > bottomEdge) {
      close();
      return;
    }

    panel.style.width = `${Math.min(300, rightEdge - leftEdge - 2 * margin)}px`;
    panel.style.removeProperty("--hint-height");
    const width = panel.offsetWidth;
    const height = panel.offsetHeight;
    const above = anchor.top - topEdge - gap - margin;
    const below = bottomEdge - anchor.bottom - gap - margin;
    const useAbove = below < height && above > below;
    panel.dataset.side = useAbove ? "above" : "below";
    panel.style.setProperty("--hint-height", `${Math.max(32, (useAbove ? above : below) - 2)}px`);

    const middle = (anchor.left + anchor.right) / 2;
    const left = Math.max(leftEdge + margin, Math.min(middle - width / 2, rightEdge - width - margin));
    panel.style.left = `${left}px`;
    panel.style.top = `${useAbove ? anchor.top - gap - panel.offsetHeight : anchor.bottom + gap}px`;
    panel.style.setProperty("--hint-arrow", `${Math.max(10, Math.min(middle - left, width - 10))}px`);
  }

  function onClick(event) {
    const trigger = event.target.closest(".study-help-trigger > summary");
    if (active?.panel.contains(event.target)) return;
    const wasOpen = active?.trigger === trigger;
    close();
    if (!trigger || !(touch.matches || event.pointerType === "touch")) return;

    const panel = document.getElementById(trigger.getAttribute("aria-controls"));
    if (!panel) return;
    event.preventDefault();
    if (wasOpen) return;
    panel.popover = "manual";
    panel.dataset.floating = "";
    trigger.parentElement.open = true;
    panel.showPopover();
    active = { trigger, panel };
    position();
  }

  document.addEventListener("click", onClick, options);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && active) {
      event.preventDefault();
      close();
    }
  }, options);
  window.addEventListener("resize", position, options);
  window.addEventListener("scroll", position, { ...options, capture: true });
  window.visualViewport?.addEventListener("resize", position, options);
  window.visualViewport?.addEventListener("scroll", position, options);

  return () => {
    close();
    listeners.abort();
  };
}
