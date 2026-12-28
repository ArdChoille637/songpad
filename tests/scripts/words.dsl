# Rhymes, similar words and themes, starting from an empty card.
# Run it with: tests/scripts/sim.sh words
#
# -- the word finder on the Tools blade: type a word, rhymes, similar words, follow one
right*3  down*4  enter
w  wait:4
text:river  SAVE
down*3  right  left  t  down  enter  r  back
left*3
# -- the example songs, then the Truck-song way of working: a new song
right*4  down*6  enter  wait:10
left*4
# -- Wayfaring Stranger: its themes, read behind the progress bar, then read again
up  enter
right*3  up  enter  wait:120  r  wait:120  back
# -- a new line in its verse gets a rhyme that fits, then a similar word at the cursor
left*3  down  enter
down*3  n  r  wait:20  down*2  p  p  enter
t  wait:10  down  enter
# -- the same through the options popup, stopped with Back
o  up*2  enter  wait:10  back
back
back
