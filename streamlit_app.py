"""
📚 Assignment Tracker — Zero-Latency @st.fragment, Live SHS Bell Schedule (2-Month Grid Parser), Theme Studio & Feature Release Engine
"""

from __future__ import annotations

import base64
import hashlib
import html
import importlib.util
import io
import json
import re
import secrets
import threading
import traceback
import uuid
from datetime import datetime, date, timedelta, time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from sqlalchemy import create_engine, text

st.set_page_config(
    page_title="Assignment Tracker",
    page_icon="📑",
    layout="wide",
    initial_sidebar_state="collapsed",
)

try:
    from PIL import Image
    HAS_PIL = True
except Exception:
    HAS_PIL = False

CURRENT_APP_VERSION = "4.2"
ADMIN_EMAILS = {"30guptaa@simsburyschools.net"}  # also in widget-api/api/widget.py


def is_admin_user(email: str) -> bool:
    return str(email or "").strip().lower() in ADMIN_EMAILS


# -----------------------
# Central Feature Release & Visibility Registry
# -----------------------
FEATURE_REGISTRY: Dict[str, Dict[str, str]] = {
    "home_widget": {
        "name": "iPhone & iPad Widget",
        "version": "4.3",
        "default_status": "admin_only",
        "location_hint": "Widget button in the top toolbar",
        "beta_summary": "See your assignments and classes on your Home Screen or Lock Screen, using the free Scriptable app.",
        "release_summary": "You can now put your assignments and class schedule on your iPhone or iPad Home Screen. Tap Widget at the top to set it up!",
    },
    "phone_version": {
        "name": "Phone Version",
        "version": "4.3",
        "default_status": "released",
        "location_hint": "Phone button in the top toolbar",
        "beta_summary": "Your assignments, calendar, and classes on one simple screen made for phones.",
        "release_summary": "There's now a version made for phones! Open the tracker on your phone and it will offer it, or tap Phone at the top.",
    },
    "assignments_app": {
        "name": "New Assignments View",
        "version": "4.3",
        "default_status": "admin_only",
        "location_hint": "Assignments tab",
        "beta_summary": "A faster Assignments tab with list, board, and calendar views.",
        "release_summary": "The Assignments tab is now faster, with list, board, and calendar views. Drag cards on the board to change their status!",
    },
    "shs_bell_schedule": {
        "name": "SHS Bell Schedule & Live Rotation",
        "version": "4.0",
        "default_status": "released",
        "location_hint": "SHS Bell Schedule tab & top rotation pill",
        "beta_summary": "Live A/B/C/D/X rotation, Connect Wednesdays, delays, early dismissals, lunch waves, and class countdowns.",
        "release_summary": "The live Simsbury High School Bell Schedule & Rotation tracker is officially live for everyone!",
    },
    "ai_study_planner": {
        "name": "AI Daily Action Plan & Auto-Scheduler",
        "version": "2.5",
        "default_status": "released",
        "location_hint": "Planner tab",
        "beta_summary": "Automatically schedules daily homework and study time slots around your weekly commitments and daily time caps.",
        "release_summary": "The Smart AI Daily Action Plan is now officially live!",
    },
    "theme_studio": {
        "name": "Theme & Appearance Studio",
        "version": "3.2",
        "default_status": "released",
        "location_hint": "Theme button in the top toolbar",
        "beta_summary": "Customize Dark or eye-friendly Light modes, color presets, custom gradients, and photo backgrounds.",
        "release_summary": "The Theme & Appearance Studio is now officially live for all users!",
    },
    "completed_recovery": {
        "name": "Completed & 1-Click Recovery Center",
        "version": "3.0",
        "default_status": "released",
        "location_hint": "Completed & Recovery tab",
        "beta_summary": "Restore finished tasks or today's checked-off study sessions with one click.",
        "release_summary": "The Completed & Recovery Center is now officially live!",
    },
    "custom_priority_scales": {
        "name": "1–10 Slider & Dual Priority System",
        "version": "2.5",
        "default_status": "released",
        "location_hint": "Priority button in the top toolbar",
        "beta_summary": "Switch between Low/Medium/High labels, a 1–10 numerical slider, or both combined.",
        "release_summary": "Custom 1–10 Priority Scales are now officially live!",
    },
}

# Old feature keys that may still be saved in the database but no longer exist in the app
RETIRED_FEATURES = {"due_soon"}  # v4.1 tab, now part of Assignments

FEATURE_STAGE_LABELS: Dict[str, str] = {
    "released": "🟢 Public Release (Live for Everyone)",
    "beta": "🧪 Beta Release (Testing Banner for Users)",
    "admin_only": "🔒 Admin Only (Removed for Everyone Else)",
}


def get_local_now() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        return datetime.utcnow() - timedelta(hours=4)


# -----------------------
# Streamlit Decorators & Rerun Helpers
# -----------------------
def safe_rerun(scope: str = "app") -> None:
    if hasattr(st, "rerun"):
        try:
            st.rerun(scope=scope)
        except TypeError:
            st.rerun()
    elif hasattr(st, "experimental_rerun"):
        st.experimental_rerun()


if hasattr(st, "fragment"):
    fragment_decorator = st.fragment
elif hasattr(st, "experimental_fragment"):
    fragment_decorator = st.experimental_fragment
else:
    def fragment_decorator(func=None, **kwargs):
        return (lambda f: f) if func is None else func


if hasattr(st, "dialog"):
    dialog_decorator = st.dialog
elif hasattr(st, "experimental_dialog"):
    dialog_decorator = st.experimental_dialog
else:
    def dialog_decorator(title: str):
        def decorator(func):
            def wrapper(*args, **kwargs):
                st.subheader(title)
                return func(*args, **kwargs)
            return wrapper
        return decorator


# -----------------------
# Theme Presets & WCAG Contrast Engine
# -----------------------
THEME_PRESETS: Dict[str, Dict[str, Any]] = {
    "Midnight Indigo (Default Dark)": {
        "mode": "Dark",
        "bg_css": (
            "background-color: #070a12;"
            "background-image: radial-gradient(at 15% 15%, rgba(99, 102, 241, 0.14) 0px, transparent 50%),"
            "radial-gradient(at 85% 85%, rgba(14, 165, 233, 0.10) 0px, transparent 50%);"
        ),
        "accent": "#6366f1",
        "solid_bg": "#070a12",
        "grad_1": "#0f172a",
        "grad_2": "#1e1b4b",
        "grad_3": "#070a12",
    },
    "Daylight Mist (Eye-Friendly Light)": {
        "mode": "Light",
        "bg_css": (
            "background-color: #d6dfeb;"
            "background-image: linear-gradient(135deg, #d8e1ed 0%, #cbd5e1 100%);"
        ),
        "accent": "#4338ca",
        "solid_bg": "#d6dfeb",
        "grad_1": "#dce4ef",
        "grad_2": "#c7d4e6",
        "grad_3": "#d6dfeb",
    },
    "Warm Stone (Soft Light)": {
        "mode": "Light",
        "bg_css": (
            "background-color: #dddad3;"
            "background-image: linear-gradient(135deg, #e5e2dc 0%, #d2cec4 100%);"
        ),
        "accent": "#b45309",
        "solid_bg": "#dddad3",
        "grad_1": "#e5e2dc",
        "grad_2": "#cfc9bd",
        "grad_3": "#dddad3",
    },
    "Sage Breeze (Muted Light)": {
        "mode": "Light",
        "bg_css": (
            "background-color: #cfe0da;"
            "background-image: linear-gradient(135deg, #d8e7e2 0%, #bdd4cc 100%);"
        ),
        "accent": "#047857",
        "solid_bg": "#cfe0da",
        "grad_1": "#d8e7e2",
        "grad_2": "#b8d0c7",
        "grad_3": "#cfe0da",
    },
    "Nordic Slate (Cool Light)": {
        "mode": "Light",
        "bg_css": (
            "background-color: #cdd9e5;"
            "background-image: linear-gradient(135deg, #d7e2ec 0%, #bcccdc 100%);"
        ),
        "accent": "#0369a1",
        "solid_bg": "#cdd9e5",
        "grad_1": "#d7e2ec",
        "grad_2": "#b6c7d8",
        "grad_3": "#cdd9e5",
    },
    "Cyberpunk Neon (Dark)": {
        "mode": "Dark",
        "bg_css": (
            "background-color: #090414;"
            "background-image: radial-gradient(at 20% 20%, rgba(236, 72, 153, 0.18) 0px, transparent 50%),"
            "radial-gradient(at 80% 80%, rgba(6, 182, 212, 0.18) 0px, transparent 50%);"
        ),
        "accent": "#ec4899",
        "solid_bg": "#090414",
        "grad_1": "#19072b",
        "grad_2": "#082f49",
        "grad_3": "#090414",
    },
    "Emerald Forest (Dark)": {
        "mode": "Dark",
        "bg_css": (
            "background-color: #04120e;"
            "background-image: radial-gradient(at 15% 15%, rgba(16, 185, 129, 0.16) 0px, transparent 50%),"
            "radial-gradient(at 85% 85%, rgba(20, 184, 166, 0.12) 0px, transparent 50%);"
        ),
        "accent": "#10b981",
        "solid_bg": "#04120e",
        "grad_1": "#06241b",
        "grad_2": "#04120e",
        "grad_3": "#0b2e26",
    },
    "Sunset Synthwave (Dark)": {
        "mode": "Dark",
        "bg_css": (
            "background-color: #140818;"
            "background-image: linear-gradient(135deg, #1e0b2b 0%, #3b1236 50%, #170d24 100%);"
        ),
        "accent": "#f97316",
        "solid_bg": "#140818",
        "grad_1": "#1e0b2b",
        "grad_2": "#4c1d3d",
        "grad_3": "#170d24",
    },
    "Royal Amethyst (Dark)": {
        "mode": "Dark",
        "bg_css": (
            "background-color: #0d071a;"
            "background-image: radial-gradient(at 20% 10%, rgba(168, 85, 247, 0.18) 0px, transparent 50%),"
            "radial-gradient(at 80% 90%, rgba(99, 102, 241, 0.14) 0px, transparent 50%);"
        ),
        "accent": "#a855f7",
        "solid_bg": "#0d071a",
        "grad_1": "#1e1035",
        "grad_2": "#0d071a",
        "grad_3": "#170d2e",
    },
    "Trojan Navy & Gold (Dark)": {
        "mode": "Dark",
        "bg_css": (
            "background-color: #060d1f;"
            "background-image: radial-gradient(at 15% 15%, rgba(234, 179, 8, 0.15) 0px, transparent 50%),"
            "radial-gradient(at 85% 85%, rgba(37, 99, 235, 0.18) 0px, transparent 50%);"
        ),
        "accent": "#eab308",
        "solid_bg": "#060d1f",
        "grad_1": "#0a1938",
        "grad_2": "#060d1f",
        "grad_3": "#172554",
    },
}

DEFAULT_THEME_CONFIG: Dict[str, Any] = {
    "preset": "Midnight Indigo (Default Dark)",
    "mode": "Dark",
    "accent": "#6366f1",
    "bg_type": "preset",
    "solid_bg": "#070a12",
    "grad_1": "#0f172a",
    "grad_2": "#312e81",
    "grad_3": "#070a12",
    "use_grad_3": False,
    "grad_angle": "135deg",
    "photo_source": "",
    "overlay_opacity": 45,
    "card_opacity": 88,
}


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = str(hex_color or "#6366f1").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        return (99, 102, 241)


def _relative_luminance(hex_color: str) -> float:
    r, g, b = [c / 255.0 for c in _hex_to_rgb(hex_color)]
    r = r / 12.92 if r <= 0.03928 else ((r + 0.055) / 1.055) ** 2.4
    g = g / 12.92 if g <= 0.03928 else ((g + 0.055) / 1.055) ** 2.4
    b = b / 12.92 if b <= 0.03928 else ((b + 0.055) / 1.055) ** 2.4
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


CSS_TEMPLATE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

:root {
    --text-primary: __TEXT_PRIMARY__;
    --text-secondary: __TEXT_SECONDARY__;
    --text-muted: __TEXT_MUTED__;
    --card-bg: __CARD_BG__;
    --popover-bg: __POPOVER_BG__;
    --card-border: __CARD_BORDER__;
    --nav-bg: __NAV_BG__;
    --input-bg: __INPUT_BG__;
    --input-border: __INPUT_BORDER__;
    --btn-bg: __BTN_BG__;
    --btn-hover-bg: __BTN_HOVER_BG__;
    --accent: __ACCENT__;
    --accent-readable: __ACCENT_READABLE__;
    --on-accent-text: __ON_ACCENT_TEXT__;
    --accent-soft: __ACCENT_SOFT__;
    --accent-border: __ACCENT_BORDER__;
    --accent-glow: __ACCENT_GLOW__;
    --slot-bg: __SLOT_BG__;
    --shadow-color: __SHADOW_COLOR__;
}

html, body, .stApp {
    __BG_RULE__
    color: var(--text-primary) !important;
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif !important;
}

.main .block-container {
    padding-top: 1rem !important;
    padding-bottom: 3rem !important;
    max-width: 1420px;
}

#MainMenu, header, footer {visibility: hidden;}
div[data-testid="stToolbar"], div[data-testid="stDecoration"], div[data-testid="stStatusWidget"] {display: none !important;}
section[data-testid="stSidebar"], div[data-testid="collapsedControl"], button[data-testid="stSidebarCollapseButton"] {display: none !important;}

.stApp p, .stApp label, .stApp span, .stMarkdown,
div[data-testid="stMarkdownContainer"] p,
div[data-testid="stWidgetLabel"] p,
div[data-testid="stWidgetLabel"] label {
    color: var(--text-primary) !important;
}
div[data-testid="stCaptionContainer"] p {
    color: var(--text-muted) !important;
}

div[data-testid="stCheckbox"] label > span:first-child,
div[data-testid="stCheckbox"] div[role="checkbox"] {
    border: 1.5px solid var(--accent-readable) !important;
    border-radius: 5px !important;
}

div[data-baseweb="input"] > div,
div[data-baseweb="base-input"] > input,
div[data-baseweb="select"] > div,
textarea {
    background-color: var(--input-bg) !important;
    color: var(--text-primary) !important;
    border: 1.5px solid var(--input-border) !important;
    caret-color: var(--text-primary) !important;
}
div[data-baseweb="select"] span,
div[data-baseweb="select"] div,
div[data-baseweb="select"] svg {
    color: var(--text-primary) !important;
    fill: var(--text-primary) !important;
}

div[data-baseweb="popover"],
div[data-baseweb="popover"] > div,
ul[role="listbox"],
li[role="option"] {
    background-color: var(--popover-bg) !important;
    color: var(--text-primary) !important;
}
li[role="option"]:hover,
li[aria-selected="true"] {
    background-color: var(--accent-soft) !important;
    color: var(--text-primary) !important;
}

.stButton > button, div[data-testid="stLinkButton"] a, div[data-testid="stFormSubmitButton"] > button {
    background-color: var(--btn-bg) !important;
    color: var(--text-primary) !important;
    border: 1.5px solid var(--card-border) !important;
    border-radius: 9px !important;
    font-weight: 700 !important;
    transition: all 0.15s ease;
}
.stButton > button p, div[data-testid="stLinkButton"] a p, div[data-testid="stFormSubmitButton"] > button p {
    color: var(--text-primary) !important;
}
.stButton > button:hover, div[data-testid="stLinkButton"] a:hover, div[data-testid="stFormSubmitButton"] > button:hover {
    background-color: var(--btn-hover-bg) !important;
    border-color: var(--accent-readable) !important;
    box-shadow: 0 4px 12px var(--accent-glow) !important;
}

div[data-testid="stRadio"] > div[role="radiogroup"] {
    display: flex;
    flex-wrap: nowrap;
    gap: 6px;
    background-color: var(--nav-bg) !important;
    border: 1.5px solid var(--card-border) !important;
    border-radius: 12px;
    padding: 5px;
    margin-bottom: 18px;
    backdrop-filter: blur(12px);
    overflow-x: auto;
    scrollbar-width: none;
}
div[data-testid="stRadio"] > div[role="radiogroup"]::-webkit-scrollbar {
    display: none;
}
div[data-testid="stRadio"] > div[role="radiogroup"] > label {
    background-color: transparent !important;
    border-radius: 8px !important;
    padding: 7px 15px !important;
    margin: 0 !important;
    cursor: pointer;
    border: none !important;
    white-space: nowrap;
    transition: all 0.15s ease-in-out;
}
div[data-testid="stRadio"] > div[role="radiogroup"] > label > div:first-child,
div[data-testid="stRadio"] > div[role="radiogroup"] > label > span:first-child,
div[data-testid="stRadio"] label > div:has(input[type="radio"]),
div[data-testid="stRadio"] div[data-baseweb="radio"] > div:first-child,
div[data-testid="stRadio"] input[type="radio"] {
    appearance: none !important;
    -moz-appearance: none !important;
    -webkit-appearance: none !important;
    display: none !important;
    opacity: 0 !important;
    width: 0 !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
    position: absolute !important;
    pointer-events: none !important;
}
div[data-testid="stRadio"] > div[role="radiogroup"] > label p {
    color: var(--text-secondary) !important;
    font-weight: 700 !important;
    font-size: 0.84rem !important;
    margin: 0 !important;
}
div[data-testid="stRadio"] > div[role="radiogroup"] > label[data-checked="true"],
div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) {
    background: var(--accent) !important;
    background-color: var(--accent) !important;
    box-shadow: 0 4px 14px var(--accent-glow) !important;
}
div[data-testid="stRadio"] > div[role="radiogroup"] > label[data-checked="true"] p,
div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) p {
    color: var(--on-accent-text) !important;
}

div[data-testid="stVerticalBlockBorderWrapper"],
div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div > div[data-testid="stVerticalBlock"]:has(.card-task-title),
div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlock"]:has(.card-task-title),
div[data-testid="stForm"],
div[data-testid="stExpander"] {
    background: var(--card-bg) !important;
    background-color: var(--card-bg) !important;
    border: 1.5px solid var(--card-border) !important;
    border-radius: 14px !important;
    box-shadow: 0 8px 24px var(--shadow-color) !important;
    backdrop-filter: blur(14px) !important;
}
div[data-testid="stExpander"] summary,
div[data-testid="stExpander"] summary p,
div[data-testid="stExpander"] summary svg {
    color: var(--text-primary) !important;
    fill: var(--text-primary) !important;
    font-weight: 700 !important;
}
div[data-testid="stVerticalBlockBorderWrapper"],
div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div > div[data-testid="stVerticalBlock"]:has(.card-task-title),
div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlock"]:has(.card-task-title) {
    padding: 16px 18px !important;
    margin-bottom: 16px !important;
    transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
}
div[data-testid="stVerticalBlockBorderWrapper"]:hover,
div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div > div[data-testid="stVerticalBlock"]:has(.card-task-title):hover,
div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlock"]:has(.card-task-title):hover {
    border-color: var(--accent-readable) !important;
    box-shadow: 0 10px 28px var(--accent-glow) !important;
}

div[data-testid="stDialog"] div[role="dialog"] {
    background-color: var(--popover-bg) !important;
    color: var(--text-primary) !important;
    border: 1.5px solid var(--card-border) !important;
}

div[data-testid="stDialog"] div[data-testid="stCaptionContainer"],
div[data-testid="stDialog"] div[data-testid="stCaptionContainer"] p { color: var(--text-secondary) !important; opacity: 1 !important; }
/* Newer Streamlit versions use different HTML for these widgets, so they need their own rules */
div[data-testid="stDialog"] section[role="dialog"] {
    background-color: var(--popover-bg) !important;
    color: var(--text-primary) !important;
    border: 1.5px solid var(--card-border) !important;
}
div[data-testid="stDialog"] section[role="dialog"] > button { color: var(--text-primary) !important; }
div[data-testid="stSelectbox"] div[role="group"],
div[data-testid="stTextInputRootElement"],
div[data-testid="stTextAreaRootElement"],
div[data-testid="stDateInputField"] {
    background-color: var(--input-bg) !important;
    color: var(--text-primary) !important;
    border-color: var(--input-border) !important;
}
div[data-testid="stSelectbox"] div[role="group"] input,
div[data-testid="stSelectbox"] div[role="group"] button,
div[data-testid="stTextInputRootElement"] input,
div[data-testid="stTextInputRootElement"] button,
div[data-testid="stTextAreaRootElement"] textarea,
div[data-testid="stDateInputField"] div,
div[data-testid="stDateInputField"] span,
div[data-testid="stDateInputField"] button {
    background-color: transparent !important;
    color: var(--text-primary) !important;
    caret-color: var(--text-primary) !important;
}
div[data-testid="stTextAreaRootElement"] textarea { border: none !important; }
div[data-testid="stTextAreaRootElement"] div { background-color: transparent !important; }
div[data-testid="stDialog"] button[aria-label="Close"] { color: var(--text-primary) !important; }
div[data-testid="stDateInputCalendar"] {
    background-color: var(--popover-bg) !important;
    border: 1.5px solid var(--card-border) !important;
}
/* The app hides Streamlit's page header, which also hid the month and arrows here */
div[data-testid="stDateInputCalendar"] header { visibility: visible !important; }
div[data-testid="stDateInputCalendar"] header button,
div[data-testid="stDateInputCalendar"] header button *,
div[data-testid="stDateInputCalendar"] th { color: var(--text-primary) !important; }
.stApp input::placeholder, .stApp textarea::placeholder,
div[data-testid="stDialog"] textarea::placeholder,
div[data-testid="stDialog"] input::placeholder { color: var(--text-muted) !important; opacity: 1; }
/* Streamlit only shows the copy button on hover, which phones don't have */
div[data-testid="stCode"] > div:has(button) { opacity: 1 !important; visibility: visible !important; }
div[data-testid="stCode"] button {
    opacity: 1 !important;
    transform: none !important;
    visibility: visible !important;
    background-color: var(--accent) !important;
    color: var(--on-accent-text) !important;
    border-radius: 6px !important;
}
div[data-testid="stCode"] button svg { color: var(--on-accent-text) !important; }
div[data-testid="stCode"] pre { background-color: var(--input-bg) !important; }
div[data-testid="stCode"] code { color: var(--text-primary) !important; }
div[data-testid="stMarkdownContainer"] a { color: var(--accent-readable) !important; }
div[data-testid="stSelectboxVirtualDropdown"] {
    background-color: var(--popover-bg) !important;
    color: var(--text-primary) !important;
}
div[data-testid="stSelectboxVirtualDropdown"] [role="option"] { color: var(--text-primary) !important; }
div[data-testid="stSelectboxVirtualDropdown"] [role="option"]:hover,
div[data-testid="stSelectboxVirtualDropdown"] [role="option"][data-focused="true"],
div[data-testid="stSelectboxVirtualDropdown"] [role="option"][aria-selected="true"] {
    background-color: var(--accent-soft) !important;
}
label[data-testid="stRadioOption"] {
    border-radius: 8px !important;
    padding: 7px 15px !important;
    margin: 0 !important;
    cursor: pointer;
    white-space: nowrap;
}
label[data-testid="stRadioOption"] > div > div:first-child:not([data-testid]) { display: none !important; }
label[data-testid="stRadioOption"] p {
    color: var(--text-secondary) !important;
    font-weight: 700 !important;
    font-size: 0.84rem !important;
    margin: 0 !important;
}
label[data-testid="stRadioOption"][data-selected="true"] {
    background-color: var(--accent) !important;
    box-shadow: 0 4px 14px var(--accent-glow) !important;
}
label[data-testid="stRadioOption"][data-selected="true"] p { color: var(--on-accent-text) !important; }

.header-brand-box {
    background: var(--card-bg);
    border: 1.5px solid var(--card-border);
    border-radius: 12px;
    padding: 9px 14px;
    margin-bottom: 6px;
    backdrop-filter: blur(12px);
    display: inline-block;
}

.app-title {
    font-size: 1.55rem;
    font-weight: 800;
    color: var(--text-primary) !important;
    letter-spacing: -0.03em;
    margin: 0;
}

.app-subtitle {
    font-size: 0.80rem;
    color: var(--text-muted) !important;
    font-weight: 600;
    margin-top: 3px;
}

.accent-text {
    color: var(--accent-readable) !important;
    font-weight: 800;
}

.beta-banner-box {
    background: rgba(245, 158, 11, 0.14);
    border: 1.5px solid rgba(245, 158, 11, 0.55);
    border-radius: 11px;
    padding: 10px 14px;
    margin-bottom: 10px;
}

.admin-workbench-box {
    background: rgba(99, 102, 241, 0.15);
    border: 1.5px solid rgba(99, 102, 241, 0.55);
    border-radius: 11px;
    padding: 10px 14px;
    margin-bottom: 10px;
}

.admin-hidden-box {
    background: rgba(239, 68, 68, 0.13);
    border: 1.5px solid rgba(239, 68, 68, 0.50);
    border-radius: 11px;
    padding: 9px 14px;
    margin-bottom: 10px;
}

.crash-alert-box {
    background: rgba(244, 63, 94, 0.16);
    border: 1.5px solid rgba(244, 63, 94, 0.65);
    border-radius: 11px;
    padding: 11px 14px;
    margin-bottom: 12px;
}

.release-banner-box {
    background: rgba(16, 185, 129, 0.15);
    border: 1.5px solid rgba(16, 185, 129, 0.55);
    border-radius: 11px;
    padding: 11px 14px;
    margin-bottom: 12px;
}

.msg-bubble-user {
    background: var(--card-bg);
    border: 1.5px solid var(--card-border);
    border-radius: 10px;
    padding: 9px 12px;
    margin-bottom: 6px;
}

.msg-bubble-admin {
    background: var(--accent-soft);
    border: 1.5px solid var(--accent-border);
    border-radius: 10px;
    padding: 9px 12px;
    margin-left: 18px;
    margin-bottom: 6px;
}

.card-task-title {
    font-size: 1.08rem;
    font-weight: 800;
    color: var(--text-primary) !important;
    margin-top: 6px;
}

.card-task-meta {
    color: var(--text-muted) !important;
    font-size: 0.78rem;
    font-weight: 600;
    margin-top: 1px;
    margin-bottom: 10px;
}

/* Toolbar: each button is as wide as its label, and extra buttons go on a new line */
.stApp div[data-testid="stHorizontalBlock"]:has(.st-key-top_add_btn):not(:has(.header-brand-box)) {
    flex-wrap: wrap !important;
    justify-content: flex-end;
    gap: 7px !important;
}
.stApp div[data-testid="stHorizontalBlock"]:has(.st-key-top_add_btn):not(:has(.header-brand-box)) > div[data-testid="stColumn"] {
    flex: 0 0 auto !important;
    width: auto !important;
    min-width: 0 !important;
}
.stApp div[data-testid="stHorizontalBlock"]:has(.st-key-top_add_btn):not(:has(.header-brand-box)) .stButton button {
    padding: 6px 13px !important;
    min-height: 36px !important;
    font-size: 0.84rem !important;
}
.stApp div[data-testid="stHorizontalBlock"]:has(.st-key-top_add_btn):not(:has(.header-brand-box)) .stButton button p { white-space: nowrap; font-size: inherit !important; }
@media (max-width: 640px) {
    .stApp div[data-testid="stHorizontalBlock"]:has(.st-key-top_add_btn):not(:has(.header-brand-box)) { justify-content: flex-start; }
}

/* Streamlit pulls text up by 1rem, which would cancel the space at the bottom of a card */
div[data-testid="stMarkdownContainer"]:has(.card-footer-row),
div[data-testid="stMarkdownContainer"]:has(.card-badge) { margin-bottom: 0 !important; }
div[data-testid="stColumn"]:has(.card-badge):not(:has(.card-task-title)) { align-self: center !important; }

.card-footer-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 8px;
    padding-top: 8px;
    border-top: 1px solid var(--card-border);
}

.card-due-text {
    font-size: 0.76rem;
    font-weight: 600;
    color: var(--text-secondary) !important;
}

.card-note-text {
    font-size: 0.74rem;
    color: var(--text-muted) !important;
    margin-top: 6px;
    line-height: 1.35;
}

.due-strip {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
    margin-bottom: 14px;
}

.due-stat {
    background: var(--card-bg);
    border: 1.5px solid var(--card-border);
    border-radius: 12px;
    padding: 10px 14px;
    color: var(--text-primary) !important;
}

.due-stat-num { font-size: 1.45rem; font-weight: 800; line-height: 1.2; }
.due-stat-label { font-size: 0.78rem; font-weight: 700; color: var(--text-secondary) !important; }
.due-stat-alert { border-color: #f43f5e; }

.plan-hero {
    background: var(--accent-soft);
    border: 1.5px solid var(--accent-border);
    border-radius: 14px;
    padding: 16px 20px;
    margin-bottom: 14px;
}
.plan-hero-title { font-size: 1.25rem; font-weight: 800; color: var(--text-primary) !important; }
.plan-hero-sub { font-size: 0.88rem; font-weight: 600; color: var(--text-secondary) !important; margin-top: 2px; }
.plan-bar { height: 8px; border-radius: 4px; background: var(--card-border); margin-top: 12px; overflow: hidden; }
.plan-bar-fill { height: 100%; border-radius: 4px; background: var(--accent-readable); }
div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div > div[data-testid="stVerticalBlock"]:has(.plan-day-head),
div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlock"]:has(.plan-day-head) {
    background: var(--card-bg) !important;
    border: 1.5px solid var(--card-border) !important;
    border-radius: 14px !important;
    padding: 14px 18px !important;
}
div[data-testid="stExpander"] details { border-color: var(--card-border) !important; }
.plan-day-head { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 4px 10px; }
.plan-day-name { font-size: 1.02rem; font-weight: 800; color: var(--text-primary) !important; }
.plan-day-sub, .plan-busy, .plan-slot-meta { font-size: 0.8rem; font-weight: 600; color: var(--text-muted) !important; }
.plan-slot-title { font-size: 0.95rem; font-weight: 700; color: var(--text-primary) !important; line-height: 1.35; }
.plan-slot-meta { margin-top: 4px; padding-bottom: 12px; line-height: 1.9; }
.plan-day-head, .plan-busy { padding-bottom: 6px; }
.plan-note {
    background: var(--card-bg);
    border: 1.5px solid var(--card-border);
    border-radius: 12px;
    padding: 12px 16px;
    margin-bottom: 14px;
    font-size: 0.85rem;
    color: var(--text-primary) !important;
}

.section-heading {
    font-weight: 800;
    font-size: 1.08rem;
    color: var(--text-primary) !important;
    background: var(--card-bg);
    border: 1.5px solid var(--card-border);
    border-radius: 10px;
    padding: 7px 12px;
    margin-bottom: 12px;
    display: inline-block;
}

.date-banner {
    background: var(--card-bg);
    border: 1.5px solid var(--accent-border);
    border-radius: 10px;
    padding: 9px 16px;
    font-size: 0.86rem;
    font-weight: 800;
    color: var(--text-primary) !important;
    text-align: center;
    margin-bottom: 14px;
    backdrop-filter: blur(10px);
    box-shadow: 0 2px 10px var(--shadow-color);
}

.announce-box {
    background: var(--accent-soft);
    border: 1.5px solid var(--accent-border);
    border-radius: 10px;
    padding: 10px 16px;
    font-size: 0.92rem;
    line-height: 1.45;
    color: var(--text-primary) !important;
    overflow-wrap: anywhere;
}
.announce-box b { margin-right: 6px; }
.announce-important { background: rgba(244, 63, 94, 0.18); border-color: #f43f5e; }
div[data-testid="stMarkdownContainer"]:has(.announce-box) { margin-bottom: 0 !important; }
/* The message takes the room; Dismiss is only as wide as its label */
.stApp div[data-testid="stHorizontalBlock"]:has(.announce-box) { flex-wrap: nowrap !important; gap: 8px !important; }
.stApp div[data-testid="stHorizontalBlock"]:has(.announce-box) > div[data-testid="stColumn"] { flex: 1 1 0 !important; min-width: 0 !important; }
.stApp div[data-testid="stHorizontalBlock"]:has(.announce-box) > div[data-testid="stColumn"]:last-child { flex: 0 0 auto !important; width: auto !important; }
.stApp div[data-testid="stHorizontalBlock"]:has(.announce-box) .stButton button { padding: 6px 13px !important; min-height: 38px !important; font-size: 0.84rem !important; }
.stApp div[data-testid="stHorizontalBlock"]:has(.announce-box) .stButton button p { white-space: nowrap; font-size: inherit !important; }

.shs-day-pill {
    background: var(--accent);
    color: var(--on-accent-text) !important;
    padding: 2px 10px;
    border-radius: 6px;
    font-size: 0.78rem;
    font-weight: 800;
    margin-left: 8px;
    display: inline-block;
}

.bell-row {
    background: var(--card-bg);
    border: 1.5px solid var(--card-border);
    border-radius: 12px;
    padding: 12px 16px;
    margin-bottom: 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px;
    backdrop-filter: blur(12px);
}

.bell-row-active {
    border: 2px solid var(--accent-readable) !important;
    box-shadow: 0 0 18px var(--accent-glow) !important;
    background: var(--accent-soft) !important;
}

.bell-period-badge {
    background: var(--slot-bg);
    color: var(--accent-readable) !important;
    border: 1.5px solid var(--accent-border);
    padding: 3px 9px;
    border-radius: 6px;
    font-size: 0.76rem;
    font-weight: 800;
    margin-right: 6px;
    display: inline-block;
}

.bell-live-tag {
    background: var(--accent);
    color: var(--on-accent-text) !important;
    padding: 2px 8px;
    border-radius: 5px;
    font-size: 0.70rem;
    font-weight: 800;
    letter-spacing: 0.04em;
    margin-left: 6px;
}

.prio-high { __PRIO_HIGH_CSS__ padding: 3px 10px; border-radius: 6px; font-size: 0.75rem; font-weight: 800; }
.prio-medium { __PRIO_MED_CSS__ padding: 3px 10px; border-radius: 6px; font-size: 0.75rem; font-weight: 800; }
.prio-low { __PRIO_LOW_CSS__ padding: 3px 10px; border-radius: 6px; font-size: 0.75rem; font-weight: 800; }

.ai-day-card {
    background: var(--card-bg);
    border: 1.5px solid var(--card-border);
    border-radius: 12px;
    padding: 16px;
    margin-bottom: 14px;
    backdrop-filter: blur(14px);
}

.ai-day-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1.5px solid var(--card-border);
    padding-bottom: 8px;
    margin-bottom: 10px;
    flex-wrap: wrap;
    gap: 6px;
}

.ai-day-title {
    color: var(--accent-readable) !important;
    font-size: 0.96rem;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}

.day-time-badge {
    background: var(--accent-soft);
    border: 1.5px solid var(--accent-border);
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 0.78rem;
    font-weight: 800;
    color: var(--text-primary) !important;
}

.time-max-cap { color: var(--text-muted) !important; font-weight: 600; }

.slot-badge {
    background: var(--slot-bg);
    color: var(--accent-readable) !important;
    border: 1.5px solid var(--accent-border);
    padding: 3px 8px;
    border-radius: 6px;
    font-family: monospace;
    font-size: 0.78rem;
    font-weight: 800;
}

.slot-title-text { color: var(--text-primary) !important; font-weight: 800; }
.slot-meta-text { color: var(--text-muted) !important; font-size: 0.78rem; font-weight: 600; }
.sched-item-text { color: var(--text-primary) !important; font-size: 0.83rem; font-weight: 600; }

.undo-toast-box {
    position: relative;
    background-color: var(--card-bg);
    border: 1.5px solid var(--accent-readable);
    border-radius: 8px;
    padding: 10px 14px;
    margin-bottom: 12px;
    display: flex;
    align-items: center;
    justify-content: space-between;
}

.recovery-card {
    background: var(--card-bg);
    border: 1.5px solid var(--card-border);
    border-radius: 10px;
    padding: 12px 16px;
    margin-bottom: 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
}

.update-card {
    background: var(--card-bg);
    border: 1.5px solid var(--accent-border);
    border-radius: 10px;
    padding: 12px 14px;
    margin-bottom: 10px;
}

.update-ver-badge {
    background: var(--accent);
    color: var(--on-accent-text) !important;
    padding: 2px 8px;
    border-radius: 5px;
    font-size: 0.72rem;
    font-weight: 800;
    letter-spacing: 0.03em;
    margin-right: 6px;
}

.update-beta-badge {
    background: #f59e0b;
    color: #0f172a !important;
    padding: 2px 8px;
    border-radius: 5px;
    font-size: 0.72rem;
    font-weight: 800;
    letter-spacing: 0.03em;
    margin-right: 6px;
}

.update-hidden-badge {
    background: #ef4444;
    color: #ffffff !important;
    padding: 2px 8px;
    border-radius: 5px;
    font-size: 0.72rem;
    font-weight: 800;
    letter-spacing: 0.03em;
    margin-right: 6px;
}

.update-old-badge {
    background: var(--accent-soft);
    color: var(--text-primary) !important;
    border: 1px solid var(--card-border);
    padding: 2px 8px;
    border-radius: 5px;
    font-size: 0.72rem;
    font-weight: 700;
    margin-right: 6px;
}

.tip-card {
    background: var(--accent-soft);
    border-left: 3.5px solid var(--accent-readable);
    border-radius: 6px;
    padding: 10px 12px;
    margin-bottom: 9px;
    font-size: 0.84rem;
    color: var(--text-primary) !important;
}

@media (max-width: 768px) {
    .main .block-container { padding-top: 0.5rem !important; padding-left: 0.45rem !important; padding-right: 0.45rem !important; }
    .app-title { font-size: 1.25rem !important; }
    .app-subtitle { font-size: 0.73rem !important; }
    div[data-testid="stHorizontalBlock"]:not(:has(.card-task-title, .stack-on-phone, .header-brand-box)) { flex-wrap: nowrap !important; gap: 4px !important; }
    div[data-testid="stHorizontalBlock"]:not(:has(.card-task-title, .stack-on-phone, .header-brand-box)) > div[data-testid="stColumn"] { min-width: 0 !important; }
    div[data-testid="stRadio"] > div[role="radiogroup"] { padding: 4px !important; gap: 4px !important; margin-bottom: 12px !important; }
    div[data-testid="stRadio"] > div[role="radiogroup"] > label { padding: 6px 10px !important; }
    div[data-testid="stRadio"] > div[role="radiogroup"] > label p { font-size: 0.75rem !important; }
    label[data-testid="stRadioOption"] { padding: 6px 10px !important; }
    /* The sign-in box uses the full width instead of the middle column */
    div[data-testid="stHorizontalBlock"]:has(.st-key-terminal_mode) > div[data-testid="stColumn"]:not(:has(.st-key-terminal_mode)) { display: none !important; }
    div[data-testid="stHorizontalBlock"]:has(.st-key-terminal_mode) > div[data-testid="stColumn"] { flex: 1 1 100% !important; width: 100% !important; }
    label[data-testid="stRadioOption"] p { font-size: 0.75rem !important; }
    div[data-testid="stVerticalBlockBorderWrapper"],
    div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div > div[data-testid="stVerticalBlock"]:has(.card-task-title),
    div[data-testid="stColumn"] div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlock"]:has(.card-task-title) {
        padding: 12px 13px !important;
        margin-bottom: 10px !important;
        border-radius: 12px !important;
    }
    .stButton button { padding: 4px 4px !important; font-size: 0.68rem !important; min-height: 31px !important; }
    .due-strip { gap: 6px; }
    .due-stat { padding: 7px 8px; }
    .due-stat-num { font-size: 1.15rem; }
    .due-stat-label { font-size: 0.68rem; }
    .ai-day-card { padding: 12px !important; margin-bottom: 10px !important; }
    .day-time-badge { font-size: 0.70rem; padding: 2px 7px; }
    .date-banner { padding: 7px 10px !important; font-size: 0.75rem !important; margin-bottom: 10px !important; }
}
</style>
"""


def build_theme_css(theme_cfg: Dict[str, Any]) -> str:
    cfg = {**DEFAULT_THEME_CONFIG, **(theme_cfg or {})}
    preset_name = cfg.get("preset", "Midnight Indigo (Default Dark)")
    preset_data = THEME_PRESETS.get(preset_name, THEME_PRESETS["Midnight Indigo (Default Dark)"])

    mode = cfg.get("mode", preset_data["mode"])
    is_light = (mode == "Light")

    accent = cfg.get("accent") or preset_data["accent"]
    ar, ag, ab = _hex_to_rgb(accent)
    accent_lum = _relative_luminance(accent)

    on_accent_text = "#0f172a" if accent_lum > 0.45 else "#ffffff"

    if is_light and accent_lum > 0.35:
        accent_readable = f"rgb({max(0, int(ar * 0.48))}, {max(0, int(ag * 0.48))}, {max(0, int(ab * 0.48))})"
    elif not is_light and accent_lum < 0.15:
        accent_readable = f"rgb({min(255, int(ar + 110))}, {min(255, int(ag + 110))}, {min(255, int(ab + 110))})"
    else:
        accent_readable = accent

    accent_soft = f"rgba({ar}, {ag}, {ab}, 0.18)"
    accent_border = f"rgba({ar}, {ag}, {ab}, {0.55 if is_light else 0.45})"
    accent_glow = f"rgba({ar}, {ag}, {ab}, {0.24 if is_light else 0.32})"

    card_alpha = max(0.55, min(0.98, int(cfg.get("card_opacity", 88)) / 100.0))
    overlay_alpha = max(0.0, min(0.88, int(cfg.get("overlay_opacity", 45)) / 100.0))

    if is_light:
        text_primary = "#0f172a"
        text_secondary = "#1e293b"
        text_muted = "#475569"
        card_bg = f"rgba(238, 242, 247, {max(0.85, card_alpha):.2f})"
        popover_bg = "#eef2f7"
        card_border = "rgba(30, 41, 59, 0.24)"
        nav_bg = "rgba(226, 232, 240, 0.94)"
        input_bg = "#f8fafc"
        input_border = "rgba(30, 41, 59, 0.32)"
        btn_bg = "#e2e8f0"
        btn_hover_bg = "#cbd5e1"
        slot_bg = f"rgba({ar}, {ag}, {ab}, 0.16)"
        overlay_rgb = "214, 223, 235"
        shadow_color = "rgba(15, 23, 42, 0.10)"
        prio_high_css = "background: #ffe4e6; color: #9f1239; border: 1.5px solid #fb7185;"
        prio_med_css = "background: #fef3c7; color: #92400e; border: 1.5px solid #f59e0b;"
        prio_low_css = "background: #d1fae5; color: #065f46; border: 1.5px solid #34d399;"
    else:
        text_primary = "#f8fafc"
        text_secondary = "#cbd5e1"
        text_muted = "#94a3b8"
        card_bg = f"rgba(15, 23, 42, {card_alpha:.2f})"
        popover_bg = "#0f172a"
        card_border = "rgba(255, 255, 255, 0.10)"
        nav_bg = f"rgba(15, 23, 42, {min(0.96, card_alpha + 0.05):.2f})"
        input_bg = "rgba(15, 23, 42, 0.90)"
        input_border = "rgba(255, 255, 255, 0.16)"
        btn_bg = "rgba(30, 41, 59, 0.85)"
        btn_hover_bg = "rgba(51, 65, 85, 0.95)"
        slot_bg = f"rgba({ar}, {ag}, {ab}, 0.22)"
        overlay_rgb = "7, 10, 18"
        shadow_color = "rgba(0, 0, 0, 0.45)"
        prio_high_css = "background: rgba(244, 63, 94, 0.16); color: #fb7185; border: 1px solid rgba(244, 63, 94, 0.38);"
        prio_med_css = "background: rgba(245, 158, 11, 0.16); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.38);"
        prio_low_css = "background: rgba(16, 185, 129, 0.16); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.38);"

    bg_type = cfg.get("bg_type", "preset")
    if bg_type == "solid":
        solid_c = cfg.get("solid_bg", "#070a12")
        if is_light and _relative_luminance(solid_c) > 0.93:
            solid_c = "#dfe6ef"
        bg_rule = f"background-color: {solid_c} !important; background-image: none !important;"
    elif bg_type == "gradient":
        g1 = cfg.get("grad_1", "#0f172a")
        g2 = cfg.get("grad_2", "#312e81")
        g3 = cfg.get("grad_3", "#070a12")
        angle = cfg.get("grad_angle", "135deg")
        stops = f"{g1}, {g2}, {g3}" if cfg.get("use_grad_3") else f"{g1}, {g2}"
        if angle == "radial":
            bg_rule = f"background-image: radial-gradient(circle at top left, {stops}) !important; background-attachment: fixed !important;"
        else:
            bg_rule = f"background-image: linear-gradient({angle}, {stops}) !important; background-attachment: fixed !important;"
    elif bg_type == "photo" and str(cfg.get("photo_source", "")).strip():
        p_src = str(cfg.get("photo_source")).strip().replace('"', "%22").replace("'", "%27")
        bg_rule = (
            f'background-image: linear-gradient(rgba({overlay_rgb}, {overlay_alpha:.2f}), rgba({overlay_rgb}, {overlay_alpha:.2f})), url("{p_src}") !important;'
            "background-size: cover !important;"
            "background-position: center center !important;"
            "background-attachment: fixed !important;"
            "background-repeat: no-repeat !important;"
        )
    else:
        bg_rule = preset_data["bg_css"].replace(";", " !important;")

    replacements = {
        "__TEXT_PRIMARY__": text_primary,
        "__TEXT_SECONDARY__": text_secondary,
        "__TEXT_MUTED__": text_muted,
        "__CARD_BG__": card_bg,
        "__POPOVER_BG__": popover_bg,
        "__CARD_BORDER__": card_border,
        "__NAV_BG__": nav_bg,
        "__INPUT_BG__": input_bg,
        "__INPUT_BORDER__": input_border,
        "__BTN_BG__": btn_bg,
        "__BTN_HOVER_BG__": btn_hover_bg,
        "__ACCENT__": accent,
        "__ACCENT_READABLE__": accent_readable,
        "__ON_ACCENT_TEXT__": on_accent_text,
        "__ACCENT_SOFT__": accent_soft,
        "__ACCENT_BORDER__": accent_border,
        "__ACCENT_GLOW__": accent_glow,
        "__SLOT_BG__": slot_bg,
        "__SHADOW_COLOR__": shadow_color,
        "__BG_RULE__": bg_rule,
        "__PRIO_HIGH_CSS__": prio_high_css,
        "__PRIO_MED_CSS__": prio_med_css,
        "__PRIO_LOW_CSS__": prio_low_css,
    }
    out = CSS_TEMPLATE
    for token, val in replacements.items():
        out = out.replace(token, val)
    return out


# -----------------------
# Application Constants
# -----------------------
DEFAULT_DOMAIN = "@simsburyschools.net"
STATUS_OPTIONS = ["Not Started", "In Progress", "Done"]
TYPE_OPTIONS = ["Homework", "Essay", "Presentation", "Test & Quizzes", "Other"]
PRIORITY_OPTIONS = ["Low", "Medium", "High"]
PRIORITY_SYSTEM_MODES = ["Low / Medium / High", "1 to 10 Scale (Slider)", "Both Systems"]
DAYS_OF_WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

SYSTEM_TITLES = {
    "__SYSTEM_COURSES__",
    "__SYSTEM_SCHEDULE__",
    "__SYSTEM_PRIO_CONFIG__",
    "__SYSTEM_MAX_WORK_CONFIG__",
    "__SYSTEM_COMPLETED_SLOTS__",
    "__SYSTEM_SEEN_UPDATES__",
    "__SYSTEM_SEEN_RELEASES__",
    "__SYSTEM_THEME_CONFIG__",
    "__SYSTEM_SHS_CONFIG__",
    "__SYSTEM_EVENTS__",
}


# -----------------------
# SHS Bell Schedule & Live 2-Month Grid Spreadsheet Calendar Engine
# -----------------------
def _load_shs_schedule():
    """Load widget-api/shs_schedule.py fresh each run, so an update never leaves an old copy in memory."""
    path = Path(__file__).parent / "widget-api" / "shs_schedule.py"
    spec = importlib.util.spec_from_file_location("shs_schedule", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Holidays, delays, and bell times live in this file, which the widget server uses too
shs_schedule = _load_shs_schedule()
SHS_DROPPED_PERIODS = shs_schedule.SHS_DROPPED_PERIODS
SHS_SCHEDULE_TYPES = shs_schedule.SHS_SCHEDULE_TYPES
build_shs_bell_blocks = shs_schedule.build_bell_blocks


@st.cache_data(ttl=300, show_spinner=False)
def fetch_live_shs_spreadsheet_map(sheet_url: str) -> Dict[str, Dict[str, str]]:
    return shs_schedule.fetch_sheet_map(sheet_url)


def get_default_shs_sheet_url() -> str:
    try:
        return str(st.secrets.get("SHS_CALENDAR_URL", "")).strip()
    except Exception:
        return ""


def get_shs_day_info(target_date: date, custom_sheet_url: str = "") -> Dict[str, str]:
    active_url = str(custom_sheet_url or "").strip() or get_default_shs_sheet_url()
    live_map = fetch_live_shs_spreadsheet_map(active_url) if active_url else None
    return shs_schedule.get_day_info(target_date, live_map)



# -----------------------
# Database Engine & Thread-Safe Background Worker
# -----------------------
def get_connection_url() -> str:
    url = ""
    if "postgres" in st.secrets and "url" in st.secrets["postgres"]:
        url = st.secrets["postgres"]["url"]
    elif "connections" in st.secrets and "neon" in st.secrets["connections"]:
        url = st.secrets["connections"]["neon"]["url"]
    elif "DATABASE_URL" in st.secrets:
        url = st.secrets["DATABASE_URL"]
    else:
        raise ValueError("Missing PostgreSQL database URL in secrets configuration.")
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


@st.cache_resource
def get_db_engine():
    return create_engine(get_connection_url(), pool_pre_ping=True, pool_size=5, max_overflow=10)


@st.cache_resource
def get_db_write_lock() -> threading.Lock:
    return threading.Lock()


engine = get_db_engine()
db_write_lock = get_db_write_lock()


def _run_bg_sql(worker_fn: Callable[..., None], *args: Any, **kwargs: Any) -> None:
    def _target():
        with db_write_lock:
            try:
                worker_fn(*args, **kwargs)
            except Exception:
                pass
    threading.Thread(target=_target, daemon=True).start()


@st.cache_resource
def init_db_once():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS assignments (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT,
                course TEXT,
                due_date TEXT,
                status TEXT,
                priority INTEGER,
                atype TEXT,
                eta TEXT,
                notes TEXT,
                created_at TEXT
            );
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS feedback (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                email TEXT NOT NULL,
                category TEXT NOT NULL,
                rating INTEGER,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                is_read_admin INTEGER DEFAULT 0,
                is_read_user INTEGER DEFAULT 1
            );
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS feedback_replies (
                id TEXT PRIMARY KEY,
                feedback_id TEXT NOT NULL,
                sender_email TEXT NOT NULL,
                is_admin INTEGER NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS feature_flags (
                feature_key TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                display_name TEXT,
                summary_txt TEXT
            );
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS feature_errors (
                id TEXT PRIMARY KEY,
                feature_key TEXT NOT NULL,
                feature_name TEXT NOT NULL,
                error_msg TEXT NOT NULL,
                traceback_txt TEXT,
                user_email TEXT,
                is_resolved INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS widget_links (
                device_id TEXT PRIMARY KEY,
                pair_code TEXT UNIQUE,
                user_id TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                linked_at TIMESTAMPTZ,
                last_seen TIMESTAMPTZ
            );
        """))
        # The widget server can't read Streamlit's secrets, so share the school calendar link here
        conn.execute(text("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);"))
        conn.execute(
            text("INSERT INTO app_settings (key, value) VALUES ('shs_calendar_url', :v) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"),
            {"v": get_default_shs_sheet_url()},
        )
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS announcements (
                id TEXT PRIMARY KEY,
                message TEXT NOT NULL,
                important BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                expires_at TIMESTAMPTZ
            );
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS announcement_dismissals (
                announcement_id TEXT NOT NULL REFERENCES announcements(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL,
                PRIMARY KEY (announcement_id, user_id)
            );
        """))

    for alter_sql in [
        "ALTER TABLE feedback ADD COLUMN IF NOT EXISTS is_read_admin INTEGER DEFAULT 0;",
        "ALTER TABLE feedback ADD COLUMN IF NOT EXISTS is_read_user INTEGER DEFAULT 1;",
        "ALTER TABLE feature_flags ADD COLUMN IF NOT EXISTS display_name TEXT;",
        "ALTER TABLE feature_flags ADD COLUMN IF NOT EXISTS summary_txt TEXT;",
    ]:
        try:
            with engine.begin() as conn:
                conn.execute(text(alter_sql))
        except Exception:
            pass
    return True


try:
    init_db_once()
except Exception as e:
    st.error(f"Database Connection Error: {e}")


# -----------------------
# Global Feature Flags, Visibility Guard & Error Alerting
# -----------------------
def get_all_registered_features(force_refresh: bool = False) -> Dict[str, Dict[str, str]]:
    if not force_refresh and "_all_registered_features" in st.session_state:
        return st.session_state["_all_registered_features"]

    merged: Dict[str, Dict[str, str]] = {k: dict(v) for k, v in FEATURE_REGISTRY.items()}
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT feature_key, status, display_name, summary_txt FROM feature_flags")
            ).mappings().all()
        for r in rows:
            fk = str(r["feature_key"])
            if fk not in merged and fk not in RETIRED_FEATURES and r.get("display_name"):
                merged[fk] = {
                    "name": str(r.get("display_name") or fk),
                    "version": CURRENT_APP_VERSION,
                    "default_status": str(r.get("status") or "beta"),
                    "location_hint": "Custom Feature Flag",
                    "beta_summary": str(r.get("summary_txt") or "Feature currently in testing."),
                    "release_summary": str(r.get("summary_txt") or f"{r.get('display_name') or fk} is now officially live!"),
                    "is_custom": "1",
                }
    except Exception:
        pass

    st.session_state["_all_registered_features"] = merged
    return merged


def get_global_feature_statuses(force_refresh: bool = False) -> Dict[str, str]:
    if not force_refresh and "_global_feature_statuses" in st.session_state:
        return st.session_state["_global_feature_statuses"]

    all_feats = get_all_registered_features(force_refresh=force_refresh)
    statuses: Dict[str, str] = {k: v.get("default_status", "released") for k, v in all_feats.items()}
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT feature_key, status FROM feature_flags")).mappings().all()
        db_map = {str(r["feature_key"]): str(r["status"]) for r in rows}
        missing = []
        for f_key, meta in all_feats.items():
            if f_key in db_map:
                statuses[f_key] = db_map[f_key]
            else:
                missing.append((f_key, meta.get("default_status", "released"), meta.get("name", f_key), meta.get("beta_summary", "")))
        if missing:
            now_iso = get_local_now().isoformat()
            with engine.begin() as conn:
                for fk, st_val, d_name, s_txt in missing:
                    conn.execute(
                        text("""
                            INSERT INTO feature_flags (feature_key, status, updated_at, display_name, summary_txt)
                            VALUES (:k, :s, :u, :dn, :st)
                            ON CONFLICT (feature_key) DO NOTHING
                        """),
                        {"k": fk, "s": st_val, "u": now_iso, "dn": d_name, "st": s_txt},
                    )
    except Exception:
        pass

    st.session_state["_global_feature_statuses"] = statuses
    return statuses


def is_feature_enabled_for_user(feature_key: str, email: str) -> bool:
    if is_admin_user(email):
        return True
    return get_global_feature_statuses().get(feature_key, "released") != "admin_only"


def is_feature_in_beta(feature_key: str) -> bool:
    return get_global_feature_statuses().get(feature_key, "released") == "beta"


def set_feature_status(
    feature_key: str,
    new_status: str,
    display_name: str = "",
    summary_txt: str = "",
) -> None:
    if new_status not in ("released", "beta", "admin_only"):
        return
    now_iso = get_local_now().isoformat()
    meta = get_all_registered_features().get(feature_key, {})
    d_name = display_name.strip() or meta.get("name", feature_key)
    s_txt = summary_txt.strip() or meta.get("beta_summary", "")
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO feature_flags (feature_key, status, updated_at, display_name, summary_txt)
                VALUES (:k, :s, :u, :dn, :st)
                ON CONFLICT (feature_key) DO UPDATE SET
                    status = EXCLUDED.status,
                    updated_at = EXCLUDED.updated_at,
                    display_name = COALESCE(NULLIF(EXCLUDED.display_name, ''), feature_flags.display_name),
                    summary_txt = COALESCE(NULLIF(EXCLUDED.summary_txt, ''), feature_flags.summary_txt);
            """),
            {"k": feature_key, "s": new_status, "u": now_iso, "dn": d_name, "st": s_txt},
        )
    st.session_state.pop("_global_feature_statuses", None)
    st.session_state.pop("_all_registered_features", None)


def delete_custom_feature_flag(feature_key: str) -> None:
    if feature_key in FEATURE_REGISTRY:
        return
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM feature_flags WHERE feature_key = :k"), {"k": feature_key})
    st.session_state.pop("_global_feature_statuses", None)
    st.session_state.pop("_all_registered_features", None)


def report_feature_error(feature_key: str, error_msg: str, traceback_txt: str, user_email: str) -> None:
    meta = get_all_registered_features().get(feature_key, {})
    f_name = meta.get("name", feature_key)
    now_iso = get_local_now().isoformat()
    try:
        with engine.begin() as conn:
            existing = conn.execute(
                text("SELECT id FROM feature_errors WHERE feature_key = :fk AND error_msg = :em AND is_resolved = 0 LIMIT 1"),
                {"fk": feature_key, "em": error_msg[:400]},
            ).fetchone()
            if existing:
                conn.execute(
                    text("UPDATE feature_errors SET created_at = :ca, user_email = :ue WHERE id = :id"),
                    {"ca": now_iso, "ue": user_email, "id": existing.id},
                )
            else:
                conn.execute(
                    text("""
                        INSERT INTO feature_errors (id, feature_key, feature_name, error_msg, traceback_txt, user_email, is_resolved, created_at)
                        VALUES (:id, :fk, :fn, :em, :tb, :ue, 0, :ca)
                    """),
                    {
                        "id": str(uuid.uuid4()),
                        "fk": feature_key,
                        "fn": f_name,
                        "em": error_msg[:400],
                        "tb": traceback_txt[:2500],
                        "ue": user_email,
                        "ca": now_iso,
                    },
                )
    except Exception:
        pass


def get_unresolved_feature_errors() -> List[Dict[str, Any]]:
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT * FROM feature_errors WHERE is_resolved = 0 ORDER BY created_at DESC LIMIT 20")
            ).mappings().all()
        return [dict(r) for r in rows]
    except Exception:
        return []


def resolve_feature_error(error_id: str) -> None:
    try:
        with engine.begin() as conn:
            conn.execute(text("UPDATE feature_errors SET is_resolved = 1 WHERE id = :id"), {"id": error_id})
    except Exception:
        pass


def render_feature_stage_header(feature_key: str, user_id: str, email: str) -> None:
    meta = get_all_registered_features().get(feature_key)
    if not meta:
        return
    status_val = get_global_feature_statuses().get(feature_key, "released")
    f_name = meta.get("name", feature_key)

    if is_admin_user(email):
        if status_val == "admin_only":
            st.markdown(
                f"<div class='admin-hidden-box'>"
                f"<div style='font-weight:800; font-size:0.84rem;'>🔒 Admin-Only Feature — {f_name}</div>"
                f"<div style='font-size:0.77rem;'>Currently completely removed for all other users. Change its stage anytime in <b>Releases</b>.</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
        elif status_val == "beta":
            st.markdown(
                f"<div class='admin-workbench-box'>"
                f"<div style='font-weight:800; font-size:0.84rem;'>🛠️ Admin View (Beta Active for Users) — {f_name}</div>"
                f"<div style='font-size:0.77rem;'>Regular users see the Beta Testing alert on this feature. Manage all release stages in <b>Releases</b>.</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
    else:
        if status_val == "beta":
            st.markdown(
                f"<div class='beta-banner-box'>"
                f"<div style='font-weight:800; font-size:0.86rem; margin-bottom:2px;'>🧪 Beta Feature (In Testing) — {f_name}</div>"
                f"<div style='font-size:0.79rem;'>This feature is currently in testing. Tell me if anything is wrong or buggy!</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            if st.button("💬 Report Beta Issue / Send Feedback", key=f"beta_fb_btn_{feature_key}", use_container_width=True):
                st.session_state["_open_feedback_prefill"] = f"Beta Issue: {f_name}"
                safe_rerun("app")


# -----------------------
# Helper Utilities
# -----------------------
def format_mins_to_hrs_mins(mins: int) -> str:
    if mins <= 0:
        return "0 mins"
    h, m = mins // 60, mins % 60
    if h == 0:
        return f"{m} mins"
    if m == 0:
        return f"{h} hr" if h == 1 else f"{h} hrs"
    return f"{h} hr {m} mins" if h == 1 else f"{h} hrs {m} mins"


def safe_html(value: Any) -> str:
    """Escape user-typed text so symbols like < and blank lines can't break a card's layout."""
    return html.escape(str(value or "")).replace("\r", "").replace("\n", "<br/>")


def get_course_colors(course_name: str, is_light: bool = False) -> Tuple[str, str, str]:
    """Background, text, and border colors for a course."""
    c = str(course_name or "GENERAL").strip().upper()
    if is_light:
        if any(k in c for k in ["MATH", "CALC", "STAT", "ALG", "GEO"]):
            bg, fg, border = "#e0e7ff", "#312e81", "#6366f1"
        elif any(k in c for k in ["SCI", "BIO", "CHEM", "PHYS", "ENV"]):
            bg, fg, border = "#d1fae5", "#064e3b", "#10b981"
        elif any(k in c for k in ["ENG", "LIT", "WRIT", "READ"]):
            bg, fg, border = "#ffe4e6", "#881337", "#f43f5e"
        elif any(k in c for k in ["HIST", "CIV", "GOV", "SOC", "APUSH"]):
            bg, fg, border = "#fef3c7", "#78350f", "#f59e0b"
        elif any(k in c for k in ["SPAN", "ESP", "FRENCH", "LANG", "LATIN"]):
            bg, fg, border = "#f3e8ff", "#581c87", "#a855f7"
        elif c in ("OTHER", "STUDY HALL", "FREE / UNASSIGNED", "CONNECT") or c.startswith("PERIOD "):
            bg, fg, border = "#e2e8f0", "#1e293b", "#64748b"
        else:
            bg, fg, border = "#e0f2fe", "#0c4a6e", "#0284c7"
    else:
        if any(k in c for k in ["MATH", "CALC", "STAT", "ALG", "GEO"]):
            bg, fg, border = "#1e1b4b", "#a5b4fc", "#4338ca"
        elif any(k in c for k in ["SCI", "BIO", "CHEM", "PHYS", "ENV"]):
            bg, fg, border = "#064e3b", "#6ee7b7", "#059669"
        elif any(k in c for k in ["ENG", "LIT", "WRIT", "READ"]):
            bg, fg, border = "#881337", "#fda4af", "#e11d48"
        elif any(k in c for k in ["HIST", "CIV", "GOV", "SOC", "APUSH"]):
            bg, fg, border = "#78350f", "#fcd34d", "#d97706"
        elif any(k in c for k in ["SPAN", "ESP", "FRENCH", "LANG", "LATIN"]):
            bg, fg, border = "#581c87", "#e9d5ff", "#9333ea"
        elif c in ("OTHER", "STUDY HALL", "FREE / UNASSIGNED", "CONNECT") or c.startswith("PERIOD "):
            bg, fg, border = "#1e293b", "#e2e8f0", "#475569"
        else:
            bg, fg, border = "#0c4a6e", "#7dd3fc", "#0284c7"
    return bg, fg, border


def get_course_badge_html(course_name: str, is_light: bool = False) -> str:
    c = str(course_name or "GENERAL").strip().upper()
    bg, fg, border = get_course_colors(c, is_light)
    return (
        f"<span style='background-color:{bg}; color:{fg} !important; border:1.5px solid {border}; "
        f"padding:3px 9px; border-radius:6px; font-weight:800; font-size:0.73rem; letter-spacing:0.03em; "
        f"font-family:inherit; display:inline-block;'>{safe_html(c)}</span>"
    )


def priority_to_label(val: Any) -> str:
    if pd.isna(val) or val is None:
        return "Medium"
    if isinstance(val, (int, float)):
        v = int(val)
        return "Low" if v <= 3 else ("Medium" if v <= 7 else "High")
    s = str(val).strip().title()
    if s in PRIORITY_OPTIONS:
        return s
    return priority_to_label(int(s)) if s.isdigit() else "Medium"


def priority_to_int(label_or_val: Any) -> int:
    if isinstance(label_or_val, (int, float)):
        return max(1, min(10, int(label_or_val)))
    return {"Low": 2, "Medium": 5, "High": 9}.get(str(label_or_val).strip().title(), 5)


def format_priority_display(val: Any, mode: str) -> str:
    p_num = priority_to_int(val)
    p_label = priority_to_label(p_num)
    if mode == "1 to 10 Scale (Slider)":
        return f"{p_num}/10"
    if mode == "Both Systems":
        return f"{p_label} ({p_num}/10)"
    return p_label


def parse_eta_to_mins(eta_raw: Any) -> int:
    if not eta_raw or pd.isna(eta_raw):
        return 30
    s = str(eta_raw).lower().strip()
    # For a range such as "30-45 mins", plan with the first number.
    s = re.sub(r"(\d*\.?\d+)\s*(?:-|–|to)\s*\d*\.?\d+", r"\1", s)
    hours = re.search(r"(\d*\.?\d+)\s*-?\s*(?:hours?|hrs?|h)(?![a-z])", s)
    minutes = re.search(r"(\d+)\s*-?\s*(?:minutes?|mins?|m)(?![a-z])", s)
    if hours:
        return max(15, round(float(hours.group(1)) * 60) + (int(minutes.group(1)) if minutes else 0))
    first_num = minutes or re.search(r"(\d+)", s)
    return max(10, int(first_num.group(1))) if first_num else 30


def is_study_task(atype: str, title: str, notes: str) -> bool:
    content = f"{atype} {title} {notes}".lower()
    return any(kw in content for kw in ["study", "studying", "review", "prep", "prepping", "practice", "flashcard", "quiz", "test", "exam"])


def is_daily_recurring_task(eta_raw: Any, title: str, notes: str) -> bool:
    content = f"{str(eta_raw)} {title} {notes}".lower()
    return any(kw in content for kw in ["/day", "per day", "a day", "daily", "every day", "each day", "per-day", "/ d"])


def format_study_display_title(raw_title: str) -> str:
    t_lower = raw_title.lower()
    return raw_title if any(w in t_lower for w in ["study", "review", "prep", "practice", "flashcard"]) else f"Study for {raw_title}"


def encode_uploaded_photo_to_data_uri(uploaded_file: Any) -> str:
    raw_bytes = uploaded_file.getvalue()
    if HAS_PIL:
        try:
            img = Image.open(io.BytesIO(raw_bytes))
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            if max(img.size) > 1280:
                img.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=72, optimize=True)
            return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
        except Exception:
            pass
    mime = getattr(uploaded_file, "type", "image/jpeg") or "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(raw_bytes).decode('ascii')}"


def _cfg_uuid(prefix: str, user_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{prefix}_{user_id}"))


def _pack_notes(notes_text: str, prev_status: str) -> str:
    return json.dumps({"text": notes_text, "prev_status": prev_status})


def _unpack_notes(raw_notes: Any) -> Tuple[str, str]:
    if not raw_notes or pd.isna(raw_notes):
        return ("", "Not Started")
    try:
        data = json.loads(str(raw_notes))
        if isinstance(data, dict):
            return (data.get("text", ""), data.get("prev_status", "Not Started"))
    except Exception:
        pass
    return (str(raw_notes), "Not Started")


def _hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


# -----------------------
# Single-Query Hydration & Background DB Writers
# -----------------------
def clear_all_session_caches():
    for k in [
        "df_cached", "cfg_courses", "cfg_schedule", "cfg_prio_mode",
        "cfg_max_work", "cfg_completed_slots", "cfg_completed_slots_date",
        "cfg_seen_updates", "cfg_seen_releases", "cfg_theme", "cfg_shs", "cfg_events",
        "_ai_plan_result", "_undo_slot_state", "_hydrated_uid",
        "_pending_edit_aid", "_pending_event", "_global_feature_statuses",
        "_all_registered_features", "_open_feedback_prefill", "_widget_script", "_companion_link", "_phone_link_to_copy", "_phone_suggestion_hidden", "_dismissed_announcements",
    ]:
        st.session_state.pop(k, None)


def _db_purge_ids_worker(user_id: str, expired_ids: List[str]) -> None:
    if not expired_ids:
        return
    sql = text("DELETE FROM assignments WHERE user_id = :uid AND id = :id")
    with engine.begin() as conn:
        for aid in expired_ids:
            conn.execute(sql, {"uid": user_id, "id": aid})


def _db_upsert_config_worker(cfg_id: str, user_id: str, sys_title: str, notes_payload: str, created_at: str) -> None:
    sql = text("""
        INSERT INTO assignments (id, user_id, title, course, due_date, status, priority, atype, eta, notes, created_at)
        VALUES (:id, :user_id, :title, 'CONFIG', '', 'Not Started', 0, 'Other', '', :notes, :created_at)
        ON CONFLICT (id) DO UPDATE SET notes = EXCLUDED.notes, user_id = EXCLUDED.user_id;
    """)
    with engine.begin() as conn:
        conn.execute(sql, {"id": cfg_id, "user_id": user_id, "title": sys_title, "notes": notes_payload, "created_at": created_at})


def _db_upsert_assignments_worker(db_rows: List[Dict[str, Any]]) -> None:
    if not db_rows:
        return
    sql = text("""
        INSERT INTO assignments (id, user_id, title, course, due_date, status, priority, atype, eta, notes, created_at)
        VALUES (:id, :user_id, :title, :course, :due_date, :status, :priority, :atype, :eta, :notes, :created_at)
        ON CONFLICT (id) DO UPDATE SET
            user_id = EXCLUDED.user_id, title = EXCLUDED.title, course = EXCLUDED.course,
            due_date = EXCLUDED.due_date, status = EXCLUDED.status, priority = EXCLUDED.priority,
            atype = EXCLUDED.atype, eta = EXCLUDED.eta, notes = EXCLUDED.notes, created_at = EXCLUDED.created_at;
    """)
    with engine.begin() as conn:
        for row in db_rows:
            conn.execute(sql, row)


def _db_delete_assignment_worker(assignment_id: str) -> None:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM assignments WHERE id = :id"), {"id": assignment_id})


def hydrate_user_session(user_id: str, force: bool = False) -> None:
    if not force and st.session_state.get("_hydrated_uid") == user_id:
        return

    today_iso = get_local_now().date().isoformat()
    with engine.connect() as conn:
        raw_rows = conn.execute(text("SELECT * FROM assignments WHERE user_id = :uid"), {"uid": user_id}).mappings().all()

    courses: List[str] = []
    schedule: List[Dict[str, Any]] = []
    events: List[Dict[str, Any]] = []
    prio_mode: Optional[str] = None
    max_work: Dict[str, int] = {d: 60 for d in DAYS_OF_WEEK}
    completed_slots: Dict[str, Dict[str, Any]] = {}
    seen_updates_ver: str = ""
    seen_releases: List[str] = []
    theme_cfg: Dict[str, Any] = dict(DEFAULT_THEME_CONFIG)
    shs_cfg: Dict[str, Any] = {
        "lunches": {"A": "L2", "B": "L2", "C": "L2", "D": "L2", "X": "L2"},
        "periods": {str(i): "" for i in range(1, 9)},
        "study_rooms": {"A": "", "B": "", "C": "", "D": "", "X": ""},
        "sheet_url": "",
    }

    assignment_rows: List[Dict[str, Any]] = []
    expired_done_ids: List[str] = []

    for r in raw_rows:
        r_title = str(r.get("title") or "")
        r_notes = r.get("notes")

        if r_title == "__SYSTEM_COURSES__":
            try:
                parsed = json.loads(str(r_notes or "[]"))
                if isinstance(parsed, list):
                    courses = parsed
            except Exception:
                pass
        elif r_title == "__SYSTEM_SCHEDULE__":
            try:
                parsed = json.loads(str(r_notes or "[]"))
                if isinstance(parsed, list):
                    schedule = parsed
            except Exception:
                pass
        elif r_title == "__SYSTEM_EVENTS__":
            try:
                parsed = json.loads(str(r_notes or "[]"))
                if isinstance(parsed, list):
                    events = [ev for ev in parsed if isinstance(ev, dict) and ev.get("id") and parse_date_iso_or_empty(ev.get("date"))]
            except Exception:
                pass
        elif r_title == "__SYSTEM_PRIO_CONFIG__":
            val = str(r_notes or "").strip()
            if val in PRIORITY_SYSTEM_MODES:
                prio_mode = val
        elif r_title == "__SYSTEM_MAX_WORK_CONFIG__":
            try:
                parsed = json.loads(str(r_notes or "{}"))
                if isinstance(parsed, dict):
                    for d in DAYS_OF_WEEK:
                        if d in parsed and isinstance(parsed[d], int):
                            max_work[d] = parsed[d]
            except Exception:
                pass
        elif r_title == "__SYSTEM_COMPLETED_SLOTS__":
            try:
                parsed = json.loads(str(r_notes or "{}"))
                if isinstance(parsed, dict) and isinstance(parsed.get(today_iso), dict):
                    completed_slots = parsed[today_iso]
            except Exception:
                pass
        elif r_title == "__SYSTEM_SEEN_UPDATES__":
            seen_updates_ver = str(r_notes or "").strip()
        elif r_title == "__SYSTEM_SEEN_RELEASES__":
            try:
                parsed = json.loads(str(r_notes or "[]"))
                if isinstance(parsed, list):
                    seen_releases = [str(x) for x in parsed]
            except Exception:
                pass
        elif r_title == "__SYSTEM_THEME_CONFIG__":
            try:
                parsed = json.loads(str(r_notes or "{}"))
                if isinstance(parsed, dict):
                    theme_cfg.update(parsed)
            except Exception:
                pass
        elif r_title == "__SYSTEM_SHS_CONFIG__":
            try:
                parsed = json.loads(str(r_notes or "{}"))
                if isinstance(parsed, dict):
                    if "lunch" in parsed and "lunches" not in parsed:
                        old_l = parsed["lunch"] if parsed["lunch"] in ("L1", "L2", "L3") else "L2"
                        shs_cfg["lunches"] = {k: old_l for k in ("A", "B", "C", "D", "X")}
                    shs_cfg.update(parsed)
            except Exception:
                pass
        elif r_title not in SYSTEM_TITLES:
            status_val = str(r.get("status") or "Not Started")
            due_val = str(r.get("due_date") or "")
            aid_val = str(r.get("id"))
            if status_val == "Done" and due_val and due_val < today_iso:
                expired_done_ids.append(aid_val)
                continue
            n_text, prev_st = _unpack_notes(r_notes)
            assignment_rows.append({
                "id": aid_val, "user_id": str(r.get("user_id")), "title": r_title,
                "course": str(r.get("course") or "GENERAL").strip().upper(),
                "due_date": due_val, "status": status_val,
                "priority": priority_to_int(r.get("priority")),
                "atype": str(r.get("atype") or "Homework"),
                "eta": str(r.get("eta") or ""),
                "created_at": str(r.get("created_at") or ""),
                "notes": n_text, "prev_status": prev_st,
            })

    if expired_done_ids:
        _run_bg_sql(_db_purge_ids_worker, user_id, expired_done_ids)

    cols = ["id", "user_id", "title", "course", "due_date", "status", "priority", "atype", "eta", "created_at", "notes", "prev_status"]
    st.session_state["df_cached"] = pd.DataFrame(assignment_rows) if assignment_rows else pd.DataFrame(columns=cols)
    st.session_state["cfg_courses"] = courses
    st.session_state["cfg_schedule"] = schedule
    st.session_state["cfg_events"] = events
    st.session_state["cfg_prio_mode"] = prio_mode
    st.session_state["cfg_max_work"] = max_work
    st.session_state["cfg_completed_slots"] = completed_slots
    st.session_state["cfg_completed_slots_date"] = today_iso
    st.session_state["cfg_seen_updates"] = seen_updates_ver
    st.session_state["cfg_seen_releases"] = seen_releases
    st.session_state["cfg_theme"] = theme_cfg
    st.session_state["cfg_shs"] = shs_cfg
    st.session_state["_hydrated_uid"] = user_id


# -----------------------
# Instant In-Memory Getters & Optimistic Writers
# -----------------------
def get_courses_cached(user_id: str) -> List[str]:
    hydrate_user_session(user_id)
    return st.session_state.get("cfg_courses", [])


def _write_courses_file(user_id: str, courses: List[str]) -> None:
    st.session_state["cfg_courses"] = courses
    _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_courses_config", user_id), user_id, "__SYSTEM_COURSES__", json.dumps(courses), get_local_now().isoformat())


def get_schedule_cached(user_id: str) -> List[Dict[str, Any]]:
    hydrate_user_session(user_id)
    return st.session_state.get("cfg_schedule", [])


def _write_schedule_file(user_id: str, schedule: List[Dict[str, Any]]) -> None:
    st.session_state["cfg_schedule"] = schedule
    st.session_state.pop("_ai_plan_result", None)
    _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_schedule_config", user_id), user_id, "__SYSTEM_SCHEDULE__", json.dumps(schedule), get_local_now().isoformat())


def get_events_cached(user_id: str) -> List[Dict[str, Any]]:
    hydrate_user_session(user_id)
    return st.session_state.get("cfg_events", [])


def change_event(user_id: str, event_id: str, event: Optional[Dict[str, Any]]) -> None:
    """Adds or edits one event, or deletes it when event is None.

    Starts from what's saved right now, since the phone version may have changed the list after this page loaded.
    """
    row_id = _cfg_uuid("user_events_config", user_id)
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO assignments (id, user_id, title, course, due_date, status, priority, atype, eta, notes, created_at)
                VALUES (:id, :uid, '__SYSTEM_EVENTS__', 'CONFIG', '', 'Not Started', 0, 'Other', '', '[]', :now)
                ON CONFLICT (id) DO NOTHING
            """),
            {"id": row_id, "uid": user_id, "now": get_local_now().isoformat()},
        )
        raw = conn.execute(text("SELECT notes FROM assignments WHERE id = :id FOR UPDATE"), {"id": row_id}).scalar()
        try:
            saved = json.loads(raw or "[]")
        except ValueError:
            saved = []
        events = [ev for ev in saved if isinstance(ev, dict) and ev.get("id") and parse_date_iso_or_empty(ev.get("date"))] if isinstance(saved, list) else []
        if event is None:
            events = [ev for ev in events if ev["id"] != event_id]
        elif any(ev["id"] == event_id for ev in events):
            events = [event if ev["id"] == event_id else ev for ev in events]
        else:
            events.append(event)
        conn.execute(text("UPDATE assignments SET notes = :n WHERE id = :id"), {"n": json.dumps(events), "id": row_id})
    st.session_state["cfg_events"] = events


def get_prio_cached(user_id: str) -> Optional[str]:
    hydrate_user_session(user_id)
    return st.session_state.get("cfg_prio_mode")


def _write_prio_config(user_id: str, mode: str) -> None:
    if mode in PRIORITY_SYSTEM_MODES:
        st.session_state["cfg_prio_mode"] = mode
        _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_prio_config", user_id), user_id, "__SYSTEM_PRIO_CONFIG__", mode, get_local_now().isoformat())


def get_seen_updates_cached(user_id: str) -> str:
    hydrate_user_session(user_id)
    return st.session_state.get("cfg_seen_updates", "")


def _write_seen_updates(user_id: str, version_str: str) -> None:
    st.session_state["cfg_seen_updates"] = version_str
    _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_seen_updates_config", user_id), user_id, "__SYSTEM_SEEN_UPDATES__", version_str, get_local_now().isoformat())


def get_seen_releases_cached(user_id: str) -> List[str]:
    hydrate_user_session(user_id)
    return st.session_state.get("cfg_seen_releases", [])


def _write_seen_releases(user_id: str, release_keys: List[str]) -> None:
    cleaned = list(dict.fromkeys([str(k) for k in release_keys if str(k)]))
    st.session_state["cfg_seen_releases"] = cleaned
    _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_seen_releases_config", user_id), user_id, "__SYSTEM_SEEN_RELEASES__", json.dumps(cleaned), get_local_now().isoformat())


def get_theme_cached(user_id: str) -> Dict[str, Any]:
    hydrate_user_session(user_id)
    return st.session_state.get("cfg_theme", dict(DEFAULT_THEME_CONFIG))


def _write_theme_config(user_id: str, theme_cfg: Dict[str, Any]) -> None:
    st.session_state["cfg_theme"] = theme_cfg
    _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_theme_config", user_id), user_id, "__SYSTEM_THEME_CONFIG__", json.dumps(theme_cfg), get_local_now().isoformat())


def get_shs_cached(user_id: str) -> Dict[str, Any]:
    hydrate_user_session(user_id)
    default_lunches = {"A": "L2", "B": "L2", "C": "L2", "D": "L2", "X": "L2"}
    default_rooms = {"A": "", "B": "", "C": "", "D": "", "X": ""}
    cfg = st.session_state.get(
        "cfg_shs",
        {
            "lunches": dict(default_lunches),
            "periods": {str(i): "" for i in range(1, 9)},
            "study_rooms": dict(default_rooms),
            "sheet_url": "",
        },
    )
    if "lunches" not in cfg:
        old_l = cfg.get("lunch", "L2")
        cfg["lunches"] = {k: old_l for k in ("A", "B", "C", "D", "X")}
    if "study_rooms" not in cfg:
        cfg["study_rooms"] = dict(default_rooms)
    if "sheet_url" not in cfg:
        cfg["sheet_url"] = ""
    return cfg


def _write_shs_config(user_id: str, shs_cfg: Dict[str, Any]) -> None:
    st.session_state["cfg_shs"] = shs_cfg
    _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_shs_config", user_id), user_id, "__SYSTEM_SHS_CONFIG__", json.dumps(shs_cfg), get_local_now().isoformat())


def get_max_work_cached(user_id: str) -> Dict[str, int]:
    hydrate_user_session(user_id)
    return st.session_state.get("cfg_max_work", {d: 60 for d in DAYS_OF_WEEK})


def _write_max_work_config(user_id: str, max_mins_dict: Dict[str, int]) -> None:
    st.session_state["cfg_max_work"] = max_mins_dict
    st.session_state.pop("_ai_plan_result", None)
    _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_max_work_config", user_id), user_id, "__SYSTEM_MAX_WORK_CONFIG__", json.dumps(max_mins_dict), get_local_now().isoformat())


def get_completed_slots_cached(user_id: str) -> Dict[str, Dict[str, Any]]:
    hydrate_user_session(user_id)
    today_str = get_local_now().date().isoformat()
    if st.session_state.get("cfg_completed_slots_date") != today_str:
        st.session_state["cfg_completed_slots"] = {}
        st.session_state["cfg_completed_slots_date"] = today_str
    return st.session_state.get("cfg_completed_slots", {})


def _write_completed_slots(user_id: str, today_slots: Dict[str, Dict[str, Any]]) -> None:
    today_str = get_local_now().date().isoformat()
    st.session_state["cfg_completed_slots"] = today_slots
    st.session_state["cfg_completed_slots_date"] = today_str
    _run_bg_sql(_db_upsert_config_worker, _cfg_uuid("user_completed_slots_config", user_id), user_id, "__SYSTEM_COMPLETED_SLOTS__", json.dumps({today_str: today_slots}), get_local_now().isoformat())


def get_assignments_cached(user_id: str) -> pd.DataFrame:
    hydrate_user_session(user_id)
    return st.session_state["df_cached"]


def upsert_assignments(rows_to_upsert: List[Dict[str, Any]]) -> None:
    if not rows_to_upsert:
        return
    normalized_rows, db_payloads = [], []
    for row in rows_to_upsert:
        n_text = str(row.get("notes", "")).strip()
        prev_st = str(row.get("prev_status", "Not Started"))
        clean_row = {
            "id": str(row.get("id")), "user_id": str(row.get("user_id")),
            "title": str(row.get("title", "")).strip() or "Untitled Assignment",
            "course": str(row.get("course", "GENERAL")).strip().upper(),
            "due_date": str(row.get("due_date") or ""),
            "status": str(row.get("status", "Not Started")),
            "priority": priority_to_int(row.get("priority")),
            "atype": str(row.get("atype", "Homework")),
            "eta": str(row.get("eta", "")).strip(),
            "notes": n_text,
            "created_at": str(row.get("created_at") or get_local_now().isoformat()),
            "prev_status": prev_st,
        }
        normalized_rows.append(clean_row)
        db_payloads.append({**clean_row, "notes": _pack_notes(n_text, prev_st)})

    if "df_cached" in st.session_state:
        df = st.session_state["df_cached"]
        for c_row in normalized_rows:
            if df.empty:
                df = pd.DataFrame([c_row])
            elif (df["id"] == c_row["id"]).any():
                idx = df.index[df["id"] == c_row["id"]][0]
                for col, val in c_row.items():
                    df.at[idx, col] = val
            else:
                df = pd.concat([df, pd.DataFrame([c_row])], ignore_index=True)
        st.session_state["df_cached"] = df

    st.session_state.pop("_ai_plan_result", None)
    _run_bg_sql(_db_upsert_assignments_worker, db_payloads)


def delete_assignment(assignment_id: str) -> None:
    if "df_cached" in st.session_state and not st.session_state["df_cached"].empty:
        df = st.session_state["df_cached"]
        st.session_state["df_cached"] = df[df["id"] != assignment_id].reset_index(drop=True)
    st.session_state.pop("_ai_plan_result", None)
    _run_bg_sql(_db_delete_assignment_worker, assignment_id)


def restore_single_assignment(row_dict: Dict[str, Any]):
    aid = str(row_dict.get("id"))
    prev_st = row_dict.get("prev_status") or "In Progress"
    if prev_st == "Done":
        prev_st = "In Progress"
    row_dict["status"] = prev_st
    upsert_assignments([row_dict])
    for key in list(st.session_state.keys()):
        if aid in key:
            if "chk_done" in key:
                st.session_state[key] = False
            elif "status_sel" in key:
                st.session_state[key] = prev_st


def sync_card_widgets(aid: str, status: str) -> None:
    """Make any card already on screen show the status that was just saved for it."""
    for key in list(st.session_state.keys()):
        if str(key).endswith(f"chk_done_{aid}"):
            st.session_state[key] = (status == "Done")
        elif str(key).endswith(f"status_sel_{aid}"):
            st.session_state[key] = status


# -----------------------
# Authentication & Two-Way Feedback Messaging System
# -----------------------
def sign_up_user(email: str, password: str) -> Dict[str, Any]:
    email_clean = email.lower().strip()
    user_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, email_clean))
    with engine.begin() as conn:
        if conn.execute(text("SELECT id FROM users WHERE email = :email"), {"email": email_clean}).fetchone():
            return {"error": "User with this email already exists."}
        conn.execute(
            text("INSERT INTO users (id, email, password_hash, created_at) VALUES (:id, :email, :password_hash, :created_at)"),
            {"id": user_id, "email": email_clean, "password_hash": _hash_pw(password.strip()), "created_at": get_local_now().isoformat()},
        )
    return {"data": {"id": user_id, "email": email_clean}}


def sign_in_user(email: str, password: str) -> Dict[str, Any]:
    email_clean = email.lower().strip()
    with engine.connect() as conn:
        row = conn.execute(text("SELECT id, email, password_hash FROM users WHERE email = :email"), {"email": email_clean}).fetchone()
        if not row or row.password_hash != _hash_pw(password.strip()):
            return {"error": "Invalid email or password."}
        return {"data": {"id": row.id, "email": row.email}}


def sign_out_user() -> None:
    clear_all_session_caches()
    st.session_state.pop("user", None)
    safe_rerun("app")


def submit_user_feedback(user_id: str, email: str, category: str, rating: int, message: str) -> bool:
    msg_clean = str(message or "").strip()
    if not msg_clean:
        return False
    fb_id = str(uuid.uuid4())
    now_iso = get_local_now().isoformat()
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO feedback (id, user_id, email, category, rating, message, created_at, is_read_admin, is_read_user)
                VALUES (:id, :uid, :em, :cat, :rat, :msg, :ca, 0, 1)
            """),
            {
                "id": fb_id,
                "uid": user_id,
                "em": email,
                "cat": category,
                "rat": int(rating),
                "msg": msg_clean,
                "ca": now_iso,
            },
        )
    return True


def post_feedback_reply(feedback_id: str, sender_email: str, message: str) -> bool:
    msg_clean = str(message or "").strip()
    if not msg_clean:
        return False
    admin_flag = 1 if is_admin_user(sender_email) else 0
    now_iso = get_local_now().isoformat()
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO feedback_replies (id, feedback_id, sender_email, is_admin, message, created_at)
                VALUES (:id, :fid, :se, :ia, :msg, :ca)
            """),
            {
                "id": str(uuid.uuid4()),
                "fid": feedback_id,
                "se": sender_email,
                "ia": admin_flag,
                "msg": msg_clean,
                "ca": now_iso,
            },
        )
        if admin_flag:
            conn.execute(
                text("UPDATE feedback SET is_read_user = 0, is_read_admin = 1 WHERE id = :fid"),
                {"fid": feedback_id},
            )
        else:
            conn.execute(
                text("UPDATE feedback SET is_read_admin = 0, is_read_user = 1 WHERE id = :fid"),
                {"fid": feedback_id},
            )
    return True


def get_unread_feedback_count(user_id: str, email: str) -> int:
    try:
        with engine.connect() as conn:
            if is_admin_user(email):
                res = conn.execute(text("SELECT COUNT(*) FROM feedback WHERE COALESCE(is_read_admin, 0) = 0")).scalar()
            else:
                res = conn.execute(
                    text("SELECT COUNT(*) FROM feedback WHERE user_id = :uid AND COALESCE(is_read_user, 1) = 0"),
                    {"uid": user_id},
                ).scalar()
            return int(res or 0)
    except Exception:
        return 0


def get_feedback_threads(user_id: str, email: str) -> List[Dict[str, Any]]:
    try:
        with engine.connect() as conn:
            if is_admin_user(email):
                fb_rows = conn.execute(text("SELECT * FROM feedback ORDER BY created_at DESC LIMIT 60")).mappings().all()
            else:
                fb_rows = conn.execute(
                    text("SELECT * FROM feedback WHERE user_id = :uid ORDER BY created_at DESC LIMIT 30"),
                    {"uid": user_id},
                ).mappings().all()

            rep_rows = conn.execute(text("SELECT * FROM feedback_replies ORDER BY created_at ASC")).mappings().all()

        replies_by_fb: Dict[str, List[Dict[str, Any]]] = {}
        for r in rep_rows:
            fid = str(r["feedback_id"])
            replies_by_fb.setdefault(fid, []).append(dict(r))

        threads = []
        for fb in fb_rows:
            d = dict(fb)
            d["replies"] = replies_by_fb.get(str(d["id"]), [])
            threads.append(d)
        return threads
    except Exception:
        return []


def mark_feedback_threads_read(user_id: str, email: str, feedback_id: Optional[str] = None) -> None:
    try:
        with engine.begin() as conn:
            if is_admin_user(email):
                if feedback_id:
                    conn.execute(text("UPDATE feedback SET is_read_admin = 1 WHERE id = :fid"), {"fid": feedback_id})
                else:
                    conn.execute(text("UPDATE feedback SET is_read_admin = 1"))
            else:
                if feedback_id:
                    conn.execute(text("UPDATE feedback SET is_read_user = 1 WHERE id = :fid AND user_id = :uid"), {"fid": feedback_id, "uid": user_id})
                else:
                    conn.execute(text("UPDATE feedback SET is_read_user = 1 WHERE user_id = :uid"), {"uid": user_id})
    except Exception:
        pass


# -----------------------
# Instant Fragment Callbacks
# -----------------------
def on_checkbox_toggle(aid: str, chk_key: str, sel_key: str):
    chk_val = st.session_state.get(chk_key, False)
    df = st.session_state.get("df_cached")
    if df is None or df.empty or not (df["id"] == aid).any():
        return
    row_dict = df.loc[df["id"] == aid].iloc[0].to_dict()
    current_st = row_dict.get("status", "Not Started")
    if chk_val:
        if current_st != "Done":
            row_dict["prev_status"] = current_st
            st.session_state[f"prev_st_{aid}"] = current_st
        new_status = "Done"
    else:
        prev_st = st.session_state.get(f"prev_st_{aid}") or row_dict.get("prev_status", "In Progress")
        new_status = "In Progress" if (prev_st == "Done" or not prev_st) else prev_st
    row_dict["status"] = new_status
    st.session_state[sel_key] = new_status
    upsert_assignments([row_dict])


def on_status_change(aid: str, sel_key: str, chk_key: str):
    new_status = st.session_state.get(sel_key)
    df = st.session_state.get("df_cached")
    if not new_status or df is None or df.empty or not (df["id"] == aid).any():
        return
    row_dict = df.loc[df["id"] == aid].iloc[0].to_dict()
    if new_status != "Done":
        row_dict["prev_status"] = new_status
        st.session_state[f"prev_st_{aid}"] = new_status
    row_dict["status"] = new_status
    st.session_state[chk_key] = (new_status == "Done")
    upsert_assignments([row_dict])


def on_remove_schedule_block(user_id: str, block_id: str):
    _write_schedule_file(user_id, [item for item in get_schedule_cached(user_id) if item.get("id") != block_id])


def next_busy_date(item: Dict[str, Any], today: date) -> Optional[date]:
    """The next day this weekly busy time happens, counting today."""
    if item.get("day") not in DAYS_OF_WEEK:
        return None
    return today + timedelta(days=(DAYS_OF_WEEK.index(item["day"]) - today.weekday()) % 7)


def get_busy_off(item: Dict[str, Any], field: str, today: date) -> Optional[Dict[str, str]]:
    """How this busy time is switched off, or None when it's on. An off period ends by itself once its date has passed.

    field is "off" for one busy time, or "paused" for the switch that covers all of them.
    Modes: "always", "until" (counts again on the date), "day" (off on that date only).
    """
    saved = item.get(field)
    if field == "off" and not saved and item.get("skip_date"):  # Saved by the first version of this menu
        saved = {"mode": "day", "date": item["skip_date"]}
    if not saved:
        return None
    if not isinstance(saved, dict) or saved.get("mode") not in ("until", "day"):
        return {"mode": "always"}
    try:
        end = date.fromisoformat(str(saved.get("date")))
    except ValueError:
        return None
    still_off = end > today if saved["mode"] == "until" else end >= today
    return {"mode": saved["mode"], "date": end.isoformat()} if still_off else None


def is_busy_active(item: Dict[str, Any], on_date: date, today: date) -> bool:
    """Whether the plan for on_date should work around this busy time."""
    for field in ("off", "paused"):
        off = get_busy_off(item, field, today)
        if off and (
            off["mode"] == "always"
            or (off["mode"] == "until" and on_date.isoformat() < off["date"])
            or (off["mode"] == "day" and on_date.isoformat() == off["date"])
        ):
            return False
    return True


def set_busy_off(user_id: str, block_id: Optional[str], off: Optional[Dict[str, str]]) -> None:
    """Saves the switch for one busy time, or for all of them when block_id is None."""
    field, drop = ("paused", ("paused",)) if block_id is None else ("off", ("off", "skip_date"))
    updated = []
    for item in get_schedule_cached(user_id):
        if block_id is None or item.get("id") == block_id:
            item = {k: v for k, v in item.items() if k not in drop}
            if off:
                item[field] = off
        updated.append(item)
    _write_schedule_file(user_id, updated)


def on_busy_switch(user_id: str, block_id: Optional[str], key: str) -> None:
    set_busy_off(user_id, block_id, None if st.session_state.get(f"{key}_on", True) else {"mode": "always"})


def on_busy_choice(user_id: str, block_id: Optional[str], key: str, single_day: str) -> None:
    mode = st.session_state.get(f"{key}_choice")
    if mode == "day":
        off = {"mode": "day", "date": single_day}
    elif mode == "until":
        off = {"mode": "until", "date": (get_local_now().date() + timedelta(days=7)).isoformat()}
    else:
        off = {"mode": "always"} if mode == "always" else None
    set_busy_off(user_id, block_id, off)


def on_busy_until_date(user_id: str, block_id: Optional[str], key: str) -> None:
    picked = st.session_state.get(f"{key}_date")
    if picked:
        set_busy_off(user_id, block_id, {"mode": "until", "date": picked.isoformat()})


def on_daily_slot_check(slot_key: str, task_title: str, slot_dict: Dict[str, Any], user_id: str):
    completed_today = get_completed_slots_cached(user_id).copy()
    completed_today[slot_key] = slot_dict
    _write_completed_slots(user_id, completed_today)
    st.session_state["_undo_slot_state"] = {"slot_key": slot_key, "title": task_title, "user_id": user_id, "time": get_local_now()}


def on_refresh_plan() -> None:
    st.session_state.pop("_ai_plan_result", None)


def on_undo_daily_slot(user_id: str):
    undo_info = st.session_state.pop("_undo_slot_state", None)
    if undo_info:
        s_key = undo_info["slot_key"]
        completed_today = get_completed_slots_cached(user_id).copy()
        completed_today.pop(s_key, None)
        _write_completed_slots(user_id, completed_today)
        for k in list(st.session_state.keys()):
            if s_key in k:
                st.session_state[k] = False


def restore_single_daily_slot(slot_key: str, user_id: str):
    completed_today = get_completed_slots_cached(user_id).copy()
    completed_today.pop(slot_key, None)
    _write_completed_slots(user_id, completed_today)
    for k in list(st.session_state.keys()):
        if slot_key in k:
            st.session_state[k] = False


# -----------------------
# Date & Time Helpers + AI Scheduler
# -----------------------
def parse_date_iso_or_empty(s: Any) -> Optional[date]:
    if s is None or pd.isna(s):
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    s = str(s).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            pass
    return None


def parse_time_str(t_str: str) -> Optional[time]:
    if not t_str or pd.isna(t_str):
        return None
    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(str(t_str).strip().upper(), fmt).time()
        except ValueError:
            pass
    return None


def format_mdy(d: Optional[date]) -> str:
    return (d or get_local_now().date()).strftime("%m/%d/%Y")


def days_left(d: Optional[date]) -> Tuple[str, int]:
    if not d:
        return ("0d", 0)
    delta = (d - get_local_now().date()).days
    if delta < 0:
        return (f"{-delta}d overdue", delta)
    if delta == 0:
        return ("due today", delta)
    return ("due tomorrow" if delta == 1 else f"{delta}d left", delta)


def generate_ai_study_plan(
    df_tasks: pd.DataFrame,
    schedule: List[Dict[str, Any]],
    max_daily_mins_config: Union[Dict[str, int], int] = 60,
) -> Dict[str, Any]:
    if df_tasks.empty:
        return {"status": "no_tasks", "plan": {}}
    incomplete = df_tasks[df_tasks["status"] != "Done"].copy()
    if incomplete.empty:
        return {"status": "all_done", "plan": {}}

    now_local = get_local_now()
    today = now_local.date()
    now_mins = now_local.hour * 60 + now_local.minute
    if now_mins % 5 != 0:
        now_mins += (5 - (now_mins % 5))

    task_queue = []
    for _, row in incomplete.iterrows():
        known_due = parse_date_iso_or_empty(row.get("due_date"))
        due_d = known_due or (today + timedelta(days=7))
        days_until = max(0, (due_d - today).days)
        prio_val = priority_to_int(row.get("priority"))
        eta_raw = str(row.get("eta") or "")
        atype = str(row.get("atype") or "Homework")
        title = str(row.get("title") or "Untitled")
        notes = str(row.get("notes") or "")
        is_study = is_study_task(atype, title, notes)
        task_queue.append({
            "id": row.get("id"),
            "title": format_study_display_title(title) if is_study else title,
            "course": row.get("course") or "GENERAL",
            "priority": priority_to_label(prio_val),
            "score": prio_val * (10.0 / max(1, days_until)),
            "eta_mins": parse_eta_to_mins(eta_raw),
            "days_until": days_until,
            "has_due": known_due is not None,
            # Studying daily only makes sense when there's a test date to work toward
            "repeat_daily": known_due is not None and (is_study or is_daily_recurring_task(eta_raw, title, notes)),
        })

    # Work with a due date gets the time first; undated work uses what's left
    task_queue.sort(key=lambda x: (x["has_due"], x["score"]), reverse=True)
    plan = {DAYS_OF_WEEK[(today.weekday() + i) % 7]: {"busy": [], "slots": []} for i in range(7)}

    for i in range(7):
        day_date = today + timedelta(days=i)
        day_name = DAYS_OF_WEEK[day_date.weekday()]
        max_daily_mins = max_daily_mins_config.get(day_name, 60) if isinstance(max_daily_mins_config, dict) else int(max_daily_mins_config)
        default_start = (10 * 60) if day_date.weekday() in (5, 6) else (15 * 60 + 30)
        day_end = (20 * 60) if day_date.weekday() in (5, 6) else (21 * 60)
        day_start = max(default_start, now_mins) if i == 0 else default_start

        busy_intervals = []
        for ev in [s for s in schedule if s.get("day") == day_name and is_busy_active(s, day_date, today)]:
            st_t, end_t = parse_time_str(ev.get("start")), parse_time_str(ev.get("end"))
            if st_t and end_t:
                busy_intervals.append((st_t.hour * 60 + st_t.minute, end_t.hour * 60 + end_t.minute))
                plan[day_name]["busy"].append(f"{ev.get('title')} ({ev.get('start')} - {ev.get('end')})")
        busy_intervals.sort(key=lambda x: x[0])

        free_slots, curr = [], day_start
        for b_s, b_e in busy_intervals:
            if b_s > curr and min(b_s, day_end) > curr:
                free_slots.append([curr, min(b_s, day_end)])
            curr = max(curr, b_e)
        if curr < day_end:
            free_slots.append([curr, day_end])

        day_sched_mins, remaining = 0, []
        for t in task_queue:
            target_max_day = max(0, t["days_until"] - 1) if t["days_until"] > 0 else 0
            if i <= target_max_day and day_sched_mins < max_daily_mins:
                scheduled, needed = False, t["eta_mins"]
                for slot in free_slots:
                    if (slot[1] - slot[0]) >= needed:
                        st_m, end_m = slot[0], slot[0] + needed
                        plan[day_name]["slots"].append({
                            "slot_key": f"daily_{t['id']}_{day_date.isoformat()}",
                            "task_id": t["id"], "day_name": day_name, "day_date_str": day_date.isoformat(),
                            "time": f"{time(st_m // 60, st_m % 60).strftime('%I:%M %p').lstrip('0')} - {time(end_m // 60, end_m % 60).strftime('%I:%M %p').lstrip('0')}",
                            "title": t["title"], "course": t["course"], "priority": t["priority"], "eta_mins": needed,
                        })
                        slot[0] = end_m
                        day_sched_mins += needed
                        scheduled = True
                        break
                if not scheduled or t["repeat_daily"]:
                    remaining.append(t)
            else:
                remaining.append(t)
        task_queue = remaining

    return {"status": "success", "plan": plan}


# -----------------------
# Auth Page
# -----------------------
def render_terminal_auth_page():
    st.markdown(build_theme_css(DEFAULT_THEME_CONFIG), unsafe_allow_html=True)
    auth_container = st.empty()
    with auth_container.container():
        _, c_center, _ = st.columns([1, 1.6, 1])
        with c_center:
            st.markdown(
                """
                <div style='background: rgba(15, 23, 42, 0.85); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 16px; padding: 32px 28px; text-align: center; margin-bottom: 20px; backdrop-filter: blur(12px); box-shadow: 0 10px 30px rgba(0,0,0,0.5);'>
                    <div style='display:flex; align-items:center; justify-content:center; gap:12px; margin-bottom: 4px;'>
                        <svg width='34' height='34' viewBox='0 0 24 24' fill='none' xmlns='http://www.w3.org/2000/svg'>
                            <rect x='2' y='3' width='12' height='12' rx='2' fill='white' opacity='0.5'/>
                            <rect x='6' y='7' width='12' height='12' rx='2' fill='white' opacity='0.8'/>
                            <rect x='10' y='11' width='12' height='12' rx='2' fill='white'/>
                        </svg>
                        <span style='font-size: 1.9rem; font-weight: 800; color: #ffffff !important; letter-spacing: -0.03em;'>Assignment Tracker</span>
                    </div>
                    <div style='font-size: 0.85rem; color: #94a3b8 !important;'>Simsbury High School Portal</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            mode = st.radio("Action Mode", ["Sign In", "Sign Up"], horizontal=True, label_visibility="collapsed", key="terminal_mode")
            with st.form("auth_credentials_form", clear_on_submit=False):
                raw_user_input = st.text_input("Username or Email", placeholder="e.g. 30guptaa or username@simsburyschools.net", key="terminal_user")
                password = st.text_input("Password", type="password", key="terminal_pw")
                if st.form_submit_button("Sign In" if mode == "Sign In" else "Register Account", use_container_width=True):
                    email_val = raw_user_input.strip()
                    if email_val and "@" not in email_val:
                        email_val = f"{email_val}{DEFAULT_DOMAIN}"
                    password_val = password.strip()
                    if not email_val or not password_val:
                        st.error("Please enter both credentials.")
                    elif mode == "Sign Up":
                        res = sign_up_user(email_val, password_val)
                        if "error" in res:
                            st.error(f"Sign up failed: {res['error']}")
                        else:
                            st.success(f"Registered {email_val}. You can now sign in.")
                    else:
                        res = sign_in_user(email_val, password_val)
                        if "error" in res:
                            st.error(f"Sign in failed: {res['error']}")
                        else:
                            clear_all_session_caches()
                            st.session_state.user = res["data"]
                            hydrate_user_session(res["data"]["id"], force=True)
                            auth_container.empty()
                            safe_rerun("app")
            if is_on_phone() and get_phone_version_url() and get_global_feature_statuses().get("phone_version") != "admin_only":
                st.caption("There's a version made for phones. The first time, sign in here to get your link. After that, just open it.")
                st.link_button("Open Phone Version", get_phone_version_url(), use_container_width=True)


# -----------------------
# Admin Feature Release & Visibility Control Panel
# -----------------------
def render_feature_release_controls(email: str, key_prefix: str = "panel_") -> None:
    if not is_admin_user(email):
        st.error("Admin access only.")
        return

    st.caption(
        "Control which features are in **Public Release**, **Beta Release** (users see a testing alert), "
        "or **Admin Only** (completely removed for everyone except you)."
    )

    all_feats = get_all_registered_features()
    statuses = get_global_feature_statuses()
    stage_keys = ["released", "beta", "admin_only"]

    for fk, meta in all_feats.items():
        cur_st = statuses.get(fk, meta.get("default_status", "released"))
        if cur_st not in stage_keys:
            cur_st = "released"
        f_name = meta.get("name", fk)
        loc_hint = meta.get("location_hint", "")
        is_custom = (meta.get("is_custom") == "1")

        if cur_st == "released":
            badge_html = "<span class='update-ver-badge'>PUBLIC RELEASE</span>"
        elif cur_st == "beta":
            badge_html = "<span class='update-beta-badge'>BETA RELEASE</span>"
        else:
            badge_html = "<span class='update-hidden-badge'>ADMIN ONLY (HIDDEN)</span>"

        st.markdown(
            f"<div class='update-card'>"
            f"<div style='margin-bottom:4px;'>{badge_html} <b>{f_name}</b> <span class='slot-meta-text'>({fk})</span></div>"
            f"<div class='card-note-text'>{meta.get('beta_summary', '')} {f'• <i>{loc_hint}</i>' if loc_hint else ''}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

        col_sel, col_btn = st.columns([3.2, 1.1])
        with col_sel:
            new_st = st.selectbox(
                f"Release Stage for {f_name}",
                options=stage_keys,
                index=stage_keys.index(cur_st),
                format_func=lambda x: FEATURE_STAGE_LABELS[x],
                key=f"{key_prefix}stage_sel_{fk}",
                label_visibility="collapsed",
            )
        with col_btn:
            if is_custom:
                if st.button("Delete", key=f"{key_prefix}del_custom_{fk}", use_container_width=True):
                    delete_custom_feature_flag(fk)
                    safe_rerun("app")
            else:
                st.markdown("<div style='height:4px;'></div>", unsafe_allow_html=True)

        if new_st != cur_st:
            set_feature_status(fk, new_st)
            st.toast(f"Updated '{f_name}' → {FEATURE_STAGE_LABELS[new_st]}")
            safe_rerun("app")

    st.markdown("---")
    with st.expander("➕ Register a New Custom Feature Flag", expanded=False):
        with st.form(f"{key_prefix}new_custom_flag_form", clear_on_submit=True):
            c_key = st.text_input("Feature Key (no spaces)", placeholder="e.g., gpa_calculator")
            c_name = st.text_input("Display Name", placeholder="e.g., GPA & Grade Calculator")
            c_desc = st.text_input("Short Description", placeholder="Calculates weighted & unweighted SHS GPA.")
            c_stage = st.selectbox(
                "Initial Stage",
                options=stage_keys,
                index=2,
                format_func=lambda x: FEATURE_STAGE_LABELS[x],
            )
            if st.form_submit_button("Create Feature Flag", use_container_width=True):
                clean_k = re.sub(r"[^a-z0-9_]", "_", c_key.strip().lower()).strip("_")
                if not clean_k or not c_name.strip():
                    st.error("Please enter both a feature key and display name.")
                else:
                    set_feature_status(clean_k, c_stage, display_name=c_name.strip(), summary_txt=c_desc.strip())
                    st.success(f"Created feature flag '{c_name.strip()}'!")
                    safe_rerun("app")


@dialog_decorator("🚀 Feature Release & Visibility Panel")
def show_feature_release_panel_dialog(email: str):
    render_feature_release_controls(email, key_prefix="modal_")


# -----------------------
# Modal Dialogs
# -----------------------
def _valid_hex(val: Any, fallback: str) -> str:
    s = str(val or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return s
    return fallback


@dialog_decorator("🎨 Theme & Appearance Studio")
def show_theme_dialog(user_id: str, email: str):
    render_feature_stage_header("theme_studio", user_id, email)
    cur = {**DEFAULT_THEME_CONFIG, **get_theme_cached(user_id)}
    preset_names = list(THEME_PRESETS.keys())
    cur_preset = cur.get("preset") if cur.get("preset") in preset_names else preset_names[0]

    st.caption("Switch between Dark & eye-friendly Light modes, choose presets, build custom gradients, or upload a photo background.")

    c1, c2 = st.columns([1.6, 1.0])
    with c1:
        selected_preset = st.selectbox("Theme Preset", options=preset_names, index=preset_names.index(cur_preset), key="theme_preset_sel")
    preset_defaults = THEME_PRESETS[selected_preset]
    preset_changed = (selected_preset != cur_preset)

    default_mode = preset_defaults["mode"] if preset_changed else cur.get("mode", "Dark")
    with c2:
        selected_mode = st.radio("Base Mode", ["Dark", "Light"], index=0 if default_mode == "Dark" else 1, horizontal=True, key="theme_base_mode_radio")

    default_accent = _valid_hex(preset_defaults["accent"] if preset_changed else cur.get("accent", "#6366f1"), "#6366f1")
    c_acc1, c_acc2 = st.columns([1, 2.2])
    with c_acc1:
        selected_accent = st.color_picker("Accent Color", value=default_accent, key="theme_accent_picker")
    with c_acc2:
        btn_txt_c = "#0f172a" if _relative_luminance(selected_accent) > 0.45 else "#ffffff"
        st.markdown(
            f"<div style='margin-top:26px; padding:7px 12px; border-radius:8px; background:{selected_accent}; color:{btn_txt_c} !important; font-weight:800; font-size:0.8rem; text-align:center;'>Accent Preview ({selected_accent})</div>",
            unsafe_allow_html=True,
        )

    st.markdown("---")
    bg_type_map = {"preset": "Preset Theme", "solid": "Custom Solid Color", "gradient": "Custom Gradient", "photo": "Custom Photo Background"}
    rev_bg_map = {v: k for k, v in bg_type_map.items()}
    bg_opts = list(bg_type_map.values())
    cur_bg_label = bg_type_map.get(cur.get("bg_type", "preset"), "Preset Theme")

    selected_bg_type = rev_bg_map[st.radio("Background Style", bg_opts, index=bg_opts.index(cur_bg_label), horizontal=True, key="theme_bg_style_radio")]

    solid_bg_val = _valid_hex(preset_defaults["solid_bg"] if preset_changed else cur.get("solid_bg", "#070a12"), "#070a12")
    grad_1_val = _valid_hex(preset_defaults["grad_1"] if preset_changed else cur.get("grad_1", "#0f172a"), "#0f172a")
    grad_2_val = _valid_hex(preset_defaults["grad_2"] if preset_changed else cur.get("grad_2", "#312e81"), "#312e81")
    grad_3_val = _valid_hex(preset_defaults["grad_3"] if preset_changed else cur.get("grad_3", "#070a12"), "#070a12")
    use_grad_3_val = bool(cur.get("use_grad_3", False))
    grad_angle_val = cur.get("grad_angle", "135deg")
    photo_source_val = cur.get("photo_source", "")
    overlay_opacity_val = int(cur.get("overlay_opacity", 45))
    card_opacity_val = int(cur.get("card_opacity", 88))

    if selected_bg_type == "solid":
        solid_bg_val = st.color_picker("Custom Background Color", value=solid_bg_val, key="theme_solid_picker")
    elif selected_bg_type == "gradient":
        gc1, gc2, gc3 = st.columns(3)
        with gc1:
            grad_1_val = st.color_picker("Gradient Color 1", value=grad_1_val, key="theme_grad1_picker")
        with gc2:
            grad_2_val = st.color_picker("Gradient Color 2", value=grad_2_val, key="theme_grad2_picker")
        with gc3:
            use_grad_3_val = st.checkbox("3rd Color Stop", value=use_grad_3_val, key="theme_use_grad3")
            if use_grad_3_val:
                grad_3_val = st.color_picker("Gradient Color 3", value=grad_3_val, key="theme_grad3_picker")
        angle_opts = ["135deg", "90deg", "180deg", "45deg", "radial"]
        grad_angle_val = st.selectbox("Gradient Direction", options=angle_opts, index=angle_opts.index(grad_angle_val) if grad_angle_val in angle_opts else 0, key="theme_grad_angle_sel")
        stops = f"{grad_1_val}, {grad_2_val}, {grad_3_val}" if use_grad_3_val else f"{grad_1_val}, {grad_2_val}"
        preview_css = f"radial-gradient(circle, {stops})" if grad_angle_val == "radial" else f"linear-gradient({grad_angle_val}, {stops})"
        st.markdown(f"<div style='height:40px; border-radius:10px; background:{preview_css}; border:1.5px solid var(--card-border); margin-top:6px;'></div>", unsafe_allow_html=True)
    elif selected_bg_type == "photo":
        uploaded_photo = st.file_uploader("Upload Custom Photo (JPG, PNG, WEBP)", type=["png", "jpg", "jpeg", "webp"], key="theme_photo_uploader")
        existing_url = "" if str(photo_source_val).startswith("data:") else str(photo_source_val)
        pasted_url = st.text_input("Or Paste Direct Image URL", value=existing_url, placeholder="https://images.unsplash.com/...", key="theme_photo_url_input")
        if uploaded_photo is not None:
            photo_source_val = encode_uploaded_photo_to_data_uri(uploaded_photo)
            st.success("Photo ready! Click 'Apply & Save Theme' below.")
        elif pasted_url.strip():
            photo_source_val = pasted_url.strip()
        overlay_opacity_val = st.slider("Background Tint / Dim Overlay (%) — keeps text readable", min_value=0, max_value=85, value=overlay_opacity_val, key="theme_overlay_slider")

    card_opacity_val = st.slider("Card Surface Opacity (%)", min_value=55, max_value=98, value=card_opacity_val, key="theme_card_opacity_slider")

    b1, b2 = st.columns([2, 1])
    with b1:
        if st.button("Apply & Save Theme", key="save_theme_btn", use_container_width=True):
            _write_theme_config(user_id, {
                "preset": selected_preset, "mode": selected_mode, "accent": selected_accent,
                "bg_type": selected_bg_type, "solid_bg": solid_bg_val,
                "grad_1": grad_1_val, "grad_2": grad_2_val, "grad_3": grad_3_val,
                "use_grad_3": use_grad_3_val, "grad_angle": grad_angle_val,
                "photo_source": photo_source_val, "overlay_opacity": overlay_opacity_val,
                "card_opacity": card_opacity_val,
            })
            safe_rerun("app")
    with b2:
        if st.button("Reset Default", key="reset_theme_btn", use_container_width=True):
            _write_theme_config(user_id, dict(DEFAULT_THEME_CONFIG))
            safe_rerun("app")


@dialog_decorator("🎉 New Feature Now in Public Release!")
def show_public_release_dialog(user_id: str, newly_released_keys: List[str]):
    st.caption("A feature has officially graduated to full Public Release!")
    all_feats = get_all_registered_features()
    for fk in newly_released_keys:
        meta = all_feats.get(fk, {})
        st.markdown(
            f"<div class='update-card'>"
            f"<div style='margin-bottom:5px;'><span class='update-ver-badge'>PUBLIC RELEASE</span> <b>{meta.get('name', fk)}</b></div>"
            f"<div style='font-size:0.84rem; line-height:1.45;'>{meta.get('release_summary', 'This feature is now officially live and ready for everyday use!')}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
    if st.button("Awesome, Got It!", key="dismiss_public_release_btn", use_container_width=True):
        seen_rel = list(get_seen_releases_cached(user_id))
        seen_rel.extend(newly_released_keys)
        _write_seen_releases(user_id, seen_rel)
        safe_rerun("app")


@dialog_decorator(f"Welcome to Assignment Tracker v{CURRENT_APP_VERSION}")
def show_updates_dialog(user_id: str, email: str, is_first_time: bool = False):
    st.caption("What's new, active Beta features, changelog history, and quick tips.")

    all_feats = get_all_registered_features()
    statuses = get_global_feature_statuses()
    active_betas = [
        (fk, all_feats[fk])
        for fk, st_val in statuses.items()
        if st_val == "beta" and fk in all_feats
    ]

    if active_betas and not is_admin_user(email):
        for fk, meta in active_betas:
            st.markdown(
                f"<div class='beta-banner-box'>"
                f"<div style='margin-bottom:4px;'><span class='update-beta-badge'>BETA UPDATE</span> <b>{meta['name']}</b></div>"
                f"<div style='font-size:0.82rem; line-height:1.4;'>{meta.get('beta_summary', '')} <i>(Find it in: {meta.get('location_hint', 'the app')})</i></div>"
                f"</div>",
                unsafe_allow_html=True,
            )

    tab_latest, tab_prev, tab_tips = st.tabs(["✨ Latest Updates", "📜 Previous Updates", "💡 Things to Know"])

    with tab_latest:
        st.markdown(
            """
            <div class='update-card'>
                <div style='margin-bottom:5px;'><span class='update-ver-badge'>v4.2 NEW</span> <b>Everything Due in One Place & a Friendlier Planner</b></div>
                <div style='font-size:0.83rem; line-height:1.45;'>
                    <b>Assignments</b> now shows homework, tests, and everything else together, grouped by when it's due. The <b>Planner</b> has a new look that starts with today, shows your progress, and tells you when something doesn't fit.
                </div>
            </div>
            <div class='update-card'>
                <div style='margin-bottom:5px;'><span class='update-ver-badge'>v4.1</span> <b>Due Soon Tab, Search & Fixes</b></div>
                <div style='font-size:0.83rem; line-height:1.45;'>
                    Added a <b>Due Soon</b> view (now part of <b>Assignments</b>), plus search, a course filter, and sorting in the assignment tabs. The planner now understands times like <i>1 hr 30 mins</i>, and cards update right away when you edit their status.
                </div>
            </div>
            <div class='update-card'>
                <div style='margin-bottom:5px;'><span class='update-ver-badge'>v4.0</span> <b>SHS 2-Month Wall Calendar Grid Sync</b></div>
                <div style='font-size:0.83rem; line-height:1.45;'>
                    Upgraded the SHS Bell Schedule spreadsheet sync engine to directly read side-by-side 2-month school calendar grids (automatically detecting A/B/C/D/X days, Connect Wednesdays, Early Dismissals, and Holidays).
                </div>
            </div>
            <div class='update-card'>
                <div style='margin-bottom:5px;'><span class='update-ver-badge'>v3.9</span> <b>Feature Release Controls & Two-Way Feedback</b></div>
                <div style='font-size:0.83rem; line-height:1.45;'>
                    Added Beta/Public Release rollout controls and two-way creator feedback threads.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with tab_prev:
        st.markdown(
            """
            <div class='update-card'>
                <div style='margin-bottom:4px;'><span class='update-old-badge'>v3.2</span> <b>Theme Studio & Eye-Friendly Light Mode</b></div>
                <div style='font-size:0.81rem; line-height:1.4;'>
                    Customize Dark or low-glare Light modes, 10 color presets, custom solid colors, multi-stop gradients, and custom photo backgrounds.
                </div>
            </div>
            <div class='update-card'>
                <div style='margin-bottom:4px;'><span class='update-old-badge'>v3.0</span> <b>Zero-Latency @st.fragment Engine</b></div>
                <div style='font-size:0.81rem; line-height:1.4;'>
                    Instantaneous task checkoffs, status changes, and schedule edits without full-page reloads.
                </div>
            </div>
            <div class='update-card'>
                <div style='margin-bottom:4px;'><span class='update-old-badge'>v2.5</span> <b>Smart AI Time-Slot Planner & Daily Limits</b></div>
                <div style='font-size:0.81rem; line-height:1.4;'>
                    Automatic daily time-slot scheduling around recurring commitments, per-day study caps, and 15-second Undo toasts.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with tab_tips:
        st.markdown(
            """
            <div class='tip-card'>
                <b>1. Quick Task Entry & Course Filtering:</b><br/>
                Use <b>+ Task</b> in the top bar to log assignments, tests, essays, or presentations with custom due dates and time estimates.
            </div>
            <div class='tip-card'>
                <b>2. Personalize Your SHS Bell Schedule:</b><br/>
                Open the <b>SHS Bell Schedule</b> tab to assign your Period 1–8 classes, set your lunch wave (L1/L2/L3) for each rotation letter, and enter Study Hall room numbers.
            </div>
            <div class='tip-card'>
                <b>3. Auto-Repeating Study & Daily Tasks:</b><br/>
                Any task set to <i>Test & Quizzes</i>, containing words like <i>"study"</i>, <i>"review"</i>, or <i>"prep"</i>, or using <b>/day</b> in its duration (e.g. <code>30 mins/day</code>) automatically schedules a session every day leading up to its due date.
            </div>
            """,
            unsafe_allow_html=True,
        )

    if st.button("Got it, Let's Go!" if is_first_time else "Close", key="dismiss_updates_modal_btn", use_container_width=True):
        _write_seen_updates(user_id, CURRENT_APP_VERSION)
        safe_rerun("app")


@dialog_decorator("💬 Feedback & Messages")
def show_feedback_dialog(user_id: str, email: str, prefill_cat: str = ""):
    st.caption("Send bug reports, Beta feature feedback, or ideas—and view direct replies from the creator.")
    tab_send, tab_msgs = st.tabs(["✍️ Send New Feedback", "📬 My Threads & Replies"])

    with tab_send:
        cat_opts = ["Beta Feature Issue", "Bug Report", "Feature Request", "SHS Bell Schedule Issue", "General Feedback"]
        default_idx = 0 if prefill_cat else 2
        with st.form("student_feedback_form"):
            category = st.selectbox("Feedback Category", cat_opts, index=default_idx, key="fb_category_sel")
            rating = st.slider("Overall Rating (1 = Needs Work, 5 = Love It)", min_value=1, max_value=5, value=5, key="fb_rating_slider")
            default_msg = f"[{prefill_cat}] " if prefill_cat else ""
            message = st.text_area("Your Message", value=default_msg, placeholder="Tell me what happened or share your idea...", height=120, key="fb_message_txt")
            if st.form_submit_button("Submit Feedback", use_container_width=True):
                if not message.strip():
                    st.error("Please enter a short message before submitting.")
                else:
                    if submit_user_feedback(user_id, email, category, rating, message):
                        st.success("Thank you! Your feedback was sent. Check 'My Threads & Replies' for responses.")
                    else:
                        st.error("Unable to submit feedback right now.")

    with tab_msgs:
        mark_feedback_threads_read(user_id, email)
        threads = get_feedback_threads(user_id, email)
        if not threads:
            st.info("You haven't sent any feedback messages yet.")
        else:
            for th in threads:
                fid = str(th["id"])
                ts_short = str(th.get("created_at", ""))[:16].replace("T", " ")
                with st.expander(f"{th.get('category')} ({'⭐' * int(th.get('rating') or 5)}) — {ts_short}", expanded=True):
                    st.markdown(
                        f"<div class='msg-bubble-user'><b>You</b> <span class='slot-meta-text'>({ts_short})</span><br/>{th.get('message')}</div>",
                        unsafe_allow_html=True,
                    )
                    for rep in th.get("replies", []):
                        r_ts = str(rep.get("created_at", ""))[:16].replace("T", " ")
                        if int(rep.get("is_admin") or 0) == 1:
                            st.markdown(
                                f"<div class='msg-bubble-admin'><b>Creator Reply</b> <span class='slot-meta-text'>({r_ts})</span><br/>{rep.get('message')}</div>",
                                unsafe_allow_html=True,
                            )
                        else:
                            st.markdown(
                                f"<div class='msg-bubble-user'><b>You</b> <span class='slot-meta-text'>({r_ts})</span><br/>{rep.get('message')}</div>",
                                unsafe_allow_html=True,
                            )
                    with st.form(f"user_reply_form_{fid}", clear_on_submit=True):
                        u_rep_txt = st.text_input("Follow-up message", placeholder="Write a follow-up...", key=f"u_rep_in_{fid}", label_visibility="collapsed")
                        if st.form_submit_button("Send Follow-Up", use_container_width=True):
                            if u_rep_txt.strip():
                                post_feedback_reply(fid, email, u_rep_txt.strip())
                                safe_rerun("app")


@dialog_decorator("📬 Admin Inbox, Releases & System Health")
def show_admin_feedback_inbox_dialog(user_id: str, email: str):
    if not is_admin_user(email):
        st.error("Admin access only.")
        return

    tab_inbox, tab_releases, tab_health = st.tabs(["💬 User Feedback", "🚀 Feature Releases", "🛡️ System Health"])

    with tab_inbox:
        c_filt, c_mark = st.columns([2, 1.3])
        with c_filt:
            unread_only = st.checkbox("Show Unread Threads Only", value=False, key="admin_inbox_unread_chk")
        with c_mark:
            if st.button("Mark All Read", key="admin_mark_all_read_btn", use_container_width=True):
                mark_feedback_threads_read(user_id, email)
                safe_rerun("app")

        threads = get_feedback_threads(user_id, email)
        if unread_only:
            threads = [t for t in threads if int(t.get("is_read_admin") or 0) == 0]

        if not threads:
            st.info("No feedback messages in this view.")
        else:
            for th in threads:
                fid = str(th["id"])
                is_unread = (int(th.get("is_read_admin") or 0) == 0)
                badge = "🔴 NEW • " if is_unread else ""
                sender = th.get("email", "Unknown")
                ts_short = str(th.get("created_at", ""))[:16].replace("T", " ")
                with st.expander(f"{badge}{sender} — {th.get('category')} ({'⭐' * int(th.get('rating') or 5)}) • {ts_short}", expanded=is_unread):
                    st.markdown(
                        f"<div class='msg-bubble-user'><b>{sender}</b> <span class='slot-meta-text'>({ts_short})</span><br/>{th.get('message')}</div>",
                        unsafe_allow_html=True,
                    )
                    for rep in th.get("replies", []):
                        r_ts = str(rep.get("created_at", ""))[:16].replace("T", " ")
                        if int(rep.get("is_admin") or 0) == 1:
                            st.markdown(
                                f"<div class='msg-bubble-admin'><b>You (Admin)</b> <span class='slot-meta-text'>({r_ts})</span><br/>{rep.get('message')}</div>",
                                unsafe_allow_html=True,
                            )
                        else:
                            st.markdown(
                                f"<div class='msg-bubble-user'><b>{rep.get('sender_email')}</b> <span class='slot-meta-text'>({r_ts})</span><br/>{rep.get('message')}</div>",
                                unsafe_allow_html=True,
                            )

                    with st.form(f"admin_reply_form_{fid}", clear_on_submit=True):
                        rep_txt = st.text_input("Reply to student", placeholder=f"Message {sender}...", key=f"adm_rep_in_{fid}", label_visibility="collapsed")
                        rc1, rc2 = st.columns([2.2, 1])
                        with rc1:
                            if st.form_submit_button("Send Reply", use_container_width=True):
                                if rep_txt.strip():
                                    post_feedback_reply(fid, email, rep_txt.strip())
                                    safe_rerun("app")
                        with rc2:
                            if is_unread and st.form_submit_button("Mark Read", use_container_width=True):
                                mark_feedback_threads_read(user_id, email, feedback_id=fid)
                                safe_rerun("app")

    with tab_releases:
        render_feature_release_controls(email, key_prefix="inbox_tab_")

    with tab_health:
        st.caption("Automatic error alerts across all Beta and live features.")
        errs = get_unresolved_feature_errors()
        if not errs:
            st.success("✅ All features healthy — zero errors reported.")
        else:
            for er in errs:
                eid = str(er["id"])
                st.markdown(
                    f"<div class='crash-alert-box'>"
                    f"<div style='font-weight:800; font-size:0.86rem;'>🚨 {er.get('feature_name')} ({er.get('feature_key')})</div>"
                    f"<div style='font-size:0.80rem; margin-top:3px;'><b>Error:</b> {er.get('error_msg')}</div>"
                    f"<div class='slot-meta-text'>Triggered by {er.get('user_email')} at {str(er.get('created_at'))[:16].replace('T', ' ')}</div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                if er.get("traceback_txt"):
                    st.code(er["traceback_txt"], language="text")
                if st.button("✅ Mark Resolved", key=f"res_err_modal_{eid}"):
                    resolve_feature_error(eid)
                    safe_rerun("app")


@dialog_decorator("Welcome! Setup Your Classes")
def show_welcome_courses_dialog(user_id: str):
    st.markdown("### Setup Your Courses")
    courses_input = st.text_area("Enter your subjects (comma separated):", value="MATH, SCIENCE, ENGLISH, HISTORY, OTHER")
    if st.button("Save Schedule", key="save_initial_courses_btn", use_container_width=True):
        parsed = [c.strip().upper() for c in courses_input.replace("\n", ",").split(",") if c.strip()]
        if parsed:
            _write_courses_file(user_id, parsed)
            safe_rerun("app")


@dialog_decorator("Choose Your Priority System")
def show_prio_config_dialog(user_id: str, email: str):
    render_feature_stage_header("custom_priority_scales", user_id, email)
    st.markdown("### How would you like to view & set task priorities?")
    current_mode = get_prio_cached(user_id) or "Low / Medium / High"
    prio_choice = st.radio("Select System Preference:", PRIORITY_SYSTEM_MODES, index=PRIORITY_SYSTEM_MODES.index(current_mode) if current_mode in PRIORITY_SYSTEM_MODES else 0, key="prio_modal_radio")
    if st.button("Save Preference", key="save_prio_choice_btn", use_container_width=True):
        _write_prio_config(user_id, prio_choice)
        safe_rerun("app")


def due_date_fields(current: Optional[date], key_prefix: str, key_suffix: str = "") -> str:
    """Due date picker with a way to leave the date open. Returns an ISO date, or "" for no date."""
    due = st.date_input("Due Date", value=current, key=f"{key_prefix}_due{key_suffix}")
    if current is None:
        # The picker starts empty, so there's nothing to uncheck once the date is known
        st.caption("No due date yet. Pick one when you know it.")
        no_date = False
    else:
        no_date = st.checkbox("No due date yet (ignores the date above)", key=f"{key_prefix}_no_due{key_suffix}")
    return "" if no_date or not isinstance(due, date) else due.isoformat()


@dialog_decorator("Create New Assignment")
def show_add_assignment_dialog(user_id: str, prio_mode: str):
    courses = get_courses_cached(user_id) or ["MATH", "SCIENCE", "ENGLISH", "HISTORY", "OTHER"]
    if "OTHER" not in courses:
        courses = courses + ["OTHER"]

    with st.form("add_assignment_form"):
        title = st.text_input("Assignment Title", key="add_title")
        course_choice = st.selectbox("Course", options=[""] + courses, index=0, key="add_course_choice")
        course_free = st.text_input("Or custom course name", value="", key="add_course_free")
        status = st.selectbox("Status", STATUS_OPTIONS, index=0, key="add_status")
        due_iso = due_date_fields(get_local_now().date(), "add")

        if prio_mode == "1 to 10 Scale (Slider)":
            prio_val_to_save = st.slider("Priority Rating (1 - 10)", 1, 10, 5, key="add_prio_slider")
        elif prio_mode == "Both Systems":
            c1, c2 = st.columns(2)
            with c1:
                p_lbl = st.selectbox("Priority Category", PRIORITY_OPTIONS, index=1, key="add_prio_select")
            with c2:
                prio_val_to_save = st.slider("Priority Rating (1 - 10)", 1, 10, priority_to_int(p_lbl), key="add_prio_slider_both")
        else:
            prio_val_to_save = priority_to_int(st.selectbox("Priority", PRIORITY_OPTIONS, index=1, key="add_prio_select"))

        atype = st.selectbox("Type", TYPE_OPTIONS, index=0, key="add_atype")
        eta = st.text_input("Estimated Duration (e.g. 30 mins/day)", key="add_eta")
        notes = st.text_area("Notes", value="", key="add_notes")

        if st.form_submit_button("Add Assignment"):
            course_val = (course_free.strip() or course_choice or "GENERAL").upper()
            upsert_assignments([{
                "id": str(uuid.uuid4()), "user_id": user_id,
                "title": title.strip() or "Untitled Assignment", "course": course_val,
                "due_date": due_iso,
                "status": status, "priority": prio_val_to_save, "atype": atype,
                "eta": eta.strip(), "created_at": get_local_now().isoformat(),
                "notes": notes.strip(), "prev_status": status if status != "Done" else "Not Started",
            }])
            if course_free.strip():
                c_list = list(get_courses_cached(user_id))
                if course_free.strip().upper() not in c_list:
                    c_list.append(course_free.strip().upper())
                    _write_courses_file(user_id, c_list)
            safe_rerun("app")


@dialog_decorator("Edit Assignment Details")
def show_edit_assignment_dialog(user_id: str, aid: str, prio_mode: str):
    df_current = get_assignments_cached(user_id)
    records = df_current[df_current["id"] == aid].to_dict(orient="records") if not df_current.empty else []
    rec = records[0] if records else None
    if not rec:
        st.warning("Assignment no longer exists.")
        return

    courses = get_courses_cached(user_id) or ["MATH", "SCIENCE", "ENGLISH", "HISTORY", "OTHER"]
    if "OTHER" not in courses:
        courses = courses + ["OTHER"]

    with st.form("edit_assignment_form"):
        title = st.text_input("Assignment Title", value=rec.get("title", ""), key=f"edit_title_{aid}")
        course_choice = st.selectbox("Course", options=[""] + courses, index=(0 if rec.get("course", "") not in courses else courses.index(rec.get("course", "")) + 1), key=f"edit_course_choice_{aid}")
        course_free = st.text_input("Or custom course name", value=rec.get("course", ""), key=f"edit_course_free_{aid}")
        status = st.selectbox("Status", STATUS_OPTIONS, index=(STATUS_OPTIONS.index(rec.get("status")) if rec.get("status") in STATUS_OPTIONS else 0), key=f"edit_status_{aid}")
        due_iso = due_date_fields(parse_date_iso_or_empty(rec.get("due_date")), "edit", f"_{aid}")

        curr_num = priority_to_int(rec.get("priority"))
        curr_lbl = priority_to_label(curr_num)
        if prio_mode == "1 to 10 Scale (Slider)":
            prio_val_to_save = st.slider("Priority Rating (1 - 10)", 1, 10, curr_num, key=f"edit_prio_slider_{aid}")
        elif prio_mode == "Both Systems":
            c1, c2 = st.columns(2)
            with c1:
                st.selectbox("Priority Category", PRIORITY_OPTIONS, index=PRIORITY_OPTIONS.index(curr_lbl), key=f"edit_prio_select_{aid}")
            with c2:
                prio_val_to_save = st.slider("Priority Rating (1 - 10)", 1, 10, curr_num, key=f"edit_prio_slider_both_{aid}")
        else:
            prio_val_to_save = priority_to_int(st.selectbox("Priority", PRIORITY_OPTIONS, index=PRIORITY_OPTIONS.index(curr_lbl), key=f"edit_prio_select_{aid}"))

        atype = st.selectbox("Type", TYPE_OPTIONS, index=(TYPE_OPTIONS.index(rec.get("atype")) if rec.get("atype") in TYPE_OPTIONS else 0), key=f"edit_atype_{aid}")
        eta = st.text_input("Estimated Duration", value=rec.get("eta", ""), key=f"edit_eta_{aid}")
        notes = st.text_area("Notes", value=rec.get("notes", ""), key=f"edit_notes_{aid}")

        c_save, c_del = st.columns(2)
        with c_save:
            updated_click = st.form_submit_button("Save Changes")
        with c_del:
            delete_click = st.form_submit_button("Delete Assignment")

        if updated_click:
            upsert_assignments([{
                "id": aid, "user_id": user_id, "title": title.strip(),
                "course": (course_free.strip() or course_choice or "GENERAL").upper(),
                "due_date": due_iso,
                "status": status, "priority": prio_val_to_save, "atype": atype,
                "eta": eta.strip(), "notes": notes.strip(),
                "created_at": rec.get("created_at") or get_local_now().isoformat(),
                "prev_status": status if status != "Done" else rec.get("prev_status", "Not Started"),
            }])
            sync_card_widgets(aid, status)
            safe_rerun("app")
        if delete_click:
            delete_assignment(aid)
            safe_rerun("app")


@dialog_decorator("Calendar Event")
def show_event_dialog(user_id: str, pending: Dict[str, str]):
    """Adds an event on pending["date"], or edits the one with pending["id"]."""
    events = get_events_cached(user_id)
    eid = pending.get("id")
    rec = next((ev for ev in events if ev["id"] == eid), None)
    if eid and not rec:
        st.warning("This event no longer exists.")
        return
    rec = rec or {}
    first_day = parse_date_iso_or_empty(rec.get("date") or pending.get("date")) or get_local_now().date()
    key = eid or f"new_{first_day.isoformat()}"

    with st.form("calendar_event_form"):
        title = st.text_input("Event name", value=rec.get("title", ""), max_chars=100, placeholder="e.g. Band concert", key=f"event_title_{key}")
        start_day = st.date_input("Date", value=first_day, key=f"event_date_{key}")
        many_days = st.checkbox("Lasts more than one day", value=bool(rec.get("end_date")), key=f"event_many_{key}")
        end_day = st.date_input("Last day (only for longer events)", value=parse_date_iso_or_empty(rec.get("end_date")) or first_day, key=f"event_end_date_{key}")
        c_start, c_end = st.columns(2)
        with c_start:
            start_raw = st.text_input("Starts (optional)", value=rec.get("start", ""), placeholder="6:30 PM", key=f"event_start_{key}")
        with c_end:
            end_raw = st.text_input("Ends (optional)", value=rec.get("end", ""), placeholder="8:00 PM", key=f"event_stop_{key}")
        st.caption("Leave the times empty for an all-day event.")
        notes = st.text_area("Notes", value=rec.get("notes", ""), max_chars=1000, key=f"event_notes_{key}")

        c_save, c_del = st.columns(2)
        with c_save:
            save_click = st.form_submit_button("Save Event" if eid else "Add Event")
        with c_del:
            delete_click = st.form_submit_button("Delete Event") if eid else False

        if delete_click:
            change_event(user_id, eid, None)
            safe_rerun("app")
        elif save_click:
            start_t, end_t = parse_time_str(start_raw), parse_time_str(end_raw)
            if not title.strip():
                st.error("Give it a name first.")
            elif not start_day or (many_days and not end_day):
                st.error("Pick a date first.")
            elif many_days and end_day <= start_day:
                st.error("The last day needs to be after the first day.")
            elif (start_raw.strip() and not start_t) or (end_raw.strip() and not end_t):
                st.error("Write times like 6:30 PM.")
            elif end_t and not start_t:
                st.error("Add a start time too.")
            elif start_t and end_t and not many_days and end_t <= start_t:
                st.error("The end time needs to be after the start time.")
            else:
                event = {
                    "id": eid or str(uuid.uuid4()), "title": title.strip(), "date": start_day.isoformat(),
                    "end_date": end_day.isoformat() if many_days else "",
                    "start": start_t.strftime("%I:%M %p").lstrip("0") if start_t else "",
                    "end": end_t.strftime("%I:%M %p").lstrip("0") if end_t else "",
                    "notes": notes.strip(),
                }
                change_event(user_id, event["id"], event)
                safe_rerun("app")


# -----------------------
# Home Screen Widget (Scriptable script + the server in widget-api/)
# -----------------------
WIDGET_SETUP_MINUTES = 60  # keep in step with SETUP_MINUTES in widget-api/api/widget.py
# The short script students paste. It downloads the real widget, widget-api/public/widget.js, each time.
WIDGET_SCRIPT_PATH = Path(__file__).parent / "widget" / "starter.js"


def get_widget_api_url() -> str:
    try:
        url = str(st.secrets.get("WIDGET_API_URL", "")).strip().rstrip("/")
    except Exception:
        return ""
    return url if url.startswith("https://") else ""


def get_tracker_url() -> str:
    """The tracker's own web address, so tapping the widget can open it."""
    try:
        url = str(st.secrets.get("TRACKER_URL", "") or getattr(st.context, "url", "") or "")
    except Exception:
        return ""
    match = re.match(r"https://[^/?#\s]+", url)
    return match.group(0) if match else ""


def create_setup_key(user_id: str, kind: str) -> str:
    """A key that links one device to this account. It works once, and stops working after an hour.

    Making a new one cancels the last unused one of the same kind ("widget" or "phone").
    """
    setup_key = secrets.token_hex(16)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM widget_links WHERE user_id = :uid AND linked_at IS NULL AND device_id LIKE :kind"), {"uid": user_id, "kind": f"setup-{kind}-%"})
        conn.execute(
            text("INSERT INTO widget_links (device_id, pair_code, user_id) VALUES (:d, :code, :uid)"),
            {"d": f"setup-{kind}-{uuid.uuid4()}", "code": setup_key, "uid": user_id},
        )
    return setup_key


def create_widget_script(user_id: str) -> str:
    """Build this student's copy of the widget script."""
    script = WIDGET_SCRIPT_PATH.read_text(encoding="utf-8")
    for placeholder, value in {
        "__API_URL__": get_widget_api_url(),
        "__SETUP_KEY__": create_setup_key(user_id, "widget"),
        "__TRACKER_URL__": get_tracker_url(),
    }.items():
        script = script.replace(placeholder, json.dumps(value))
    return script


def get_linked_widgets(user_id: str) -> List[Dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT device_id, linked_at, last_seen FROM widget_links WHERE user_id = :uid AND linked_at IS NOT NULL ORDER BY linked_at DESC"),
            {"uid": user_id},
        ).mappings().all()
    return [dict(r) for r in rows]


def on_unlink_widget(user_id: str, device_id: str) -> None:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM widget_links WHERE device_id = :d AND user_id = :uid"), {"d": device_id, "uid": user_id})


def render_linked_devices(user_id: str) -> None:
    linked = get_linked_widgets(user_id)
    if linked:
        st.markdown("**Your linked devices**")
        for w in linked:
            seen = w.get("last_seen") or w["linked_at"]
            try:
                seen = seen.astimezone(get_local_now().tzinfo)
            except Exception:
                pass
            c1, c2 = st.columns([3, 1.2])
            with c1:
                st.markdown(f"<span class='sched-item-text'>Last updated {seen.strftime('%b %d, %I:%M %p')}</span>", unsafe_allow_html=True)
            with c2:
                st.button("Unlink", key=f"unlink_widget_{w['device_id'][:12]}", on_click=on_unlink_widget, args=(user_id, w["device_id"]), use_container_width=True)


@dialog_decorator("Home Screen Widget")
def show_widget_dialog(user_id: str, email: str):
    render_feature_stage_header("home_widget", user_id, email)
    if not get_widget_api_url():
        st.info("The widget server isn't connected yet. Follow the steps in widget-api/README.md, then come back here.")
        return

    st.markdown(
        "See your assignments and class schedule on your iPhone or iPad. Do these steps on that device:\n\n"
        "1. Install the free [Scriptable](https://apps.apple.com/us/app/scriptable/id1405459188) app.\n"
        "2. Tap **Get My Script**, then tap the copy button in the corner of the box.\n"
        "3. In Scriptable, tap **+**, paste, and tap the play button. Your assignments should show up.\n"
        "4. Add a Scriptable widget to your Home Screen. Touch and hold it, tap **Edit Widget**, and choose your script.\n\n"
        "To show just one thing, type **schedule** or **assignments** under Parameter in Edit Widget. "
        "Set your classes and lunch waves in the **SHS Bell Schedule** tab. New versions of the widget install themselves."
    )
    if get_tracker_url():
        st.caption("Tapping the widget opens the tracker.")
    if st.button("Get My Script", key="get_widget_script_btn", use_container_width=True):
        st.session_state["_widget_script"] = create_widget_script(user_id)
    if st.session_state.get("_widget_script"):
        st.caption(f"This copy is just for you. It works on one device and has to be run within {WIDGET_SETUP_MINUTES} minutes.")
        with st.container(height=180):
            st.code(st.session_state["_widget_script"], language="javascript")

    render_linked_devices(user_id)


# -----------------------
# Phone version: the full-screen page in widget-api/public/companion
# -----------------------
def is_on_phone() -> bool:
    """Whether this visitor is on a phone. Tablets and laptops have room for the full tracker."""
    try:
        agent = str(st.context.headers.get("User-Agent") or "")
    except Exception:
        return False
    return "iPhone" in agent or ("Android" in agent and "Mobile" in agent)


def get_phone_version_url() -> str:
    api_url = get_widget_api_url()
    return f"{api_url}/companion/index.html" if api_url else ""


def get_phone_link(user_id: str, fresh: bool = False) -> str:
    """This student's link to the phone version. Made once per visit, and again before its setup key runs out."""
    saved = st.session_state.get("_companion_link")
    if fresh or not saved or get_local_now() - saved["made"] > timedelta(minutes=WIDGET_SETUP_MINUTES - 10):
        saved = {"url": f"{get_phone_version_url()}#setup={create_setup_key(user_id, 'phone')}", "made": get_local_now()}
        st.session_state["_companion_link"] = saved
    return saved["url"]


def render_phone_suggestion(user_id: str) -> None:
    """Tells people on a phone about the version made for it."""
    if not is_on_phone() or st.session_state.get("_phone_suggestion_hidden"):
        return
    try:
        link = get_phone_link(user_id)
    except Exception:
        return  # A problem here should never block someone's assignments
    st.markdown("<div class='announce-box'><b>You're on a phone.</b>The phone version is easier to use here.</div>", unsafe_allow_html=True)
    st.link_button("Open Phone Version", link, use_container_width=True)
    st.button("Stay Here", key="hide_phone_suggestion_btn", on_click=lambda: st.session_state.update(_phone_suggestion_hidden=True), use_container_width=True)


@dialog_decorator("Phone Version")
def show_phone_dialog(user_id: str, email: str):
    render_feature_stage_header("phone_version", user_id, email)
    if not get_phone_version_url():
        st.info("The widget server isn't connected yet. Follow the steps in widget-api/README.md, then come back here.")
        return
    st.markdown("Your assignments, calendar, and classes on one simple screen made for phones. It keeps you signed in.")
    if is_on_phone():
        st.link_button("Open Phone Version", get_phone_link(user_id), use_container_width=True)
        st.markdown(
            "To open it like an app:\n\n"
            "- **Android:** in Chrome's menu, tap **Add to Home screen**.\n"
            "- **iPhone:** in Safari, tap **Share**, then **Add to Home Screen**. If the new icon asks for a link, copy the one below and paste it there."
        )
    else:
        st.markdown("Open the tracker on your phone and sign in. It will offer the phone version by itself.")
    if st.button("Make a Link to Copy", key="make_phone_link_btn", use_container_width=True):
        st.session_state["_phone_link_to_copy"] = get_phone_link(user_id, fresh=True)
    if st.session_state.get("_phone_link_to_copy"):
        st.code(st.session_state["_phone_link_to_copy"], language=None)
        st.caption(f"Works on one phone, within {WIDGET_SETUP_MINUTES} minutes. It opens your account, so don't share it.")
    render_linked_devices(user_id)


# -----------------------
# Announcements: posted by the admin, shown to everyone until they expire or are dismissed
# -----------------------
ANNOUNCEMENT_MAX_CHARS = 400
ANNOUNCEMENT_LENGTHS = {"Rest of today": 0, "3 days": 3, "1 week": 7, "Until I remove it": None}


@st.cache_data(ttl=60, show_spinner=False)
def _load_announcements() -> List[Dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT id, message, important, created_at, expires_at FROM announcements "
            "WHERE expires_at IS NULL OR expires_at > now() ORDER BY important DESC, created_at DESC"
        )).mappings().all()
    return [dict(row) for row in rows]


def get_active_announcements() -> List[Dict[str, Any]]:
    # The list is reused for up to a minute, so check again for ones that just ended
    now = datetime.now().astimezone()
    return [item for item in _load_announcements() if not item["expires_at"] or item["expires_at"] > now]


def post_announcement(email: str, message: str, important: bool, days: Optional[int]) -> bool:
    message = str(message or "").strip()[:ANNOUNCEMENT_MAX_CHARS]
    if not is_admin_user(email) or not message:
        return False
    expires_at = None
    if days is not None:
        # Ends at midnight, so "3 days" doesn't stop in the middle of a school day
        last_day = get_local_now() + timedelta(days=days + 1)
        expires_at = last_day.replace(hour=0, minute=0, second=0, microsecond=0)
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO announcements (id, message, important, expires_at) VALUES (:id, :m, :i, :e)"),
            {"id": str(uuid.uuid4()), "m": message, "i": important, "e": expires_at},
        )
    _load_announcements.clear()
    return True


def on_remove_announcement(email: str, announcement_id: str) -> None:
    if not is_admin_user(email):
        return
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM announcements WHERE id = :id"), {"id": announcement_id})
    _load_announcements.clear()


def _db_dismiss_announcement_worker(announcement_id: str, user_id: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO announcement_dismissals (announcement_id, user_id) VALUES (:a, :u) ON CONFLICT DO NOTHING"),
            {"a": announcement_id, "u": user_id},
        )


def on_dismiss_announcement(announcement_id: str, user_id: str) -> None:
    st.session_state.setdefault("_dismissed_announcements", set()).add(announcement_id)
    _run_bg_sql(_db_dismiss_announcement_worker, announcement_id, user_id)


def render_announcements(user_id: str) -> None:
    try:
        active = get_active_announcements()
        if active and "_dismissed_announcements" not in st.session_state:
            with engine.connect() as conn:
                rows = conn.execute(text("SELECT announcement_id FROM announcement_dismissals WHERE user_id = :u"), {"u": user_id}).all()
            st.session_state["_dismissed_announcements"] = {row[0] for row in rows}
    except Exception:
        return  # A problem with announcements should never block someone's assignments
    for item in active:
        if item["id"] in st.session_state["_dismissed_announcements"]:
            continue
        c_msg, c_btn = st.columns([8, 1.3])
        with c_msg:
            label = "Important" if item["important"] else "Announcement"
            st.markdown(
                f"<div class='announce-box{' announce-important' if item['important'] else ''}'><b>{label}</b>{safe_html(item['message'])}</div>",
                unsafe_allow_html=True,
            )
        with c_btn:
            st.button("Dismiss", key=f"dismiss_ann_{item['id']}", on_click=on_dismiss_announcement, args=(item["id"], user_id), use_container_width=True)


@dialog_decorator("Announcements")
def show_announcements_dialog(email: str):
    st.caption("Everyone who uses the tracker sees this at the top of the page until it ends or they dismiss it.")
    with st.form("new_announcement_form"):
        message = st.text_area("Message", max_chars=ANNOUNCEMENT_MAX_CHARS, placeholder="e.g. The tracker will be down tonight from 8 to 9 PM.")
        length = st.selectbox("Show it for", list(ANNOUNCEMENT_LENGTHS), index=1)
        important = st.checkbox("Important (red, and shown first)")
        if st.form_submit_button("Post to Everyone", use_container_width=True):
            if post_announcement(email, message, important, ANNOUNCEMENT_LENGTHS[length]):
                safe_rerun("app")
            else:
                st.error("Write a message first.")

    active = get_active_announcements()
    if active:
        st.markdown("**Showing now**")
    for item in active:
        c_msg, c_btn = st.columns([3, 1.2])
        with c_msg:
            ends = item["expires_at"]
            # expires_at is midnight, so the last day it shows is the day before
            until = f"Through {format_mdy((ends.astimezone(get_local_now().tzinfo) - timedelta(minutes=1)).date())}" if ends else "Until you remove it"
            st.markdown(f"<div class='plan-slot-title'>{safe_html(item['message'])}</div><div class='plan-day-sub'>{until}</div>", unsafe_allow_html=True)
        with c_btn:
            st.button("Remove", key=f"remove_ann_{item['id']}", on_click=on_remove_announcement, args=(email, item["id"]), use_container_width=True)


@dialog_decorator("Manage Courses")
def show_manage_courses_dialog(user_id: str):
    courses = list(get_courses_cached(user_id))
    to_remove = []
    for i, c in enumerate(courses):
        col_a, col_b = st.columns([6, 2])
        with col_a:
            st.write(f"• **{c}**")
        with col_b:
            if st.button("Remove", key=f"remove_course_{i}"):
                to_remove.append(c)
    if to_remove:
        _write_courses_file(user_id, [c for c in courses if c not in to_remove])
        safe_rerun("app")
    st.markdown("---")
    new_course = st.text_input("Add a new course", key="new_course_field")
    if st.button("Add Course", key="add_course_button"):
        v = new_course.strip().upper()
        if v and v not in courses:
            courses.append(v)
            _write_courses_file(user_id, courses)
            safe_rerun("app")


# -----------------------
# Isolated @st.fragment Workspaces
# -----------------------
GRID_SORT_OPTIONS = ["Due date", "Priority", "Course"]
ALL_COURSES_LABEL = "All courses"


def sort_tasks(df_tasks: pd.DataFrame, sort_by: str = "Due date") -> pd.DataFrame:
    df_sorted = df_tasks.copy()
    # Undated tasks go last
    df_sorted["_due"] = df_sorted["due_date"].apply(lambda d: parse_date_iso_or_empty(d) or date.max)
    order = {
        "Priority": (["priority", "_due"], [False, True]),
        "Course": (["course", "_due", "priority"], [True, True, False]),
    }.get(sort_by, (["_due", "priority"], [True, False]))
    return df_sorted.sort_values(by=order[0], ascending=order[1], kind="stable").drop(columns=["_due"])


def group_by_due(df_tasks: pd.DataFrame) -> List[Tuple[str, pd.DataFrame]]:
    """Split tasks into due-date groups, keeping their order."""
    today = get_local_now().date()
    due_dates = [parse_date_iso_or_empty(d) for d in df_tasks["due_date"]]
    offsets = pd.Series([(d - today).days if d else None for d in due_dates], index=df_tasks.index, dtype="float64")
    return [
        ("Overdue", df_tasks[offsets < 0]),
        ("Due Today", df_tasks[offsets == 0]),
        ("Due Tomorrow", df_tasks[offsets == 1]),
        ("Next 7 Days", df_tasks[(offsets >= 2) & (offsets <= 7)]),
        ("Later", df_tasks[offsets > 7]),
        ("No Due Date", df_tasks[offsets.isna()]),
    ]


def render_due_strip(df_open: pd.DataFrame) -> None:
    stats_html = "".join(
        f"<div class='due-stat{' due-stat-alert' if label == 'Overdue' and len(df_group) else ''}'>"
        f"<div class='due-stat-num'>{len(df_group)}</div><div class='due-stat-label'>{label}</div></div>"
        for label, df_group in group_by_due(df_open)[:4]
    )
    st.markdown(f"<div class='due-strip'>{stats_html}</div>", unsafe_allow_html=True)


def render_grid_filters(df_grid: pd.DataFrame, key_prefix: str) -> Tuple[pd.DataFrame, str]:
    """Search box, course filter, and sort order. Returns the matching tasks, sorted, and the sort used."""
    course_key = f"{key_prefix}filter_course"
    course_opts = [ALL_COURSES_LABEL] + sorted(df_grid["course"].astype(str).unique())
    if st.session_state.get(course_key) not in course_opts:
        # The filtered course has no tasks left, so go back to showing everything
        st.session_state.pop(course_key, None)

    c_find, c_course, c_sort = st.columns([2, 1.2, 1])
    with c_find:
        query = st.text_input("Search", key=f"{key_prefix}filter_text", placeholder="Title or notes")
    with c_course:
        course = st.selectbox("Course", course_opts, key=course_key)
    with c_sort:
        sort_by = st.selectbox("Sort by", GRID_SORT_OPTIONS, key=f"{key_prefix}filter_sort")

    df_view = df_grid
    if course != ALL_COURSES_LABEL:
        df_view = df_view[df_view["course"] == course]
    words = str(query or "").lower().split()
    if words:
        haystack = (df_view["title"].astype(str) + " " + df_view["notes"].astype(str) + " " + df_view["course"].astype(str)).str.lower()
        df_view = df_view[haystack.apply(lambda txt: all(w in txt for w in words)).astype(bool)]
    return sort_tasks(df_view, sort_by), sort_by


def render_task_cards(df_sorted: pd.DataFrame, user_prio_mode: str, is_light: bool, key_prefix: str) -> None:
    for row_df in [df_sorted.iloc[i:i + 3] for i in range(0, len(df_sorted), 3)]:
        cols = st.columns(3)
        for idx, (_, row) in enumerate(row_df.iterrows()):
            with cols[idx]:
                with st.container(border=True):
                    aid = row.get("id")
                    title = row.get("title") or "Untitled"
                    course = (row.get("course") or "MATH").upper()
                    atype = row.get("atype") or "Homework"
                    due_d = parse_date_iso_or_empty(row.get("due_date"))
                    has_due = bool(str(row.get("due_date") or "").strip() and due_d)
                    due_text = format_mdy(due_d)
                    days_text, _ = days_left(due_d)

                    chk_key = f"{key_prefix}chk_done_{aid}"
                    sel_key = f"{key_prefix}status_sel_{aid}"
                    status = st.session_state.get(sel_key) or row.get("status") or "Not Started"
                    prio_num = priority_to_int(row.get("priority"))
                    prio_label = priority_to_label(prio_num)

                    c_top_a, c_top_b, c_top_c = st.columns([0.55, 3.45, 1.2])
                    with c_top_a:
                        st.checkbox("Done", value=(status == "Done"), key=chk_key, label_visibility="collapsed", on_change=on_checkbox_toggle, args=(aid, chk_key, sel_key))
                    with c_top_b:
                        st.markdown(f"<div class='card-badge'>{get_course_badge_html(course, is_light=is_light)}</div>", unsafe_allow_html=True)
                    with c_top_c:
                        if st.button("Edit", key=f"{key_prefix}edit_btn_{aid}", use_container_width=True):
                            st.session_state["_pending_edit_aid"] = aid
                            safe_rerun("app")

                    st.selectbox("Status", STATUS_OPTIONS, index=STATUS_OPTIONS.index(status) if status in STATUS_OPTIONS else 0, key=sel_key, label_visibility="collapsed", on_change=on_status_change, args=(aid, sel_key, chk_key))
                    st.markdown(f"<div class='card-task-title'>{safe_html(title)}</div>", unsafe_allow_html=True)
                    st.markdown(f"<div class='card-task-meta'>{safe_html(atype)}</div>", unsafe_allow_html=True)

                    eta = str(row.get("eta") or "").strip()
                    notes = str(row.get("notes") or "").strip()
                    eta_snippet = f" &bull; Est: {safe_html(eta)}" if eta else ""
                    due_display = f"Due {due_text} ({days_text}){eta_snippet}" if has_due else f"No due date{eta_snippet}"
                    note_html = ""
                    if notes:
                        note_preview = notes if len(notes) <= 180 else notes[:177] + "..."
                        note_html = f"<div class='card-note-text'>Note: {safe_html(note_preview)}</div>"
                    st.markdown(
                        f"<div class='card-footer-row'>"
                        f"<div class='card-due-text'>{due_display}</div>"
                        f"<div class='prio-{prio_label.lower()}'>Priority: {format_priority_display(prio_num, user_prio_mode)}</div>"
                        f"</div>{note_html}",
                        unsafe_allow_html=True,
                    )


@fragment_decorator
def render_assignment_grid_fragment(user_id: str, view_filter: str, user_prio_mode: str, is_light: bool, key_prefix: str):
    render_assignment_grid(user_id, view_filter, user_prio_mode, is_light, key_prefix)


def render_assignment_grid(user_id: str, view_filter: str, user_prio_mode: str, is_light: bool, key_prefix: str) -> None:
    df_all = get_assignments_cached(user_id)
    if view_filter == "all":
        df_grid = df_all[df_all["status"] != "Done"]
    elif view_filter == "tests":
        df_grid = df_all[(df_all["status"] != "Done") & (df_all["atype"] == "Test & Quizzes")]
    else:
        df_grid = df_all[(df_all["status"] != "Done") & ((df_all["atype"] == "Other") | (df_all["course"] == "OTHER"))]

    if df_grid.empty:
        st.markdown("<div style='padding:45px 0; text-align:center; font-size:0.9rem;' class='card-note-text'>No active assignments in this view.</div>", unsafe_allow_html=True)
        return

    if view_filter == "all":
        render_due_strip(df_grid)
    df_sorted, sort_by = render_grid_filters(df_grid, key_prefix)
    if df_sorted.empty:
        st.markdown("<div style='padding:45px 0; text-align:center; font-size:0.9rem;' class='card-note-text'>No assignments match your search.</div>", unsafe_allow_html=True)
        return
    if view_filter == "all" and sort_by == "Due date":
        for label, df_group in group_by_due(df_sorted):
            if not df_group.empty:
                st.markdown(f"<div class='section-heading'>{label}</div>", unsafe_allow_html=True)
                render_task_cards(df_group, user_prio_mode, is_light, key_prefix)
    else:
        render_task_cards(df_sorted, user_prio_mode, is_light, key_prefix)


# -----------------------
# New Assignments view: an HTML, CSS, and JavaScript page in frontend/assignments/
# -----------------------
assignments_component = components.declare_component("assignments_app", path=str(Path(__file__).parent / "frontend" / "assignments"))


def apply_assignments_app_changes(user_id: str) -> None:
    """Save the changes the page has sent. It resends each one until it sees the matching ack."""
    value = st.session_state.get("assignments_app_component")
    changes = value.get("changes") if isinstance(value, dict) else None
    last_saved = st.session_state.get("_assignments_app_ack", 0)
    for change in changes if isinstance(changes, list) else []:
        n = change.get("n") if isinstance(change, dict) else None
        if not isinstance(n, int) or n <= last_saved:
            continue
        last_saved = n
        st.session_state["_assignments_app_ack"] = n
        if change.get("action") == "add_event":
            st.session_state["_pending_event"] = {"date": str(change.get("id") or "")}
            continue
        if change.get("action") == "edit_event":
            st.session_state["_pending_event"] = {"id": str(change.get("id") or "")}
            continue
        # Only this student's own assignments are in the table, so another id is ignored
        df_all = get_assignments_cached(user_id)
        row = df_all[df_all["id"] == str(change.get("id"))]
        if row.empty:
            continue
        rec, status = row.iloc[0].to_dict(), change.get("status")
        if change.get("action") == "edit":
            st.session_state["_pending_edit_aid"] = rec["id"]
        elif change.get("action") == "status" and status in STATUS_OPTIONS and status != rec.get("status"):
            rec["prev_status"] = rec.get("status") if status == "Done" else status
            rec["status"] = status
            upsert_assignments([rec])
            sync_card_widgets(rec["id"], status)


def _render_assignments_app(user_id: str, email: str, user_prio_mode: str, is_light: bool, theme_css: str) -> None:
    apply_assignments_app_changes(user_id)
    if st.session_state.get("_pending_edit_aid") or st.session_state.get("_pending_event"):
        safe_rerun("app")

    df_all = sort_tasks(get_assignments_cached(user_id))
    df_open, df_done = df_all[df_all["status"] != "Done"], df_all[df_all["status"] == "Done"]
    tasks = []
    for row in pd.concat([df_open, df_done.tail(30)]).to_dict("records"):
        due = parse_date_iso_or_empty(row.get("due_date"))
        course = str(row.get("course") or "GENERAL").upper()
        tasks.append({
            "id": str(row["id"]), "title": str(row.get("title") or "Untitled"), "course": course,
            "color": get_course_colors(course, is_light)[2], "type": str(row.get("atype") or "Homework"),
            "due": due.isoformat() if due else "", "status": str(row.get("status") or "Not Started"),
            "priority": format_priority_display(priority_to_int(row.get("priority")), user_prio_mode),
            "eta": str(row.get("eta") or "").strip(), "notes": str(row.get("notes") or "").strip(),
        })
    events = []
    for ev in get_events_cached(user_id):
        start_t = parse_time_str(ev.get("start"))
        events.append({
            **{k: str(ev.get(k) or "") for k in ("id", "title", "date", "end_date", "start", "end", "notes")},
            "sort": start_t.strftime("%H:%M") if start_t else "",
        })
    assignments_component(
        data={
            "tasks": tasks, "events": events, "today": get_local_now().date().isoformat(), "light": is_light,
            "ack": st.session_state.get("_assignments_app_ack", 0),
            "theme": {k: v.strip() for k, v in re.findall(r"--([a-z-]+):\s*([^;{}]+);", theme_css)},
        },
        key="assignments_app_component",
        default=None,
    )


@fragment_decorator
def render_assignments_app_fragment(user_id: str, email: str, user_prio_mode: str, is_light: bool, theme_css: str):
    render_feature_stage_header("assignments_app", user_id, email)
    if st.toggle("Classic view", key="assignments_classic_view"):
        render_assignment_grid(user_id, "all", user_prio_mode, is_light, "reg_")
        return
    try:
        _render_assignments_app(user_id, email, user_prio_mode, is_light, theme_css)
    except Exception as exc:
        report_feature_error("assignments_app", f"{type(exc).__name__}: {exc}", traceback.format_exc(), email)
        render_assignment_grid(user_id, "all", user_prio_mode, is_light, "reg_")


@fragment_decorator
def render_shs_bell_schedule_fragment(user_id: str, email: str, is_light: bool):
    render_feature_stage_header("shs_bell_schedule", user_id, email)
    shs_cfg = get_shs_cached(user_id)
    now_local = get_local_now()
    today_date = now_local.date()

    st.markdown("<div class='section-heading'>🔔 Simsbury High School Bell Schedule</div>", unsafe_allow_html=True)
    st.caption("Live A/B/C/D/X rotation, Connect Wednesdays, delays, early dismissals, lunch waves, and class countdowns.")

    ctrl1, ctrl2, ctrl3 = st.columns([1.2, 1.1, 1.3])
    with ctrl1:
        selected_date = st.date_input("Select Date", value=today_date, key="shs_bell_date_input")
    detected_info = get_shs_day_info(selected_date, shs_cfg.get("sheet_url", ""))

    with ctrl2:
        letter_opts = ["Auto", "A", "B", "C", "D", "X"]
        override_letter = st.selectbox("Rotation Day", options=letter_opts, index=0, key="shs_letter_override")
    with ctrl3:
        sched_opts = ["Auto"] + SHS_SCHEDULE_TYPES
        override_sched = st.selectbox("Bell Schedule", options=sched_opts, index=0, key="shs_sched_override")

    active_letter = detected_info.get("letter", "A") if override_letter == "Auto" else override_letter
    active_sched = detected_info.get("schedule", "Daily") if override_sched == "Auto" else override_sched
    if override_letter == "X" and override_sched == "Auto":
        active_sched = "X Day"

    with st.expander("⚙️ Customize My Periods, Lunch Waves & Study Hall Rooms", expanded=False):
        user_courses = [c for c in get_courses_cached(user_id) if c != "OTHER"]
        course_choices = ["", "Study Hall", "Free / Unassigned"] + user_courses

        st.markdown("**1. Assign Your Classes (Periods 1 – 8)**")
        p_cols_top = st.columns(4)
        p_cols_bot = st.columns(4)
        new_periods = dict(shs_cfg.get("periods", {}))
        for p_idx in range(1, 9):
            target_col = p_cols_top[p_idx - 1] if p_idx <= 4 else p_cols_bot[p_idx - 5]
            cur_val = str(new_periods.get(str(p_idx), "")).strip()
            opts_for_p = list(course_choices)
            if cur_val and cur_val not in opts_for_p:
                opts_for_p.append(cur_val)
            with target_col:
                new_periods[str(p_idx)] = st.selectbox(
                    f"Period {p_idx}",
                    options=opts_for_p,
                    index=opts_for_p.index(cur_val) if cur_val in opts_for_p else 0,
                    key=f"shs_p_sel_{p_idx}",
                    format_func=lambda x: x if x else "— Unassigned —",
                )

        st.markdown("**2. Lunch Wave by Letter Day (L1, L2, or L3)**")
        l_cols = st.columns(5)
        new_lunches = dict(shs_cfg.get("lunches", {"A": "L2", "B": "L2", "C": "L2", "D": "L2", "X": "L2"}))
        lunch_opts = ["L1", "L2", "L3"]
        for idx_l, l_day in enumerate(["A", "B", "C", "D", "X"]):
            cur_l = new_lunches.get(l_day, "L2")
            with l_cols[idx_l]:
                new_lunches[l_day] = st.selectbox(
                    f"{l_day} Day Lunch",
                    options=lunch_opts,
                    index=lunch_opts.index(cur_l) if cur_l in lunch_opts else 1,
                    key=f"shs_lunch_{l_day}",
                )

        st.markdown("**3. Study Hall Room Number by Letter Day (Optional)**")
        r_cols = st.columns(5)
        new_rooms = dict(shs_cfg.get("study_rooms", {"A": "", "B": "", "C": "", "D": "", "X": ""}))
        for idx_r, r_day in enumerate(["A", "B", "C", "D", "X"]):
            with r_cols[idx_r]:
                new_rooms[r_day] = st.text_input(
                    f"{r_day} Study Rm",
                    value=str(new_rooms.get(r_day, "")),
                    placeholder="e.g. 214",
                    key=f"shs_room_{r_day}",
                )

        st.markdown("**4. Live SHS Calendar Spreadsheet Link (Optional)**")
        new_sheet_url = st.text_input(
            "Google Sheet URL (supports 2-month SHS calendar grids & date lists)",
            value=str(shs_cfg.get("sheet_url", "")),
            placeholder="https://docs.google.com/spreadsheets/d/...",
            key="shs_sheet_url_input",
        )

        sc1, sc2 = st.columns([2, 1])
        with sc1:
            if st.button("Save My SHS Schedule", key="save_shs_cfg_btn", use_container_width=True):
                clean_url = new_sheet_url.strip()
                updated_shs = dict(shs_cfg)
                updated_shs.update({
                    "lunches": new_lunches,
                    "periods": new_periods,
                    "study_rooms": new_rooms,
                    "sheet_url": clean_url,
                })
                _write_shs_config(user_id, updated_shs)
                if clean_url:
                    fetch_live_shs_spreadsheet_map.clear()
                    test_map = fetch_live_shs_spreadsheet_map(clean_url)
                    if "__ERROR__" in test_map:
                        st.error(test_map["__ERROR__"]["note"])
                    elif test_map:
                        st.success(f"Saved & synced {len(test_map)} school days from your spreadsheet!")
                    else:
                        st.warning("Saved settings, but no calendar dates were matched in the spreadsheet.")
                else:
                    st.success("Saved your personalized SHS bell schedule!")
                safe_rerun("app")
        with sc2:
            if st.button("Refresh Calendar Sync", key="refresh_shs_sheet_btn", use_container_width=True):
                clean_url = new_sheet_url.strip() or str(shs_cfg.get("sheet_url", "")).strip() or get_default_shs_sheet_url()
                if clean_url and clean_url != str(shs_cfg.get("sheet_url", "")).strip():
                    updated_shs = dict(shs_cfg)
                    updated_shs["sheet_url"] = clean_url
                    _write_shs_config(user_id, updated_shs)
                fetch_live_shs_spreadsheet_map.clear()
                if clean_url:
                    test_map = fetch_live_shs_spreadsheet_map(clean_url)
                    if "__ERROR__" in test_map:
                        st.error(test_map["__ERROR__"]["note"])
                    elif test_map:
                        st.success(f"Synced {len(test_map)} school days from spreadsheet!")
                    else:
                        st.warning("Connected to sheet, but 0 calendar dates were parsed.")
                else:
                    st.info("Paste your Google Sheet URL above first, then click Refresh Calendar Sync.")
                safe_rerun("app")

    if active_letter in ("NO SCHOOL", "WEEKEND") and override_letter == "Auto":
        note_str = detected_info.get("note") or ("Weekend" if active_letter == "WEEKEND" else "No School")
        st.markdown(
            f"<div class='ai-day-card' style='text-align:center; padding:26px;'>"
            f"<div style='font-size:1.25rem; font-weight:800; margin-bottom:6px;'>🎉 {note_str}</div>"
            f"<div class='card-note-text'>No classes scheduled for {selected_date.strftime('%A, %B %d, %Y')}. Select a rotation day above to preview any bell schedule.</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        return

    day_lunch_wave = shs_cfg.get("lunches", {}).get(active_letter, "L2")
    blocks = build_shs_bell_blocks(
        letter_day=active_letter,
        schedule_type=active_sched,
        lunch_wave=day_lunch_wave,
        period_classes=shs_cfg.get("periods", {}),
        study_rooms=shs_cfg.get("study_rooms", {}),
    )

    now_mins = now_local.hour * 60 + now_local.minute
    is_today = (selected_date == today_date)
    live_banner_msg = ""
    active_block_idx = -1

    if is_today and blocks:
        parsed_ranges: List[Tuple[int, int]] = []
        for b in blocks:
            st_t, en_t = parse_time_str(b["start"]), parse_time_str(b["end"])
            if st_t and en_t:
                parsed_ranges.append((st_t.hour * 60 + st_t.minute, en_t.hour * 60 + en_t.minute))
            else:
                parsed_ranges.append((-1, -1))

        first_start = parsed_ranges[0][0]
        last_end = parsed_ranges[-1][1]
        if first_start > 0 and now_mins < first_start:
            live_banner_msg = f"⏰ First bell ({blocks[0]['class_name']}) starts in {first_start - now_mins} mins ({blocks[0]['start']})"
        elif last_end > 0 and now_mins >= last_end:
            live_banner_msg = "✅ School day complete!"
        else:
            for idx_b, (b_s, b_e) in enumerate(parsed_ranges):
                if b_s <= now_mins < b_e:
                    active_block_idx = idx_b
                    mins_left = b_e - now_mins
                    live_banner_msg = f"🟢 In Session: {blocks[idx_b]['label']} ({blocks[idx_b]['class_name']}) — {mins_left} min{'s' if mins_left != 1 else ''} remaining"
                    break
                if idx_b + 1 < len(parsed_ranges):
                    next_s = parsed_ranges[idx_b + 1][0]
                    if b_e <= now_mins < next_s:
                        mins_to_next = next_s - now_mins
                        live_banner_msg = f"🚶 Passing Time — {blocks[idx_b + 1]['label']} ({blocks[idx_b + 1]['class_name']}) starts in {mins_to_next} min{'s' if mins_to_next != 1 else ''}"
                        break

    dropped_txt = SHS_DROPPED_PERIODS.get(active_letter, "")
    note_extra = f" • {detected_info['note']}" if detected_info.get("note") else ""
    src_label = detected_info.get("source", "Calendar")
    live_banner_html = (
        f"<div style='font-weight:800; font-size:0.86rem; color:var(--accent-readable) !important;'>{live_banner_msg}</div>"
        if live_banner_msg
        else ""
    )

    st.markdown(
        f"<div class='ai-day-card'>"
        f"<div class='ai-day-header'>"
        f"<div><span class='ai-day-title'>{active_letter} DAY — {active_sched}</span> <span class='slot-meta-text'>({dropped_txt}{note_extra})</span></div>"
        f"<div class='day-time-badge'>Lunch: {day_lunch_wave} &bull; Source: {src_label}</div>"
        f"</div>"
        f"{live_banner_html}"
        f"</div>",
        unsafe_allow_html=True,
    )

    for idx_b, b in enumerate(blocks):
        is_active = (idx_b == active_block_idx)
        row_cls = "bell-row bell-row-active" if is_active else "bell-row"
        live_tag = "<span class='bell-live-tag'>LIVE NOW</span>" if is_active else ""
        ann_tag = "<span class='slot-meta-text'> &bull; 📢 Announcements</span>" if b.get("ann") == "1" else ""
        room_tag = f"<span class='slot-meta-text'> &bull; 📍 {b['room']}</span>" if b.get("room") else ""
        lunch_style = "opacity: 0.92;" if b.get("is_lunch") == "1" else ""

        st.markdown(
            f"<div class='{row_cls}' style='{lunch_style}'>"
            f"<div style='display:flex; align-items:center; flex-wrap:wrap; gap:6px;'>"
            f"<span class='bell-period-badge'>{b['label']}</span>"
            f"{get_course_badge_html(b['class_name'], is_light=is_light)}"
            f"{room_tag}{ann_tag}{live_tag}"
            f"</div>"
            f"<div style='display:flex; align-items:center; gap:8px;'>"
            f"<span class='slot-badge'>{b['start']} – {b['end']}</span>"
            f"<span class='slot-meta-text'>({b['mins']})</span>"
            f"</div>"
            f"</div>",
            unsafe_allow_html=True,
        )


def render_busy_switch(user_id: str, block_id: Optional[str], key: str, label: str, off: Optional[Dict[str, str]], single_day: date, today: date, disabled: bool = False) -> None:
    """A switch that's normally on. Turning it off shows the choices for how long."""
    # The saved schedule decides what these show, so a finished off period goes back to on by itself
    st.session_state[f"{key}_on"] = off is None
    st.toggle(label, key=f"{key}_on", on_change=on_busy_switch, args=(user_id, block_id, key), disabled=disabled)
    if off is None or disabled:
        return
    day_label = "Off only for today" if single_day == today else f"Off only for {single_day.strftime('%a, %b')} {single_day.day}"
    choices = {"on": "Keep it on", "until": "Off until a date", "always": "Off until I turn it back on", "day": day_label}
    st.session_state[f"{key}_choice"] = off["mode"]
    st.radio(
        f"How long to turn off: {label}", list(choices), key=f"{key}_choice", format_func=choices.get, label_visibility="collapsed",
        on_change=on_busy_choice, args=(user_id, block_id, key, single_day.isoformat()),
    )
    if off["mode"] == "until":
        st.session_state[f"{key}_date"] = date.fromisoformat(off["date"])
        st.date_input("Turns back on", key=f"{key}_date", min_value=today + timedelta(days=1), on_change=on_busy_until_date, args=(user_id, block_id, key))


def render_busy_times(user_id: str, show_switches: bool = True) -> None:
    user_schedule = list(get_schedule_cached(user_id))
    today = get_local_now().date()
    # The switch for all of them is saved on every item, so any one of them can answer for the rest
    paused = get_busy_off(user_schedule[0], "paused", today) if user_schedule else None
    st.markdown("<div class='section-heading stack-on-phone'>Busy Times</div>", unsafe_allow_html=True)
    st.caption("Add practices, clubs, or anything else that repeats every week.")

    with st.form("add_schedule_event_form", clear_on_submit=True):
        s_title = st.text_input("What is it?", placeholder="e.g. Robotics, Practice")
        s_day = st.selectbox("Day", DAYS_OF_WEEK)
        c_time1, c_time2 = st.columns(2)
        with c_time1:
            s_start_raw = st.text_input("Starts", value="3:30 PM", key="sched_start_input")
        with c_time2:
            s_end_raw = st.text_input("Ends", value="5:00 PM", key="sched_end_input")

        if st.form_submit_button("Add Busy Time", use_container_width=True):
            st_time, end_time = parse_time_str(s_start_raw), parse_time_str(s_end_raw)
            if not s_title.strip():
                st.error("Give it a name first.")
            elif not st_time or not end_time:
                st.error("Write times like 3:30 PM.")
            elif end_time <= st_time:
                st.error("The end time needs to be after the start time.")
            else:
                user_schedule.append({
                    "id": str(uuid.uuid4()), "day": s_day, "title": s_title.strip(),
                    "start": st_time.strftime("%I:%M %p").lstrip("0"),
                    "end": end_time.strftime("%I:%M %p").lstrip("0"),
                    **({"paused": paused} if paused else {}),
                })
                _write_schedule_file(user_id, user_schedule)

    def _week_order(item: Dict[str, Any]) -> Tuple[int, time]:
        day = item.get("day")
        return (DAYS_OF_WEEK.index(day) if day in DAYS_OF_WEEK else 7, parse_time_str(item.get("start")) or time(0, 0))

    if show_switches and user_schedule:
        render_busy_switch(user_id, None, "busy_all", "Plan around busy times", paused, today, today)

    for idx, item in enumerate(sorted(user_schedule, key=_week_order)):
        b_id = item.get("id", str(idx))
        col_item_a, col_item_b = st.columns([3, 1.4])
        with col_item_a:
            st.markdown(
                f"<div class='plan-slot-title'>{safe_html(item.get('title'))}</div>"
                f"<div class='plan-day-sub'>{item.get('day')}, {item.get('start')} – {item.get('end')}</div>",
                unsafe_allow_html=True,
            )
        with col_item_b:
            st.button("Remove", key=f"del_sched_{b_id}", on_click=on_remove_schedule_block, args=(user_id, b_id), use_container_width=True)
        next_day = next_busy_date(item, today)
        if show_switches and next_day:
            # With everything switched off, the single switches wait until the main one is back on
            all_off = bool(paused) and paused["mode"] == "always"
            render_busy_switch(user_id, b_id, f"busy_{b_id}", "Counts in my plan", get_busy_off(item, "off", today), next_day, today, disabled=all_off)


def render_daily_limits(user_id: str) -> None:
    stored_limits = get_max_work_cached(user_id)
    with st.expander("Daily time limits", expanded=False):
        st.caption("The most schoolwork you want planned each day.")
        opts = [0, 15, 30, 45, 60, 90, 120, 150, 180, 210, 240, 300]
        limit_cols = st.columns(2)
        new_limits = {}
        for d_idx, d_name in enumerate(DAYS_OF_WEEK):
            with limit_cols[d_idx % 2]:
                cur_val = stored_limits.get(d_name, 60)
                new_limits[d_name] = st.selectbox(
                    d_name, options=opts, index=opts.index(cur_val) if cur_val in opts else 4, key=f"p_limit_{d_name}",
                    format_func=lambda x: format_mins_to_hrs_mins(x) if x else "Day off",
                )
        if new_limits != stored_limits:
            _write_max_work_config(user_id, new_limits)


def render_plan_hero(today_slots: List[Dict[str, Any]], done_count: int) -> None:
    left, total = len(today_slots), len(today_slots) + done_count
    if left:
        mins_left = sum(s.get("eta_mins", 0) for s in today_slots)
        title = f"{left} {'thing' if left == 1 else 'things'} to do today"
        sub = f"About {format_mins_to_hrs_mins(mins_left)}" + (f" left. {done_count} of {total} done." if done_count else ". Check things off as you go.")
    elif done_count:
        title, sub = "Today's plan is done", f"You finished {done_count} of {total}."
    else:
        title, sub = "Nothing planned for today", "Here's what's coming up this week."
    bar = f"<div class='plan-bar'><div class='plan-bar-fill' style='width:{round(100 * done_count / total)}%;'></div></div>" if total else ""
    st.markdown(f"<div class='plan-hero'><div class='plan-hero-title'>{title}</div><div class='plan-hero-sub'>{sub}</div>{bar}</div>", unsafe_allow_html=True)


def render_plan_day(day_label: str, busy: List[str], slots: List[Dict[str, Any]], show_times: bool, user_id: str, user_prio_mode: str, is_light: bool) -> None:
    with st.container(border=True):
        total_txt = format_mins_to_hrs_mins(sum(s.get("eta_mins", 0) for s in slots)) if slots else "Free"
        busy_html = f"<div class='plan-busy'>Busy: {safe_html(', '.join(busy))}</div>" if busy else ""
        st.markdown(
            f"<div class='plan-day-head'><span class='plan-day-name'>{day_label}</span><span class='plan-day-sub'>{total_txt}</span></div>{busy_html}",
            unsafe_allow_html=True,
        )
        for idx_slot, s in enumerate(slots):
            s_key = s.get("slot_key")
            c_chk, c_text = st.columns([0.5, 9.5])
            with c_chk:
                st.checkbox("Done Today", value=False, key=f"chk_{s_key}_{idx_slot}", label_visibility="collapsed", on_change=on_daily_slot_check, args=(s_key, s.get("title"), s, user_id))
            with c_text:
                when = f"{s['time'].replace(' - ', ' – ')} &bull; " if show_times else ""
                st.markdown(
                    f"<div class='plan-slot-title'>{safe_html(s['title'])}</div>"
                    f"<div class='plan-slot-meta'>{get_course_badge_html(s['course'], is_light=is_light)} &nbsp;{when}"
                    f"{format_mins_to_hrs_mins(s.get('eta_mins', 0))} &bull; {format_priority_display(priority_to_int(s.get('priority')), user_prio_mode)} priority</div>",
                    unsafe_allow_html=True,
                )


def render_weekly_plan(user_id: str, email: str, user_prio_mode: str, is_light: bool) -> None:
    render_feature_stage_header("ai_study_planner", user_id, email)
    today = get_local_now().date()
    df_tasks = get_assignments_cached(user_id)

    undo_state = st.session_state.get("_undo_slot_state")
    if undo_state:
        if (get_local_now() - undo_state["time"]).total_seconds() < 15:
            u_col1, u_col2 = st.columns([4.2, 1.2])
            with u_col1:
                st.markdown(f"<div class='undo-toast-box'><span style='font-size:0.84rem;'>Finished <b>{safe_html(undo_state['title'])}</b></span></div>", unsafe_allow_html=True)
            with u_col2:
                st.button("Undo", key="btn_undo_slot", on_click=on_undo_daily_slot, args=(user_id,), use_container_width=True)
        else:
            st.session_state.pop("_undo_slot_state", None)

    # Rebuild when something changed, or when the saved plan is from an earlier day
    if "_ai_plan_result" not in st.session_state or st.session_state.get("_ai_plan_date") != today:
        st.session_state["_ai_plan_result"] = generate_ai_study_plan(df_tasks, get_schedule_cached(user_id), max_daily_mins_config=get_max_work_cached(user_id))
        st.session_state["_ai_plan_date"] = today
    plan_res = st.session_state["_ai_plan_result"]

    if plan_res.get("status") == "no_tasks":
        st.markdown("<div class='plan-hero'><div class='plan-hero-title'>Your plan starts here</div><div class='plan-hero-sub'>Add an assignment with <b>+ Task</b> and it will be placed on a day that works.</div></div>", unsafe_allow_html=True)
        return
    if plan_res.get("status") == "all_done":
        st.markdown("<div class='plan-hero'><div class='plan-hero-title'>You're all caught up</div><div class='plan-hero-sub'>Every assignment is marked done.</div></div>", unsafe_allow_html=True)
        return

    completed = get_completed_slots_cached(user_id)
    days = []
    for offset in range(7):
        day_date = today + timedelta(days=offset)
        day_data = plan_res["plan"].get(DAYS_OF_WEEK[day_date.weekday()], {})
        slots = [s for s in day_data.get("slots", []) if s.get("slot_key") not in completed]
        date_txt = f"{day_date.strftime('%A, %b')} {day_date.day}"
        label = f"Today, {date_txt}" if offset == 0 else (f"Tomorrow, {date_txt}" if offset == 1 else date_txt)
        days.append((label, day_data.get("busy", []), slots))

    render_plan_hero(days[0][2], sum(1 for k in completed if str(k).endswith(today.isoformat())))

    ctrl_col1, ctrl_col2 = st.columns([1, 1])
    with ctrl_col1:
        show_times = st.toggle("Show times", value=True, key="toggle_show_time_slots")
    with ctrl_col2:
        st.button("Update Plan", key="btn_gen_ai_plan", on_click=on_refresh_plan, use_container_width=True)

    placed_ids = {s.get("task_id") for d in plan_res["plan"].values() for s in d.get("slots", [])} | {s.get("task_id") for s in completed.values()}
    df_open = df_tasks[df_tasks["status"] != "Done"]
    unplaced = [str(t) for t in df_open.loc[~df_open["id"].isin(placed_ids), "title"]]
    if unplaced:
        names = ", ".join(unplaced[:4]) + (f", and {len(unplaced) - 4} more" if len(unplaced) > 4 else "")
        st.markdown(f"<div class='plan-note'><b>Not planned yet:</b> {safe_html(names)}. There wasn't enough free time. Try raising a daily time limit or shortening the estimate.</div>", unsafe_allow_html=True)

    for label, busy, slots in days:
        render_plan_day(label, busy, slots, show_times, user_id, user_prio_mode, is_light)


@fragment_decorator
def render_schedule_and_ai_fragment(user_id: str, email: str, user_prio_mode: str, is_light: bool):
    if not is_feature_enabled_for_user("ai_study_planner", email):
        render_busy_times(user_id, show_switches=False)  # Only the planner uses them
        return
    col_plan, col_setup = st.columns([2, 1], gap="large")
    # Setup runs first so a new busy time or limit is already in the plan below
    with col_setup:
        render_busy_times(user_id)
        render_daily_limits(user_id)
    with col_plan:
        render_weekly_plan(user_id, email, user_prio_mode, is_light)


@fragment_decorator
def render_completed_recovery_fragment(user_id: str, email: str, is_light: bool):
    render_feature_stage_header("completed_recovery", user_id, email)
    df_all = get_assignments_cached(user_id)
    st.markdown("<div class='section-heading'>Completed & Recovery Center</div>", unsafe_allow_html=True)
    st.caption("Tasks you checked off today or finished before their due date can be restored right here.")

    completed_slots_dict = get_completed_slots_cached(user_id)
    st.markdown("#### Today's Completed Study Sessions")
    if completed_slots_dict:
        for s_key, s_info in list(completed_slots_dict.items()):
            rc1, rc2 = st.columns([5.5, 1.5])
            with rc1:
                st.markdown(f"<div class='recovery-card'><div>{get_course_badge_html(s_info.get('course', 'GENERAL'), is_light=is_light)} &nbsp; <span class='slot-title-text'>{safe_html(s_info.get('title', 'Session'))}</span> <span class='slot-meta-text'>({s_info.get('day_name', '')} • {s_info.get('time', '')})</span></div></div>", unsafe_allow_html=True)
            with rc2:
                st.button("Undo / Restore", key=f"rec_slot_{s_key}", on_click=restore_single_daily_slot, args=(s_key, user_id), use_container_width=True)
    else:
        st.caption("No daily study slots have been checked off today.")

    st.markdown("---")
    st.markdown("#### Completed Assignments (Not Yet Expired)")
    df_done = df_all[df_all["status"] == "Done"]
    if not df_done.empty:
        for _, row in df_done.iterrows():
            aid = row.get("id")
            due_d = parse_date_iso_or_empty(row.get("due_date"))
            rc1, rc2 = st.columns([5.5, 1.5])
            with rc1:
                st.markdown(f"<div class='recovery-card'><div>{get_course_badge_html(row.get('course', 'GENERAL'), is_light=is_light)} &nbsp; <span class='slot-title-text'>{safe_html(row.get('title', 'Assignment'))}</span> <span class='slot-meta-text'>({f'Due {format_mdy(due_d)}' if due_d else 'No due date'} • {row.get('atype', 'Homework')})</span></div></div>", unsafe_allow_html=True)
            with rc2:
                st.button("Restore Task", key=f"rec_task_{aid}", on_click=restore_single_assignment, args=(row.to_dict(),), use_container_width=True)
    else:
        st.caption("No completed assignments waiting in recovery.")


# -----------------------
# Main Application Entry
# -----------------------
def main():
    user = st.session_state.get("user")
    if not user:
        render_terminal_auth_page()
        return

    user_id = user.get("id")
    email = user.get("email", "")
    hydrate_user_session(user_id)

    theme_enabled = is_feature_enabled_for_user("theme_studio", email)
    prio_scales_enabled = is_feature_enabled_for_user("custom_priority_scales", email)
    shs_enabled = is_feature_enabled_for_user("shs_bell_schedule", email)
    ai_enabled = is_feature_enabled_for_user("ai_study_planner", email)
    recovery_enabled = is_feature_enabled_for_user("completed_recovery", email)

    theme_cfg = get_theme_cached(user_id) if theme_enabled else dict(DEFAULT_THEME_CONFIG)
    is_light = (theme_cfg.get("mode", "Dark") == "Light")
    theme_css = build_theme_css(theme_cfg)
    st.markdown(theme_css, unsafe_allow_html=True)

    user_prio_mode = (get_prio_cached(user_id) or "Low / Medium / High") if prio_scales_enabled else "Low / Medium / High"
    shs_cfg = get_shs_cached(user_id)

    # Admin System Crash / Error Alert Banner
    if is_admin_user(email):
        unresolved_errs = get_unresolved_feature_errors()
        if unresolved_errs:
            latest_err = unresolved_errs[0]
            st.markdown(
                f"<div class='crash-alert-box'>"
                f"<div style='font-weight:800; font-size:0.88rem;'>🚨 Feature Error Alert ({len(unresolved_errs)} active) — {latest_err.get('feature_name')}</div>"
                f"<div style='font-size:0.80rem; margin-top:2px;'><b>Error:</b> {latest_err.get('error_msg')}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            ec1, ec2 = st.columns([2, 1])
            with ec1:
                if st.button("🔍 Inspect Error & Logs in Inbox", key="top_inspect_err_btn", use_container_width=True):
                    show_admin_feedback_inbox_dialog(user_id, email)
            with ec2:
                if st.button("✅ Dismiss Alert", key="top_dismiss_err_btn", use_container_width=True):
                    resolve_feature_error(str(latest_err["id"]))
                    safe_rerun("app")

    # Header Toolbar
    col_brand, col_actions = st.columns([1.85, 3.15])
    with col_brand:
        creator_tag = " &bull; Creator Mode" if is_admin_user(email) else ""
        st.markdown(
            f"""
            <div class='header-brand-box'>
                <div style='display:flex; align-items:center; gap:9px;'>
                    <svg width='24' height='24' viewBox='0 0 24 24' fill='none' xmlns='http://www.w3.org/2000/svg'>
                        <rect x='2' y='3' width='12' height='12' rx='2' fill='currentColor' opacity='0.45'/>
                        <rect x='6' y='7' width='12' height='12' rx='2' fill='currentColor' opacity='0.75'/>
                        <rect x='10' y='11' width='12' height='12' rx='2' fill='currentColor'/>
                    </svg>
                    <span class='app-title'>Assignment Tracker</span>
                </div>
                <div class='app-subtitle'>{email} &bull; System: <span class='accent-text'>{user_prio_mode}</span>{creator_tag}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    unread_fb_count = get_unread_feedback_count(user_id, email)
    inbox_btn_label = f"Inbox ({unread_fb_count})" if (is_admin_user(email) and unread_fb_count > 0) else (
        "Inbox" if is_admin_user(email) else (f"Feedback ({unread_fb_count})" if unread_fb_count > 0 else "Feedback")
    )

    toolbar_specs: List[Tuple[str, str, str]] = [("add", "\\+ Task", "top_add_btn")]
    events_enabled = is_feature_enabled_for_user("assignments_app", email)  # They show in that view's calendar
    if events_enabled:
        toolbar_specs.append(("event", "\\+ Event", "top_event_btn"))
    if is_admin_user(email):
        toolbar_specs.append(("releases", "Releases", "top_releases_btn"))
        toolbar_specs.append(("announce", "Announce", "top_announce_btn"))
    toolbar_specs.append(("courses", "Courses", "top_courses_btn"))
    # Everyone else sees the button only once the widget server is connected
    widget_enabled = is_feature_enabled_for_user("home_widget", email) and (bool(get_widget_api_url()) or is_admin_user(email))
    if widget_enabled:
        toolbar_specs.append(("widget", "Widget", "top_widget_btn"))
    phone_enabled = is_feature_enabled_for_user("phone_version", email) and (bool(get_widget_api_url()) or is_admin_user(email))
    if phone_enabled:
        toolbar_specs.append(("phone", "Phone", "top_phone_btn"))
    if prio_scales_enabled:
        prio_lbl = "Priority 🧪" if (is_feature_in_beta("custom_priority_scales") and not is_admin_user(email)) else "Priority"
        toolbar_specs.append(("prio", prio_lbl, "top_prio_btn"))
    if theme_enabled:
        thm_lbl = "Theme 🧪" if (is_feature_in_beta("theme_studio") and not is_admin_user(email)) else "Theme"
        toolbar_specs.append(("theme", thm_lbl, "top_theme_btn"))
    toolbar_specs.extend([
        ("updates", "Updates", "top_updates_btn"),
        ("feedback", inbox_btn_label, "top_feedback_btn"),
        ("signout", "Sign Out", "top_signout_btn"),
    ])

    clicked_actions: Dict[str, bool] = {}
    with col_actions:
        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        btn_cols = st.columns(len(toolbar_specs))
        for idx_btn, (act_id, act_lbl, act_key) in enumerate(toolbar_specs):
            with btn_cols[idx_btn]:
                clicked_actions[act_id] = st.button(act_lbl, key=act_key, use_container_width=True)

    # Today's Date + Live SHS Rotation Pill Banner
    now_local = get_local_now()
    if shs_enabled:
        shs_today_info = get_shs_day_info(now_local.date(), shs_cfg.get("sheet_url", ""))
        t_letter = shs_today_info.get("letter", "A")
        t_sched = shs_today_info.get("schedule", "Daily")
        if t_letter == "WEEKEND":
            shs_pill_text = "SHS: Weekend"
        elif t_letter == "NO SCHOOL":
            shs_pill_text = f"SHS: No School ({shs_today_info.get('note', 'Holiday')})"
        else:
            sched_tag = f" • {t_sched}" if t_sched != "Daily" else ""
            shs_pill_text = f"SHS: {t_letter} Day{sched_tag}"

        st.markdown(
            f"<div class='date-banner'>Today's Date: {now_local.strftime('%A, %B %d, %Y')} "
            f"<span class='shs-day-pill'>{shs_pill_text}</span></div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"<div class='date-banner'>Today's Date: {now_local.strftime('%A, %B %d, %Y')}</div>",
            unsafe_allow_html=True,
        )

    if clicked_actions.get("signout"):
        sign_out_user()
        return

    if phone_enabled and get_phone_version_url():
        render_phone_suggestion(user_id)
    render_announcements(user_id)

    # Modal Routing
    pending_edit_aid = st.session_state.pop("_pending_edit_aid", None)
    pending_event = st.session_state.pop("_pending_event", None)
    prefill_fb = st.session_state.pop("_open_feedback_prefill", None)
    seen_ver = get_seen_updates_cached(user_id)

    all_feats = get_all_registered_features()
    global_statuses = get_global_feature_statuses()
    seen_releases = get_seen_releases_cached(user_id)
    newly_released_for_user = [
        fk for fk, st_val in global_statuses.items()
        if st_val == "released" and fk in all_feats and fk not in seen_releases
    ]

    if clicked_actions.get("add"):
        show_add_assignment_dialog(user_id, user_prio_mode)
    elif clicked_actions.get("event") and events_enabled:
        show_event_dialog(user_id, {"date": now_local.date().isoformat()})
    elif clicked_actions.get("releases") and is_admin_user(email):
        show_feature_release_panel_dialog(email)
    elif clicked_actions.get("announce") and is_admin_user(email):
        show_announcements_dialog(email)
    elif pending_edit_aid:
        show_edit_assignment_dialog(user_id, pending_edit_aid, user_prio_mode)
    elif pending_event:
        show_event_dialog(user_id, pending_event)
    elif clicked_actions.get("courses"):
        show_manage_courses_dialog(user_id)
    elif clicked_actions.get("widget") and widget_enabled:
        st.session_state.pop("_widget_script", None)
        show_widget_dialog(user_id, email)
    elif clicked_actions.get("phone") and phone_enabled:
        st.session_state.pop("_phone_link_to_copy", None)
        show_phone_dialog(user_id, email)
    elif clicked_actions.get("prio") and prio_scales_enabled:
        show_prio_config_dialog(user_id, email)
    elif clicked_actions.get("theme") and theme_enabled:
        show_theme_dialog(user_id, email)
    elif clicked_actions.get("updates"):
        show_updates_dialog(user_id, email, is_first_time=False)
    elif clicked_actions.get("feedback") or prefill_fb:
        if is_admin_user(email):
            show_admin_feedback_inbox_dialog(user_id, email)
        else:
            show_feedback_dialog(user_id, email, prefill_cat=prefill_fb or "")
    elif seen_ver != CURRENT_APP_VERSION:
        show_updates_dialog(user_id, email, is_first_time=True)
    elif newly_released_for_user and not is_admin_user(email):
        show_public_release_dialog(user_id, newly_released_for_user)
    elif not get_courses_cached(user_id):
        show_welcome_courses_dialog(user_id)
    elif prio_scales_enabled and get_prio_cached(user_id) is None:
        show_prio_config_dialog(user_id, email)

    # Top Navigation Pill Bar
    sched_tab_label = "Planner" if ai_enabled else "Weekly Schedule"
    nav_options = ["Assignments", "Tests & Quizzes", "Other", sched_tab_label]
    if shs_enabled:
        nav_options.append("SHS Bell Schedule")
    if recovery_enabled:
        nav_options.append("Completed & Recovery")

    if st.session_state.get("main_workspace_nav") not in nav_options:
        st.session_state.pop("main_workspace_nav", None)
    active_view = st.radio("Workspace Navigation", nav_options, horizontal=True, label_visibility="collapsed", key="main_workspace_nav")

    if active_view == "Assignments" and is_feature_enabled_for_user("assignments_app", email):
        render_assignments_app_fragment(user_id, email, user_prio_mode, is_light, theme_css)
    elif active_view == "Assignments":
        render_assignment_grid_fragment(user_id, "all", user_prio_mode, is_light, "reg_")
    elif active_view == "Tests & Quizzes":
        render_assignment_grid_fragment(user_id, "tests", user_prio_mode, is_light, "tst_")
    elif active_view == "Other":
        render_assignment_grid_fragment(user_id, "other", user_prio_mode, is_light, "oth_")
    elif active_view == sched_tab_label:
        render_schedule_and_ai_fragment(user_id, email, user_prio_mode, is_light)
    elif active_view == "SHS Bell Schedule" and shs_enabled:
        render_shs_bell_schedule_fragment(user_id, email, is_light)
    elif active_view == "Completed & Recovery" and recovery_enabled:
        render_completed_recovery_fragment(user_id, email, is_light)


if __name__ == "__main__":
    main()
