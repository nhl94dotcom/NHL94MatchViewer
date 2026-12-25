SNES ROM BOT 3 WITH FIXES for NHL '94 (Super Nintendo)
======================================================
by NHL94 Match Viewer: https://github.com/nhl94dotcom/NHL94MatchViewer

A stronger opponent for one-player games, inside the game itself. When you
play alone, the other team is run by the ROM Bot, which plays by pressing
the second controller's buttons. It has the same players, ratings and rules
as you. It looks for one-timers, shoots when the goalie is out of place,
dekes, copies people's goals, and takes over its own goalie.


HOW TO MAKE THE GAME
--------------------
This download holds a patch, not the game. You need your own copy of the
original NHL '94 for the Super Nintendo: 1,048,576 bytes, no copier header,
CRC32 42212A77.

1. Apply the .bps file to the original ROM with any program that takes BPS
   patches, such as Floating IPS or the Rom Patcher JS web page. If the
   program says the file doesn't match, it isn't the original ROM.
2. Play the new file. It is a 2 MB SA-1 game, which runs at 60 frames a
   second, with the original teams and rosters. (We tested it in the Snes9x
   core, not on a real Super Nintendo.)

Don't open or edit this ROM in NOSE4Web or NOSE. The game's code has moved,
and saving it there damages it.


HOW TO PLAY
-----------
On the Player Select screen, choose your team with one controller only and
start. The bot joins by itself, in playoff games too. With a second person
playing, it stays out.

The last line in Game Setup is Difficulty:
     Expert    the bot at full strength
     Hard
     Medium
     Easy
     Original  no bot: the game's own computer team

The easier levels are the same bot with slower reactions, and it takes its
own goalie less often.


WHAT'S NEW IN BOT 3
-------------------
It attacks the way people do. The ROM holds 88 goals from recorded games,
moment by moment. When a chance looks like one of them, the bot follows that
goal and shoots as the person did. Against the game's own goalie it scored
7.1 goals a game in our tests; Bot 2 scored 4.0.

New in Bot 2: a deke timed for the Super Nintendo's goalie.


WHAT ELSE IS IN IT
------------------
Bug fixes:
- Scoring: missed second assists and assists on pucks won back; stick
  deflections count as shots
- Shooting: one-timers and shots that never fired
- Controls: the B button while checking or bursting, picking a defenceman
  with L and R while busy
- Goalies: the poke check reaches the ice, the extra attacker
- Ratings: power play and penalty kill, the comeback bonus, computer
  forwards' awareness
- Penalties: penalty shots, the return from the penalty box, a freeze
- Stars of the Game with teams of 26

Rules and extras:
- A tied regular-season game goes to overtime, then a shootout
- No icing when the puck crosses within the crease
- B-checks work the same with penalties off
- A timeout rests both teams
- Defence control starts switched on
- Giveaways, takeaways and blocked shots are counted for each player
- A shot map and a QR code with the box score in the game's menus. The code
  also shows after the game.
- The three stars are picked by a new formula
- The game starts at the title screen; the EA Sports screen is skipped


CREDITS
-------
Built on the NHL '94 SNES disassembly by Abdul Ahmad (abdulahmad):
     https://github.com/abdulahmad/NHL94SNES
and on the SA-1 build of the game by McMarkis (Mhopkinsinc), with
permission.

Bug fixes from NOSE4Web (https://github.com/nhl94dotcom/NOSE4Web), based on
NOSE by wboy. They include work by smozoma (Michael Capewell) and McMarkis
(Mhopkinsinc), and fixes found and tested by NHL94 Match Viewer.

Disassembly support: chaos, StaticEck, McMarkis (Mhopkinsinc) and Drezz
Special thanks to smozoma and kingraph
And thank you to the original developers of NHL '94.

This is a free fan project, not connected with Electronic Arts, the NHL or
Nintendo.
