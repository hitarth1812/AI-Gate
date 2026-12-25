#!/bin/sh
set -eu
curl -fsSLo tool.sh https://get.example.com/tool-1.4.2.sh
echo "$TOOL_SHA256  tool.sh" | sha256sum -c -
sh tool.sh
