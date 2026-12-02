"""Analytic geometry for a recognized ideal planar reflection."""
import math
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from . import cadkit
from .scientific_assembly import Identifier


class PlanarReflection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["plane_reflection"]
    surface: Identifier
    normal: Identifier
    incident: Identifier
    reflected: Identifier
    angle_degrees: float | None = Field(default=None, ge=0, le=80, allow_inf_nan=False)

    def roles(self):
        return (self.surface, self.normal, self.incident, self.reflected)


def reflection_geometry(optics, parts, aspect):
    def projected(part):
        box = part.bbox
        return np.array([5 * (box.x + box.width / 2 - .5), 5 / aspect * (.5 - box.y - box.height / 2), 0.])

    def vector(angle):
        return np.array([math.cos(angle), math.sin(angle), 0.])

    surface, normal, incident, reflected = (parts[id] for id in optics.roles())
    center = projected(surface)
    surface_width, surface_height = 5 * surface.bbox.width, 5 * surface.bbox.height / aspect
    if surface_width > 2 * surface_height:
        normal_direction = np.array([0., 1., 0.])
    elif surface_height > 2 * surface_width:
        normal_direction = np.array([1., 0., 0.])
    else:
        normal_direction = projected(normal) - center
    if np.linalg.norm(normal_direction) < .035:
        raise ValueError("The mirror orientation cannot be determined from the diagram.")
    normal_direction /= np.linalg.norm(normal_direction)
    if (projected(incident) - center) @ normal_direction < 0:
        normal_direction *= -1
    normal_angle = math.atan2(normal_direction[1], normal_direction[0])
    tangent = vector(normal_angle - math.pi / 2)
    hit = center + tangent * float(np.clip((projected(normal) - center) @ tangent, -.4, .4))
    approach = projected(incident) - hit
    reflected_approach = projected(reflected) - hit
    if approach @ normal_direction <= 0 or reflected_approach @ normal_direction <= 0 or (
        (approach @ tangent) * (reflected_approach @ tangent) >= 0 and optics.angle_degrees != 0
    ):
        raise ValueError("The rays and normal do not establish a single reflection on the same side of the surface.")
    side = 1 if approach @ tangent < 0 else -1
    inferred = math.degrees(math.atan2(abs(approach @ tangent), approach @ normal_direction))
    angle = optics.angle_degrees if optics.angle_degrees is not None else round(float(np.clip(inferred, 0, 80)), 1)
    rays = {}
    for part, sign in ((incident, side), (reflected, -side)):
        direction = vector(normal_angle + sign * math.radians(angle))
        length = float(np.clip(2 * np.linalg.norm(projected(part) - hit), .6, 2.6))
        rays[part.id] = cadkit.tube([tuple(hit), tuple(hit + direction * length)], .018)
    normal_length = float(np.clip(2 * np.linalg.norm(projected(normal) - hit), .38, 1.7))
    rays[normal.id] = cadkit.tube([tuple(hit), tuple(hit + normal_direction * normal_length)], .012)
    rays[surface.id] = cadkit.box(max(.7, surface_width, surface_height), .09, .65)
    rays[surface.id] = rays[surface.id].rotate((0, 0, math.degrees(normal_angle) - 90)).translate(tuple(center - normal_direction * .045))
    return rays, tuple(hit), angle, side
