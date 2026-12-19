param([ValidateSet("api","ui")]$Service="api")
Set-Location "$PSScriptRoot/.."
python scripts/preflight.py
if ($LASTEXITCODE) { throw "Preflight failed" }
if ($Service -eq "api") {
    python -m uvicorn evidencebase.api:app --host 127.0.0.1 --port 8001
} else {
    python -m streamlit run src/evidencebase/ui.py --server.address 127.0.0.1 --server.port 8502
}
