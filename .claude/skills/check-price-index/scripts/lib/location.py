"""The delivery-location check. Prices depend on the delivery address, so every run reads the location each site
shows and checks it before the site's prices are used. The tool never asks for, sets or changes an address.

  label set (knowledge/config/local_settings.json, or --expect for one run): the location must contain it.
      match    -> pass                        mismatch -> "blocked": stop, tell the user
  no label: the location is compared with the last accepted reading for that site in an earlier run folder.
      first    -> pass, recorded; shown under "Delivery location recorded for the first time"
      same     -> pass
      changed  -> "unverified": stop and show the user the old and the new text; --accept-location <Company>
                  accepts the new one, which is then the reading later runs compare with
  nothing read -> "unverified", as before

Each run keeps what it read in its own status file (location_text, location_ok, location_state, location_previous,
and location_accepted when the user accepted it), so the readings stay in the run folders, out of git.
Sites show a delivery time next to the address ("Dikirim Besok", "10 - 30 Menit Tiba"); location_key drops it, so
only a change of address counts.
"""
import json
import re
from pathlib import Path

from lib.history import run_order
from lib.schema import run_file, save

DELIVERY_TIME = re.compile(r"\b(?:dikirim|hari ini|besok|lusa|tiba|sampai)\b|\b\d+\s*(?:-\s*\d+\s*)?(?:menit|jam)\b", re.I)
STATUS_FILES = (("collect_status.json", lambda d: d.get("sites", {})),     # daily: {"sites": {company: info}}
                ("capture_status.json", lambda d: d))                      # weekly: {company: info}


def clean(text):
    return " ".join(str(text or "").split())


def location_key(text):
    """The part of a location text that names the address: delivery-time words dropped, case and spacing ignored."""
    return clean(DELIVERY_TIME.sub(" ", text or "")).lower()


def assess(text, label=None, previous=None):
    """{text, ok, state, previous} for one site's reading. ok: True pass, False blocked, None unverified."""
    text = clean(text)
    out = {"text": text, "previous": clean(previous) or None}
    if not location_key(text):
        return {**out, "ok": None, "state": "unread"}
    if label:
        ok = label.strip().lower() in text.lower()
        return {**out, "ok": ok, "state": "match" if ok else "mismatch"}
    if not previous:
        return {**out, "ok": True, "state": "first"}
    same = location_key(previous) == location_key(text)
    return {**out, "ok": True if same else None, "state": "same" if same else "changed"}


def site_entries(run_dir):
    """[(status file path, {company: info})] for the status files a run has."""
    out = []
    for name, sites_of in STATUS_FILES:
        path = run_file(run_dir, name)
        if path.exists():
            out.append((path, sites_of(json.loads(path.read_text(encoding="utf-8")))))
    return out


def last_location(company, runs_dir, before):
    """The location text of the latest run before `before` whose reading for this company passed or was accepted,
    or None if there is none."""
    runs_dir = Path(runs_dir)
    if not runs_dir.is_dir():
        return None
    earlier = sorted((p for p in runs_dir.iterdir() if p.is_dir() and run_order(p.name) < run_order(before)),
                     key=lambda p: run_order(p.name), reverse=True)
    for run in earlier:
        for _, sites in site_entries(run):
            info = sites.get(company)
            if isinstance(info, dict) and clean(info.get("location_text")) and (
                    info.get("location_ok") is True or info.get("location_accepted")):
                return info["location_text"]
    return None


def describe(info):
    """Why a site's location did not pass, for the QA report and the weekly stop."""
    text = clean(info.get("location_text"))
    if info.get("location_state") == "changed":
        return f"delivery location changed: was '{clean(info.get('location_previous'))}', now '{text}'"
    if info.get("location_ok") is False:
        return f"location mismatch: '{text}'"
    return f"delivery location not verified ('{text or 'nothing read'}')"


def first_time(sites):
    """{company: text} for the sites whose location was recorded for the first time in this run."""
    return {c: clean(i.get("location_text")) for c, i in sites.items()
            if isinstance(i, dict) and i.get("location_state") == "first"}


def print_first_time(sites):
    recorded = first_time(sites)
    if recorded:
        print("\nDelivery location recorded for the first time (later runs stop if it changes):")
        for company, text in recorded.items():
            print(f"  {company}: {text}")


def mark_accepted(run_dir, companies):
    """Record in the run's status files that the user accepted these sites' unverified or changed location, so later
    runs compare with it. Returns the companies marked."""
    marked = []
    for path, sites in site_entries(run_dir):
        changed = False
        for company in companies:
            info = sites.get(company)
            if isinstance(info, dict) and info.get("location_ok") is None and clean(info.get("location_text")):
                info["location_accepted"] = True
                marked.append(company)
                changed = True
        if changed:
            data = json.loads(path.read_text(encoding="utf-8"))
            target = data.get("sites", {}) if path.name == "collect_status.json" else data
            for company in companies:
                if company in sites and sites[company].get("location_accepted"):
                    target[company]["location_accepted"] = True
            save(path, json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return marked
