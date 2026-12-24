;	ROM Bot, the patch for other ROMs only (rom_bot_patch.py): his buttons in a fight, for ROMs with chaos's fighting put back.
;	d5 = the pad he would press; if his skater is fighting: toward the other fighter from more than 22 away, and C again and again:
;	2 decisions down, 2 up; on Easy and Medium 8 and 8, about even with the game's own fighter. The original never sets pf2fight.

RomBotFight
	move.w	(rbMe).w,d0
	bmi.s	.x
	lea	(SortCords).w,a1
	lsl.w	#7,d0						;times SCstruct
	lea	0(a1,d0.w),a0
	btst	#pf2fight,pflags2(a0)
	beq.s	.x
	moveq	#0,d5
	moveq	#11,d1
.0	cmpa.l	a0,a1
	beq.s	.1
	btst	#pf2fight,pflags2(a1)
	beq.s	.1
	moveq	#8,d3						;right
	move.w	Xpos(a1),d2
	sub.w	Xpos(a0),d2
	bpl.s	.2
	neg.w	d2
	moveq	#4,d3						;left
.2	cmp.w	#22,d2
	ble.s	.c
	or.b	d3,d5
	bra.s	.c
.1	lea	SCstruct(a1),a1
	dbf	d1,.0
.c	moveq	#1,d3
	move.w	(rbLevel).w,d1
	beq.s	.3
	cmp.w	#4,d1
	beq.s	.3
	moveq	#3,d3
.3	move.w	(rbFrame).w,d1
	btst	d3,d1
	bne.s	.x
	or.b	#32,d5						;C
.x	rts
