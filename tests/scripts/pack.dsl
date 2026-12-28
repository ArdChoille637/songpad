# Song packs: a song written to a pack (which makes the song key), and opened again.
# Run it with: tests/scripts/sim.sh pack
#
# -- the example songs, then Wayfaring Stranger's Song blade
right*4  down*8  enter  wait:10
left*4
up  enter
right*3  down*11  enter
# -- Export > Song pack. No key yet: make one. The key is shown, Enter goes back
down  enter  enter  wait:30
enter
# -- once more: encrypted without a question now
enter  down  enter  wait:30
# -- Settings > Packs + backup (two rows above the example songs): show the key, then
#    open the pack: the song is added a second time
back  right*4  up*3  enter
down*2  enter  enter  wait:4  enter
up*2  enter  wait:4  enter  wait:40
