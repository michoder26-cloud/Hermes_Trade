#!/bin/bash
# MCP Server wrapper for Hermes Agent
# Calls the MT5 MCP Server inside Docker container via stdio
sg docker -c "docker exec -i --user abc mt5-mcp bash -c 'export WINEPREFIX=/config/.wine && wine /config/.wine/drive_c/Python312/python.exe -c \"import sys; sys.path.insert(0, \\\"Z:/opt/mcp-mt5/src\\\"); from mcp_mt5 import main; main()\"'"
