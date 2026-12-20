# Backtest of the pick rule

Generated 2026-12-10 09:31 UTC by `python src/evaluate.py` (optimizer_v1 §8). Sites of the new-site test (opened late, never seen by the model) are picked by each ranking until 20% of the class's test sites are picked, keeping the class's spacing between picks. The model and nearest neighbours rank by lifetime profit ÷ investment of their predicted occupancy (the optimizer's rule with the default costs and growth, no budget); the supply gap ranks by its score; random is the mean of many random orders. Outcomes use what the picked sites really did: their observed occupancy, and the lifetime profit the same sizing gives for that observed occupancy.

Limits: the test sites are places operators already chose, so the backtest checks the ranking among plausible sites, not the search over all parking lots; observed occupancy is served, not arriving, demand.

## AC

283 test sites, 57 picks, spacing 500 m.

| Ranking | Picks | Observed mean occupancy | Observed lifetime profit per site | Share profitable |
|---|---|---|---|---|
| model (pick rule) | 57 | 15.8% (3.8 h) | €-485 | 47% |
| nearest neighbours | 57 | 14.5% (3.5 h) | €-1,631 | 39% |
| supply gap | 57 | 14.6% (3.5 h) | €-1,631 | 39% |
| random (mean of 100) | 57 | 11.1% (2.7 h) | €-4,572 | 24% |
| all test sites | 283 | 10.9% (2.6 h) | €-4,724 | 23% |

## DC

323 test sites, 65 picks, spacing 3,000 m.

| Ranking | Picks | Observed mean occupancy | Observed lifetime profit per site | Share profitable |
|---|---|---|---|---|
| model (pick rule) | 65 | 13.5% (3.2 h) | €32,553 | 55% |
| nearest neighbours | 65 | 9.0% (2.2 h) | €-48,532 | 23% |
| supply gap | 65 | 9.2% (2.2 h) | €-44,662 | 25% |
| random (mean of 100) | 65 | 10.1% (2.4 h) | €-30,057 | 29% |
| all test sites | 323 | 10.2% (2.4 h) | €-28,290 | 29% |
