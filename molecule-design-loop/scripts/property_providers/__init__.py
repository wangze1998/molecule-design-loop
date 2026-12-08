"""Property providers for molecule-design-loop: one interface, several sources.

The command-line entry point is ``scripts/property_provider.py``; this package
holds the parts it is made of, split by responsibility so that adding a
provider means adding a module, not editing a growing script:

* ``base``            -- statuses, evidence levels, identities, geometry digests
* ``cache``           -- the SQLite result cache and its key rules
* ``rdkit_provider``  -- geometry-free descriptors
* ``xtb_provider``    -- GFN-xTB with charge, spin and topology checks
* ``stub_provider``   -- reproducible fabricated values for tests and benchmarks
* ``fixture_provider`` -- read-only values from a cited table (literature)
* ``state``           -- frozen / demoted proxies from DESIGN_LOOP_STATE.json

See references/property-provider-protocol.md.
"""

from .fixture_provider import FixtureProvider
from .rdkit_provider import RDKitProvider
from .stub_provider import StubProvider
from .xtb_provider import XTBProvider

PROVIDER_CLASSES = {
    cls.name: cls for cls in (RDKitProvider, XTBProvider, StubProvider, FixtureProvider)
}

__all__ = ["PROVIDER_CLASSES", "FixtureProvider", "RDKitProvider", "StubProvider",
           "XTBProvider"]
