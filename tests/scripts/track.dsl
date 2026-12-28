# The Track screen: a WAV from the card, its beats, and lyrics that scroll with it.
# sim.sh puts a small drum track into /music of the simulated card first.
# Run it with: tests/scripts/sim.sh track
#
# -- the example songs, then Wayfaring Stranger's Song blade
right*4  down*5  enter  wait:10
left*4
up  enter
right*3  down*7  enter  wait:10
# -- /music: pick the file, listen accurately
down  enter  enter  wait:150
# -- move through the bars, put the lyrics at bar 2, play, stop
right*2  b  wait:4
enter  wait:120  enter
# -- tap three lines, move beat 1, the options, quick listening
t  wait:30  t  wait:30  t  wait:30  t  enter  wait:4
m*4
o  down*2  enter
o  up*2  enter  wait:150
enter  wait:60
