from qiskit import QuantumCircuit  # type: ignore[import-untyped]
from qiskit import transpile as qiskit_transpile  # type: ignore[import-untyped]
from qiskit.providers.backend import BackendV2  # type: ignore[import-untyped]

from tranqu.transpile_result import TranspileResult

from .qiskit_device_target import build_target_from_device
from .qiskit_layout_mapper import QiskitLayoutMapper
from .qiskit_stats_extractor import QiskitStatsExtractor
from .transpiler import Transpiler


class QiskitTranspiler(Transpiler):
    """Transpile quantum circuits using Qiskit.

    It optimizes quantum circuits using Qiskit's `transpile()` function.
    """

    def __init__(self, program_lib: str) -> None:
        super().__init__(program_lib)
        self._stats_extractor = QiskitStatsExtractor()
        self._layout_mapper = QiskitLayoutMapper()

    def transpile(
        self,
        program: QuantumCircuit,
        options: dict | None = None,
        device: BackendV2 | None = None,
    ) -> TranspileResult:
        """Transpile the specified quantum circuit and return a TranspileResult.

        Args:
            program (QuantumCircuit): The quantum circuit to transpile.
            options (dict, optional): Transpilation options.
                Defaults to an empty dictionary.
            device (BackendV2, optional): The target device for transpilation.
                Defaults to None.

        Returns:
            TranspileResult: An object containing the transpilation result,
                including the transpiled quantum circuit, statistics,
                and the mapping of virtual qubits to physical qubits.

        """
        # Copy the options so that the caller's dict is not modified.
        options_dict = dict(options or {})
        if device is not None:
            basis_gates = options_dict.pop("basis_gates", None)
            coupling_map = options_dict.pop("coupling_map", None)
            if basis_gates is not None or coupling_map is not None:
                # Qiskit drops the device's gate errors and durations when it gets
                # `backend` together with `basis_gates` or `coupling_map`,
                # so pass a Target built from them instead.
                options_dict["target"] = build_target_from_device(
                    device.target, basis_gates=basis_gates, coupling_map=coupling_map
                )
            else:
                options_dict["backend"] = device

        transpiled_program = qiskit_transpile(program, **options_dict)

        stats = {
            "before": self._stats_extractor.extract_stats_from(program),
            "after": self._stats_extractor.extract_stats_from(transpiled_program),
        }
        mapping = self._layout_mapper.create_mapping_from_layout(transpiled_program)

        return TranspileResult(transpiled_program, stats, mapping)
