# What a reviewer checks in Mailroom

The rules come from `AGENTS.md`. The ones no test can catch come first, because there you are the only check.
A green `checks` run says nothing about parts 1 and 2.

## 1. No test can catch these: read and judge

Answers and checks

- [ ] No expected answer was changed to make a test pass. Read every changed `assert` and every deleted test.
- [ ] The test cases and answers came from the owner. Any the agent added are named in the pull request.
- [ ] No limit, guard, hint, test or `.github/workflows/checks.yml` was loosened to get a green check.
- [ ] The new tests were seen failing first, and fail if the new code is removed.
- [ ] One test per behavior, and the test's name says the behavior.

Evidence

- [ ] The pull request shows real output of pytest, pyright and `mailroom check`, and it is from this commit.
- [ ] Every claim has an output next to it. What was not run is said.
- [ ] When something broke, the full error was shown before anything was changed.

Meaning

- [ ] No real person's email address anywhere: code, tests, data, docs or the pull request. Only @example.com and @resend.dev. (The few @example.org addresses are there to be refused.)
- [ ] The words are about Gul Ahmed's Charm of Winter 2026. No leftover from another brand.
- [ ] No real key is in the change.
- [ ] One module per job: new code is in the module whose job it is.
- [ ] `Subscriber` and `Issue` objects are passed around, never raw rows or raw text.
- [ ] Data from outside goes through the model before any code uses it.
- [ ] Each new server answer is handled on purpose, and only what can succeed later is retried.
- [ ] A user's mistake reads as one plain sentence that says what to do.
- [ ] When pyright complained, the call was fixed, not the hint.

How the owner learns

- [ ] Only Python the owner has learned. Anything new was named first, and the owner decided.
- [ ] Each new piece was shown first for a prediction.

## 2. A test could catch these, but none does today

Each was broken on purpose in a scratch copy, and pytest and pyright stayed green.

- [ ] Only `commands.py` prints: look for `print(` elsewhere in `src`.
- [ ] Only `commands.py` reads today's date: look for `today()` and `now()` elsewhere in `src`.
- [ ] Every function has type hints. Pyright did not complain about one without.
- [ ] Every httpx client has `trust_env=False` and does not follow redirects. Otherwise an email can leave localhost.
- [ ] `commands.py` still exits 0, 1 and 2 as `AGENTS.md` says. Changing every 1 or 2 to 0 stays green.
- [ ] `main` still turns a `DataFileError` into one sentence. Without that, the user sees a traceback.
- [ ] `send` still checks the issue before sending.
- [ ] `--at-once` still uses the limited send.

Not broken on purpose, but nothing runs them either: uv only (no pip, no bare `python`), and commit and push after every step.

## 3. Green checks cover these: glance only

Each was broken on purpose in a scratch copy, and a test failed.

- The localhost guard and the recipient guard.
- The default server and key.
- The subject limit of 50, and the greeting check.
- Subscribers in `data/subscribers.csv` are at @example.com.
- A 422 is not retried.
- The `resend` version sends the idempotency key.
- Never more than 5 at once inside `send_at_once`.

The `checks` run must pass before a merge, and GitHub enforces it. It does not check that the tests are right: that is part 1.
