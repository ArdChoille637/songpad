# Example songs and the instrument sounds, starting from an empty card.
# Run it with: tests/scripts/sim.sh sound
#
# -- Settings: add the example songs, twice (the second time adds nothing)
right*4  down*5  enter  wait:10  enter  wait:10
left*4
# -- Amazing Grace: hear a chord in the lyrics, chart with play-along
down  enter
down  enter  h  wait:10  right*10  h  back
right  enter  enter  wait:20  enter  back
# -- its melody tab, played from the options popup; Back stops it, Back again leaves
right  down  o  down  enter  wait:60  back  back
back
# -- Drunken Sailor: the drum tab
down*2  enter  right*2  down  o  down  enter  wait:60  back  back
back
# -- chord shapes: strum, another voicing, with a capo, the next chord
right*3  down  enter  enter  v  enter  +  enter  right  enter  back
# -- instrument sounds off (plain tones), strum, and on again
right  down*4  enter  left  enter  enter  back  right  enter
