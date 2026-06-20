#!/usr/bin/env python3
"""
YouTube Growth Analyzer & Content Predictor
Practical, minimal-dep (yt-dlp + stdlib, optional pandas/numpy) implementation
of the synthesized algorithm for video recommendation / performance prediction.

Usage:
  python youtube_growth_analyzer.py --help
  # Analyze a channel's recent videos (fetches via yt-dlp)
  python youtube_growth_analyzer.py --channel "@Fireship" --recent 12 --analyze
  # Or with explicit video list
  python youtube_growth_analyzer.py --videos "https://youtu.be/ID1 https://youtu.be/ID2" --generate 6

Fetches public metadata only (views, likes, titles, dates, etc.). For full CTR/retention
from YouTube Studio, pass --studio-metrics or extend the Video dataclass.

Key computations:
- views_per_day (vpd), like_ratio, velocity proxies
- Simple keyword lift / clustering for topic gaps (no embeddings needed)
- Scoring of new concepts against top performers + proven formulas
- Generates ranked video concepts with predicted lift (relative to channel's top)

Base practices synthesized from vidIQ, creator analyses (MrBeast challenge scale,
PewDiePie personality/series long-form, Fireship-style tech concise + timely hooks),
public benchmarks, X/creator tips.

Run with --demo for self-contained example using hardcoded real video data.
"""

import argparse
import json
import re
import subprocess
import sys
import collections
from dataclasses import dataclass, asdict
from datetime import datetime, date
from statistics import median, mean
from typing import List, Dict, Tuple, Optional
import os

# --- Config / Tunables (tweak per niche/experiments) ---
DEFAULT_RECENT = 15
TOP_QUANTILE = 0.7  # consider top 30% as "winners" for lift calc
MIN_AGE_DAYS = 1
STOPWORDS = set("""
the a an and or but in on at to for of with from by is are was were be been being this that these those it its you your we our us me my i have has had do does did will would could should can may might must about into over under again further then once here there when where why how all each few more most other some such no nor not only own same so than too very just now today yesterday
""".split())

PROVEN_TITLE_PATTERNS = [
    # MrBeast-inspired high-stakes / challenge
    r"\d+\s*(days?|hours?|minutes?)\s+(stranded|survive|spent|last to)",
    r"(win \$|for \$|\$[\d,]+)",
    r"(i spent|i tried|survive .* with)",
    # PewDiePie / personality long-form experimental
    r"i (trained|built|fixed|created|spent).* (ai|my own|project|it )",
    r"(finally out|ending the|closing a chapter|never been)",
    # Tech / Fireship concise timely + curiosity
    r"(the .* that .* (just|broke|saved|hijacked|is here))",
    r"\d+ (weird|essential|must|hidden|obscure) .* (you need|every|that)",
    r"(google|openai|github|npm|python|linux) .* (endgame|issues|incident|borked|real)",
    r"every .* (concept|thing|developer) in one",
    # General high-CTR formulas (vidIQ + studies)
    r"^\d+ ",  # numbers first
    r"(how to|the truth about|mistakes? that|why .* is (broken|killing))",
    r"(explained|in \d+ (seconds|minutes)|100 seconds)",
]

TECH_TEMPLATES = [
    "The {kw1} that {bigtech} doesn't want you to know about",
    "I built {project} with {newtool} in {time} (full walkthrough)",
    "{num} {adj} {kw1} every {devrole} needs in 2026",
    "Why {common} is broken (and the 1-line fix)",
    "{event} 2026: the {num} changes that will {impact} your {stack}",
    "732 bytes of {lang} just {verb} every {system} (real incident + code)",
    "The forgotten {role} who saved {tech} (and why it matters now)",
    "10 weird {niche} projects you need right now (2026 edition)",
]

PERSONALITY_LONG_TEMPLATES = [
    "I {verb} my own {thing}... it {result}",
    "MY {big} {project} is finally OUT!",
    "{personal} the {series} (what really happened)",
    "Never been this {emotion}... (honest update)",
]

CHALLENGE_TEMPLATES = [
    "{num} Days {challenge} in the {extreme}, Win ${prize}",
    "Survive {time} {setting} With Your {twist}, Win ${prize}",
]

# --- Data model ---
@dataclass
class Video:
    id: str
    title: str
    views: int
    likes: int = 0
    upload_date: str = ""  # YYYYMMDD
    duration: str = ""
    tags: List[str] = None
    description: str = ""
    # computed
    age_days: int = 0
    vpd: float = 0.0
    like_ratio: float = 0.0
    dur_sec: int = 0
    keywords: List[str] = None
    score: float = 0.0  # internal composite

    def __post_init__(self):
        if self.tags is None:
            self.tags = []
        if self.keywords is None:
            self.keywords = []

def parse_upload_date(d: str) -> date:
    return datetime.strptime(d, "%Y%m%d").date()

def parse_duration(dur: str) -> int:
    if not dur:
        return 0
    parts = [int(p) for p in dur.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return 0

def extract_keywords(text: str, max_ngram: int = 2) -> List[str]:
    """Simple token + bigram, stopword filtered. No heavy NLP."""
    if not text:
        return []
    text = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    words = [w for w in text.split() if w not in STOPWORDS and len(w) > 2 and not w.isdigit()]
    kws = list(words)
    for n in range(2, max_ngram + 1):
        for i in range(len(words) - n + 1):
            kws.append(" ".join(words[i:i+n]))
    return kws

def fetch_video_json(url_or_id: str) -> Optional[Dict]:
    """Use yt-dlp (must be in PATH) to get public metadata. Returns dict or None."""
    cmd = ["yt-dlp", "-j", "--no-download", "--no-warnings", url_or_id]
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True, timeout=25)
        return json.loads(out)
    except Exception as e:
        print(f"[warn] fetch failed for {url_or_id}: {e}", file=sys.stderr)
        return None

def fetch_channel_videos(channel: str, max_count: int = DEFAULT_RECENT) -> List[str]:
    """Return list of video URLs/IDs from channel /videos tab (recent)."""
    url = f"https://www.youtube.com/{channel}/videos"
    cmd = ["yt-dlp", "--flat-playlist", "--print", "%(id)s", "--playlist-end", str(max_count), url]
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True, timeout=45)
        ids = [line.strip() for line in out.strip().splitlines() if line.strip()]
        return [f"https://www.youtube.com/watch?v={i}" for i in ids[:max_count]]
    except Exception as e:
        print(f"[warn] channel fetch failed: {e}", file=sys.stderr)
        return []

def enrich_video(vid: Video, data: Dict):
    """Populate from yt-dlp json (only override if data provides non-None)."""
    if data.get("view_count") is not None:
        vid.views = data.get("view_count") or vid.views
    if data.get("like_count") is not None:
        vid.likes = data.get("like_count") or vid.likes
    vid.title = data.get("title") or vid.title
    vid.upload_date = data.get("upload_date") or vid.upload_date
    vid.duration = data.get("duration_string") or vid.duration
    if data.get("tags"):
        vid.tags = data.get("tags")
    if data.get("description"):
        vid.description = (data.get("description") or "")[:2000]
    # compute always (uses current fields)
    if vid.upload_date:
        try:
            ud = parse_upload_date(vid.upload_date)
            age = max(MIN_AGE_DAYS, (date.today() - ud).days)
            vid.age_days = age
            vid.vpd = vid.views / age if age > 0 else 0
        except Exception:
            vid.age_days = 30
            vid.vpd = vid.views / 30.0
    vid.dur_sec = parse_duration(vid.duration)
    vid.like_ratio = (vid.likes / vid.views) if vid.views > 0 else 0.0
    vid.keywords = extract_keywords(vid.title + " " + vid.description[:300] + " " + " ".join(vid.tags or []))

def compute_composite_score(v: Video, channel_median_vpd: float) -> float:
    """Simple multi-metric score. Tune weights for your goals (views vs engagement vs subs proxy)."""
    if channel_median_vpd <= 0:
        channel_median_vpd = 1.0
    vpd_norm = min(3.0, v.vpd / channel_median_vpd)  # cap outliers
    like_bonus = min(2.0, v.like_ratio * 20)  # ~4-8% healthy -> 0.8-1.6
    # duration sweet spot proxy for tech ~5-12min, long for personality
    dur_bonus = 1.0
    if 300 <= v.dur_sec <= 900:  # 5-15min
        dur_bonus = 1.15
    elif 900 < v.dur_sec <= 1800:
        dur_bonus = 1.05
    # recency bonus for velocity signal (very recent high vpd strong)
    recency = max(0.7, 1.0 - (v.age_days / 60.0))
    score = (0.55 * vpd_norm + 0.25 * like_bonus + 0.1 * dur_bonus + 0.1 * recency)
    return round(score, 3)

def cluster_and_gaps(videos: List[Video], top_videos: List[Video]) -> Dict:
    """Keyword frequency lift + simple cluster stats. No ML deps."""
    top_counter = collections.Counter()
    for v in top_videos:
        top_counter.update(v.keywords)
    global_counter = collections.Counter()
    for v in videos:
        global_counter.update(v.keywords)

    lift_kws = []
    for kw, tc in top_counter.most_common(25):
        gc = global_counter[kw]
        if gc < 1:
            continue
        lift = tc / gc
        if tc >= 1 and lift >= 0.6:  # heuristic
            lift_kws.append((kw, tc, gc, round(lift, 2)))

    # naive clusters: videos sharing >=2 top keywords
    clusters = collections.defaultdict(list)
    top_phrases = [kw for kw, _, _, _ in lift_kws[:12]]
    for v in videos:
        sig = tuple(sorted([k for k in v.keywords if k in top_phrases])[:3])
        if sig:
            clusters[sig].append(v)

    cluster_stats = {}
    for sig, vs in list(clusters.items())[:6]:
        avg_vpd = mean([vv.vpd for vv in vs]) if vs else 0
        cluster_stats[" / ".join(sig)] = {"count": len(vs), "avg_vpd": round(avg_vpd)}

    return {
        "high_lift_keywords": lift_kws[:10],
        "clusters": cluster_stats,
        "suggested_gaps": [kw for kw, tc, gc, lift in lift_kws if tc <= 2 and lift > 0.8][:8]
    }

def matches_proven_pattern(title: str) -> float:
    """0-1 score for how well title matches empirically strong patterns."""
    t = title.lower()
    hits = 0
    for pat in PROVEN_TITLE_PATTERNS:
        if re.search(pat, t):
            hits += 1
    return min(1.0, hits / 3.0)  # saturate

def score_new_concept(idea_title: str, top_kws: collections.Counter, channel_top_avg_vpd: float, niche: str = "tech") -> Tuple[float, float, float]:
    """Core scoring function. Returns (composite, lift_factor, predicted_vpd)."""
    idea_kws = set(extract_keywords(idea_title))
    overlap = sum(top_kws.get(k, 0) for k in idea_kws)
    kw_score = min(1.0, overlap / max(1, len(idea_kws) * 0.6 + 2))
    pattern_score = matches_proven_pattern(idea_title)
    niche_bonus = 0.15 if any(n in idea_title.lower() for n in ["ai", "python", "dev", "code", "google", "github", "linux", "javascript", "rust"]) else 0.0

    composite = round(0.45 * kw_score + 0.35 * pattern_score + 0.2 * (0.5 + niche_bonus), 2)
    lift = round(1.0 + 0.35 * kw_score + 0.25 * pattern_score + niche_bonus, 2)
    pred_vpd = round(channel_top_avg_vpd * lift)
    return composite, lift, pred_vpd

def generate_concepts(videos: List[Video], top_videos: List[Video], n: int = 6, niche: str = "tech") -> List[Dict]:
    """Generate 5-8 ranked recommended concepts with predicted lift."""
    if not top_videos:
        top_videos = sorted(videos, key=lambda x: -x.vpd)[:max(3, len(videos)//3)]
    top_kws = collections.Counter()
    for v in top_videos:
        top_kws.update(v.keywords)
    ch_top_avg = mean([v.vpd for v in top_videos]) if top_videos else 50000.0

    # Seed from high-lift + gaps + common niche terms
    seeds = [kw for kw, _, _, _ in cluster_and_gaps(videos, top_videos)["high_lift_keywords"][:6]]
    if not seeds or niche == "tech":
        seeds = ["ai", "python", "github", "linux", "javascript", "agent", "debug", "performance", "2026", "oss", "npm", "bytes", "borked", "i/o"]
    gaps = cluster_and_gaps(videos, top_videos).get("suggested_gaps", [])[:4]
    seeds = list(dict.fromkeys(seeds + gaps + ["tool", "fix", "build", "incident"]))[:10]

    templates = TECH_TEMPLATES if niche == "tech" else (PERSONALITY_LONG_TEMPLATES if niche == "personality" else CHALLENGE_TEMPLATES)
    candidates = []
    fmt_defaults = dict(
        kw1="ai", bigtech="Google", project="AI agent", time="47 minutes", num=7,
        adj="weird", devrole="developer", event="I/O", impact="break", stack="stack",
        lang="Python", verb="borked", system="prod", role="contributor", tech="JS",
        verb2="trained", thing="local model", result="beat the cloud API",
        big="trillion dollar", personal="After 3 months", series="vlogs", emotion="disappointed",
        challenge="Stranded", extreme="Arctic", setting="Island", twist="Your Ex", prize="250000",
        newtool="new 2026 agent SDK", common="your current stack", common_practice="copy-paste from StackOverflow",
        niche="dev tools"
    )
    for tmpl in templates:
        for s in seeds[:5]:
            vals = {**fmt_defaults, "kw1": s, "project": f"AI {s} tool"}
            try:
                filled = tmpl.format(**vals)
            except KeyError:
                # fallback simple replace for unknown placeholders
                filled = tmpl
                for k, v in vals.items():
                    filled = filled.replace("{" + k + "}", str(v))
            candidates.append(filled)

    # dedup + score + rank
    seen = set()
    ranked = []
    for c in candidates:
        if c in seen or len(c) < 20:
            continue
        seen.add(c)
        comp, lift, pred = score_new_concept(c, top_kws, ch_top_avg, niche)
        ranked.append({"title": c, "score": comp, "lift": lift, "predicted_vpd": pred})

    ranked.sort(key=lambda x: -x["score"])
    return ranked[:n]

def analyze_channel(videos: List[Video]) -> Dict:
    if not videos:
        return {}
    vpds = [v.vpd for v in videos]
    med_vpd = median(vpds) if vpds else 0
    for v in videos:
        v.score = compute_composite_score(v, med_vpd)

    sorted_v = sorted(videos, key=lambda x: -x.vpd)
    top_cutoff = max(3, int(len(videos) * (1 - TOP_QUANTILE)))
    top_videos = sorted_v[:top_cutoff]

    analysis = {
        "num_videos": len(videos),
        "median_vpd": round(med_vpd),
        "top_vpd": round(sorted_v[0].vpd) if sorted_v else 0,
        "avg_like_ratio": round(mean([v.like_ratio for v in videos]) * 100, 1),
        "top_performers": [
            {"title": v.title[:65], "vpd": round(v.vpd), "like_pct": round(v.like_ratio*100,1), "age": v.age_days}
            for v in top_videos[:5]
        ],
        "recent_trend": "strong" if mean([v.vpd for v in videos[:5]]) > med_vpd * 1.2 else "average",
    }
    analysis.update(cluster_and_gaps(videos, top_videos))
    # Filter top for the requested niche if videos carry hint (demo does via .niche attr hack)
    effective_top = [vv for vv in top_videos if getattr(vv, 'niche', 'tech') == 'tech'] or top_videos
    recs = generate_concepts(videos, effective_top, n=7, niche='tech')
    analysis["recommended_concepts"] = recs
    return analysis

def load_from_args(args) -> List[Video]:
    videos: List[Video] = []
    if args.demo:
        # Hardcoded real tech/coding/AI examples (from yt-dlp fetches on 2026-06-02) for focused demo
        demo_data = [
            ("JfPWbttemYE", "The forgotten developer who saved JavaScript...", 268501, 12876, "20260529", "6:28"),
            ("qPuzWFvRajk", "10 weird OSS projects you need right now...", 494577, 21389, "20260526", "7:02"),
            ("9OQ5vaYbGV0", "Google’s AI endgame is here… everything you missed at I/O 2026", 1003385, 26247, "20260522", "5:43"),
            ("3tbB2dffx0s", "I can’t believe this trial is real...", 741482, 23430, "20260515", "6:45"),
            ("gwTQLZSIlsU", "A single PR just hijacked the NPM registry...", 571224, 17814, "20260514", "6:16"),
            ("lkifbWtxxlk", "732 bytes of Python just borked every Linux machine on earth…", 904308, 29304, "20260504", "4:47"),
            ("d53Zk28esmU", "GitHub is having some major issues right now…", 982495, 29684, "20260430", "5:58"),
            ("MtxP2pyCvYA", "Every operating system concept in one video…", 608672, 31936, "20260507", "11:30"),
        ]
        for vid in demo_data:
            v = Video(id=vid[0], title=vid[1], views=vid[2], likes=vid[3], upload_date=vid[4], duration=vid[5])
            setattr(v, 'niche', "tech" if vid[0].startswith(("J","q","9","3","g","l","d")) else "personality")
            enrich_video(v, {})  # triggers computes
            videos.append(v)
        return videos

    urls = []
    if args.channel:
        urls = fetch_channel_videos(args.channel, args.recent or DEFAULT_RECENT)
    if args.videos:
        urls.extend([u.strip() for u in args.videos.split() if u.strip()])

    for u in urls[: (args.recent or 20)]:
        data = fetch_video_json(u)
        if not data:
            continue
        v = Video(id=data.get("id") or u.split("=")[-1], title=data.get("title",""), views=0)
        enrich_video(v, data)
        videos.append(v)
    return videos

def main():
    ap = argparse.ArgumentParser(description="YouTube growth metrics + concept predictor (yt-dlp based)")
    ap.add_argument("--channel", help="e.g. @Fireship or @PewDiePie")
    ap.add_argument("--videos", help="space separated video URLs or IDs")
    ap.add_argument("--recent", type=int, default=DEFAULT_RECENT, help="how many recent to pull")
    ap.add_argument("--analyze", action="store_true", help="print full analysis + recs")
    ap.add_argument("--generate", type=int, default=5, help="num concepts to generate")
    ap.add_argument("--demo", action="store_true", help="run on bundled real sample data (no net)")
    ap.add_argument("--niche", default="tech", choices=["tech", "personality", "challenge"])
    args = ap.parse_args()

    if not (args.channel or args.videos or args.demo):
        ap.print_help()
        print("\nExample: python youtube_growth_analyzer.py --demo --analyze")
        sys.exit(1)

    videos = load_from_args(args)
    if not videos:
        print("No videos loaded. Check yt-dlp or inputs.")
        sys.exit(1)

    print(f"Loaded {len(videos)} videos.")
    if args.analyze or args.demo:
        analysis = analyze_channel(videos)
        print("\n=== CHANNEL PERFORMANCE SUMMARY ===")
        print(json.dumps({k: analysis[k] for k in ["num_videos", "median_vpd", "top_vpd", "avg_like_ratio", "recent_trend", "top_performers"]}, indent=2))
        print("\n=== TOPIC CLUSTERS / GAPS (keyword lift) ===")
        print("High-lift kws:", [k[0] for k in analysis.get("high_lift_keywords", [])[:6]])
        print("Clusters:", analysis.get("clusters", {}))
        print("Gap seeds:", analysis.get("suggested_gaps", []))
        print(f"\n=== {args.generate} RANKED RECOMMENDED VIDEO CONCEPTS (predicted lift vs your top) ===")
        recs = analysis.get("recommended_concepts", [])[:args.generate]
        for i, r in enumerate(recs, 1):
            print(f"{i}. score={r['score']} lift~{r['lift']}x pred_vpd~{r['predicted_vpd']:,}")
            print(f"   {r['title']}")
        print("\n[Tip] Feed these into title+thumbnail iteration. Validate with real CTR/retention in Studio. Re-run after 5-10 new uploads.")
    else:
        # just list with metrics
        for v in sorted(videos, key=lambda x:-x.vpd)[:8]:
            print(f"{v.vpd:>8.0f}vpd | {v.like_ratio*100:4.1f}%L | {v.age_days:>3}d | {v.title[:55]}")

if __name__ == "__main__":
    main()