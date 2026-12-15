# scrcpy-installer integration
Source: https://github.com/zonaro/scrcpy-installer
Reviewed revision: 32dec830696722af415f266546a86213b920527e (main, 2026-12-15)
Original installer: install.sh
License: MIT (as documented in upstream README.md)
Integration: embedded copy with one fail-closed safety change:
if the official SHA256SUMS.txt cannot be downloaded, installation aborts.
All other behavior is preserved. Only called with --no-deps and a user-local --prefix.
Update this vendored file deliberately from a reviewed upstream revision.
