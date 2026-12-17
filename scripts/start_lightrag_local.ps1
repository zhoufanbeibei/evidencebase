$runtime = Join-Path $PSScriptRoot "..\..\lightrag-runtime"
New-Item -ItemType Directory -Force -Path $runtime | Out-Null
$env:OPENAI_API_KEY = $env:DASHSCOPE_API_KEY
$env:LLM_MODEL = "qwen-plus"
$env:EMBEDDING_MODEL = "text-embedding-v3"
$env:EMBEDDING_DIM = "1024"
$env:LLM_BINDING_HOST = "https://dashscope.aliyuncs.com/compatible-mode/v1"
$env:EMBEDDING_BINDING_HOST = $env:LLM_BINDING_HOST
$exe = "C:\Users\58468\.conda\envs\evidencebase\Scripts\lightrag-server.exe"
Start-Process -FilePath $exe -ArgumentList @(
    "--host", "127.0.0.1", "--port", "9621",
    "--llm-binding", "openai", "--embedding-binding", "openai",
    "--working-dir", $runtime
) -WindowStyle Hidden
Start-Sleep -Seconds 12
(Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:9621/health" -TimeoutSec 5).StatusCode
