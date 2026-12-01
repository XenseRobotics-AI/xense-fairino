"""Triangle-mesh contact between the displayed RD53 forearm and distal wrist."""
from functools import cache, lru_cache

import fcl
import numpy as np

from apps.workbench.mesh_geometry import MESHES, mesh_source, rd53_mesh_files, stl_triangles
from apps.workbench.model import origin, rotation
from scripts.pico4.fairino.rd53 import load_urdf


def _collision_object(link, files):
    collision = link.find('collision')
    raw, scale = mesh_source(collision.find('geometry/mesh'), MESHES, files)
    vertices = stl_triangles(raw).reshape(-1, 3) * scale
    local = origin(collision)
    vertices = vertices @ local[:3, :3].T + local[:3, 3]
    faces = np.arange(len(vertices), dtype=np.int32).reshape(-1, 3)
    model = fcl.BVHModel()
    model.beginModel(len(faces), len(vertices))
    model.addSubModel(vertices, faces)
    model.endModel()
    return fcl.CollisionObject(model)


@cache
def _wrist_pair(side):
    root = load_urdf()
    files = rd53_mesh_files()
    numbers = {'left': (6, 7), 'right': (13, 14)}[side]
    joints = [root.find(f"joint[@name='j{i}']") for i in numbers]
    forearm = joints[0].find('parent').get('link')
    wrist = joints[1].find('child').get('link')
    chain = [(origin(joint), np.fromstring(joint.find('axis').get('xyz'), sep=' ')) for joint in joints]
    return (_collision_object(root.find(f"link[@name='{forearm}']"), files),
            _collision_object(root.find(f"link[@name='{wrist}']"), files), chain)


@lru_cache(maxsize=4)
def wrist_intersects(side, first_angle, last_angle):
    """Only the two wrist joints change these shells' relative pose."""
    forearm, wrist, chain = _wrist_pair(side)
    pose = np.eye(4)
    for (placement, axis), angle in zip(chain, (first_angle, last_angle)):
        pose = pose @ placement
        pose[:3, :3] = pose[:3, :3] @ rotation(axis.copy(), angle)
    wrist.setTransform(fcl.Transform(pose[:3, :3], pose[:3, 3]))
    return bool(fcl.collide(forearm, wrist))
