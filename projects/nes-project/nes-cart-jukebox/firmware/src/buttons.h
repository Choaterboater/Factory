#pragma once
enum { BTN_NONE = 0, BTN_PREV, BTN_PLAY, BTN_NEXT };
void buttons_init(void);
/* Returns a debounced press event (one per press), or BTN_NONE. Call every ~10 ms. */
int buttons_poll(void);
