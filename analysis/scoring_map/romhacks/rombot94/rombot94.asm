;	ROM Bot (NHL94 Match Viewer project): the computer's team played by the bot's own button presses on
;	controller 2. docs/ROM_BOT_PLAN.md. Built over the Genesis disassembly by rom_bot_build.py, which also puts in
;	the hooks (each the size of what it replaces, so nothing in the game moves).
;
;	Hooks:	FigureJoy's end -> RomBotJoin		a one-player game: pad 2 gets the other team
;		periodicevents' PenaltyManager -> RomBotFrame	once a game loop: read, decide, buttons
;		updateplayers' ReadJoy2 -> RomBotJoy2	play reads the bot's buttons; menus still read the pad
;		four tests of cont2team -> rbHuman	line changes, the goalie pull, name entry: the bot's team as
;							the computer's

RB_VERSION	equ	4					;ROM Bot 4 (from GENS Bot 114): brain94.asm, goals94.asm

rb		equ	PALflag+$B0E				;$FFEA00 to $FFEAE5: NOSE4Web keeps it clear
rbOn		equ	rb+0					;b the bot has pad 2
rbPad		equ	rb+1					;b its buttons, 1 = held: up down left right B C A Start
rbHuman		equ	rb+2					;w cont2team when a person has pad 2, else 0
rbCount		equ	rb+4					;w decisions made
rbMe		equ	rb+6					;w its skater 0-11, negative = none
rbCarrier	equ	rb+8					;w the puck's carrier, negative = loose
rbHv0		equ	rb+10					;w the beam when the read began
rbHv1		equ	rb+12					;w and when the decision was made
rbTeam		equ	rb+14					;b its team 1 / 2
rbBreak		equ	rb+15					;b a free run: bits 0-1 1 the deke up the left, 2 up the right,
									;3 the usual play; bit 2 a deke's end not known yet; 3-4 dekes stopped
rbSeed		equ	rb+16					;w its dice
rbFrame		equ	rb+18					;w decisions, its clock
rbT		equ	rb+20					;w frames at what the carrier is at
rbMate		equ	rb+22					;w the pass: to whom, by whom (records); a goal followed: the recorded frame's row,
rbPasser	equ	rb+24					;w the next of its presses (bit 15: he shoots right)
rbLastX		equ	rb+26					;w where he was 30 frames before
rbLastY		equ	rb+28					;w
rbHold		equ	rb+30					;w he decides again at this rbT
rbCutF		equ	rb+32					;w rbFrame when: the cross-crease cut began
rbGkOn		equ	rb+34					;w the goalie was his
rbGkTake	equ	rb+36					;w B to take the goalie
rbPokeSeen	equ	rb+38					;w a poke was near
rbPoked		equ	rb+40					;w a poke
rbBackC		equ	rb+42					;w a burst back
rbSwitchB	equ	rb+44					;w B behind the play
rbFaceoff	equ	rb+46					;w the puck was in the referee's hand
rbGkWait	equ	rb+48					;w frames till it tries the goalie again
rbCbAt		equ	rb+50					;w rbFrame for a check's B
rbWaited	equ	rb+52					;w the goalie's wait before a pass
rbPhase		equ	rb+54					;b ph..., what the carrier is at
rbCLeft		equ	rb+55					;b frames of a one-timer's C
rbRelief	equ	rb+56					;b 1 the pass is no one-timer
rbStuck		equ	rb+57					;b
rbDraws		equ	rb+58					;b
rbShootOK	equ	rb+59					;b he may shoot
rbCutSeen	equ	rb+60					;b the cut is drawn, once a visit to the zone
rbCutC		equ	rb+61					;b frames of its C so far
rbCutSide	equ	rb+62					;b the side he came from: 1 right, -1 left, as seen
rbPsSeen	equ	rb+63					;b the pass shot is drawn, once a visit to the zone
rbEax		equ	rb+64					;b 1 the EA Special was begun with defenders about, 2 drawn this carry, but no
rbOpenShot	equ	rb+65					;b
rbSlapAim	equ	rb+66					;b
rbSlap75	equ	rb+67					;b -1 not drawn
rbCycle		equ	rb+68					;b
rbGkN		equ	rb+69					;b
rbGkB		equ	rb+70					;b
rbBDown		equ	rb+71					;b
rbPokePick	equ	rb+72					;b
rbCb		equ	rb+73					;b
rbTurn		equ	rb+75					;b whose ratings are read next
rbState		equ	rbSeed					;cleared when the bot joins
rbStateEnd	equ	rb+74
rbShot1		equ	rb+74					;b bit 0 a penalty shot, bits 1-3 the frames since the last loop (1-7)
rbSk		equ	rb+76					;12 skaters, rkSize bytes each
rkX		equ	0
rkY		equ	2
rkVX		equ	4					;1/256 a frame
rkVY		equ	6
rkPos		equ	8					;b 0 G 1 LD 2 RD 3 LW 4 C 5 RW, $FF off
rkBits		equ	9					;b 0-2 facing, 3 a person's skater
rkShot		equ	10					;b shotspd
rkWeight	equ	11					;b, bit 7: shoots left
rkSize		equ	12
rbPuck		equ	rbSk+12*rkSize				;x, y, z, vx, vy (words)
rbLevel		equ	rb+230					;w Game Setup's Difficulty: 0 Expert, 1 Original (the game's
									;own computer), 2 Easy, 3 Medium, 4 Hard
rbMagic		equ	rb+232					;w RBKEY once rbLevel is set (RAM isn't cleared at power on)
rbLate		equ	rb+234					;8 b its last decisions, by rbFrame: pressed late on easier levels
rbEaF		equ	rb+242					;w rbFrame when an EA Special's first shot left
rbEa		equ	rb+244					;b 1 this free run is an EA Special, 2 its first shot has left
RBKEY		equ	$5242

	even
RomBotName	dc.b	'ROMBOT94'				;the helper finds the bot by this
RomBotVersion	dc.b	RB_VERSION
RomBotSwitch	dc.b	1					;0: never joins, the original game
	even

;	---- the hooks ----

RomBotJoin								;the end of FigureJoy: movem / rts after this
	clr.b	(rbOn).w
	clr.b	(rbPad).w
	move.w	(cont1team).w,d0
	beq.s	.x						;no person: the computer's game or the demo
	tst.w	(cont2team).w
	bne.s	.x						;a second person
	tst.b	(RomBotSwitch).l
	beq.s	.x
	bsr.w	RomBotKey
	cmp.w	#1,(rbLevel).w
	beq.s	.x						;Original
	moveq	#3,d1
	sub.w	d0,d1						;the other team
	move.w	d1,(cont2team).w
	st	(rbOn).w
	lea	(rbState+2).w,a0				;the brain from the start; its dice go on from the last
	moveq	#(rbStateEnd-rbState-2)/2-1,d1			;game's, stirred by the beam
.c	clr.w	(a0)+
	dbf	d1,.c
	move.w	(HVcount).l,d1
	eor.w	d1,(rbSeed).w
	move.w	#1000,(rbFrame).w
	clr.b	(rbBreak).w
	clr.b	(rbEa).w
	clr.w	(rbEaF).w
	clr.l	(rbLate).w
	clr.l	(rbLate+4).w
	move.b	#-1,(rbSlap75).w
.x	bsr.w	RomBotHuman
	movem.l	(sp)+,d0-d3/a0-a1
	rts

RomBotHuman
	move.w	(cont2team).w,(rbHuman).w
	tst.b	(rbOn).w
	beq.s	.x
	clr.w	(rbHuman).w
.x	rts

RomBotJoy2								;as ReadJoy2 and the moveq #2,d4 after it
	tst.b	(rbOn).w
	bne.s	.bot
	jsr	(ReadJoy2).l
	bra.s	.x
.bot	move.b	(rbPad).w,d0
	not.b	d0						;a pad's byte is 0 = held
	jsr	(ReadJoy2+4).l					;past its move.b (PadRaw2).w,d0
.x	moveq	#2,d4
	rts

RomBotFrame								;once a game loop, d7 = its frames
	bsr.w	RomBotHuman
	tst.b	(rbOn).w
	beq.w	.x
	tst.w	(cont2team).w
	beq.w	.x						;highlights of other games: no pads
	movem.l	d0-d7/a0-a6,-(sp)
	clr.w	(rbHv1).w					;0 = a decision under way, for the checks
	move.w	(HVcount).l,(rbHv0).w
	bsr.w	RomBotRead
	bsr.w	RomBotBrain
	lea	(rbLate).w,a0
	move.w	(rbLevel).w,d3
	moveq	#0,d2
	move.b	RomBotLags(pc,d3.w),d2
	moveq	#7,d3
	move.w	(rbFrame).w,d1
	move.w	d1,d4
	sub.w	d2,d4
	and.w	d3,d1
	and.w	d3,d4
	move.b	0(a0,d4.w),d5					;what it decided d2 decisions ago
	move.b	d0,0(a0,d1.w)
	tst.w	d2
	bne.s	.late
	move.b	d0,d5
.late	move.b	d5,(rbPad).w
	addq.w	#1,(rbCount).w
	move.w	(HVcount).l,(rbHv1).w
	movem.l	(sp)+,d0-d7/a0-a6
.x	jmp	(PenaltyManager).l

RomBotLags	dc.b	0,0,8,4,2,0				;by rbLevel

RomBotKey								;rbLevel the first time: Expert
	cmp.w	#RBKEY,(rbMagic).w
	beq.s	.x
	clr.w	(rbLevel).w
	move.w	#RBKEY,(rbMagic).w
.x	rts

RomBotChange							;the setup menu's line (setuplines): d2 = the step, 0 none
	move.w	d0,-(sp)
	bsr.s	RomBotKey
	move.w	(rbLevel).w,d0
	add.w	d2,d0
	bpl.s	.1
	moveq	#4,d0
.1	cmp.w	#4,d0
	bls.s	.2
	moveq	#0,d0
.2	move.w	d0,(rbLevel).w
	move.w	(sp)+,d0
	rts

RomBotLevels							;its values, 20 letters as the menu's own
	String	'Expert              '
	String	'Original            '
	String	'Easy                '
	String	'Medium              '
	String	'Hard                '
	even

;	---- the reader: every address of the game's is here or above ----

RomBotRead
	lea	(SortCords).w,a0
	lea	(rbSk).w,a1
	moveq	#11,d0
	moveq	#7,d2
	moveq	#8,d3						;pfjoycon's bit
.0	move.w	Xpos(a0),(a1)+
	move.w	Ypos(a0),(a1)+
	move.w	Xvel(a0),d1
	asr.w	#4,d1
	move.w	d1,(a1)+
	move.w	Yvel(a0),d1
	asr.w	#4,d1
	move.w	d1,(a1)+
	move.b	position+1(a0),(a1)+
	move.b	pflags(a0),d1
	and.b	d3,d1
	move.b	facedir+1(a0),d4
	and.b	d2,d4
	or.b	d4,d1
	move.b	d1,(a1)+
	addq.l	#2,a1						;shot power, weight, hand: below
	lea	SCstruct(a0),a0
	dbf	d0,.0
	moveq	#0,d1						;those of one skater a loop: they change with the lines only
	move.b	(rbTurn).w,d1
	subq.b	#1,(rbTurn).w
	bpl.s	.1
	move.b	#11,(rbTurn).w
.1	move.w	d1,d0
	lsl.w	#7,d0						;times SCstruct
	lea	(SortCords).w,a0
	adda.w	d0,a0
	mulu	#rkSize,d1
	lea	(rbSk).w,a1
	adda.w	d1,a1
	move.b	shotspd(a0),rkShot(a1)
	move.b	weight(a0),d1
	btst	#0,$76(a0)
	beq.s	.2
	or.b	#$80,d1
.2	move.b	d1,rkWeight(a1)
	lea	(rbPuck).w,a1
	lea	(SortCords+(puckscnum*SCstruct)).w,a0
	move.w	Xpos(a0),(a1)+
	move.w	Ypos(a0),(a1)+
	move.w	Zpos(a0),(a1)+
	move.w	Xvel(a0),d1
	asr.w	#4,d1
	move.w	d1,(a1)+
	move.w	Yvel(a0),d1
	asr.w	#4,d1
	move.w	d1,(a1)+
	move.w	(puckc).w,(rbCarrier).w
	move.w	(c2playernum).w,(rbMe).w
	move.b	(cont2team+1).w,(rbTeam).w
	moveq	#0,d1
	move.w	(BA_PS_flags).w,d0
	btst	#10,d0
	beq.s	.3
	bsr.s	RomBotLead
	moveq	#1,d1
.3	moveq	#7,d0
	cmp.w	d0,d7
	bcc.s	.4
	move.w	d7,d0
	bne.s	.4
	moveq	#1,d0
.4	add.w	d0,d0
	or.b	d0,d1
	move.b	d1,(rbShot1).w
	rts

RomBotLead							;a penalty shot on an easier level: its shooter as he will be when the buttons land
	lea	RomBotLags(pc),a0
	move.w	(rbLevel).w,d1
	moveq	#0,d2
	move.b	0(a0,d1.w),d2
	beq.s	.x
	move.w	(puckc).w,d0
	cmp.w	#12,d0
	bcc.s	.x
	cmp.w	(c2playernum).w,d0
	bne.s	.x
	move.w	d2,d1						;his decisions come every frame or two
	lsr.w	#2,d1
	add.w	d1,d2
	mulu	#rkSize,d0
	lea	(rbSk).w,a0
	adda.w	d0,a0
	move.w	4(a0),d0
	muls	d2,d0
	asr.l	#8,d0						;the speeds are 256ths a frame
	add.w	d0,(a0)
	move.w	6(a0),d0
	muls	d2,d0
	asr.l	#8,d0
	add.w	d0,2(a0)
.x	rts
