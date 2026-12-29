;	ROM Bot 4's brain: rom_bot_brain.py in assembly, routine for routine, every decision checked against it
;	(rom_bot_check.py play). It sees the reader's block and its own state, nothing of the game's.
;	Speeds in 1/256 of a rink unit a frame, chances in 1/256, "seen" = as if attacking up the screen.
;	Everywhere: a4 = the bot's skater, a5 = their goalie, a6 = the decision's frame. d0-d3 / a0-a3 are anyone's.

phFree		equ	0					;what the carrier is at
phCarry		equ	1
phPass		equ	2
phShot		equ	3
phWrist		equ	4
phSlap		equ	5
phDrive		equ	6
phSwing		equ	7
phDump		equ	8
phGoalie	equ	9
phEa		equ	10					;an EA Special's first shot, its follow-up
phEa2		equ	11
phFollow	equ	12					;a person's goal followed, its presses from the shot on
phPress		equ	13
phCut		equ	14					;the cross-crease cut
phPshot		equ	15					;the pass shot
btB		equ	16
btC		equ	32

rfMine		equ	-4					;l the bot's six records
rfTheirs	equ	-8					;l
rfOwn		equ	-12					;l the carrier's record, 0 = loose
rfSide		equ	-14					;w 1 the bot's team has the puck, -1 theirs, 0 loose
rfS		equ	-16					;w 1 attacks up, -1 down
rfAX		equ	-18					;w the bot's skater, seen
rfAY		equ	-20
rfOut		equ	-22					;w from the goal line
rfVXA		equ	-24
rfVYA		equ	-26
rfNear		equ	-28					;w the nearest opponent's distance
rfAhead		equ	-30					;w is he ahead?
rfA		equ	-32					;w a routine's own
rfB		equ	-34
rfC		equ	-36
rfD		equ	-38
rfE		equ	-40
rfN		equ	-42					;w a loop's count
rfP		equ	-46					;l
rfQ		equ	-50					;l
rfSize		equ	50

BroffW	macro							;to \2 when record \1 is a goalie or off the ice
	move.b	rkPos(\1),d0
	addq.b	#1,d0
	cmp.b	#1,d0
	bls.w	\2
	endm

BrHolds	dc.b	0,1,2,3,3,4,5,6,7,8,9,10,11,13,14,15
	dc.b	17,18,20,22,24,26,28,31,33,37,41,45,51,59,71,96	;a hold's length by chance, 1/16 of its half-life
	even

;	---- small things ----

BrHyp								;d0, d1 = a way: d0 = its length, roughly
	tst.w	d0
	bpl.s	.0
	neg.w	d0
.0	tst.w	d1
	bpl.s	.1
	neg.w	d1
.1	cmp.w	d1,d0
	bhi.s	.2
	exg	d0,d1
.2	move.w	d1,-(sp)
	add.w	d1,d1
	add.w	(sp)+,d1
	asr.w	#3,d1
	add.w	d1,d0
	rts

BrTo								;d0 = the length from a1 to a2
	move.w	rkX(a1),d0
	sub.w	rkX(a2),d0
	move.w	rkY(a1),d1
	sub.w	rkY(a2),d1
	bra.w	BrHyp

BrToMe								;d0 = the length from a1 to the bot's skater
	move.w	rkX(a1),d0
	sub.w	rkX(a4),d0
	move.w	rkY(a1),d1
	sub.w	rkY(a4),d1
	bra.w	BrHyp

BrDir								;d0, d1 = a way: d0 = the nearest direction 0-7
	move.w	d0,d2
	bpl.s	.0
	neg.w	d2
.0	move.w	d1,d3
	bpl.s	.1
	neg.w	d3
.1	cmp.w	d3,d2
	bhi.s	.across
	mulu	#53,d3						;up or down is the longer
	ext.l	d2
	lsl.l	#7,d2
	cmp.l	d3,d2
	bhi.s	.diag
	tst.w	d1
	bmi.s	.down
	moveq	#0,d0
	rts
.down	moveq	#4,d0
	rts
.across	mulu	#53,d2
	ext.l	d3
	lsl.l	#7,d3
	cmp.l	d2,d3
	bhi.s	.diag
	tst.w	d0
	bmi.s	.left
	moveq	#2,d0
	rts
.left	moveq	#6,d0
	rts
.diag	tst.w	d0
	bmi.s	.dl
	moveq	#1,d0
	tst.w	d1
	bpl.s	.x
	moveq	#3,d0
	rts
.dl	moveq	#7,d0
	tst.w	d1
	bpl.s	.x
	moveq	#5,d0
.x	rts

BrGo								;d0, d1 = a way: d0 = the held direction
	bsr.w	BrDir
BrPad	move.b	BrPads(pc,d0.w),d0				;d0 = a direction, on the screen
	rts

BrPads	dc.b	1,9,8,10,2,6,4,5				;directions 0-7: 0 up, clockwise

BrGoSeen							;the same for a way as seen
	bsr.w	BrDir
BrView	tst.w	rfS(a6)						;d0 = a direction as seen
	bpl.w	BrPad
	eor.w	#4,d0
	bra.w	BrPad

BrRnd								;d0 = 0-255
	move.w	(rbSeed).w,d0
	mulu	#25173,d0
	add.w	#13849,d0
	move.w	d0,(rbSeed).w
	lsr.w	#8,d0
	ext.l	d0
	rts

BrSet								;d0 = what he is at now
	move.b	d0,(rbPhase).w
	clr.w	(rbT).w
	rts

BrOffLine							;a5 off the line from him to the net: d0.l the cross
	move.w	#264,d2						;product, d1 the line's length, d2 its way up
	tst.w	rfS(a6)
	bpl.s	.0
	neg.w	d2
.0	sub.w	rkY(a4),d2
	move.w	rkX(a4),d0
	move.w	d2,d1
	bsr.w	BrHyp
	move.w	d0,d3
	move.w	rkX(a5),d0
	sub.w	rkX(a4),d0
	muls	d2,d0
	move.w	rkY(a5),d1
	sub.w	rkY(a4),d1
	muls	rkX(a4),d1
	add.l	d1,d0
	move.w	d3,d1
	rts

BrOpen								;d0 = by how much: ne when their goalie is that far off
	move.w	d0,-(sp)
	bsr.w	BrOffLine
	tst.l	d0
	bpl.s	.0
	neg.l	d0
.0	mulu	(sp)+,d1
	cmp.l	d1,d0
	bcs.s	.no
	moveq	#1,d0
	rts
.no	moveq	#0,d0
	rts

BrPath								;a1 within d7 of his line along d4, d5 (length d6)? ne = yes
	move.w	rkX(a1),d0
	sub.w	rkX(a4),d0
	move.w	rkY(a1),d1
	sub.w	rkY(a4),d1
	move.w	d0,d2
	muls	d4,d2
	move.w	d1,d3
	muls	d5,d3
	add.l	d3,d2
	ble.s	.no
	move.w	d6,d3
	mulu	d3,d3
	cmp.l	d3,d2
	bge.s	.no
	muls	d5,d0
	muls	d4,d1
	sub.l	d1,d0
	bpl.s	.0
	neg.l	d0
.0	move.w	d6,d3
	mulu	d7,d3
	cmp.l	d3,d0
	bge.s	.no
	moveq	#1,d0
	rts
.no	moveq	#0,d0
	rts

BrAnyPath							;the same for any of them, the goalie too; a1, a3 used
	movea.l	rfTheirs(a6),a1
	lea	6*rkSize(a1),a3
.0	cmp.b	#$FF,rkPos(a1)
	beq.s	.1
	bsr.w	BrPath
	bne.s	.x
.1	lea	rkSize(a1),a1
	cmpa.l	a3,a1
	bcs.s	.0
	moveq	#0,d0
.x	rts

BrCrowded							;one of theirs, not the goalie, within d3 of a2? ne = yes
	movea.l	rfTheirs(a6),a1
	lea	6*rkSize(a1),a3
.0	cmpa.l	a5,a1
	beq.s	.1
	cmp.b	#$FF,rkPos(a1)
	beq.s	.1
	bsr.w	BrTo
	cmp.w	d3,d0
	bcs.s	.yes
.1	lea	rkSize(a1),a1
	cmpa.l	a3,a1
	bcs.s	.0
	moveq	#0,d0
	rts
.yes	moveq	#1,d0
	rts

;	---- the decision: the block in, d0 = buttons out ----

RomBotBrain
	link	a6,#-rfSize
	bsr.w	BrStep
	unlk	a6
	rts

BrStep
	move.b	(rbPhase).w,d0					;shots by frames, not decisions
	cmp.b	#phSwing,d0
	beq.s	.ticks
	cmp.b	#phWrist,d0
	beq.s	.ticks
	cmp.b	#phSlap,d0
	bne.s	.frame
.ticks
	moveq	#0,d0
	move.b	(rbShot1).w,d0
	lsr.w	#1,d0
	subq.w	#1,d0
	add.w	d0,(rbT).w
.frame	addq.w	#1,(rbFrame).w
	lea	(rbSk).w,a0
	lea	(rbSk+6*rkSize).w,a1
	cmp.b	#1,(rbTeam).w
	beq.s	.0
	exg	a0,a1
.0	move.l	a0,rfMine(a6)
	move.l	a1,rfTheirs(a6)
	clr.l	rfOwn(a6)
	clr.w	rfSide(a6)
	move.w	(rbCarrier).w,d0
	cmp.w	#12,d0
	bcc.s	.2
	mulu	#rkSize,d0
	lea	(rbSk).w,a2
	adda.w	d0,a2
	move.l	a2,rfOwn(a6)
	move.w	#-1,rfSide(a6)
	cmpa.l	a0,a2
	bcs.s	.2
	lea	6*rkSize(a0),a1
	cmpa.l	a1,a2
	bcc.s	.2
	move.w	#1,rfSide(a6)
.2	movea.l	a0,a4						;his skater: the one a person controls
	moveq	#5,d1
.3	btst	#3,rkBits(a4)
	beq.s	.4
	btst	#0,(rbShot1).w
	beq.s	.5
	cmp.b	#$FF,rkPos(a4)
	bne.s	.5
.4	lea	rkSize(a4),a4
	dbf	d1,.3
	moveq	#0,d0						;none
	rts
.5	btst	#0,(rbShot1).w
	beq.s	.6
	tst.b	rkPos(a4)					;in goal at a penalty shot
	bne.s	.7
	cmpa.l	rfOwn(a6),a4
	beq.s	.7
	moveq	#0,d7
	move.w	#264,d6
	tst.w	rkY(a4)
	bgt.w	BrNetFront
	neg.w	d6
	bra.w	BrNetFront
.6	bsr.w	BrGoalie
	tst.w	d0
	bpl.w	.x
.7	movea.l	rfTheirs(a6),a5					;their goalie, or the last of them
	moveq	#4,d1
.8	tst.b	rkPos(a5)
	bne.s	.8n
	cmp.w	#-200,rkX(a5)				;a shootout's parked records are goalies too, at x -240
	bgt.s	.9
.8n	lea	rkSize(a5),a5
	dbf	d1,.8
.9	moveq	#1,d0
	tst.w	rkY(a5)
	bgt.s	.10
	moveq	#-1,d0
.10	move.w	d0,rfS(a6)
	cmpa.l	rfOwn(a6),a4
	bne.s	.12
	tst.b	rkPos(a4)
	bne.s	.12
	addq.w	#1,(rbT).w					;his goalie has the puck
	cmp.b	#phGoalie,(rbPhase).w
	beq.w	BrGoaliePass
	moveq	#phGoalie,d0
	bsr.w	BrSet
	bra.w	BrGoaliePass
.12	cmp.b	#phGoalie,(rbPhase).w
	bne.s	.13
	moveq	#phFree,d0
	bsr.w	BrSet
.13	cmp.b	#phShot,(rbPhase).w
	bne.s	.14
	tst.b	(rbCLeft).w
	beq.s	.14
	subq.b	#1,(rbCLeft).w					;the one-timer's C
	addq.w	#1,(rbT).w
	moveq	#0,d0
	bsr.w	BrView
	or.b	#btC,d0
	rts
.14	cmpa.l	rfOwn(a6),a4
	bne.s	.16
	cmp.b	#phShot,(rbPhase).w
	bne.w	BrOffence
	cmp.w	#15,(rbT).w
	bge.w	BrOffence
	addq.w	#1,(rbT).w
	moveq	#0,d0
	rts
.16	move.b	(rbPhase).w,d0
	cmp.b	#phPass,d0
	bne.s	.17
	cmp.w	#70,(rbT).w
	bge.s	.17
	tst.w	rfSide(a6)
	beq.w	BrPassFlies
.17	tst.b	d0
	beq.s	.19
	cmp.b	#phShot,d0
	beq.s	.18
	moveq	#phFree,d0
	bsr.w	BrSet
	bra.s	.19
.18	cmp.w	#90,(rbT).w
	ble.s	.19
	clr.b	(rbPhase).w
.19	addq.w	#1,(rbT).w
	bra.w	BrDefence
.x	rts

BrPassFlies
	addq.w	#1,(rbT).w
	movea.l	a4,a2						;who is to get it
	move.w	a4,d0
	cmp.w	(rbPasser).w,d0
	bne.s	.0
	movea.w	(rbMate).w,a2
.0	move.w	(rbPuck+6).w,d4					;the puck's speed
	move.w	(rbPuck+8).w,d5
	tst.b	(rbRelief).w
	beq.s	.1
	asr.w	#6,d4						;no one-timer: at the puck
	asr.w	#6,d5
	add.w	(rbPuck).w,d4
	add.w	(rbPuck+2).w,d5
	sub.w	rkX(a2),d4
	sub.w	rkY(a2),d5
	move.w	d4,d0
	move.w	d5,d1
	bra.w	BrGo
.1	move.w	rkX(a2),d6
	sub.w	(rbPuck).w,d6
	move.w	rkY(a2),d7
	sub.w	(rbPuck+2).w,d7
	move.w	d6,d0
	move.w	d7,d1
	bsr.w	BrHyp
	cmp.w	#24,d0
	blt.s	.there
	sub.w	rkVX(a2),d4
	sub.w	rkVY(a2),d5
	muls	d6,d4
	muls	d7,d5
	add.l	d5,d4
	divs	d0,d4						;closing
	cmp.w	#77,d4
	ble.s	.2
	ext.l	d0
	lsl.l	#8,d0
	muls	#23,d4
	cmp.l	d4,d0
	bge.s	.2						;more than 23 frames away
.there	moveq	#phShot,d0
	bsr.w	BrSet
	move.b	#3,(rbCLeft).w
.2	moveq	#0,d0
	bra.w	BrView

;	---- the goalie taken against a carrier coming in; -1 = nothing of his to do ----

BrGoalie
	movea.l	rfMine(a6),a2
	moveq	#5,d1
.0	tst.b	rkPos(a2)
	beq.s	.1
	lea	rkSize(a2),a2
	dbf	d1,.0
	moveq	#-1,d0
	rts
.1	move.w	#264,d6						;his net
	tst.w	rkY(a2)
	bgt.s	.2
	neg.w	d6
.2	moveq	#0,d7						;a threat?
	tst.w	rfSide(a6)
	bgt.s	.n
	beq.s	.loose
	movea.l	rfOwn(a6),a0
	move.w	d6,d2						;the carrier out from the net, off the middle, coming
	sub.w	rkY(a0),d2
	bpl.s	.3
	neg.w	d2
.3	move.w	rkX(a0),d3
	bpl.s	.4
	neg.w	d3
.4	move.w	rkVY(a0),d4
	tst.w	d6
	bpl.s	.5
	neg.w	d4
.5	cmp.w	#150,d2						;(it takes 17 frames of B)
	bgt.s	.6
	cmp.w	#70,d3
	bgt.s	.6
	cmp.w	#51,d4
	bgt.s	.yes
.6	cmp.w	#80,d2
	bgt.s	.7
	cmp.w	#100,d3
	ble.s	.yes
.7	cmpa.l	a2,a4						;held a little longer once he has him
	bne.s	.n
	cmp.w	#170,d2
	bgt.s	.n
	move.w	(rbFrame).w,d0
	sub.w	(rbGkOn).w,d0
	cmp.w	#1,d0
	beq.s	.yes
	bra.s	.n
.loose	cmpa.l	a2,a4
	bne.s	.n
	move.w	(rbPuck).w,d0
	move.w	(rbPuck+2).w,d1
	sub.w	d6,d1
	bsr.w	BrHyp
	cmp.w	#160,d0
	bge.s	.n
.yes	moveq	#1,d7
.n	cmpa.l	a2,a4
	bne.s	.other
	cmpa.l	rfOwn(a6),a4
	beq.w	.none
	tst.w	d7
	beq.s	.let
	move.w	(rbFrame).w,(rbGkOn).w
	bra.w	BrNetFront
.let	moveq	#0,d0						;let go of him: B until another skater is his
	eor.b	#1,(rbGkB).w
	beq.s	.x
	moveq	#btB,d0
.x	rts
.other	tst.w	d7
	beq.w	.w
	tst.w	(rbGkWait).w
	bne.w	.w
	move.w	(rbFrame).w,d0
	move.w	d0,d1
	sub.w	(rbGkTake).w,d0
	move.w	d1,(rbGkTake).w
	cmp.w	#1,d0
	beq.s	.8
	clr.b	(rbGkN).w
.8	addq.b	#1,(rbGkN).w
	cmp.b	#1,(rbGkN).w
	bne.s	.9
	move.w	(rbLevel).w,d1					;an easier level: not against every rush
	beq.s	.9
	bsr.w	BrRnd
	moveq	#0,d2
	move.b	BrGkTry(pc,d1.w),d2
	cmp.w	d2,d0
	bcs.s	.9
	move.w	#120,(rbGkWait).w
	bra.s	.none
.9	cmp.b	#40,(rbGkN).w
	bhi.s	.auto
	moveq	#btB,d0
	rts
.auto	move.w	#3600,(rbGkWait).w				;B doesn't bring him: automatic goalies
	bra.s	.none
.w	tst.w	(rbGkWait).w
	beq.w	.none
	subq.w	#1,(rbGkWait).w
.none	moveq	#-1,d0
	rts
BrGkTry	dc.b	255,255,64,128,192,0				;by rbLevel, of 256

BrNetFront							;between the puck and the net's middle, 14 out
	move.w	(rbPuck).w,d4					;d6 = the net, d7: the post too
	move.w	(rbPuck+2).w,d5
	sub.w	d6,d5
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrHyp
	tst.w	d0
	bne.s	.0
	moveq	#1,d0
.0	move.w	d0,d2
	lsr.w	#1,d2
	cmp.w	#14,d2
	bls.s	.1
	moveq	#14,d2
.1	muls	d2,d4
	divs	d0,d4
	muls	d2,d5
	divs	d0,d5
	add.w	d6,d5
	tst.w	d7
	beq.w	.4
	tst.w	rfSide(a6)					;a loose puck coming in: to where it will pass him
	bne.s	.12
	move.w	(rbPuck+8).w,d0				;its speed in
	move.w	rkY(a4),d1						;how far to his depth
	sub.w	(rbPuck+2).w,d1
	tst.w	d6
	bpl.s	.9
	neg.w	d0
	neg.w	d1
.9	cmp.w	#512,d0
	ble.s	.12
	tst.w	d1
	ble.s	.12
	muls	(rbPuck+6).w,d1
	divs	d0,d1
	add.w	(rbPuck).w,d1
	cmp.w	#34,d1							;at the net or just wide of it
	bge.s	.12
	cmp.w	#-34,d1
	ble.s	.12
	sub.w	rkX(a4),d1
	moveq	#2,d0
	cmp.w	#2,d1
	bgt.w	BrPad
	moveq	#6,d0
	cmp.w	#-2,d1
	blt.w	BrPad
	moveq	#0,d0
	rts
.12	move.w	d6,d0
	sub.w	(rbPuck+2).w,d0
	move.w	d6,d1							;10 out: nearer the net he rubs on it going across
	sub.w	#10,d1
	tst.w	d6
	bpl.s	.2
	neg.w	d0
	add.w	#20,d1
.2	cmp.w	#8,d0
	bge.s	.4
	move.w	d1,d5						;at or behind the goal line: the post
	move.w	(rbPuck).w,d4
	cmp.w	#11,d4
	ble.s	.3
	moveq	#11,d4
.3	cmp.w	#-11,d4
	bge.s	.5
	moveq	#-11,d4
.5	move.w	rkVX(a4),d0						;by where he will be 8 frames on, or he slides past it
	asr.w	#5,d0
	sub.w	d0,d4
	move.w	rkVY(a4),d0
	asr.w	#5,d0
	sub.w	d0,d5
.4	move.w	rkX(a4),d0						;beside the net: out round the post, not into its side
	bpl.s	.6
	neg.w	d0
.6	cmp.w	#18,d0
	ble.s	.8
	move.w	d6,d0
	sub.w	rkY(a4),d0
	moveq	#-1,d1
	tst.w	d6
	bpl.s	.7
	neg.w	d0
	moveq	#1,d1
.7	cmp.w	#6,d0
	bge.s	.8
	moveq	#0,d0
	bra.w	BrGo
.8	sub.w	rkX(a4),d4
	sub.w	rkY(a4),d5
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrHyp
	cmp.w	#2,d0
	bls.s	.stay
	move.w	d4,d0
	move.w	d5,d1
	bra.w	BrGo
.stay	moveq	#0,d0
	rts

BrGoaliePass
	tst.w	(rbT).w
	bne.s	.0
	clr.w	(rbWaited).w
.0	move.w	#999,d4						;the nearest of theirs
	movea.l	rfTheirs(a6),a1
	moveq	#5,d5
.1	BroffW	a1,.2
	bsr.w	BrToMe
	cmp.w	d4,d0
	bge.s	.2
	move.w	d0,d4
.2	lea	rkSize(a1),a1
	dbf	d5,.1
	move.w	(rbT).w,d0
	cmp.w	#45,d0
	bge.s	.3
	cmp.w	#35,d4
	blt.s	.3
	addq.w	#1,d0
	move.w	d0,(rbWaited).w
.no	moveq	#0,d0
	rts
.3	sub.w	(rbWaited).w,d0
	bmi.s	.no
	and.w	#15,d0
	cmp.w	#3,d0
	bcc.s	.no
	clr.l	rfP(a6)						;the mate farthest up with a clear lane
	move.w	#-999,rfA(a6)
	clr.l	rfQ(a6)						;or the one with the most room
	move.w	#-1,rfB(a6)
	movea.l	rfMine(a6),a2
	move.w	#5,rfN(a6)
	moveq	#22,d7
.4	cmpa.l	a4,a2
	beq.w	.9
	BroffW	a2,.9
	move.w	rkX(a2),d4
	sub.w	rkX(a4),d4
	move.w	rkY(a2),d5
	sub.w	rkY(a4),d5
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrHyp
	move.w	d0,d6
	move.w	#1,rfC(a6)					;clear
	move.w	#999,rfD(a6)					;room
	movea.l	rfTheirs(a6),a1
	lea	6*rkSize(a1),a3
.5	BroffW	a1,.7
	bsr.w	BrTo
	cmp.w	rfD(a6),d0
	bge.s	.6
	move.w	d0,rfD(a6)
.6	cmp.w	d7,d0
	blt.s	.shut
	bsr.w	BrToMe
	cmp.w	d7,d0
	blt.s	.shut
	bsr.w	BrPath
	beq.s	.7
.shut	clr.w	rfC(a6)
.7	lea	rkSize(a1),a1
	cmpa.l	a3,a1
	bcs.s	.5
	tst.w	rfC(a6)
	beq.s	.8
	move.w	rkY(a2),d0
	tst.w	rkY(a4)
	bmi.s	.up
	neg.w	d0
.up	cmp.w	rfA(a6),d0
	ble.s	.8
	move.w	d0,rfA(a6)
	move.l	a2,rfP(a6)
.8	move.w	rfD(a6),d0
	cmp.w	rfB(a6),d0
	ble.s	.9
	move.w	d0,rfB(a6)
	move.l	a2,rfQ(a6)
.9	lea	rkSize(a2),a2
	subq.w	#1,rfN(a6)
	bpl.w	.4
	move.l	rfP(a6),d0
	bne.s	.10
	move.l	rfQ(a6),d0
	beq.w	.no
.10	movea.l	d0,a2
BrThrow								;B toward a2
	move.w	rkX(a2),d0
	sub.w	rkX(a4),d0
	move.w	rkY(a2),d1
	sub.w	rkY(a4),d1
	bsr.w	BrGo
	or.b	#btB,d0
	rts

;	---- with the puck ----

BrPassTo							;a2 = to whom, d0 = 1: without a one-timer
	move.b	d0,(rbRelief).w
	move.w	a2,(rbMate).w
	move.w	a4,(rbPasser).w
	moveq	#phPass,d0
	bsr.w	BrSet
	bra.w	BrThrow

BrOffence
	move.w	rkX(a4),d0
	move.w	rkY(a4),d1
	move.w	rkVX(a4),d2
	move.w	rkVY(a4),d3
	tst.w	rfS(a6)
	bpl.s	.0
	neg.w	d0
	neg.w	d1
	neg.w	d2
	neg.w	d3
.0	move.w	d0,rfAX(a6)
	move.w	d1,rfAY(a6)
	move.w	d2,rfVXA(a6)
	move.w	d3,rfVYA(a6)
	move.w	#264,d4
	sub.w	d1,d4
	move.w	d4,rfOut(a6)
	btst	#0,(rbShot1).w					;an open net?
	bne.s	.no
	move.b	(rbPhase).w,d1
	beq.s	.1
	cmp.b	#phCarry,d1
	beq.s	.1
	cmp.b	#phDrive,d1
	bne.s	.no
.1	cmp.w	#4,d4
	ble.s	.no
	cmp.w	#150,d4
	bgt.s	.no
	mulu	#230,d4
	lsr.l	#8,d4
	add.w	#15,d4
	tst.w	d0
	bpl.s	.2
	neg.w	d0
.2	cmp.w	d4,d0
	bgt.s	.no
	move.w	rkX(a5),d0
	move.w	#264,d1
	tst.w	rfS(a6)
	bmi.s	.3
	neg.w	d1
.3	add.w	rkY(a5),d1
	bsr.w	BrHyp
	cmp.w	#35,d0
	blt.s	.no
	moveq	#25,d0
	bsr.w	BrOpen
	beq.s	.no
	moveq	#phWrist,d0
	bsr.w	BrSet
	move.b	#1,(rbOpenShot).w
.no	cmp.b	#phWrist,(rbPhase).w
	beq.s	.4
	clr.b	(rbOpenShot).w
.4	cmp.w	#89,rfAY(a6)
	bge.s	.5
	move.b	#-1,(rbSlap75).w
.5	move.b	(rbPhase).w,d0
	beq.s	.6
	cmp.b	#phShot,d0
	bne.s	.7
.6	moveq	#phCarry,d0
	bsr.w	BrSet
	and.b	#$FC,(rbBreak).w
	move.w	rkX(a4),(rbLastX).w
	move.w	rkY(a4),(rbLastY).w
	clr.b	(rbStuck).w
	cmp.b	#2,(rbEa).w					;an EA Special's rebound?
	bne.s	.65
	move.w	(rbFrame).w,d0
	sub.w	(rbEaF).w,d0
	cmp.w	#75,d0
	bcc.s	.65
	cmp.w	#90,rfOut(a6)
	bge.s	.65
	cmp.w	#264,rfAY(a6)
	bge.s	.65
	moveq	#phEa2,d0
	bsr.w	BrSet
.65	clr.b	(rbEa).w
	clr.b	(rbEax).w
.7	addq.w	#1,(rbT).w
	move.w	#9999,d4					;the nearest of theirs
	movea.l	a5,a2
	movea.l	rfTheirs(a6),a1
	moveq	#5,d5
.8	cmpa.l	a5,a1
	beq.s	.9
	cmp.b	#$FF,rkPos(a1)
	beq.s	.9
	bsr.w	BrToMe
	cmp.w	d4,d0
	bge.s	.9
	move.w	d0,d4
	movea.l	a1,a2
.9	lea	rkSize(a1),a1
	dbf	d5,.8
	move.w	d4,rfNear(a6)
	move.w	rkY(a2),d0
	sub.w	rkY(a4),d0
	tst.w	rfS(a6)
	bpl.s	.10
	neg.w	d0
.10	moveq	#0,d1
	cmp.w	#-5,d0
	ble.s	.11
	moveq	#1,d1
.11	move.w	d1,rfAhead(a6)

	cmp.b	#phCarry,(rbPhase).w
	bne.s	.115
	bsr.w	BrEaWing
	bsr.w	BrFree
.115	btst	#0,(rbShot1).w
	bne.s	.116
	bsr.w	BrPassShot
	tst.w	d0
	bpl.w	.x
	bsr.w	BrCut
	tst.w	d0
	bpl.w	.x
	bsr.w	BrFollow
	tst.w	d0
	bpl.w	.x
.116	cmp.b	#phCarry,(rbPhase).w
	bne.s	.12
	bsr.w	BrCarry
	tst.w	d0
	bpl.w	.x
.12	move.b	(rbPhase).w,d0
	cmp.b	#phDrive,d0
	bne.s	.14
	movea.l	a5,a1						;the deke: at him
	bsr.w	BrToMe
	bsr.w	BrDeke
	move.b	(a1),d1
	cmp.w	d1,d0
	ble.s	.13
	bsr.w	BrAcross
	move.w	rfAY(a6),d1
	sub.w	#140,d1
	muls	#177,d1
	asr.l	#7,d1
	add.w	#128,d1
	moveq	#1,d0
	cmp.w	d2,d1
	bgt.w	BrSide
	moveq	#0,d0
	bra.w	BrSide
.13	moveq	#phSwing,d0
	bsr.w	BrSet
	moveq	#phSwing,d0
.14	cmp.b	#phSwing,d0
	bne.s	.17
	move.w	(rbT).w,d2					;across, then the shot back
	bsr.w	BrDeke
	move.b	1(a1),d1
	moveq	#7,d0
	cmp.w	d1,d2
	blt.w	BrSide
	addq.w	#4,d1
	cmp.w	d1,d2
	bge.s	.15
	moveq	#6,d0
	bsr.w	BrSide
	or.b	#btC,d0
	rts
.15	moveq	#phShot,d0
	bsr.w	BrSet
	or.b	#4,(rbBreak).w
	moveq	#6,d0
	bra.w	BrSide
.17	cmp.b	#phPass,d0
	bne.s	.20
	move.w	a4,d1						;it never left him, or it has arrived
	cmp.w	(rbMate).w,d1
	beq.s	.18
	moveq	#0,d1						;(longer on a level that presses late)
	move.w	(rbLevel).w,d2
	lea	(RomBotLags).l,a1
	move.b	0(a1,d2.w),d1
	addq.w	#4,d1
	cmp.w	(rbT).w,d1
	bge.s	.19
.18	moveq	#phCarry,d0
	bsr.w	BrSet
	moveq	#0,d0
	bra.w	BrView
.19	movea.w	(rbMate).w,a2
	bsr.w	BrThrow
	cmp.w	#3,(rbT).w
	blt.w	.x
	and.b	#$FF-btB,d0
	rts
.20	cmp.b	#phWrist,d0
	beq.w	BrWrist
	cmp.b	#phDump,d0
	bne.s	.22
	moveq	#7,d0
	tst.w	rfAX(a6)
	bpl.s	.21
	moveq	#1,d0
.21	cmp.w	#4,(rbT).w
	blt.w	BrViewC
	bsr.w	BrView
	bra.s	.shot
.22	cmp.b	#phSlap,d0
	bne.s	.24
	moveq	#0,d0
	move.b	(rbSlapAim).w,d0
	bsr.w	BrPad
	cmp.w	#36,(rbT).w
	bge.s	.shot
	or.b	#btC,d0
	rts
.24	cmp.b	#phEa,d0
	bne.s	.25
	moveq	#2,d0						;the first shot, aimed across: the rebound is the point
	bsr.w	BrSide
	cmp.w	#4,(rbT).w
	blt.s	.c
	move.b	#2,(rbEa).w
	move.w	(rbFrame).w,(rbEaF).w
	bra.s	.shot
.25	cmp.b	#phEa2,d0
	bne.s	.26
	moveq	#2,d0						;the rebound, at once, at the post on his side
	tst.w	rkX(a4)
	bgt.s	.27
	moveq	#6,d0
.27	bsr.w	BrPad
	cmp.w	#4,(rbT).w
	bge.s	.shot
.c	or.b	#btC,d0
	rts
.shot	move.b	#phShot,(rbPhase).w
	clr.w	(rbT).w
	rts
.26	moveq	#0,d0
.x	rts

;	---- people's goals followed: the d-pad of the recorded moment most like this one, and at a goal's shot its presses to the end; -1 = not now ----

BrGoalsAt							;d4 = where the goals are (goals94.asm: eight longs, its parts from there), a0 too
	lea	RomBotGoalsAt(pc),a0
	adda.l	(a0),a0
	move.l	a0,d4
	rts
	even
RomBotGoalsAt	dc.l	RomBotGoals-RomBotGoalsAt			;(a patch may put them elsewhere: this is all that says where)

BrPart	macro							;\2 = the goals' part \1
	movea.l	d4,\2
	adda.l	\1*4(\2),\2
	endm

BrRow	macro							;the row at a0 against ours: d1 = d6 and its sum, to \1 at the limit (the carry)
	move.b	d6,d1						;d6 = 256 less the limit; a1-a6 = the squares' middles less ours
	move.b	(a0),d0
	add.b	0(a1,d0.w),d1
	bcs.s	\1
	move.b	1(a0),d0
	add.b	0(a2,d0.w),d1
	bcs.s	\1
	move.b	2(a0),d0
	add.b	0(a3,d0.w),d1
	bcs.s	\1
	move.b	3(a0),d0
	add.b	0(a4,d0.w),d1
	bcs.s	\1
	move.b	4(a0),d0
	add.b	0(a5,d0.w),d1
	bcs.s	\1
	move.b	5(a0),d0
	add.b	0(a6,d0.w),d1
	bcs.s	\1
	endm

BrByte								;d0 = 1-255, 128 the middle
	add.w	#128,d0
	bgt.s	.0
	moveq	#1,d0
.0	cmp.w	#255,d0
	ble.s	.x
	move.w	#255,d0
.x	rts

BrFollow
	move.b	(rbPhase).w,d0
	cmp.b	#phPress,d0
	beq.w	BrPress
	cmp.b	#phFollow,d0
	bne.s	.begin
	cmp.w	#11,rfNear(a6)
	bge.s	.go
.drop	moveq	#phCarry,d0
	bsr.w	BrSet
.none	moveq	#-1,d0
	rts
.begin	cmp.b	#phCarry,d0
	bne.s	.none
	cmp.w	#40,rfOut(a6)
	blt.s	.none
	cmp.w	#155,rfOut(a6)
	bgt.s	.none
	cmp.w	#15,rfNear(a6)
	blt.s	.none
	cmp.w	#77,rfVYA(a6)
	blt.s	.none
	tst.b	rkPos(a5)
	bne.s	.none
	move.b	(rbBreak).w,d0					;its own deke and EA Special on a free run
	and.b	#3,d0
	subq.b	#1,d0
	cmp.b	#2,d0
	bcs.s	.none
.go	bsr.w	BrGoalsAt
	BrPart	5,a0						;the squares, the middle one
	moveq	#0,d7						;ne = turned round: his end and his hand to a left-hander's going up
	tst.b	rkWeight(a4)
	bmi.s	.1
	moveq	#1,d7
.1	tst.w	rfS(a6)
	bpl.s	.2
	eor.b	#1,d7
.2	move.w	rkX(a4),d0					;across
	tst.b	d7
	beq.s	.3
	neg.w	d0
.3	muls	#205,d0
	asr.l	#8,d0
	bsr.w	BrByte
	movea.l	a0,a1
	suba.w	d0,a1
	move.w	rfVYA(a6),d0					;his speed in
	asr.w	#4,d0
	bsr.w	BrByte
	movea.l	a0,a2
	suba.w	d0,a2
	move.w	rkVX(a4),d0					;his speed across
	tst.b	d7
	beq.s	.4
	neg.w	d0
.4	asr.w	#4,d0
	bsr.w	BrByte
	movea.l	a0,a3
	suba.w	d0,a3
	move.w	(rbPuck).w,d0					;the puck beside him
	sub.w	rkX(a4),d0
	tst.b	d7
	beq.s	.5
	neg.w	d0
.5	bsr.w	BrByte
	move.w	d0,d2
	move.w	rkX(a5),d0					;the goalie across
	tst.b	d7
	beq.s	.6
	neg.w	d0
.6	add.w	d0,d0
	bsr.w	BrByte
	move.w	d0,d5
	move.w	rfOut(a6),d3					;how far out
	muls	#205,d3
	asr.l	#8,d3
	bpl.s	.7
	moveq	#0,d3
.7	cmp.w	#127,d3
	ble.s	.8
	moveq	#127,d3
.8	movem.l	a4-a6,-(sp)
	movea.l	a0,a4
	suba.w	d2,a4
	movea.l	a0,a5
	suba.w	d5,a5
	movea.l	a0,a6
	suba.w	d3,a6
	moveq	#0,d0						;(its high byte stays 0)
	moveq	#0,d5						;d5 = the best row yet, its address
	move.w	#256-BR_START,d6
	cmp.b	#phFollow,(rbPhase).w
	bne.w	.lists

	move.w	#256-BR_DROP,d6					;the next few frames of the same goal first
	move.w	(rbMate).w,d2
	moveq	#BR_AHEAD-1,d7
.ahead	sub.w	#BR_HALF,d2					;the second half: each the frame before the one that far up
	bcc.s	.a2
	add.w	#BR_HALF,d2					;the first: a table
	BrPart	1,a0
	add.w	d2,d2
	move.w	0(a0,d2.w),d2
.a2	BrPart	0,a0
	move.w	d2,d1						;7 bytes a row
	lsl.w	#3,d1
	sub.w	d2,d1
	adda.w	d1,a0
	BrRow	.a1
	sub.b	d6,d1						;its sum
	tst.b	6(a0)
	bpl.s	.a0
	cmp.b	#BR_FIRE,d1					;a shot only from near where that person took it
	bcc.s	.a1
.a0	move.l	a0,d5
	move.b	d1,d6
	neg.b	d6
	beq.w	.found						;the very same: nothing can be nearer
.a1	tst.b	6(a0)
	dbmi	d7,.ahead
	tst.l	d5
	beq.w	.lists
	neg.b	d6						;another goal's frame must be nearer by a step
	moveq	#0,d1
	move.b	d6,d1
	BrPart	6,a0
	move.b	0(a0,d1.w),d6
	beq.w	.found
	neg.b	d6

.lists	move.w	(rbFrame).w,d2					;a share of the goals each decision, then every goal's shot
	and.w	#BR_SLICES-1,d2
.list	moveq	#0,d1
	move.b	d6,d1
	neg.b	d1						;the limit
	BrPart	7,a0
	move.b	0(a0,d1.w),d0					;how far out they can differ
	move.w	d3,d1
	add.w	d0,d1
	cmp.w	#128,d1
	ble.s	.l0
	move.w	#128,d1
.l0	move.w	d3,d7
	sub.w	d0,d7
	bpl.s	.l1
	moveq	#0,d7
.l1	BrPart	2,a0
	move.w	d2,d0						;129 words a list
	lsl.w	#7,d0
	add.w	d2,d0
	add.w	d0,d0
	adda.w	d0,a0
	moveq	#0,d0
	add.w	d1,d1
	add.w	d7,d7
	move.w	0(a0,d1.w),d1					;to this row
	move.w	0(a0,d7.w),d7					;from this one
	sub.w	d7,d1
	beq.s	.next
	BrPart	0,a0
	move.w	d7,d0
	lsl.w	#3,d7
	sub.w	d0,d7
	adda.w	d7,a0
	moveq	#0,d0
	move.w	d1,d7
	subq.w	#1,d7
.row	BrRow	.no
	sub.b	d6,d1
	move.l	a0,d5
	move.b	d1,d6
	neg.b	d6
	beq.w	.found
.no	addq.l	#7,a0
	dbf	d7,.row
.next	cmp.w	#BR_SLICES,d2
	beq.w	.found
	moveq	#BR_SLICES,d2
	cmp.b	#256-BR_FIRE,d6					;the shots' own limit, if it is the lower
	bcc.w	.list
	move.b	#256-BR_FIRE,d6
	bra.w	.list

.found	movem.l	(sp)+,a4-a6
	tst.l	d5
	bne.s	.got
	cmp.b	#phFollow,(rbPhase).w
	beq.w	.drop
	bra.w	.none
.got	movea.l	d5,a1
	BrPart	0,a0
	sub.l	a0,d5
	divu	#7,d5
	move.w	d5,(rbMate).w
	move.b	6(a1),d1
	bmi.s	.shot
	cmp.b	#phFollow,(rbPhase).w
	beq.s	BrWay
	moveq	#phFollow,d0
	bsr.w	BrSet
	bra.s	BrWay
.shot	BrPart	3,a0						;where his presses are
	sub.w	#BR_LASTS,d5
	add.w	d5,d5
	move.w	0(a0,d5.w),d1
	tst.b	rkWeight(a4)
	bmi.s	.s0
	or.w	#$8000,d1
.s0	move.w	d1,(rbPasser).w
	moveq	#phPress,d0
	bsr.w	BrSet

BrPress								;the next of the goal's presses
	bsr.w	BrGoalsAt
	BrPart	4,a0
	move.w	(rbPasser).w,d2
	addq.w	#1,(rbPasser).w
	and.w	#$7FFF,d2
	move.b	0(a0,d2.w),d1
	bpl.s	.0
	moveq	#phShot,d0					;the last
	bsr.w	BrSet
.0	move.w	(rbPasser).w,d2
	bsr.s	BrWay1
	btst	#6,d1
	beq.s	.x
	or.b	#btC,d0
.x	rts

BrWay								;d1 = the way that person held it: d0 = the same for his hand and end
	move.b	rkWeight(a4),d2
	not.b	d2
	ext.w	d2
BrWay1	moveq	#0,d0						;d2 minus: he shoots right
	btst	#3,d1
	bne.s	.x
	moveq	#7,d0
	and.b	d1,d0
	tst.w	d2
	bpl.w	BrView
	neg.w	d0
	and.w	#7,d0
	bra.w	BrView
.x	rts

BrDeke								;a1 = the deke's two numbers, d1 = 0; keeps the rest
	lea	.t(pc),a1
	btst	#0,(rbShot1).w
	beq.s	.x
	addq.l	#2,a1						;a penalty shot
	btst	#3,rkBits(a5)
	beq.s	.x
	btst	#0,(rbSeed).w					;a person in goal: one or the other, by the last throw of the dice (none is thrown during one)
	beq.s	.x
	addq.l	#2,a1
.x	moveq	#0,d1
	rts
.t	dc.b	62,14,48,4,62,10				;how far from the goalie he cuts back, the frames before the shot

BrSide								;d0 = a direction of the deke, mirrored up the right
	move.b	(rbBreak).w,d1
	and.b	#3,d1
	cmp.b	#2,d1
	bne.w	BrView
	neg.w	d0
	and.w	#7,d0
	bra.w	BrView

BrAcross							;d1, d2 = his place and speed across, mirrored up the right
	move.w	rfAX(a6),d1
	move.w	rfVXA(a6),d2
	move.b	(rbBreak).w,d0
	and.b	#3,d0
	cmp.b	#2,d0
	bne.s	.x
	neg.w	d1
	neg.w	d2
.x	rts

BrDekeOver							;a deke stopped: up to 3 counted
	and.b	#$FB,(rbBreak).w
	cmp.b	#$18,(rbBreak).w
	bcc.s	.x
	addq.b	#8,(rbBreak).w
.x	rts

BrEaWing							;the EA Special up his own wing with defenders about, drawn once a carry
	tst.b	(rbEax).w
	bne.w	.x
	btst	#0,(rbShot1).w
	bne.w	.x
	move.b	(rbBreak).w,d0
	and.b	#3,d0
	subq.b	#1,d0
	cmp.b	#2,d0
	bcs.s	.x						;on a free run's deke or EA Special
	move.w	rfAY(a6),d1
	cmp.w	#30,d1
	ble.s	.x
	cmp.w	#150,rfVYA(a6)
	ble.s	.x
	cmp.w	#20,rfNear(a6)
	blt.s	.x
	move.w	#184-80+20,d2
	move.w	rfAX(a6),d0
	btst	#7,rkWeight(a4)
	beq.s	.0
	neg.w	d0
	bra.s	.1
.0	sub.w	#105-80,d2
.1	cmp.w	d2,d1
	bge.s	.x
	cmp.w	#-120,d0
	ble.s	.x
	cmp.w	#-45,d0
	bge.s	.x
	bsr.w	BrAlone
	bne.s	.x
	move.b	#2,(rbEax).w
	bsr.w	BrRnd
	cmp.w	#128,d0
	bcc.s	.x
	move.b	#1,(rbEax).w
	move.b	#1,(rbEa).w
	and.b	#$FC,(rbBreak).w
	moveq	#1,d1
	btst	#7,rkWeight(a4)
	beq.s	.2
	moveq	#2,d1
.2	or.b	d1,(rbBreak).w
.x	rts

BrAlone								;in on goal, none of them near or in the way but the goalie? ne = yes
	move.w	rfOut(a6),d0
	moveq	#60,d1
	cmp.b	#1,(rbEa).w					;an EA Special goes in further
	bne.s	.00
	moveq	#40,d1
.00	cmp.w	d1,d0
	blt.w	.no
	cmp.w	#264,d0
	bgt.w	.no
	bsr.w	BrAbsAX
	cmp.w	#125,d0
	bge.w	.no
	moveq	#102,d1
	cmp.b	#1,(rbEa).w
	bne.s	.02
	cmp.b	#1,(rbEax).w
	bne.s	.02
	moveq	#0,d1						;begun with defenders about: kept up at any speed in
.02	cmp.w	rfVYA(a6),d1
	bge.w	.no
	movea.l	rfTheirs(a6),a1
	moveq	#5,d5
.0	BroffW	a1,.1
	bsr.w	BrToMe
	move.w	#45,d1
	moveq	#90,d2
	cmp.b	#1,(rbEa).w					;an EA Special under way is kept up nearer to them
	bne.s	.01
	moveq	#32,d1
	moveq	#60,d2
	cmp.b	#1,(rbEax).w
	bne.s	.01
	moveq	#18,d1
	moveq	#24,d2
.01	cmp.w	d1,d0
	blt.w	.no
	cmp.w	d2,d0
	bge.s	.1
	move.w	rkY(a1),d0					;goal-side of him?
	sub.w	rkY(a4),d0
	muls	rfS(a6),d0
	bgt.w	.no
.1	lea	rkSize(a1),a1
	dbf	d5,.0
	moveq	#1,d0
	rts
.no	moveq	#0,d0
	rts

BrFree								;a free run? rbBreak set
	bsr.w	BrAlone
	beq.w	.no
	move.b	(rbBreak).w,d0
	and.b	#3,d0
	bne.w	.x
	btst	#2,(rbBreak).w
	beq.s	.2
	bsr.w	BrDekeOver					;no faceoff since the last one: it didn't go in
.2	clr.b	(rbEa).w
	move.w	#184-80+20,d1					;an EA Special? from far enough out, on his own wing
	move.w	rfAX(a6),d0
	btst	#7,rkWeight(a4)
	beq.s	.21
	neg.w	d0
	bra.s	.22
.21	sub.w	#105-80,d1
.22	cmp.w	#-20,d0
	bge.s	.23
	cmp.w	rfAY(a6),d1
	ble.s	.23
	bsr.w	BrRnd
	moveq	#0,d1
	move.b	(rbBreak).w,d1
	lsr.b	#3,d1
	mulu	#38,d1						;more of them after stopped dekes
	add.w	#160,d1
	cmp.w	d1,d0
	bcc.s	.23
	move.b	#1,(rbEa).w
	moveq	#1,d2
	btst	#7,rkWeight(a4)
	beq.s	.3
	moveq	#2,d2
	bra.s	.3
.23	bsr.w	BrRnd
	moveq	#0,d1
	move.b	(rbBreak).w,d1
	lsr.b	#3,d1
	addq.w	#1,d1
	mulu	#51,d1
	moveq	#3,d2						;the usual play: 1 in 5, 4 in 5 after three stopped; never on a penalty shot
	btst	#0,(rbShot1).w
	bne.s	.24
	cmp.w	d1,d0
	bcs.s	.3
.24	moveq	#1,d2
	tst.w	rfAX(a6)
	ble.s	.3
	moveq	#2,d2
.3	or.b	d2,(rbBreak).w
.x	rts
.no	and.b	#$FC,(rbBreak).w
	rts

BrViewC								;d0 = a direction as seen, with C
	bsr.w	BrView
	or.b	#btC,d0
	rts

BrWrist
	moveq	#6,d4						;the side he leaves
	move.w	rkX(a5),d0
	tst.w	rfS(a6)
	bpl.s	.0
	neg.w	d0
	moveq	#2,d4						;the other way on the screen
.0	tst.w	d0
	bpl.s	.1
	eor.w	#4,d4
.1	moveq	#4,d5						;frames of C
	bsr.w	BrOffLine					;he is off the line: the side of it he isn't on
	move.l	d0,d3
	bpl.s	.3
	neg.l	d0
.3	lsl.w	#3,d1
	ext.l	d1
	cmp.l	d1,d0
	blt.s	.5
	moveq	#6,d4
	tst.w	d2
	bgt.s	.4
	neg.l	d3
.4	tst.l	d3
	bgt.s	.5
	moveq	#2,d4
.5	tst.b	(rbOpenShot).w
	beq.s	.6
	moveq	#4,d4
.6	move.w	d4,d0
	bsr.w	BrPad
	cmp.w	(rbT).w,d5
	ble.s	.7
	or.b	#btC,d0
	rts
.7	move.b	#phShot,(rbPhase).w
	clr.w	(rbT).w
	rts

;	carrying it: d0 = -1 when what he is at has changed
BrCarry
	moveq	#0,d0						;stuck: aside for a moment
	move.w	(rbT).w,d0
	divu	#30,d0
	swap	d0
	move.w	d0,rfE(a6)
	bne.s	.1
	move.w	rkX(a4),d0
	sub.w	(rbLastX).w,d0
	move.w	rkY(a4),d1
	sub.w	(rbLastY).w,d1
	bsr.w	BrHyp
	addq.b	#1,(rbStuck).w
	cmp.w	#4,d0
	bcs.s	.0
	clr.b	(rbStuck).w
.0	move.w	rkX(a4),(rbLastX).w
	move.w	rkY(a4),(rbLastY).w
.1	cmp.b	#2,(rbStuck).w
	bcs.s	.3
	cmp.w	#29,rfE(a6)
	bne.s	.2
	clr.b	(rbStuck).w
.2	moveq	#6,d0
	tst.w	rfAX(a6)
	bpl.w	BrView
	moveq	#2,d0
	bra.w	BrView
.3	move.b	(rbBreak).w,d0
	and.b	#3,d0
	beq.s	.35
	cmp.b	#3,d0
	beq.s	.35
	tst.b	(rbEa).w
	bne.w	BrEaRun
	move.w	rfAY(a6),d3
	cmp.w	#175,d3
	bge.s	.32
	cmp.w	#125,d3						;the deke's gate
	ble.w	BrLaneIn
	bsr.w	BrAcross
	add.w	#45,d1
	bpl.s	.31
	neg.w	d1
.31	cmp.w	#40,d1
	bge.w	BrLaneIn
	cmp.w	#-80,d2
	ble.w	BrLaneIn
	cmp.w	#282,d2
	bge.w	BrLaneIn
	cmp.w	#307,rfVYA(a6)
	ble.w	BrLaneIn
	bra.w	.drive
.32	or.b	#3,(rbBreak).w					;past it: the usual play
.35	bsr.w	BrSlotSlap					;before he looks for a pass
	bne.w	.again
	move.w	rfOut(a6),d0
	cmp.w	#60,d0
	blt.s	.4
	cmp.w	#100,d0
	bgt.s	.4
	bsr.w	BrAbsAX
	cmp.w	#45,d0
	bge.s	.4
	bsr.w	BrFrontMate
	beq.s	.4
	moveq	#0,d0
	bra.w	BrPassTo
.4	bsr.w	BrAbsAX
	cmp.w	#140,d0
	blt.s	.6
	move.w	rfAY(a6),d1
	cmp.w	#170,d1
	ble.s	.6
	cmp.w	#264,d1
	bge.s	.6
	move.w	rfAX(a6),d0					;out of the corner
	neg.w	d0
	neg.w	d1
	add.w	#215,d1
	bpl.s	.5
	moveq	#0,d1
.5	addq.w	#5,d1
	bra.w	BrGoSeen
.6	bsr.w	BrHabits
	tst.w	d0
	bpl.w	.x
	clr.b	(rbRelief).w
	tst.b	(rbShootOK).w
	beq.w	.zone
	move.w	rfAY(a6),d1
	cmp.w	#170,d1
	ble.s	.8
	cmp.w	#254,d1
	bge.s	.8
	bsr.w	BrAbsAX
	cmp.w	#140,d0
	bge.s	.8
	moveq	#5,d0
	bsr.w	BrOpen
	bne.s	.7
	bsr.w	BrRnd
	cmp.w	#8,d0
	bcc.s	.8
.7	moveq	#0,d0
	bsr.w	BrSlotShot
	tst.w	d0
	beq.s	.8
	cmp.w	#phWrist,d0
	bne.w	.again
	bsr.w	BrSet
	bra.w	.again
.8	move.w	rfAY(a6),d1					;the deke's start
	cmp.w	#125,d1
	ble.s	.zone
	cmp.w	#175,d1
	bge.s	.zone
	move.w	rfAX(a6),d0
	add.w	#45,d0
	bpl.s	.9
	neg.w	d0
.9	move.w	rfVXA(a6),d2
	move.w	rfVYA(a6),d3
	cmp.w	#16,d0
	bge.s	.10
	cmp.w	#51,d2
	ble.s	.10
	cmp.w	#230,d2
	bge.s	.10
	cmp.w	#384,d3
	bgt.s	.drive
.10	cmp.w	#26,d0
	bge.s	.zone
	tst.w	d2
	ble.s	.zone
	cmp.w	#282,d2
	bge.s	.zone
	cmp.w	#307,d3
	ble.s	.zone
.drive	moveq	#phDrive,d0
	bsr.w	BrSet
.again	moveq	#-1,d0
	rts
.zone	move.w	rfAY(a6),d1
	cmp.w	#89,d1
	bgt.w	BrZone
	cmp.w	#-250,d1
	bge.s	.12
	bsr.w	BrAbsAX
	cmp.w	#55,d0
	bge.s	.12
	moveq	#80,d0						;behind his own net
	tst.w	rfAX(a6)
	bgt.s	.11
	moveq	#-80,d0
.11	sub.w	rfAX(a6),d0
	moveq	#10,d1
	bra.w	BrGoSeen
.12	bra.w	BrLaneIn
.x	rts

BrEaAt	dc.w	-84,184,181,181,307,307				;a right-hander's release from his left, the way in (1/256),
								;its speed

BrEaRun								;up the wing, then in along the line; C at the spot
	bsr.w	BrAcross
	move.w	d1,d4						;d4, d5 = place and speed across, d6, d7 = from the spot
	move.w	d2,d5
	lea	BrEaAt(pc),a1
	move.w	d4,d6
	sub.w	(a1),d6
	move.w	rfAY(a6),d7
	sub.w	2(a1),d7
	move.w	d6,d0						;along the line (negative: before the spot)
	muls	4(a1),d0
	move.w	d7,d1
	muls	6(a1),d1
	add.l	d1,d0
	asr.l	#8,d0
	move.w	d0,rfA(a6)
	move.w	d7,d0						;across it
	muls	4(a1),d0
	move.w	d6,d1
	muls	6(a1),d1
	sub.l	d1,d0
	asr.l	#8,d0
	move.w	d0,rfB(a6)
	bpl.s	.1
	neg.w	d0
.1	move.w	d0,rfC(a6)
	move.w	d5,d0
	move.w	rfVYA(a6),d1
	bsr.w	BrHyp
	lsr.w	#6,d0
	addq.w	#2,d0
	neg.w	d0
	move.w	rfA(a6),d1
	cmp.w	#24,rfC(a6)
	bge.s	.2
	cmp.w	d0,d1
	ble.s	.2
	moveq	#phEa,d0
	bsr.w	BrSet
	moveq	#-1,d0
	rts
.2	tst.w	d1
	bgt.s	.miss
	cmp.w	#-12,d1
	ble.s	.3
	cmp.w	#24,rfC(a6)
	blt.s	.3
.miss	clr.b	(rbEa).w					;missed the line: the usual play
	or.b	#3,(rbBreak).w
	bra.w	BrLaneIn
.3	moveq	#-105,d0
	btst	#7,rkWeight(a4)
	beq.s	.4
	moveq	#-80,d0
.4	cmp.w	d0,d7
	bge.s	.in
	moveq	#-110,d0					;up the wing
	sub.w	d4,d0
	lsl.w	#3,d0
	cmp.w	#205,d0
	ble.s	.5
	move.w	#205,d0
.5	cmp.w	#-205,d0
	bge.s	.6
	move.w	#-205,d0
.6	move.w	#486,d1
	bra.s	.go
.in	move.w	rfB(a6),d2
	mulu	#5,d2
	move.w	d2,d0
	muls	6(a1),d0
	asr.l	#8,d0
	add.w	8(a1),d0
	muls	4(a1),d2
	asr.l	#8,d2
	move.w	10(a1),d1
	sub.w	d2,d1
.go	sub.w	d5,d0
	sub.w	rfVYA(a6),d1
	move.w	d0,rfA(a6)
	move.w	d1,rfB(a6)
	bsr.w	BrHyp
	cmp.w	#31,d0
	blt.s	.none
	move.w	rfA(a6),d0
	move.w	rfB(a6),d1
	bsr.w	BrDir
	cmp.w	#4,d0						;never back down the ice: glide
	beq.s	.none
	cmp.w	#3,d0
	bne.s	.7
	moveq	#2,d0
.7	cmp.w	#5,d0
	bne.w	BrSide
	moveq	#6,d0
	bra.w	BrSide
.none	moveq	#0,d0
	rts

BrLaneIn								;up the lane at -55, that bends in to the gate at (-45, 140)
	bsr.w	BrAcross
	move.w	d1,d4
	move.w	d2,d5
	move.w	rfAY(a6),d1
	cmp.w	#40,d1
	bge.s	.0
	moveq	#-55,d0
	sub.w	d4,d0
	moveq	#80,d1
	bsr.w	BrDir
	bra.w	BrSide
.0	sub.w	#40,d1
	mulu	#771,d1
	lsr.l	#8,d1
	cmp.w	#256,d1
	bls.s	.1
	move.w	#256,d1
.1	move.w	d1,d2
	lsr.w	#1,d2
	mulu	#10,d1
	lsr.w	#8,d1
	sub.w	#55,d1
	sub.w	d4,d1
	lsl.w	#3,d1
	add.w	d1,d2						;the speed across he wants
	sub.w	d2,d5
	moveq	#1,d0
	cmp.w	#-31,d5
	blt.w	BrSide
	moveq	#7,d0
	cmp.w	#31,d5
	bgt.w	BrSide
	moveq	#0,d0
	bra.w	BrSide

BrAbsAX
	move.w	rfAX(a6),d0
	bpl.s	.x
	neg.w	d0
.x	rts

BrHoldLen							;d0 = how long till he decides something again
	bsr.w	BrRnd
	lsr.w	#3,d0
	moveq	#0,d1
	lea	BrHolds(pc),a0
	move.b	(a0,d0.w),d1
	moveq	#74,d0
	cmp.w	#-89,rfAY(a6)
	blt.s	.0
	moveq	#94,d0
	cmp.w	#89,rfAY(a6)
	ble.s	.0
	moveq	#53,d0
.0	mulu	d1,d0
	lsr.w	#4,d0
	cmp.w	#8,d0
	bcc.s	.x
	moveq	#8,d0
.x	rts

BrHabits							;people's carrying; -1 = he carries on
	cmp.w	#89,rfAY(a6)
	ble.s	.0
	moveq	#0,d0
	move.w	(rbFrame).w,d0
	divu	#6,d0
	swap	d0
	tst.w	d0
	bne.s	.0
	bsr.w	BrRnd
	cmp.w	#26,d0
	bcc.s	.0
	bsr.w	BrOpenMate
	beq.s	.0
	moveq	#0,d0
	bra.w	BrPassTo
.0	cmp.w	#1,(rbT).w
	bgt.s	.1
	bsr.w	BrHoldLen
	move.w	d0,(rbHold).w
	clr.b	(rbShootOK).w
	clr.b	(rbDraws).w
.1	cmp.w	#200,rfAY(a6)
	ble.s	.2
	bsr.w	BrAbsAX
	cmp.w	#40,d0
	bge.s	.2
	move.b	#1,(rbShootOK).w
.2	cmp.w	#70,rfNear(a6)					;one of theirs near: his patience runs out twice as fast
	bge.s	.25
	subq.w	#1,(rbHold).w
.25	move.w	(rbT).w,d0
	cmp.w	(rbHold).w,d0
	blt.w	.on
	bsr.w	BrHoldLen
	add.w	(rbT).w,d0
	move.w	d0,(rbHold).w
	cmp.w	#89,rfAY(a6)
	ble.s	.3
	bsr.w	BrOpenMate
	beq.s	.3
	moveq	#0,d0
	bra.w	BrPassTo
.3	bsr.w	BrReliefMate
	beq.s	.5
	move.w	#205,d1
	cmp.w	#-89,rfAY(a6)
	blt.s	.4
	move.w	#179,d1
	cmp.w	#89,rfAY(a6)
	ble.s	.4
	move.w	#141,d1
.4	bsr.w	BrRnd
	cmp.w	d1,d0
	bcc.s	.5
	moveq	#1,d0
	bra.w	BrPassTo
.5	cmp.w	#90,rfAY(a6)					;a slapshot
	ble.w	.10
	bsr.w	BrAbsAX
	cmp.w	#35,d0
	bge.w	.10
	moveq	#0,d1
	move.b	rkShot(a4),d1
	move.w	rfOut(a6),d0
	cmp.w	#40,d0
	ble.w	.10
	move.w	#110,d2
	cmp.w	#23,d1
	blt.s	.6
	move.w	#130,d2
.6	cmp.w	d2,d0
	bge.w	.10
	move.w	#128,d4						;how likely, by his Shot Power
	cmp.w	#13,d1
	bge.s	.7
	moveq	#23,d4
.7	move.w	rkVX(a4),d0
	bpl.s	.75
	neg.w	d0
.75	cmp.w	#128,d0
	bge.s	.8
	mulu	#85,d4
	lsr.w	#8,d4
.8	moveq	#5,d0
	bsr.w	BrOpen
	bne.s	.85
	mulu	#77,d4
	lsr.w	#8,d4
.85	bsr.w	BrForehand
	bne.s	.9
	moveq	#0,d4
.9	add.w	d4,d4
	cmp.w	#230,d4
	bls.s	.95
	move.w	#230,d4
.95	bsr.w	BrRnd
	cmp.w	d4,d0
	bcc.s	.10
	bsr.w	BrFarSide
	moveq	#phSlap,d0
	bsr.w	BrSet
	moveq	#4,d0
	bra.w	BrViewC
.10	move.w	rfAY(a6),d0					;a dump-in
	cmp.w	#30,d0
	ble.s	.12
	cmp.w	#89,d0
	bgt.s	.12
	cmp.w	#40,rfNear(a6)
	bge.s	.12
	tst.w	rfAhead(a6)
	beq.s	.12
	bsr.w	BrRnd
	cmp.w	#128,d0
	bcc.s	.12
	moveq	#phDump,d0
	bsr.w	BrSet
	moveq	#7,d0
	tst.w	rfAX(a6)
	bpl.w	BrViewC
	moveq	#1,d0
	bra.w	BrViewC
.12	cmp.w	#89,rfAY(a6)					;the leave to shoot
	ble.s	.on
	tst.b	(rbShootOK).w
	bne.s	.on
	addq.b	#1,(rbDraws).w
	bsr.w	BrRnd
	cmp.w	#102,d0
	bcs.s	.ok
	cmp.b	#2,(rbDraws).w
	bcs.s	.on
.ok	move.b	#1,(rbShootOK).w
.on	moveq	#-1,d0
	rts

BrPassShot							;the pass shot: facing the net, no mate ahead and the way clear, B straight at it, when the puck,
	cmp.b	#phPshot,(rbPhase).w				;with his drift, would cross just inside a post; -1 = not now
	bne.s	.0
	cmp.w	#14,(rbT).w
	bgt.s	.never
.b	moveq	#0,d0
	bsr.w	BrView
	cmp.w	#3,(rbT).w
	bge.s	.x
	or.b	#btB,d0
.x	rts
.never	moveq	#phCarry,d0					;it never left him
	bsr.w	BrSet
.no	moveq	#-1,d0
	rts
.0	cmp.w	#89,rfAY(a6)
	bge.s	.1
	clr.b	(rbPsSeen).w
	bra.s	.no
.1	tst.b	(rbPsSeen).w
	bne.s	.no
	move.b	(rbPhase).w,d0
	cmp.b	#phCarry,d0
	beq.s	.2
	cmp.b	#phFollow,d0
	bne.s	.no
.2	move.w	rfOut(a6),d7
	cmp.w	#45,d7
	blt.s	.no
	cmp.w	#100,d7
	bgt.s	.no
	moveq	#7,d0
	and.b	rkBits(a4),d0
	tst.w	rfS(a6)
	bpl.s	.3
	eor.b	#4,d0
.3	tst.b	d0
	bne.s	.no
	move.w	d7,d0						;where it would cross
	sub.w	#10,d0
	muls	rfVXA(a6),d0
	divs	#1200,d0
	add.w	rfAX(a6),d0
	bpl.s	.4
	neg.w	d0
.4	cmp.w	#11,d0
	blt.s	.no
	cmp.w	#19,d0
	bgt.s	.no
	movea.l	rfMine(a6),a1
	moveq	#5,d6
.5	cmpa.l	a4,a1
	beq.s	.7
	BroffW	a1,.7
	bsr.w	.way
	ble.s	.7
	add.w	#10,d1
	tst.w	d0
	bpl.s	.6
	neg.w	d0
.6	cmp.w	d1,d0
	blt.w	.no
.7	lea	rkSize(a1),a1
	dbf	d6,.5
	movea.l	rfTheirs(a6),a1
	moveq	#5,d6
.8	cmpa.l	a5,a1
	beq.s	.10
	BroffW	a1,.10
	bsr.w	.way
	ble.s	.10
	cmp.w	d7,d1
	bge.s	.10
	muls	rfVXA(a6),d1
	divs	#1200,d1
	sub.w	d1,d0
	bpl.s	.9
	neg.w	d0
.9	cmp.w	#14,d0
	blt.w	.no
.10	lea	rkSize(a1),a1
	dbf	d6,.8
	move.b	#1,(rbPsSeen).w					;drawn once a visit to the zone
	bsr.w	BrRnd
	cmp.w	#128,d0
	bcc.w	.no
	moveq	#phPshot,d0
	bsr.w	BrSet
	bra.w	.b
.way	move.w	rkX(a1),d0					;d0, d1 = the way to a1, seen; the flags d1's
	sub.w	rkX(a4),d0
	move.w	rkY(a1),d1
	sub.w	rkY(a4),d1
	tst.w	rfS(a6)
	bpl.s	.wy
	neg.w	d0
	neg.w	d1
.wy	tst.w	d1
	rts

BrCut								;the cross-crease cut: in from the wing, across the slot to meet the middle 50 out,
	cmp.b	#phCut,(rbPhase).w				;the wrist shot from there on, level, the way he moves; -1 = not now
	beq.w	.at
	cmp.w	#89,rfAY(a6)
	bge.s	.0
	clr.b	(rbCutSeen).w
.no	moveq	#-1,d0
	rts
.0	tst.b	(rbCutSeen).w
	bne.s	.no
	move.b	(rbPhase).w,d0
	cmp.b	#phCarry,d0
	beq.s	.1
	cmp.b	#phFollow,d0
	bne.s	.no
.1	move.b	(rbBreak).w,d0					;its own deke and EA Special on a free run
	and.b	#3,d0
	subq.b	#1,d0
	cmp.b	#2,d0
	bcs.s	.no
	move.w	rfOut(a6),d4
	cmp.w	#95,d4
	blt.s	.no
	cmp.w	#175,d4
	bgt.s	.no
	bsr.w	BrAbsAX
	cmp.w	#35,d0
	blt.s	.no
	cmp.w	#125,d0
	bgt.s	.no
	cmp.w	#30,rfNear(a6)
	blt.s	.no
	cmp.w	#77,rfVYA(a6)
	blt.s	.no
	tst.b	rkPos(a5)
	bne.s	.no
	move.b	#1,(rbCutSeen).w				;drawn once a visit to the zone
	bsr.w	BrRnd
	cmp.w	#96,d0
	bcc.s	.no
	clr.b	(rbCutC).w
	moveq	#1,d0
	tst.w	rfAX(a6)
	bpl.s	.2
	moveq	#-1,d0
.2	move.b	d0,(rbCutSide).w
	move.w	(rbFrame).w,(rbCutF).w
	moveq	#phCut,d0
	bsr.w	BrSet
.at	tst.b	(rbCutC).w
	beq.s	.4
	addq.b	#1,(rbCutC).w
	cmp.b	#8,(rbCutC).w
	bls.s	.c
	moveq	#phShot,d0
	bsr.w	BrSet
.aim	moveq	#2,d0						;the way he moves, on the screen
	move.b	(rbCutSide).w,d1
	tst.w	rfS(a6)
	bpl.s	.3
	neg.b	d1
.3	tst.b	d1
	bmi.w	BrPad
	moveq	#6,d0
	bra.w	BrPad
.c	bsr.s	.aim
	or.b	#btC,d0
	rts
.4	move.w	rfOut(a6),d0
	cmp.w	#28,d0
	blt.s	.drop
	move.w	(rbFrame).w,d1
	sub.w	(rbCutF).w,d1
	cmp.w	#120,d1
	bls.s	.5
.drop	moveq	#phCarry,d0
	bsr.w	BrSet
	bra.w	.no
.5	move.w	rfAX(a6),d1					;how far still to the middle
	move.w	#-384,d2
	tst.b	(rbCutSide).w
	bpl.s	.6
	neg.w	d1
	neg.w	d2
.6	tst.w	d1
	bgt.s	.7
	move.b	#1,(rbCutC).w
	bra.s	.c
.7	cmp.w	#8,d1
	bge.s	.8
	moveq	#8,d1
.8	sub.w	#50,d0						;the speed in that meets it 50 out
	muls	#384,d0
	divs	d1,d0
	cmp.w	#560,d0
	ble.s	.9
	move.w	#560,d0
.9	cmp.w	#128,d0
	bge.s	.10
	move.w	#128,d0
.10	sub.w	rfVYA(a6),d0
	sub.w	rfVXA(a6),d2
	move.w	d2,d6
	move.w	d0,d7
	move.w	d6,d0
	move.w	d7,d1
	bsr.w	BrHyp
	move.w	d0,d1
	moveq	#0,d0
	cmp.w	#31,d1
	bcs.s	.x
	move.w	d6,d0
	move.w	d7,d1
	bra.w	BrGoSeen
.x	rts

BrSlap								;a slapshot at the far side
	bsr.w	BrFarSide
	moveq	#phSlap,d0
	bsr.w	BrSet
	moveq	#0,d0
	move.b	(rbSlapAim).w,d0
	bsr.w	BrPad
	or.b	#btC,d0
	rts

BrSlot								;ne = in the slot
	bsr.w	BrAbsAX
	cmp.w	#35,d0
	bge.s	.no
	move.w	rfOut(a6),d0
	cmp.w	#40,d0
	blt.s	.no
	cmp.w	#130,d0
	bgt.s	.no
	moveq	#1,d0
	rts
.no	moveq	#0,d0
	rts

BrForehand							;ne = the net on the stick's side of the way he faces
	move.w	#264,d1
	tst.w	rfS(a6)
	bpl.s	.0
	neg.w	d1
.0	sub.w	rkY(a4),d1
	move.w	rkX(a4),d0
	neg.w	d0
	bsr.w	BrDir
	move.b	rkBits(a4),d1
	sub.b	d1,d0
	btst	#7,rkWeight(a4)
	bne.s	.1
	neg.b	d0
.1	and.b	#7,d0
	cmp.b	#4,d0
	bcc.s	.no
	moveq	#1,d0
	rts
.no	moveq	#0,d0
	rts

BrFarSide							;the slapshot's aim
	move.w	rkX(a4),d0
	neg.w	d0
	move.w	d0,d1
	bpl.s	.0
	neg.w	d1
.0	cmp.w	#8,d1
	bge.s	.1
	move.w	rkVX(a4),d0
	bne.s	.1
	moveq	#1,d0
.1	moveq	#2,d1
	tst.w	d0
	bgt.s	.2
	moveq	#6,d1
.2	move.b	d1,(rbSlapAim).w
	rts

BrSlotSlap							;ne = a strong shooter's slapshot begun, skating across the
	move.w	rkVX(a4),d0					;slot on his forehand
	bpl.s	.1
	neg.w	d0
.1	cmp.w	#128,d0
	blt.s	.no
	cmp.b	#18,rkShot(a4)
	bcs.s	.no
	cmp.w	#40,rfOut(a6)
	ble.s	.no
	bsr.w	BrSlot
	beq.s	.no
	bsr.w	BrForehand
	beq.s	.no
	tst.b	(rbSlap75).w
	bpl.s	.2
	clr.b	(rbSlap75).w					;drawn once a visit to the zone
	bsr.w	BrRnd
	cmp.w	#115,d0
	bcc.s	.no
	move.b	#1,(rbSlap75).w
.2	tst.b	(rbSlap75).w
	beq.s	.no
	bsr.w	BrSlap
	moveq	#1,d0
	rts
.no	moveq	#0,d0
	rts

BrSlotShot							;d0 = 1: the pass was tried. d0 = what he is at now, or a
	tst.w	d0						;wrist shot to be set, or 0
	bne.s	.0
	bsr.w	BrOpenMate
	beq.s	.0
	moveq	#0,d0
	bsr.w	BrPassTo
	moveq	#phPass,d0
	rts
.0	bsr.s	BrSlotSlap
	beq.s	.3
	moveq	#phSlap,d0
	rts
.3	cmp.w	#200,rfAY(a6)
	ble.s	.no
	bsr.w	BrAbsAX
	cmp.w	#40,d0
	bge.s	.no
	moveq	#5,d0
	bsr.w	BrOpen
	beq.s	.no
	moveq	#phWrist,d0
	rts
.no	moveq	#0,d0
	rts

BrZone								;to the slot when the way is clear, else round the top
	move.w	rkX(a4),d4
	neg.w	d4
	move.w	#264,d5
	tst.w	rfS(a6)
	bpl.s	.0
	neg.w	d5
.0	sub.w	rkY(a4),d5
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrHyp
	move.w	d0,d6
	moveq	#30,d7
	movea.l	rfTheirs(a6),a1
	lea	6*rkSize(a1),a3
.1	BroffW	a1,.2
	bsr.w	BrPath
	bne.s	.round
.2	lea	rkSize(a1),a1
	cmpa.l	a3,a1
	bcs.s	.1
	cmp.w	#70,rfOut(a6)
	ble.s	.3
	move.w	rfAX(a6),d0
	muls	#102,d0
	asr.l	#8,d0
	neg.w	d0
	move.w	rfOut(a6),d1
	sub.w	#62,d1
	bra.w	BrGoSeen
.3	bsr.w	BrOpenMate
	beq.s	.4
	moveq	#0,d0
	bra.w	BrPassTo
.4	moveq	#1,d0
	bsr.w	BrSlotShot
	cmp.w	#phSlap,d0
	bne.s	.5
	moveq	#0,d0
	move.b	(rbSlapAim).w,d0
	bsr.w	BrPad
	or.b	#btC,d0
	rts
.5	cmp.w	#phWrist,d0
	bne.s	.round
	bsr.w	BrSet
	moveq	#0,d0
	rts
.round	move.b	(rbCycle).w,d1
	beq.s	.6
	ext.w	d1
	muls	#55,d1
	move.w	rfAX(a6),d0
	sub.w	d1,d0
	bpl.s	.55
	neg.w	d0
.55	cmp.w	#20,d0
	bge.s	.8
.6	moveq	#1,d1
	tst.w	rfAX(a6)
	bmi.s	.7
	moveq	#-1,d1
.7	move.b	d1,(rbCycle).w
.8	move.b	(rbCycle).w,d0
	ext.w	d0
	muls	#55,d0
	sub.w	rfAX(a6),d0
	move.w	rfOut(a6),d1
	sub.w	#115,d1
	bra.w	BrGoSeen

;	---- whom to pass to: a2 and ne, or eq ----

BrWayTo								;d4, d5, d6 = the way to a2 and its length (d0 too)
	move.w	rkX(a2),d4
	sub.w	rkX(a4),d4
	move.w	rkY(a2),d5
	sub.w	rkY(a4),d5
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrHyp
	move.w	d0,d6
	rts

BrOutOf								;d1 = how far a2 is out from their net
	move.w	rkY(a2),d1
	tst.w	rfS(a6)
	bmi.s	.0
	neg.w	d1
.0	add.w	#264,d1
	rts

BrOpenMate							;for a one-timer across the slot, their goalie on his side
	move.w	rkX(a5),d0
	muls	rkX(a4),d0
	ble.w	.no
	movea.l	rfMine(a6),a2
	move.w	#5,rfN(a6)
.0	cmpa.l	a4,a2
	beq.s	.next
	BroffW	a2,.next
	bsr.w	BrOutOf
	cmp.w	#30,d1
	ble.s	.next
	cmp.w	#120,d1
	bge.s	.next
	move.w	rkX(a2),d0
	move.w	d0,d1
	bpl.s	.1
	neg.w	d0
.1	cmp.w	#60,d0
	bge.s	.next
	sub.w	rkX(a4),d1
	bpl.s	.2
	neg.w	d1
.2	cmp.w	#30,d1
	ble.s	.next
	cmp.w	#130,d1
	bge.s	.next
	bsr.w	BrWayTo
	cmp.w	#170,d0
	bge.s	.next
	moveq	#15,d3
	bsr.w	BrCrowded
	bne.s	.next
	moveq	#5,d7
	bsr.w	BrAnyPath
	beq.s	.yes
.next	lea	rkSize(a2),a2
	subq.w	#1,rfN(a6)
	bpl.s	.0
.no	moveq	#0,d0
	rts
.yes	moveq	#1,d0
	rts

BrFrontMate							;in front of their net, from the high slot
	movea.l	rfMine(a6),a2
	move.w	#5,rfN(a6)
.0	cmpa.l	a4,a2
	beq.s	.next
	BroffW	a2,.next
	bsr.w	BrOutOf
	cmp.w	#4,d1
	ble.s	.next
	cmp.w	#75,d1
	bge.s	.next
	add.w	#15,d1
	cmp.w	rfOut(a6),d1
	bgt.s	.next
	move.w	rkX(a2),d0
	bpl.s	.1
	neg.w	d0
.1	cmp.w	#35,d0
	bge.s	.next
	moveq	#18,d3
	bsr.w	BrCrowded
	bne.s	.next
	bsr.w	BrLane
	bne.s	.yes
.next	lea	rkSize(a2),a2
	subq.w	#1,rfN(a6)
	bpl.s	.0
	moveq	#0,d0
.yes	rts

BrReliefMate							;the farthest up of the open ones
	clr.l	rfP(a6)
	movea.l	rfMine(a6),a2
	move.w	#5,rfN(a6)
.0	cmpa.l	a4,a2
	beq.s	.next
	BroffW	a2,.next
	bsr.w	BrWayTo
	cmp.w	#170,d0
	bge.s	.next
	move.w	rkY(a2),d2
	move.w	d5,d0
	tst.w	rfS(a6)
	bpl.s	.1
	neg.w	d2
	neg.w	d0
.1	cmp.w	#-30,d0
	blt.s	.next
	move.w	d2,rfA(a6)
	tst.l	rfP(a6)
	beq.s	.2
	cmp.w	rfB(a6),d2
	ble.s	.next
.2	moveq	#40,d3
	bsr.w	BrCrowded
	bne.s	.next
	moveq	#22,d7
	bsr.w	BrAnyPath
	bne.s	.next
	move.l	a2,rfP(a6)
	move.w	rfA(a6),rfB(a6)
.next	lea	rkSize(a2),a2
	subq.w	#1,rfN(a6)
	bpl.s	.0
	movea.l	rfP(a6),a2
	move.l	a2,d0
	rts

BrLane								;a pass to where a2 will be, past each of theirs where he
	bsr.w	BrWayTo						;will be when it goes by him: ne = clear
	mulu	#71,d0
	lsr.l	#8,d0
	addq.w	#6,d0						;its frames
	move.w	d0,d1
	muls	rkVX(a2),d0
	asr.l	#8,d0
	add.w	d0,d4
	muls	rkVY(a2),d1
	asr.l	#8,d1
	add.w	d1,d5
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrHyp
	move.w	d0,d6
	bne.s	.0
	moveq	#1,d6
.0	movea.l	rfTheirs(a6),a1
	lea	6*rkSize(a1),a3
.1	cmpa.l	a5,a1
	beq.s	.next
	BroffW	a1,.next
	move.w	rkX(a1),d2
	sub.w	rkX(a4),d2
	move.w	rkY(a1),d3
	sub.w	rkY(a4),d3
	bsr.w	.when
	bsr.w	.when
	bsr.w	.along
	tst.w	d0
	ble.s	.next
	cmp.w	d6,d0
	bge.s	.next
	moveq	#22,d1
	cmp.w	#70,d0
	bge.s	.2
	moveq	#30,d1
.2	mulu	d6,d1
	muls	d5,d2
	muls	d4,d3
	sub.l	d3,d2
	bpl.s	.3
	neg.l	d2
.3	cmp.l	d1,d2
	blt.s	.shut
.next	lea	rkSize(a1),a1
	cmpa.l	a3,a1
	bcs.s	.1
	moveq	#1,d0
	rts
.shut	moveq	#0,d0
	rts

.along	move.w	d2,d0						;d0 = how far along the pass d2, d3 is
	muls	d4,d0
	move.w	d3,d1
	muls	d5,d1
	add.l	d1,d0
	divs	d6,d0
	rts
.when	bsr.s	.along						;d2, d3 = where a1 is when it gets there
	tst.w	d0
	bpl.s	.4
	moveq	#0,d0
.4	cmp.w	d6,d0
	ble.s	.5
	move.w	d6,d0
.5	mulu	#71,d0
	lsr.l	#8,d0
	addq.w	#6,d0
	move.w	d0,d3
	muls	rkVX(a1),d0
	asr.l	#8,d0
	move.w	d0,d2
	add.w	rkX(a1),d2
	sub.w	rkX(a4),d2
	muls	rkVY(a1),d3
	asr.l	#8,d3
	add.w	rkY(a1),d3
	sub.w	rkY(a4),d3
	rts

;	---- without it ----

BrLead								;d0, d1 = the way to where a0 is 6 frames on
	move.w	rkVX(a0),d0
	muls	#6,d0
	asr.l	#8,d0
	add.w	rkX(a0),d0
	sub.w	rkX(a4),d0
	move.w	rkVY(a0),d1
	muls	#6,d1
	asr.l	#8,d1
	add.w	rkY(a0),d1
	sub.w	rkY(a4),d1
	rts

BrRate								;d0.l = how fast he closes on a0, times the distance
	move.w	rkVX(a4),d0
	sub.w	rkVX(a0),d0
	move.w	rkX(a0),d1
	sub.w	rkX(a4),d1
	muls	d1,d0
	move.w	rkVY(a4),d1
	sub.w	rkVY(a0),d1
	move.w	rkY(a0),d2
	sub.w	rkY(a4),d2
	muls	d2,d1
	add.l	d1,d0
	rts

BrEvery								;d1: eq on every d1th frame
	moveq	#0,d0
	move.w	(rbFrame).w,d0
	divu	d1,d0
	swap	d0
	tst.w	d0
	rts

BrDefence
	tst.w	rfSide(a6)
	bmi.w	.theirs
	beq.s	.0
	moveq	#0,d0						;a mate has it
	bra.w	BrView
.0	move.w	(rbPuck).w,d0
	sub.w	rkX(a4),d0
	move.w	(rbPuck+2).w,d1
	sub.w	rkY(a4),d1
	bsr.w	BrHyp
	tst.w	(rbPuck+4).w
	bpl.s	.2
	move.w	(rbFrame).w,(rbFaceoff).w			;in the referee's hand
	btst	#2,(rbBreak).w					;after a deke: at centre ice it went in
	beq.s	.1
	move.w	(rbPuck).w,d1
	add.w	#19,d1
	cmp.w	#38,d1
	bhi.s	.stop
	move.w	(rbPuck+2).w,d1
	add.w	#19,d1
	cmp.w	#38,d1
	bhi.s	.stop
	and.b	#3,(rbBreak).w
	bra.s	.1
.stop	bsr.w	BrDekeOver
.1
	cmp.w	#40,d0
	blt.s	.mash
	moveq	#0,d0
	rts
.2	cmp.w	#30,d0
	bge.w	BrLoose
	move.w	(rbPuck+6).w,d1
	bpl.s	.3
	neg.w	d1
.3	move.w	(rbPuck+8).w,d2
	bpl.s	.4
	neg.w	d2
.4	add.w	d2,d1
	cmp.w	#13,d1
	bge.w	BrLoose
	move.w	(rbFrame).w,d1
	sub.w	(rbFaceoff).w,d1
	cmp.w	#60,d1
	bcc.w	BrLoose
.mash	moveq	#4,d0
	bsr.w	BrView
	eor.b	#1,(rbBDown).w
	beq.s	.5
	or.b	#btB,d0
.5	rts

.theirs	movea.l	rfOwn(a6),a0
	move.w	#268,d7						;his own net
	tst.w	rfS(a6)
	bmi.s	.6
	neg.w	d7
.6	move.w	rkX(a0),d4
	neg.w	d4
	move.w	d7,d5
	sub.w	rkY(a0),d5
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrHyp
	move.w	d0,d6
	bne.s	.7
	moveq	#1,d6
.7	muls	#14,d4						;14 on the net's side of the carrier, 6 frames on
	divs	d6,d4
	muls	#14,d5
	divs	d6,d5
	bsr.w	BrLead
	add.w	d4,d0
	move.w	d0,rfA(a6)
	add.w	d5,d1
	move.w	d1,rfB(a6)
	move.w	rkX(a0),d0
	sub.w	rkX(a4),d0
	move.w	d0,rfC(a6)
	move.w	rkY(a0),d1
	sub.w	rkY(a4),d1
	move.w	d1,rfD(a6)
	move.w	d1,d2
	bsr.w	BrHyp
	move.w	d0,rfE(a6)
	tst.w	rfS(a6)						;past him?
	bmi.s	.8
	neg.w	d2
.8	cmp.w	#10,d2
	ble.s	.9
	cmp.w	#60,d0
	bgt.w	BrBehind
.9	move.w	#999,d4						;the nearest of his mates to the carrier
	movea.l	a0,a1
	movea.l	rfMine(a6),a2
	moveq	#5,d5
.10	cmpa.l	a4,a2
	beq.s	.11
	BroffW	a2,.11
	bsr.w	BrTo
	cmp.w	d4,d0
	bge.s	.11
	move.w	d0,d4
.11	lea	rkSize(a2),a2
	dbf	d5,.10
	move.w	d4,rfNear(a6)
	tst.b	rkPos(a4)
	bne.s	.12
	move.w	#999,rfE(a6)
.12	add.w	#25,d4
	cmp.w	rfE(a6),d4
	bge.s	.13
	bsr.w	BrOffPuck
	tst.w	d0
	bpl.w	.x
.13	movea.l	rfOwn(a6),a0
	move.w	rfE(a6),d7
	cmp.w	#120,d7
	bge.s	.14
	bsr.w	BrBoards
	tst.w	d0
	bpl.w	.x
.14	cmp.w	#28,d7
	bge.w	.20
	move.w	(rbFrame).w,d0					;a poke, on some of his chances
	move.w	d0,d1
	sub.w	(rbPokeSeen).w,d0
	move.w	d1,(rbPokeSeen).w
	cmp.w	#30,d0
	bls.s	.16
	clr.b	(rbPokePick).w
	bsr.w	BrRnd
	cmp.w	#154,d0
	bcc.s	.16
	move.b	#1,(rbPokePick).w
.16	tst.b	(rbPokePick).w
	beq.s	.20
	move.w	(rbFrame).w,d0
	sub.w	(rbPoked).w,d0
	cmp.w	#60,d0
	bls.s	.20
	move.w	rkVX(a0),d0
	move.w	rkVY(a0),d1
	bsr.w	BrHyp
	cmp.w	#51,d0						;slow
	ble.s	.20
	cmp.w	#410,d0
	bge.s	.20
	mulu	d7,d0
	lsr.l	#8,d0
	mulu	#66,d0
	move.w	rkVX(a0),d1					;and coming at him
	muls	rfC(a6),d1
	move.w	rkVY(a0),d2
	muls	rfD(a6),d2
	add.l	d2,d1
	neg.l	d1
	cmp.l	d0,d1
	ble.s	.20
	move.w	(rbFrame).w,(rbPoked).w
	move.w	rfC(a6),d0
	move.w	rfD(a6),d1
	bsr.w	BrGo
	or.b	#btB,d0
	rts
.20	moveq	#0,d6						;the check
	move.w	#60,d1
	move.w	rkX(a0),d0
	bpl.s	.21
	neg.w	d0
.21	cmp.w	#95,d0
	bgt.s	.23
	move.w	rkY(a0),d0
	bpl.s	.22
	neg.w	d0
.22	cmp.w	#250,d0
	ble.s	.24
.23	move.w	#70,d1						;at the boards
.24	cmp.w	d1,d7
	bge.s	.27
	moveq	#10,d1
	bsr.w	BrEvery
	bne.s	.27
	bsr.w	BrRate
	move.w	d7,d1
	mulu	#205,d1
	cmp.l	d1,d0
	ble.s	.27
	moveq	#btC,d6
	move.w	(rbFrame).w,d0
	addq.w	#4,d0
	move.w	d0,(rbCbAt).w
	clr.b	(rbCb).w
	bsr.w	BrRnd
	cmp.w	#77,d0
	bcc.s	.27
	moveq	#0,d0						;now and then its B, on a man not much heavier
	move.b	rkWeight(a0),d0
	and.w	#$7F,d0
	moveq	#$7F,d1
	and.b	rkWeight(a4),d1
	sub.w	d1,d0
	cmp.w	#16,d0
	bge.s	.27
	move.b	#1,(rbCb).w
.27	tst.b	(rbCb).w
	beq.s	.28
	move.w	(rbCbAt).w,d0
	cmp.w	(rbFrame).w,d0
	bne.s	.28
	moveq	#btB,d0
	rts
.28	move.w	rfNear(a6),d0
	add.w	#50,d0
	cmp.w	d7,d0
	bge.s	.29
	moveq	#20,d1
	bsr.w	BrEvery
	bne.s	.29
	or.w	#btB,d6
.29	move.w	rfA(a6),d0
	move.w	rfB(a6),d1
	bsr.w	BrGo
	or.w	d6,d0
.x	rts

BrBehind							;a0 is past him: a mate on the right side of the puck, or a
	move.w	(rbPuck+6).w,d4					;burst back
	asr.w	#4,d4
	add.w	(rbPuck).w,d4
	move.w	(rbPuck+8).w,d5
	asr.w	#4,d5
	add.w	(rbPuck+2).w,d5
	move.w	(rbFrame).w,d0
	sub.w	(rbSwitchB).w,d0
	cmp.w	#20,d0
	bcs.s	.4
	move.w	rkX(a4),d0
	sub.w	d4,d0
	move.w	rkY(a4),d1
	sub.w	d5,d1
	bsr.w	BrHyp
	move.w	d0,d6
	sub.w	#10,d6
	movea.l	rfMine(a6),a2
	moveq	#5,d7
.0	cmpa.l	a4,a2
	beq.s	.3
	BroffW	a2,.3
	move.w	rkY(a2),d0
	sub.w	rkY(a0),d0
	tst.w	rfS(a6)
	bpl.s	.1
	neg.w	d0
.1	tst.w	d0
	bgt.s	.3
	move.w	rkX(a2),d0
	sub.w	d4,d0
	move.w	rkY(a2),d1
	sub.w	d5,d1
	bsr.w	BrHyp
	cmp.w	d6,d0
	bge.s	.3
	move.w	(rbFrame).w,(rbSwitchB).w
	moveq	#btB,d0
	rts
.3	lea	rkSize(a2),a2
	dbf	d7,.0
.4	moveq	#0,d6
	move.w	rkVX(a4),d0
	move.w	rkVY(a4),d1
	bsr.w	BrHyp
	cmp.w	#128,d0
	ble.s	.5
	move.w	(rbFrame).w,d1
	sub.w	(rbBackC).w,d1
	cmp.w	#60,d1
	bcs.s	.5
	move.w	d0,d4
	move.w	rfA(a6),d0
	move.w	rfB(a6),d1
	bsr.w	BrHyp
	mulu	d4,d0
	lsr.l	#8,d0
	mulu	#181,d0
	move.w	rkVX(a4),d1					;already on the way there
	muls	rfA(a6),d1
	move.w	rkVY(a4),d2
	muls	rfB(a6),d2
	add.l	d2,d1
	cmp.l	d0,d1
	ble.s	.5
	move.w	(rbFrame).w,(rbBackC).w
	moveq	#btC,d6
.5	move.w	rfA(a6),d0
	move.w	rfB(a6),d1
	bsr.w	BrGo
	or.w	d6,d0
	rts

BrOffPuck							;a mate has the carrier: the nearest other opponent, or -1
	move.w	#268,d6						;his own net
	tst.w	rfS(a6)
	bmi.s	.0
	neg.w	d6
.0	moveq	#90,d7
	suba.l	a0,a0
	movea.l	rfTheirs(a6),a1
	moveq	#5,d5
.1	cmpa.l	rfOwn(a6),a1
	beq.s	.3
	BroffW	a1,.3
	move.w	d6,d0
	sub.w	rkY(a1),d0
	bpl.s	.2
	neg.w	d0
.2	cmp.w	#300,d0
	bgt.s	.3
	bsr.w	BrToMe
	cmp.w	d7,d0
	bge.s	.3
	move.w	d0,d7
	movea.l	a1,a0
.3	lea	rkSize(a1),a1
	dbf	d5,.1
	move.l	a0,d0
	bne.s	.4
	moveq	#-1,d0
	rts
.4	bsr.w	BrBoards
	tst.w	d0
	bpl.s	.x
	moveq	#0,d6
	cmp.w	#55,d7
	bge.s	.5
	moveq	#15,d1
	bsr.w	BrEvery
	bne.s	.5
	bsr.w	BrRate
	move.w	d7,d1
	ext.l	d1
	lsl.l	#7,d1
	cmp.l	d1,d0
	ble.s	.5
	moveq	#btC,d6
.5	bsr.w	BrLead
	bsr.w	BrGo
	or.w	d6,d0
.x	rts

BrBoards							;a0, d7 away, along the boards: from the inside, into them;
	move.w	rkY(a0),d0					;else -1
	bpl.s	.0
	neg.w	d0
.0	cmp.w	#260,d0
	bgt.s	.no
	move.w	rkX(a0),d4
	bpl.s	.1
	neg.w	d4
.1	cmp.w	#95,d4
	blt.s	.no
	bsr.w	BrLead
	moveq	#30,d3
	move.w	rkX(a0),d2
	move.w	d2,d4
	sub.w	rkX(a4),d2
	tst.w	d4
	bgt.s	.2
	neg.w	d2
	neg.w	d3
.2	cmp.w	#6,d2
	bge.s	.in
	sub.w	d3,d0						;to his inside first
	bra.w	BrGo
.in	bsr.w	BrGo
	move.w	d0,d4
	cmp.w	#50,d7
	bge.s	.3
	moveq	#10,d1
	bsr.w	BrEvery
	bne.s	.3
	or.w	#btC,d4
.3	move.w	d4,d0
	rts
.no	moveq	#-1,d0
	rts

BrLoose
	move.w	(rbPuck+6).w,d4					;where it will be 8 frames on
	asr.w	#5,d4
	add.w	(rbPuck).w,d4
	move.w	(rbPuck+8).w,d5
	asr.w	#5,d5
	add.w	(rbPuck+2).w,d5
	move.w	#999,d6						;he
	tst.b	rkPos(a4)
	beq.s	.0
	move.w	rkX(a4),d0
	sub.w	d4,d0
	move.w	rkY(a4),d1
	sub.w	d5,d1
	bsr.w	BrHyp
	move.w	d0,d6
.0	move.w	#999,d7						;the nearest of his mates
	movea.l	rfMine(a6),a2
	moveq	#5,d3
.1	cmpa.l	a4,a2
	beq.s	.2
	BroffW	a2,.2
	move.w	rkX(a2),d0
	sub.w	d4,d0
	move.w	rkY(a2),d1
	sub.w	d5,d1
	bsr.w	BrHyp
	cmp.w	d7,d0
	bge.s	.2
	move.w	d0,d7
.2	lea	rkSize(a2),a2
	dbf	d3,.1
	move.w	#262,d3						;their goalie has it all but caught: not into him
	tst.w	rfS(a6)
	bpl.s	.3
	neg.w	d3
.3	move.w	d4,d0
	move.w	d5,d1
	sub.w	d3,d1
	bsr.w	BrHyp
	cmp.w	#32,d0
	bge.s	.5
	move.w	d0,d2
	bne.s	.4
	moveq	#1,d2
.4	move.w	rkX(a5),d0
	sub.w	(rbPuck).w,d0
	move.w	rkY(a5),d1
	sub.w	(rbPuck+2).w,d1
	bsr.w	BrHyp
	cmp.w	#22,d0
	bge.s	.5
	asl.w	#5,d4
	ext.l	d4
	divs	d2,d4
	sub.w	d3,d5
	asl.w	#5,d5
	ext.l	d5
	divs	d2,d5
	add.w	d3,d5
.5	sub.w	rkX(a4),d4
	sub.w	rkY(a4),d5
	add.w	#50,d7
	cmp.w	d6,d7
	bge.s	.6
	moveq	#20,d1
	bsr.w	BrEvery
	bne.s	.6
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrGo
	or.b	#btB,d0
	rts
.6	tst.b	rkPos(a4)						;a burst with C when he is on his way there already
	beq.s	.7
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrHyp
	cmp.w	#35,d0
	ble.s	.7
	move.w	d0,d7
	move.w	rkVX(a4),d0
	move.w	rkVY(a4),d1
	bsr.w	BrHyp
	cmp.w	#128,d0
	ble.s	.7
	move.w	(rbFrame).w,d1
	sub.w	(rbBackC).w,d1
	cmp.w	#30,d1
	bcs.s	.7
	mulu	d7,d0
	lsr.l	#8,d0
	mulu	#181,d0
	move.w	rkVX(a4),d1
	muls	d4,d1
	move.w	rkVY(a4),d2
	muls	d5,d2
	add.l	d2,d1
	cmp.l	d0,d1
	ble.s	.7
	move.w	(rbFrame).w,(rbBackC).w
	move.w	d4,d0
	move.w	d5,d1
	bsr.w	BrGo
	or.b	#btC,d0
	rts
.7	move.w	d4,d0
	move.w	d5,d1
	bra.w	BrGo
