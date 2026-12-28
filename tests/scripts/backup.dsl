# A backup of everything, shown as QR codes for a phone.
# Run it with: tests/scripts/sim.sh backup
#
# -- the example songs, then Settings > Packs + backup > Back up everything
right*4  down*8  enter  wait:10
up*3  enter
down  enter  wait:60
# -- "Backup written": show it as QR codes. The first page, then the first two codes
enter  wait:4
enter  wait:12
enter  wait:12
# -- back one, the first page again, smaller squares (fewer codes), and its first code
left  wait:12
back  s  enter  wait:20
# -- and the largest squares (the most codes)
back  s  enter  wait:12
