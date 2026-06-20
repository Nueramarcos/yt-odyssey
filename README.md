# YT Odyssey

Your local YouTube channel growth predictor & recommender.

**"A very nice build using the Grok build feature (subagents + direct coding) to up stats at using code programs — just like PewDiePie did with Odysseus."**

## What it does
- Runs through any public YT channel (your own or others) using `yt-dlp`.
- Computes transparent growth scores (views/day + engagement + recency + length + title signals).
- Extracts winning themes from your actual top videos.
- Predicts 6+ next video ideas with:
  - Scored titles (using formulas that work)
  - "Why this matches your winners" (grounded)
  - Thumbnail generation prompts
  - Script seed / outline starters
- Saves beautiful reports you can use directly for content planning or as video material.

## Quick start (terminal)
```bash
git clone https://github.com/Nueramarcos/yt-odyssey.git
cd yt-odyssey

# Requires yt-dlp in PATH
python3 yt_odyssey.py @YourHandle --limit 25 --ingest-top 4 --report my-report.md
python3 youtube_growth_analyzer.py --demo
```

Inside CoWork-OS (the bigger Odysseus-like workspace):
- Use the `youtube-growth` skill (registered in resources + registry).
- It calls the same logic via scripts/ wrapper.

## The algorithm (your "my algorithm")
See `yt_odyssey.py` (score_video, cluster_themes, generate_recommendations) and `CoWork-OS/resources/skills/youtube-growth/references/full-guidance.md`.

Weights and templates are editable — make it yours.

## How this was built (Grok agents in action)
- Spawned `explore` subagent on CoWork-OS skill system + youtube impl (109 tool calls, full architecture dump including exact files to fork, script patterns, tool registration in TS, catalog generation).
- Spawned `general-purpose` research subagent (45 tool calls) that synthesized practical YT growth algorithm from vidIQ/creator data (MrBeast, PewDiePie, Fireship-style), key metrics (VPD primary), keyword lift clustering, proven title/thumb/hook formulas, upload strategy, niche advice for coding/AI creators, and a concrete scoring + concept generator.
- Merged the research into the implementation (enhanced scoring, more templates/patterns, better lift/predicted VPD, niche seeds).
- Used the detailed plan to create:
  - Standalone polished CLI (`~/yt-odyssey/yt_odyssey.py` + copy in python-scripts) + sibling `youtube_growth_analyzer.py` (pure research engine with --demo using real recent tech video data).
  - Full hybrid skill (`youtube-growth`) following CoWork-OS quality spec exactly (json manifest, SKILL.md, references, scripts wrapper)
  - zsh alias, executable bits, registry sync, bin symlink
- Tested end-to-end on multiple channels + demo data.
- This README + desires update close the loop.

The two scripts are complementary: analyzer = deep research engine; yt-odyssey = branded, user-friendly, CoWork-integrated "Odyssey" experience with nice reports and the story.

The process itself is the meta content: using agent teams to ship a useful code program that helps you ship more.

## Next steps to compound
1. Run it on your real channel.
2. Pick 1-2 ideas, film, publish.
3. Re-run after a few uploads — watch the numbers move.
4. (Advanced) Extend the CoWork-OS youtube layer with dedicated channel tools (the explore subagent output has the exact TS files).
5. Make a video "I built a YT predictor with Grok agents (Odyssey style)" — the journey compounds.

Ship. Measure. Iterate.

(Leave a one-line in ~/.terminal-desires.md when you feel the stats move.)
