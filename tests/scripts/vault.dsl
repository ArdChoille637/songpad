# The encryption: the example songs, Settings > Encrypt the card, a passphrase typed
# twice, every file sealed. Then a check of all files, the lock's page that now points
# here, and the encryption turned off again with the passphrase.
# Run it with: tests/scripts/sim.sh vault
# (tests/scripts/sim.sh vault2 starts on the encrypted card that this one can leave.)
#
# -- the example songs, then Settings > Encrypt the card: what it does
right*4  down*8  enter  wait:10
up  enter  wait:4
# -- a passphrase that is too short, then one typed twice
enter  text:short  SAVE  wait:4
enter  text:tapedeckfourtrack  SAVE  wait:4
text:tapedeckfourtrack  SAVE  wait:200
# -- "The card is encrypted": back in Settings the row says On. Open a song
enter  wait:4
left*4  down  enter  down  enter  back  back
# -- Settings > Encrypt the card again: check the files
right*4  enter  wait:4
c  wait:120  enter  wait:4
# -- turn it off: a wrong passphrase, then the right one
enter  o  text:notthisone  SAVE  wait:120
o  text:tapedeckfourtrack  SAVE  wait:200
enter  wait:10
