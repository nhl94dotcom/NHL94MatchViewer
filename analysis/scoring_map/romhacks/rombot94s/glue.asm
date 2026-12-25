; ROM Bot for NHL '94 on the SNES (NHL94 Match Viewer project), SA-1 builds: the computer's team played by the bot's own button presses on
; controller 2. docs/ROM_BOT_PLAN.md step 8. An asar patch over a finished ROM: snes_rom_bot_build.py finds the game's addresses (g...), compiles
; the brain (brain.py) to brain.bin and writes both sets of names in front of this file.
;
; Hooks, each the size of what it replaces:
;   StartGame, teampads cleared		RbJoin		a one-player game: pad 2 gets the other team
;   FigureJoy's first line		RbLeave		back in the menus: pad 2 is nobody's again
;   DoGameFrame, the SA-1's job		RbFrame		each game frame, before updateplayers: read, decide, press
;   puckfaceoff, ChkGoalies, ReturnGoalies		line changes and the goalie pull: the bot's team as the computer's

lorom
!KEY = $5242

org gHookStart			; stz teampads / stz teampads+2
	jsl.l RbJoin
	nop #2
org gHookFigureJoy		; lda.l notdemo
	jsl.l RbLeave
org gHookJob			; lda #updateplayers / sta SA1JobPtr / lda #updateplayers>>8
	lda.w #RbFrame
org gHookJob+7
	lda.w #RbFrame>>8
org gHookLines1			; lda.l newperiod, before the home team's own line change
	jsl.l RbLinesHome
org gHookLines2			; the visitors'
	jsl.l RbLinesAway
org gHookComp			; cmp cont2team / bne / jmp .8 / cmp cont3team / bne .t2 / jmp .8 (16 bytes): is a person on team A?
	jsl.l RbPerson
	bne RbCompNo
	db $4C : dw gHookCompYes
	nop #7
RbCompNo:
org gHookPull			; lda teampads,y / bne rtss / lda pucky
	jsl.l RbPull
	nop
	db $B0 : db gHookPullNo
org gHookReturn			; sta tmgoalie,y / lda teampads,y
	jsl.l RbReturn
	nop #2

org gBank
RbName:	db "ROMBOT94"		; tools find the bot by this
	db !VERSION
RbSwitch: db $01		; 0: never joins, the original game
RbLevelByte: db $00		; 0 Expert, 2 Easy, 3 Medium, 4 Hard; anything else Expert
	db $00

; ---- joining and leaving (the SNES CPU; the data bank holds the low variables)

RbJoin:
	stz.w gteampads
	stz.w gteampads+2
	lda.w #$0000
	sta.l rbOn
	lda.w gcont2team
	ora.w gcont2team+2
	ora.w gcont2team+4
	ora.w gcont2team+6
	bne .x			; a second person
	lda.w gcont1team
	beq .x			; nobody: the demo, or the computer's game
	lda.l RbSwitch
	and.w #$00FF
	beq .x
	lda.w #$0003
	sec
	sbc.w gcont1team
	sta.w gcont2team
	php
	phb
	phx
	phy
	pea.w $4040
	plb
	plb
	dec a
	asl a
	pha			; its team, 0 / 2
	lda.w bseed		; the dice go on from the last game's, stirred by the frame count
	eor.l gframes
	pha
	ldx.w #!RAMEND-!RAM-2
.c:	stz.w !RAM,x
	dex
	dex
	bpl .c
	pla
	sta.w bseed
	lda.w #1000
	sta.w bframe
	pla
	sta.w rbTeam
	asl a
	clc
	adc.w rbTeam
	sta.w bmy0		; its first skater: 0 / 6
	lda.l RbLevelByte
	and.w #$00FF
	cmp.w #$0002
	bcc .e
	cmp.w #$0005
	bcc .l
.e:	lda.w #$0000
.l:	sta.w blevel
	jsr.w breset
	lda.w #!KEY
	sta.w rbOn
	ply
	plx
	plb
	plp
.x:	rtl

RbLeave:
	lda.l rbOn
	cmp.w #!KEY
	bne .x
	lda.w #$0000
	sta.l rbOn
	sta.l gcont2team
.x:	lda.l gnotdemo		; what stood there: its flags are looked at next
	rtl

; ---- the bot's team as the computer's

RbLinesHome:			; not 0: no line change by a person of this team
	ldx.w #$0000
	bra RbLines
RbLinesAway:
	ldx.w #$0002
RbLines:
	lda.l rbOn
	cmp.w #!KEY
	bne .g
	txa
	cmp.l rbTeam
	bne .g
	lda.w #$0001
	rtl
.g:	lda.l gnewperiod
	rtl

RbPerson:			; Z: pad 2, a person's, or pad 3 has team A (1 or 2)
	cmp.w gcont2team+2
	beq .r
	pha
	lda.l rbOn
	cmp.w #!KEY
	beq .b
	pla
	cmp.w gcont2team
.r:	rtl
.b:	pla			; the bot's own pad doesn't count: A isn't 0, so not Z
	rtl

RbCount:			; people on team Y (0 / 2), the bot not one
	lda.l rbOn
	cmp.w #!KEY
	bne .g
	tya
	cmp.l rbTeam
	bne .g
	lda.w #$0000
	rts
.g:	lda.w gteampads,y
	rts

RbPull:				; carry: a person has the team; A = pucky
	jsr.w RbCount
	cmp.w #$0001
	lda.w gpucky
	rtl

RbReturn:
	sta.w gtmgoalie,y
	jsr.w RbCount
	tax			; (the flags; X is loaded again after)
	rtl

; ---- each game frame, on the SA-1

RbFrame:
	php
	rep #$30
	pha
	phx
	phy
	phb
	pea.w $4040
	plb
	plb
	lda.w rbOn
	cmp.w #!KEY
	bne .off
	lda.w gcont2team
	beq .off		; highlights of other games
	jsr.w RbRun
	tay
	eor.w rbLast		; the pad's words as ReadPads makes them
	sta.w gpadchange+2
	pha
	tya
	sta.w rbLast
	sta.w gJoyPad+2
	and 1,s
	sta.w gpadnew+2
	pla
	tya
	xba
	and.w #$000F
	asl a
	tax
	lda.l RbDirs,x
	sta.w gpaddir+2
.off:	plb
	ply
	plx
	pla
	plp
	jml.l gupdateplayers

RbDirs:				; up 8, down 4, left 2, right 1 -> 0-7, 8 none
	dw 8,2,6,8,4,3,5,4,0,1,7,0,8,2,6,8

RbRun:				; A = its buttons
	lda.w gsflags
	bit.w #$0801		; paused, or a replay
	bne .none
	bit.w #$0100		; a faceoff
	bne .play
	lda.w gclockstop
	beq .play
.none:	lda.w #$0000
	rts
.play:	ldx.w #$001C
.v:	lda.w gXvel,x
	jsr.w .asr4
	sta.w bVX,x
	lda.w gYvel,x
	jsr.w .asr4
	sta.w bVY,x
	dex
	dex
	bpl .v
	lda.w gpuckc
	cmp.w #$0018
	bcc .c
	lda.w #$FFFE
.c:	cmp.w #$8000
	ror a
	sta.w bowner
	ldx.w rbTeam
	lda.w gots,x
	sta.w bots
	stz.w bps
	lda.w gpenshotlive
	beq .1
	inc.w bps
.1:	lda.w gtimestep
	bne .2
	inc a
.2:	cmp.w #$0008
	bcc .3
	lda.w #$0007
.3:	sta.w bticks
	jsr.w RbTrace
	jsr.w bstep
	sta.w rbOut
	inc.w rbCount
	tay
	lda.w bframe		; an easier level presses what it decided some decisions ago
	and.w #$0007
	asl a
	tax
	tya
	sta.w rbLate,x
	lda.w blevel
	asl a
	tay
	txa
	sec
	phx
	tyx
	sbc.l RbLags,x
	plx
	and.w #$000E
	tax
	lda.w rbLate,x
	tay			; up 1 down 2 left 4 right 8 B 16 shoot 32 goalie 128 -> the pad's own bits
	and.w #$000F
	asl a
	tax
	lda.l RbPads,x
	pha
	tya
	lsr #4
	and.w #$000F
	asl a
	tax
	pla
	ora.l RbButtons,x
	sta.w rbPad
	rts
.asr4:	cmp.w #$8000
	ror a
	cmp.w #$8000
	ror a
	cmp.w #$8000
	ror a
	cmp.w #$8000
	ror a
	rts

RbLags:	dw 0,0,16,8,4		; twice the decisions, by level
RbPads:	dw $0000,$0800,$0400,$0C00,$0200,$0A00,$0600,$0E00,$0100,$0900,$0500,$0D00,$0300,$0B00,$0700,$0F00
RbButtons: dw $0000,$8000,$0080,$8080,0,0,0,0,$0040,$8040,$00C0,$80C0,0,0,0,0

RbTrace:			; the check's build only: what the brain is about to see, kept outside its block
if !TRACE
	ldx.w #$001E
.t:	lda.w gXpos,x
	sta.w !TRACE,x
	lda.w gYpos,x
	sta.w !TRACE+$20,x
	lda.w gposition,x
	sta.w !TRACE+$40,x
	lda.w gpflags,x
	sta.w !TRACE+$60,x
	lda.w gattr,x
	sta.w !TRACE+$80,x
	lda.w gfacedir,x
	sta.w !TRACE+$A0,x
	lda.w gshotspd,x
	sta.w !TRACE+$C0,x
	lda.w bVX,x
	sta.w !TRACE+$E0,x
	lda.w bVY,x
	sta.w !TRACE+$100,x
	dex
	dex
	bpl .t
	lda.w gpuckz
	sta.w !TRACE+$120
	lda.w bots
	sta.w !TRACE+$122
	lda.w bps
	sta.w !TRACE+$124
	lda.w bowner
	sta.w !TRACE+$126
	lda.w bticks
	sta.w !TRACE+$128
endif
	rts

RbBrain:
	incbin "brain.bin"
RbEnd:
