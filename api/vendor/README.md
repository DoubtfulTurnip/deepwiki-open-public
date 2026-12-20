# AdalFlow wheel for CVE-2025-69872

AdalFlow 1.1.4 depends on DiskCache 5.6.3 and uses it for generator-response
caching. This local build replaces that cache with a process-local LRU cache
and removes the DiskCache dependency. Generator responses are discarded on
restart. DeepWiki's separate wiki, repository and index storage is unaffected.

The wheel retains AdalFlow's original licence and credits. To rebuild it on
Linux, install `wheel==0.45.1` and run `python api/vendor/build_adalflow_wheel.py`.
The script verifies the upstream wheel's SHA-256 before patching it. Run
`poetry -C api lock` to record the rebuilt wheel's checksum.

Return to the upstream release once its dependency graph and its response
cache no longer use the affected DiskCache implementation.
