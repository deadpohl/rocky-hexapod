// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
/*
 * esp32_hexapod.ino -- REAL-TIME servo controller for the hexapod.
 *
 * Job: receive 18 angles (degrees, relative to neutral, computed by the IK on the Pi)
 * over the USB serial link, and apply them to the servos through 2x PCA9685, in a
 * FIXED rate loop (200 Hz) with smoothing. The microcontroller guarantees the
 * real-time timing (no OS, no GIL): no jitter, whatever the timing of the Pi.
 *
 * Serial protocol (ASCII lines ending with '\n'), 500000 baud:
 *   "S a0 a1 ... a17"  -> 18 target angles (deg), order L1,L2,L3,R1,R2,R3 x (coxa,femur,tibia)
 *                         SENTINEL_DEG (999) on a channel -> that channel stays WITHOUT TORQUE
 *                         (individual relax), the other channels of the same frame move
 *                         normally. Lets the Pi relax PER LEG/CHANNEL.
 *   "C"                -> center everything (all angles = 0)
 *   "R"                -> relax ALL channels (same as "S" with 18x SENTINEL_DEG)
 *   "K i cmin cmid cmax" -> live PWM calibration of one channel (RAM only, see calibrate_pwm_range.py)
 *   "A alpha"          -> live setting of the ALPHA smoothing (RAM only, 0..1; towards 1.0
 *                         means less smoothing and less lag)
 *   "D duration_ms a0 a1 ... a17" -> variant of "S": LINEAR interpolation bounded in
 *                         time instead of the ALPHA smoothing (position + explicit duration,
 *                         like an SSC-32 servo controller: immune to a delay of the Pi
 *                         happening AFTER the command is sent). Receiving "S" or "D"
 *                         switches the mode, so both can be compared (A/B test) without
 *                         reflashing.
 *
 * Required library (Arduino Library Manager): "Adafruit PWM Servo Driver Library"
 */

#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

// Debug prints are off by default: printed for every received line and every
// changed channel, they can BLOCK Serial.print() while the limited TX buffer
// drains (at 500000 baud, several channels changing in the same tick during a
// fast multi-leg swing), right inside the 200 Hz loop, which breaks the
// real-time promise. The per-channel debug block also adds an extra I2C
// transaction. DEBUG_SERIAL=1 to turn them back on (bring-up, one-off diagnosis).
#define DEBUG_SERIAL 0

Adafruit_PWMServoDriver pca0 = Adafruit_PWMServoDriver(0x40);  // L1, L2, L3
Adafruit_PWMServoDriver pca1 = Adafruit_PWMServoDriver(0x41);  // R1, R2, R3

// ---- Mapping & calibration (copied from config.py, SAME ORDER as the IK) ----
// index: 0..2 L1(coxa,femur,tibia) | 3..5 L2 | 6..8 L3 | 9..11 R1 | 12..14 R2 | 15..17 R3
//
// Clean left/right split: PCA 0x40 = L1,L2,L3; PCA 0x41 = R1,R2,R3. An older
// split mixing left and right legs on both boards came with a slight
// unwanted pivot during pure strafe.
const uint8_t  PCA[18] = {0,0,0, 0,0,0, 0,0,0,  1,1,1, 1,1,1, 1,1,1};
const uint8_t  CH [18] = {0,1,2, 4,5,6, 8,9,10, 0,1,2, 4,5,6, 8,9,10};
// CMIN/CMID/CMAX are in RAM so the serial command "K i cmin cmid cmax" can
// adjust them live (RAM only, reflash needed to keep the values).
// See the long comment on CMAX below: uniform per servo model
// (DS3218MG coxa/tibia = 375-196; SER0066 femur = 375-107).
int16_t  CMIN[18]= {179,268,179,  179,268,179,  179,268,179,  179,268,179,  179,268,179,  179,268,179};
int16_t  CMID[18]= {375,375,375, 375,375,375, 375,375,375, 375,375,375, 375,375,375, 375,375,375};
// CMIN/CMAX are UNIFORM PER SERVO MODEL, not per unit.
//
// (CMAX-CMID) and (CMID-CMIN) are NOT stops: they are the degree->signal
// conversion SCALES (see angleToCount below). Setting them from the signal at
// each servo's MECHANICAL STOP (as calibrate_pwm_range.py does) makes the
// firmware take that stop as "the signal at 90 deg". If one stop is at a
// real 60 deg and another at 90 deg, both are written as "90 deg" and the
// scales diverge. Measured differences that way: 62% between the coxas (R1
// turned 62% more than L1 for the SAME commanded angle), 88% between the
// tibias, 19% between the femurs. Effects seen on the robot: trims that
// would not hold (a trim moves the zero, it does not fix a slope), R3 lifting
// higher than L3, slipping while walking (legs not covering the same
// distance), and probably the unwanted pivot during pure strafe.
//
// For IDENTICAL servos the scale is a property of the MODEL -> one
// measurement is enough for all of them; spline mounting differences are
// absorbed by SERVO_TRIM_DEG (config.py), that is its job.
//   DS3218MG (12 coxas+tibias): 195.9 counts/90 deg, measured on L1_tibia.
//                               Changing the servo model without re-measuring
//                               the scale made all 6 legs slip the same way
//                               when the body height changed.
//   SER0066  (6 femurs)       : 107 counts/90 deg, measured on L1_femur.
// (method: diagnostics/diag_measure_scale.py, commanding small steps from
//  the center up to a real quarter turn checked by eye.)
//
// SERVO_TRIM_DEG and SERVO_LIMITS_DEG in config.py are expressed in these
// scales (new_angle = old_angle * old_scale / new_scale when a scale changes),
// so the physical rest position and the real stops stay the same. The two
// files must stay consistent: reflashing without converting config.py (or
// the other way round) would move the whole robot.
int16_t  CMAX[18]= {571,482,571,  571,482,571,  571,482,571,  571,482,571,  571,482,571,  571,482,571};
const bool     CINV[18]= {false,false,false, false,false,false, false,false,false,
                          false,false,false, false,false,false, false,false,false};
// All 18 CINV are false: gait.py already mirrors left/right through base_ang,
// no firmware inversion is needed anywhere. With an inverted coxa, the legs
// moved forward during stance instead of backward.
// WARNING: flipping a CINV moves the real "center" of the servo: retrim and
// re-measure the limits of the affected legs after such a flash.

const int16_t PWM_ABS_MIN = 100, PWM_ABS_MAX = 650;
// Electrical bounds of the signal (counts at 50 Hz). A wider window (20/850)
// was tried and the REST pose itself then looked shifted backwards on
// L1/L2/L3, which the math does not explain (REST+trim gives ~415-450, well
// inside both windows): kept at 100/650.

// Real oscillator of the PCA9685: 25 MHz nominal, but 24-28 MHz depending on the board.
// To calibrate (scope or servo tester: aim for exactly 1500 us at neutral).
// WARNING: changing this value SHIFTS the calibration in counts (CMIN/MID/MAX)
//    -> do it together with a recalibration, or switch to microseconds.
//    25000000 = Adafruit library default = current behavior.
#define OSC_FREQ_HZ 25000000UL

// PWM frequency. 50 Hz = servo standard. 100/200 Hz DIVIDE the quantization step
// (50 Hz -> 4.88 us/step; 200 Hz -> 1.22 us/step, 4x finer).
// The calibration in counts is referenced to 50 Hz: PWM_SCALE (below) rescales it
// to keep the SAME pulse widths (so the same positions) at any frequency.
// Tested: 200 Hz changed NOTHING to the slow stutter (vs 50 Hz) -> the cause is
// NOT the PWM quantization but the mechanical backlash/stick-slip of the servo.
// Hence 50 Hz (servo spec, less heating).
#define PWM_FREQ_HZ 50

// Scaling of the counts (calibration defined at 50 Hz) -> current frequency.
// pulse = count/4096 * (1/freq); to keep the pulse constant: count *= freq/50.
#define PWM_SCALE ((float)PWM_FREQ_HZ / 50.0f)

// ---- State ----
float target[18];          // target angles received from the Pi (or SENTINEL_DEG = relax this channel)
float current[18];         // smoothed angles actually sent (or SENTINEL_DEG = this channel
                            // had no torque at the previous tick: tells that a DIRECT,
                            // unsmoothed catch-up is needed when it resumes)
int   lastCount[18];       // last count written (anti-jitter dead band)
// ALPHA is in RAM so the "A" command can change it (see parseLine): exponential
// smoothing adds lag, so jerky catch-ups; a value towards 1.0 trusts the
// trajectory already smoothed on the Pi. RAM only, NOT kept at power off
// (same as CMIN/CMID/CMAX with "K").
float ALPHA = 0.35f;   // smoothing per tick (0..1), live adjustable with "A <value>"
const uint32_t TICK_US      = 5000;    // 200 Hz
const float    SENTINEL_DEG = 999.0f;  // "this channel stays without torque" (individual relax)

// ---- BOUNDED DURATION interpolation mode ("D" command) ----
// Alternative to the ALPHA smoothing ("S" command): instead of chasing a
// target forever (built-in lag, see ALPHA above), the Pi says HOW LONG to
// take to reach the target (position + explicit duration, interpolated on
// its own during the whole window, immune to any delay of the Pi AFTER the
// command is sent). "S" and "D" coexist; receiving one switches the mode, no
// separate command needed, so both can be compared without reflashing.
bool     useDurationMode = false;
float    interpStart[18];       // start angle of the current window (D mode)
uint32_t interpStartUs   = 0;    // time the last "D" command was received
uint32_t interpDurationUs = 20000; // duration of the current window (us)

int angleToCount(int i, float a) {
  // No +/-90 deg clamp here: the SER0066 femurs (360 deg servos) legitimately
  // go beyond 90 deg (SERVO_LIMITS_DEG in config.py allows up to 111.8 deg),
  // and a clamp here would cut them silently while the Python side believes
  // the command is not saturated. The REAL hardware guard is PWM_ABS_MIN/MAX
  // below (the real electrical bounds of the signal).
  if (CINV[i]) a = -a;
  float pwm = (a >= 0) ? CMID[i] + (a / 90.0f) * (CMAX[i] - CMID[i])
                       : CMID[i] + (a / 90.0f) * (CMID[i] - CMIN[i]);
  if (pwm < PWM_ABS_MIN) pwm = PWM_ABS_MIN;
  if (pwm > PWM_ABS_MAX) pwm = PWM_ABS_MAX;
  return (int)(pwm + 0.5f);
}

inline void writeServo(int i, int count) {
  // count calibrated at 50 Hz -> rescaled to the current frequency (same positions)
  int s = (count == 0) ? 0 : (int)(count * PWM_SCALE + 0.5f);
  if (s > 4095) s = 4095;
  Adafruit_PWMServoDriver &pca = (PCA[i] == 0) ? pca0 : pca1;
  if (s == 0) {
    // setPWM(ch, 0, 0) does NOT always really cut the signal: ON=OFF=0
    // still sends a duty cycle (0%) that some servos (seen on the DS3218MG
    // coxas/tibias, not the SER0066 femurs) take as "still connected, hold
    // the position" instead of "signal lost, relax" (behavior also reported
    // for recent TowerPro servos on the Adafruit PCA9685 forum).
    // setPin(num, 0) sets the dedicated "full off" bit of the PCA9685
    // (LEDn_OFF_H bit 4): it really cuts the output.
    pca.setPin(CH[i], 0, false);
  } else {
    pca.setPWM(CH[i], 0, s);
  }
}

// ---- Serial parsing ----
char buf[320];
int  blen = 0;

void parseLine(char *line) {
  // NO sequencing logic here: only parse and store target[]. Every decision
  // (staging leg by leg, timing, pause for user confirmation, WHICH channels
  // stay relaxed) belongs to the Pi, through the value sent per channel
  // (SENTINEL_DEG = relax this channel, otherwise a normal target angle). The
  // firmware just executes, uniformly, in the 200 Hz loop below: it never
  // makes a choice of its own.
#if DEBUG_SERIAL
  Serial.print("DBG:RX:"); Serial.println(line);
#endif
  if (line[0] == 'S') {
    useDurationMode = false;   // "S" goes back to the ALPHA mode
    char *p = strtok(line + 1, " ");
    int i = 0;
    while (p && i < 18) { target[i++] = atof(p); p = strtok(NULL, " "); }
#if DEBUG_SERIAL
    Serial.print("DBG:target12="); Serial.println(target[12]);
#endif
  } else if (line[0] == 'D') {
    // "D duration_ms a0 a1 ... a17": bounded duration interpolation.
    // Start point = CURRENT position (current[]); a channel still at
    // SENTINEL_DEG (relaxed) starts from the electrical center (0 deg), same
    // convention as resuming from relax in ALPHA mode below.
    useDurationMode = true;
    char *p = strtok(line + 1, " ");
    if (p) {
      float duration_ms = atof(p);
      p = strtok(NULL, " ");
      for (int k = 0; k < 18; k++) {
        interpStart[k] = (current[k] >= SENTINEL_DEG) ? 0.0f : current[k];
      }
      int i = 0;
      while (p && i < 18) { target[i] = atof(p); i++; p = strtok(NULL, " "); }
      interpStartUs = micros();
      interpDurationUs = (uint32_t)(duration_ms * 1000.0f);
      if (interpDurationUs < 1000) interpDurationUs = 1000;  // 1 ms floor
    }
  } else if (line[0] == 'R') {
    for (int i = 0; i < 18; i++) target[i] = SENTINEL_DEG;
  } else if (line[0] == 'C') {
    for (int i = 0; i < 18; i++) target[i] = 0.0f;
  } else if (line[0] == 'K') {
    // "K i cmin cmid cmax": live PWM calibration (RAM only, NOT kept at
    // power off), see calibrate_pwm_range.py.
    char *p = strtok(line + 1, " ");
    if (p) {
      int i = atoi(p);
      p = strtok(NULL, " ");
      int cmin = p ? atoi(p) : -1;
      p = strtok(NULL, " ");
      int cmid = p ? atoi(p) : -1;
      p = strtok(NULL, " ");
      int cmax = p ? atoi(p) : -1;
      if (i >= 0 && i < 18 && cmin >= 0 && cmid >= 0 && cmax >= 0) {
        CMIN[i] = cmin; CMID[i] = cmid; CMAX[i] = cmax;
        lastCount[i] = -1;   // forces the rewrite even if the computed count did not change
        Serial.print("DBG:K_OK i="); Serial.print(i);
        Serial.print(" cmin="); Serial.print(CMIN[i]);
        Serial.print(" cmid="); Serial.print(CMID[i]);
        Serial.print(" cmax="); Serial.println(CMAX[i]);
      } else {
        Serial.println("DBG:K_ERR");
      }
    }
  } else if (line[0] == 'A') {
    // "A alpha": live setting of the ALPHA smoothing (RAM only, NOT kept at
    // power off, like "K"). Raising ALPHA towards 1.0 trusts the trajectory
    // already smoothed on the Pi (quintic, see gait.py) instead of smoothing
    // it again here. A value outside 0..1 is ignored (ALPHA unchanged).
    char *p = strtok(line + 1, " ");
    if (p) {
      float a = atof(p);
      if (a >= 0.0f && a <= 1.0f) {
        ALPHA = a;
        Serial.print("DBG:ALPHA_OK "); Serial.println(ALPHA, 3);
      } else {
        Serial.println("DBG:ALPHA_ERR");
      }
    }
  }
}

void setup() {
  Serial.begin(500000);
  Wire.begin();              // ESP32: SDA=GPIO21, SCL=GPIO22 by default
  // I2C at 400 kHz: at 100 kHz, one full pass over the 18 servos (2x PCA9685)
  // takes ~10 ms for a tick budget of TICK_US=5000 (5 ms), far over budget.
  Wire.setClock(400000);
  pca0.begin(); pca0.setOscillatorFrequency(OSC_FREQ_HZ); pca0.setPWMFreq(PWM_FREQ_HZ);
  pca1.begin(); pca1.setOscillatorFrequency(OSC_FREQ_HZ); pca1.setPWMFreq(PWM_FREQ_HZ);
  Serial.println("DBG:SETUP_OK");
  // NO automatic movement at power-up: the firmware stays RELAXED (no torque)
  // until the first command from the Pi. The startup sequence (relax ->
  // ground -> stand up) is driven entirely by the Pi
  // (startup.py::boot_sequence): the firmware only executes, it never
  // decides (see the note in parseLine()).
  for (int i = 0; i < 18; i++) {
    target[i] = SENTINEL_DEG;
    current[i] = SENTINEL_DEG;
    interpStart[i] = SENTINEL_DEG;
    lastCount[i] = 0;
    writeServo(i, 0);
  }
}

uint32_t lastTick = 0;
// Tick overrun counter + periodic report (throttled like the other DBG
// prints, never every tick: see DEBUG_SERIAL at the top of the file about
// Serial.print() blocking the 200 Hz loop).
uint32_t tickOverflowCount = 0;
uint32_t lastOverflowReportUs = 0;
const uint32_t OVERFLOW_REPORT_PERIOD_US = 5000000;  // 5s

void loop() {
  // 1) Serial input (non-blocking)
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { buf[blen] = 0; parseLine(buf); blen = 0; }
    else if (blen < (int)sizeof(buf) - 1) buf[blen++] = c;
  }

  // 2) FIXED rate control loop (200 Hz)
  uint32_t now = micros();
  if (now - lastTick >= TICK_US) {
    // lastTick = now (not lastTick += TICK_US): with +=, any tick over budget
    // was followed by a BURST of immediate loops (one per TICK_US of
    // accumulated delay, each doing a full I2C pass over 18 servos). With =,
    // a late tick stays one late tick, never a cascade of catch-ups.
    if (now - lastTick > TICK_US) tickOverflowCount++;
    lastTick = now;
    for (int i = 0; i < 18; i++) {
      if (target[i] >= SENTINEL_DEG) {
        // Individual relax of THIS channel: no torque, whatever the state of
        // the 17 others. current[i] stays at SENTINEL_DEG, as a marker of
        // "real position unknown" for the next real angle received here.
        if (lastCount[i] != 0) { writeServo(i, 0); lastCount[i] = 0; }
        current[i] = SENTINEL_DEG;
        continue;
      }
      if (current[i] >= SENTINEL_DEG) {
        // This channel just left relax: real physical position unknown.
        // Start from the electrical center and let the NORMAL smoothing
        // (below) bring current[] to the target PROGRESSIVELY. An instant full
        // jump to target[i] failed intermittently in tests (L3 femur, ~26 deg
        // jump: the servo did not react), while the same move in STEPS through
        // the normal smoothing always worked. Probable cause: instant peak
        // torque demand instead of a ramp.
        current[i] = 0.0f;
      }
      if (useDurationMode) {
        // "D" mode: LINEAR interpolation bounded in time, independent of the
        // previous current[i]: no built-in lag (unlike ALPHA below), immune to
        // any delay of the Pi AFTER this command was sent (the window ends
        // and HOLDS on target[i], it never catches up abruptly).
        float t = (float)((int32_t)(now - interpStartUs)) / (float)interpDurationUs;
        if (t > 1.0f) t = 1.0f;
        if (t < 0.0f) t = 0.0f;
        current[i] = interpStart[i] + (target[i] - interpStart[i]) * t;
      } else {
        current[i] += (target[i] - current[i]) * ALPHA;   // smoothing -> continuous motion
      }
      int c = angleToCount(i, current[i]);
      if (c != lastCount[i]) {        // dead band: only write when the count changes
        writeServo(i, c);
        lastCount[i] = c;
#if DEBUG_SERIAL
        // This I2C transaction is ONLY for debugging (checks the ACK),
        // REDUNDANT with the real write already done by writeServo() above.
        // Costs one extra I2C transaction AND serial print per changed
        // channel, EVERY tick: off by default (see DEBUG_SERIAL).
        Serial.print("DBG:write i="); Serial.print(i); Serial.print(" count="); Serial.print(c); Serial.print(" PCA="); Serial.print(PCA[i]); Serial.print(" CH="); Serial.println(CH[i]);
        uint8_t addr = (PCA[i] == 0) ? 0x40 : 0x41;
        Wire.beginTransmission(addr);
        byte i2cErr = Wire.endTransmission();
        Serial.print("DBG:i2c_err="); Serial.println(i2cErr);  // 0=OK, 2=address NACK (no answer), 4/5=other/timeout
#endif
      }
    }
  }

  // Periodic report of the overrun counter (throttled to 5 s, never per
  // tick, see tickOverflowCount above).
  if (now - lastOverflowReportUs >= OVERFLOW_REPORT_PERIOD_US) {
    Serial.print("DBG:tick_overflow="); Serial.println(tickOverflowCount);
    tickOverflowCount = 0;
    lastOverflowReportUs = now;
  }
}
