import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
from uuid import UUID

from simulator.__main__ import main, publish_cycle
from simulator.simulation import (
    FRACTIONS, Container, Simulation, SimulationConfig, SimulationError, write_snapshot,
)


GIS_ID = "00000000-0000-4000-8000-000000000001"
RUN_ID = UUID("00000000-0000-4000-8000-000000000002")
ORIGIN = datetime(2026, 12, 16, 10, tzinfo=timezone.utc)


def platforms(count=70):
    return [{
        "gis_dataset_id": GIS_ID,
        "version_label": "synthetic",
        "source_platform_id": index,
        "name": f"Platform {index}",
        "longitude": 26 + index / 1000,
        "latitude": 44.4,
        "routing_node": str(9_000_000_000 + index),
        "nearest_node_in_scc": True,
    } for index in range(1, count + 1)]


class SimulationTests(unittest.TestCase):
    def test_reference_and_demo_initialization(self):
        config = SimulationConfig()
        reference = Simulation(config, platforms())
        demo = Simulation(replace(config, platform_count=10), platforms())
        self.assertEqual((len(reference.platforms), len(reference.containers), len(reference.vehicles)), (62, 248, 5))
        self.assertEqual((len(demo.platforms), len(demo.containers), len(demo.vehicles)), (10, 40, 5))
        fractions = {(row.run_platform_id, row.fraction_code) for row in reference.containers}
        self.assertEqual(fractions, {(platform.run_platform_id, fraction)
                                     for platform in reference.platforms for fraction in FRACTIONS})
        self.assertEqual({vehicle.fraction_code for vehicle in reference.vehicles}, set(FRACTIONS))
        positions = {(row.routing_node, row.longitude, row.latitude) for row in reference.platforms}
        self.assertTrue(all((v.initial_node, v.longitude, v.latitude) in positions and v.status == "idle"
                            and v.load_ml == 0 for v in reference.vehicles))
        self.assertEqual((config.threshold_pct, config.interval_seconds), (80, 5))

    def test_seed_controls_selection_initial_state_and_generation(self):
        config = SimulationConfig(platform_count=10, duration_seconds=10)
        first = Simulation(config, platforms(), run_id=RUN_ID, start_at=ORIGIN)
        second = Simulation(config, list(reversed(platforms())), run_id=RUN_ID, start_at=ORIGIN)
        independent = Simulation(config, platforms(), start_at=ORIGIN)
        self.assertEqual(first.initial_snapshot(), second.initial_snapshot())
        self.assertNotEqual(first.run_id, independent.run_id)
        self.assertNotEqual(first.containers[0].container_id, independent.containers[0].container_id)
        for _ in range(2):
            batch = first.next_cycle()
            self.assertEqual(batch, second.next_cycle())
            self.assertEqual([msg[1]["volume_ml"] for msg in batch if "container_id" in msg[1]],
                             [msg[1]["volume_ml"] for msg in independent.next_cycle() if "container_id" in msg[1]])
        changed = Simulation(replace(config, seed=config.seed + 1), platforms(), run_id=RUN_ID, start_at=ORIGIN)
        self.assertNotEqual(first.initial_snapshot()["platforms"], changed.initial_snapshot()["platforms"])

    def test_only_eligible_platforms_and_one_release(self):
        rows = platforms(12)
        rows[0]["nearest_node_in_scc"] = False
        rows[1]["routing_node"] = None
        config = SimulationConfig(platform_count=10)
        simulation = Simulation(config, rows)
        self.assertEqual([row.reference_platform_id for row in simulation.platforms], list(range(3, 13)))
        with self.assertRaisesRegex(SimulationError, "10 eligible"):
            Simulation(replace(config, platform_count=11), rows)
        rows[0]["gis_dataset_id"] = "00000000-0000-4000-8000-000000000003"
        with self.assertRaisesRegex(SimulationError, "mixture of releases"):
            Simulation(config, rows)

    def test_capacity_conservation_and_cumulative_excess(self):
        container = Container("container", "platform", FRACTIONS[0], 1000, 700, 700)
        container.add_waste(300)
        self.assertEqual((container.volume_ml, container.excess_generated_ml), (1000, 0))
        container.add_waste(90)
        container.add_waste(11)
        self.assertEqual((container.volume_ml, container.excess_generated_ml), (1000, 101))
        self.assertEqual(container.volume_ml + container.excess_generated_ml, 700 + 300 + 90 + 11)

    def test_integer_threshold_and_derived_units(self):
        config = SimulationConfig(platform_count=1, vehicle_count=1, duration_seconds=10,
                                  capacities_ml=dict.fromkeys(FRACTIONS, 1000),
                                  rates_ml_per_second=dict.fromkeys(FRACTIONS, 0))
        simulation = Simulation(config, platforms(1))
        simulation.containers[0].volume_ml = 799
        simulation.containers[1].volume_ml = 800
        first, second, *_ = [message for _, message in simulation.next_cycle()]
        self.assertFalse(first["threshold_reached"])
        self.assertTrue(second["threshold_reached"])
        self.assertEqual(second["volume_ml"], 800)
        self.assertEqual(second["fill_level_pct"], 80.0)
        self.assertEqual(second["waste_volume_liters"], 0.8)

    def test_messages_match_topics_and_partial_final_cycle(self):
        simulation = Simulation(SimulationConfig(platform_count=2, duration_seconds=12), platforms(),
                                run_id=RUN_ID, start_at=ORIGIN)
        identifiers = set()
        for sequence, second in enumerate((5, 10, 12), 1):
            batch = simulation.next_cycle()
            self.assertEqual(Counter(topic.split("/")[3] for topic, _ in batch), {"containers": 8, "vehicles": 5})
            for topic, message in batch:
                body = json.loads(json.dumps(message))
                entity = topic.split("/")[3]
                entity_key = "container_id" if entity == "containers" else "vehicle_id"
                self.assertEqual(topic, f"wasteoptima/runs/{RUN_ID}/{entity}/{body[entity_key]}/telemetry")
                self.assertEqual(body["run_id"], str(RUN_ID))
                self.assertEqual(body["schema_version"], 1)
                self.assertEqual(body["sequence"], sequence)
                self.assertEqual(body["simulated_at"], f"2026-12-16T10:00:{second:02d}Z")
                self.assertIn(body["fraction"], FRACTIONS)
                self.assertNotIn(UUID(body["message_id"]), identifiers)
                identifiers.add(UUID(body["message_id"]))
        self.assertEqual(simulation.next_cycle(), [])

    def test_snapshot_preserves_initial_state_and_ids_outside_repository(self):
        simulation = Simulation(SimulationConfig(platform_count=1), platforms(), run_id=RUN_ID, start_at=ORIGIN)
        initial = simulation.initial_snapshot()
        simulation.next_cycle()
        self.assertEqual(simulation.initial_snapshot(), initial)
        self.assertEqual(initial["gis_dataset_id"], GIS_ID)
        self.assertEqual(initial["run"]["run_id"], str(RUN_ID))
        self.assertEqual(initial["run"]["scenario_id"], initial["scenario"]["scenario_id"])
        self.assertEqual(initial["run"]["threshold_basis_points"], 8000)
        self.assertEqual(initial["run"]["telemetry_interval_ms"], 5000)
        self.assertEqual({c["run_platform_id"] for c in initial["containers"]},
                         {p["run_platform_id"] for p in initial["platforms"]})
        with tempfile.TemporaryDirectory() as temp:
            repository = Path(temp) / "repo"
            repository.mkdir()
            with self.assertRaisesRegex(SimulationError, "outside the repository"):
                write_snapshot(simulation, repository / "snapshots", repository)
            path = write_snapshot(simulation, Path(temp) / "private", repository)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), initial)
            with self.assertRaises(FileExistsError):
                write_snapshot(simulation, path.parent, repository)

    def test_publication_requires_acknowledgement_and_disables_retention(self):
        client = Mock()
        publication = client.publish.return_value
        publication.rc = 0
        publication.is_published.return_value = True
        publish_cycle(client, [("topic", {"sequence": 1})])
        client.publish.assert_called_once_with("topic", '{"sequence": 1}', qos=1, retain=False)
        publication.wait_for_publish.assert_called_once()
        publication.is_published.return_value = False
        with self.assertRaisesRegex(SimulationError, "publication confirmation"):
            publish_cycle(client, [("topic", {"sequence": 2})])

    def test_ctrl_c_stops_the_cli_and_exits_the_mqtt_session(self):
        session = MagicMock()
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch("simulator.__main__.load_dotenv"),
                patch("simulator.__main__.fetch_platforms", return_value=platforms(1)),
                patch("simulator.__main__.mqtt_session", return_value=session),
                patch("simulator.__main__.sleep", side_effect=KeyboardInterrupt),
                redirect_stdout(StringIO()),
                redirect_stderr(StringIO()) as stderr,
            ):
                status = main(["--platforms", "1", "--smoke", "--snapshot-dir", directory])
            self.assertEqual(len(list(Path(directory).glob("*.json"))), 1)
        self.assertEqual(status, 130)
        self.assertEqual(stderr.getvalue(), "Simulation stopped.\n")
        session.__exit__.assert_called_once()
