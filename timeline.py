#!/usr/bin/env python3
"""From one bad program to the whole break-in: follows it through Windows logs and prints a timeline.

python timeline.py LOGS.zip "*cod.3aka3.scr" > timeline.md      # LOGS: JSON lines from Sysmon, as in OTRF's Security-Datasets

A program belongs to the break-in when
  1. it is the one you name, or a program of the break-in started it
  2. it runs or opens a script or program that the break-in wrote before (so it is found again after a restart)
  3. it names a server that the break-in talks to
  4. it is a remote-control service that starts on another machine within a minute of a connection from the break-in
"""
import datetime as dt
import fnmatch
import html
import json
import pathlib
import re
import sys
import zipfile

KEEP = {1, 3, 8, 10, 11, 13, 23, 4104, 7045}
REMOTE = {"wsmprovhost.exe": "PowerShell from another machine", "psexesvc.exe": "PsExec from another machine"}
RUNS = r"\.(?:exe|scr|bat|cmd|ps1|vbs|js|dll|lnk)\b"
NOISE = re.compile(r"__PSScriptPolicyTest|ModuleAnalysisCache|\\CustomDestinations\\|\\Recent\\|\\Microsoft\\Crypto\\|__MACOSX|\\Local\\Temp\\\w{8}\\|\\RES\w+\.tmp|Z{8}|\\Internet Settings\\|\\Cache\b|\\assembly\\|StartupProfileData|\\bam\\State\\|\\UserAssist\\|\\MuiCache\\|\\Notifications\\Data\\|EulaAccepted", re.I)
BORING = re.compile(r"^(#|@\{|\{|prompt$|exit$|\$global|Set-Alias|cd )|^[^\n]*###PSLOC|ConvertFrom-StringData", re.I)


def base(path):
    return (path or "").replace("/", "\\").rsplit("\\", 1)[-1]


def rows(path):
    """One JSON object per line, from a zip or a plain file."""
    path = pathlib.Path(path)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                with z.open(name) as f:
                    yield from f
    else:
        with open(path, "rb") as f:
            yield from f


def load(path):
    """Only the events that the timeline needs, in order of time. Returns them and the number of all events."""
    out, total, shift = [], 0, None
    for line in rows(path):
        e = json.loads(line)
        total += 1
        sysmon = e.get("SourceName") == "Microsoft-Windows-Sysmon"
        n = int(e["EventID"])
        if n not in KEEP or (n < 100) != sysmon:
            continue
        text = e.get("Message") or ""
        if sysmon:   # very long events come without their fields: take them from the text
            e = {**dict(re.findall(r"^(\w+): (.*?)\r?$", text, re.M)), **e}
            when = dt.datetime.fromisoformat(e["UtcTime"])
            shift = shift or round((when - dt.datetime.fromisoformat(e["EventTime"])).total_seconds() / 900) * dt.timedelta(minutes=15)
        elif shift is None:
            continue
        else:        # the other logs use the local time of the machine
            when = dt.datetime.fromisoformat(e["EventTime"]) + shift
        if n == 10 and base(e.get("TargetImage")).lower() != "lsass.exe":
            continue
        out.append({**e, "id": n, "t": when, "host": e["Hostname"].split(".")[0], "guid": e.get("ProcessGuid") or e.get("SourceProcessGuid") or e.get("SourceProcessGUID")})
    out.sort(key=lambda e: e["t"])
    return out, total


def safe(text):
    return re.sub(r"\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b", r"\1[.]\2[.]\3[.]\4", text)   # nobody clicks it by accident


def machines(events):
    """{address: machine name}"""
    return {e["SourceIp"]: e["host"] for e in events if e["id"] == 3 and e.get("Initiated") == "true"}


def follow(events, start):
    """{process: why it belongs to the break-in}"""
    starts, address = [e for e in events if e["id"] == 1], machines(events)
    bad, before = {}, -1
    while len(bad) > before:    # until nothing new is found
        before = len(bad)
        wrote = {}              # (machine, name without its ending) -> first time
        reached, called = [], {}   # (own machine, time), {outside address: first time}
        for e in events:
            if e["guid"] in bad and e["id"] == 11 and re.search(RUNS, e["TargetFilename"] + " ", re.I) and not NOISE.search(e["TargetFilename"]):
                wrote.setdefault((e["host"], base(e["TargetFilename"]).rsplit(".", 1)[0].lower()), e["t"])
            elif e["guid"] in bad and e["id"] == 3 and e["DestinationIp"] not in address:
                called.setdefault(e["DestinationIp"], e["t"])
            elif e["guid"] in bad and e["id"] == 3 and address[e["DestinationIp"]] != e["host"]:
                reached.append((address[e["DestinationIp"]], e["t"]))
        for e in starts:
            if e["guid"] in bad:
                continue
            name = base(e.get("Image")).lower()
            command = e.get("CommandLine") or ""
            opened = {m.lower() for m in re.findall(r"([^\\/\"\s]+)" + RUNS, f"{e.get('Image')} {command} ", re.I)}
            if fnmatch.fnmatch((e.get("Image") or "").lower(), start.lower()):
                bad[e["guid"]] = "the start"
            elif e.get("ParentProcessGuid") in bad:
                bad[e["guid"]] = f"started by {base(e.get('ParentImage'))}"
            elif old := [n for n in opened if len(n) > 4 and wrote.get((e["host"], n), e["t"]) < e["t"]]:
                bad[e["guid"]] = f"uses {old[0]}, written by the break-in"
            elif known := [a for a, t in called.items() if t < e["t"] and re.search(rf"(?<![\d.]){re.escape(a)}(?![\d.])", command)]:
                bad[e["guid"]] = f"names {safe(known[0])}, a server of the break-in"
            elif name in REMOTE and any(h == e["host"] and abs((e["t"] - t).total_seconds()) < 60 for h, t in reached):
                bad[e["guid"]] = REMOTE[name]
    return bad


def timeline(events, bad):
    """(time, machine, program, what, detail). Many files in one folder become one line."""
    who = {e["guid"]: base(e.get("Image")) for e in events if e["id"] == 1 and e["guid"] in bad}
    pid, seen, out, address = {}, {}, [], machines(events)
    names = {p.lower() for p in who.values()}
    for e in events:
        g, n = e["guid"], e["id"]
        if n == 1:
            pid[e["host"], str(e.get("ProcessId"))] = g
        if n == 4104:
            g = pid.get((e["host"], str(e.get("ExecutionProcessID"))))
        if n == 7045:
            path = e.get("ImagePath") or e.get("ServiceFileName") or ""
            if base(path).lower() in names:
                out.append((e["t"], e["host"], "services.exe", "new service", f"{e.get('ServiceName')}: {path}"))
            continue
        if g not in bad:
            continue
        if n == 1:
            if who[g].lower() == "conhost.exe":   # every text window has one
                continue
            what, detail = "start", f"{(e.get('CommandLine') or '').strip()} ({bad[g]})"
        elif n == 3:
            what, detail = "connects to" if e.get("Initiated") == "true" else "is called by", f"{e['DestinationIp']}:{e['DestinationPort']} {address.get(e['DestinationIp'], '')}".strip()
        elif n == 8:
            what, detail = "injects into", base(e["TargetImage"])
        elif n == 10:
            what, detail = "opens memory of", f"lsass.exe, rights {e['GrantedAccess']}"
        elif n == 11:
            what, detail = "writes", e["TargetFilename"]
        elif n == 13:
            what, detail = "registry", f"{e['TargetObject']} = {e.get('Details')}"
        elif n == 23:
            what, detail = "deletes", e["TargetFilename"]
        else:
            what, detail = "script", html.unescape(e.get("ScriptBlockText") or "").strip(" `\r\n")
            if not detail or BORING.search(detail) or int(e.get("MessageNumber") or 1) > 1:
                continue
            if f := re.match(r"function ([\w-]+)", detail):
                detail = f"defines {f[1]}"
        if n != 1 and NOISE.search(detail):
            continue
        key = (g, what, detail.rsplit("\\", 1)[0] if n in (11, 23) else detail)
        if key in seen and (n not in (11, 23) or (e["t"] - out[seen[key]][0]).total_seconds() < 10):
            if n in (11, 23):
                *line, text = out[seen[key]]
                text, _, more = text.partition(" (and ")
                out[seen[key]] = (*line, f"{text} (and {int((more or '0').split()[0]) + 1} more in this folder)")
            continue
        seen[key] = len(out)
        out.append((e["t"], e["host"], who.get(g, ""), what, detail))
    return sorted(out)


def main(path, start):
    events, total = load(path)
    bad = follow(events, start)
    lines = timeline(events, bad)
    print(f"{total:,} events in the logs, {len(bad)} programs of the break-in, {len(lines)} lines. Times are UTC.\n")
    print("| Time | Machine | Program | What | Detail |\n|---|---|---|---|---|")
    for t, host, program, what, detail in lines:
        detail = safe(re.sub(r"\s+", " ", detail))
        tail = re.search(r" \((?:started by|uses|names|the start|and \d+ more|PowerShell from|PsExec from)[^()]*\)$", detail)
        detail = detail if len(detail) < 170 else detail[:130] + "..." + (tail[0] if tail else "")
        print(f"| {t:%H:%M:%S} | {host} | {program} | {what} | `{detail.replace('|', chr(92) + '|').replace('`', '')}` |")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:])
