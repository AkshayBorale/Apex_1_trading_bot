"""Provider-specific historical data adapters.

Each subpackage adapts one public archive into the canonical APEX models.  The
adapters are offline: transport is injected by the caller, so nothing here
opens a socket and the core package stays auditable.
"""
