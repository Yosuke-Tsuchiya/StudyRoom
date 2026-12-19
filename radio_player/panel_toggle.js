export default function ({ parentElement, data }) {
  const button = parentElement.querySelector(".radio-panel-toggle");
  const layout = button?.closest(".st-key-radio_rooms_layout");
  if (!layout) return;

  const restoring = Boolean(data.markUrl);
  const label = restoring ? "StudyRoom Radioを開く" : "StudyRoom Radioを最小化";
  button.dataset.radioToggle = restoring ? "restore" : "minimize";
  button.setAttribute("aria-label", label);
  button.title = label;
  button.textContent = "−";
  let observer;

  if (restoring) {
    const logo = document.createElement("img");
    logo.src = data.markUrl;
    logo.alt = "";
    logo.width = 36;
    logo.height = 18;
    const name = document.createElement("span");
    name.textContent = "StudyRoom Radio";
    const status = document.createElement("span");
    status.className = "radio-panel-status";
    button.replaceChildren(logo, name, status);

    function updatePlaybackStatus() {
      const playback = layout.dataset.radioPlayback;
      const text = playback === "playing" ? "再生中" : playback === "muted" ? "ミュート中" : "";
      status.hidden = !text;
      status.textContent = text;
      status.dataset.playback = playback ?? "";
      button.setAttribute("aria-label", text ? `${label}（${text}）` : label);
    }

    updatePlaybackStatus();
    observer = new MutationObserver(updatePlaybackStatus);
    observer.observe(layout, { attributes: true, attributeFilter: ["data-radio-playback"] });
  }

  function updateExpanded() {
    const expanded = !layout.hasAttribute("data-radio-collapsed");
    for (const toggle of layout.querySelectorAll("[data-radio-toggle]")) {
      toggle.setAttribute("aria-expanded", String(expanded));
    }
  }

  function toggleRadio() {
    layout.toggleAttribute("data-radio-collapsed", !restoring);
    updateExpanded();
    const target = restoring ? "minimize" : "restore";
    layout.querySelector(`[data-radio-toggle="${target}"]`)?.focus();
  }

  updateExpanded();
  button.addEventListener("click", toggleRadio);
  return () => {
    observer?.disconnect();
    button.removeEventListener("click", toggleRadio);
  };
}
