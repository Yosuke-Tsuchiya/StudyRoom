export default function ({ parentElement, data }) {
  const button = parentElement.querySelector(".radio-panel-toggle");
  const layout = button?.closest(".st-key-radio_rooms_layout");
  if (!layout) return;

  const restoring = Boolean(data.markUrl);
  button.dataset.radioToggle = restoring ? "restore" : "minimize";
  button.setAttribute("aria-label", restoring ? "StudyRoom Radioを開く" : "StudyRoom Radioを最小化");
  button.title = button.getAttribute("aria-label");
  button.textContent = restoring ? "StudyRoom Radio" : "−";

  if (restoring) {
    const logo = document.createElement("img");
    logo.src = data.markUrl;
    logo.alt = "";
    logo.width = 36;
    logo.height = 18;
    button.prepend(logo);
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
  return () => button.removeEventListener("click", toggleRadio);
}
