# mypy: disable-error-code="import-untyped"

import inspect
from collections.abc import Iterable

from qiskit.circuit import Gate
from qiskit.circuit.library import get_standard_gate_name_mapping
from qiskit.transpiler import Target

from tranqu.tranqu_error import TranquError

_ONE_QUBIT = 1
_TWO_QUBITS = 2


class UnknownBasisGateError(TranquError):
    """Error raised when a basis gate is neither on the device nor a standard gate."""


def build_target_with_basis_gates(
    device_target: Target, basis_gates: Iterable[str]
) -> Target:
    """Build a Target whose gates come from basis_gates and couplings from the device.

    Qiskit rebuilds the Target from the gate names when `transpile()` gets both
    `backend` and `basis_gates`, which drops the gate errors and durations.
    This function builds the Target instead, so it can be passed as `target=`.

    - A requested gate the device also has keeps the device's properties.
    - A requested one-qubit gate the device does not have is placed on every qubit.
    - A requested two-qubit gate the device does not have is placed on every
      device coupling (with its direction).
    - A requested wider gate the device does not have is added as a global
      instruction.
    - All non-gate instructions of the device (measure, delay, control flow, ...)
      are kept.

    Args:
        device_target (Target): The Target of the device.
        basis_gates (Iterable[str]): The gate names requested by the user.

    Returns:
        Target: The Target for the transpilation.

    Raises:
        UnknownBasisGateError: If a name is neither on the device
            nor a standard Qiskit gate.

    """
    target = Target(
        description=device_target.description,
        num_qubits=device_target.num_qubits,
        dt=device_target.dt,
        granularity=device_target.granularity,
        min_length=device_target.min_length,
        pulse_alignment=device_target.pulse_alignment,
        acquire_alignment=device_target.acquire_alignment,
        qubit_properties=device_target.qubit_properties,
        concurrent_measurements=device_target.concurrent_measurements,
    )
    standard_gates = get_standard_gate_name_mapping()

    for name in dict.fromkeys(basis_gates):
        if name in device_target.operation_names:
            _copy_instruction(device_target, target, name)
            continue

        operation = standard_gates.get(name)
        if not isinstance(operation, Gate):
            msg = (
                f"The basis gate '{name}' is neither on the device "
                "nor a standard Qiskit gate."
            )
            raise UnknownBasisGateError(msg)

        props: dict[tuple[int, ...], None]
        if operation.num_qubits == _ONE_QUBIT:
            props = {(qubit,): None for qubit in range(device_target.num_qubits or 0)}
            target.add_instruction(operation, props, name=name)
        elif operation.num_qubits == _TWO_QUBITS:
            props = dict.fromkeys(_device_couplings(device_target))
            target.add_instruction(operation, props, name=name)
        else:
            target.add_instruction(operation, name=name)

    for name in device_target.operation_names:
        if name in target.operation_names:
            continue
        operation = device_target.operation_from_name(name)
        if not isinstance(operation, Gate):
            _copy_instruction(device_target, target, name)

    return target


def _device_couplings(device_target: Target) -> list[tuple[int, int]]:
    coupling_map = device_target.build_coupling_map()
    if coupling_map is None:
        return []
    return [(int(a), int(b)) for a, b in coupling_map.get_edges()]


def _copy_instruction(source: Target, destination: Target, name: str) -> None:
    operation = source.operation_from_name(name)
    qargs = source.qargs_for_operation_name(name)
    if inspect.isclass(operation) or qargs is None:
        # A global instruction (e.g. control flow) has no per-qubit properties.
        destination.add_instruction(operation, name=name)
        return

    destination.add_instruction(operation, dict(source[name]), name=name)
