"""Cloud-Radar für „Daily Clips": läuft auf GitHub Actions alle ~15 Minuten, auch wenn der Mac aus ist.
Prüft die Twitch-Kanäle aus kanaele.txt und schickt eine Push-Nachricht (ntfy) für jeden NEUEN Clip,
der schnell Aufrufe sammelt. Postet nichts und lädt keine Videos – reine Benachrichtigung.
Lokal testen ohne Push:  python3 radar.py --trocken"""
import json, os, subprocess, sys, time, urllib.request, pathlib
from concurrent.futures import ThreadPoolExecutor

SCHWELLE = 80        # Aufrufe pro Stunde, ab der ein Clip als „heiß" gilt
MIN_AUFRUFE = 40     # sehr frische Clips mit Zufallswerten ignorieren
FENSTER_H = 3        # nur Clips der letzten 3 Stunden
HIER = pathlib.Path(__file__).parent
GEMELDET = HIER / "gemeldet.json"
TROCKEN = "--trocken" in sys.argv
TOPIC = os.environ.get("NTFY_TOPIC", "")

kanaele = [z.strip() for z in (HIER / "kanaele.txt").read_text().splitlines() if z.strip() and not z.startswith("#")]
jetzt = time.time()

def clips(kanal):
    out = subprocess.run(["yt-dlp", "--flat-playlist", "--no-warnings", "--print",
                          "%(id)s\t%(title)s\t%(view_count)s\t%(timestamp)s\t%(url)s",
                          f"https://www.twitch.tv/{kanal}/clips?filter=clips&range=24hr"],
                         capture_output=True, text=True, timeout=120).stdout
    res = []
    for z in out.splitlines():
        try:
            i, titel, v, ts, url = z.split("\t"); v, ts = int(v), int(ts)
        except ValueError:
            continue
        alter = max((jetzt - ts) / 3600, 0.25)
        if alter <= FENSTER_H:
            res.append(dict(kanal=kanal, id=i, titel=titel, aufrufe=v, alter=alter, tempo=v / alter, url=url))
    return res

with ThreadPoolExecutor(8) as ex:
    alle = sorted((c for l in ex.map(clips, kanaele) for c in l), key=lambda c: -c["tempo"])

gemeldet = json.loads(GEMELDET.read_text()) if GEMELDET.exists() else {}
gemeldet = {k: t for k, t in gemeldet.items() if jetzt - t < 3 * 86400}   # Liste klein halten
neu = [c for c in alle if c["tempo"] >= SCHWELLE and c["aufrufe"] >= MIN_AUFRUFE and c["id"] not in gemeldet]

print(f"{len(kanaele)} Kanäle, {len(alle)} Clips < {FENSTER_H} h, {len(neu)} neu heiß")
for c in alle[:8]:
    print(f"  {c['tempo']:5.0f}/h  {c['aufrufe']:5d}  vor {c['alter']:.1f} h  [{c['kanal']}] {c['titel'][:60]}")

for c in neu[:5]:
    text = f"{c['kanal']}: {c['titel'][:80]}\n{c['aufrufe']} Aufrufe in {c['alter']:.1f} h ({c['tempo']:.0f}/h). Sag „Radar“."
    if TROCKEN or not TOPIC:
        print("PUSH (nicht gesendet):", text.replace("\n", " | "))
    else:
        req = urllib.request.Request(f"https://ntfy.sh/{TOPIC}", data=text.encode(), method="POST",
                                     headers={"Title": "Heisser Clip", "Tags": "fire", "Click": c["url"], "Priority": "high"})
        urllib.request.urlopen(req, timeout=20)
    gemeldet[c["id"]] = jetzt

if not TROCKEN:
    GEMELDET.write_text(json.dumps(gemeldet))
