# mypy: disable-error-code="import-untyped"

import copy
import math
import warnings

import pytest
from pytket import Circuit  # type: ignore[attr-defined]
from qiskit import QuantumCircuit  # type: ignore[import-untyped]
from qiskit.circuit import Delay
from qiskit.circuit.library import CXGate, HGate
from qiskit.providers.fake_provider import GenericBackendV2
from qiskit.transpiler import (
    CouplingMap,
    InstructionProperties,
    Target,
    TranspilerError,
)
from qiskit_ibm_runtime.fake_provider import FakeSantiagoV2

from tranqu import Tranqu, TranspileResult
from tranqu.device_converter import OqtopusToQiskitDeviceConverter
from tranqu.transpiler import (
    InvalidCouplingMapError,
    UnknownBasisGateError,
    build_target_from_device,
)


@pytest.fixture
def tranqu() -> Tranqu:
    return Tranqu()


def assert_circuits_equivalent(circuit1: QuantumCircuit, circuit2: QuantumCircuit):
    assert circuit1.data == circuit2.data, "Circuits are not equivalent"


def gate_count_of_type(result: TranspileResult, gate_name: str) -> int:
    """Return the number of gates of a specific type in the transpiled program.

    Returns:
        int: The number of gates matching the specified gate name.
    """
    return sum(
        1 for inst in result.transpiled_program.data if inst.operation.name == gate_name
    )


def has_delay(result: TranspileResult) -> bool:
    """Check if the transpiled program contains a delay.

    Returns:
        bool: True if the transpiled program contains a delay, False otherwise.
    """
    return any(
        isinstance(inst.operation, Delay) for inst in result.transpiled_program.data
    )


class TestQiskitTranspiler:
    class TestTranspileVariousFormats:
        def test_transpile_qiskit_program(self, tranqu: Tranqu):
            circuit = QuantumCircuit(1)
            circuit.h(0)
            circuit.h(0)

            result = tranqu.transpile(
                circuit,
                program_lib="qiskit",
                transpiler_lib="qiskit",
            )

            assert result.stats.after.n_gates == 0

        def test_transpile_tket_program(self, tranqu: Tranqu):
            circuit = Circuit(1)
            circuit.H(0)
            circuit.H(0)

            result = tranqu.transpile(
                circuit,
                program_lib="tket",
                transpiler_lib="qiskit",
            )

            assert result.stats.after.n_gates == 0

        def test_transpile_qasm3_program(self, tranqu: Tranqu):
            program = """
OPENQASM 3.0;
include "stdgates.inc";

qubit q;

h q;
h q;
"""

            result = tranqu.transpile(
                program,
                program_lib="openqasm3",
                transpiler_lib="qiskit",
            )

            assert result.stats.after.n_gates == 0

    class TestBasisGates:
        def test_basis_gates_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(1)
            circuit.x(0)

            result = tranqu.transpile(
                circuit,
                program_lib="qiskit",
                transpiler_lib="qiskit",
                transpiler_options={"basis_gates": ["rx"]},
            )

            expected_circuit = QuantumCircuit(1)
            expected_circuit.rx(math.pi, 0)  # X = Rx(π)
            assert_circuits_equivalent(result.transpiled_program, expected_circuit)

        def test_basis_gates_option_failure(self, tranqu: Tranqu):
            circuit = QuantumCircuit(1)
            circuit.x(0)

            with pytest.raises(TranspilerError):
                tranqu.transpile(
                    circuit,
                    program_lib="qiskit",
                    transpiler_lib="qiskit",
                    transpiler_options={"basis_gates": ["y"]},
                )

    class TestCouplingMap:
        def test_directed_coupling_map_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(2)
            circuit.cz(1, 0)

            result = tranqu.transpile(
                circuit,
                program_lib="qiskit",
                transpiler_lib="qiskit",
                transpiler_options={"coupling_map": [[0, 1]]},
            )

            expected_circuit = QuantumCircuit(2)
            expected_circuit.cz(0, 1)
            assert_circuits_equivalent(result.transpiled_program, expected_circuit)

        def test_directed_coupling_map_device(self, tranqu: Tranqu):
            circuit = QuantumCircuit(2)
            circuit.cz(1, 0)

            result = tranqu.transpile(
                circuit,
                program_lib="qiskit",
                transpiler_lib="qiskit",
                device=GenericBackendV2(
                    num_qubits=2,
                    basis_gates=["cz"],
                    coupling_map=[[0, 1]],
                ),
                device_lib="qiskit",
            )

            expected_circuit = QuantumCircuit(2)
            expected_circuit.cz(0, 1)
            assert_circuits_equivalent(result.transpiled_program, expected_circuit)

        def test_undirected_coupling_map_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(2)
            circuit.cx(0, 1)

            result = tranqu.transpile(
                circuit,
                program_lib="qiskit",
                transpiler_lib="qiskit",
                transpiler_options={"coupling_map": [[0, 1], [1, 0]]},
            )

            expected_circuit = QuantumCircuit(2)
            control_qubit = result.virtual_physical_mapping.qubit_mapping[0]
            target_qubit = result.virtual_physical_mapping.qubit_mapping[1]
            expected_circuit.cx(control_qubit, target_qubit)

            assert_circuits_equivalent(result.transpiled_program, expected_circuit)

    class TestOptimizationLevel:
        def test_optimization_level_0_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(1)
            circuit.h(0)
            circuit.h(0)

            result = tranqu.transpile(
                circuit,
                "qiskit",
                "qiskit",
                transpiler_options={"optimization_level": 0},
            )

            assert result.stats.after.n_gates == 2

        def test_optimization_level_1_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(1)
            circuit.h(0)
            circuit.h(0)

            try:
                result = tranqu.transpile(
                    circuit,
                    "qiskit",
                    "qiskit",
                    transpiler_options={"optimization_level": 1},
                )
            except ValueError as e:
                pytest.fail(f"tranqu.transpile raised an exception: {e}")

            assert result.stats.after.n_gates == 0

        def test_optimization_level_2_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(3)
            circuit.swap(0, 1)

            try:
                result = tranqu.transpile(
                    circuit,
                    "qiskit",
                    "qiskit",
                    transpiler_options={"optimization_level": 2},
                )
            except ValueError as e:
                pytest.fail(f"tranqu.transpile raised an exception: {e}")

            assert gate_count_of_type(result, "swap") == 0

        def test_optimization_level_3_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(3)
            circuit.swap(0, 2)
            circuit.swap(0, 1)
            circuit.cx(0, 1)

            try:
                result = tranqu.transpile(
                    circuit,
                    "qiskit",
                    "qiskit",
                    transpiler_options={
                        "optimization_level": 3,
                        "coupling_map": [[0, 1], [1, 2]],
                    },
                )
            except ValueError as e:
                pytest.fail(f"tranqu.transpile raised an exception: {e}")

            assert gate_count_of_type(result, "swap") == 0

        def test_invalid_optimization_level_option(self, tranqu: Tranqu):
            with pytest.raises(ValueError, match="Invalid optimization level"):
                tranqu.transpile(
                    QuantumCircuit(),
                    "qiskit",
                    "qiskit",
                    transpiler_options={"optimization_level": -1},
                )

            with pytest.raises(ValueError, match="Invalid optimization level"):
                tranqu.transpile(
                    QuantumCircuit(),
                    "qiskit",
                    "qiskit",
                    transpiler_options={"optimization_level": 4},
                )

    class TestInitialLayout:
        def test_initial_layout_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(3)
            circuit.x(0)
            circuit.y(1)
            circuit.z(2)

            result = tranqu.transpile(
                circuit,
                "qiskit",
                "qiskit",
                transpiler_options={"initial_layout": [2, 1, 0]},
            )

            expected_circuit = QuantumCircuit(3)
            expected_circuit.z(0)
            expected_circuit.y(1)
            expected_circuit.x(2)

            assert_circuits_equivalent(result.transpiled_program, expected_circuit)

        def test_invalid_initial_layout_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(3)

            with pytest.raises(
                TranspilerError,
            ):
                tranqu.transpile(
                    circuit,
                    "qiskit",
                    "qiskit",
                    transpiler_options={"initial_layout": [0]},
                )

    def test_layout_method_option(self, tranqu: Tranqu):
        circuit = QuantumCircuit(3)
        circuit.cx(0, 1)
        circuit.cx(1, 2)
        circuit.cx(0, 2)

        coupling_map = [[0, 1], [1, 2], [3, 4], [3, 6], [4, 5], [4, 6], [3, 5], [5, 6]]
        basis_gates = ["cx", "h", "t", "u"]
        seed_transpiler = 42

        transpiled_program_trivial = tranqu.transpile(
            circuit,
            "qiskit",
            "qiskit",
            transpiler_options={
                "layout_method": "trivial",
                "coupling_map": coupling_map,
                "basis_gates": basis_gates,
                "seed_transpiler": seed_transpiler,
            },
        ).transpiled_program

        transpiled_program_dense = tranqu.transpile(
            circuit,
            "qiskit",
            "qiskit",
            transpiler_options={
                "layout_method": "dense",
                "coupling_map": coupling_map,
                "basis_gates": basis_gates,
                "seed_transpiler": seed_transpiler,
            },
        ).transpiled_program

        transpiled_program_sabre = tranqu.transpile(
            circuit,
            "qiskit",
            "qiskit",
            transpiler_options={
                "layout_method": "sabre",
                "coupling_map": coupling_map,
                "basis_gates": basis_gates,
                "seed_transpiler": seed_transpiler,
            },
        ).transpiled_program

        assert transpiled_program_dense.depth() < transpiled_program_trivial.depth()
        assert transpiled_program_sabre.depth() <= transpiled_program_dense.depth()

    def test_routing_method_option(self, tranqu: Tranqu):
        circuit = QuantumCircuit(3)
        circuit.cx(0, 2)

        result = tranqu.transpile(
            circuit,
            "qiskit",
            "qiskit",
            transpiler_options={
                "coupling_map": [[0, 1], [1, 0], [1, 2], [2, 1]],
                "initial_layout": [0, 1, 2],
                "routing_method": "sabre",
                "basis_gates": ["cx", "h", "swap"],
                "seed_transpiler": 42,
            },
        )

        expected_circuit = QuantumCircuit(3)
        expected_circuit.swap(1, 2)
        expected_circuit.cx(0, 1)

        assert_circuits_equivalent(result.transpiled_program, expected_circuit)

    class TestTranslationMethod:
        def test_translation_method_option(self, tranqu: Tranqu):
            circuit = QuantumCircuit(2)
            circuit.cx(0, 1)
            circuit.x(0)
            circuit.y(0)
            circuit.z(0)
            circuit.cx(0, 1)

            basis_gates = ["u", "cx"]

            translator_result = tranqu.transpile(
                circuit,
                "qiskit",
                "qiskit",
                transpiler_options={
                    "translation_method": "translator",
                    "basis_gates": basis_gates,
                    "optimization_level": 0,
                },
            )

            synthesis_result = tranqu.transpile(
                circuit,
                "qiskit",
                "qiskit",
                transpiler_options={
                    "translation_method": "synthesis",
                    "basis_gates": basis_gates,
                    "optimization_level": 0,
                },
            )

            assert (
                translator_result.stats.after.n_gates
                > synthesis_result.stats.after.n_gates
            ), "The synthesis should have fewer gates."
            assert (
                translator_result.stats.after.depth > synthesis_result.stats.after.depth
            ), "The synthesis should have a shallower circuit."

        def test_invalid_translation_method_option(self, tranqu: Tranqu):
            with pytest.raises(
                TranspilerError,
                match="Invalid plugin name invalid_method for stage translation",
            ):
                tranqu.transpile(
                    QuantumCircuit(),
                    "qiskit",
                    "qiskit",
                    transpiler_options={"translation_method": "invalid_method"},
                )

    class TestSchedulingMethod:
        def test_scheduling_method(self, tranqu: Tranqu):
            circuit = QuantumCircuit(3)
            circuit.cx(0, 1)
            circuit.h(2)  # This gate will be scheduled

            backend = FakeSantiagoV2()

            no_scheduling_result = tranqu.transpile(
                circuit,
                "qiskit",
                "qiskit",
                transpiler_options={
                    "scheduling_method": None,
                    "optimization_level": 0,
                },
                device=backend,
                device_lib="qiskit",
            )
            asap_scheduling_result = tranqu.transpile(
                circuit,
                "qiskit",
                "qiskit",
                transpiler_options={
                    "scheduling_method": "asap",
                    "optimization_level": 0,
                },
                device=backend,
                device_lib="qiskit",
            )
            alap_scheduling_result = tranqu.transpile(
                circuit,
                "qiskit",
                "qiskit",
                transpiler_options={
                    "scheduling_method": "alap",
                    "optimization_level": 0,
                },
                device=backend,
                device_lib="qiskit",
            )

            assert not has_delay(no_scheduling_result)
            assert has_delay(asap_scheduling_result)
            assert has_delay(alap_scheduling_result)

        def test_invalid_scheduling_method(self, tranqu: Tranqu):
            with pytest.raises(
                TranspilerError,
                match="Invalid plugin name invalid_method for stage scheduling",
            ):
                tranqu.transpile(
                    QuantumCircuit(),
                    "qiskit",
                    "qiskit",
                    transpiler_options={
                        "scheduling_method": "invalid_method",
                    },
                )

    def test_instruction_durations_option(self, tranqu: Tranqu):
        circuit = QuantumCircuit(2)
        circuit.h(0)
        circuit.cx(0, 1)

        h_duration = 50
        cx_duration = 500

        target = Target(dt=1e-9)
        target.add_instruction(
            HGate(), {(0,): InstructionProperties(duration=h_duration * 1e-9)}
        )
        target.add_instruction(
            CXGate(), {(0, 1): InstructionProperties(duration=cx_duration * 1e-9)}
        )

        result = tranqu.transpile(
            circuit,
            "qiskit",
            "qiskit",
            transpiler_options={
                "scheduling_method": "alap",
                "target": target,
                "optimization_level": 0,
            },
        )

        duration = result.transpiled_program.estimate_duration(target, unit="dt")
        assert duration == h_duration + cx_duration

    def test_dt_option(self, tranqu: Tranqu):
        circuit = QuantumCircuit(2)
        circuit.h(0)
        circuit.cx(0, 1)

        backend = FakeSantiagoV2()
        default_dt = backend.configuration().dt

        default_dt_result = tranqu.transpile(
            circuit,
            "qiskit",
            "qiskit",
            transpiler_options={
                "dt": default_dt,
                "scheduling_method": "alap",
                "optimization_level": 0,
            },
            device=backend,
            device_lib="qiskit",
        )

        custom_dt_result = tranqu.transpile(
            circuit,
            "qiskit",
            "qiskit",
            transpiler_options={
                "dt": default_dt * 2,
                "scheduling_method": "alap",
                "optimization_level": 0,
            },
            device=backend,
            device_lib="qiskit",
        )

        default_duration = max(
            default_dt_result.transpiled_program.qubit_stop_time(i)
            for i in range(default_dt_result.transpiled_program.num_qubits)
        )
        custom_duration = max(
            custom_dt_result.transpiled_program.qubit_stop_time(i)
            for i in range(custom_dt_result.transpiled_program.num_qubits)
        )
        assert default_duration == custom_duration * 2


def make_oqtopus_device() -> dict:
    """Return a 3-qubit OQTOPUS device with the only coupling (0, 1).

    Returns:
        dict: The device information.
    """
    return {
        "device_id": "test_device",
        "qubits": [
            {
                "id": qubit_id,
                "fidelity": 0.99,
                "meas_error": {"prob_meas1_prep0": 0.01, "prob_meas0_prep1": 0.03},
                "gate_duration": {"x": 24, "sx": 16, "rz": 0},
            }
            for qubit_id in range(3)
        ],
        "couplings": [
            {
                "control": 0,
                "target": 1,
                "fidelity": 0.9,
                "gate_duration": {"cx": 160},
            },
        ],
        "basis_gates": ["x", "sx", "rz", "cx"],
        "supported_instructions": ["measure", "delay", "if_else"],
    }


def two_qubit_gate_qargs(result: TranspileResult) -> set[tuple[int, ...]]:
    """Return the physical qubits of the two-qubit gates in the transpiled program.

    Returns:
        set[tuple[int, ...]]: The qubit indices of each two-qubit gate.
    """
    circuit = result.transpiled_program
    return {
        tuple(circuit.find_bit(qubit).index for qubit in inst.qubits)
        for inst in circuit.data
        if inst.operation.num_qubits == 2
    }


class TestBasisGatesWithDevice:
    @staticmethod
    def bell_circuit() -> QuantumCircuit:
        circuit = QuantumCircuit(2, 2)
        circuit.h(0)
        circuit.cx(1, 0)
        circuit.measure([0, 1], [0, 1])
        return circuit

    def test_output_uses_only_requested_gates(self, tranqu: Tranqu):
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            result = tranqu.transpile(
                self.bell_circuit(),
                program_lib="qiskit",
                transpiler_lib="qiskit",
                transpiler_options={"basis_gates": ["sx", "rz", "ecr"]},
                device=make_oqtopus_device(),
                device_lib="oqtopus",
            )

        op_names = set(result.transpiled_program.count_ops())
        assert op_names <= {"sx", "rz", "ecr", "measure"}
        assert "ecr" in op_names
        assert two_qubit_gate_qargs(result) == {(0, 1)}

    def test_device_properties_are_kept(self):
        device = OqtopusToQiskitDeviceConverter().convert(make_oqtopus_device())

        target = build_target_from_device(
            device.target, basis_gates=["sx", "rz", "cx", "ecr"]
        )

        # Gates the device has keep its properties.
        assert target["sx"][0,].duration == pytest.approx(16e-9)
        assert target["sx"][0,].error == pytest.approx(0.01)
        assert target["cx"][0, 1].duration == pytest.approx(160e-9)
        assert target["cx"][0, 1].error == pytest.approx(0.1)
        # Gates the device does not have get no properties.
        assert target["ecr"][0, 1] is None
        # A gate the device has but the user did not request is not kept.
        assert "x" not in target.operation_names
        # Non-gate instructions of the device are kept.
        assert target["measure"][0,].error == pytest.approx(0.02)
        assert set(target.qargs_for_operation_name("delay")) == {(0,), (1,), (2,)}
        assert "if_else" in target.operation_names

    def test_added_two_qubit_gate_is_on_device_couplings(self):
        device = OqtopusToQiskitDeviceConverter().convert(make_oqtopus_device())

        target = build_target_from_device(device.target, basis_gates=["cz"])

        assert set(target.qargs_for_operation_name("cz")) == {(0, 1)}

    def test_added_one_qubit_gate_is_on_every_qubit(self, tranqu: Tranqu):
        device = OqtopusToQiskitDeviceConverter().convert(make_oqtopus_device())

        target = build_target_from_device(device.target, basis_gates=["h", "y", "cx"])

        for name in ["h", "y"]:
            assert set(target.qargs_for_operation_name(name)) == {(0,), (1,), (2,)}
            assert target[name][0,] is None

        result = tranqu.transpile(
            self.bell_circuit(),
            program_lib="qiskit",
            transpiler_lib="qiskit",
            transpiler_options={"basis_gates": ["h", "cx"]},
            device=make_oqtopus_device(),
            device_lib="oqtopus",
        )
        assert "h" in result.transpiled_program.count_ops()

    def test_wider_gate_is_added_as_global_instruction(self):
        device = OqtopusToQiskitDeviceConverter().convert(make_oqtopus_device())

        target = build_target_from_device(device.target, basis_gates=["ccx"])

        assert target.qargs_for_operation_name("ccx") is None

    def test_unknown_name_raises_error(self, tranqu: Tranqu):
        with pytest.raises(UnknownBasisGateError):
            tranqu.transpile(
                self.bell_circuit(),
                program_lib="qiskit",
                transpiler_lib="qiskit",
                transpiler_options={"basis_gates": ["sx", "rz", "unknown_gate"]},
                device=make_oqtopus_device(),
                device_lib="oqtopus",
            )

    def test_caller_options_are_not_modified(self, tranqu: Tranqu):
        options = {"basis_gates": ["sx", "rz", "ecr"], "optimization_level": 1}
        original = copy.deepcopy(options)

        tranqu.transpile(
            self.bell_circuit(),
            program_lib="qiskit",
            transpiler_lib="qiskit",
            transpiler_options=options,
            device=make_oqtopus_device(),
            device_lib="oqtopus",
        )

        assert options == original


def make_oqtopus_line_device() -> dict:
    """Return a 3-qubit OQTOPUS device with the couplings (0, 1) and (1, 2).

    Returns:
        dict: The device information.
    """
    device = make_oqtopus_device()
    device["couplings"].append({
        "control": 1,
        "target": 2,
        "fidelity": 0.8,
        "gate_duration": {"cx": 200},
    })
    return device


class TestCouplingMapWithDevice:
    @staticmethod
    def bell_circuit() -> QuantumCircuit:
        circuit = QuantumCircuit(2, 2)
        circuit.h(0)
        circuit.cx(0, 1)
        circuit.measure([0, 1], [0, 1])
        return circuit

    @staticmethod
    def device_target() -> Target:
        return (
            OqtopusToQiskitDeviceConverter().convert(make_oqtopus_line_device()).target
        )

    def test_output_uses_only_requested_couplings(self, tranqu: Tranqu):
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            result = tranqu.transpile(
                self.bell_circuit(),
                program_lib="qiskit",
                transpiler_lib="qiskit",
                transpiler_options={"coupling_map": [[1, 2]]},
                device=make_oqtopus_line_device(),
                device_lib="oqtopus",
            )

        assert two_qubit_gate_qargs(result) == {(1, 2)}
        assert set(result.transpiled_program.count_ops()) <= {
            "x",
            "sx",
            "rz",
            "cx",
            "measure",
        }

    def test_device_properties_are_kept(self):
        target = build_target_from_device(self.device_target(), coupling_map=[[1, 2]])

        assert set(target.qargs_for_operation_name("cx")) == {(1, 2)}
        assert target["cx"][1, 2].duration == pytest.approx(200e-9)
        assert target["cx"][1, 2].error == pytest.approx(0.2)
        # One-qubit gates and non-gate instructions of the device are kept.
        for name in ["x", "sx", "rz", "measure", "delay"]:
            assert set(target.qargs_for_operation_name(name)) == {(0,), (1,), (2,)}
        assert target["sx"][0,].duration == pytest.approx(16e-9)
        assert target["measure"][0,].error == pytest.approx(0.02)
        assert "if_else" in target.operation_names
        assert target.num_qubits == 3

    def test_coupling_not_on_device_warns_and_has_no_properties(self):
        with pytest.warns(UserWarning, match=r"not on the device: \(1, 0\), \(0, 2\)"):
            target = build_target_from_device(
                self.device_target(), coupling_map=[[0, 1], [1, 0], [0, 2]]
            )

        assert set(target.qargs_for_operation_name("cx")) == {(0, 1), (1, 0), (0, 2)}
        assert target["cx"][0, 1].duration == pytest.approx(160e-9)
        assert target["cx"][1, 0] is None
        assert target["cx"][0, 2] is None

    def test_coupling_map_object_is_accepted(self):
        target = build_target_from_device(
            self.device_target(), coupling_map=CouplingMap([[1, 2]])
        )

        assert set(target.qargs_for_operation_name("cx")) == {(1, 2)}

    def test_with_basis_gates(self, tranqu: Tranqu):
        target = build_target_from_device(
            self.device_target(),
            basis_gates=["sx", "rz", "cx", "ecr"],
            coupling_map=[[1, 2]],
        )

        assert set(target.qargs_for_operation_name("cx")) == {(1, 2)}
        assert target["cx"][1, 2].duration == pytest.approx(200e-9)
        assert set(target.qargs_for_operation_name("ecr")) == {(1, 2)}
        assert target["ecr"][1, 2] is None
        assert "x" not in target.operation_names

        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            result = tranqu.transpile(
                self.bell_circuit(),
                program_lib="qiskit",
                transpiler_lib="qiskit",
                transpiler_options={
                    "basis_gates": ["sx", "rz", "ecr"],
                    "coupling_map": [[1, 2]],
                },
                device=make_oqtopus_line_device(),
                device_lib="oqtopus",
            )
        assert "ecr" in result.transpiled_program.count_ops()
        assert two_qubit_gate_qargs(result) == {(1, 2)}

    @pytest.mark.parametrize(
        "coupling_map",
        [
            [[0, 3]],
            [[-1, 0]],
            [[1, 1]],
            [[0, 1, 2]],
        ],
    )
    def test_invalid_coupling_raises_error(self, coupling_map: list[list[int]]):
        with pytest.raises(InvalidCouplingMapError):
            build_target_from_device(self.device_target(), coupling_map=coupling_map)

    def test_caller_options_are_not_modified(self, tranqu: Tranqu):
        options = {"coupling_map": [[1, 2]], "optimization_level": 1}
        original = copy.deepcopy(options)

        tranqu.transpile(
            self.bell_circuit(),
            program_lib="qiskit",
            transpiler_lib="qiskit",
            transpiler_options=options,
            device=make_oqtopus_line_device(),
            device_lib="oqtopus",
        )

        assert options == original
