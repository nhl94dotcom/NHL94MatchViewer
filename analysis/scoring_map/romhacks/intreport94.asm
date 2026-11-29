; Intermission report (Match Viewer prototype, 2026-11-28). Between periods and at the end of the game the ticker
; box (x 3, y $17, 26 x 5) first shows up to two pages of two lines about the game, made from the two team stat
; blocks; then the ticker and highlights run as before. START skips everything (as in the ticker; also when the
; pause menu ends the screen: waitxsr's bit 7 is sbut). Other buttons work the pause menu (waitxsr's HandleMenuInput:
; Up / Down move its cursor, C picks the item) and keep at least $78 frames of the page; they don't turn it. Not shown before the game (gsp 0) or in a shootout (gmode2 bit 0).
;
; Hooked in Intermission: "bsr.w GetShifter / move.w d1,(TickerNum).w" (8 bytes) became
; "jsr (IntReport).l / nop"; IntReport ends with the same two steps.
;
; Facts: each a 10-byte record on the stack: score.w, template.w (index into IR_Tmpl), team.w (0 home, 1 away),
; arg1.w, arg2.w. The four highest scores are shown, best first.

IR_MAXF		equ	20						;fact records
IR_FSZ		equ	10
IR_LBUF		equ	IR_MAXF*IR_FSZ			;the line buffer's offset in the frame (2 + 26 bytes)
IR_FRAME	equ	IR_LBUF+32
IR_WIDTH	equ	24						;characters inside the box
IR_PAGEWAIT	equ	$C0						;frames a page shows (3.2 s real)

; stat block offsets beyond ram94's names
IR_PPG		equ	$02
IR_PPOPP	equ	$04
IR_ZONE		equ	$0A
IR_FO		equ	$0E
IR_CHK		equ	$10
IR_PASST	equ	$12
IR_PASSC	equ	$14
IR_PERG		equ	$342						;tmPerGoals: a word per period (2026-11-28: was read as bytes from $343)
IR_PERS		equ	$34A						;tmPerShots: a word per period, the 4th overtime
IR_SHG		equ	$356
IR_BRK		equ	$358
IR_BRKG		equ	$35A
IR_OTG		equ	$35E

IntReport
	movem.l	d0-d7/a0-a6,-(sp)
	move.w	(gsp).w,d0
	beq.w	.out					;before the game
	btst	#0,(gmode2).w
	bne.w	.out					;shootout
	lea	-IR_FRAME(sp),sp
	movea.l	sp,a5					;a5 = the frame (facts, then the line buffer)
	moveq	#0,d7					;facts so far
	bsr.w	IR_Collect
	moveq	#1,d6					;two pages
.page
	bsr.w	IR_Best					;a0 = best fact or 0
	move.l	a0,d0
	beq.w	.done
	move.l	a0,-(sp)
	jsr	(SetTickerAreaPosition).l	;d0 / d1 = box size
	jsr	(Framer).l
	addq.w	#1,(printx).w
	subq.w	#4,(printy).w
	move.w	(printx).w,-(sp)		;inside left
	move.w	#$A000,(printa).w
	bsr.w	IR_Title
	move.w	#$8000,(printa).w
	move.w	(sp),(printx).w
	addq.w	#1,(printy).w
	movea.l	2(sp),a0
	bsr.w	IR_Line
	bsr.w	IR_Best
	move.l	a0,d0
	beq.w	.wait
	move.w	(sp),(printx).w
	addq.w	#1,(printy).w
	bsr.w	IR_Line
.wait
	addq.w	#6,sp
	move.w	#IR_PAGEWAIT,d0
	movem.l	d6-d7/a5,-(sp)
	jsr	(waitxsr).l
	movem.l	(sp)+,d6-d7/a5
	btst	#sbut,d1
	beq.w	.next
	bset	#sf3sbut,(sflags3).w	;START: no ticker, no highlights (as the ticker's own START)
	jsr	(ClearTickerArea).l
	bra.w	.done
.next
	jsr	(ClearTickerArea).l
	dbf	d6,.page
.done
	lea	IR_FRAME(sp),sp
.out
	movem.l	(sp)+,d0-d7/a0-a6
	jsr	(GetShifter).l			;the two steps the hook replaced
	move.w	d1,(TickerNum).w
	btst	#sf3sbut,(sflags3).w
	beq.w	.x
	st	(TickerNum).w			;START during the report: straight to .doh, which leaves
.x
	rts

; the title row: by the period just ended
IR_Title
	move.w	(gsp).w,d0
	cmpi.w	#4,d0
	bls.w	.0
	moveq	#4,d0
.0
	subq.w	#1,d0
	add.w	d0,d0
	lea	IR_Titles(pc),a1
	adda.w	0(a1,d0.w),a1
	jmp	(print).l

IR_Titles
	dc.w	.t1-IR_Titles,.t2-IR_Titles,.t3-IR_Titles,.t4-IR_Titles
.t1	String	'1st Intermission'
.t2	String	'2nd Intermission'
.t3	String	'Before Overtime'
.t4	String	'Final'

; a0 = the fact with the highest score, its score then cleared; 0 if none left
IR_Best
	movem.l	d0-d2/a1,-(sp)
	suba.l	a0,a0
	moveq	#0,d1					;best score so far
	movea.l	a5,a1
	move.w	d7,d2
	bra.w	.1
.0
	cmp.w	(a1),d1
	bge.w	.2
	move.w	(a1),d1
	movea.l	a1,a0
.2
	adda.w	#IR_FSZ,a1
.1
	dbf	d2,.0
	move.l	a0,d0
	beq.w	.x
	clr.w	(a0)
.x
	movem.l	(sp)+,d0-d2/a1
	rts

; add a fact: d0 score, d1 template, d2 team (0 / 1), d3 arg1, d4 arg2
; IR_PerIdx: d1 = the period just ended, 0-3 (d0 used). gsp 1-2: gsp - 1. gsp 3 or 4 (PeriodOver leaves 3 after
; a tied 3rd and after every playoff overtime, 4 when the game is over, overtime or not): overtime (3) if either
; team's overtime slot has a shot or a goal, else the 3rd (2).
IR_PerIdx
	move.w	(gsp).w,d1
	subq.w	#1,d1
	cmpi.w	#2,d1
	bcs.s	.x
	move.l	a0,-(sp)
	movea.l	#tmstruct,a0
	move.w	IR_PERS+6(a0),d0
	or.w	IR_PERG+6(a0),d0
	or.w	IR_PERS+6+tmsize(a0),d0
	or.w	IR_PERG+6+tmsize(a0),d0
	movea.l	(sp)+,a0
	moveq	#2,d1
	tst.w	d0
	beq.s	.x
	moveq	#3,d1
.x
	rts
IR_Add
	cmpi.w	#IR_MAXF,d7
	bcc.w	.x
	move.l	a0,-(sp)
	move.w	d7,-(sp)
	mulu.w	#IR_FSZ,d7
	lea	0(a5,d7.w),a0
	move.w	(sp)+,d7
	move.w	d0,(a0)+
	move.w	d1,(a0)+
	move.w	d2,(a0)+
	move.w	d3,(a0)+
	move.w	d4,(a0)
	addq.w	#1,d7
	movea.l	(sp)+,a0
.x
	rts

; team struct of team d0 (0 home, 1 away) in a2, the other in a1
IR_Teams
	movea.l	#tmstruct,a2
	movea.l	#awtmstruct,a1
	tst.w	d0
	beq.w	.x
	exg	a1,a2
.x
	rts

; template numbers
T_HAT		equ	0
T_TWO		equ	1
T_BLANK		equ	2
T_SHOTS		equ	3
T_PPCOLD	equ	4
T_PPHOT		equ	5
T_DRAWS		equ	6
T_HITS		equ	7
T_ZONE		equ	8
T_BRKG		equ	9
T_BRK		equ	10
T_OTG		equ	11
T_SHG		equ	12
T_PERIOD	equ	13
T_PASS		equ	14
T_LEAD		equ	15
T_TIED		equ	16
T_WINS		equ	17

IR_Collect
	moveq	#0,d5					;team 0, then 1
.team
	move.w	d5,d0
	bsr.w	IR_Teams				;a2 = this team, a1 = the other
	move.w	d5,d2
; scorers: the skater with the most goals
	jsr	(GetGoalieCount).l		;d0 = goalies (roster slots 0 .. d0-1)
	move.w	d0,d6
	moveq	#0,d3					;most goals
	moveq	#0,d4					;his slot
	move.w	d6,d1
.sk
	cmpi.w	#maxros,d1
	bcc.w	.skx
	lea	tmgoals(a2),a0
	moveq	#0,d0
	move.b	0(a0,d1.w),d0
	cmp.w	d0,d3
	bcc.w	.sk1
	move.w	d0,d3
	move.w	d1,d4
.sk1
	addq.w	#1,d1
	bra.w	.sk
.skx
	cmpi.w	#3,d3
	bcs.w	.two
	moveq	#110,d0
	moveq	#T_HAT,d1
	bsr.w	IR_Add
	bra.w	.goalie
.two
	cmpi.w	#2,d3
	bne.w	.goalie
	moveq	#80,d0
	moveq	#T_TWO,d1
	bsr.w	IR_Add
; a goalie who has stopped everything: the other team scoreless on 8 or more shots
.goalie
	tst.w	tmscore(a1)
	bne.w	.shots
	move.w	tmshots(a1),d3
	cmpi.w	#8,d3
	bcs.w	.shots
	moveq	#0,d4					;the goalie with the most shots against
	moveq	#0,d0
	moveq	#0,d1
.gl
	cmp.w	d6,d1
	bcc.w	.glx
	lea	tmpshots(a2),a0
	moveq	#0,d2
	move.b	0(a0,d1.w),d2
	cmp.w	d2,d0
	bcc.w	.gl1
	move.w	d2,d0
	move.w	d1,d4
.gl1
	addq.w	#1,d1
	bra.w	.gl
.glx
	move.w	d5,d2
	move.w	d3,d0
	add.w	d0,d0
	addi.w	#50,d0
	moveq	#T_BLANK,d1
	bsr.w	IR_Add
; outshooting by 5 or more
.shots
	move.w	tmshots(a2),d3
	move.w	tmshots(a1),d4
	move.w	d3,d0
	sub.w	d4,d0
	cmpi.w	#5,d0
	blt.w	.pp
	add.w	d0,d0
	add.w	d0,d0
	addi.w	#30,d0
	move.w	tmscore(a2),d1
	cmp.w	tmscore(a1),d1
	bgt.w	.sh1
	addi.w	#25,d0					;and not ahead: worth more
.sh1
	moveq	#T_SHOTS,d1
	bsr.w	IR_Add
; the power play
.pp
	move.w	IR_PPOPP(a2),d3
	move.w	IR_PPG(a2),d4
	tst.w	d4
	bne.w	.pphot
	cmpi.w	#2,d3
	bcs.w	.draws
	move.w	d3,d0
	mulu.w	#6,d0
	addi.w	#35,d0
	moveq	#T_PPCOLD,d1
	bsr.w	IR_Add
	bra.w	.draws
.pphot
	cmpi.w	#2,d4
	bcs.w	.draws
	exg	d3,d4					;arg1 goals, arg2 chances
	moveq	#75,d0
	moveq	#T_PPHOT,d1
	bsr.w	IR_Add
; faceoffs, hits: a lead of 4 or more
.draws
	move.w	IR_FO(a2),d3
	move.w	IR_FO(a1),d4
	move.w	d3,d0
	sub.w	d4,d0
	cmpi.w	#4,d0
	blt.w	.hits
	mulu.w	#3,d0
	addi.w	#25,d0
	moveq	#T_DRAWS,d1
	bsr.w	IR_Add
.hits
	move.w	IR_CHK(a2),d3
	move.w	IR_CHK(a1),d4
	move.w	d3,d0
	sub.w	d4,d0
	cmpi.w	#4,d0
	blt.w	.zone
	mulu.w	#3,d0
	addi.w	#25,d0
	moveq	#T_HITS,d1
	bsr.w	IR_Add
; attack zone time: a minute or more, and half as much again as the other team's
.zone
	move.w	IR_ZONE(a2),d3
	move.w	IR_ZONE(a1),d4
	cmpi.w	#60,d3
	bcs.w	.brk
	move.w	d4,d0
	mulu.w	#3,d0
	move.w	d3,d1
	add.w	d1,d1
	cmp.w	d0,d1
	bcs.w	.brk
	moveq	#40,d0
	moveq	#T_ZONE,d1
	bsr.w	IR_Add
; breakaways
.brk
	move.w	IR_BRKG(a2),d3
	cmpi.w	#2,d3
	bcs.w	.brk1
	moveq	#70,d0
	moveq	#T_BRKG,d1
	bsr.w	IR_Add
	bra.w	.otg
.brk1
	move.w	IR_BRK(a2),d3
	cmpi.w	#3,d3
	bcs.w	.otg
	move.w	d3,d0
	mulu.w	#5,d0
	addi.w	#30,d0
	moveq	#T_BRK,d1
	bsr.w	IR_Add
; one-timer goals, shorthanded goals
.otg
	move.w	IR_OTG(a2),d3
	cmpi.w	#2,d3
	bcs.w	.shg
	moveq	#60,d0
	moveq	#T_OTG,d1
	bsr.w	IR_Add
.shg
	move.w	IR_SHG(a2),d3
	beq.w	.per
	moveq	#65,d0
	moveq	#T_SHG,d1
	bsr.w	IR_Add
; the period just ended: 2 or more goals and none against
.per
	bsr.w	IR_PerIdx				;d1 = the period just ended, 0-3
	add.w	d1,d1					;a word per period (tmPerGoals + 2 x gsp, as the game counts them)
	lea	IR_PERG(a2),a0
	move.w	0(a0,d1.w),d3
	cmpi.w	#2,d3
	bcs.w	.pass
	lea	IR_PERG(a1),a0
	tst.w	0(a0,d1.w)
	bne.w	.pass
	move.w	d3,d0
	mulu.w	#10,d0
	addi.w	#45,d0
	moveq	#T_PERIOD,d1
	bsr.w	IR_Add
; passing: 10 or more tried by each, 15 points or more better
.pass
	move.w	IR_PASST(a2),d0
	cmpi.w	#10,d0
	bcs.w	.nextteam
	move.w	IR_PASST(a1),d0
	cmpi.w	#10,d0
	bcs.w	.nextteam
	move.w	IR_PASSC(a2),d3
	mulu.w	#100,d3
	divu.w	IR_PASST(a2),d3
	move.w	IR_PASSC(a1),d4
	mulu.w	#100,d4
	divu.w	IR_PASST(a1),d4
	move.w	d3,d0
	sub.w	d4,d0
	cmpi.w	#15,d0
	blt.w	.nextteam
	addi.w	#10,d0
	moveq	#T_PASS,d1
	bsr.w	IR_Add
.nextteam
	addq.w	#1,d5
	cmpi.w	#2,d5
	bcs.w	.team
; the score, always: a low score so it fills in only when little else stands out
	move.w	(tmstruct+tmscore).w,d3
	move.w	(awtmstruct+tmscore).w,d4
	moveq	#0,d2
	cmp.w	d4,d3
	bne.w	.lead
	moveq	#12,d0
	moveq	#T_TIED,d1
	bra.w	IR_Add
.lead
	bhi.w	.l1
	exg	d3,d4
	moveq	#1,d2
.l1
	moveq	#12,d0
	moveq	#T_LEAD,d1
	cmpi.w	#4,(gsp).w
	bcs.w	IR_Add
	moveq	#T_WINS,d1
	bra.w	IR_Add

; print fact a0 on the row at printx / printy: the template's bytes, its codes filled in, cut at IR_WIDTH
; codes: 1 team, 2 other team, 3 arg1, 4 arg2, 5 the team's player arg2's last name, 6 arg1 as m:ss, 7 arg2 as
; m:ss, 8 the period just ended (the 1st, the 2nd, the 3rd, overtime)
IR_Line
	movem.l	d0-d6/a0-a4,-(sp)
	movea.l	a0,a4
	lea	IR_LBUF+2(a5),a3		;the characters go here
	moveq	#IR_WIDTH,d6			;room left
	move.w	2(a4),d0
	add.w	d0,d0
	lea	IR_Tmpl(pc),a0
	adda.w	0(a0,d0.w),a0
	move.w	4(a4),d0
	bsr.w	IR_Teams
.ch
	moveq	#0,d0
	move.b	(a0)+,d0
	beq.w	.end
	cmpi.b	#9,d0
	bcc.w	.lit
	add.w	d0,d0
	move.w	.jt-2(pc,d0.w),d0
	jsr	.jt(pc,d0.w)
	bra.w	.ch
.lit
	bsr.w	IR_Put
	bra.w	.ch
.jt
	dc.w	.c1-.jt,.c2-.jt,.c3-.jt,.c4-.jt,.c5-.jt,.c6-.jt,.c7-.jt,.c8-.jt
.c1
	movea.l	a2,a1
	bra.w	IR_Abbrev
.c2
	movem.l	a1-a2,-(sp)
	move.w	4(a4),d0
	bsr.w	IR_Teams
	bsr.w	IR_Abbrev
	movem.l	(sp)+,a1-a2
	rts
.c3
	move.w	6(a4),d0
	bra.w	IR_Num
.c4
	move.w	8(a4),d0
	bra.w	IR_Num
.c5
	move.w	8(a4),d0
	bra.w	IR_Name
.c6
	move.w	6(a4),d0
	bra.w	IR_Time
.c7
	move.w	8(a4),d0
	bra.w	IR_Time
.c8
	bsr.w	IR_PerIdx
	move.w	d1,d0
	mulu.w	#9,d0
	lea	IR_Ord(pc),a1
	adda.w	d0,a1
.c8b
	move.b	(a1)+,d0
	beq.w	.c8x
	bsr.w	IR_Put
	bra.w	.c8b
.c8x
	rts
.end
	lea	IR_LBUF+2(a5),a1		;length word: the characters plus the word itself, made even
	move.l	a3,d0
	sub.l	a1,d0
	addq.w	#2,d0
	btst	#0,d0
	beq.w	.ev
	clr.b	(a3)
	addq.w	#1,d0
.ev
	lea	IR_LBUF(a5),a1
	move.w	d0,(a1)
	jsr	(print).l
	movem.l	(sp)+,d0-d6/a0-a4
	rts

IR_Ord	dc.b	'the 1st',0,0,'the 2nd',0,0,'the 3rd',0,0,'overtime',0

; one character d0 to (a3)+ if there is room
IR_Put
	tst.w	d6
	beq.w	.x
	move.b	d0,(a3)+
	subq.w	#1,d6
.x
	rts

; team a1's abbreviation (the String after the city String)
IR_Abbrev
	movem.l	d0-d1/a1,-(sp)
	movea.l	tmdata(a1),a1
	adda.w	Teamname(a1),a1
	adda.w	(a1),a1					;past the city String
	move.w	(a1)+,d1
	subq.w	#3,d1					;characters - 1 (dbf)
	bmi.w	.x
.0
	move.b	(a1)+,d0
	beq.w	.x					;the pad byte
	bsr.w	IR_Put
	dbf	d1,.0
.x
	movem.l	(sp)+,d0-d1/a1
	rts

; d0 (0-9999) in decimal
IR_Num
	movem.l	d0-d2,-(sp)
	andi.l	#$FFFF,d0
	moveq	#0,d2					;digits pushed
.0
	divu.w	#10,d0
	swap	d0
	addi.w	#'0',d0
	move.w	d0,-(sp)
	addq.w	#1,d2
	clr.w	d0
	swap	d0
	tst.w	d0
	bne.w	.0
	subq.w	#1,d2
.1
	move.w	(sp)+,d0
	bsr.w	IR_Put
	dbf	d2,.1
	movem.l	(sp)+,d0-d2
	rts

; d0 game seconds as m:ss
IR_Time
	movem.l	d0-d1,-(sp)
	andi.l	#$FFFF,d0
	divu.w	#60,d0
	bsr.w	IR_Num					;minutes
	swap	d0
	move.w	d0,d1
	moveq	#':',d0
	bsr.w	IR_Put
	moveq	#0,d0
	move.w	d1,d0
	divu.w	#10,d0
	addi.w	#'0',d0
	bsr.w	IR_Put
	swap	d0
	addi.w	#'0',d0
	bsr.w	IR_Put
	movem.l	(sp)+,d0-d1
	rts

; the last name of roster slot d0 of team a2: the name String's text after its first space
IR_Name
	movem.l	d0-d2/a0-a2,-(sp)
	jsr	(GetPlayerNamePointer).l	;a0 = the name String
	move.w	(a0)+,d1
	subq.w	#2,d1					;bytes of text (perhaps a pad byte)
	movea.l	a0,a1
	move.w	d1,d2
	bra.w	.s1
.s0
	cmpi.b	#' ',(a1)+
	bne.w	.s1
	movea.l	a1,a0					;after the first space
	move.w	d2,d1
	bra.w	.c1
.s1
	dbf	d2,.s0
	bra.w	.c1
.c0
	move.b	(a0)+,d0
	beq.w	.x
	bsr.w	IR_Put
.c1
	dbf	d1,.c0
.x
	movem.l	(sp)+,d0-d2/a0-a2
	rts

; the templates: text with codes (see IR_Line), 0 ends each
IR_Tmpl
	dc.w	.0-IR_Tmpl,.1-IR_Tmpl,.2-IR_Tmpl,.3-IR_Tmpl,.4-IR_Tmpl,.5-IR_Tmpl,.6-IR_Tmpl,.7-IR_Tmpl,.8-IR_Tmpl
	dc.w	.9-IR_Tmpl,.10-IR_Tmpl,.11-IR_Tmpl,.12-IR_Tmpl,.13-IR_Tmpl,.14-IR_Tmpl,.15-IR_Tmpl,.16-IR_Tmpl
	dc.w	.17-IR_Tmpl
.0	dc.b	'Hat trick for ',5,'!',0
.1	dc.b	5,' has 2 goals',0
.2	dc.b	5,' stops all ',3,0
.3	dc.b	1,' outshooting ',2,' ',3,'-',4,0
.4	dc.b	1,' 0 for ',3,' on the PP',0
.5	dc.b	1,' power play ',3,' for ',4,0
.6	dc.b	1,' wins draws ',3,'-',4,0
.7	dc.b	1,' outhitting ',2,' ',3,'-',4,0
.8	dc.b	1,' zone time ',6,'-',7,0
.9	dc.b	1,': ',3,' breakaway goals',0
.10	dc.b	1,' has had ',3,' breakaways',0
.11	dc.b	1,': ',3,' one-timer goals',0
.12	dc.b	1,' scored shorthanded',0
.13	dc.b	1,' scored ',3,' in ',8,0
.14	dc.b	1,' passing ',3,'%, ',2,' ',4,'%',0
.15	dc.b	1,' leads ',2,' ',3,'-',4,0
.16	dc.b	'Tied ',3,'-',4,' after ',8,0
.17	dc.b	1,' wins ',3,'-',4,0
	even
