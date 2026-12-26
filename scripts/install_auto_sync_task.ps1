# Optional Plan B. Run only after owner approval. Never put secrets in Task Scheduler arguments.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = (Get-Command pythonw.exe -CommandType Application).Source
$name = 'SportteryQuant-Research-Sync'
if (-not [Environment]::GetEnvironmentVariable('SQ_RELAY_PRIVATE_KEY','User')) {
    throw 'Missing user environment variable SQ_RELAY_PRIVATE_KEY (base64).'
}
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
    throw 'Task already exists. No changes made.'
}
$action = New-ScheduledTaskAction -Execute $python -WorkingDirectory $root -Argument '-B -m backend.cloud_cron_sync'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 20)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -RunLevel Limited
