from contextlib import contextmanager
from html import escape
from pathlib import Path

import streamlit as st


HINT_CSS = """
<style>
.study-help-row {
    position: relative;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    column-gap: .3rem;
    min-height: 24px;
    font-size: .875rem;
}
.study-help-row h3 {
    margin: 0;
    padding: 0;
}
.study-help-trigger > summary {
    display: grid;
    place-items: center;
    width: 28px;
    height: 28px;
    list-style: none;
    cursor: pointer;
    border-radius: 6px;
}
.study-help-trigger > summary::-webkit-details-marker { display: none; }
.study-help-trigger > summary:focus-visible { outline: 2px solid #8a5e38; }
.study-help-trigger > summary span {
    display: grid;
    place-items: center;
    box-sizing: border-box;
    width: 16px;
    height: 16px;
    border: 1px solid #8a6e54;
    border-radius: 50%;
    color: #62472e;
    font-size: .69rem;
    font-weight: 700;
    line-height: 1;
}
.study-help-content {
    display: none;
    box-sizing: border-box;
    flex-basis: 100%;
    padding: .45rem .65rem;
    margin-bottom: .25rem;
    border: 1px solid #cfb799;
    border-radius: 8px;
    background: #fff8e9;
    color: #493526;
    font-size: .8rem;
    font-weight: 400;
    line-height: 1.5;
    white-space: pre-line;
    overflow-wrap: anywhere;
}
.study-help-trigger[open] + .study-help-content { display: block; }
@media (hover: hover) and (pointer: fine) {
    .study-help-trigger:hover + .study-help-content,
    .study-help-trigger[open] + .study-help-content {
        position: absolute;
        z-index: 6;
        display: block;
        top: 100%;
        left: 0;
        width: 100%;
        box-shadow: 0 3px 9px #563c2226;
    }
    .study-help-heading .study-help-content { width: min(19rem, calc(100vw - 3rem)); }
}
.study-help-heading {
    width: max-content;
    max-width: 100%;
}
.study-help-heading:has(.study-help-trigger[open]) { width: 100%; }

.st-key-studyroom_hint_behavior { display: none; }
.study-help-content[data-floating] {
    position: fixed;
    inset: auto;
    padding: 0;
    margin: 0;
    overflow: visible;
    box-shadow: 0 5px 18px #563c2238;
}
.study-help-content[data-floating]:not(:popover-open) { display: none; }
.study-help-content[data-floating]:popover-open { display: block; }
.study-help-content[data-floating] > span {
    display: block;
    box-sizing: border-box;
    padding: .45rem .65rem;
    max-height: var(--hint-height, none);
    overflow-y: auto;
}
.study-help-content[data-floating]::before {
    content: "";
    position: absolute;
    left: var(--hint-arrow, 50%);
    width: 8px;
    height: 8px;
    translate: -50%;
    rotate: 45deg;
    background: #fff8e9;
    pointer-events: none;
}
.study-help-content[data-side="below"]::before {
    top: -5px;
    border-top: 1px solid #cfb799;
    border-left: 1px solid #cfb799;
}
.study-help-content[data-side="above"]::before {
    bottom: -5px;
    border-right: 1px solid #cfb799;
    border-bottom: 1px solid #cfb799;
}
</style>
"""


def help_markup(label: str, hint: str, *, key: str, heading: bool = False) -> str:
    label = escape(label)
    key = escape(key, quote=True)
    label_html = f"<h3>{label}</h3>" if heading else f"<span>{label}</span>"
    row_class = "study-help-row study-help-heading" if heading else "study-help-row"
    return (
        f'<div class="{row_class}">{label_html}'
        '<details class="study-help-trigger">'
        f'<summary aria-label="{label}のヒント" aria-controls="study-help-{key}">'
        '<span aria-hidden="true">?</span></summary>'
        '</details>'
        f'<div class="study-help-content" id="study-help-{key}"><span>{escape(hint)}</span></div></div>'
    )


def render_help(label: str, hint: str, *, key: str, heading: bool = False) -> None:
    st.html(help_markup(label, hint, key=key, heading=heading))


@contextmanager
def field_help(label: str, hint: str, *, key: str):
    with st.container(gap=None):
        render_help(label, hint, key=key)
        yield


def mount_help_popovers() -> None:
    component = st.components.v2.component(
        "studyroom_hint_popovers",
        js=Path(__file__).with_name("studyroom_hint_popovers.js").read_text(encoding="utf-8"),
    )
    with st.container(key="studyroom_hint_behavior", gap=None):
        component(key="studyroom_hint_popovers", height=0)
