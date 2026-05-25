"""MCP (Model Context Protocol) integrations for GST-IA.

MCPs are invoked by the API layer after job completion — the core library
(gst_ia_core) has no MCP dependencies.  Each MCP accepts injected external
clients so they can be tested without live credentials.
"""
