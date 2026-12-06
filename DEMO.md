# MileCheck demo script (2:30 live + 1:30 Q&A)

Presenter: Ash (his laptop, his Strava). Jay: clicker backup and Q&A support.
Every number you say out loud is read off the screen. If the screen says "not verified", say "not verified".

## Before you walk up (do at 4:05)

1. `make demo` (LIVE mode). Open http://localhost:8000. Browser zoom so the Verdict heading fits (Cmd +/-).
2. Check the top-right line reads "Server default: live · Axioms key configured".
3. Do NOT press Run yet: each live run spends promo-cap calls. One run on stage, one in reserve.
4. Second tab: the same page with Mode = Replay, already run once (fallback).
5. Third tab: `docs/screenshots/` backup images (fallback of the fallback).
6. Phone hotspot on and already joined once, so switching is one click.

## Script

| Time | Say (exact words) | Do |
|---|---|---|
| 0:00 | "Holiday deals all ask the same question: is this a good price? Runners have a better one: do I even need shoes yet? I'm Ash, these are my real shoes on Strava, and MileCheck is about to tell me whether to buy a pair today. It's allowed to say no." | Page is open, badge says IDLE. Point at the Strava option (already selected). |
| 0:20 | "One button." | Click **Run MileCheck**. Badge flips to **LIVE**. |
| 0:30 | "On the right is every call we make, live: the Axioms truth server for how long shoes last, Strava for my miles, SimplyCodes for the stores. Store checks are free. The amber CAP dot is the only call that spends our promo budget, and the meter above shows we spend at most three per run." | Point at the call log rows as they land, then the Call budget meter. |
| 0:50 | "Here's the shoe I run in now: [read shoe name], [read miles] miles. That chip says ATHLETE DATA: it came from my own Strava. The replacement range is GROUNDED: it came from Axioms, not from us. I'm shopping for its replacement, a Brooks Ghost 18." | Point at the Need card: miles, chip, progress bar. If weekly miles or the projected date say "not verified", say so: "I haven't logged runs lately, so it won't project a date." |
| 1:05 | "Three stores sell the shoe I'm looking at. SimplyCodes ranked them. One has no working codes on record, so we skipped it and spent nothing on it." | Point at the Merchants list, then the skipped/dropped one. |
| 1:20 | "This is the proof. Not 'up to 40% off': a code SimplyCodes ran, with its success rate, the number of attempts, and the date it last worked. We don't print the code ourselves; the button reveals it at SimplyCodes." | Point at the Deal card: rate, VERIFIED chip, proof capsule rows. Do not click reveal yet. |
| 1:40 | "And this one we could not prove, so it's down here instead of in the answer." | Scroll to **What we couldn't verify**. Read one item aloud, word for word. |
| 1:55 | "The price is read off the store's own page seconds ago. So the verdict: [read verdict]. Here's why, and here's what would change it." | The page has scrolled to the Verdict card. Read the first Why bullet and the first "What would change this" bullet. |
| 2:10 | "Two more checks before I pay. A code I found on a coupon site: SimplyCodes says [read the headline]. And an ad claim: [read the headline]. If I do buy, I tell SimplyCodes whether the code worked, so the next shopper's proof is fresher." | Scroll to section 6. Type `HOLIDAY50`, store Academy, click **Check this code**. Click the **Example: "4% faster"** chip, then **Check this claim** (can take up to 20 s live; keep talking). Point at the "Used the code at checkout?" buttons in the deal card but do NOT send a report: nothing was bought. |
| 2:20 | "Next: more gear with a wear-out date, tires, filters, contact lenses. Same rule everywhere: no proof, no number. Thank you." | Hands off the keyboard. |

### If the verdict is WAIT or UNVERIFIED on stage
That is the product working. Say: "It said wait. A deal app that can't say that is an ad." Then read the "What would change this" line and continue from 2:10 with "when it flips to buy, I reveal the code...".

## Break-glass plan

| What breaks | What you see | Do this (under 10 seconds) |
|---|---|---|
| Venue wifi drops | Banner "Connection lost" or call log rows going red | Switch to the phone hotspot, click **Run MileCheck again**. The page itself is local and Tailwind is vendored, so it still renders. |
| Promo cap hit | Red banner "Promo lookup cap reached", budget chip CAPPED | Say: "We hit the daily promo cap, and it tells you instead of inventing a discount." Switch to the Replay tab: "This is a recording of a real run from this afternoon, and the badge says REPLAY." |
| Strava down or token expired | Amber banner "Strava unavailable", manual fields appear | Type your shoe and miles, run again. Say: "Now the chip says SELF-REPORTED, because I typed it." |
| A store blocks the price read | That price row says "not verified" | Say it out loud. It is in the unverified panel too. Carry on. |
| Live server will not start | Page does not load | Open the Replay tab. If that is dead too, open the screenshots and narrate. Never show the MOCK server. |
| Laptop dies | | Jay's laptop: `make dev`, Replay mode, manual entry. |

Never on stage: the mock server (`make mock`, port 8001). Its data is made up and the page says so with a MOCK badge and a magenta frame.

## Backup screenshots (take at 3:50 from a real LIVE or REPLAY run)

Save to `docs/screenshots/`: 1 full page after a run, 2 Need card, 3 Deal card with proof capsule, 4 Verdict card, 5 unverified panel, 6 call log + budget. Each must show the LIVE or REPLAY badge.
