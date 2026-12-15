"""NanoCA external channel fixture (Stage A only, not SBI).

Import :mod:`nanoca.channels.fixture.plugin` for the dependency-free channel
descriptor (``PLUGIN``). The runtime, factory and config live in their own
modules so plugin discovery never imports the runtime or executor.
"""
