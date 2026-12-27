from dataclasses import dataclass, field
from uuid import UUID

from .roads import Roads


@dataclass
class VehiclePlan:
    vehicle_id: UUID
    fraction: str
    endpoint: int
    free_ml: int
    distance_m: float = 0.0
    reserved_ml: int = 0
    stops: list[UUID] = field(default_factory=list)
    points: list[tuple[float, float]] = field(default_factory=list)

    @property
    def geometry(self):
        return {"type": "LineString", "coordinates": self.points if len(self.points) > 1 else self.points * 2}


def assign(roads: Roads, vehicles, requests):
    available = [
        VehiclePlan(v["vehicle_id"], v["fraction_code"], roads.nearest(v["longitude"], v["latitude"]),
                    v["capacity_ml"] - v["load_ml"])
        for v in vehicles if v["status"] == "idle" and not v["has_route"]
    ]
    pending = {}
    for request in sorted(requests, key=lambda r: (-r["priority"], r["created_sim_at"], r["request_id"])):
        request_id = request["request_id"]
        volume = request["volume_ml"]
        candidates = [v for v in available if v.fraction == request["fraction_code"]]
        fitting = [v for v in candidates if v.free_ml >= volume]
        feasible = []
        if request["has_reservation"]:
            pending[request_id] = "already_reserved"
        elif request["container_status"] != "available" or not request["is_active"]:
            pending[request_id] = "container_unavailable"
        elif not candidates:
            pending[request_id] = "no_idle_compatible_vehicle"
        elif not fitting:
            pending[request_id] = "insufficient_capacity"
        else:
            for vehicle in fitting:
                segment = roads.path(vehicle.endpoint, request["routing_node"])
                if segment is not None:
                    distance, points = segment
                    feasible.append((distance, vehicle.vehicle_id, points, vehicle))
            if not feasible:
                pending[request_id] = "unreachable"
                continue
            distance, _, points, chosen = min(feasible, key=lambda candidate: candidate[:2])
            chosen.points.extend(points[1:] if chosen.points else points)
            chosen.distance_m += distance
            chosen.free_ml -= volume
            chosen.reserved_ml += volume
            chosen.endpoint = request["routing_node"]
            chosen.stops.append(request_id)
    return sorted((v for v in available if v.stops), key=lambda v: v.vehicle_id), pending
