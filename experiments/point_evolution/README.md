# Point evolution: how the sport changed, players set aside

Every other experiment here starts from a player. This one drops the names and asks how
professional points themselves changed across the charted decades: what kind of point it
was, how the serve and return were played, which wing and which line the rally used. The
original idea was a phylogenetic tree of tennis strategy. Part of the answer is whether a
tree is the right shape at all.

```bash
uv run python experiments/point_evolution/run.py
```

Writes `reports/point_evolution.md`, `reports/point_evolution_periods.csv` (every adjusted
rate per period with its 90% interval) and `reports/figures/point_evolution_*.png`. About
15 seconds.

## Files

- **`features.py`** — one row of counts per (match, side), decoded with the shared notation
  decoder. 18 rates with their own charted denominators (a direction share is over strokes
  whose direction was charted), plus eight mutually exclusive point types.
- **`profiles.py`** — period profiles with the controls below, and the player bootstrap.
- **`shape.py`** — PCA, chain fit, neighbour-joining, and the distances the tree question
  turns on.
- **`run.py`** — the report and figures.

## What got charted is the first finding

Volunteers choose what to chart, and the choice moves with the decades. Before 2010 the
corpus is mostly late rounds between a few stars charted by a few people: 92% of men's
matches before 1985 are quarterfinals or later, the top three women are 71% of points
before 1990, and one charter accounts for 80% of the early men's matches. From 2015 the
corpus is broad: 60 to 100 effective players per period, about a third late rounds.

So an era average taken raw would partly describe who the charters liked watching. The
controls:

- **Player cap.** No player contributes more than 3,000 points to a period.
- **Fixed surface x stage mix.** Rates are taken per cell (hard, clay, grass x early or
  late round) and recombined at the same weights in every period.
- **Players are the bootstrap unit.** A period built on 18 players gets the wide interval
  it deserves.
- **Within-charter check.** Three charters (Edo, Isaac, BG) chart every decade. A change
  that shows up in their matches alone is not a change in who is charting.

The adjusted and raw changes agree to about 0.1 SD on almost every feature, so star
dominance and surface mix were not driving the headline trends. The within-charter check
flags **through the middle** as partly a charting convention (it moves +2.5 SD between
other charters but +0.6 within the three), and leaves the large changes standing.

## What changed

Units are between-player SDs: 1.0 is how far apart a typical pair of players sit.

- **The net disappeared, then the slice.** Men's serve-and-volley went from 39% of
  returned serves (1985–99) to 6% (2015 on), strokes at the net from 20% to 5.5%. The drop
  is steepest between 1995–99 and 2005–09. Women's serve-and-volley was already rare by
  1990–94; their bigger change is the slice: sliced returns 28% → 10%, slice in rallies 23%
  → 10%.
- **The return got deeper**, the largest change on either tour: 17% → 31% of charted
  returns deep for men, 17% → 34% for women (+1.9 and +3.5 SD), and it holds within
  charter.
- **Forehand-first.** Forehand share of groundstrokes 48% → 55% (both tours), the server's
  third ball a forehand 55% → 65% for men. Down-the-line replies fell for men.
- **The drop shot tripled**, from rare to about 2% of strokes, and keeps rising.
- **Points got shorter at the bottom and didn't get longer at the top.** Women's average
  rally fell from 5.35 to 4.74 strokes. Men's rally length fell into the late 1990s (the
  big-serve years) and recovered.
- **Serve dominance peaked and receded.** The men's unreturned-serve share rose to about
  32% in 1995–99 and fell back to about 29%. That reversal is most of PC2.

## Is it a tree?

**No, and forcing one would be misleading.** A phylogeny claims lineages that split and
then evolve apart. What the data shows instead:

- **One axis, in time order.** PC1 carries 78% (men) / 76% (women) of the between-period
  variance and orders the periods chronologically (Spearman +0.98). Its poles are net play
  and serve-and-volley at one end, deep returns and forehand share at the other. The
  neighbour-joining tree on the same distances is a caterpillar that just lists the periods
  in order: a timeline drawn as a tree.
- **The walk isn't straight.** A time-ordered chain reproduces the direct distances at about
  0.6, because of reversals (the 1990s serve peak) and because recent steps are close to
  their noise.
- **The candidate lineages converge.** Surfaces are the one thing in the data that could
  behave like separate branches. Men's clay and grass tennis sat 7.5 to 8.8 SDs apart
  through the 1990s and about 3 from 2000 on; grass and hard went from 6.8 to under 2.
  That is homogenisation, the opposite of branching. Men and women stay about 3 SDs apart
  in every period since 1995, moving in parallel.
- **Change has slowed.** The men's period-to-period step was 1.0 to 1.8 SDs through
  2004 and 0.5 to 0.9 since, close to its noise.

So the honest picture is a **trajectory** (one dominant direction with a reversal on the
serve), plus **convergence** of the surfaces. A branching diagram would only fit if the unit
were something that does branch, such as point *patterns* that appear, spread and die
out. That is a possible next step; this pass doesn't attempt it.

## Limitations

- **Pre-1995 women and pre-1985 men are thin**: 18 players or fewer, intervals several
  SDs wide. Read them as direction, not level.
- **Old matches were charted from surviving video**, which over-represents finals and
  famous matches. The stage control helps; nothing can fix which matches were filmed.
- **A charter-convention change within the three all-era charters would not be caught.**
  The check rules out a change in *who* charts, not a change in *how* they chart.
- Forced and unforced errors are pooled on purpose: that split is a charter's judgement.
- Serve speed, spin and court position are not charted, so "the return got deeper" is a
  statement about where it landed, not how hard it was hit.
