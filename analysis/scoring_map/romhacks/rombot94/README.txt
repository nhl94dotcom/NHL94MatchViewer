ROM BOT 4.2 WITH FIXES for NHL '94 (Sega Genesis)
=================================================
by NHL94 Match Viewer: https://github.com/nhl94dotcom/NHL94MatchViewer

A stronger opponent for one-player games, inside the game itself. When you
play alone, the other team is run by the ROM Bot, which plays the way strong
players do, by pressing the second controller's buttons. It has the same
players, ratings and rules as you. It dekes, looks for one-timers, tries
EA Specials, takes slapshots from the slot with its big shooters, and takes
over its own goalie.


NEW IN 4.2
----------
Lessons from angryjay93, a top player who played 13 games against 4.1 and
let us use his moves:
- The bot now takes pass shots now and then, and EA Specials with a defender
  close by too.
- It passes a lot more, above all when a checker is near.
- It goes for cross-crease goals more often.
- Its goalie is harder to beat inside the near post.
And from other games against it:
- Its goalie no longer gets caught on his own net when you carry the puck
  behind it, and comes back round it properly.
- It presses C to get to loose pucks faster.
In our tests it scores about as much as 4.1. It plays with more variety, and
its goalie has fewer holes.


NEW IN 4.1
----------
Checking works as in the original game again. The fix for the weight bug and
C then B is no longer in: light players can flatten heavy ones, C then B
works, and a plain C check succeeds less often than it did in 4. That goes
for you and for the bot. Nothing else changed.


NEW IN 4
--------
The bot follows real goals. The ROM holds 60 goals scored by people in
recorded games, moment by moment. When a chance looks like one of them, the
bot plays that goal out and shoots as the person did. Against the game's own
computer team, in 99 full games, it scored 5.9 goals a game; version 3.3
scored 4.3 in the same matchups. The easier levels follow the goals too.
Nothing else changed.


NEW IN 3.3
----------
On penalty shots and in shootouts the bot always dekes now, with a sharper
cut. When a person plays the goalie it uses two different cuts, so it is
harder to read. Nothing else changed.


NEW IN 3.2
----------
On penalty shots and in shootouts, Hard, Medium and Easy no longer shoot too
late, from beside the net: they score now, less often the easier the level.
The bot also plays penalty shots as it was meant to. Nothing else changed.


NEW IN 3.1
----------
The bot can shoot in shootouts now. In version 3 it took a parked player for
the goalie, shot from far out, and almost never scored. Nothing else changed.


HOW TO MAKE THE GAME
--------------------
This download holds a patch, not the game. You need your own copy of the
original NHL '94 for the Genesis: 1,048,576 bytes, CRC32 9438F5DD.

1. Apply the .bps file to the original ROM with any program that takes BPS
   patches, such as Floating IPS or the Rom Patcher JS web page. If the
   program says the file doesn't match, it isn't the original ROM.
2. Play the new file in your emulator or on a flash cart. (We tested it in
   the Genesis Plus GX core, not on a real Genesis.)

Don't open or edit this ROM in NOSE4Web or NOSE. The game's code has moved,
and saving it there damages it.


HOW TO PLAY
-----------
Set Players to "One - Home" or "One - Visitor" and start. The bot joins by
itself, in playoff games too. With two people playing, or a team together,
it stays out.

The last line in Game Setup is Difficulty:
     Expert    the bot at full strength
     Hard
     Medium
     Easy      a little stronger than the game's own computer team
     Original  no bot: the game's own computer team

The easier levels are the same bot with slower reactions, and it takes its
own goalie less often. Against the game's own computer team the bot won by
about 5 goals a game on Expert, a little over 3 on Hard, about 3 on Medium
and just under 1 on Easy.


WHAT ELSE IS IN IT
------------------
Smoother play: Abdul Ahmad's speed-up. The game drops far fewer frames.

Bug fixes:
- Scoring: missed second assists, assists on one-timers and on pucks won
  back; stick deflections count as shots
- Shooting: one-timers at an open net, the aim at the bottom net
- Passing: the rocket pass
- Checking: repeated checks
- Skating: runaway speed, computer centres' defence, computer forwards'
  awareness
- Goalies: turning, the bottom goalie's stick
- Ratings: hot and cold bonuses, aggression, power play and penalty kill,
  the comeback bonus
- Penalties: penalty shots, short-handed lines, calls during a delayed
  penalty
- Freezes and crashes: line changes, face-offs, Stars of the Game
- Pictures: matchup picture colours, the fade before a face-off

Rules and extras:
- A tied regular-season game goes to overtime, then a shootout
- B-checks work the same with penalties off
- Giveaways, takeaways, blocked shots and posts are counted, and Player
  Stats shows time on ice
- A shot map, an intermission report, and a QR code with the box score,
  all in the game's menus. The code also shows after the game.
- The three stars are picked by a new formula


CREDITS
-------
Built on the NHL '94 disassembly by Abdul Ahmad (abdulahmad):
     https://github.com/abdulahmad/NHL94Genesis
The speed-up and the Game Setup lines it is built on are also his work.

Expert moves by angryjay93, used with permission.

Bug fixes from NOSE4Web (https://github.com/nhl94dotcom/NOSE4Web), based on
NOSE by wboy. They include work by smozoma (Michael Capewell) and McMarkis
(Mhopkinsinc), and fixes found and tested by NHL94 Match Viewer.

Disassembly support: chaos, StaticEck, McMarkis (Mhopkinsinc) and Drezz
Special thanks to smozoma and kingraph
And thank you to the original developers of NHL '94.

This is a free fan project, not connected with Electronic Arts, the NHL or
Sega.
