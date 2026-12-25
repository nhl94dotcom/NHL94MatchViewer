; The SNES ROM bot's goals to follow (snes_rom_bot_plays.py): the search for the recorded moment most like this one, as Library.find does it.
; Three pieces of their own, each inside one bank, at any address: !PIECE1 and !PIECE2 the rows' measures, !PIECE3 this code. Its own tables
; are read through the data bank, set to the piece's own. snes_rom_bot_build.py writes the names in front (nn...: the brain's variables)
; and the .bin files.

org !PIECE1
RbPiece1:
RbCol0:	incbin "col0.bin"
RbCol1:	incbin "col1.bin"
RbCol2:	incbin "col2.bin"
RbFirst: incbin "first.bin"			; each list's first row from each distance out on: 129 words a list
RbPiece1End:

org !PIECE2
RbPiece2:
RbCol3:	incbin "col3.bin"
RbCol4:	incbin "col4.bin"
RbCol5:	incbin "col5.bin"
RbPresses: incbin "presses.bin"
RbSeq:	incbin "seq.bin"
RbPiece2End:

org !PIECE3
RbPiece3:
	brl RbFind				; A: go on from nn_at (0: begin), Y: this decision's list -> A: 1 found, nn_at and nn_pad set
	brl RbBegin				; nn_seq: where the presses of nn_at's goal are
	brl RbNext				; A: the next of them
RbHeld:	incbin "pads.bin"
RbAfter: incbin "next.bin"
RbSquares: incbin "squares.bin"
RbOwn:	incbin "own.bin"
RbReach: incbin "reach.bin"

macro add(q, fail)				; one measure's share onto the sum, given up at the limit. 1,s the sum, 2,s the limit, 3-8,s ours, 9,s the end
	sec
	sbc <q>,s
	bcs ?p
	eor.b #$FF
	inc a
?p:	cmp.b #27
	bcs <fail>
	tay
	lda.w RbSquares,y
	clc
	adc 1,s
	bcs <fail>
	cmp 2,s
	bcs <fail>
	sta 1,s
endmacro

macro first(fail)
	sec
	sbc 3,s
	bcs ?p
	eor.b #$FF
	inc a
?p:	cmp.b #27
	bcs <fail>
	tay
	lda.w RbSquares,y
	cmp 2,s
	bcs <fail>
	sta 1,s
endmacro

macro scan(k)					; list nn_n: from ours less the reach out to ours and the reach
	rep #$20
	lda.l nn_n
	xba
	clc
	adc.l nn_n
	adc.l nn_n
	sta.l nn_c				; 258 a list
	lda.w #$0000
	sep #$20
	lda 2,s
	tay
	lda.w RbReach,y
	clc
	adc 3,s
	cmp.b #128
	bcc .hi<k>
	lda.b #128
.hi<k>:	sta 9,s
	lda 3,s
	sec
	sbc.w RbReach,y
	bcs .lo<k>
	lda.b #0
.lo<k>:	rep #$20
	asl a
	adc.l nn_c
	tax
	lda.l RbFirst,x
	tax
	lda.w #$0000
	sep #$20
.top<k>:
	lda.l RbCol0,x
	cmp 9,s
	bcs .out<k>
	%first(.next<k>)
	lda.l RbCol1,x
	%add(4, .next<k>)
	lda.l RbCol2,x
	%add(5, .next<k>)
	bra .more<k>
.next<k>:
	inx
	bra .top<k>
.out<k>:
	jmp.w .done<k>
.more<k>:
	lda.l RbCol3,x
	%add(6, .next<k>)
	lda.l RbCol4,x
	%add(7, .next<k>)
	lda.l RbCol5,x
	%add(8, .next<k>)
	lda 1,s					; the best so far: the limit from here on
	sta 2,s
	rep #$20
	txa
	sta.l nn_b
	lda.w #$0000
	sep #$20
	jmp.w .next<k>
.done<k>:
endmacro

RbFind:
	phb
	phk					; the data bank: this piece's
	plb
	tax
	tya
	sta.l nn_n
	lda.w #$FFFF
	sta.l nn_b
	lda.w #$0000				; (the high byte stays 0: it is Y's)
	sep #$20
	pha					; 9 the end
	lda.l nn_q5
	pha
	lda.l nn_q4
	pha
	lda.l nn_q3
	pha
	lda.l nn_q2
	pha
	lda.l nn_q1
	pha
	lda.l nn_q0
	pha
	txy
	bne .on
	lda.b #!START
	pha
	pha
	jmp.w .lists
.on:	lda.b #!DROP
	pha
	pha
	rep #$20				; the frames after the one followed
	lda.l nn_at
	tax
	lda.w #!AHEAD
	sta.l nn_c
	lda.w #$0000
	sep #$20
.o:	rep #$20
	txa
	asl a
	tax
	lda.w RbAfter,x
	tax
	lda.w #$0000
	sep #$20
	lda.l RbCol0,x
	%first(.n)
	lda.l RbCol1,x
	%add(4, .n)
	lda.l RbCol2,x
	%add(5, .n)
	bra .o2
.n:	lda.w RbHeld,x
	bmi .od2				; that was the goal's last
	lda.l nn_c
	dec a
	sta.l nn_c
	beq .od2
	jmp.w .o
.od2:	jmp.w .od
.o2:	lda.l RbCol3,x
	%add(6, .n)
	lda.l RbCol4,x
	%add(7, .n)
	lda.l RbCol5,x
	%add(8, .n)
	lda.w RbHeld,x
	bpl .y
	lda 1,s
	cmp.b #!FIRE
	bcs .n
.y:	lda 1,s
	sta 2,s
	rep #$20
	txa
	sta.l nn_b
	lda.w #$0000
	sep #$20
	jmp.w .n
.od:	lda.l nn_b+1
	bmi .lists
	lda 2,s
	tay
	lda.w RbOwn,y				; what another goal's frame must be under
	sta 2,s
.lists:	lda 2,s
	bne .go
	jmp.w .end
.go:	%scan(1)
	lda 2,s
	cmp.b #!FIRE
	bcc .f
	lda.b #!FIRE
	sta 2,s
.f:	lda 2,s
	bne .go2
	jmp.w .end
.go2:
	rep #$20
	lda.w #!SLICES				; the goals' last frames
	sta.l nn_n
	sep #$20
	%scan(2)
.end:	rep #$20
	tsc
	clc
	adc.w #$0009
	tcs
	lda.l nn_b
	bmi .no
	sta.l nn_at
	tax
	lda.w RbHeld,x
	and.w #$00FF
	sta.l nn_pad
	plb
	lda.w #$0001
	rtl
.no:	plb
	lda.w #$0000
	rtl

RbBegin:
	lda.l nn_at
	sec
	sbc.w #!LASTS
	asl a
	tax
	lda.l RbSeq,x
	sta.l nn_seq
	rtl

RbNext:
	lda.l nn_seq
	tax
	inc a
	sta.l nn_seq
	lda.l RbPresses,x
	and.w #$00FF
	rtl
RbPiece3End:
