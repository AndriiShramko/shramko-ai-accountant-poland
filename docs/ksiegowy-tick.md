# ksiegowy-tick: the free daily gate

`scripts/tick/ksiegowy_tick.py` wakes no language model and spends no tokens. Once a day it lists the statutory deadlines of a Polish JDG and, 5 and 3 days before one, sends the owner a Telegram message with what is due and what the ledger does not show as done. A run missed while the computer was off is made up on the next one. A failed delivery is retried on the next run. The message carries no amounts and no account numbers.

## Settings
In the private config `~/.shramko_ksiegowy.yaml`:
```yaml
telegram_env: /path/to/config.env     # TELEGRAM_BOT_TOKEN=… and TELEGRAM_CHAT_ID=…
```
The environment wins over the file. The token goes only into the request.

## Check before installing
```powershell
python scripts\tick\ksiegowy_tick.py --check                       # the bot answers, nothing is sent
python scripts\tick\ksiegowy_tick.py --dry-run --today 2026-11-15  # the message of that day, nothing is sent or remembered
```

## Install on Windows
One command in PowerShell, as the user who owns the ledger. It starts daily at 08:00 and catches up after a missed start:
```powershell
$repo = 'C:\dev\shramko-ai-accountant-poland'
$py = (Get-Command python).Source
Register-ScheduledTask -TaskName 'ShramkoAIAccountant-Tick' `
  -Action (New-ScheduledTaskAction -Execute $py -Argument "`"$repo\scripts\tick\ksiegowy_tick.py`"" -WorkingDirectory $repo) `
  -Trigger (New-ScheduledTaskTrigger -Daily -At 08:00) `
  -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 5))
```
Check: `Start-ScheduledTask -TaskName 'ShramkoAIAccountant-Tick'`, then `Get-ScheduledTaskInfo -TaskName 'ShramkoAIAccountant-Tick'` shows `LastTaskResult` 0, and `<ledger_home>/tick/heartbeat.json` has a fresh time. Remove: `Unregister-ScheduledTask -TaskName 'ShramkoAIAccountant-Tick'`.

## What counts as done
The ledger: for the 25th, `JPK_V7M`, `VAT-UE` when the close has EU lines, and a paid `vat` payment when the close has VAT to pay; for ZUS, a `DRA` with its UPO and a paid `zus` payment; for PIT, a paid `pit` payment; `PIT-36` and `JPK_PKPIR` by their UPO. Everything else is reminded, KPiR entries among them. Without a ledger every deadline is reminded. After a deadline, an item the ledger can check and does not show as done is reminded every day («ПРОСРОЧЕНО на N дн.») for 60 days; this needs a ledger.

The free ZUS month is added with `--rws <YYYY-MM>` in the task arguments while the application is still open.
