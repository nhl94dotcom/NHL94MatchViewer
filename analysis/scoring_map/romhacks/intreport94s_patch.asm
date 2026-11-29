;=================================================================================================================
; Intermission report for NHL '94 SNES, as a standalone asar 1.91 patch (Match Viewer, 2026-11-28). The same routine as
; intreport94s.asm (which is assembled inside the NHL94SNES disassembly); here every game address is a setting, so it
; can be laid over each build: the 1 MB game (retail, Classic, 2-on-2, pond hockey), the 2 MB LoROM 32-team build and
; the SA-1 builds. Settings (asar -D, defaults: retail):
;   LOW       0 (WRAM) or $6000 (SA-1: the low WRAM variables in BW-RAM block 3, same 16-bit address in bank $40)
;   IRBANK    the bank of the routine's $6C bytes of RAM ($7E, or $40 on SA-1: BW-RAM), IRRAM their 16-bit address
;   TICKSTART tickerstart's long address ($7E35DC; $4035DC on SA-1)
;   CODE      where the routine goes; HOOKA / HOOKB the two hook sites
;   INTTICKER, TICKDONE, PRINT, FRAMER, GOALIES, PLAYERREC, NT3POS: the game's routines and NewTicker3Pos;
;   TEAMBANK the team records' bank (TeamList's)
; The data bank while the routine runs is IRBANK, so the game's low variables (+LOW) and its own read by .w.
;=================================================================================================================
lorom

!LOW ?= $0000
!IRBANK ?= $7E
!IRRAM ?= $EF00
!TICKSTART ?= $7E35DC
!CODE ?= $A08000
!HOOKA ?= $9FA2E6
!HOOKB ?= $9FA393
!INTTICKER ?= $9FA37A
!TICKDONE ?= $9FA3BA
!PRINT ?= $9EC7BE
!FRAMER ?= $9D8000
!GOALIES ?= $9ED300
!PLAYERREC ?= $9FC732
!NT3POS ?= $9CF867
!TEAMBANK ?= $9C

; the game (retail names; + LOW for the low WRAM variables)
G_Intermission_ticker		=	!INTTICKER
G_Intermission_tick_resume	=	!HOOKB+5
G_IntermissionTick_done		=	!TICKDONE
G_print						=	!PRINT
G_Framer					=	!FRAMER
G_GetGoalieCount			=	!GOALIES
G_GetPlayerNamePointer		=	!PLAYERREC
G_NewTicker3Pos				=	!NT3POS
tickerstart		=	!TICKSTART
a0				=	$89					; direct page (D is the game's: 0, or $3000 on SA-1)
a1				=	$8D
a2				=	$91
d0				=	$A5
d1				=	$A9
tmp0			=	$C5
Vcount			=	$83
gsp				=	$1630+!LOW
shootoutmode	=	$1D81+!LOW
demoflag		=	$0D2F+!LOW
InIntermission	=	$1A10+!LOW
tickervc		=	$0D33+!LOW
TickerNum		=	$0D31+!LOW
sfhormode		=	$15DA+!LOW
printx			=	$0D0F+!LOW
printy			=	$0D11+!LOW
printa			=	$0D0D+!LOW
tmdata			=	$1CDC+!LOW
tmPwrGoals		=	$1742+!LOW
tmPwrPlays		=	$1746+!LOW
tmATOP			=	$1752+!LOW
tmSHGoals		=	$1762+!LOW
tmPerShots		=	$176A+!LOW
tmPerGoals		=	$177E+!LOW
tmscore			=	$178E+!LOW
tmfowon			=	$1792+!LOW
tmchecks		=	$17B6+!LOW
tmpasscomp		=	$17BA+!LOW
tmpasses		=	$17BE+!LOW
tmBreakaways	=	$17C2+!LOW
tmBreakawayGoals	=	$17C6+!LOW
tmOneTimerGoals	=	$17DA+!LOW
tmgoals			=	$18EE+!LOW
tmpshots		=	$1956+!LOW
maxros			=	26

org !HOOKA
	jsl.l IR_Start					; was jsl Intermission_ticker
org !HOOKB
	jml.l IR_Tick					; was lda.w demoflag / beq IntermissionTick_done
	nop

org !CODE

; Intermission report for NHL '94 SNES (Match Viewer prototype, 2026-11-28; the Genesis one: intreport94.asm).
; Between periods and at the game's end the ticker box first shows up to two pages of two lines about the game,
; made from the team stats; then the ticker and highlights as before. The SNES ticker runs on a timer
; (Intermission_tick, every frame from SelectPauseController), so the report is shown as ticker pages: the menu
; stays live throughout.
;
; Hooks (same sizes as the code they replace):
;   Intermission:       jsl.l Intermission_ticker  ->  jsl.l IR_Start
;   Intermission_tick:  lda.w demoflag / beq IntermissionTick_done  ->  jml.l IR_Tick / nop
;                       (IR_Tick does that test, then goes on at Intermission_tick_resume, the next line)
; IR_Start draws page 1 and starts the timer; IR_Tick turns the page each $150 frames (the ticker's own time);
; after the last page it calls Intermission_ticker and saves tickerstart as Intermission does, so the ticker and
; the highlights then run unchanged. Nothing before the game (gsp 0) or in a shootout (shootoutmode).
;
; Facts as on the Genesis (scores, rules and wording); the top four are kept as they are found (a new fact goes
; after any of the same score). Recomputed for each page: the stats don't change during the intermission.
;
IR_RAM		=	!IRRAM					; $6C bytes of bank !IRBANK, IR_RAM to IR_RAM+$6B
IR_PAGE		=	IR_RAM+$00					; next page to show (0: no report running)
IR_NP		=	IR_RAM+$02					; pages
IR_TOP		=	IR_RAM+$04					; 4 facts x 10 bytes: score, template, team (0/2), arg1, arg2
IR_N		=	IR_RAM+$2C					; facts kept (0-4)
IR_BUF		=	IR_RAM+$2E					; the line: length word, then up to 26 characters
IR_PTR		=	IR_RAM+$4C					; characters written
IR_CNT		=	IR_RAM+$4E					; room left
F_S			=	IR_RAM+$50					; the fact being added
F_TM		=	IR_RAM+$52
F_TEAM		=	IR_RAM+$54
F_A1		=	IR_RAM+$56
F_A2		=	IR_RAM+$58
IR_T		=	IR_RAM+$5A					; this team (0 home, 2 away)
IR_O		=	IR_RAM+$5C					; the other
IR_GC		=	IR_RAM+$5E					; this team's goalies
IR_B1		=	IR_RAM+$60					; scratch
IR_B2		=	IR_RAM+$62
IR_DB		=	IR_RAM+$64					; the game's data bank, for the calls into it
IR_X0		=	IR_RAM+$66					; the box's inside left column
IR_P1		=	IR_RAM+$68					; IR_Add's own scratch
IR_P2		=	IR_RAM+$6A

IR_WIDTH	=	26
IR_WAIT		=	$0150					; frames a page shows (as a ticker game)

; game RAM not named in ram94s.asm
IR_SHOTS	=	tmPerShots				; + period*4 + team: summed for the total
IR_SCORE	=	tmscore

macro gcall(r)						; call a game routine with the game's data bank
	phb
	sep #$20
	lda.w IR_DB
	pha
	plb
	rep #$20
	jsl.l <r>
	plb
endmacro

macro enter()						; data bank !IRBANK (our RAM and the game's low RAM by .w)
	phb
	sep #$20
	phb
	pla
	pea (!IRBANK<<8)|!IRBANK
	plb
	plb
	sta.w IR_DB
	rep #$20
endmacro

; ---------------------------------------------------------------------------------------------------------------
IR_Start:							; (from Intermission; A, X, Y 16-bit)
	lda.w #$0000
	sta.l (!IRBANK<<16)|IR_PAGE			; no report unless one starts here
	lda.w gsp
	beq .orig						; before the game
	lda.w shootoutmode
	bne .orig						; a shootout
	%enter()
	jsr IR_Collect
	lda.w IR_N
	beq .none
	inc a
	lsr a
	sta.w IR_NP						; pages: 1 or 2
	lda.w #$0000
	jsr IR_Draw
	lda.w #$0001
	sta.w IR_PAGE
	plb
	rtl
.none:
	plb
.orig:
	jml.l G_Intermission_ticker		; the ticker as before (it returns to Intermission)

IR_Tick:							; (from Intermission_tick, in place of its first test)
	lda.w demoflag
	bne .1
	jml.l G_IntermissionTick_done
.1:
	lda.w InIntermission
	beq .resume						; the demo: not ours
	lda.l (!IRBANK<<16)|IR_PAGE
	bne .2
.resume:
	jml.l G_Intermission_tick_resume
.2:
	lda.b Vcount
	sec
	sbc.w tickervc
	cmp.w #IR_WAIT
	bcs .3
	jml.l G_IntermissionTick_done		; this page stays
.3:
	%enter()
	lda.w IR_PAGE
	cmp.w IR_NP
	bcs .end
	jsr IR_Draw						; the next page
	inc.w IR_PAGE
	plb
	jml.l G_IntermissionTick_done
.end:
	stz.w IR_PAGE					; report over: the ticker as Intermission starts it
	plb
	jsl.l G_Intermission_ticker
	lda.w TickerNum
	sta.l tickerstart
	jml.l G_IntermissionTick_done

; ---------------------------------------------------------------------------------------------------------------
; draw page A (0, 1): the facts again, the box at the ticker's place, the title and two lines
IR_Draw:
	pha
	lda.b Vcount					; the page's time starts now (as NewTicker3's tickervc)
	sta.w tickervc
	jsr IR_Collect
	lda.w #G_NewTicker3Pos			; the ticker box's position (a control record)
	sta.b a1
	lda.w #G_NewTicker3Pos>>16
	sta.b a1+2
	%gcall(G_print)
	lda.w sfhormode
	bne .h
	lda.w printy
	sec
	sbc.w #$0005
	sta.w printy
.h:
	lda.w #$001C
	sta.b d0
	lda.w #$0005
	sta.b d1
	%gcall(G_Framer)
	inc.w printx
	lda.w printy
	sec
	sbc.w #$0004
	sta.w printy
	lda.w printx
	sta.w IR_X0
	lda.w #$2400					; the title row, as the ticker's
	sta.w printa
	jsr IR_Title
	lda.w #$2000
	sta.w printa
	pla
	asl a							; first fact of the page: page * 2
	pha
	jsr .line
	pla
	inc a
.line:
	cmp.w IR_N
	bcs .x
	pha
	lda.w IR_X0
	sta.w printx
	inc.w printy
	pla
	jsr IR_Line
.x:
	rts

; ---------------------------------------------------------------------------------------------------------------
; the title, padded to the box's width with spaces (the ticker clears its title row so)
IR_Title:
	jsr IR_Begin
	lda.w gsp
	cmp.w #$0005
	bcc .0
	lda.w #$0004
.0:
	dec a
	asl a
	tax
	lda.l IR_Titles,x
	tax
.c:
	lda.l IR_Titles,x
	and.w #$00FF
	beq .pad
	jsr IR_Put
	inx
	bra .c
.pad:
	lda.w IR_CNT
	beq .p
	lda.w #' '
	jsr IR_Put
	bra .pad
.p:
	jmp IR_Print

IR_Titles:
	dw .t1-IR_Titles,.t2-IR_Titles,.t3-IR_Titles,.t4-IR_Titles
.t1:	db "1st Intermission",0
.t2:	db "2nd Intermission",0
.t3:	db "Before Overtime",0
.t4:	db "Final",0

; ---------------------------------------------------------------------------------------------------------------
; the line buffer
IR_Begin:
	stz.w IR_PTR
	lda.w #IR_WIDTH
	sta.w IR_CNT
	rts

IR_Put:								; character A (low byte) if there is room
	phx
	ldx.w IR_CNT
	beq .x
	ldx.w IR_PTR
	sep #$20
	sta.w IR_BUF+2,x
	rep #$20
	inc.w IR_PTR
	dec.w IR_CNT
.x:
	plx
	rts

IR_Print:							; the buffer through the game's print, at printx / printy
	lda.w IR_PTR
	clc
	adc.w #$0002
	sta.w IR_BUF					; length word: the offset after the last byte
	lda.w #IR_BUF
	sta.b a1
	lda.w #!IRBANK
	sta.b a1+2
	%gcall(G_print)
	rts

IR_Num:								; A (0-9999) in decimal
	ldx.w #$0000					; leading zeros not shown
	ldy.w #1000
	jsr .digit
	ldy.w #100
	jsr .digit
	ldy.w #10
	jsr .digit
	ldx.w #$0001
	ldy.w #1
.digit:								; A = value, Y = the power of ten; X nonzero once a digit has shown
	sty.w IR_B2
	sta.w IR_B1
	lda.w #'0'
	pha
	lda.w IR_B1
.sub:
	cmp.w IR_B2
	bcc .done
	sec
	sbc.w IR_B2
	sta.w IR_B1
	pla
	inc a
	pha
	lda.w IR_B1
	bra .sub
.done:
	pla
	cmp.w #'0'
	bne .show
	cpx.w #$0000
	beq .skip
.show:
	ldx.w #$0001
	jsr IR_Put
.skip:
	lda.w IR_B1
	rts

IR_Time:							; A game seconds as m:ss
	ldy.w #$0000
.m:
	cmp.w #60
	bcc .s
	sec
	sbc.w #60
	iny
	bra .m
.s:
	pha
	tya
	jsr IR_Num
	lda.w #':'
	jsr IR_Put
	pla
	ldy.w #'0'
.t:
	cmp.w #10
	bcc .u
	sec
	sbc.w #10
	iny
	bra .t
.u:
	pha
	tya
	jsr IR_Put
	pla
	clc
	adc.w #'0'
	jmp IR_Put

IR_Abbrev:							; team A (0/2): the String after the city String in its team record
	tay
	lda.w tmdata,y
	sta.b a0
	lda.w #!TEAMBANK
	sta.b a0+2
	ldy.w #$0004					; Teamname: the city String
	lda.b [a0],y
	clc
	adc.b a0
	sta.b a0
	lda.b [a0]						; past it
	clc
	adc.b a0
	sta.b a0
	lda.b [a0]
	sec
	sbc.w #$0002
	beq .x
	tax								; characters (perhaps a pad)
	ldy.w #$0002
.c:
	lda.b [a0],y
	and.w #$00FF
	beq .x
	jsr IR_Put
	iny
	dex
	bne .c
.x:
	rts

IR_Name:							; team A (0/2), roster slot X: the name's text after its first space
	sta.b a2
	stx.b d0
	%gcall(G_GetPlayerNamePointer)	; a0 = the record: its length word, then the name
	lda.b [a0]
	sta.w IR_B2						; the end: the offset after the last byte
	ldy.w #$0002
.s:
	cpy.w IR_B2
	bcs .whole
	lda.b [a0],y
	iny
	and.w #$00FF
	cmp.w #' '
	bne .s
	bra .c							; Y: after the first space
.whole:
	ldy.w #$0002
.c:
.c1:
	cpy.w IR_B2
	bcs .x
	lda.b [a0],y
	and.w #$00FF
	beq .x
	jsr IR_Put
	iny
	bra .c1
.x:
	rts

; ---------------------------------------------------------------------------------------------------------------
; fact A (0-3) as a line: the template's bytes with its codes filled in
; codes: 1 team, 2 other team, 3 arg1, 4 arg2, 5 the team's player arg2's last name, 6 arg1 as m:ss, 7 arg2 as
; m:ss, 8 the period just ended
IR_Line:
	asl a
	sta.w IR_B1
	asl a
	asl a
	clc
	adc.w IR_B1						; * 10
	clc
	adc.w #IR_TOP
	sta.b tmp0						; the fact
	jsr IR_Begin
	ldy.w #$0002
	lda.b (tmp0),y					; template
	asl a
	tax
	lda.l IR_Tmpl,x
	tax								; X = the template's offset from IR_Tmpl
.ch:
	lda.l IR_Tmpl,x
	and.w #$00FF
	beq .end
	inx
	cmp.w #$0009
	bcs .lit
	phx
	asl a
	tax
	jsr (.jt-2,x)
	plx
	bra .ch
.lit:
	jsr IR_Put
	bra .ch
.end:
	jmp IR_Print
.jt:
	dw .c1,.c2,.c3,.c4,.c5,.c6,.c7,.c8
.c1:
	ldy.w #$0004
	lda.b (tmp0),y
	jmp IR_Abbrev
.c2:
	ldy.w #$0004
	lda.b (tmp0),y
	eor.w #$0002
	jmp IR_Abbrev
.c3:
	ldy.w #$0006
	lda.b (tmp0),y
	jmp IR_Num
.c4:
	ldy.w #$0008
	lda.b (tmp0),y
	jmp IR_Num
.c5:
	ldy.w #$0008
	lda.b (tmp0),y
	tax
	ldy.w #$0004
	lda.b (tmp0),y
	pha
	lda.b tmp0						; GetPlayerNamePointer may use tmp0
	tay
	pla
	phy
	jsr IR_Name
	pla
	sta.b tmp0
	rts
.c6:
	ldy.w #$0006
	lda.b (tmp0),y
	jmp IR_Time
.c7:
	ldy.w #$0008
	lda.b (tmp0),y
	jmp IR_Time
.c8:
	jsr IR_PerIdx
.c8a:
	pha								; x 9: the entries are 9 bytes
	asl a
	asl a
	asl a
	clc
	adc $01,s
	tax
	pla
.c8b:
	lda.l IR_Ord,x
	and.w #$00FF
	beq .c8x
	jsr IR_Put
	inx
	bra .c8b
.c8x:
	rts

IR_Ord:	db "the 1st",0,0,"the 2nd",0,0,"the 3rd",0,0,"overtime",0

; ---------------------------------------------------------------------------------------------------------------
; keep the fact F_S / F_TM / IR_T / F_A1 / F_A2 if it is among the four best so far
; IR_PerIdx: A = the period just ended, 0-3. gsp 1-2: gsp - 1. gsp 3 or 4 (PeriodOver leaves 3 after a tied 3rd
; and after every playoff overtime, 4 when the game is over, overtime or not): overtime (3) if either team's
; overtime slot has a shot or a goal, else the 3rd (2).
IR_PerIdx:
	lda.w gsp
	dec a
	cmp.w #$0002
	bcc .x
	lda.w tmPerShots+12
	ora.w tmPerShots+14
	ora.w tmPerGoals+12
	ora.w tmPerGoals+14
	beq .third
	lda.w #$0003
	rts
.third:
	lda.w #$0002
.x:
	rts

IR_Add:
	lda.w IR_T
	sta.w F_TEAM
IR_AddTeam:							; with F_TEAM already set
	lda.w IR_N
	sta.w IR_P1						; pos: from the end ...
.find:
	lda.w IR_P1
	beq .found
	dec a
	jsr .addr
	lda.w IR_TOP,x
	cmp.w F_S
	bcs .found						; ... up past those of a lower score
	dec.w IR_P1
	bra .find
.found:
	lda.w IR_P1
	cmp.w #$0004
	bcs .x							; not among the best four
	lda.w IR_N						; move the lower ones down one (the fourth falls off)
	cmp.w #$0004
	bcc +
	lda.w #$0003
+:
	sta.w IR_P2						; j: from min(n, 3) - 1 down to pos
.shift:
	lda.w IR_P2
	cmp.w IR_P1
	beq .put
	bcc .put
	dec a
	jsr .addr
	ldy.w #$0005
-:
	lda.w IR_TOP,x
	sta.w IR_TOP+10,x
	inx
	inx
	dey
	bne -
	dec.w IR_P2
	bra .shift
.put:
	lda.w IR_P1
	jsr .addr
	lda.w F_S
	sta.w IR_TOP,x
	lda.w F_TM
	sta.w IR_TOP+2,x
	lda.w F_TEAM
	sta.w IR_TOP+4,x
	lda.w F_A1
	sta.w IR_TOP+6,x
	lda.w F_A2
	sta.w IR_TOP+8,x
	lda.w IR_N
	cmp.w #$0004
	bcs .x
	inc.w IR_N
.x:
	rts
.addr:								; X = A * 10
	asl a
	pha
	asl a
	asl a
	clc
	adc $01,s
	tax
	pla
	rts

; template numbers
T_HAT		=	0
T_TWO		=	1
T_BLANK		=	2
T_SHOTS		=	3
T_PPCOLD	=	4
T_PPHOT		=	5
T_DRAWS		=	6
T_HITS		=	7
T_ZONE		=	8
T_BRKG		=	9
T_BRK		=	10
T_OTG		=	11
T_SHG		=	12
T_PERIOD	=	13
T_PASS		=	14
T_LEAD		=	15
T_TIED		=	16
T_WINS		=	17

macro fact(score, tmpl)				; F_A1 / F_A2 set before
	lda.w <score>
	sta.w F_S
	lda.w #<tmpl>
	sta.w F_TM
	jsr IR_Add
endmacro

IR_ShotsOf:							; A = team (0/2): its shots, all periods
	tay
	lda.w IR_SHOTS,y
	clc
	adc.w IR_SHOTS+4,y
	clc
	adc.w IR_SHOTS+8,y
	clc
	adc.w IR_SHOTS+12,y
	rts

IR_Collect:
	stz.w IR_N
	stz.w IR_T
.team:
	lda.w IR_T
	eor.w #$0002
	sta.w IR_O
	lda.w IR_T
	sta.b a2
	%gcall(G_GetGoalieCount)
	lda.b d0
	sta.w IR_GC
; scorers: the skater with the most goals (the first of them)
	lda.w IR_T
	beq +
	lda.w #maxros
+:
	sta.w IR_B1						; this team's first byte in the per-player arrays
	stz.w F_A1						; most goals
	stz.w F_A2						; his slot
	ldx.w IR_GC
.sk:
	cpx.w #maxros
	bcs .skx
	txa
	clc
	adc.w IR_B1
	tay
	lda.w tmgoals,y
	and.w #$00FF
	cmp.w F_A1
	beq .sk1
	bcc .sk1
	sta.w F_A1
	stx.w F_A2
.sk1:
	inx
	bra .sk
.skx:
	lda.w F_A1
	cmp.w #$0003
	bcc .two
	%fact(#110, T_HAT)
	bra .goalie
.two:
	cmp.w #$0002
	bne .goalie
	%fact(#80, T_TWO)
; a goalie who has stopped everything: the other team scoreless on 8 or more shots
.goalie:
	ldy.w IR_O
	lda.w IR_SCORE,y
	bne .shots
	lda.w IR_O
	jsr IR_ShotsOf
	sta.w F_A1
	cmp.w #$0008
	bcc .shots
	stz.w F_A2						; the goalie with the most shots against
	stz.w IR_B2
	ldx.w #$0000
.gl:
	cpx.w IR_GC
	bcs .glx
	txa
	clc
	adc.w IR_B1
	tay
	lda.w tmpshots,y
	and.w #$00FF
	cmp.w IR_B2
	beq .gl1
	bcc .gl1
	sta.w IR_B2
	stx.w F_A2
.gl1:
	inx
	bra .gl
.glx:
	lda.w F_A1
	asl a
	clc
	adc.w #50
	sta.w F_S
	lda.w #T_BLANK
	sta.w F_TM
	jsr IR_Add
; outshooting by 5 or more
.shots:
	lda.w IR_T
	jsr IR_ShotsOf
	sta.w F_A1
	lda.w IR_O
	jsr IR_ShotsOf
	sta.w F_A2
	lda.w F_A1
	sec
	sbc.w F_A2
	bmi .pp
	cmp.w #$0005
	bcc .pp
	asl a
	asl a
	clc
	adc.w #30
	sta.w F_S
	ldy.w IR_T
	lda.w IR_SCORE,y
	ldy.w IR_O
	cmp.w IR_SCORE,y
	beq .sh0
	bcs .sh1
.sh0:
	lda.w F_S						; not ahead: worth more
	clc
	adc.w #25
	sta.w F_S
.sh1:
	lda.w #T_SHOTS
	sta.w F_TM
	jsr IR_Add
; the power play
.pp:
	ldy.w IR_T
	lda.w tmPwrPlays,y
	sta.w F_A1
	lda.w tmPwrGoals,y
	bne .pphot
	lda.w F_A1
	cmp.w #$0002
	bcc .draws
	asl a							; 35 + 6 x chances
	sta.w F_S
	asl a
	clc
	adc.w F_S
	clc
	adc.w #35
	sta.w F_S
	lda.w #T_PPCOLD
	sta.w F_TM
	jsr IR_Add
	bra .draws
.pphot:
	cmp.w #$0002
	bcc .draws
	ldx.w F_A1
	stx.w F_A2						; arg2 chances
	sta.w F_A1						; arg1 goals
	%fact(#75, T_PPHOT)
; faceoffs, hits: a lead of 4 or more (25 + 3 x the gap)
.draws:
	lda.w #tmfowon
	ldx.w #T_DRAWS
	jsr .gap
	lda.w #tmchecks
	ldx.w #T_HITS
	jsr .gap
	bra .zone
.gap:
	stx.w F_TM
	sta.b tmp0
	ldy.w IR_T
	lda.b (tmp0),y
	sta.w F_A1
	ldy.w IR_O
	lda.b (tmp0),y
	sta.w F_A2
	lda.w F_A1
	sec
	sbc.w F_A2
	bmi .gx
	cmp.w #$0004
	bcc .gx
	sta.w F_S
	asl a
	clc
	adc.w F_S
	clc
	adc.w #25
	sta.w F_S
	jmp IR_Add
.gx:
	rts
; attack zone time: a minute or more, and half as much again as the other team's
.zone:
	ldy.w IR_T
	lda.w tmATOP,y
	sta.w F_A1
	ldy.w IR_O
	lda.w tmATOP,y
	sta.w F_A2
	lda.w F_A1
	cmp.w #60
	bcc .brk
	asl a
	sta.w IR_B2						; 2 x ours
	lda.w F_A2
	asl a
	clc
	adc.w F_A2						; 3 x theirs
	cmp.w IR_B2
	beq +
	bcs .brk
+:
	%fact(#40, T_ZONE)
; breakaways
.brk:
	ldy.w IR_T
	lda.w tmBreakawayGoals,y
	sta.w F_A1
	cmp.w #$0002
	bcc .brk1
	%fact(#70, T_BRKG)
	bra .otg
.brk1:
	lda.w tmBreakaways,y
	sta.w F_A1
	cmp.w #$0003
	bcc .otg
	asl a
	asl a
	clc
	adc.w F_A1						; 5 x n
	clc
	adc.w #30
	sta.w F_S
	lda.w #T_BRK
	sta.w F_TM
	jsr IR_Add
; one-timer goals, shorthanded goals
.otg:
	ldy.w IR_T
	lda.w tmOneTimerGoals,y
	sta.w F_A1
	cmp.w #$0002
	bcc .shg
	%fact(#60, T_OTG)
.shg:
	ldy.w IR_T
	lda.w tmSHGoals,y
	sta.w F_A1
	beq .per
	%fact(#65, T_SHG)
; the period just ended: 2 or more goals and none against
.per:
	jsr IR_PerIdx					; the period just ended, 0-3
	asl a
	asl a
	sta.w IR_B2						; period * 4
	clc
	adc.w IR_O
	tay
	lda.w tmPerGoals,y
	bne .pass
	lda.w IR_B2
	clc
	adc.w IR_T
	tay
	lda.w tmPerGoals,y
	sta.w F_A1
	cmp.w #$0002
	bcc .pass
	asl a							; 45 + 10 x n
	sta.w F_S
	asl a
	asl a
	clc
	adc.w F_S
	clc
	adc.w #45
	sta.w F_S
	lda.w #T_PERIOD
	sta.w F_TM
	jsr IR_Add
; passing: 10 or more tried by each, 15 points or more better
.pass:
	ldy.w IR_T
	lda.w tmpasses,y
	cmp.w #10
	bcc .next
	ldy.w IR_O
	lda.w tmpasses,y
	cmp.w #10
	bcc .next
	ldy.w IR_T
	jsr .pct
	sta.w F_A1
	ldy.w IR_O
	jsr .pct
	sta.w F_A2
	lda.w F_A1
	sec
	sbc.w F_A2
	bmi .next
	cmp.w #15
	bcc .next
	clc
	adc.w #10
	sta.w F_S
	lda.w #T_PASS
	sta.w F_TM
	jsr IR_Add
	bra .next
.pct:								; Y = team: completed * 100 / tried
	lda.w tmpasscomp,y
	asl a
	asl a
	sta.w IR_B2						; x 4
	asl a
	asl a
	asl a
	sta.w IR_B1						; x 32
	asl a							; x 64
	clc
	adc.w IR_B1
	clc
	adc.w IR_B2						; x 100
	ldx.w #$0000
.pd:
	cmp.w tmpasses,y
	bcc .pdx
	sec
	sbc.w tmpasses,y
	inx
	bra .pd
.pdx:
	txa
	rts
.next:
	lda.w IR_T
	bne .score
	lda.w #$0002
	sta.w IR_T
	jmp .team
; the score, always: low, so it fills in only when little else stands out
.score:
	lda.w #12
	sta.w F_S
	stz.w F_TEAM
	lda.w IR_SCORE
	sta.w F_A1
	lda.w IR_SCORE+2
	sta.w F_A2
	cmp.w F_A1
	bne .lead
	lda.w #T_TIED
	sta.w F_TM
	jmp IR_AddTeam
.lead:
	bcc .l1							; home ahead
	lda.w #$0002					; away ahead: its score first
	sta.w F_TEAM
	ldx.w F_A1
	lda.w F_A2
	sta.w F_A1
	stx.w F_A2
.l1:
	lda.w #T_LEAD
	ldx.w gsp
	cpx.w #$0004
	bcc +
	lda.w #T_WINS
+:
	sta.w F_TM
	jmp IR_AddTeam

; the templates: text with codes (see IR_Line), 0 ends each
IR_Tmpl:
	dw .0-IR_Tmpl,.1-IR_Tmpl,.2-IR_Tmpl,.3-IR_Tmpl,.4-IR_Tmpl,.5-IR_Tmpl,.6-IR_Tmpl,.7-IR_Tmpl,.8-IR_Tmpl
	dw .9-IR_Tmpl,.10-IR_Tmpl,.11-IR_Tmpl,.12-IR_Tmpl,.13-IR_Tmpl,.14-IR_Tmpl,.15-IR_Tmpl,.16-IR_Tmpl
	dw .17-IR_Tmpl
.0:		db "Hat trick for ",5,"!",0
.1:		db 5," has 2 goals",0
.2:		db 5," stops all ",3,0
.3:		db 1," outshooting ",2," ",3,"-",4,0
.4:		db 1," 0 for ",3," on the PP",0
.5:		db 1," power play ",3," for ",4,0
.6:		db 1," wins draws ",3,"-",4,0
.7:		db 1," outhitting ",2," ",3,"-",4,0
.8:		db 1," zone time ",6,"-",7,0
.9:		db 1,": ",3," breakaway goals",0
.10:	db 1," has had ",3," breakaways",0
.11:	db 1,": ",3," one-timer goals",0
.12:	db 1," scored shorthanded",0
.13:	db 1," scored ",3," in ",8,0
.14:	db 1," passing ",3,"%, ",2," ",4,"%",0
.15:	db 1," leads ",2," ",3,"-",4,0
.16:	db "Tied ",3,"-",4," after ",8,0
.17:	db 1," wins ",3,"-",4,0
IR_End:								; the routine's end (its length: IR_End - IR_Start)
