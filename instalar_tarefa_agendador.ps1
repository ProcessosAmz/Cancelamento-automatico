# Registra no Agendador de Tarefas do Windows a tarefa que roda o agendador
# do cancelamento automatico a cada 5 minutos (rodar_agendador.bat).
#
# Instalar:  powershell -ExecutionPolicy Bypass -File .\instalar_tarefa_agendador.ps1
# Remover:   powershell -ExecutionPolicy Bypass -File .\instalar_tarefa_agendador.ps1 -Remover
#
# A tarefa roda com o seu usuario e so enquanto voce estiver logada no
# Windows (o computador precisa estar ligado e com sua sessao aberta, pode
# estar bloqueado). Se uma execucao ainda estiver rodando (lote grande), a
# proxima checagem e ignorada ate ela terminar.
param([switch]$Remover)

$identidade = [Security.Principal.WindowsIdentity]::GetCurrent()
$principalAtual = New-Object Security.Principal.WindowsPrincipal($identidade)
if (-not $principalAtual.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $argumentos = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Remover) { $argumentos += " -Remover" }
    $processo = Start-Process -FilePath "powershell.exe" -ArgumentList $argumentos -Verb RunAs -PassThru -Wait
    exit $processo.ExitCode
}

$nome = "Cancelamento automatico - agendador"
$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$bat = Join-Path $pasta "rodar_agendador.bat"

if ($Remover) {
    if (Get-ScheduledTask -TaskName $nome -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $nome -Confirm:$false
    }
    Write-Output "Tarefa '$nome' removida."
    return
}

if (-not (Test-Path $bat)) { throw "Nao encontrei $bat" }

$pythonBase = (Get-Command python.exe -ErrorAction SilentlyContinue)
if (-not $pythonBase) { throw "Python nao encontrado no PATH. Instale o Python 3.11+ e marque 'Add python.exe to PATH'." }
$venvPython = Join-Path $pasta "venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    & python.exe -m venv (Join-Path $pasta "venv")
    if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o ambiente virtual." }
}
& $venvPython -m pip install -r (Join-Path $pasta "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependencias." }

$acao = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/d /c `"$bat`"" -WorkingDirectory $pasta
$gatilhoInicio = New-ScheduledTaskTrigger -AtStartup
$gatilhoRotina = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
$config = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero)
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest

Register-ScheduledTask -TaskName $nome -Action $acao -Trigger @($gatilhoInicio, $gatilhoRotina) -Settings $config -Principal $principal `
    -Description "Executa autonomamente o agendador a cada 5 minutos e no horario configurado em agendamentos.json. Log: saidas\agendador.log" `
    -Force -ErrorAction Stop | Out-Null

Write-Output "Tarefa '$nome' registrada: roda $bat a cada 5 minutos."
Write-Output "Log: $pasta\saidas\agendador.log"
