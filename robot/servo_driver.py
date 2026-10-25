# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
servo_driver.py -- PCA9685 driver + angle to PWM conversion.
current_pwm is stored as float to avoid smoothing truncation error buildup.
"""

try:
    import board
    import busio
    from adafruit_pca9685 import PCA9685
    HAS_HARDWARE = True
except ImportError:
    print("Warning: hardware libs not available (simulation mode)")
    HAS_HARDWARE = False

from config import (
    SERVO_MAP, SERVO_CALIBRATION, PCA9685_ADDRESSES, PCA9685_FREQUENCY,
    SERVO_SMOOTHING_FACTOR, SERVO_PWM_MIN_ABSOLUTE, SERVO_PWM_MAX_ABSOLUTE,
)


class ServoDriver:

    def __init__(self, mock=False):
        self.mock = mock or not HAS_HARDWARE
        self.pcas = []
        # Float to avoid truncation error buildup
        self.current_pwm = {}

        if not self.mock:
            i2c = busio.I2C(board.SCL, board.SDA)
            for addr in PCA9685_ADDRESSES:
                pca = PCA9685(i2c, address=addr)
                pca.frequency = PCA9685_FREQUENCY
                self.pcas.append(pca)
                print(f"[OK] PCA9685 initialized at 0x{addr:02X}")
        else:
            print("[MOCK] Servo driver in simulation mode")

        for name, cal in SERVO_CALIBRATION.items():
            self.current_pwm[name] = float(cal["mid"])

    def angle_to_pwm(self, servo_name, angle_deg):
        cal = SERVO_CALIBRATION[servo_name]
        if cal["inverted"]:
            angle_deg = -angle_deg
        angle_deg = max(-90, min(90, angle_deg))
        mid = cal["mid"]
        if angle_deg >= 0:
            pwm = mid + (angle_deg / 90.0) * (cal["max"] - mid)
        else:
            pwm = mid + (angle_deg / 90.0) * (mid - cal["min"])
        return max(SERVO_PWM_MIN_ABSOLUTE, min(SERVO_PWM_MAX_ABSOLUTE, int(pwm)))

    def set_servo_pwm_raw(self, servo_name, pwm):
        """pwm can be float, converted to int only here."""
        pwm_int = int(round(pwm))
        if self.mock:
            self.current_pwm[servo_name] = float(pwm)
            return
        pca_index, channel = SERVO_MAP[servo_name]
        self.pcas[pca_index].channels[channel].duty_cycle = pwm_int * 16
        self.current_pwm[servo_name] = float(pwm)  # keep float for smoothing

    def set_servo_angle(self, servo_name, angle_deg, smooth=True):
        target_pwm = float(self.angle_to_pwm(servo_name, angle_deg))
        if smooth:
            current = self.current_pwm.get(servo_name, target_pwm)
            new_pwm = current + (target_pwm - current) * SERVO_SMOOTHING_FACTOR
            self.set_servo_pwm_raw(servo_name, new_pwm)
        else:
            self.set_servo_pwm_raw(servo_name, target_pwm)

    def set_leg_angles(self, leg_label, coxa_deg, femur_deg, tibia_deg, smooth=True):
        self.set_servo_angle(f"{leg_label}_coxa",  coxa_deg,  smooth)
        self.set_servo_angle(f"{leg_label}_femur", femur_deg, smooth)
        self.set_servo_angle(f"{leg_label}_tibia", tibia_deg, smooth)

    def rest_position(self):
        for name, cal in SERVO_CALIBRATION.items():
            self.set_servo_pwm_raw(name, cal["mid"])

    def relax(self):
        if self.mock:
            return
        for name, (pca_index, channel) in SERVO_MAP.items():
            self.pcas[pca_index].channels[channel].duty_cycle = 0
