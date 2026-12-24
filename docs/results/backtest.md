# Backtest of the pick rule

Generated 2026-12-23 16:29 UTC by `python src/evaluate.py` (optimizer_v1 §8). Sites of the new-site test (opened late, never seen by the model) are picked by each ranking until 20% of the class's test sites are picked, keeping the class's spacing between picks. The model and nearest neighbours rank by lifetime profit ÷ investment of their predicted occupancy (the optimizer's rule with the default costs and growth, no budget); "as in the app" = operator unknown, fixed age; the supply gap ranks by its score; random is the mean of many random orders. Outcomes use what the picked sites really did: their observed occupancy, and the lifetime profit the same sizing gives for that observed occupancy.

Limits: the test sites are places operators already chose, so the backtest checks the ranking among plausible sites, not the search over all parking lots; observed occupancy is served, not arriving, demand.

## AC

353 test sites, 71 picks, spacing 500 m.

| Ranking | Picks | Observed mean occupancy | Observed lifetime profit per site | Share profitable |
|---|---|---|---|---|
| model (pick rule) | 71 | 18.7% (4.5 h) | €3,218 | 58% |
| model as in the app | 71 | 19.1% (4.6 h) | €3,611 | 54% |
| nearest neighbours | 71 | 18.7% (4.5 h) | €3,134 | 52% |
| supply gap | 71 | 16.6% (4.0 h) | €1,280 | 45% |
| random (mean of 100) | 71 | 12.6% (3.0 h) | €-2,657 | 31% |
| all test sites | 353 | 12.5% (3.0 h) | €-2,753 | 30% |

## DC

343 test sites, 69 picks, spacing 3,000 m.

| Ranking | Picks | Observed mean occupancy | Observed lifetime profit per site | Share profitable |
|---|---|---|---|---|
| model (pick rule) | 69 | 22.0% (5.3 h) | €521,252 | 99% |
| model as in the app | 69 | 17.8% (4.3 h) | €380,249 | 94% |
| nearest neighbours | 69 | 15.3% (3.7 h) | €308,379 | 88% |
| supply gap | 69 | 14.2% (3.4 h) | €268,085 | 93% |
| random (mean of 100) | 69 | 14.2% (3.4 h) | €270,706 | 87% |
| all test sites | 343 | 14.4% (3.5 h) | €279,078 | 87% |
