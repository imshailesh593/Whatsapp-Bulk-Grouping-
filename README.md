# WhatsApp Group Adder

A Windows app that adds contacts from a file to WhatsApp groups through WhatsApp Web.

## Before you use it

- **Ban risk.** WhatsApp's terms do not allow automation. Bulk adding can get your number restricted or banned. Pacing lowers the risk but does not remove it.
- **Consent.** Add only people who have agreed. Group members can see each other's numbers. For minors, get a parent's consent.
- **Consider alternatives.** For one-way updates, a WhatsApp Channel or Community with a join link needs no bulk adding.
- **Maturity.** WhatsApp Web changes its page from time to time. Login and the search-only trial run have worked on the real site. Adding members and creating groups have not yet been confirmed there, so test with a few numbers first.

## Requirements

- Windows 10 or 11, 64-bit
- Google Chrome or Microsoft Edge
- A phone with WhatsApp, to scan the QR code

## Install

Run `WhatsAppGroupAdder_Setup_<version>.exe`. It installs for the current user, with no admin password. Python is not needed.

The installer is not included in this repository; see [Build](#build). It is unsigned, so Windows may show "Windows protected your PC". If you trust where the file came from, click **More info**, then **Run anyway**.

## Prepare your contacts

Supported files: `.xlsx`, `.xlsm`, `.csv`, `.txt` and `.vcf`.

For Excel or CSV, use a column for the number and, optionally, one for the name:

| Name | Mobile Number |
|---|---|
| Test Student | 9876543210 |

A text file can hold one number per line. The app accepts Indian mobile numbers, with or without `+91`. Duplicates are removed and rejected rows are listed.

WhatsApp usually finds only **saved contacts**. If the numbers are not on the phone yet, load the file, tick the people, click **Save phone contacts (.vcf)...**, import that file on the phone and wait for WhatsApp to sync.

### Exporting contacts from an iPhone

1. Turn on Contacts under **Settings > your name > iCloud**.
2. Open [icloud.com/contacts](https://www.icloud.com/contacts) on a computer.
3. Select the contacts and choose **Export vCard**.

## Use

1. Click **Log in to WhatsApp** and scan the QR code (on the phone: **Linked devices**). The login is remembered.
2. Click **Load contacts file...**.
3. Tick people. To narrow the list, type in **Show names containing**, then click **Select shown**. Ticked people stay ticked when the filter changes. **Clear** unticks everyone.
4. Enter the **Group name** exactly. You need permission to add members to it.
5. Leave **Trial run** ticked and click **Add to group**. This searches only and adds nobody.
6. Untick **Trial run** and click **Add to group** again to add them.

Do not click in the browser window while it is working. **Stop** takes effect after the current batch.

### Splitting a long list into several groups

Tick **Split into numbered groups** and set **Students per group** (default 1000, maximum 1023).

With the group name `Batch 2026`, the app fills `Batch 2026 1`, then `Batch 2026 2`, and so on, creating groups that do not exist.

- A group is created only when at least one of its contacts is found.
- A trial run does not test the final group creation steps.
- Only members recorded in the report count towards the limit. If a group already has other members, set a lower number.
- The app does not change group settings. Set "only admins can send messages" yourself if you need it.

### Pacing

**Max per run** is 30 by default. People are added 5 at a time, with at least a minute between batches. Run it again later to continue. These values are cautious guesses, not published WhatsApp limits.

## Reports

Results are saved to `Documents\WhatsApp Group Adder\report.csv`. **Open reports folder** takes you there.

| Status | Meaning |
|---|---|
| `added` | Checked after adding: they are in the group |
| `already_member` | They were already in the group |
| `dry_run_found` | Found during a trial run; not added |
| `not_found` | Not found: not saved, not synced or not on WhatsApp |
| `several_matches` | The search matched more than one contact, so none was picked |
| `not_confirmed_check_group` | Check the group; they may need an invite link |

People recorded as `added` or `already_member` are skipped next time. Keep the report: without it the app forgets who is where. Close it in Excel while the app is running.

## Troubleshooting

| Problem | What to do |
|---|---|
| Many `not_found` | Check the contacts are saved on the phone and synced |
| The browser does not start | Close other copies of the app, and check Chrome or Edge is installed |
| `Stopped: ...` | Look at `error.png` in the reports folder. If a button or box was not found, update `SEL` at the top of `add_to_group.py` |

`error.png` and reports contain names and numbers. Blur or remove them before sharing.

## Uninstall

Uninstall from Windows **Settings > Apps**. It asks whether to remove the saved WhatsApp login. Reports are kept. On a shared computer, also remove the device under **Linked devices** on the phone.

## Run from source

Requires Python (tested with 3.12).

```
pip install playwright openpyxl
python app.py
```

There is also a command line version, which adds to existing groups only (no splitting or group creation). It saves `report.csv` in the current folder.

```
python add_to_group.py students.xlsx --vcf students.vcf
python add_to_group.py students.xlsx --group "Batch A" --dry-run
python add_to_group.py students.xlsx --group "Batch A"
```

Run `python add_to_group.py --help` for all options.

## Build

Install [Inno Setup 6](https://jrsoftware.org/isinfo.php), then run in PowerShell:

```
.\build_installer.ps1 -Version 1.0.0
```

This creates the app and the installer in `dist\`. To build only the app, run `build_exe.bat`.
