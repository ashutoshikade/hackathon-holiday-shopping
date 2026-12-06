# MileCheck demo script (2:30 live + 1:30 Q&A)

Presenter: Ash, on his laptop, with his own Strava. Jay: backup laptop and Q&A support.
Read every number off the screen. If the screen says "not verified", say "not verified".
Both runs below honestly end in WAIT today. That is the pitch, not a problem.

## Before you walk up

1. In the repo folder: `make demo` (LIVE mode). Open http://localhost:8000. Present from this address, not from the public link.
2. Check the top-right line reads "Server default: live · Axioms key configured".
3. Do NOT press Run yet. Each live run spends promo lookups: two runs on stage, nothing spare.
4. Second tab: the same page with Mode = Replay, already run once (fallback).
5. Third tab: the images in `docs/screenshots/` (fallback of the fallback).
6. Phone hotspot on and already joined once.
7. The public link (`make tunnel`) shows REPLAY with an info banner by design. It is for judges to click, not for the live demo.

## Script

| Time | Say | Do |
|---|---|---|
| 0:00 | "Every holiday deal app answers one question: is this cheap? Runners have a better one: do I even need shoes yet? This is MileCheck. It's allowed to tell you no." | Page open, badge says IDLE. |
| 0:15 | "These are my real shoes from Strava. One button." | Strava is selected. Click **Run MileCheck**. Badge flips to **LIVE**. |
| 0:25 | "On the right is every call we make, as it happens. Checking stores is free. The amber CAP dot is the only call that costs us, and we cap it at three per run." | Point at the call log, then the Call budget meter. |
| 0:40 | "My Adidas has [read miles] miles. The label says ATHLETE DATA: my own Strava. That is well short of the range where shoes wear out, so the answer is WAIT. I don't need shoes, and it says so." | Point at the miles and its chip, the progress bar, then the WAIT card. |
| 0:55 | "Now a runner who does need them. 410 miles, typed in." | Click **I'll type them**. Type the shoe name and `410`. Click **Run MileCheck again**. |
| 1:10 | "This label now says SELF-REPORTED, because I typed it. The replacement range says GROUNDED, because it came from Axioms, not from us. Every number tells you where it came from." | Point at the two chips on the Need card. |
| 1:25 | "Three stores sell the shoe I'm shopping for, the Brooks Ghost 18. SimplyCodes has tested codes at each. One store had nothing proven, so we skipped it and spent nothing." | Point at the store list, then the skipped store's note. |
| 1:40 | "Here's the catch. The proven code at Academy is for a different brand. A coupon site would shout the discount. We say it doesn't cover your shoe." | Point at the Deal card. Scroll to **What we couldn't verify** and read one line aloud, word for word. |
| 1:55 | "So even at 410 miles: WAIT. The shoes are due, but there is no real deal today. The best real price is [read it], read off the store's own page seconds ago." | The page has scrolled to the Verdict card. Read the first Why bullet. |
| 2:10 | "One more. A code I found online." | Scroll to section 6. Store: Academy. Type `HOLIDAY50`. Click **Check this code**. |
| 2:20 | "Never tested. Not a yes, not a no. So we won't call it working. That is the rule everywhere: no proof, no number. Thank you." | Hands off the keyboard. |

## Rules on stage

- Do NOT click **Send report**. Nothing was bought, so any report would be false.
- Skip **Check this claim** in the live run: it can take 20 seconds. Use it in Q&A if asked.
- The blue Fit Lab banner appears on the Strava run. Mention it only if asked: "It reads my own runs per shoe; with one tagged shoe it makes no shoe-versus-shoe claim."
- If asked "which of two shoes is better for me": the grounded answer is Axioms' comfort-first guidance (the "Comfort-Filter Primacy" law in Fit Lab), not a number.

## Break-glass plan

| What breaks | What you see | Do this (under 10 seconds) |
|---|---|---|
| Venue wifi drops | Banner "Connection lost" or red rows in the call log | Switch to the phone hotspot, click **Run MileCheck again**. The page is local and Tailwind is vendored, so it still renders. |
| Promo cap hit | Red banner "Promo lookup cap reached", budget chip CAPPED | Say: "We hit the cap, and it tells you instead of inventing a discount." Switch to the Replay tab: "This is a recording of a real run from this afternoon, and the badge says REPLAY." |
| Strava down or token expired | Amber banner "Strava unavailable", typing boxes appear | Go straight to the 410-mile typed run. |
| A store blocks the price read | That price row says "not verified" | Say it out loud. It is in the unverified panel too. Carry on. |
| Code check has no answer | Red box under the button | Say: "No answer, so no claim." Finish with the closing line. |
| Live server will not start | Page does not load | Open the Replay tab. If that is dead too, open `docs/screenshots/` and narrate. |
| Laptop dies | | Jay's laptop: `make dev`, Replay mode, typed entry. |

Never on stage: the mock server (`make mock`, port 8001). Its data is made up and the page says so with a MOCK badge.

## Backup screenshots

In `docs/screenshots/`, taken at 3:50 PM from a REPLAY run (recorded real responses, live store prices) with a typed 410 miles:
- `replay-top.png`: REPLAY badge, need card, stores, start of the deal card, call log and budget.
- `replay-verdict.png`: the WAIT verdict with its reasons, call log and budget (the badge is scrolled out of view in this one).
