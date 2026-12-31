;	---- the Difficulty line in Game Setup, for the patch (rom_bot_patch.py) ----
;	Runs at any address and moves nothing of the game's. The line comes last: $12 in the original's menu, $14 on a ROM
;	that has NOSE4Web's Fighting line (RomBotLine says which). In only when the level byte's top bit is set. The idea of
;	lines after Line Changes is abdulahmad's setuplines mod (github.com/abdulahmad/NHL94Genesis).

setupwasfirst	equ	$FFFFD424					;the list's first line before a move: other than setupfirstline = draw it again
MenuChange	equ	ChangeOption+6					;past its tst.w d7 / bne.w .2
MenuChange2	equ	$F79A6						;that .2
MenuValueLoop	equ	$F7BEC						;PrintOptionValue's .loop

RomBotLine	dc.b	$12
	even

RomBotMenuDown							;for bsr.w MoveMenuFrame / bsr.w FixModeOptions, moving down by d0
	cmp.w	#4,(OptPlayMode).w
	blt.s	RomBotMenuStep
	cmp.w	#$A,d7						;Shootout and Practice: from Goalies straight to our line
	blt.s	RomBotMenuStep
	moveq	#0,d0
	move.b	RomBotLine(pc),d0
	sub.w	d7,d0
	bra.s	RomBotMenuStep

RomBotMenuUp							;the same, up
	cmp.w	#4,(OptPlayMode).w
	blt.s	RomBotMenuStep
	moveq	#0,d1
	move.b	RomBotLine(pc),d1
	cmp.w	d1,d7
	bne.s	RomBotMenuStep
	moveq	#$A,d0						;and back
	sub.w	d1,d0

RomBotMenuStep							;MoveMenuFrame scrolls at most two lines down, and up only from the first line shown:
	move.w	(setupfirstline).w,-(sp)			;a longer way goes a line at a time
	tst.w	d0
	bmi.s	.up
	cmp.w	#4,d0
	bgt.s	.two
.all	jsr	(MoveMenuFrame).l
	bra.s	.x
.up	move.w	d7,d1
	add.w	d0,d1
	asr.w	#1,d1
	cmp.w	(setupfirstline).w,d1
	bge.s	.all
.two	moveq	#2,d1
	tst.w	d0
	bpl.s	.go
	neg.w	d1
.go	movem.w	d0-d1,-(sp)
	move.w	d1,d0
	jsr	(MoveMenuFrame).l
	movem.w	(sp)+,d0-d1
	sub.w	d1,d0
	bne.s	.go
	move.w	(sp),d1
	cmp.w	(setupfirstline).w,d1
	beq.s	.x
	move.w	d1,(setupwasfirst).w
.x	addq.l	#2,sp
	jmp	(FixModeOptions).l

RomBotIsLine							;equal: d7 is our line. Every register kept
	move.l	d1,-(sp)
	moveq	#0,d1
	move.b	RomBotLine(pc),d1
	cmp.w	d1,d7
	movem.l	(sp)+,d1
	rts

RomBotMenuChange						;for the start of ChangeOption: d2 = the step, 0 none
	bsr.s	RomBotIsLine
	beq.s	RomBotChange
	tst.w	d7
	beq.s	.mode
	jmp	(MenuChange2).l
.mode	jmp	(MenuChange).l

RomBotChange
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

RomBotKey							;rbLevel the first time: the level byte's (any above 4: Expert)
	cmp.w	#RBKEY,(rbMagic).w
	beq.s	.x
	move.l	d0,-(sp)
	moveq	#$7F,d0
	and.b	RomBotLevel(pc),d0
	cmp.w	#4,d0
	bls.s	.1
	moveq	#0,d0
.1	move.w	d0,(rbLevel).w
	move.w	#RBKEY,(rbMagic).w
	move.l	(sp)+,d0
.x	rts

RomBotMenuValue							;for move.w #$11,(printx).w in PrintOptionValue
	move.w	#$11,(printx).w
	bsr.s	RomBotIsLine
	bne.s	.x
	bsr.s	RomBotKey
	move.w	(rbLevel).w,d3
	lea	RomBotLevels(pc),a0
	addq.l	#4,sp
	jmp	(MenuValueLoop).l
.x	rts

RomBotMenuName							;for jsr printsmall in PrintOptionNames: the empty String at the list's
	tst.w	2(a1)						;end is our line
	bne.s	.x
	lea	RomBotLineName(pc),a1
.x	jmp	(printsmall).l

RomBotLineName
	String	'Difficulty   '
	even
RomBotLevels							;its values, 20 letters as the menu's own
	String	'Expert              '
	String	'Original            '
	String	'Easy                '
	String	'Medium              '
	String	'Hard                '
	even

