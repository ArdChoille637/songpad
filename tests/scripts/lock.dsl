# The lock: SongPad starts locked. A wrong code, the right one, the lock turned off
# with the next code, and the first pages of turning it on again.
# Run it with: tests/scripts/sim.sh lock   (it puts a lock on the card first)
#
# -- locked: a wrong code, then the code an authenticator app shows now
1  2  3  4  5  6  wait:4
code:0  wait:20
# -- Settings > Lock: it is on. The next code turns it off
right*4  down*6  enter
code:1  wait:4
# -- Lock again: what it is, then the key for the app as a QR code
enter  enter  wait:8
