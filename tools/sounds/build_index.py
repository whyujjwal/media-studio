"""Build the unified sound index: every sound the toolkit can play, described and measured.

    ms sounds build            (runs this in envs/earshot; ~10 minutes, renders earshot takes)

Sources:
  - SFX Kit (models/sfx-kit): 320 designed WAVs with rich data (use_for, sync point, level, ...).
  - earshot (envs/earshot): 922 designs; one canonical take of each is rendered (seed 0, 48 kHz
    16-bit mono) into models/sound-index/earshot/ so it can be placed like a file.
  - sfx-synth: the 7 procedural presets, rendered once.

Every file is then measured the same way (onset, peak, loudest-150 ms level, brightness, decay),
classified into on-screen "moments", an intensity and a character, and written to
models/sound-index/index.json plus a readable catalogue.md and by-moment/ folders of symlinks.
"""
import json
import os
import re
import subprocess
import sys
import time

import numpy as np
import soundfile as sf

ROOT = os.environ.get("MS_ROOT") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KIT = os.path.join(ROOT, "models", "sfx-kit")
OUT = os.path.join(ROOT, "models", "sound-index")
SR = 48000

# ---------------------------------------------------------------- moment taxonomy
# What happens on screen -> words that mean a sound suits it. Order matters only for display.
MOMENTS = {
    "text-in": "Text, a word, an icon or a card appears",
    "element-out": "Something disappears or leaves",
    "slide": "Something slides, moves or sweeps across",
    "transition": "A cut or scene change",
    "impact": "Something lands, settles or hits",
    "title-slam": "A big title or statement slams in",
    "logo-sting": "Logo reveal / end card signature",
    "build-up": "Tension building into a reveal (riser)",
    "drop": "Something falls, descends or powers down",
    "count-up": "A number counting up or a bar growing",
    "number-land": "A number or value landing",
    "list-step": "List items or steps appearing one by one",
    "highlight": "A highlight, sparkle or positive reveal",
    "success": "Done, correct, confirmed",
    "error": "Wrong, failed, warning",
    "notification": "A message or alert arrives",
    "click": "A button press, tap or toggle",
    "typing": "Typing or keypresses",
    "swipe": "A finger swiping on a screen",
    "zoom": "Zooming in or out",
    "bounce": "Bouncing, springing, spinning",
    "transform": "A shape grows, shrinks or morphs",
    "writing": "Writing, drawing, ticking",
    "money": "Prices, payments, coins",
    "time": "Clocks, timers, countdowns",
    "tech": "Data, scanning, processing, AI",
    "glitch": "Glitches, static, hacks",
    "celebration": "Wins, confetti, applause",
    "phone": "Phones buzzing or ringing",
    "foley": "Physical objects handled: paper, boxes, doors, footsteps",
    "ambience": "A background bed or room tone",
    "music": "Short musical loops or notes",
}
RULES = [  # (moment, regex over all text fields)
    ("text-in", r"\b(appear|appears|pop(s|ping)? (in|into)|pop-in|text|title card|icon|card|caption|bubble|reveal(s)? (a|an|the) (word|card|icon))\b"),
    ("element-out", r"\b(disappear|vanish|pop(s)? out|leav(e|es|ing)|exit|poof|dissolv)"),
    ("slide", r"\b(slide|slides|sliding|swoosh|sweep|swish|whoosh|move across|pan|fly|flying|pass(es|ing)? by)\b"),
    ("transition", r"\b(transition|scene change|cut(s)? between|whip|wipe|into the cut)\b"),
    ("impact", r"\b(land(s|ing)?|impact|hit|thud|settle|collid|drop(s)? onto|knock|stamp)\b"),
    ("title-slam", r"\b(slam|title|trailer|cinematic|big reveal|statement)\b"),
    ("logo-sting", r"\b(logo|sting|stinger|end card|signature|brand)\b"),
    ("build-up", r"\b(rise|riser|rising|build|swell|anticipation|tension)\b"),
    ("drop", r"\b(fall|faller|falling|descend|power(s)? down|sub drop|down sweep)\b"),
    ("count-up", r"\b(count(s|ing)?[- ]up|counter|progress|bar(s)? grow|loading|tally)\b"),
    ("number-land", r"\b(number(s)? land|value lands|total|result)\b"),
    ("list-step", r"\b(step|list|bullet|one by one|sequence)\b"),
    ("highlight", r"\b(shimmer|sparkle|twinkle|glint|highlight|magic|ding|positive reveal)\b"),
    ("success", r"\b(success|confirm|done|complete|correct|saved|win|achievement|level up)\b"),
    ("error", r"\b(error|fail|failure|wrong|denied|warning|alert|negative|buzzer)\b"),
    ("notification", r"\b(notif|message|alert|incoming|chat|mail|ping)\b"),
    ("click", r"\b(click|tap|press|button|toggle|switch|hover|select)\b"),
    ("typing", r"\b(typ(e|ing)|keyboard|keypress|key press|keystroke)\b"),
    ("swipe", r"\b(swipe|scroll|carousel|flick)\b"),
    ("zoom", r"\b(zoom)\b"),
    ("bounce", r"\b(bounce|spring|boing|spin|wobble)\b"),
    ("transform", r"\b(grow|shrink|morph|stretch|inflate|fill|transform|expand)\b"),
    ("writing", r"\b(writ(e|ing)|pen|pencil|marker|chalk|draw|tick mark|check ?mark|scribble)\b"),
    ("money", r"\b(coin|cash|money|till|register|purchase|pay|price|card tap)\b"),
    ("time", r"\b(clock|tick(ing|s)?|timer|countdown|alarm|stopwatch)\b"),
    ("tech", r"\b(scan|process|data|digital|computer|ai|robot|beep|interface|hologram|tech)\b"),
    ("glitch", r"\b(glitch|static|hack|breach|corrupt|distort|bitcrush)\b"),
    ("celebration", r"\b(applause|confetti|party|firework|celebrat|cheer|popper)\b"),
    ("phone", r"\b(phone|vibrat|ring(ing|tone)?|dial)\b"),
    ("foley", r"\b(paper|page|book|box|door|footstep|step on|fabric|cloth|glass|wood|metal|plastic|scissors|tape|zip|water|liquid|pour|bag)\b"),
    ("ambience", r"\b(ambien|bed|room tone|atmos|rain|wind|crowd|cafe|forest|city|traffic|loop)\b"),
    ("music", r"\b(music|melod|chord|arpegg|loop|beat|drum)\b"),
]
MOODS = {
    "playful": r"\b(playful|fun|cartoon|bouncy|cute|quirky|bubbl|toy|family|game)\b",
    "premium": r"\b(premium|elegant|luxur|glass|bell|refined|minimal|understated|soft, elegant)\b",
    "tech": r"\b(tech|digital|data|saas|software|electronic|synth|futur|interface|ai)\b",
    "calm": r"\b(calm|soft|gentle|airy|subtle|quiet|warm|caring)\b",
    "energetic": r"\b(energetic|punchy|bold|hard|big|aggressive|confident|launch|trailer|massive)\b",
    "cinematic": r"\b(cinematic|trailer|epic|dramatic|boom|thunder|film)\b",
    "organic": r"\b(real|natural|wood|paper|water|acoustic|recorded|foley)\b",
}


def text_of(*parts):
    out = []
    for p in parts:
        if isinstance(p, (list, tuple)):
            out += [str(x) for x in p]
        elif p:
            out.append(str(p))
    return " ".join(out).lower()


def classify(blob, extra=()):
    moments = list(extra) + [m for m, rx in RULES if re.search(rx, blob) and m not in extra]
    moods = [m for m, rx in MOODS.items() if re.search(rx, blob)]
    return moments, moods


# ---------------------------------------------------------------- measurement
def _biquad(kind, fc, q, gain_db, sr):
    a = 10 ** (gain_db / 40)
    w = 2 * np.pi * fc / sr
    al = np.sin(w) / (2 * q)
    cw = np.cos(w)
    if kind == "shelf":  # RBJ high shelf
        sa = 2 * np.sqrt(a) * al
        b = [a * ((a + 1) + (a - 1) * cw + sa), -2 * a * ((a - 1) + (a + 1) * cw), a * ((a + 1) + (a - 1) * cw - sa)]
        den = [(a + 1) - (a - 1) * cw + sa, 2 * ((a - 1) - (a + 1) * cw), (a + 1) - (a - 1) * cw - sa]
    else:  # RBJ high pass
        b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]
        den = [1 + al, -2 * cw, 1 - al]
    return np.array(b) / den[0], np.array(den) / den[0]


def kweight(x, sr):
    """BS.1770 K-weighting: a +4 dB high shelf near 1.7 kHz, then a 38 Hz high pass."""
    from scipy.signal import lfilter
    for kind, fc, q, g in (("shelf", 1681.97, 0.7072, 4.0), ("hp", 38.13, 0.5003, 0.0)):
        b, a = _biquad(kind, fc, q, g, sr)
        x = lfilter(b, a, x)
    return x


def measure(path):
    """Onset, peak, loudest-150 ms RMS level, sample peak, brightness and decay of one file."""
    x, sr = sf.read(path, always_2d=True)
    x = x.mean(axis=1)
    n = len(x)
    dur = n / sr
    if n == 0 or not np.any(x):
        return {"duration": round(dur, 3), "silent": True}
    hop = max(1, int(sr * 0.005))
    win = max(hop, int(sr * 0.010))
    frames = [x[i:i + win] for i in range(0, max(1, n - win), hop)]
    env = np.array([np.sqrt(np.mean(f ** 2)) + 1e-12 for f in frames])
    env_db = 20 * np.log10(env)
    top = env_db.max()
    onset_i = int(np.argmax(env_db > top - 30))
    peak_i = int(np.argmax(env_db))
    after = np.where(env_db[peak_i:] < top - 30)[0]
    decay = (after[0] * hop / sr) if len(after) else (n / sr - peak_i * hop / sr)
    w150 = int(sr * 0.150)
    if n > w150:
        c = np.cumsum(np.concatenate([[0.0], x ** 2]))
        loud = np.sqrt(((c[w150:] - c[:-w150]) / w150).max())
    else:
        loud = np.sqrt(np.mean(x ** 2))
    # Loudest 150 ms, K-weighted (ITU-R BS.1770), in LUFS; mono counted on both speakers, the
    # same scale as the SFX Kit's level.lufs. This is what the sound designer levels with.
    k = kweight(x, sr) ** 2
    if n > w150:
        ck = np.cumsum(np.concatenate([[0.0], k]))
        kms = ((ck[w150:] - ck[:-w150]) / w150).max()
    else:
        kms = k.mean()
    lufs150 = -0.691 + 10 * np.log10(2 * kms + 1e-12)
    spec = np.abs(np.fft.rfft(x[: min(n, sr * 4)] * np.hanning(min(n, sr * 4))))
    freqs = np.fft.rfftfreq(min(n, sr * 4), 1 / sr)
    centroid = float((spec * freqs).sum() / (spec.sum() + 1e-12))
    return {
        "duration": round(dur, 3),
        "onset": round(onset_i * hop / sr, 3),
        "peak": round(peak_i * hop / sr, 3),
        "decay": round(float(decay), 3),
        "loud150_db": round(20 * np.log10(loud + 1e-12), 1),
        "lufs150": round(float(lufs150), 1),
        "peak_dbfs": round(20 * np.log10(np.abs(x).max() + 1e-12), 1),
        "brightness_hz": int(centroid),
    }


def intensity_of(m, hint=None):
    if hint in ("soft", "light", "subtle", "gentle"):
        return "soft"
    if hint in ("hard", "strong", "heavy", "massive", "big"):
        return "hard"
    if hint in ("medium", "firm", "clear", "mid"):
        return "medium"
    lv = m.get("loud150_db", -30)
    return "soft" if lv < -24 else "hard" if lv > -16 else "medium"


def character_of(m):
    b = m.get("brightness_hz", 2000)
    return "dark" if b < 900 else "bright" if b > 3500 else "neutral"


# ---------------------------------------------------------------- sources
KIT_ID_RULES = [  # first match wins: the kit's own naming is the most reliable signal
    (r"countup|progress|bar-grow|decrease", "count-up"), (r"number-land", "number-land"), (r"tone-step", "list-step"),
    (r"^sting-", "logo-sting"), (r"riser", "build-up"), (r"faller|-fall-|sub-drop", "drop"), (r"reverse-whoosh", "transition"),
    (r"whoosh|swish|zip-", "slide"), (r"^pop-.*-in$|bubble|materialise|appear-flip", "text-in"),
    (r"^pop-.*-out$|poof|dissolve|vanish", "element-out"), (r"^impact-", "impact"), (r"^cinematic-|^boom-|bass-", "title-slam"),
    (r"^shimmer-|tone-ding", "highlight"), (r"notification-success", "success"), (r"notification-(error|failure|denied|warning)", "error"),
    (r"notification-", "notification"), (r"^click-|toggle", "click"), (r"^keyboard-", "typing"), (r"^swipe-", "swipe"),
    (r"zoom", "zoom"), (r"bounce|spring|spin", "bounce"), (r"^transform-", "transform"), (r"^writing-", "writing"),
    (r"chart-reveal", "highlight"),
]


def kit_primary(sid):
    for rx, m in KIT_ID_RULES:
        if re.search(rx, sid):
            return m
    return None


EARSHOT_FAMILY = {  # family prefix -> primary moment, where the kind alone would mislead
    "logo": "logo-sting", "sting": "logo-sting", "intro": "logo-sting", "outro": "logo-sting",
    "success": "success", "purchase": "success", "win": "celebration", "level_up": "celebration", "applause": "celebration",
    "error": "error", "lose": "error", "warning": "error", "notify": "notification", "message": "notification",
    "send": "notification", "receive": "notification", "toggle": "click", "button": "click", "tap": "click",
    "type": "typing", "key": "typing", "keyboard": "typing", "step": "foley", "footstep": "foley",
    "clock": "time", "timer": "time", "coin": "money", "cash": "money", "glitch": "glitch", "scan": "tech",
    "riser": "build-up", "rise": "build-up", "reverse": "transition", "swipe": "swipe", "pop": "text-in",
}


def kit_records():
    data = json.load(open(os.path.join(KIT, "sounds.json")))
    recs = []
    cat_moment = {"whooshes": "slide", "swishes-and-zips": "slide", "swipes": "swipe", "reverse-whooshes": "transition",
                  "risers-and-fallers": "build-up", "bounce-spin-zoom": "bounce", "impacts": "impact",
                  "cinematic-hits": "title-slam", "booms-and-bass": "title-slam", "pops": "text-in",
                  "appear-and-vanish": "text-in", "shape-changes": "transform", "interface": "click", "keyboard": "typing",
                  "writing-and-drawing": "writing", "phone": "phone", "mechanical": "foley", "foley": "foley",
                  "everyday-props": "foley", "notifications": "notification", "tones": "list-step", "shimmers": "highlight",
                  "logo-stings": "logo-sting", "celebration": "celebration", "time": "time", "money": "money",
                  "digital": "tech", "data": "count-up"}
    for s in data["sounds"]:
        path = os.path.join(KIT, s["file"])
        blob = text_of(s["id"], s["name"], s["category"], s["description"], s.get("use_for"), s.get("tags"))
        primary = kit_primary(s["id"]) or cat_moment.get(s["category"], "foley")
        moments, moods = classify(blob, [primary])
        recs.append({
            "id": f"kit:{s['id']}", "source": "sfx-kit", "licence": "CC0-1.0",
            "file": os.path.relpath(path, ROOT), "name": s["name"], "category": s["category"],
            "description": s["description"], "use_for": s.get("use_for", []), "avoid_for": s.get("avoid_for", []),
            "tags": s.get("tags", []), "primary": primary, "moments": moments, "moods": moods,
            "sync_at": s.get("sync", {}).get("at", 0.0), "sync_meets": s.get("sync", {}).get("meets"),
            "fits_seconds": s.get("fits_seconds"), "under_voiceover_db": s.get("under_voiceover_db", -4),
            "pairs_with": [p.get("category") for p in s.get("pairs_with", [])], "adapt_rate": s.get("adapt", {}).get("rate"),
            "_intensity_hint": (s.get("level") or {}).get("tier") or (s.get("variant") or {}).get("intensity"),
        })
    return recs


def earshot_records(log):
    from earshot import api
    raw = subprocess.run([os.path.join(ROOT, "envs", "earshot", "bin", "earshot"), "sounds", "--json"],
                         capture_output=True, text=True, check=True).stdout
    items = json.loads(raw)["sounds"]
    dest = os.path.join(OUT, "earshot")
    os.makedirs(dest, exist_ok=True)
    recs = []
    for k, it in enumerate(items):
        fname = it["id"].replace("/", "__") + ".wav"
        path = os.path.join(dest, fname)
        if not os.path.exists(path):
            try:
                api.make(sound=it["id"], out=path, seed=0, sr=SR, bits=16, mono=True)
            except Exception as e:  # a design that cannot render alone is skipped, not fatal
                log(f"  skip {it['id']}: {e}")
                continue
        if k % 50 == 0:
            log(f"  earshot {k}/{len(items)}")
        kind = it.get("kind") or ""
        blob = text_of(it["id"], kind, it.get("says"), it.get("uses"), it.get("tags"), it.get("voice"), it.get("material"))
        kind_moment = {"whoosh": "slide", "click": "click", "tick": "click", "tap": "click", "pop": "text-in",
                       "hit": "impact", "thud": "impact", "boom": "title-slam", "rise": "build-up", "fall": "drop",
                       "stinger": "logo-sting", "chime": "success", "zap": "tech", "bed": "ambience", "texture": "ambience",
                       "pad": "ambience", "music": "music", "object": "foley", "noise": "foley", "note": "music", "figure": "music"}
        fam = it["id"].split("/")[0]
        primary = EARSHOT_FAMILY.get(fam) or kind_moment.get(kind) or "foley"
        if kind == "whoosh" and "reverse" in it["id"]:
            primary = "transition"
        moments, moods = classify(blob, [primary])
        recs.append({
            "id": f"earshot:{it['id']}", "source": "earshot", "licence": "earshot output (free for any use)",
            "file": os.path.relpath(path, ROOT), "name": it["id"], "category": kind,
            "description": "; ".join(it.get("says") or []), "use_for": it.get("uses") or [], "avoid_for": [],
            "tags": (it.get("tags") or []) + ([it["voice"]] if it.get("voice") else []) + ([it["material"]] if it.get("material") else []),
            "primary": primary, "moments": moments, "moods": moods, "loop": bool(it.get("loop")), "pitch": it.get("pitch"),
            "regenerate": f"ms earshot make --sound {it['id']} -o new.wav  (a fresh take)",
        })
    return recs


def synth_records(log):
    dest = os.path.join(OUT, "sfx-synth")
    os.makedirs(dest, exist_ok=True)
    py = os.path.join(ROOT, "envs", "sfx", "bin", "python")
    presets = {"tick": ("click", "a short tick"), "pop": ("text-in", "a small pop"), "whoosh": ("slide", "a synthetic whoosh"),
               "ping": ("notification", "a clean ping"), "stamp": ("impact", "a stamp-like thud"),
               "riser": ("build-up", "a synthetic riser"), "sting": ("logo-sting", "a short synthetic sting")}
    recs = []
    if not os.path.exists(py):
        return recs
    for p, (moment, desc) in presets.items():
        path = os.path.join(dest, f"{p}.wav")
        if not os.path.exists(path):
            subprocess.run([py, os.path.join(ROOT, "tools", "sfx", "synth.py"), p, "--out", path, "--seed", "0"], check=True, capture_output=True)
        recs.append({"id": f"synth:{p}", "source": "sfx-synth", "licence": "own code (MIT)", "file": os.path.relpath(path, ROOT),
                     "name": p, "category": "synth", "description": desc, "use_for": [desc], "avoid_for": ["finished pieces: prefer SFX Kit"],
                     "tags": ["synthetic"], "primary": moment, "moments": [moment], "moods": ["tech"]})
    return recs


def finish(r):
    m = measure(os.path.join(ROOT, r["file"]))
    r["measured"] = m
    hint = r.pop("_intensity_hint", None)
    r["intensity"] = intensity_of(m, hint)
    r["character"] = character_of(m)
    r["duration"] = m.get("duration")
    if "sync_at" not in r:
        # Risers meet the moment at their end; everything else at its loudest point.
        r["sync_at"] = round(m.get("duration", 0) - 0.02, 3) if r["moments"][:1] == ["build-up"] else m.get("peak", 0.0)
        r["sync_meets"] = "end" if r["moments"][:1] == ["build-up"] else "peak"
    if not r.get("fits_seconds") and r["moments"][:1] in (["slide"], ["transition"], ["swipe"], ["zoom"]):
        d = m.get("duration", 0.5)
        r["fits_seconds"] = [round(d * 0.5, 2), round(d * 1.4, 2)]
    if "under_voiceover_db" not in r:
        r["under_voiceover_db"] = -8 if r["moments"][:1] in (["title-slam"], ["ambience"], ["music"]) else -5
    return r


def write_catalogue(recs):
    by = {m: [] for m in MOMENTS}
    for r in recs:
        by.setdefault(r["primary"], []).append(r)
    lines = ["# Sound index", "", f"{len(recs)} sounds from SFX Kit, earshot and sfx-synth, grouped by what happens on screen.",
             "Search: `ms sounds find \"<moment or words>\" [--moment M] [--intensity soft|medium|hard] [--mood M]`.",
             "Place a sound so its sync point meets the moment: start = moment - sync_at.", ""]
    for m, label in MOMENTS.items():
        rs = sorted(by.get(m, []), key=lambda r: (r["source"] != "sfx-kit", r["intensity"], r["id"]))
        if not rs:
            continue
        lines += [f"## {m}: {label} ({len(rs)})", "", "| id | len | sync | intensity | character | description |", "|---|---|---|---|---|---|"]
        for r in rs:
            lines.append(f"| `{r['id']}` | {r['duration']:.2f}s | {r['sync_at']:.2f} | {r['intensity']} | {r['character']} | {(r['description'] or '')[:90]} |")
        lines.append("")
    open(os.path.join(OUT, "catalogue.md"), "w").write("\n".join(lines))
    # by-moment/ folders of relative symlinks, for browsing in Finder.
    bm = os.path.join(OUT, "by-moment")
    if os.path.isdir(bm):
        for d in os.listdir(bm):
            for f in os.listdir(os.path.join(bm, d)):
                os.unlink(os.path.join(bm, d, f))
            os.rmdir(os.path.join(bm, d))
    for m, rs in by.items():
        if not rs:
            continue
        d = os.path.join(bm, m)
        os.makedirs(d, exist_ok=True)
        for r in rs:
            link = os.path.join(d, r["id"].replace(":", "__").replace("/", "__") + os.path.splitext(r["file"])[1])
            if not os.path.lexists(link):
                os.symlink(os.path.relpath(os.path.join(ROOT, r["file"]), d), link)


def main():
    t0 = time.time()
    log = lambda s: print(s, flush=True)
    os.makedirs(OUT, exist_ok=True)
    recs = []
    log("SFX Kit...")
    recs += kit_records()
    log("earshot (renders a canonical take of each design the first time)...")
    recs += earshot_records(log)
    log("sfx-synth...")
    recs += synth_records(log)
    log(f"measuring {len(recs)} files...")
    recs = [finish(r) for r in recs]
    index = {"version": 1, "built": time.strftime("%Y-%m-%d"), "moments": MOMENTS, "count": len(recs),
             "placement_rule": "start = moment - sync_at; lower by under_voiceover_db when speech plays",
             "sounds": recs}
    json.dump(index, open(os.path.join(OUT, "index.json"), "w"), indent=1)
    write_catalogue(recs)
    counts = {}
    for r in recs:
        counts[r["source"]] = counts.get(r["source"], 0) + 1
    log(f"index: {len(recs)} sounds {counts} in {time.time() - t0:.0f}s -> {os.path.relpath(OUT, ROOT)}/index.json, catalogue.md, by-moment/")


if __name__ == "__main__":
    sys.exit(main())
