;	ROM Bot: its Difficulty line in Game Setup and its title credits, for a ROM in which nothing of the original moves
;	(rom_bot_layout.py). The original's menu code stays where it is and works on; the places that must know of a tenth
;	line are changed at the same length: small numbers, or a jump to a piece here. The line's own code is abdulahmad's
;	setuplines mod (github.com/abdulahmad/NHL94Genesis, with permission), included as it is.

rbLevel		equ	$FFFFEAE6
rbMagic		equ	$FFFFEAE8
RBKEY		equ	$5242
RomBotStart	equ	$110000						;the bot's block: +8 version, +9 switch, +10 the level at power on
MenuChange	equ	ChangeOption+6					;past its tst.w d7 / bne.w .2
MenuChange2	equ	$F79A6						;that .2
MenuValueLoop	equ	$F7BEC						;PrintOptionValue's .loop
RomBotTitleLoop	equ	$FF296						;the title's credits, past its movea.l #CreditsPages,a1

RomBotMenuMove							;for bsr.w MoveMenuFrame / bsr.w FixModeOptions, down and up
	jsr	(SXShootoutMove).l				;Shootout skips the lines it has no use for
	jsr	(RomBotMenuStep).l
	jmp	(FixModeOptions).l

RomBotMenuChange						;for the start of ChangeOption
	cmp.w	#$12,d7
	blt.s	SXStockChange
	jmp	(SXChangeOption).l
SXStockChange
	tst.w	d7
	beq.s	.mode
	jmp	(MenuChange2).l
.mode	jmp	(MenuChange).l

RomBotMenuValue							;for move.w #$11,(printx).w in PrintOptionValue
	move.w	#$11,(printx).w
	cmp.w	#$12,d7
	blt.s	.x
	jsr	(SXValue).l
	addq.l	#4,sp
	jmp	(MenuValueLoop).l
.x	rts

RomBotMenuName							;for jsr printsmall in PrintOptionNames: the empty String at the list's
	tst.w	2(a1)						;end is our line
	bne.s	.x
	movea.l	#RomBotLineName,a1
.x	jmp	(printsmall).l
RomBotLineName
	String	'Difficulty   '
	even

RomBotKey							;rbLevel the first time: the level byte (any above 4: Expert)
	cmp.w	#RBKEY,(rbMagic).w
	beq.s	.x
	move.l	d0,-(sp)
	moveq	#0,d0
	move.b	(RomBotStart+10).l,d0
	cmp.w	#4,d0
	bls.s	.1
	moveq	#0,d0
.1	move.w	d0,(rbLevel).w
	move.w	#RBKEY,(rbMagic).w
	move.l	(sp)+,d0
.x	rts

RomBotChange							;the line: d2 = the step, 0 none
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
