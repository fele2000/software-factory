# Starts n8n (without Docker) in its own window and the runner in this one.
# Stop the runner with Ctrl+C and n8n by closing its window.
$home8n = Join-Path $HOME ".software-factory-n8n"
$env:N8N_USER_FOLDER = Join-Path $home8n "data"
$env:N8N_LISTEN_ADDRESS = "127.0.0.1"
$env:N8N_DIAGNOSTICS_ENABLED = "false"
$node = Join-Path $home8n "node24\node_modules\node\bin\node.exe"
$n8n = Join-Path $home8n "app\node_modules\n8n\bin\n8n"
Start-Process $node -ArgumentList "`"$n8n`"", "start"
python (Join-Path $PSScriptRoot "runner\runner.py")
