"""Command-line entry points for the HXY tool services."""

import argparse


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--mcp-service', '--mcp', action='store_true')
    modes.add_argument('--mcp-config', action='store_true')
    modes.add_argument('--mcp-config-json', action='store_true')
    options = parser.parse_args()
    if options.mcp_service:
        from mcp_server import main as serve_mcp

        return serve_mcp()
    from mcp_config_helper import main as print_config

    return print_config(json_only=options.mcp_config_json)


if __name__ == '__main__':
    raise SystemExit(main())
