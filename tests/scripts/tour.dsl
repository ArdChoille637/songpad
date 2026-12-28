# A walk through every screen, starting from an empty card. It passes if the
# simulator log shows no errors. Run it with: tests/scripts/sim.sh tour
#
# -- a new song: one verse, lines edited through the options popup
enter
text:Northbound  SAVE
enter  enter
enter
text:Take-the-northbound-line  SAVE
1  right*9  5  h
o  down  enter
enter
text:Leave-the-porch-light-on  SAVE
4  right*10  1  s  s
o  down*2  enter  o  down*3  enter  o  down*5  enter  o  down*6  enter
back
# -- a chorus
n  enter
enter
text:Hold-on-hold-on  SAVE
1  right*8  4
back
# -- section options: repeat, move up, change type (6 times = back to chorus), remove
o  down*4  enter  down  o  down*2  enter
o  down  enter  o  down  enter  o  down  enter  o  down  enter  o  down  enter  o  down  enter
down  o  down*5  enter  down  enter
# -- chart: transpose, play-along with its keys
right  enter  right*2  left*2
enter  wait:30  +  -  m  m  up  down  enter
back
# -- tabs: guitar notes, a hammer-on, a second bar, then Play from the options popup
right  enter  enter  enter
down*5  0  right*2  3  h  5  up  right*2  2  right*2  0  n  2  .
back
o  down  enter  wait:40  back  back
# -- drums: hits, a typed hit, an extra row, an accent, rename
n  down*2  enter  enter
enter  right*4  enter  right*4  enter  right*4  enter  down  right*4  enter  x  =  c
back
o  down*2  enter
text:2  SAVE
# -- Song blade: key and tempo in place, stats, add to a new set, export
right  down  enter  right  left  enter
down*2  enter  up*2  enter
down*6  enter  enter
down  enter  enter
text:Friday  SAVE
down  enter  enter
# -- metronome from the song (split beats, ramp), then chord shapes in its key
up*5  enter  s  enter  wait:20  enter  r  enter  wait:20  back
down*2  enter  right  v  enter  +  -  m  s  up  down  back
# -- history: checkpoint, restore
right  enter  enter  down  enter
back
# -- song options on the home blade: duplicate, pin, rename, add to a set
o  down*3  enter
o  down*2  enter
o  down  enter
text:2  SAVE
o  down*4  enter  enter
# -- sets: open, reorder, play through with N and P, play from the blade
right  down  enter
down*2  o  down  enter  n
down  enter  p  n  n  enter  wait:10  enter  back
back
o  down  enter  back
# -- a second set, a song picked into it, then deleted
n
text:Sunday  SAVE
enter  enter  back
o  down*3  enter  down  enter
# -- ideas: add, view, add, delete
right  enter
text:Porch-light-at-dusk  SAVE
down  enter  enter
n
text:Second-idea  SAVE
down  o  down*2  enter  down  enter
# -- tools: chord helper into shapes, tuning notes, metronome
right  enter  right  s  up  +  -  enter  back  back
down*2  enter  right  enter  a  up  o  down  back
down  enter  enter  wait:10  enter  back
# -- settings: every row, the packs screen, what the lock and the encryption are, the
# -- example songs, then About
right  enter  enter  enter
down  enter  enter  enter
down  enter  enter
down  enter  enter
down  enter  enter
down  enter  down  up  back
down  enter  back
down  enter  back
down  enter  wait:10
down  enter  enter
left*4
