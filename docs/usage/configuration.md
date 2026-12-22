# Saving and Loading Configuration

Tranqu can save its registrations (transpilers, program converters, device converters, and program/device types) to a YAML file and load them again.
Use this to share a set of custom transpilers and converters, or to start Tranqu with a fixed configuration.

## Save

`save()` writes every registered object, including the built-in ones, to a YAML file.

```python
from tranqu import Tranqu

tranqu = Tranqu()
tranqu.save(config_path="tranqu.yaml")
```

- `config_path` is a required keyword argument.
- The file is written atomically: Tranqu serializes the whole configuration first, writes it to a temporary file in the same directory, and then replaces the target file.
  If saving fails, an existing file is left unchanged.
- The permissions of an existing file are kept.

## Load

There are two ways to load a configuration file.

```python
from tranqu import Tranqu

# Create a Tranqu instance from a configuration file.
tranqu = Tranqu(config_path="tranqu.yaml")

# Replace the registrations of an existing instance.
tranqu = Tranqu()
tranqu.load(config_path="tranqu.yaml")
```

- Loading **replaces all registrations**. The built-in components are **not** added automatically.
  To keep the built-in components, include them in the file (the output of `Tranqu().save()` contains all of them).
- `Tranqu(config_path=...)` registers only what the file contains.
- If loading fails, the instance keeps its previous registrations.
- Unknown top-level keys are ignored.

!!! warning "Load only trusted files"
    Loading a configuration file imports the modules named in it and creates instances of the classes named in it.
    Importing a module runs its top-level code.
    Load only files from a trusted source.

## File format

The root of the file is a mapping with the following keys. Every key is optional.

| Key | Type | Registration method |
|---|---|---|
| `program_converters` | list | `register_program_converter()` |
| `device_converters` | list | `register_device_converter()` |
| `transpilers` | mapping (library name → entry) | `register_transpiler()` |
| `program_types` | mapping (library name → entry) | `register_program_type()` |
| `device_types` | mapping (library name → entry) | `register_device_type()` |
| `default_transpiler_lib` | string | `register_default_transpiler_lib()` |

### `program_converters` / `device_converters`

Each item of the list registers one converter.

| Field | Required | Description |
|---|---|---|
| `from` | yes | The source library (`from_program_lib` / `from_device_lib`). |
| `to` | yes | The target library (`to_program_lib` / `to_device_lib`). |
| `class` | yes | The import path of the converter class. It must be a subclass of `ProgramConverter` / `DeviceConverter`. |
| `args` | no | Keyword arguments passed to the class constructor. |

A pair of `from` and `to` may appear only once.

### `transpilers`

The key is the transpiler library name (`transpiler_lib`).

| Field | Required | Description |
|---|---|---|
| `class` | yes | The import path of the transpiler class. It must be a subclass of `Transpiler`. |
| `args` | no | Keyword arguments passed to the class constructor. |

### `program_types` / `device_types`

The key is the library name (`program_lib` / `device_lib`).

| Field | Required | Description |
|---|---|---|
| `type` | yes | The import path of the type used for automatic library detection. |

### `default_transpiler_lib`

The name of the default transpiler library. It is written only when a default is registered.

### Class paths

`class` and `type` are written as `<module>.<ClassName>`, for example `tranqu.transpiler.QiskitTranspiler`.
Tranqu imports `<module>` and takes `<ClassName>` from it.

- The class must be defined at the top level of an importable module.
  Nested classes and classes defined in `__main__` (a script run directly) cannot be loaded from another process.
- Built-in classes are written with their public package path, for example `tranqu.device_converter.OqtopusToQiskitDeviceConverter`.

### `args`

`args` holds the keyword arguments used to create the instance again: Tranqu calls `ClassName(**args)`.

- Pass them with the `args` argument of `register_transpiler()`, `register_program_converter()`, or `register_device_converter()`.
  They must match how the instance was constructed, and they must be YAML-serializable (strings, numbers, booleans, `None`, lists, and mappings).
  A value that cannot be written to YAML raises `TypeError` at registration.
- If `args` is omitted at registration, Tranqu stores `{"program_lib": <value>}` when the instance has a string `program_lib` attribute (as the built-in transpilers do), and no arguments otherwise.
- `args={}` stores no arguments, even when the instance has a `program_lib` attribute.
- `args` is omitted from the file when it is empty.

Only the constructor arguments are saved. A state set on an instance after its construction is not saved.

## Example: built-in configuration

`Tranqu().save(config_path="tranqu.yaml")` writes the following file.

```yaml
program_converters:
- from: openqasm3
  to: qiskit
  class: tranqu.program_converter.Openqasm3ToQiskitProgramConverter
- from: openqasm3
  to: qiskit-passes
  class: tranqu.program_converter.Openqasm3ToQiskitProgramConverter
- from: openqasm3
  to: tket
  class: tranqu.program_converter.Openqasm3ToTketProgramConverter
- from: qiskit
  to: openqasm3
  class: tranqu.program_converter.QiskitToOpenqasm3ProgramConverter
- from: qiskit-passes
  to: openqasm3
  class: tranqu.program_converter.QiskitToOpenqasm3ProgramConverter
- from: qiskit
  to: tket
  class: tranqu.program_converter.QiskitToTketProgramConverter
- from: tket
  to: openqasm3
  class: tranqu.program_converter.TketToOpenqasm3ProgramConverter
- from: tket
  to: qiskit
  class: tranqu.program_converter.TketToQiskitProgramConverter
device_converters:
- from: oqtopus
  to: qiskit
  class: tranqu.device_converter.OqtopusToQiskitDeviceConverter
- from: oqtopus
  to: ouqu-tp
  class: tranqu.device_converter.OqtopusToOuquTpDeviceConverter
- from: qiskit
  to: ouqu-tp
  class: tranqu.device_converter.QiskitToOuquTpDeviceConverter
- from: qiskit
  to: tket
  class: tranqu.device_converter.QiskitToTketDeviceConverter
transpilers:
  qiskit:
    class: tranqu.transpiler.QiskitTranspiler
    args:
      program_lib: qiskit
  ouqu-tp:
    class: tranqu.transpiler.OuquTpTranspiler
    args:
      program_lib: openqasm3
  tket:
    class: tranqu.transpiler.TketTranspiler
    args:
      program_lib: tket
program_types:
  qiskit:
    type: qiskit.QuantumCircuit
  tket:
    type: pytket.Circuit
device_types:
  qiskit:
    type: qiskit.providers.BackendV2
```

## Example: custom components

The following file registers a custom transpiler `EnigmaTranspiler` with its converters, together with the Qiskit components it needs.
The custom classes are defined in an importable module `enigma_tranqu` (see [Using Custom Transpilers and Converters](custom.ipynb)).

```yaml
program_converters:
- from: qiskit
  to: enigma
  class: enigma_tranqu.QiskitToEnigmaProgramConverter
- from: enigma
  to: qiskit
  class: enigma_tranqu.EnigmaToQiskitProgramConverter
  args:
    keep_measurements: true
device_converters:
- from: qiskit
  to: enigma
  class: enigma_tranqu.QiskitToEnigmaDeviceConverter
transpilers:
  qiskit:
    class: tranqu.transpiler.QiskitTranspiler
    args:
      program_lib: qiskit
  enigma:
    class: enigma_tranqu.EnigmaTranspiler
    args:
      program_lib: enigma
      optimization: aggressive
program_types:
  qiskit:
    type: qiskit.QuantumCircuit
  enigma:
    type: enigma_tranqu.EnigmaCircuit
device_types:
  qiskit:
    type: qiskit.providers.BackendV2
default_transpiler_lib: enigma
```

This file corresponds to the following registrations.

```python
from qiskit import QuantumCircuit
from qiskit.providers import BackendV2
from tranqu import Tranqu
from tranqu.transpiler import QiskitTranspiler

from enigma_tranqu import (
    EnigmaCircuit,
    EnigmaToQiskitProgramConverter,
    EnigmaTranspiler,
    QiskitToEnigmaDeviceConverter,
    QiskitToEnigmaProgramConverter,
)

tranqu = Tranqu(config_path="empty.yaml")  # an empty mapping: {}
tranqu.register_program_converter(
    "qiskit", "enigma", QiskitToEnigmaProgramConverter()
)
tranqu.register_program_converter(
    "enigma",
    "qiskit",
    EnigmaToQiskitProgramConverter(keep_measurements=True),
    args={"keep_measurements": True},
)
tranqu.register_device_converter("qiskit", "enigma", QiskitToEnigmaDeviceConverter())
tranqu.register_transpiler("qiskit", QiskitTranspiler(program_lib="qiskit"))
tranqu.register_transpiler(
    "enigma",
    EnigmaTranspiler(program_lib="enigma", optimization="aggressive"),
    args={"program_lib": "enigma", "optimization": "aggressive"},
)
tranqu.register_program_type("qiskit", QuantumCircuit)
tranqu.register_program_type("enigma", EnigmaCircuit)
tranqu.register_device_type("qiskit", BackendV2)
tranqu.register_default_transpiler_lib("enigma")
```

