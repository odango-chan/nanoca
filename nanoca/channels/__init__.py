"""NanoCA-owned channel packages.

Channel descriptors stay dependency-free and are loaded through the upstream
``nanobot.channels`` entry-point discovery; channel runtime modules are only
imported when a channel is actually enabled. The Stage A external channel
fixture lives in :mod:`nanoca.channels.fixture`.
"""
