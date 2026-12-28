# The bot inside the ROM: plan

The aim (the user, 2026-12-24): a computer opponent in the ROM itself that plays like our bot, planned so that each
improvement of the bot can be carried into a new version with little work. Genesis first. Steps 1 and 2 are done
(2026-12-24): the hooks work in a test ROM; its brain only skates at the puck so far.

## The main decision: the ROM presses the bot's buttons

Two ways to do it:

| | A. Rewrite the computer's decisions | B. The ROM plays controller 2 |
|---|---|---|
| How | New shot, pass and skating code in the computer's own routines | The computer's team is given to pad 2, and our code writes pad 2's buttons each frame |
| A new bot rule | Thought out again in terms of the game's routines | The same rule, the same answer: a direction and buttons |
| Checking a version | Only by results over many games | Frame by frame: the ROM's buttons against `bot.py`'s from the same moment |
| Fairness | The computer's advantages stay (its carrier accelerates twice as fast, its shots are aimed for it) | A person's rules, as in games against the bot today |
| Limit | Reaches all five skaters | One skater at a time; his teammates stay the game's own |

**B is the base, with A for the teammates later.** The game takes pad 2 from one byte (`PadRaw2`, read by `ReadJoy2`),
and the bot already plays through that pad in the harness, so B's play is known to work; what's new is only running it
on the console's processor. The teammates (getting open for a one-timer, guarding the slot) are what the bot could
never control. They come as a separate layer with its own switch, so that each layer's worth can be measured.

## Four parts that change at different speeds

1. **The hooks** (assembly, small; should hardly ever change): the call each game loop, pad 2's byte, giving the team
   to pad 2 at the start of a game and taking it back at the end, the menu line.
2. **The reader** (one per game build): copies what the bot looks at into one fixed block: for each skater the place,
   speed, position, facing, flags, hand, animation, Shot Power and weight; the puck and its carrier; the score. Every
   address is in one settings file. A moved address, a league ROM or the SNES changes this part only.
3. **The brain**: that block in, a direction and buttons out. It knows nothing of the ROM. This is the part that
   follows the bot.
4. **The numbers** (generated, never typed in): the rules' settings, taken from `bot.py`'s own dictionaries by a
   script, and the libraries of people's plays packed from their JSON files. A re-tuned bot is then a rebuild with no
   new code.

**The brain is written in assembly** (the user's choice, 2026-12-24: no C compiler and no Docker), with the assembler that
comes with the disassembly. It is the fastest on the console and needs nothing installed. The price is that each rule is
written twice, so a **Python twin** holds the two together: the same rule in Python, in whole numbers, working from the
same block. The twin is tried for strength in the harness first; then `rom_bot_check.py` plays the ROM and works every
decision out again with the twin. The buttons must be the same every time.

## Carrying a new bot version over

1. In the ledger below, sort the bot's change: **numbers** (rebuild), **rule** (port it), **library** (repack), or
   **left out**, with the reason.
2. Port it behind its own switch, one switch a rule, all off = the last version.
3. **The Python twin first:** its strength in paired games against `bot.py`'s version. Differences are allowed only
   where the ledger says the rule was simplified.
4. **ROM against twin:** the buttons must match on every decision of a few whole games (`rom_bot_check.py play`).
5. **Strength:** paired games on the same seeds and matchups with the sides swapped, new against last version, and
   against the original computer.
6. **Cost:** late game loops against the original ROM.
7. Number it, note it in the ledger, keep the build's recipe. The user plays it before it becomes the default.

Names: **ROM Bot N (from GENS Bot M)**, numbered apart from the bots. The number is written in the ROM, so the helper
can tell these games and keep them out of the studies of people's play (`tools/bot_games.py`).

## Room and time

- **ROM:** the game is 1 MB and can grow to 2 MB. The goal library (86 goals) packs to about 40 KB and the EA Specials
  (113 tries) to about 55 KB *(estimates)*. Room isn't the problem.
- **RAM:** free ranges are known, but NOSE4Web's options and the disassembly's mods use parts of them, so the brain's
  block has a movable address, checked on each build.
- **Processor time is the real limit** (measured 2026-12-24, STUDY_NOTES "The Genesis game's processor time"). The
  original is busy 97% of the time and 6.3% of its game loops come late: there is no room for a brain. With the
  disassembly project's `speed` mod it is busy 91.5% and 0.7% are late, about 22 raster lines spare a loop (some 10,000
  processor cycles), every step is worked out exactly as in the original, and 48 games a build show no change in goals, shots, checks or
  penalties. **So the speed-up goes in first.** The
  target with the brain: no more late loops than the original has. The means: spread slow
  searches over several loops, and hold the last buttons when a loop is already late.
- **Following people's goals frame by frame** is the costly rule: `bot.py` compares each frame with perhaps 2,000
  recorded ones *(estimate)*, more than a whole frame of the console's time. It needs a sorted, thinned library
  and a search spread out, so it comes late.

## What already exists

The Genesis disassembly project has a `cpu` mod with a "Human-like" level (its `mods/cpu/`): approach A, with quicker
thinking, good shots taken at once, better faceoffs and an earlier goalie pull. Its own 48-game test: 1.46 goals a game
for and 1.52 against, where its unchanged computer had 1.19 and 1.69. It is our second yardstick after the original
computer. Its test also warns that quick shots alone gave more goals against. We copy none of its code without asking.
Its `difficulty` mod raises ratings; ours would not.

## Steps

Each step ends with a result to look at before the next.

1. **Can a console-sized bot still win?** No ROM changes: in the harness, `bot.py` cut down to what the ROM could do
   (deciding once per game loop, whole numbers, no library), against GENS Bot 114 and the original computer. This
   settles which rules matter enough to port, before any is ported.
   **First chunk (2026-12-24, 248 games, STUDY_NOTES "A console-sized bot"): yes.** Without libraries, deciding every
   second frame, in whole numbers, it beats the computer by 2.50 ± 0.49 goals a game (26 of 32 won; the full bot +4.50)
   and loses to the full bot by 1.10 ± 0.38. The slower deciding costs the most, the rough maths nothing measurable, and a
   decision needs only about 7 distances: so aim to decide on every loop.
   **The rules one at a time (388 more games):** only taking its own goalie matters (3.0 ± 0.6 goals a game). A **lean** bot,
   with the goalie and open-net rules and none of the other three, is level with GENS Bot 114 (+0.42 ± 0.29 over 60 games)
   and beats the computer by 3.25 ± 0.58, deciding every frame. **Lean is what ROM Bot 1 will be. Step 1 is done.**
2. **The empty frame,** on a build with the speed-up. The hooks, the reader and a brain that only skates at the puck, in the ROM. Checks: buttons
   arrive as from a real pad 2; off = the original game, frame by frame; the cost; and every place where the game asks
   whether pad 2 is in use (pause, records, playoffs, shootouts, penalty shots, the demo).
   **Done (2026-12-24, STUDY_NOTES "The bot's hooks in the ROM").** All 96,320 decisions as the twin's; off, the game plays
   as the original does (90,578 loops the same); 6 of 262 raster lines a decision; every way into a game right.
   Source `analysis/scoring_map/romhacks/rombot94/`, build `rom_bot_build.py`, checks `rom_bot_check.py`. A one-player game
   gives the computer's team to the bot by itself. Not made yet: a menu line to switch it (now a byte in the ROM).
3. **ROM Bot 1:** the smallest rule set that step 1 found strong. The user plays it.
   **Built (2026-12-24, STUDY_NOTES "ROM Bot 1").** All the lean rules, in assembly, every decision as the Python twin's. Level
   with GENS Bot 114 (-0.10 +- 0.44 goals a game, 60 games), 32 of 32 won against the computer. It runs without the
   speed-up too, at about 2 more late loops in 100. The user played it: ran great, but never deked on a free run.
4. **ROM Bot 2 and up,** a few rules at a time from the ledger.
   **ROM Bot 2 built (2026-12-24, STUDY_NOTES "ROM Bot 2").** The deke on free runs, both sides, and less of it after stops.
   In the ROM itself 45 to 50% of free runs scored on the game's goalie (ROM Bot 1 19 to 29%). **Next: the user plays it.**
   The user played it (2026-12-24): the dekes pretty good, no slapshots seen.
   **ROM Bot 3 built (2026-12-24, STUDY_NOTES "ROM Bot 3").** A scripted EA Special on free runs up his forehand's wing (half its tries
   score, on a goalie played people's way too, where the deke scores 13%), slapshots from the slot by strong shooters (about 2 a game),
   and the difficulty line of step 5. Level with GENS Bot 114, 30 of 32 won against the computer. **Next: the user plays and posts it**
   (`rom_bot_release.py`: patch files, never the ROM). The rule for every port: time split-second
   moves in frames, not decisions, and try them in the ROM itself.
5. **Difficulty:** the online bot's method (reacting some frames late, its dials turned down: `bot_level.py`), not
   changed ratings. **Done in ROM Bot 3:** Game Setup's last line, Expert (the default), Original (no bot), Easy, Medium, Hard. An easier
   level presses its buttons 8, 4 or 2 decisions late and takes its own goalie less often. Against the computer: Expert +3.5 goals a game, Hard
   +2.1, Medium +1.3, Easy -0.1.
6. **More people** (the user, 2026-12-24: wanted, up to four players on the Genesis and five on the SNES, but **the better
   single-player game comes first**: nothing here may delay it or make it worse):
   - **People together against the computer:** the bot has the computer's team on a controller nobody uses. Now it only
     joins when controller 2 is free; the third or fourth needs its own hooks. With every controller taken by people, it
     needs a controller of its own that exists only in memory: to be looked into.
   - **People on both teams:** no team for the bot. Only the teammates' layer below can help there.
   - **The teammates' layer:** the computer's own skaters placed, covering and getting open better, in every mode and for
     both teams alike. It changes the game's logic, so its own option, off by default; measured with the brain on and off.
7. **Handing it on:** a patch with its addresses as settings for NOSE4Web, as `intreport94s_patch.asm` is.
   Agreed with NOSE4Web (2026-12-24):
   - ROM Bot 3 needs 15 bytes more, to $FFEAF4 (the level, its late buttons, the EA Special): agreed (2026-12-24). In NOSE4Web's patch the level can be
     set by a byte too, where a menu line isn't wanted.
   - RAM $FFEA00-$FFEAE5, which it keeps clear on NHL '94 (its NHL '95 options use it). Its shot map and QR code use the first place.
   - The seven hooks only, each the size of what it replaces: its own changes sit close by at $F69C, $F758 and $F7CA.
   - On 3 MB fighting ROMs the code below $1F9A00. EVO refused: its code differs at the hooks.
   - No menu line at first: NOSE4Web sets the on / off byte after `ROMBOT94` and the version byte.
   - **To deliver with the patch (2026-12-24):** the level byte's place from the marker; the version byte's top bit set in the patch ($83) and clear in our own ROMs
     ($03), so that NOSE4Web leaves ours alone; a test ROM (retail with only the patch in) or its CRC32 for each level, which it matches byte for byte; the final
     size. Then it sends trial ROMs, a league ROM and one with fighting among them. A ROM without room is refused.
   - **Built (2026-12-24): `rom_bot_patch.py`** (build, apply, crc, pack; NOSE4Web gets the block, the list of hooks and the CRC32s). 8,120 bytes, the same at
     every address, so no list of places to adjust. Any level byte but 0, 2, 3 and 4 is Expert. New in it, and only in it: a rule for fights (`fight94.asm`),
     which ROMs with chaos's fighting need. Checked on retail and seven of NOSE4Web's builds: STUDY_NOTES "The ROM bot as a patch". NOSE4Web's trial
     ROMs with it in (CDL 12, fighting, all options) checked the same day: all passed.
     The bot is live on NOSE4Web's site (2026-12-24). **Asked for next:** the disassembly's speed-up as its own patch in the same form, tested on
     league ROMs, with late loops measured with the bot and the speed-up both on. **Done 2026-12-25:** `rom_speed_patch.py` (STUDY_NOTES "The speed-up as a patch"): with both on 5 to 7% late.
   - The original bytes at each hook in the patch, so that it can be taken out again.
   - The speed-up: abdulahmad's, and allowed since 2026-12-24 with credit. Not in the first patch; to be tested on league ROMs before it is offered.
   - **Credit is a condition** (NHL94Genesis README, "Credits and derivative works"): in the README, in every release's notes and in any text file
     in a release's zip, name abdulahmad with the link, chaos, StaticEck, McMarkis (Mhopkinsinc) and Drezz, with special thanks to smozoma and
     kingraph. Pages in the title's credits are welcome, not required; the boot screens are not needed.
     NOSE4Web agreed (2026-12-24): README, Help page, the Hacks page when either option is turned on, and any release's notes; title credits left alone.
   - With the speed-up NOSE4Web wants what the bot's patch has: the places it changes with their original bytes, the RAM it uses, a version number,
     and which of its options it was tested with.
   - To test with it: no flip passes, hold A to change lines, charged punch, punch out of a grab, Practice.
8. **The SNES bot in the SNES ROM** (the user, 2026-12-24: planned, not optional), after ROM Bot 1 plays on the Genesis:
   - **Time first:** the SNES game's spare processor time, for the original and for the SA-1 builds apart, before any code.
     **Done for the SA-1 build (2026-12-24): there is room.** The base is the SA-1 source's branch with the original 26 teams (`t3/sa1-94teams`; the
     user's choice: SA-1, retail teams). `snes_spare_time.py` wastes a set time on the SA-1 before `updateplayers` in every frame of a computer
     game: 40 raster lines, no late frame; 60, 0.1%; 80, 1.4%; 100, 10%. The Genesis bot's decision takes 14 lines there, 99% within 40.
     In Snes9x only: the source's own count in Mesen leaves about 66 lines on average. The original 1 MB game runs at 30 frames a
     second for want of time and isn't a candidate.
   - **The hook:** `DoGameFrame` gives the SA-1 one job, `updateplayers`; the bot goes in front of it in the same job. Free banks $B9-$BF.
     The SA-1 sees ROM, I-RAM and BW-RAM only, so the bot's state goes in BW-RAM (a free place to be measured).
   - **NOSE4Web's proposal (2026-12-24):**
     - RAM $40:C000-$40:C1FF (BW-RAM), inside the range found never written on two SA-1 builds ($40:BFFE-$40:E67B); its options use none of it. To be
       measured on each build supported, and the bot clears its own block. Not $40:4800-$5FFF.
     - Hooks it keeps clear on its three SA-1 builds: GetNewPresses (pad 2), updateplayers (the pad to d0-d3), periodicevents' first calls, StartGame
       (counting pads), ChkGoalies and ReturnGoalies (teampads), puckfaceoff (cont1team). It wants to hear which ones are really used.
     - The patch: each place found by the code round it, the supported builds listed; the code in one 32 KB bank, able to go in any bank; a marker, a version
       byte, an on / off byte, the original bytes at each hook, no menu line at first.
     - To test with: goalie pull with L+R (it changes ChkGoalies), no flip passes, line changes with the line box timer, 3-on-3 overtime, season
       shootouts, fighting, manual goalies, the SA-1 timing fixes.
     - **Credit:** abdulahmad's NHL94SNES has the Genesis one's terms, with its own link (https://github.com/abdulahmad/NHL94SNES); McMarkis for the SA-1 builds.
     - **The SA-1 source is private; McMarkis said yes to the SNES ROM bot being built from it and released (2026-12-24).** Its source text stays out of this repository. SA-1 builds only: the 30 frames a second games have no time.
     - **Agreed (2026-12-24):** $40:C000-$40:C1FF and the hooks reserved, SA-1 builds only. The bot's turn: at $9F:8637 `DoGameFrame` hands the SA-1 the address of
       `updateplayers` ($9F:86A0; the same on four builds); the two `lda #` there get the bot's address (four bytes) and the bot ends with `jml $9F86A0`.
       periodicevents' hook is then not needed. Keep the code under 16 KB (the World Cup ROM's longest free run is 31,381 bytes and shrinking). The level
       byte with the Genesis's names and values.
     - **Genesis (2026-12-24):** $FFEA00-$FFEAF4 is the bot's (checked by NOSE4Web with its 130 options on). The level byte: 0 Expert, 2 Easy, 3 Medium, 4 Hard; anything
       else is Expert; "Original" isn't offered (it is the bot off). Under 8 KB: CDL Season 12 with nearly every option on has no room for 8 KB.
   - **Step 1 done (2026-12-24): a small bot is enough.** On the SA-1 build with retail teams, manual goalies: SNES Bot 9 without its two libraries, the scripted
     deke, the lane slapshot, the burst for a loose puck and the side step (`nn=0,otp=0,sdeke=0,lane=0,chase=0,evade=0`) against the whole of it: +0.29 +- 0.19 goals
     a game (24 games); against the computer +2.50 +- 0.47 (14-1-3). Without the libraries only: -0.46 +- 0.37.
   - **Step 2, first build (2026-12-24): it plays in the ROM.** The brain is one file, `romhacks/rombot94s/brain.py`, a small subset of Python: it runs as the twin
     in the harness and `py65816.py` compiles it to the SA-1's code, so a rule is changed in one place. `sim65816.py` runs the compiled code without
     a console against the Python; `romhacks/rombot94s/glue.asm` has the hooks and the reader, `snes_rom_bot_build.py` puts all of it into a finished ROM as a patch, finding the
     places by their bytes. 15.7 KB, $40:C000-$C1EF, 54 bytes changed in the game's own code. A decision: 6.6 raster lines (median), 13 at 99%, 55 in the slowest seen in the simulator, of about 60 free.
     First 3,988 decisions in the ROM: all as the Python's, no late frame. (The Genesis's went through hand-written assembly.)
   - **Hooks used:** StartGame (teampads cleared: joins), FigureJoy (leaves), DoGameFrame's job address, puckfaceoff (line changes: three places),
     ChkGoalies and ReturnGoalies (the goalie pull): the bot's team changes lines and pulls its goalie as the computer's. GetNewPresses isn't hooked: the bot writes pad 2's
     words at the start of the job.
   - **Step 3, SNES ROM Bot 1 (2026-12-24), built and checked, not yet played by a person:** the Difficulty line (Expert, Original, Easy, Medium, Hard; the word at
     $40:C1F0, read when a game starts), title credits, a fight rule, `rombot94s/README.txt`; the patch by `rom_bot_release.py` from the original 1 MB ROM. Checks in STUDY_NOTES "SNES ROM Bot 1".
   - **Version 2, first the deke:** it has the Genesis's timing and gets in too deep and wide. Then slapshots (the SNES's Shot Power never reaches the
     Genesis's threshold) and fights (about even with the game's own fighter).
   - **Still to do for NOSE4Web:** the hooks used, $40:C000-$C1F1 measured on each build it supports, the patch in a form that goes in any bank.
   - **The rules:** SNES Bot 9 runs on `bot.py`'s code through `snes_view.py`, with its own switches, button holds, lane
     slapshot and deke, so `rom_bot_twin.py` cuts it down the same way. Then step 1 again for it: which of its rules a
     console-sized version needs.
   - **New for it:** the reader, the hooks and the brain's assembly (another processor), checked against its Python twin as on
     the Genesis.
   - **So on the Genesis now:** the twin sees only the block and the numbers, nothing of the Genesis's memory.

## The ledger

What each part of GENS Bot 114 was worth, where measured, and the plan for it. The gains are mostly the bot against
an older version of itself, so step 1 measures them again for a console-sized bot.

| Bot rule | Kind | Evidence | Planned for |
|---|---|---|---|
| Carry, wrist shot away from the goalie, shot at an open net | rule + numbers | the base of every version | Bot 1 |
| Breakaway deke (99) | rule + numbers | +1.0 xG a game over 89; no gain in step 1 (its goalie now answers it) | **Bot 2, done** |
| Defence: chase, burst, switching with B, covering the slot | rule + numbers | not measured apart | Bot 1 |
| Bursting for a loose puck (CHASE116) | rule | no gain in step 1 | later |
| Taking its own goalie against a carrier (GK112) | rule + numbers | +2.31 ± 0.41 goals a game, manual goalies on; step 1: 3.0 ± 0.6 | **Bot 1, first** |
| Slapshots by Shot Power, aimed at the far side | rule + numbers | part of lean, not measured apart | Bot 1 |
| One-timer passes: rules (68) | rule + numbers | part of lean, not measured apart | Bot 1 |
| C or CB check by the weights | rule | part of lean, not measured apart | Bot 1 |
| People's one-timer passes (108) | library, small (12 KB) | as strong as 105; more one-timer goals | Bot 3 |
| Following people's goals (105) | library, slow | +0.96 ± 0.17 goals a game over 103; in the ROM +1.58 ± 0.33 on the computer | **Bot 4, done** |
| Tricks against a goalie who stops it (WISE114) | rule | no gain in step 1 | Bot 2: fewer dekes after stops; the rest later |
| EA Special, scripted (version 8's, a new spot) | rule + numbers | half its tries score, at both nets, on any goalie | **Bot 3, done** |
| People's EA Special (110) | library, slow | as strong as 109 | later |

## Open questions

- Manual or automatic goalies: the bot's best single gain needs manual goalies. With automatic ones the game keeps the
  net.
- Whether ROM Bot 1's whole brain fits: the empty frame takes 6 lines of the 22 or so to spare.
- Whether this becomes a build of its own, a NOSE4Web option, or a mod for the disassembly project: the four parts suit
  all three, so it can wait until ROM Bot 1 plays.

**SNES ROM Bot 2 (2026-12-25):** Bot 1 with a new deke (STUDY_NOTES "A deke for the SNES ROM bot"). Builds for playing at home take `--skip` (from power-on to Game Setup); the
release keeps the opening screens and their credits.

**SNES ROM Bot 3 (2026-12-25):** Bot 2 with people's goals followed frame by frame, in the ROM (STUDY_NOTES "People's goals followed in the SNES ROM"): 7.1 goals a game against 4.0 on the computer's
goalie. NOSE4Web wants it as a patch: pieces of under 20,000 bytes that go anywhere, a list of every address to change, no Game Setup line, six SA-1 builds.

**SNES ROM Bot 3.2 (2026-12-26)** mixes its deke with people's goals against a goalie a person has played (STUDY_NOTES "SNES ROM Bot 3.2").

**On hold (2026-12-26):** the plan below rests on a "late goalie" who was not late (STUDY_NOTES "The late goalie, made late"); against one who is, the present deke scores on about 4 free runs in 10. First the chances in play again, with him put right.

**Genesis, steps 1 and 2 done (2026-12-27; STUDY_NOTES "ROM Bot 4 (Genesis)": +1.58 +- 0.33 goals a game on the computer, no more late loops); live on NOSE4Web's site the same day, the release zip made:** people's goals followed, as on the SNES. The trial gains 5.5 +- 1.7 goals per 100 chances on the computer's goalie and loses nothing on a late one (STUDY_NOTES "People's goals followed by the Genesis ROM bot").
1. The rule into the twin (`rom_bot_brain.py`) and the search in 68000 assembly; late loops measured in the ROM first: if too many, the best 42 goals or fewer searched a frame.
2. Whole games against the computer and the late goalie, old and new, the same game numbers.
3. The usual checks, then a build for the user. For NOSE4Web's patch the 36 KB of goals need room of their own, apart from the block (under 8.3 KB now).

**Next for the SNES bot, planned 2026-12-26, not started: a second deke, for a goalie a person plays.** The deke it has scores on the computer's goalie (about 1 in 3) and hardly ever on one who plays (8 of 396). The new one is
used only once a goalie has been seen under a pad (the trial brain's `wise`), so play against the computer's goalie stays as it is.

1. Set-up, no long run: `snes_rom_bot_break.py` gets a late goalie (the bot's goalie play, its moves N frames late; it has only the undelayed one) and shapes with a second cut or a late change of side, as the Genesis's second deke has. The old deke, a plain wrist shot and a pass-less carry in go in as marks to beat.
2. Search, about 40 minutes, six quiet workers: many shapes from the same starts, at 12 frames late (0.2 s real); poor ones dropped after 12 starts, both nets, both sides, left and right shooters.
3. The best few again, about 20 minutes, on starts none was chosen on, at 8, 12 and 18 frames late: one that works at a single delay only is dropped, since people differ.
4. If one clearly beats the old deke there: into the trial brain behind `wise`, then real chances (`snes_attack_ledger.py chances`, about an hour) and whole games against `gk12` (a longer run). Each run approved first.
5. Into the ROM only after that: compiled, twin against ROM, the block's size, then a build for the user to play. The late goalie is a stand-in: a person's games decide.

If no shape beats the old one: on a clean run against a played goalie, look for the one-timer pass or a shot instead (the "fewer dekes" that the last trial did not really test, the choice made before the run starts).

**SNES, done (2026-12-27; STUDY_NOTES "The SNES ROM bot's rushes against people's"): they don't, a shot from 68-75% of entries (people 43%); it loses pucks in its own end, its goalie's passes above all. The goalie's pass played out: a clearer lane (34, not 22) loses over a quarter fewer pucks, goals unchanged; in SNES ROM Bot 3.3 (built and checked 2026-12-27; release zip and NOSE4Web patch ready the same day; the user, playing it that night: soft shots from the side, few one-timers, easy to check; SNES ROM Bot 4, made that night, passes before a check, and the user likes it better: released in 3.3's place; STUDY_NOTES "The user's first games against the SNES ROM bot"). How it was measured: where its rushes break down**, against people's, by the viewer's own events: `snes_rush_study.py run|report` (recorded games of the ROM bot against the computer and against
a bot 0.2 s (real) late; can be stopped and carried on). Choosing among finishes has given little; this is about how many entries never become a shot, and why. People (112 team games): 25 entries per 15 minutes,
43% with a shot, 12 xG per 100 entries.
