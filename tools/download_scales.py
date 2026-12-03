#!/usr/bin/env python3
"""Download the files in a saved SharePoint listing (entries.json) to a local staging folder.

Read-only on SharePoint: it only opens the site and downloads files with the signed-in app Chrome profile (same profile
and lock as the Teams/SharePoint readers). Nothing is renamed, moved, deleted or shared. Existing files whose size matches
are skipped, so it can be re-run. Output: <dest>/<student>/<path below student>.

  ~/.venvs/student-feedback-tools/bin/python tools/download_scales.py --site https://rcschool.sharepoint.com/sites/<site> \
      --entries <entries.json> --assignment "Scales 1" --dest ~/Desktop/Teaching/Scales-1-videos [--only "Alex Example"] [--limit N]
"""
import argparse, json, os, re, sys, time, urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import teams_read as T
import sharepoint_listing as L


def safe(part):
    part = re.sub(r"[\x00-\x1f/\\:]", "_", part).strip()
    return part if part and part not in (".", "..") else "_"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", required=True)
    ap.add_argument("--entries", required=True)
    ap.add_argument("--assignment", required=True, help="assignment folder name starts with this")
    ap.add_argument("--dest", required=True)
    ap.add_argument("--only", help="only this student folder")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    origin, site_path = L.check_site_url(a.site)
    entries = [e for e in json.load(open(a.entries))
               if e["path"].split("/")[1].lower().startswith(a.assignment.lower())
               and (not a.only or e["path"].split("/")[0] == a.only)]
    if a.limit:
        entries = sorted(entries, key=lambda e: e["bytes"])[:a.limit]
    dest = Path(a.dest).expanduser()
    from playwright.sync_api import sync_playwright
    T.PROFILE.mkdir(parents=True, exist_ok=True)
    home = origin + site_path + "/"
    done = skipped = 0
    failed = []
    with T.BrowserLock(), sync_playwright() as p:
        ctx = T._launch(p)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(home, wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            if T._host(page.url) in T.LOGIN_HOSTS:
                print(json.dumps({"ok": False, "error": "Sign in to Microsoft in the Chrome window, then run again."}))
                return 1
            for i, e in enumerate(entries, 1):
                parts = e["path"].split("/")
                student, rest = safe(parts[0]), [safe(x) for x in parts[2:]]  # drop the assignment folder level
                out = dest / student / Path(*rest)
                if out.exists() and out.stat().st_size == e["bytes"]:
                    skipped += 1
                    continue
                out.parent.mkdir(parents=True, exist_ok=True)
                ref = urllib.parse.unquote(urllib.parse.urlsplit(e["url"]).path)
                dl = f"{origin}{site_path}/_layouts/15/download.aspx?SourceUrl={urllib.parse.quote(ref, safe='')}"
                tmp = out.with_name(out.name + ".part")
                try:
                    with page.expect_download(timeout=900000) as info:
                        page.evaluate("u => { const a = document.createElement('a'); a.href = u; document.body.appendChild(a); a.click(); a.remove(); }", dl)
                    info.value.save_as(str(tmp))
                    if e["bytes"] and tmp.stat().st_size != e["bytes"]:
                        raise RuntimeError(f"size {tmp.stat().st_size} != listed {e['bytes']}")
                    os.replace(tmp, out)
                    done += 1
                    print(f"[{i}/{len(entries)}] ok {out.relative_to(dest)} {e['bytes']//1000000} MB", flush=True)
                except Exception as ex:
                    failed.append(e["path"])
                    if tmp.exists():
                        tmp.unlink()
                    print(f"[{i}/{len(entries)}] FAILED {e['path']}: {str(ex)[:120]}", flush=True)
        finally:
            ctx.close()
    print(json.dumps({"ok": not failed, "downloaded": done, "skipped_existing": skipped, "failed": failed, "dest": str(dest)}))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
