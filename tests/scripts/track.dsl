# The Track screen: a WAV from the card, its beats, and lyrics that scroll with it.
# sim.sh puts a small, quiet drum track with two tempo marks into /music of the
# simulated card first. Run it with: tests/scripts/sim.sh track
#
# -- the example songs, then Wayfaring Stranger's Song blade
right*4  down*7  enter  wait:10
left*4
up  enter
right*3  down*7  enter  wait:10
# -- /music: pick the file, listen accurately; the quiet track gets a louder copy
down  enter  enter  wait:200
# -- move through the bars, put the lyrics at bar 3, play (the copy), stop
right*2  b  wait:4
enter  wait:60  enter
# -- tap three lines, move beat 1
t  wait:30  t  wait:30  t  wait:30  t  enter  wait:4
m*2
# -- the options: two bars per line; 3 beats in a bar from here; half tempo and back
o  enter
o  down  enter  enter  down  enter
o  down*3  enter
o  down*2  enter
# -- play the file itself, then a louder copy after all
o  up*2  enter
o  up*2  enter  wait:60
# -- listen again, quick (its copy has one channel), and play
o  up*4  enter  wait:200
enter  wait:40
