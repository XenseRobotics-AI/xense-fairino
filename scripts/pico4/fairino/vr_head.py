"""Right-stick head yaw, independent of Cartesian arm targets."""
import math

from rd53 import HEAD_LIMIT_RAD

DEADBAND = .2
SPEED_DEG_S = 10.
INPUT_TIMEOUT = .2


class HeadStick:
    def __init__(self):
        self.reset()

    def reset(self):
        self.armed = False
        self.last_stamp = None
        self.command = None

    def update(self, frame, active, now):
        if not active or frame is None:
            self.reset()
            return None
        for sample in frame.get('samples') or [frame]:
            stamp = sample.get('received_monotonic')
            right = sample['right']
            axis = right.get('axis_y')
            if (not right.get('joystick_available') or right.get('axis_click')
                    or type(stamp) not in (int, float) or not 0. <= now-stamp <= INPUT_TIMEOUT
                    or type(axis) not in (int, float) or not -1. <= axis <= 1.):
                self.reset()
                continue
            if self.last_stamp is not None:
                if stamp == self.last_stamp:
                    continue
                if not 0. < stamp-self.last_stamp <= INPUT_TIMEOUT:
                    self.reset()
            self.last_stamp = stamp
            if abs(axis) <= DEADBAND:
                self.armed = True
                self.command = None
            elif self.armed:
                self.command = dict(axis=axis, sample=stamp)
        return self.command


def validate_head(command):
    if not isinstance(command, dict):
        raise ValueError('J15 摇杆指令格式无效')
    axis, sample = command.get('axis'), command.get('sample')
    if (type(axis) not in (int, float) or not DEADBAND < abs(axis) <= 1.
            or type(sample) not in (int, float) or not math.isfinite(sample) or sample < 0.):
        raise ValueError('J15 摇杆幅度或采样时间无效')


class HeadYaw:
    """Integrate each new PICO sample once, on the receiver's own clock."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.previous = None

    def step(self, angle, command, now):
        if command is None:
            self.reset()
            return angle
        stamp, axis = command['sample'], command['axis']
        previous = self.previous
        if previous is not None and stamp <= previous[0]:
            return angle
        self.previous = stamp, now
        if previous is None:
            return angle
        source_dt, local_dt = stamp-previous[0], now-previous[1]
        if not 0. < local_dt <= INPUT_TIMEOUT or source_dt > INPUT_TIMEOUT:
            return angle
        dt = min(source_dt, local_dt, .05)
        speed = math.radians(SPEED_DEG_S) * (abs(axis)-DEADBAND) / (1.-DEADBAND)
        # Outside a limit already, allow only a rate-bounded return toward it.
        if axis > 0:
            return angle + min(speed*dt, max(0., HEAD_LIMIT_RAD-angle))
        return angle - min(speed*dt, max(0., HEAD_LIMIT_RAD+angle))
