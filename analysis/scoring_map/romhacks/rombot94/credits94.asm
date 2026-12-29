;	ROM Bot: its pages of the title screen's credits, right after the copyright page and before the game's own.
;	Hook: title94.asm's movea.l #CreditsPages,a1 (the same size), the loop's start named RomBotTitleLoop.
;	Not part of the bot: a build of the match viewer's own only, not for a patch to somebody else's ROM.

RomBotCredits
	movea.l	#RomBotPages,a1
.page	jsr	(CreditsPrintRow).l
	adda.w	(a1),a1
	moveq	#$27,d4						;up a line every 2 frames, as the game's own
.up	jsr	(CreditsWait).l					;(Start leaves the title from here too)
	jsr	(CreditsWait).l
	addq.w	#1,(Vscroll).w
	dbf	d4,.up
	moveq	#$78,d4
.hold	jsr	(CreditsWait).l
	dbf	d4,.hold
	tst.w	2(a1)
	bpl.s	.page
	movea.l	#CreditsPages,a1
	jmp	(RomBotTitleLoop).l

RomBotPages
	String	'ROM Bot 4.2'
	String	'NHL94 Match Viewer'
	String	CC_PageEnd

	String	'Built on the NHL 94'
	String	'disassembly by'
	String	'Abdul Ahmad'
	String	CC_PageEnd

	String	'Disassembly support'
	String	'chaos   StaticEck'
	String	'McMarkis   Drezz'
	String	CC_PageEnd

	String	'Expert moves by'
	String	'angryjay93'
	String	CC_PageEnd

	String	'Special Thanks to'
	String	'smozoma'
	String	'kingraph'
	String	CC_PageEnd

	String	CC_PageEnd
	even
