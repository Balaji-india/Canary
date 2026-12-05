"""Startup guard of the demo frontend: no telemetry, loopback only, no browser auto-open, no email prompt.

Why: Streamlit 1.66.1 sends browser usage statistics unless `browser.gatherUsageStats` is false, and looks up the
machine's external IP (checkip.amazonaws.com) unless `server.address` is set to a specific address
(`streamlit/net_util.py`, `web/bootstrap.py`). `.streamlit/config.toml` sets all of this, but an environment variable
or a command-line flag overrides a config file, so each page checks the options really in effect and refuses to
render otherwise (design decision 2, change C5). The check is a pure function on a dict, so it is tested without
Streamlit.
"""
from __future__ import annotations

LOOPBACK = ("127.0.0.1", "localhost", "::1")
# option name -> (test, what is required): the values that must be in effect.
REQUIRED = {
    "browser.gatherUsageStats": (lambda v: v is False, "false (no usage statistics)"),
    "server.address": (lambda v: v in LOOPBACK, "127.0.0.1 (loopback only; skips the external-IP lookup)"),
    "server.headless": (lambda v: v is True, "true (no browser auto-open, no email prompt)"),
    "server.showEmailPrompt": (lambda v: v is False, "false"),
}
OPTION_NAMES = tuple(REQUIRED)


def problems(options: dict) -> list[str]:
    """One line per required option that is missing or has an unsafe value. Empty means safe to render."""
    found = []
    for name, (ok, wanted) in REQUIRED.items():
        if name not in options:
            found.append(f"{name}: not set; must be {wanted}")
        elif not ok(options[name]):
            found.append(f"{name} is {options[name]!r}; must be {wanted}")
    return found


def require_safe(st) -> None:
    """Called first by every page (Streamlit opens any page by its own URL, so Home alone is not enough): passes the
    effective options to `problems` and stops the page with an error if any is unsafe. `st` is passed in, so this
    module imports nothing."""
    refused = problems({name: st.get_option(name) for name in OPTION_NAMES})
    if refused:
        st.error("Not shown: the safety settings are not in effect. Start the app from the repo folder with "
                 "`.venv\\Scripts\\python.exe -B -m streamlit run app\\Home.py`.\n\n"
                 + "\n".join(f"- {p}" for p in refused))
        st.stop()
