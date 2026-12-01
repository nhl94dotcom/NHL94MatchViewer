# Wins above replacement for coaches

A WAR-like number for the people who play in the leagues (first version, 2026-12-01): how many wins a coach added in a
season over what a replacement coach would have won **with the same team against the same opponents**, and where those
wins came from. Script: `analysis/coach_war.py genesis|snes` (also run by `analysis/update_all.py`). It reads the
league result databases outside the repository; the tables with people's names stay in that folder
(`coach_war_<system>_classic.csv`, one row a coach-season, and `..._career.csv`). Only the method and anonymous
figures are here.

## The short version

- **Scope:** the Classic leagues (retail rosters), regular season. A season is a league. Genesis: 19,872 games, 92
  leagues, 281 coaches. SNES: 13,065 games, 62 leagues, 182 coaches.
- **A season's goals, split four ways**, each against what an average coach would get with that team against that
  opponent:
  - **generation:** more shots;
  - **finishing:** more goals per shot (chance quality and finishing together: the database has no xG);
  - **suppression:** fewer shots against;
  - **keeping:** fewer goals per shot against (the goalie, manual in the Genesis leagues; on the SNES the computer's unless a person takes him over; and the chances given up).
- **Goals to wins:** one goal a game of difference is worth 0.127 wins a game on the Genesis (7.9 goals per win),
  0.110 on the SNES (9.1).
- **Replacement:** the median first season of coaches new to the Classic leagues, the level a league gets when it
  signs up someone new. It sits at the 39th percentile of Genesis games (34th SNES), 1.7 wins a 50-game season below
  average (2.7 SNES). **WAA**, wins above average, is in the tables too.
- **Ranges:** each coach-season has a ± from its game-by-game spread. A typical 40-game season's is about ±2 wins.

## How it works

1. **Expected shots and goals per shot.** Two ridge fits over every game side, one for shots and one for goals per shot
   (weighted by shots):
   value = mean + attacker's offence - defender's defence + attacking team - defending team + home edge.
   - **Coach terms:** each coach's offence and defence is a career term plus a season term. The season term is pulled
     harder toward 0.
   - **Team terms:** shared by all seasons. A Classic team is the same team in every season, as in
     `coach_rating.py`.
   - **One scale:** the career terms link the leagues, because the same people play at several levels and years.
     So a season is measured on one scale, not against its own league's average.
2. **What happened, game by game.** For each of a coach's games, an average coach's expected shots S_e and goals per
   shot r_e are taken from the teams, home and the opposing coach (the coach's own terms play no part). The goals then
   split exactly:
   G - S_e r_e = (S - S_e) r_e [generation] + (G - S r_e) [finishing],
   and the same for the side against him gives suppression and keeping.
   - **Unshrunk:** a coach's own results aren't pulled toward anything. As in baseball, WAR counts the season as it
     was played, luck included.
3. **Wins:** WAR = games x (goals a game above replacement) x the goals-to-wins slope. The slope is a coach-season's
   win share against its goal difference a game, over coach-seasons of 10+ games.

## How well it works

**Year to year:** each part's correlation between a coach's consecutive seasons (15+ games each):

| | Genesis (802 pairs) | SNES (550 pairs) |
|---|---|---|
| Generation | 0.69 | 0.69 |
| Finishing | 0.68 | 0.62 |
| Suppression | 0.58 | 0.70 |
| Keeping | 0.14 | 0.31 |
| All of it | 0.54 | 0.58 |

**Generation, finishing and suppression are lasting skills. Keeping is mostly luck from season to season**, a little
less so on the SNES. Finishing, often written off as luck in real hockey, is as steady as generation here. The
chances people make (one-timers, dekes, the moves the scoring maps found) are a skill, and the database's goals per
shot carries it.

**Next season:** how well each figure from one season predicts the coach's next win share (correlation):

| From the season before | Genesis | SNES |
|---|---|---|
| Win share | 0.20 | 0.30 |
| Goal difference a game | 0.22 | 0.34 |
| **WAR a game** | **0.32** | **0.40** |

The adjustment for team and schedule is what WAR adds. Next season's team and league differ, and WAR has
taken them out of the record.

**Size:** WAR in a 50-game season (coach-seasons of 20+ games):

| | Median | 90th percentile | 10th percentile | Best single season |
|---|---|---|---|---|
| Genesis | +1.8 | +11.4 | -8.4 | 22.0 ± 2.5 (40 games: win share 0.93, +4.1 goals a game) |
| SNES | +3.3 | +12.1 | -7.2 | 16.7 ± 2.1 |

The best careers reach about 290 WAR (Genesis) and 200 (SNES). The 10th best careers have about 70. About half of
all coaches have a career above replacement.

## Other leagues and the playoffs (2026-12-01)

- `coach_war.py genesis|snes --group=PREFIX` runs any league family by name (e.g. `--group=lfg_reboot`). Outside
  Classic no team terms are fitted: in leagues where each coach keeps one team all season (LFG Reboot: every coach, every
  season) the coach and the roster can't be told apart, so the number is the coach-and-team together, adjusted for
  the opponents (coach and team) and home. The replacement level is the family's own newcomers', which in a small
  family of experienced players can sit at or above average: read WAA there.
- Groups join with `+` (`--group=classic+chaos_draft`, `--group=classic+snes_draft`): one fit over all their games, team
  terms in the Classic games only, the coaches' career terms linking the families, so every season is on one scale,
  with one replacement level and one goals-to-wins slope for the lot. The draft leagues (Chaos_Draft on the Genesis,
  SNES_Draft) are snake drafts, so the rosters are roughly balanced and a coach's drafted roster counts as his: 3 of
  488 Chaos coach-seasons and none of 322 SNES Draft ones used more than one team. Alone, their parts are about as
  steady year to year as Classic's (Chaos 0.66 / 0.66 / 0.57 / 0.11; SNES Draft 0.72 / 0.73 / 0.74 / 0.32), and WAR a
  game predicts next season's win share better than the win share does (0.28 against 0.20; 0.44 against 0.35).
- `--playoffs` also scores the playoff games, kept apart from the season (`..._playoffs.csv`): each playoff game against
  what an average coach would expect from the same regular-season fit, with the season's replacement level and goals to
  wins. The regular-season tables and checks are unchanged by it; the career table then adds playoff games, win share,
  WAR (with its range and rate) and the combined regular season + playoffs, and is ordered by the combined WAR.

## Checked again (2026-12-01)

- The four parts add up to each season's goal margin against expectation; a season's WAR is their sum less the small
  replacement shift (checked on a season by hand: 0.88 + 4.96 + 5.14 + 1.14 = 12.12, less 0.03 = 12.1).
- The ranges are each season's game-to-game spread only: they leave out the uncertainty in the expectations (the team
  and opponent terms), the replacement level and the goals-to-wins slope, so they are somewhat too narrow.
- The test on next season isn't strictly out of sample: the opponents' career terms and the team terms are fitted on
  every game, the next season's included. The coach's own next season never enters his WAR, so the effect should be
  small, but it hasn't been measured.
- A difference between two of a coach's rates needs both ranges: per 50 games a 40-game season's range is about ±2.5,
  a 15-season career's about ±0.7, a career's playoffs (about 100 games) about ±1.3.

## What it can't tell you yet

- **Outside Classic,** custom teams reuse names and logos, so the roster can't be told from the coach. There, a
  coach's number would include the team they drafted or built. Not computed.
- **Chance quality and finishing** are one part. The recorded games' xG could split them for the people in them, but
  those are dozens of games.
- **Uncounted saves:** the database's shots are the game's own count, which misses some saves (the goalie's stick on
  low shots), about the same for everyone.
- **Playoffs** are kept out of WAR; `--playoffs` scores them separately.
- **The keeping part** counts a season as played. As a forecast it should be shrunk most of the way to average. A
  "skill" version weighting each part by its steadiness would predict better still. Not built yet.
- **Ties** count half a win. The league gives no point for an overtime loss, and an overtime win counts as a win.
