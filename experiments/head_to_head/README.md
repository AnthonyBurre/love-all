# Head-to-head: does a rivalry say anything its two players' profiles don't?

A matchup panel already shows each player's charted profile. A head-to-head page is
only worth building if the meetings *between* two players carry signal beyond that:
if A slices more, serves wider or wins fewer return points against B than A's own
profile and B's effect on everyone else together predict, and does so consistently
across their meetings. This is a feasibility study. It counts the pairs, measures
how many meetings a pair needs before its own numbers are mostly signal, checks that
on held-out meetings, lists the contenders for the coming Australian Open, and works
Sinner–Alcaraz through.

```bash
uv run python experiments/head_to_head/run.py                # ~12 min, writes the report
uv run python experiments/head_to_head/run.py --report-only  # re-render from the cache
```

`run.py` writes `reports/head_to_head.md` (every table quoted below),
`reports/head_to_head_pairs.csv` (every pair, its meeting count, years and whether
both players are active) and two figures. Per-match features are in `features.py`:
the `player_styles` fingerprint counters kept per match, plus serve and return points
won.

## Verdict

**Build a matchup page, but drive it from the opponent adjustment, not from the
head-to-head history.** The part of a matchup a fan would call "how A plays B" is
mostly *B's effect on everyone*, which needs no meetings at all: against Alcaraz,
Sinner's expected serve points won drop from his 69.3% profile to 63.5%, and in
their 18 charted meetings he won 63.9%. That layer works for every pair in a draw.
The rivalry-specific layer on top is real but small, needs 5+ meetings for style
statistics and ~30 for points won, and clears that bar for about ten pairs among
the current contenders.

Three things not to do:

- **Never print the raw "in their meetings" average** as the headline. Scored on
  the next meeting, it is a worse forecast than the player's own recent profile for
  13 of 14 men's statistics, by 2% (slice rate) to 53% (double faults) more error.
  Only rally length comes out ahead.
- **Never show a rivalry effect on return depth or women's T serves.** Their
  apparent rivalry signal is charter habit: it vanishes, or goes negative, when only
  meetings typed by different charters are compared.
- **Don't promise a point-won edge from history.** Serve and return points won need
  ~30 meetings (men) for the pair mean to be half signal. No active pair has that.

## What it finds

**Coverage is a men's story.** 220 men's pairs have 5+ charted meetings (87 of them
active), 54 have 10+, 21 have 15+. Women: 39 with 5+ (18 active), five with 10+, one
with 15+. Djokovic–Nadal leads at 52. Among active players, Alcaraz–Sinner has 19,
Medvedev–Sinner 16, Zverev–Sinner 15, Zverev–Medvedev 14; the top women's pair is
Rybakina–Swiatek at 10.

**The opponent adjustment does more than the history.** On the same rivalry
meetings, swapping the player's own profile for the no-rivalry expectation (profile
plus surface, opponent hand and the opponent's effect on everyone) removes 10–12% of
the men's error on serve and return points won, 21% on slice rate and unforced
errors and 38% on rally length, with no meetings needed. Where it doesn't help is
serve direction and double faults (−1% to −8%): opponents barely move those, so the
adjustment only adds noise, and a page should leave them at the profile.

**A rivalry effect exists, and it is about style, not results.** As a share of the
match-to-match variance left after the baseline (the matchup ICC), the
different-charter estimate is 0.16–0.18 for the men's forehand share, slice rate,
sliced returns and rally length, and 0.03 for serve and return points won. In
meetings needed for the pair's own average to be 50% signal:

| statistic | men | women |
| --- | --- | --- |
| groundstrokes hit as forehands | 5 | 3 |
| points of 7+ shots | 5 | 4 |
| rally shots sliced / returns sliced | 5 / 5 | 9 / 14 |
| groundstroke winners per point | 6 | 4 |
| rally shots at the net | 9 | 5 |
| 1st serves wide | 8 | 9 |
| aces | 15 | 6 |
| unforced errors | 22 | 10 |
| serve / return points won | 30 / 29 | 8 / 8 |
| 1st serves down the T | 46 | never |
| returns landing deep | never | 8 |

These are the conservative (different-charter) figures; the all-meetings figures
in the report need up to 4x fewer meetings. Women's numbers rest on far fewer pairs.

**Held out, it helps a little, and more with more meetings.** Predicting each
meeting from the earlier ones (shrinkage fit on the other half of pairs), adding the
rivalry term removes 13–14% of the men's next-meeting error on forehand share and
slice rate, rising from ~8% after one earlier meeting to ~18–24% after seven or
more. On points won it removes 2–3%. Scoring only meetings typed by a charter who
did none of the earlier ones roughly halves those gains (forehand share holds best,
at 10.7%), which is the honest number.

**Among the contenders, almost nothing individual survives multiple testing.**
Across 888 pair-by-statistic tests on the 33 contender pairs with 4+ meetings
(2026 year-end top 10s plus Djokovic), seven survive Benjamini–Hochberg at q = 0.10.
Six read as tennis: Medvedev wins 69.7% of serve points against Zverev against
63.8% expected, and hits 53.9% of his groundstrokes as forehands against 45.6%;
Djokovic serves 46.1% of first serves down the T against Sinner against 38.7%;
Sinner double-faults 0.8% against Shelton against 4.0% expected; Zverev hits
46.3% forehands against Djokovic against 51.2%; Pegula slices 5.6% of returns
against Swiatek against 10.7%. The seventh
flag (Andreeva's slice rate against Kostyuk, 11.6% vs 12.4%) is a tiny gap on four very
consistent matches, the kind of result a minimum effect size would screen out. Sinner–Alcaraz,
Medvedev–Sinner and Zverev–Sinner, the three best-charted active pairs, have none.

## Worked example: Sinner–Alcaraz (19 meetings, 2019–2026, 5 charters)

The best-charted active rivalry, and a likely late-round meeting in Melbourne.

- **The opponent adjustment carries it.** Sinner's profile serve-points-won is
  69.3%; against Alcaraz the baseline expects 63.5% and he won 63.9%. Alcaraz:
  68.0% profile, 62.5% expected, 62.5% actual. Both serve less well against each
  other by about the margin each one's return costs everybody. Same for aces
  (Sinner 9.0% profile, 6.2% expected, 4.9% actual).
- **What the rivalry adds is suggestive, not confirmed.** Sinner's unforced errors
  run 19.1% against 15.3% expected (p = 0.006), he slices more (5.9% against 4.1%)
  and double-faults more (3.6% against 2.3%); Alcaraz comes to the net less (6.9%
  against 9.2%, p = 0.007) and serves less down the T (28.0% against 32.3%). None of
  these survives the correction across all contender pairs, so a page should show
  them shrunk (Sinner's unforced errors +1.7 points, Alcaraz's net rate −1.5) or not
  at all.
- **Alcaraz's returns land deep 19.7% of the time against Sinner against 27.7%
  expected,** the biggest raw gap in the pair. It is exactly the kind of number to
  leave off: return depth fails the charter check.

## Method

- **Unit.** One player's side of one match, 24,460 of them. A statistic needs a
  denominator of 20 in a match to count.
- **Baseline (no rivalry).** The player's own mean over a ±2-year window with every
  match against this opponent removed, so the rivalry can't leak into its own
  expectation; plus shrunk player-by-surface and player-by-opponent-hand offsets,
  also computed without this opponent ("A against lefties" is not a rivalry
  finding); plus the opponent's effect on everyone else in the window (shrunk,
  without this player).
- **Rivalry variance.** Match noise is independent across matches, so the average
  product of residuals from two *different* meetings of the same directed pair
  estimates the variance of a true pair effect. Three things also make meetings
  covary and are subtracted: form and scheduling clusters (a placebo built from the
  same player's nearest-date matches on the same surface against same-handed
  *other* opponents), error in the opponent estimate that all meetings share (its
  sampling variance, propagated), and the charter (the conservative estimate uses
  only meeting pairs typed by different charters). 90% intervals bootstrap pairs.
- **Held out.** Each meeting predicted from the earlier ones by Spearman–Brown
  shrinkage, with the ICC fit on the other half of pairs (crc32 split).
- **Contenders.** Published 2026 year-end top 10s, both tours, plus Djokovic; pairs
  with 4+ meetings. Flags are t-tests on the meetings' residuals (3 df for a
  four-meeting pair, which is why a z cut is not used), BH across all of them,
  restricted to statistics that pass the charter check.

## Caveats

- **Charters chart rivalries.** Big rivalries are typed by a few prolific charters,
  and slice/drive, forced/unforced and depth are judgement calls. The
  different-charter figures are the ones to trust; women's sliced returns lose three
  quarters of their apparent signal to it.
- **The baseline's window looks forward.** A player's ±2-year mean uses matches after
  the meeting being predicted. Both methods in the held-out test share that
  baseline, so the comparison between them is fair, but neither is a pure forecast.
- **Rally length is a match statistic.** "Points of 7+ shots" is the same for both
  players, so it appears twice in the pair tables with the same value.
- **Charted meetings are not all meetings.** Charting favours big matches, so a
  rivalry's charted record skews to finals and Slams.
- **Contender list.** Year-end top 10s from published lists, checked 2026-12-29. It
  is not the Australian Open seeding, which depends on January results and
  withdrawals.
