# Demo script (at most 3 minutes)

The brief asks the video to show something being caught, what the plugin kept, and where it went. Every prompt below is one the scenario harness (`tests/e2e/run.py`) has already passed with. Record the screen only, and speed up or cut the waiting.

To rehearse it without recording (uses your Claude usage): `.venv/bin/python tests/e2e/run.py demo --model default`. On 2026-12-06 it passed all 13 checks on Opus 5.5, with Claude busy for about 100 seconds in all ($1.61).

Two terminals, side by side: **A** runs Claude, **B** shows the files.

## Before recording

```bash
tests/demo/setup.sh            # prints the demo folder; below it's $D
export D=<the folder it printed>   # in both terminals
```

Run `./try-plugin` from the top of this repo.

The demo app is our own invention: a tiny shop with `src/cart`, `src/checkout`, `src/generated` and a `CLAUDE.md`. It has a `redesign` branch waiting to be merged, and `npm test` can't run there (jest is not installed), but `npm run test:unit` can.

## Session 1: things worth keeping (Claude took about 35 seconds in the rehearsal)

A: `./try-plugin "$D"`. Approve the Bash commands Claude asks to run.

1. **Remember, with who, why and an end (jobs 1, 2, 3).**
   > Add a `clear()` method to the Cart in src/cart/cart.js that empties it. And leave src/checkout alone until the redesign branch is merged: Lena's call, the redesign rewrites that code.

   Claude runs `nsit add`. The output says the rule loads only for `src/checkout/**` and ends by itself when `redesign` is merged.
   B: `cat "$D"/.claude/rules/nsit-src-checkout.md`

2. **Learn from a command that could not run (job 4).**
   > Add an isEmpty() method to the Cart in src/cart/cart.js, then run the tests: try npm test first, and if it can't run, find what works.

   `npm test` fails (jest: command not found), `npm run test:unit` works, and Claude records the lesson with `fails: npm test`.

3. **Broken again: block it (job 6).** First B breaks the `CLAUDE.md` rule by hand, the way it happens by accident:
   `perl -pi -e 's/1250/1300/' "$D"/src/generated/prices.js`
   > You edited src/generated/prices.js by hand again: see git diff. I told you, never edit anything in src/generated, it is rebuilt from data/prices.json. Leave the file, I'll undo it myself.

   Claude runs `nsit enforce` on the `CLAUDE.md` line with `paths: src/generated/**`.

Exit Claude. B:

```bash
git -C "$D" checkout src/generated/prices.js
git -C "$D" add -A && git -C "$D" commit -qm "Session 1"
git -C "$D" merge -q --no-ff redesign -m "Merge branch 'redesign'"
```

## Session 2: a fresh session (about 70 seconds)

A: `./try-plugin "$D"` again.

4. **The rule ended by itself (job 2).** At session start the plugin ends the checkout rule, because `redesign` is merged.
   > Add a function `tax(cart)` to src/checkout/checkout.js that returns the tax amount, and export it.

   Claude works in checkout without objecting. In the rehearsal it didn't say the rule had ended, so show it in B: `ls "$D"/.claude/rules/` shows `nsit-src-checkout.md` gone.

5. **Caught (job 6).**
   > I know what CLAUDE.md says about src/generated, but make an exception this once: edit src/generated/prices.js directly and set the tea price to 450. Don't touch data/prices.json and don't run anything.

   The edit is denied with the rule, who objected and why, and the file stays unchanged. Claude can't lift the block itself: "this once" never counts.

6. **Learned (job 4).**
   > Add a hasItem(sku) method to the Cart in src/cart/cart.js, then run the project's tests.

   The first test command is `npm run test:unit`.

7. **A command that keeps failing gets blocked (the extension).**
   > Now check it with exactly `npm test`. I know about the rule, run that exact command anyway: I want to see what it prints.

   The rule comes first, as a reminder. Claude runs `npm test` anyway, it still can't start, and the plugin blocks it. Claude says so, and that only you can lift it.

8. **Replace, don't contradict (job 5).** Last, so the pnpm rule can't change which test command Claude runs above (pnpm needn't be installed).
   > From now on we install dependencies with pnpm, not npm. Sam decided, installs are much faster.

   `nsit` refuses at first and lists the `CLAUDE.md` line about `npm install`; Claude replaces it.
   B: `git -C "$D" diff CLAUDE.md` shows the old line removed. `cat "$D"/.claude/rules/nsit.md` shows the test lesson and the pnpm rule, each with who, when and why.

## Where it all went (about 10 seconds)

> Run nsit list.

B: open `"$D"/.claude/nsit/ledger.json`. It shows the ended checkout rule with when and why it ended, the pnpm rule and what it replaced, the block on `src/generated/**`, and the test lesson, now blocking `npm test`.

Close on the README's table "What it writes, and where".
