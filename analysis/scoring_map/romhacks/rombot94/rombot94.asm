;	ROM Bot (NHL94 Match Viewer project): the computer's team played by the bot's own button presses on
;	controller 2. docs/ROM_BOT_PLAN.md. Built over the Genesis disassembly by rom_bot_build.py, which also puts in
;	the hooks (each the size of what it replaces, so nothing in the game moves).
;
;	Hooks:	FigureJoy's end -> RomBotJoin		a one-player game: pad 2 gets the other team
;		periodicevents' PenaltyManager -> RomBotFrame	once a game loop: read, decide, buttons
;		updateplayers' ReadJoy2 -> RomBotJoy2	play reads the bot's buttons; menus still read the pad
;		four tests of cont2team -> rbHuman	line changes, the goalie pull, name entry: the bot's team as
;							the computer's

RB_VERSION	equ	0					;0: the empty frame (skates at the puck)

rb		equ	PALflag+$722				;to PALflag+$80D: clear of the disassembly's mods
rbOn		equ	rb+0					;b the bot has pad 2
rbPad		equ	rb+1					;b its buttons, 1 = held: up down left right B C A Start
rbHuman		equ	rb+2					;w cont2team when a person has pad 2, else 0
rbCount		equ	rb+4					;w decisions made
rbMe		equ	rb+6					;w its skater 0-11, negative = none
rbCarrier	equ	rb+8					;w the puck's carrier, negative = loose
rbHv0		equ	rb+10					;w the beam when the read began
rbHv1		equ	rb+12					;w and when the decision was made
rbTeam		equ	rb+14					;w its team 1 / 2
rbSpare		equ	rb+16					;16 bytes for the brain
rbSk		equ	rb+32					;12 skaters, rkSize bytes each
rkX		equ	0
rkY		equ	2
rkVX		equ	4
rkVY		equ	6
rkAnim		equ	8
rkPos		equ	10					;b 0 G 1 LD 2 RD 3 LW 4 C 5 RW, $FF off
rkFace		equ	11					;b 0-7
rkFlags		equ	12					;b pflags (bit pfgoal: shoots at the top net)
rkHand		equ	13					;b byte $76: bit 0 shoots left
rkShot		equ	14					;b shotspd
rkWeight	equ	15					;b
rkSize		equ	16
rbPuck		equ	rbSk+12*rkSize				;x, y, z, vx, vy, nopuck (words); ends at rb+236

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
	moveq	#3,d1
	sub.w	d0,d1						;the other team
	move.w	d1,(cont2team).w
	st	(rbOn).w
.x	bsr.s	RomBotHuman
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
	bsr.s	RomBotHuman
	tst.b	(rbOn).w
	beq.s	.x
	tst.w	(cont2team).w
	beq.s	.x						;highlights of other games: no pads
	movem.l	d0-d7/a0-a3,-(sp)
	move.w	(HVcount).l,(rbHv0).w
	bsr.s	RomBotRead
	bsr.w	RomBotBrain
	move.b	d0,(rbPad).w
	move.w	(HVcount).l,(rbHv1).w
	addq.w	#1,(rbCount).w
	movem.l	(sp)+,d0-d7/a0-a3
.x	jmp	(PenaltyManager).l

;	---- the reader: every address of the game's is here or above ----

RomBotRead
	lea	(SortCords).w,a0
	lea	(rbSk).w,a1
	moveq	#11,d0
.0	move.w	Xpos(a0),(a1)+
	move.w	Ypos(a0),(a1)+
	move.l	Xvel(a0),(a1)+					;and Yvel
	move.w	SPA(a0),(a1)+
	move.b	position+1(a0),(a1)+
	move.b	facedir+1(a0),(a1)+
	move.b	pflags(a0),(a1)+
	move.b	$76(a0),(a1)+
	move.b	shotspd(a0),(a1)+
	move.b	weight(a0),(a1)+
	lea	SCstruct(a0),a0
	dbf	d0,.0
	lea	(SortCords+(puckscnum*SCstruct)).w,a0
	move.w	Xpos(a0),(a1)+
	move.w	Ypos(a0),(a1)+
	move.w	Zpos(a0),(a1)+
	move.l	Xvel(a0),(a1)+
	move.w	nopuck(a0),(a1)+
	move.w	(puckc).w,(rbCarrier).w
	move.w	(c2playernum).w,(rbMe).w
	move.w	(cont2team).w,(rbTeam).w
	rts

;	---- the brain: the block in, d0 = buttons out ----

RomBotBrain
	moveq	#0,d0
	move.w	(rbMe).w,d1
	bmi.s	.none
	cmp.w	#11,d1
	bhi.s	.none
	move.w	d1,d2
	lsl.w	#4,d2						;times rkSize
	lea	(rbSk).w,a0
	adda.w	d2,a0
	cmp.w	(rbCarrier).w,d1
	beq.s	.net
	move.w	(rbPuck).w,d2
	move.w	(rbPuck+2).w,d3
	bra.s	.go
.net	moveq	#0,d2						;he has it: at the net he shoots at
	move.w	#264,d3
	btst	#pfgoal,rkFlags(a0)
	bne.s	.go
	neg.w	d3
.go	sub.w	rkX(a0),d2
	sub.w	rkY(a0),d3
	bra.s	RomBotSteer
.none	rts

;	d2, d3 = the way to go: d0 = the held direction. A side counts when it is over half the other
RomBotSteer
	moveq	#0,d0
	move.w	d2,d4
	bpl.s	.0
	neg.w	d4
.0	move.w	d3,d5
	bpl.s	.1
	neg.w	d5
.1	cmp.w	#4,d4
	bhi.s	.2
	cmp.w	#4,d5
	bls.s	.x						;there
.2	move.w	d4,d1
	add.w	d1,d1
	cmp.w	d5,d1
	bls.s	.3						;straight up or down
	moveq	#8,d0						;right
	tst.w	d2
	bpl.s	.3
	moveq	#4,d0						;left
.3	add.w	d5,d5
	cmp.w	d4,d5
	bls.s	.x						;straight across
	addq.w	#1,d0						;up
	tst.w	d3
	bpl.s	.x
	addq.w	#1,d0						;down
.x	rts
