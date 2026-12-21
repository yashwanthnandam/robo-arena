// Runs brain.h on a computer: reads one line of N_KEYS numbers a tick, prints "left right" a tick.
// Used by the tests to check that the chip's brain answers like the arena's.
#include <stdio.h>
#include "robot.h"
#include "brain.h"

int main() {
  Brain b;
  Seen s;
  for (;;) {
    for (int i = 0; i < N_KEYS; i++)
      if (scanf("%f", &s.v[i]) != 1) return 0;
    float l, r;
    b.act(s, l, r);
    printf("%.4f %.4f %d\n", l, r, b.weapon ? 1 : 0);
  }
}
