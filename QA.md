# Judge Q&A: 10 likely questions, honest answers

**1. Why is there no LLM in the core path?**
The verdict is a small set of fixed rules over tool outputs (`app/verdict.py`), so the same facts always give the same answer and nothing can be made up. A model could write nicer sentences, but it could also write a saving that doesn't exist, and the house rule is no hallucinated savings.

**2. What exactly does VERIFIED mean on your screen?**
It means an Axioms/SimplyCodes tool returned that fact in this run, and we show the tool name and its date next to it. For a deal specifically: SimplyCodes marks the offer as working with a recorded success rate above zero, and it applies to this shoe (storewide, or it names the shoe). Anything short of that is shown as UNVERIFIED.

**3. What do the other chips mean?**
GROUNDED is from the Axioms truth server (the replacement mileage range). ATHLETE DATA is the runner's own Strava. SELF-REPORTED is typed by the user. PAGE DATA is read from the store's own product page. HEURISTIC is a constant we chose, labeled as ours. Each chip has an icon and a word, so it never relies on color.

**4. Are you allowed to use Strava data like this?**
We read only the signed-in athlete's own shoes and runs, show them only to that athlete, keep them in a short local cache, and never combine them across users or use them for training. There are no other athletes' data and no crowd statistics anywhere in the app. One thing does leave the machine: Fit Lab sends Axioms a one-line description in broad bands (for example "recreational runner, moderate weekly volume, easy pace, low cadence"), with no raw runs, names or locations, and Axioms does not store it. The page carries the "Powered by Strava" attribution.

**5. What happens when you hit the promo rate cap?**
A budget guard allows at most 3 promo-cap calls per run and holds 6 in reserve for the demo. If SimplyCodes returns rate_capped, the run stops asking, shows a red banner, claims no deal, and lists the store under "What we couldn't verify". Store verification and the truth-server consult are free and keep working.

**6. Why would a shopping tool tell me to WAIT?**
Because the honest answer is often "not yet". If your shoes are well short of the replacement range, or there is no verified code that applies to your shoe, buying today isn't the best move, and the verdict says what would change it.

**7. How do you use the MCP tools?**
All eight. On the deals server: every run calls `get_merchant_verification` for each store (free), uses it to rank stores and skip ones with no working codes, then calls `get_merchant_codes` for at most two finalists. Three more fire on a click: `axioms_resolve_checkout` for the checkout link, `verify_promo_code` when the shopper pastes a code they found, and `report_code_outcome` after checkout. On the truth server: `axioms_consult` gives the replacement mileage range, `axioms_check` grades an ad claim, and `axioms_ground` gives the general guidance in Fit Lab. `report_code_outcome` has not been fired live, on purpose: we won't send SimplyCodes a made-up outcome.

**8. Where does the price come from, and what if it's wrong?**
From the JSON-LD block the store publishes on its own product page, fetched at run time with a timestamp. We never estimate a price. If a page has several sizes or colors we show the lowest in-stock one and say so, and if a store blocks us or publishes no price, the row says "not verified".

**9. What could you not verify?**
It's on screen at the bottom of every run. Typically: tax and shipping, codes limited to specific items, offers SimplyCodes lists without a recorded checkout success, and any store whose page gave no machine-readable price (Brooks' own site is one: it publishes no offer in its JSON-LD). Two retailers we wanted, Road Runner Sports and Running Warehouse, block non-browser clients, so we chose three stores we could actually read.

**10. Is the net price real?**
It is shown only when both parts are verified: a page price and a storewide verified rate. It is arithmetic on those two, it excludes tax and shipping, and it tells you it reverts to the page price if the code fails at checkout. If either part is missing, no net price is shown.

**11. What's next?**
The same pattern for anything with a wear-out date and a usage log: bike tires and chains, water filters, contact lenses. Also price history, so WAIT can say "this price was lower two weeks ago" with evidence.

**12. What is the difference between LIVE, REPLAY and MOCK?**
LIVE makes real MCP calls now. REPLAY plays back recorded real responses so we don't burn the promo cap while developing; store prices are still read live. MOCK is made-up data for building the UI, it is labeled on screen, and it is never shown in a demo.

**13. What is Fit Lab, and can it tell me which shoe suits me?**
Fit Lab looks at your own runs per shoe (runs, miles, pace, cadence) and pairs them with general guidance from Axioms, such as typical cadence ranges. It compares two shoes only when each has at least five of your own runs; below that it says the sample is too small and makes no claim. It is observational: route, weather and fitness all affect it, and the note says so. When someone asks "which of two shoes is better for me", the grounded answer is Axioms' comfort-first guidance, not a number we invented.

**14. Why does the public link say REPLAY?**
On purpose. Anyone opening the shared link gets recorded real responses, so visitors can't spend our promo lookups. The live demo runs from the presenter's own machine, where the badge says LIVE.
