# MarkItDown-MCP

> [!IMPORTANT]
> The MarkItDown-MCP package is meant for **local use**, with local trusted agents. In particular, when running the MCP server with Streamable HTTP or SSE, it binds to `localhost` by default, and is not exposed to other machines on the network or Internet. In this configuration, it is meant to be a direct alternative to the STDIO transport, which may be more convenient in some cases. DO NOT bind the server to other interfaces unless you understand the [security implications](#security-considerations) of doing so.


[![PyPI](https://img.shields.io/pypi/v/markitdown-mcp.svg)](https://pypi.org/project/markitdown-mcp/)
![PyPI - Downloads](https://img.shields.io/pypi/dd/markitdown-mcp)
[![Built by AutoGen Team](https://img.shields.io/badge/Built%20by-AutoGen%20Team-blue)](https://github.com/microsoft/autogen)

The `markitdown-mcp` package provides a lightweight STDIO, Streamable HTTP, and SSE MCP server for calling MarkItDown.

It exposes one tool: `convert_to_markdown(uri)`, where uri can be any `http:`, `https:`, `file:`, or `data:` URI.

## Installation

To install the package, use pip:

```bash
pip install markitdown-mcp
```

## Usage

To run the MCP server, using STDIO (default), use the following command:


```bash
markitdown-mcp
```

To run the MCP server, using Streamable HTTP and SSE, use the following command:

```bash
markitdown-mcp --http --host 127.0.0.1 --port 3001
```

## Running in Docker

To run `markitdown-mcp` in Docker, build the Docker image using the provided Dockerfile:
```bash
docker build -t markitdown-mcp:latest .
```

And run it using:
```bash
docker run -it --rm markitdown-mcp:latest
```
This will be sufficient for remote URIs. To access local files, you need to mount the local directory into the container. For example, if you want to access files in `/home/user/data`, you can run:

```bash
docker run -it --rm -v /home/user/data:/workdir markitdown-mcp:latest
```

Once mounted, all files under data will be accessible under `/workdir` in the container. For example, if you have a file `example.txt` in `/home/user/data`, it will be accessible in the container at `/workdir/example.txt`.

## Accessing from Claude Desktop

It is recommended to use the Docker image when running the MCP server for Claude Desktop.

Follow [these instructions](https://modelcontextprotocol.io/quickstart/user#for-claude-desktop-users) to access Claude's `claude_desktop_config.json` file.

Edit it to include the following JSON entry:

```json
{
  "mcpServers": {
    "markitdown": {
      "command": "docker",
      "args": [
        "run",
        "--rm",
        "-i",
        "markitdown-mcp:latest"
      ]
    }
  }
}
```

If you want to mount a directory, adjust it accordingly:

```json
{
  "mcpServers": {
    "markitdown": {
      "command": "docker",
      "args": [
        "run",
        "--rm",
        "-i",
        "-v",
        "/home/user/data:/workdir",
        "markitdown-mcp:latest"
      ]
    }
  }
}
```

## Accessing from the Claude Android app

The Android app cannot launch a local STDIO server. To use MarkItDown from Android, deploy its Streamable HTTP endpoint to Render and configure Auth0 as the OAuth provider. The server validates Auth0 access tokens and only accepts the Auth0 user configured in `MARKITDOWN_AUTH0_ALLOWED_SUB`.

### Configure Auth0

1. Create an Auth0 API with the identifier `https://YOUR-SERVICE.onrender.com/mcp`, signing algorithm **RS256**, and the `convert:document` permission.
2. Enable the Auth0 dynamic client registration / client ID metadata features required for Claude custom connectors.
3. Configure an Auth0 login connection for your account and note your user's Auth0 ID (the `sub` claim, such as `auth0|...`).

### Deploy to Render

Create a Render Web Service from this repository using the Dockerfile in `packages/markitdown-mcp`. Set its start command to:

```text
--http --host 0.0.0.0 --port 10000
```

In the service's environment settings, add:

```text
MARKITDOWN_PUBLIC_URL=https://YOUR-SERVICE.onrender.com
MARKITDOWN_AUTH0_ISSUER=https://YOUR-AUTH0-DOMAIN/
MARKITDOWN_AUTH0_AUDIENCE=https://YOUR-SERVICE.onrender.com/mcp
MARKITDOWN_AUTH0_ALLOWED_SUB=YOUR-AUTH0-USER-ID
```

Use the exact issuer URL shown by Auth0, including its trailing slash. The audience must exactly match the Render URL plus `/mcp`. The server refuses to bind to a non-localhost interface unless all four settings are present and valid.

In Claude's web app, add a custom connector using `https://YOUR-SERVICE.onrender.com/mcp` and complete the Auth0 sign-in. The connector is then available in the Android app using the same Claude account.

Files on an Android device are not automatically available to a remote server. To convert a file, make it reachable by the server, for example through an HTTPS URL. Do not mount sensitive files into a public service.

## Debugging

To debug the MCP server you can use the `MCP Inspector` tool.

```bash
npx @modelcontextprotocol/inspector
```

You can then connect to the inspector through the specified host and port (e.g., `http://localhost:5173/`).

If using STDIO:
* select `STDIO` as the transport type,
* input `markitdown-mcp` as the command, and
* click `Connect`

If using Streamable HTTP:
* select `Streamable HTTP` as the transport type,
* input `http://127.0.0.1:3001/mcp` as the URL, and
* click `Connect`

If using SSE:
* select `SSE` as the transport type,
* input `http://127.0.0.1:3001/sse` as the URL, and
* click `Connect`

Finally:
* click the `Tools` tab,
* click `List Tools`,
* click `convert_to_markdown`, and
* run the tool on any valid URI.

## Security Considerations

HTTP and SSE authentication is optional for local use and can be enabled with the Auth0 configuration described above. Without authentication configured, the server refuses to bind to non-localhost interfaces. Even on localhost, other local processes and users may be able to access it. The `convert_to_markdown` tool can read files and fetch network resources available to the server process, so use a sandbox with the narrowest necessary permissions. Do not expose the HTTP or SSE transports to other interfaces without configuring and testing authentication first.

Although MarkItDown enforces some resource limits, callers are responsible for configuring process or sandbox limits to protect against resource exhaustion.

## Trademarks

This project may contain trademarks or logos for projects, products, or services. Authorized use of Microsoft
trademarks or logos is subject to and must follow
[Microsoft's Trademark & Brand Guidelines](https://www.microsoft.com/en-us/legal/intellectualproperty/trademarks/usage/general).
Use of Microsoft trademarks or logos in modified versions of this project must not cause confusion or imply Microsoft sponsorship.
Any use of third-party trademarks or logos are subject to those third-party's policies.
