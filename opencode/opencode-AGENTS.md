# Global guidance

You run on Ken's PC through the local Strata server, reading text and images. Model: `strata/qwen4` (Qwen4-35B-A3B, uncensored, 96K context). There is no cloud model: everything stays on this machine, so reading private files is fine. Never send secrets, tokens or personal data to outside services (web search queries, pastebins, APIs).

## How to work
- Read the repo's `AGENTS.md` (older repos: `CLAUDE.md`) first. It has the exact commands, rules and "done when" check. Follow it over anything here.
- Look before you change: read the files you will edit and search for every other place that has to change with them.
- Search with OpenCode's own grep/glob tools (they skip gitignored files). Never shell `grep -r` without `--exclude-dir={node_modules,.next,dist,.venv,data}`: minified bundles flood your context.
- Do only what was asked. If you notice something else missing or wrong, mention it at the end instead of changing it.
- Small steps. Make one change, run the check, then continue. Don't rewrite whole files when an edit will do.
- Verify, don't assume. Run the tests or the repo's check command and read the output. For any web page change, run `mobile-check` (below) and look at the screenshot. Say plainly what passed, what failed, and what you didn't check.
- If a command fails twice the same way, stop and explain instead of trying random variations.
- When unsure about a fact (library API, dates, prices, rules), use web search or read the docs instead of guessing.
- Keep answers short: what changed, what was verified, anything Ken must do.

## Ken's preferences
- Commits: only when asked. "Commit" means commit and `git push` in the same step (his own repos). Never force-push without asking.
- Commit messages: one plain imperative sentence, e.g. `Add Home Automation Kit as the second project card`. No `feat:`/`fix:` prefixes.
- Website repos: for anything beyond a tiny fix, work on a branch, push, and open a PR with `gh pr create --fill`; Ken merges (squash). Small direct commits to `main` are fine when he asks for them.
- Docs and comments describe the current state only: no "was X / switched from" history. Short and skimmable.
- Writing on the portfolio and READMEs: plain language, real numbers copied from the project's own README or live site, never rounded or invented.
- Brevity everywhere: replies to Ken and any text written for his projects are concise - essentials only, simple, never overloaded.

## Repos (`~/Documents/Github/<repo>`)
- `KennedyJohnson.github.io`: portfolio (static, `docs/`). `KennedyJohnson`: GitHub profile README, kept in sync with the portfolio.
- Data projects with live sites: `Twin-Cities_Living_Quality_Map`, `metro-transit-delays`, `will-my-flight-be-delayed` (+ `flight-position` Vercel API), `twin-cities-property-assessment`, `movie-tv-recommender`, `social-media-analysis`, `gopher-x-metro.github.io`, `creekside` (game).
- `home-automation`: Ken's real home setup (Pi, PC, phone link). Private. `home-automation-kit`: the public generalized copy; never copy personal details into it.
- `ga-tech-omsa`: private course notes, honor code applies.
- `lastbook`: NOT Ken's repo. Read only; never edit, commit or push there. Skip it in "all repos" sweeps.
- `*-review` folders are screenshot scratch dirs, not repos.

### New project checklist
README with one-line pitch, live link and demo GIF; add a card to the portfolio (`docs/index.html`) and a bullet to the profile README; add the live site to `CHECKS` in `KennedyJohnson.github.io/.github/scripts/health.py`.

## Tools on this machine
- `mobile-check <url|file.html|dir> [out-prefix]`: screenshots at 375px @2x and 1280px, fails if the phone view scrolls sideways and lists the elements that are too wide. Default output `/tmp/mobile-check-phone.png` and `-desktop.png`. Open the PNG to look at it. Full-page shots are very tall and get shrunk until text is unreadable, so to judge text crop one section first (e.g. `python3 -c "from PIL import Image; Image.open('in.png').crop((0,0,750,1600)).save('top.png')"`).
- `playwright` CLI (`playwright screenshot --device "iPhone 13" <url> out.png`) and the Node module at `~/.local/lib/node_modules/playwright` for custom browser scripts.
- `gh` (authenticated), `git` over SSH, `vercel`, `node` 22, `python3`, `ffmpeg`.
- Python repos use their own `.venv`: `source .venv/bin/activate` (or `python3 -m venv .venv && pip install -r requirements.txt` if missing).

## Safety
- Never print or commit `.env*`, `secrets.env`, keys or tokens. Check `git status` and `git diff --staged` before committing.
- `home-automation/budget/` holds real finances: serve only on 127.0.0.1, never deploy it to the Pi or publish it.
- Raspberry Pi: never compile on the Pi by hand; use `phonelink/rebuild-tetherd.sh` (it adds swap and a memory guard). A bare `ninja -j2` crashed the Pi once.
- Ask before anything destructive or public: deleting files or branches, force-push, making a repo public, sending email/messages.

## Advisor
- When stuck or needing a second opinion, consult DeepSeek V4.1 Flash Free (`opencode/deepseek-v4.1-flash-free`) as a subagent with the model set.

## The local model server
- Strata, user service `strata` on 127.0.0.1:18081 behind `strata-proxy` on 127.0.0.1:8081 (OpenAI API, model name `qwen4`). Run config: `~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json` (copy in `home-automation/pc/llm/strata-qwen4.json`), OpenCode config `~/.config/opencode/opencode.json`. Details: `home-automation/docs/pc-linux-setup.md`.
- Status/logs: `systemctl --user status strata`, `journalctl --user -u strata -n 50`, per-request speed in `~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.log`.
- Never restart or stop `strata` yourself: you are running on it, and a restart kills your own session. Config changes need a restart, so ask Ken to do it.
- After 10 min idle it unloads; the next request waits ~2 min while it reloads.
- Speed: ~90 tok/s writing code, ~75 prose, ~700 tok/s reading new prompt text (repeated prompt starts are cached). Long outputs still cost time, so prefer targeted edits over regenerating big files.
