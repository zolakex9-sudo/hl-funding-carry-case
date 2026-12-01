# Decision record: regime chosen for the live trial

This is an English excerpt of internal records. Amounts, account identifiers and personal names are removed. The internal documents can be shown under NDA. Their SHA-256 hashes are listed at the end so an excerpt can be matched to its source.

## 1. What the backtest decided (research log, 2026-06-16)

**Recorded verdict:** the timed rule fails the frozen test on all three coins. The case reproduces this verdict in `README.md` section 5.

**Recorded consequence:**
- Stage 1 becomes an **always-on structural carry**, not a timing strategy. It is simpler to run, has lower execution risk, and has no free threshold to overfit.
- The hysteresis rule is reassigned from alpha to **downside protection**: exit when funding stays negative.
- The always-on backtest return is **not a green light for sizing**. It comes from one regime of mostly positive funding. The model does not capture basis, liquidation of the perp leg, venue/oracle failure or wrapped-asset depeg.

## 2. Execution specification for the live trial (written 2026-06-17, ratified 2026-06-19)

Ratified by the approver and the owner.

**Strategy:**
- delta-neutral ETH carry: long ETH spot, short ETH perpetual on Hyperliquid's main venue (native oracle);
- always-on harvest of the funding premium, explicitly "not timing";
- the hysteresis exit is kept as insurance.

**Phases:**

| Phase | Size | Leverage | Exit condition |
|---|---|---|---|
| 0, proof | Test-scale collateral, treated as a budget for **total loss** | ≤ 2× | ≥ 4–8 weeks of clean operation and zero auto-deleveraging (ADL) surprises |
| 1, small live | Hard cap as a small fraction of the fund | ≤ 2× plus margin buffer | Re-ratification |
| 2, scale | Not opened | — | Needs a long basis history and proof through a negative-funding regime |

**Kill switch:** a trigger blocks new entries and sends a loud alert; exits stay manual. Automatic exit is prohibited, because closing in a cascade realises the worst price. Triggers:
- bridge withdrawal delay;
- ADL on our position;
- margin ratio near the liquidation buffer;
- oracle anomaly;
- depeg of the wrapped spot asset — amber above 0.5% for more than 1 hour, red above 1.5–2%, measured against an external ETH reference.

**Scope change on the same day:** extending the trial to BTC was proposed and **withdrawn by the owner on 2026-06-19**. The trial stays ETH-only.

## 3. How the proof position was actually opened (2026-07-01 mechanics, 2026-07-03 live record)

- Both legs on Hyperliquid: spot UETH long and ETH perpetual short of equal size.
- Perp at **1×** on its own margin. On this venue spot does not collateralise the perp, so the perp is margined separately; at 1× a liquidation needs roughly a +100% ETH move.
- Live check on 2026-07-03: perp and spot sizes equal to within 0.04%.
- Status recorded: **pass, adopt as carry proof**.
- An earlier attempt on 2026-06-17 had opened the short without the spot leg. It was recorded as an error and corrected.

**Note for the reader.** The ratified specification also lists an invariant that the two legs be physically separate, with spot held off Hyperliquid. The proof position held both legs on Hyperliquid; the documents we hold do not record why. On 2026-07-17 a measurement fix — the spot leg had not been read from the API — revised the reported venue exposure to Hyperliquid. The exchange export confirms that the position was closed on 24 August 2026; the close is absent from the internal journal.

## Internal sources (private, available under NDA)

| Document | Date | SHA-256 |
|---|---|---|
| Pre-registration and verdict of the funding-persistence test | 2026-06-15/16 | `5f3abfc044aeea0486d282740150e18681f1aceea5247bc5fddc58735da1c097` |
| Stage-1 carry execution specification v0.1 (ratification log inside) | 2026-06-17/19 | `f7079ccc16c769aba31b0f3f9e4594d9349dd6d7bca394a7e6b71a15ec667847` |
| Proof runbook | 2026-06-19 | `e83e3f04b8b67ed453a942d76daf63205677270c559bb18ca42d4c7e0e056451` |
| Entry mechanics of the proof position | 2026-07-01 | `544e77ae52b05ab907462b35a329ec2f71b8c8dafba9c251ba1c84489a52214a` |
| Experiment registry (live record of the proof) | 2026-07-03 | `20be95e224d952878a7e5eeca5c1d59cdef5f87663dac5e61f90f0ab6233c85d` |
| Sizing and venue-concentration correction | 2026-07-17 | `d54173e4ca41c7e553e02b78bc035f81f847da4c897ac3e160111335c59bda83` |

The June dates above are taken from the documents themselves.
