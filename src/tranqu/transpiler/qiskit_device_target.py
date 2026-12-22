# mypy: disable-error-code="import-untyped"

import inspect
import warnings
from collections.abc import Iterable

from qiskit.circuit import Gate
from qiskit.circuit.library import get_standard_gate_name_mapping
from qiskit.transpiler import CouplingMap, Target

from tranqu.tranqu_error import TranquError

_ONE_QUBIT = 1
_TWO_QUBITS = 2


class UnknownBasisGateError(TranquError):
    """Error raised when a basis gate is neither on the device nor a standard gate."""


class InvalidCouplingMapError(TranquError):
    """Error raised when a coupling map does not fit the device."""


def build_target_from_device(
    device_target: Target,
    basis_gates: Iterable[str] | None = None,
    coupling_map: CouplingMap | Iterable[Iterable[int]] | None = None,
) -> Target:
    """Build a Target from the device, replacing its gates and/or couplings.

    Qiskit rebuilds the Target when `transpile()` gets `backend` together with
    `basis_gates` or `coupling_map`, which drops the gate errors and durations.
    This function builds the Target instead, so it can be passed as `target=`.

    Gates (`basis_gates`):

    - None keeps the gates of the device.
    - A requested gate the device also has keeps the device's properties.
    - A requested one-qubit gate the device does not have is placed on every qubit.
    - A requested two-qubit gate the device does not have is placed on every
      coupling (with its direction).
    - A requested wider gate the device does not have is added as a global
      instruction.

    Couplings (`coupling_map`):

    - None keeps the couplings of the device.
    - Otherwise the two-qubit gates are placed on the given directed couplings
      only. A coupling the device also has keeps the device's properties of
      the gate. A coupling the device does not have (including a reversed one)
      gets no properties, and a UserWarning is issued for it.
    - The number of qubits stays the device's.
    - A coupling that is not a pair of two different qubits on the device
      raises InvalidCouplingMapError.

    All non-gate instructions of the device (measure, delay, control flow, ...)
    are kept.

    Args:
        device_target (Target): The Target of the device.
        basis_gates (Iterable[str] | None): The gate names requested by the user.
        coupling_map (CouplingMap | Iterable[Iterable[int]] | None):
            The directed couplings requested by the user.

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

    device_couplings = _device_couplings(device_target)
    requested_couplings = None
    if coupling_map is not None:
        requested_couplings = _normalize_coupling_map(
            coupling_map, device_target.num_qubits
        )
        _warn_couplings_not_on_device(requested_couplings, device_couplings)
    couplings = device_couplings if requested_couplings is None else requested_couplings

    standard_gates = get_standard_gate_name_mapping()
    for name in _gate_names(device_target, basis_gates):
        if name in device_target.operation_names:
            _copy_device_gate(device_target, target, name, requested_couplings)
            continue

        operation = standard_gates.get(name)
        if not isinstance(operation, Gate):
            msg = (
                f"The basis gate '{name}' is neither on the device "
                "nor a standard Qiskit gate."
            )
            raise UnknownBasisGateError(msg)
        _add_gate_not_on_device(target, operation, name, couplings)

    for name in device_target.operation_names:
        if name in target.operation_names:
            continue
        operation = device_target.operation_from_name(name)
        if not isinstance(operation, Gate):
            _copy_instruction(device_target, target, name)

    return target


def _gate_names(device_target: Target, basis_gates: Iterable[str] | None) -> list[str]:
    if basis_gates is None:
        return [
            name
            for name in device_target.operation_names
            if isinstance(device_target.operation_from_name(name), Gate)
        ]
    return list(dict.fromkeys(basis_gates))


def _add_gate_not_on_device(
    target: Target, operation: Gate, name: str, couplings: list[tuple[int, int]]
) -> None:
    props: dict[tuple[int, ...], None]
    if operation.num_qubits == _ONE_QUBIT:
        props = {(qubit,): None for qubit in range(target.num_qubits or 0)}
        target.add_instruction(operation, props, name=name)
    elif operation.num_qubits == _TWO_QUBITS:
        props = dict.fromkeys(couplings)
        target.add_instruction(operation, props, name=name)
    else:
        target.add_instruction(operation, name=name)


def _device_couplings(device_target: Target) -> list[tuple[int, int]]:
    coupling_map = device_target.build_coupling_map()
    if coupling_map is None:
        return []
    return [(int(a), int(b)) for a, b in coupling_map.get_edges()]


def _normalize_coupling_map(
    coupling_map: CouplingMap | Iterable[Iterable[int]],
    num_qubits: int | None,
) -> list[tuple[int, int]]:
    edges = (
        coupling_map.get_edges()
        if isinstance(coupling_map, CouplingMap)
        else coupling_map
    )
    couplings: dict[tuple[int, int], None] = {}
    for edge in edges:
        pair = tuple(edge)
        if len(pair) != _TWO_QUBITS:
            msg = f"A coupling must be a pair of qubits, but got {list(pair)}."
            raise InvalidCouplingMapError(msg)
        control, target = (int(qubit) for qubit in pair)
        if control == target:
            msg = f"A coupling must join two different qubits: ({control}, {target})."
            raise InvalidCouplingMapError(msg)
        for qubit in (control, target):
            if qubit < 0 or (num_qubits is not None and qubit >= num_qubits):
                msg = (
                    f"The coupling ({control}, {target}) has the qubit {qubit}, "
                    f"which is not on the device ({num_qubits} qubits)."
                )
                raise InvalidCouplingMapError(msg)
        couplings[control, target] = None
    return list(couplings)


def _warn_couplings_not_on_device(
    couplings: list[tuple[int, int]], device_couplings: list[tuple[int, int]]
) -> None:
    on_device = set(device_couplings)
    missing = [coupling for coupling in couplings if coupling not in on_device]
    if not missing:
        return
    listed = ", ".join(f"({a}, {b})" for a, b in missing)
    msg = (
        f"The coupling map has couplings that are not on the device: {listed}. "
        "They are added without gate properties."
    )
    warnings.warn(msg, UserWarning, stacklevel=3)


def _copy_device_gate(
    source: Target,
    destination: Target,
    name: str,
    requested_couplings: list[tuple[int, int]] | None,
) -> None:
    operation = source.operation_from_name(name)
    qargs = source.qargs_for_operation_name(name)
    if (
        requested_couplings is None
        or inspect.isclass(operation)
        or qargs is None
        or operation.num_qubits != _TWO_QUBITS
    ):
        _copy_instruction(source, destination, name)
        return

    # Place the device's two-qubit gate on the requested couplings,
    # keeping the device's properties where the device has the same coupling.
    device_props = source[name]
    props = {coupling: device_props.get(coupling) for coupling in requested_couplings}
    destination.add_instruction(operation, props, name=name)


def _copy_instruction(source: Target, destination: Target, name: str) -> None:
    operation = source.operation_from_name(name)
    qargs = source.qargs_for_operation_name(name)
    if inspect.isclass(operation) or qargs is None:
        # A global instruction (e.g. control flow) has no per-qubit properties.
        destination.add_instruction(operation, name=name)
        return

    destination.add_instruction(operation, dict(source[name]), name=name)
