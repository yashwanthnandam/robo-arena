// A robot's brain, the same as in the arena (brain.py and net.py), in plain C++ with no Arduino parts.
// robot.h, made by `arena export`, holds this robot's rules or trained weights. Include robot.h first.
// The same file runs on the ESP32 and in a test on a computer, so the two can be checked against each other.
#pragma once
#include <math.h>

// What the brain reads, by the K_ numbers in robot.h.
struct Seen { float v[N_KEYS]; };

static inline float clean(float a) {   // inside -1..1 and rounded to 0.01, like net.clean
  a = a < -1 ? -1 : a > 1 ? 1 : a;
  return roundf(a * 100.0f) / 100.0f + 0.0f;
}

#ifdef MODEL_BRAIN
struct Brain {
  float seen[LOOKS][N_READINGS] = {};
  float did[3] = {0, 0, 0};
  float x[MAX_WIDTH], y[MAX_WIDTH];
  int wait_ms = 0;
  bool weapon = false;

  void look(const Seen& s) {
    float now[N_READINGS];
    int k = 0;
    for (int i = 0; i < N_SENSORS; i++) {
      const SensorKeys& n = SENSOR_KEYS[i];
      float recent = expf(-s.v[n.ago] / 500.0f);
      if (n.kind == DISTANCE) {
        float mm = s.v[n.mm] < RANGE_MM ? s.v[n.mm] : RANGE_MM;
        now[k++] = s.v[n.sees]; now[k++] = 1 - mm / RANGE_MM; now[k++] = recent;
      } else {
        now[k++] = s.v[n.white]; now[k++] = recent;
      }
    }
    now[k++] = s.v[K_HEALTH] / 100; now[k++] = s.v[K_FLIPPED];
    now[k++] = fminf(s.v[K_STILL], 3000) / 3000; now[k++] = fminf(s.v[K_QUIET], 5000) / 5000;
    now[k++] = s.v[K_TIME] / ROUND_MS;
#ifdef K_WEAPON_READY
    now[k++] = s.v[K_WEAPON_READY];
#endif
    for (int l = LOOKS - 1; l > 0; l--)
      for (int j = 0; j < N_READINGS; j++) seen[l][j] = seen[l - 1][j];   // newest first
    for (int j = 0; j < N_READINGS; j++) seen[0][j] = now[j];
    int n = 0;
    for (int l = 0; l < LOOKS; l++)
      for (int j = 0; j < N_READINGS; j++) x[n++] = seen[l][j];
    for (int j = 0; j < 3; j++) x[n++] = did[j];
  }

  void answer() {   // layer by layer: matrix (outputs x inputs, row by row), then biases; tanh between
    const float* w = WEIGHTS;
    float* in = x; float* out = y;
    for (int l = 0; l < N_LAYERS; l++) {
      int a = SIZES[l], b = SIZES[l + 1];
      for (int o = 0; o < b; o++) {
        float sum = 0;
        for (int i = 0; i < a; i++) sum += w[o * a + i] * in[i];
        out[o] = sum + w[a * b + o];
      }
      w += a * b + b;
      if (l < N_LAYERS - 1) {
        for (int o = 0; o < b; o++) out[o] = tanhf(out[o]);
        float* t = in; in = out; out = t;
      } else {
        for (int o = 0; o < 3; o++) did[o] = clean(out[o]);
      }
    }
  }

  // Every tick: left and right from -1 to 1.
  void act(const Seen& s, float& left, float& right) {
    if (wait_ms <= 0) { look(s); answer(); wait_ms = EVERY_MS; }
    wait_ms -= TICK_MS;
    left = did[0]; right = did[1]; weapon = did[2] > 0;
  }
};

#else   // a rule brain: read top to bottom, the first match wins, steps play out in order

struct Brain {
  int at = -1, step = 0, left_ms = 0, step_ms = 0;
  bool weapon = false;

  static bool holds(const Cond& c, const Seen& s) {
    float a = s.v[c.key];
    return c.op == '<' ? a < c.value : c.op == '>' ? a > c.value : a == c.value;
  }
  static int ms(const Step& p) { return p.ms > 0 ? p.ms : TICK_MS; }

  void act(const Seen& s, float& left, float& right) {
    int busy = left_ms > 0 ? at : N_RULES;
    for (int i = 0; i < busy; i++) {
      const Rule& r = RULES[i];
      bool all = true;
      for (int c = 0; c < r.n_conds && all; c++) all = holds(CONDS[r.first_cond + c], s);
      if (all) {
        at = i; step = 0; left_ms = 0;
        for (int p = 0; p < r.n_steps; p++) left_ms += ms(STEPS[r.first_step + p]);
        step_ms = ms(STEPS[r.first_step]);
        break;
      }
    }
    const Rule& r = RULES[at];
    while (step_ms <= 0 && step < r.n_steps - 1) { step++; step_ms += ms(STEPS[r.first_step + step]); }
    const Step& p = STEPS[r.first_step + step];
    step_ms -= TICK_MS; left_ms -= TICK_MS;
    weapon = p.weapon;
    left = p.left; right = p.right;
  }
};
#endif
