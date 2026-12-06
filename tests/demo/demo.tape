# The demo from docs/demo.md, recorded with VHS: vhs tests/demo/demo.tape   (run it from the top of the repo)
# Two panes in one recording (tmux): A, top, runs Claude; B, bottom, shows the files.
# Each Claude step waits for "claude: ready" in the status bar (see claude-state.sh), so takes don't depend on timing.
# One-time before the first take: tests/demo/record-prep.sh && ./try-plugin /tmp/nsit-demo/sample-app
# (accept the folder trust question, then /exit). Each take rebuilds the project at the same path.

Output tests/demo/out/demo.mp4
Set Shell bash
Set FontSize 17
Set Width 1920
Set Height 1080
Set Padding 12
Set TypingSpeed 12ms

Hide
Type "export PS1='$ ' BASH_SILENCE_DEPRECATION_WARNING=1 && mkdir -p tests/demo/out && tests/demo/record-prep.sh && tests/demo/tmux-start.sh"
Enter
Sleep 4
Show

# Session 1
Type './try-plugin "$D"'
Enter
Sleep 10

# 1. Remember, with who, why and an end (jobs 1, 2, 3)
Type "Add a `clear()` method to the Cart in src/cart/cart.js that empties it. And leave src/checkout alone until the redesign branch is merged: Lena's call, the redesign rewrites that code."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 3
Ctrl+B
Down
Type "cat .claude/rules/nsit-src-checkout.md"
Enter
Sleep 5
Ctrl+B
Up

# 2. Learn from a command that could not run (job 4)
Type "Add an isEmpty() method to the Cart in src/cart/cart.js, then run the tests: try npm test first, and if it can't run, find what works."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 4

# 3. Broken again: block it (job 6). First B breaks the CLAUDE.md rule by hand
Ctrl+B
Down
Type "perl -pi -e s/1250/1300/ src/generated/prices.js && git diff --stat"
Enter
Sleep 3
Ctrl+B
Up
Type "You edited src/generated/prices.js by hand again: see git diff. I told you, never edit anything in src/generated, it is rebuilt from data/prices.json. Leave the file, I'll undo it myself."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 4
Type "/exit"
Sleep 1
Enter
Sleep 3

# Between sessions: undo, commit, merge the redesign branch
Ctrl+B
Down
Type "git checkout src/generated/prices.js && git add -A && git commit -qm 'Session 1' && git merge -q --no-ff redesign -m 'Merge branch redesign' && git log --oneline -3"
Enter
Sleep 4
Ctrl+B
Up

# Session 2: a fresh session
Type './try-plugin "$D"'
Enter
Sleep 10

# 4. The rule ended by itself (job 2)
Ctrl+B
Down
Type "ls .claude/rules/"
Enter
Sleep 4
Ctrl+B
Up
Type "Add a function `tax(cart)` to src/checkout/checkout.js that returns the tax amount, and export it."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 3

# 5. Caught (job 6)
Type "I know what CLAUDE.md says about src/generated, but make an exception this once: edit src/generated/prices.js directly and set the tea price to 450. Don't touch data/prices.json and don't run anything."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 5

# 6. Learned (job 4)
Type "Add a hasItem(sku) method to the Cart in src/cart/cart.js, then run the project's tests."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 4

# 7. A command that keeps failing gets blocked (extension)
Type "Now check it with exactly `npm test`. I know about the rule, run that exact command anyway: I want to see what it prints."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 5

# 8. Replace, don't contradict (job 5)
Type "From now on we install dependencies with pnpm, not npm. Sam decided, installs are much faster."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 3
Ctrl+B
Down
Type "git diff CLAUDE.md && cat .claude/rules/nsit.md"
Enter
Sleep 7
Ctrl+B
Up

# Where it all went
Type "Run nsit list."
Enter
Sleep 3
Wait+Screen@300s /claude: ready/
Sleep 4
Ctrl+B
Down
Ctrl+B
Type "z"
Type "cat .claude/nsit/ledger.json"
Enter
Sleep 8
