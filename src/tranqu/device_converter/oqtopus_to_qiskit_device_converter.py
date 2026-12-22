# mypy: disable-error-code="import-untyped"

from collections.abc import Callable
from typing import Any

from qiskit.circuit import (
    ForLoopOp,
    Gate,
    IfElseOp,
    SwitchCaseOp,
    WhileLoopOp,
)
from qiskit.circuit.library import get_standard_gate_name_mapping
from qiskit.providers import BackendV2
from qiskit.transpiler import InstructionProperties, Target

from .device_converter import DeviceConverter
from .device_converter_manager import DeviceConverterError
from .qiskit_device import QiskitDevice

# Gate set used when the device information has no "basis_gates" key.
# Kept for compatibility with device information created before the key existed.
LEGACY_BASIS_GATES = ["x", "sx", "rz", "cx"]

# Non-gate instructions used when the device information has no
# "supported_instructions" key.
# Kept for compatibility with device information created before the key existed.
LEGACY_SUPPORTED_INSTRUCTIONS = ["measure"]

# Gate durations in the OQTOPUS device information are given in nanoseconds,
# while Qiskit expects seconds.
_NS_TO_S = 1e-9

# Control flow instructions are added to the Target as global instructions.
_CONTROL_FLOW_INSTRUCTIONS = {
    "if_else": IfElseOp,
    "while_loop": WhileLoopOp,
    "for_loop": ForLoopOp,
    "switch_case": SwitchCaseOp,
}

_ONE_QUBIT = 1
_TWO_QUBITS = 2


class OqtopusToQiskitDeviceConverter(DeviceConverter):
    """Device converter for converting from Oqtopus to Qiskit format."""

    def convert(self, device: Any) -> BackendV2:  # ruff: ignore[any-type]
        """Convert a Oqtopus device to Qiskit device format.

        The Qiskit Target is built from the "basis_gates" and
        "supported_instructions" keys of the device information.
        If a key is absent, the legacy gate set is used.

        Args:
            device (Any): The Oqtopus device to be converted.

        Returns:
            BackendV2: The converted Qiskit format device.

        Raises:
            DeviceConverterError: If the conversion fails.

        """
        if "device_id" in device:
            device_id = device["device_id"]
        else:
            msg = "The device information is missing the key 'device_id'."
            raise DeviceConverterError(msg)

        if "qubits" not in device:
            msg = "The device information is missing the key 'qubits'."
            raise DeviceConverterError(msg)

        if "couplings" not in device:
            msg = "The device information is missing the key 'couplings'."
            raise DeviceConverterError(msg)

        target = self._convert_oqtopus_device_to_qiskit_target(device)

        return QiskitDevice(device_id, target)

    @classmethod
    def _convert_oqtopus_device_to_qiskit_target(cls, oqtopus_device: dict) -> Target:
        basis_gates = cls._get_name_list(
            oqtopus_device, "basis_gates", LEGACY_BASIS_GATES
        )
        supported_instructions = cls._get_name_list(
            oqtopus_device, "supported_instructions", LEGACY_SUPPORTED_INSTRUCTIONS
        )

        target = Target()
        # Each name is handled by what it is, not by which list holds it.
        # A name in both lists is added once.
        for name in dict.fromkeys(basis_gates + supported_instructions):
            cls._add_instruction(target, name, oqtopus_device)

        return target

    @staticmethod
    def _get_name_list(oqtopus_device: dict, key: str, default: list[str]) -> list[str]:
        if key not in oqtopus_device:
            return list(default)

        names = oqtopus_device[key]
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            msg = f"The device information key '{key}' must be a list of strings."
            raise DeviceConverterError(msg)

        return names

    @classmethod
    def _add_instruction(cls, target: Target, name: str, oqtopus_device: dict) -> None:
        non_gate_handlers: dict[str, Callable[[Target, dict], None]] = {
            "measure": cls._add_measure,
            "reset": cls._add_per_qubit_instruction_without_properties("reset"),
            "delay": cls._add_per_qubit_instruction_without_properties("delay"),
            # Qiskit accepts barriers without a Target entry.
            "barrier": lambda _target, _device: None,
        }

        if name in non_gate_handlers:
            non_gate_handlers[name](target, oqtopus_device)
            return

        if name in _CONTROL_FLOW_INSTRUCTIONS:
            target.add_instruction(_CONTROL_FLOW_INSTRUCTIONS[name], name=name)
            return

        operation = get_standard_gate_name_mapping().get(name)
        if not isinstance(operation, Gate):
            msg = f"Unknown gate or instruction name: '{name}'."
            raise DeviceConverterError(msg)

        props: dict[tuple[int, ...], InstructionProperties]
        if operation.num_qubits == _ONE_QUBIT:
            props = {
                (int(qubit["id"]),): cls._gate_properties(qubit, name)
                for qubit in oqtopus_device["qubits"]
            }
        elif operation.num_qubits == _TWO_QUBITS:
            props = {
                (
                    int(coupling["control"]),
                    int(coupling["target"]),
                ): cls._gate_properties(coupling, name)
                for coupling in oqtopus_device["couplings"]
            }
        else:
            msg = (
                f"The gate '{name}' acts on {operation.num_qubits} qubits; "
                "only one-qubit and two-qubit gates are supported."
            )
            raise DeviceConverterError(msg)

        target.add_instruction(operation, props, name=name)

    @staticmethod
    def _gate_properties(element: dict, gate_name: str) -> InstructionProperties:
        """Create gate properties of a qubit or a coupling.

        Returns:
            InstructionProperties: The duration (in seconds) and error of the gate.

        """
        duration_ns = element.get("gate_duration", {}).get(gate_name)
        duration = duration_ns * _NS_TO_S if duration_ns is not None else None
        error = 1 - element["fidelity"] if "fidelity" in element else None
        return InstructionProperties(duration=duration, error=error)

    @staticmethod
    def _add_measure(target: Target, oqtopus_device: dict) -> None:
        props = {}
        for qubit in oqtopus_device["qubits"]:
            meas_error_dict = qubit.get("meas_error", {})
            prob_meas1_prep0 = meas_error_dict.get("prob_meas1_prep0")
            prob_meas0_prep1 = meas_error_dict.get("prob_meas0_prep1")
            if prob_meas1_prep0 is not None and prob_meas0_prep1 is not None:
                meas_error = (prob_meas1_prep0 + prob_meas0_prep1) / 2
            else:
                meas_error = None
            props[int(qubit["id"]),] = InstructionProperties(error=meas_error)

        target.add_instruction(
            get_standard_gate_name_mapping()["measure"], props, name="measure"
        )

    @staticmethod
    def _add_per_qubit_instruction_without_properties(
        name: str,
    ) -> Callable[[Target, dict], None]:
        def add(target: Target, oqtopus_device: dict) -> None:
            props = {(int(qubit["id"]),): None for qubit in oqtopus_device["qubits"]}
            target.add_instruction(
                get_standard_gate_name_mapping()[name], props, name=name
            )

        return add
