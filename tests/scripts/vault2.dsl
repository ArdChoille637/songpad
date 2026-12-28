# An encrypted card (the example songs, sealed on a computer with tools/vault.py):
# SongPad asks for the passphrase. A wrong one, the right one, a song opened and a
# line added, and Settings, where the row says On.
# Run it with: tests/scripts/sim.sh vault2
#
# -- "The card is encrypted": no key leads past it. A wrong passphrase
right  down  n  wait:4
enter  text:notthisone  SAVE  wait:120
# -- the right one: the songs are there
enter  text:tapedeckfourtrack  SAVE  wait:160
# -- Amazing Grace: a new line in its first section, saved sealed
down  enter  wait:4
down  enter  wait:4
enter  text:behindthepassphrase  SAVE  wait:4
back  back  wait:10
# -- Settings > Encrypt the card: it is on
right*4  down*7  enter  wait:8
