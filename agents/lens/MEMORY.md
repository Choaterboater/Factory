# Lens memory

## Pinned

## Lessons
- 2026-12-11: Copy the core's call setup in host tools (zeroed RAM, only the song register set, the $2002 toggle, the return-address trap) so the tool's verification behaves the same as `nesjb_render`.
- 2026-12-11: Picking play from "routines that enclose every sound write in a frame", then the deepest, worked better than simple call counting. It ignores both the per-frame update routine and per-channel helpers.
- 2026-12-11: A sweep can't find where a song table ends, so use the song numbers the game itself passed as `tracks` and treat sweep results only as a prompt to listen.
