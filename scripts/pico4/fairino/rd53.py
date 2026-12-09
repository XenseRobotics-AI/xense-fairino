"""RD53 20261030 geometry and hardware coordinates. The receiver needs only stdlib."""
import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET


URDF_SHA256 = 'abb4c4c40f255abf580c31854181d97207440d87250816dd560b800b4ae2fa37'
HEAD_LIMIT_RAD = 2.9671  # RD53 j15, positive toward the robot's left.
# Root to chest, in the native model's public order; limits are in radians.
TORSO_LIMITS = {20: (-1.1868, 0.), 19: (0., 2.7576), 18: (-1.5708, 1.2217),
                17: (-.43633, .43633), 16: (-2.9671, 2.9671)}


def urdf_path():
    root = Path(__file__).resolve().parents[3]
    return root / 'third_party/fairino_ik/src/fairino_ik/assets/fairino/fairino_wheel_legged_robot.urdf'


def load_urdf(path=None):
    path = urdf_path() if path is None else Path(path)
    try:
        data = path.read_bytes()
    except FileNotFoundError as exc:
        raise FileNotFoundError(f'缺少 {path}，请运行 git submodule update --init third_party/fairino_ik') from exc
    if hashlib.sha256(data).hexdigest() != URDF_SHA256:
        raise ValueError('RD53 URDF 已变化，请重新核对关节映射')
    return ET.fromstring(data)


def torso_angles(hardware, upright_rad):
    """The calibrated sum J18+J19+J20 represents a vertical chest at model pitch zero."""
    return (hardware[19], hardware[18], hardware[17] - upright_rad, hardware[16], hardware[15])


def hardware_torso(angles, upright_rad):
    """J16..J20 for writing an active-torso solution back into a hardware vector."""
    lower, knee, hip, roll, yaw = angles
    return yaw, roll, hip + upright_rad, knee, lower
