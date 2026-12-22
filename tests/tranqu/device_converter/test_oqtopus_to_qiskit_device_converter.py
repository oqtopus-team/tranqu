from typing import Any

import pytest
from qiskit.providers import BackendV2  # type: ignore[import-untyped]

from tranqu.device_converter import DeviceConverterError, OqtoqusToQiskitDeviceConverter
from tranqu.device_converter.oqtopus_to_qiskit_device_converter import (
    LEGACY_BASIS_GATES,
    LEGACY_SUPPORTED_INSTRUCTIONS,
)


class TestOqtoqusToQiskitDeviceConverter:
    def setup_method(self):
        self.converter = OqtoqusToQiskitDeviceConverter()

    def test_convert_valid_device(self):
        oqtopus_device = {
            "device_id": "local_device",
            "qubits": [
                {
                    "id": 0,
                    "fidelity": 0.90,
                    "meas_error": {
                        "prob_meas1_prep0": 0.01,
                        "prob_meas0_prep1": 0.02,
                    },
                    "gate_duration": {"x": 60.0, "sx": 30.0, "rz": 0},
                },
                {
                    "id": 1,
                    "meas_error": {
                        "prob_meas1_prep0": 0.01,
                        "prob_meas0_prep1": 0.02,
                    },
                    "gate_duration": {"x": 60.0, "sx": 30.0, "rz": 0},
                },
                {
                    "id": 2,
                    "fidelity": 0.99,
                    "gate_duration": {"x": 60.0, "sx": 30.0, "rz": 0},
                },
                {
                    "id": 3,
                    "fidelity": 0.99,
                    "meas_error": {
                        "prob_meas1_prep0": 0.01,
                        "prob_meas0_prep1": 0.02,
                    },
                },
            ],
            "couplings": [
                {
                    "control": 0,
                    "target": 2,
                    "fidelity": 0.8,
                    "gate_duration": {"cx": 60.0},
                },
                {"control": 0, "target": 1, "fidelity": 0.8},
                {"control": 1, "target": 0, "fidelity": 0.25},
                {"control": 1, "target": 3, "fidelity": 0.25},
                {"control": 2, "target": 0, "fidelity": 0.25},
                {"control": 2, "target": 3, "fidelity": 0.25},
                {"control": 3, "target": 1, "fidelity": 0.9},
                {"control": 3, "target": 2, "fidelity": 0.9},
            ],
            "timestamp": "2024-10-31 14:03:48.568126",
        }

        result = self.converter.convert(oqtopus_device)

        assert isinstance(result, BackendV2)

    def test_convert_invalid_device_no_name(self):
        oqtopus_device = {
            "qubits": [],
            "couplings": [],
        }

        with pytest.raises(DeviceConverterError):
            self.converter.convert(oqtopus_device)

    def test_convert_invalid_device_no_qubits(self):
        oqtopus_device = {
            "device_id": "local_device",
            "couplings": [],
        }

        with pytest.raises(DeviceConverterError):
            self.converter.convert(oqtopus_device)

    def test_convert_invalid_device_no_couplings(self):
        oqtopus_device = {
            "device_id": "local_device",
            "qubits": [],
        }

        with pytest.raises(DeviceConverterError):
            self.converter.convert(oqtopus_device)

    def test_convert_empty_device(self):
        oqtopus_device = {
            "device_id": "local_device",
            "qubits": [],
            "couplings": [],
        }

        result = self.converter.convert(oqtopus_device)

        assert isinstance(result, BackendV2)


def make_device(**extra: Any) -> dict:
    """Return a 3-qubit OQTOPUS device with couplings (0, 1) and (1, 2).

    Returns:
        dict: The device information.
    """
    device = {
        "device_id": "test_device",
        "qubits": [
            {
                "id": 0,
                "fidelity": 0.99,
                "meas_error": {"prob_meas1_prep0": 0.01, "prob_meas0_prep1": 0.03},
                "gate_duration": {"x": 24, "sx": 16, "rz": 0, "ry": 40},
            },
            {
                "id": 1,
                "fidelity": 0.98,
                "meas_error": {"prob_meas1_prep0": 0.02},
                "gate_duration": {"x": 24, "sx": 16, "rz": 0},
            },
            {"id": 2},
        ],
        "couplings": [
            {
                "control": 0,
                "target": 1,
                "fidelity": 0.9,
                "gate_duration": {"cx": 60.0, "cz": 80.0, "rzx90": 160},
            },
            {"control": 1, "target": 2, "fidelity": 0.8},
        ],
    }
    device.update(extra)
    return device


class TestGateSetsFromDeviceInfo:
    def setup_method(self):
        self.converter = OqtoqusToQiskitDeviceConverter()

    def convert_target(self, device: dict):
        return self.converter.convert(device).target

    def test_legacy_gate_set_when_keys_are_absent(self):
        target = self.convert_target(make_device())

        assert set(target.operation_names) == {"x", "sx", "rz", "cx", "measure"}
        for name in ["x", "sx", "rz", "measure"]:
            assert set(target.qargs_for_operation_name(name)) == {(0,), (1,), (2,)}
        assert set(target.qargs_for_operation_name("cx")) == {(0, 1), (1, 2)}

    def test_legacy_constants(self):
        assert LEGACY_BASIS_GATES == ["x", "sx", "rz", "cx"]
        assert LEGACY_SUPPORTED_INSTRUCTIONS == ["measure"]

    def test_gate_sets_follow_device_info(self):
        device = make_device(
            basis_gates=["sx", "rz", "cz"],
            supported_instructions=["measure", "reset", "delay", "if_else", "barrier"],
        )

        target = self.convert_target(device)

        assert set(target.operation_names) == {
            "sx",
            "rz",
            "cz",
            "measure",
            "reset",
            "delay",
            "if_else",
        }
        assert set(target.qargs_for_operation_name("cz")) == {(0, 1), (1, 2)}
        for name in ["sx", "rz", "measure", "reset", "delay"]:
            assert set(target.qargs_for_operation_name(name)) == {(0,), (1,), (2,)}
        # Control flow is a global instruction.
        assert target.qargs_for_operation_name("if_else") is None
        # Qiskit accepts barriers without a Target entry.
        assert "barrier" not in target.operation_names

    def test_control_flow_instructions(self):
        device = make_device(
            basis_gates=[],
            supported_instructions=["if_else", "while_loop", "for_loop", "switch_case"],
        )

        target = self.convert_target(device)

        assert set(target.operation_names) == {
            "if_else",
            "while_loop",
            "for_loop",
            "switch_case",
        }

    def test_properties_are_converted(self):
        device = make_device(
            basis_gates=["x", "sx", "rz", "ry", "cx", "cz"],
            supported_instructions=["measure"],
        )

        target = self.convert_target(device)

        # One-qubit gates: ns -> s, error = 1 - fidelity
        assert target["x"][0,].duration == pytest.approx(24e-9)
        assert target["sx"][0,].duration == pytest.approx(16e-9)
        assert target["rz"][0,].duration == 0
        assert target["ry"][0,].duration == pytest.approx(40e-9)
        assert target["ry"][1,].duration is None
        assert target["x"][0,].error == pytest.approx(0.01)
        assert target["x"][1,].error == pytest.approx(0.02)
        assert target["x"][2,].duration is None
        assert target["x"][2,].error is None

        # Two-qubit gates: ns -> s, error = 1 - fidelity
        assert target["cx"][0, 1].duration == pytest.approx(60e-9)
        assert target["cz"][0, 1].duration == pytest.approx(80e-9)
        assert target["cx"][0, 1].error == pytest.approx(0.1)
        assert target["cx"][1, 2].duration is None
        assert target["cx"][1, 2].error == pytest.approx(0.2)

        # Measure error is the mean of both probabilities when both exist
        assert target["measure"][0,].error == pytest.approx(0.02)
        assert target["measure"][1,].error is None
        assert target["measure"][2,].error is None

    def test_duration_keyed_by_other_name_is_not_used(self):
        # "rzx90" is a physical operation name; it is not mapped to "cx".
        device = make_device(basis_gates=["ecr"], supported_instructions=[])

        target = self.convert_target(device)

        assert target["ecr"][0, 1].duration is None

    def test_empty_lists_give_empty_target(self):
        device = make_device(basis_gates=[], supported_instructions=[])

        target = self.convert_target(device)

        assert list(target.operation_names) == []

    def test_name_is_added_by_kind_once(self):
        device = make_device(
            basis_gates=["measure", "sx", "cx"],
            supported_instructions=["cx", "measure"],
        )

        target = self.convert_target(device)

        assert set(target.operation_names) == {"sx", "cx", "measure"}
        assert set(target.qargs_for_operation_name("cx")) == {(0, 1), (1, 2)}
        assert target["measure"][0,].error == pytest.approx(0.02)

    @pytest.mark.parametrize(
        "extra",
        [
            {"basis_gates": ["unknown_gate"]},
            {"supported_instructions": ["unknown_instruction"]},
            {"basis_gates": "x"},
            {"basis_gates": ["x", 1]},
            {"supported_instructions": None},
            {"basis_gates": ["ccx"]},
        ],
    )
    def test_invalid_input_raises_error(self, extra: dict):
        with pytest.raises(DeviceConverterError):
            self.converter.convert(make_device(**extra))
