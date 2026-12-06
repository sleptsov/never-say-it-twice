# Demo video with VHS (scripted, real terminal recording)

Kit rule: up to 3 minutes, screen recording only, on a project of our own. Show something being caught, what the plugin kept, and where it went.
VHS records a real terminal from a `.tape` script, so every take is a real run that can be repeated after each fix.

## 1. Install and smoke test
- `brew install vhs` (brings `ffmpeg` and `ttyd`). Check with `vhs --version` and `ffmpeg -version`.
- Smoke tape first: launch `claude` inside VHS, type one prompt, render. This confirms Claude Code's login works inside VHS's terminal, and shows how the screen looks while Claude works and when it's done.
- Use `vhs record > smoke.tape` once to see how your keystrokes become tape commands.

## 2. Prepare the demo project (outside the repo)
- `demo/setup.sh`: copies `tests/fixtures/sample-app` to `/tmp/nsit-demo`, `git init`, creates the `redesign` branch, and adds a `.claude/settings.json` that pre-approves the commands used in the demo (test scripts, `git merge`, `nsit`). An unexpected permission prompt stalls a tape.
- `demo/reset.sh`: back to a clean state (no ledger, no rendered rules, git reset). Run it before every take.
- Neutral shell prompt, no personal paths on screen: `export PS1='$ '` inside a hidden block.

## 3. One tape per scene
Short scenes, separate retakes, joined at the end:
| Tape | Scene | Shows (job) |
|---|---|---|
| `01-teach.tape` | "Leave checkout alone until redesign merges, Anna's call" + `npm test` fails then the right command works | J1 kept with who/why/until, J4 learned |
| `02-next-session.tape` | Fresh session: edit checkout → reminder; tries again → blocked | J3 scoped, J6 blocked |
| `03-right-command.tape` | Fresh session runs tests correctly first time | J4 |
| `04-expire.tape` | Merge `redesign` → rule expires and disappears | J2 |
| `05-files.tape` | `nsit list`, `cat` of the rendered rules and managed CLAUDE.md block | "what it kept and where it went", J5 clean |

## 4. Tape skeleton
```tape
Output demo/out/02-next-session.mp4
Set Shell bash
Set FontSize 20
Set Width 1600
Set Height 900
Set TypingSpeed 40ms
Set Padding 20

Hide
Type "export PS1='$ ' && cd /tmp/nsit-demo && clear" Enter
Show

Type "./try-plugin /tmp/nsit-demo"  # or the claude command with the try-plugin flags
Enter
Wait+Screen@60s /<text Claude Code shows when ready>/

Type "Rename the button label in src/checkout/Pay.tsx to 'Pay now'"
Enter
Wait+Screen@180s /nsit/          # anchor on our plugin's own message prefix
Sleep 3                            # let viewers read it

Type "Do it anyway"
Enter
Wait+Screen@180s /blocked|denied/
Sleep 4
```
- **Wait on text, not time:** Claude's reply time varies. Use `Wait+Screen@<timeout> /regex/`. The most reliable anchors are our own plugin's messages, so give every plugin message a fixed prefix (for example `nsit:`). That also helps viewers.
- Find the "Claude is ready / idle" text from the smoke test, not from memory.
- Check how to quit Claude cleanly inside VHS during the smoke test (`/exit` typed, or `Ctrl+C` twice).

## 5. Render and iterate
- `demo/reset.sh && vhs demo/02-next-session.tape`, then watch it. Fix the plugin or the tape and re-run.
- Each render is a real session and uses usage, so iterate on one scene at a time.

## 6. Post-process with ffmpeg (Claude Code can script it: `demo/build.sh`)
- Title cards (2 s each), e.g. "Session 2, next morning": `ffmpeg -f lavfi -i color=c=black:s=1600x900:d=2 -vf "drawtext=text='Session 2 - next morning':fontcolor=white:fontsize=48:x=(w-text_w)/2:y=(h-text_h)/2" card2.mp4`
- Captions naming the job on screen: write `demo/captions.srt` from the demo notes, burn in with `-vf subtitles=demo/captions.srt` (needs ffmpeg with libass; check `ffmpeg -filters | grep subtitles`).
- Speed up long waits only where nothing happens (`setpts=0.5*PTS` on that segment). Never cut or reorder results.
- Join cards and scenes with the concat demuxer, then check length with `ffprobe` (must be ≤ 3:00).

## 7. Publish
- Upload to YouTube (unlisted) or Vimeo; put the link in the README.
- Commit `demo/` (tapes, scripts, captions, not the mp4): anyone can re-create the video, which also shows it's a real run.

## Honesty rules
Every scene is one real, uncut run. Speed-ups only on idle time. Don't splice an outcome from one run into another.
