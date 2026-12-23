from contextlib import contextmanager
from html import escape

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
</style>
"""


def render_help(label: str, hint: str, *, key: str, heading: bool = False) -> None:
    label = escape(label)
    key = escape(key, quote=True)
    label_html = f"<h3>{label}</h3>" if heading else f"<span>{label}</span>"
    row_class = "study-help-row study-help-heading" if heading else "study-help-row"
    st.html(
        f'<div class="{row_class}">{label_html}'
        '<details class="study-help-trigger">'
        f'<summary aria-label="{label}のヒント" aria-controls="study-help-{key}">'
        '<span aria-hidden="true">?</span></summary>'
        '</details>'
        f'<div class="study-help-content" id="study-help-{key}">{escape(hint)}</div></div>'
    )


@contextmanager
def field_help(label: str, hint: str, *, key: str):
    with st.container(gap=None):
        render_help(label, hint, key=key)
        yield
