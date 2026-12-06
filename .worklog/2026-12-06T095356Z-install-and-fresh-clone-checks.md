# Install check, fresh clone, scenarios started

**Their words:**
Yes, run the scenarios, the install check and other needed checks

**What I did:**
- **Install from GitHub,** in throwaway Claude config folders in the scratchpad, so their own setup was untouched (I checked: their settings file wasn't changed and doesn't name the plugin).
  - Both README forms worked: the one command (`--marketplace`), and marketplace add then install.
  - The installed copy is identical to `solution/` at main (`46b7742`), apart from Claude Code's `.in_use` marker.
  - Run directly, the installed copy's SessionStart hook answered, `nsit add` and `nsit list` worked, and bad input exited 0.
  - In a real `claude -p` session with that config, the plugin loaded and its SessionStart hook fired. The throwaway config isn't logged in, so the model never answered, and I didn't sign it in.
  - I deleted the throwaway folders afterwards.
- **Fresh clone:** I cloned from GitHub into the scratchpad. The plugin's modules import on the system `python3` 3.9.6, all 359 unit tests pass, and `./check` says "All good". I deleted the clone afterwards.
- **Video:** YouTube's public oEmbed endpoint answers 200 for the README link, with the title "Never say it twice: a project memory plugin for Claude Code".
- **Scenarios:** I started all 10 scenario variants on haiku, and the full demo rehearsal on the default model, both in the background. No results yet.

**Files changed:**
- none (only this entry)

**Where it stands:** Not finished. I'm waiting for the haiku pass and the demo rehearsal, then I'll report.
