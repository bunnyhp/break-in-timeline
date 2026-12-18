# From one odd file to the whole break-in

196,081 log events, four Windows machines, 33 minutes. Somebody broke in. What did they do, in which order, and what did they take?

This is a public recording: the ATT&CK evaluation of APT29, day 1, from [OTRF Security-Datasets](https://github.com/OTRF/Security-Datasets) (MIT licence). Nobody was harmed, and there is an answer key to check my result against.

## The idea

Reading 196,081 events is not possible. So `timeline.py` follows the intruder instead. I give it one bad program. A program belongs to the break-in when:

1. a program of the break-in started it,
2. it runs or opens a program that the break-in wrote before,
3. it names a server that the break-in talks to, or
4. it is a remote-control service that starts on another machine within a minute of a connection from the break-in.

Rule 2 finds the intruder again after a restart. Rule 4 follows them to the next machine.

**Result: 71 programs, 201 lines, in 7 seconds.** I looked through all 71 and found no innocent one.

## Where to start

447 programs started in these 33 minutes. I asked one question: which of them do not live in a folder of Windows, of installed programs or of the cloud provider? One: `C:\ProgramData\victim\` + a file that ends in `cod.3aka3.scr`, opened by the user with a double click.

The name begins with the invisible sign U+202E, "write from right to left". On the screen the user saw `rcs.3aka3.doc`, a Word document.

## What happened (UTC)

| Time | Machine | What the logs show | ATT&CK |
|---|---|---|---|
| 02:55:56 | SCRANTON | The user opens the fake document. 3 seconds later it talks to `192[.]168[.]0[.]5:1234` | T1204.002, T1036.002 |
| 02:56:17 | SCRANTON | PowerShell collects documents of the user into `Draft.Zip` | T1119, T1560.001 |
| 02:57:00 | SCRANTON | `monkey.png` arrives. The picture hides a script | T1105, T1027.003 |
| 02:58:18 | SCRANTON | A registry key makes the Windows backup program `sdclt.exe` start that script. It does, with administrator rights, and nobody is asked | T1548.002 |
| 02:58:45 | SCRANTON | The hidden script opens a second line to `192[.]168[.]0[.]5:443` | T1071.001 |
| 02:59:15 | SCRANTON | The registry key is deleted again | T1112 |
| 02:59:42 | SCRANTON | A zip with tools arrives: real ones from Sysinternals, and between them some that are not | T1105, T1036.005 |
| 03:01:27 | SCRANTON | The first program is stopped, then the fake document, `Draft.Zip` and the tool zip are wiped with `sdelete64.exe` | T1070.004 |
| 03:04:03 | SCRANTON | `Invoke-Discovery`: user, groups, machine, domain, Windows version, antivirus | T1082, T1033, T1069, T1518.001 |
| 03:04:15 | SCRANTON | New service "Java(TM) Virtual Machine Support Service" = `javamtsup.exe` | T1543.003 |
| 03:04:23 | SCRANTON | `hostui.lnk` in the startup folder. Its payload waits in the registry under `HKLM\SOFTWARE\Javasoft` | T1547.001, T1112 |
| 03:04:34 | SCRANTON | `accesschk.exe` writes a file `passwordsDB`. The real tool of that name never does that, and this one carries no maker's name | T1555.003 |
| 03:04:56 | SCRANTON | Private keys are exported to a `.pfx` file | T1552.004 |
| 03:05:16 | SCRANTON | PowerShell puts a thread into `lsass.exe`, the program that holds the passwords | T1003.002 |
| 03:05:53 | SCRANTON | Pictures of the screen, then the clipboard, then 15 seconds of key strokes | T1113, T1115, T1056.001 |
| 03:08:35 | SCRANTON | `OfficeSupplies.7z`: the whole download folder, with the stolen key and the pictures of the screen. It goes to the web folder `http://192[.]168[.]0[.]4/webdav` | T1560.001, T1048.003 |
| 03:09:04 | SCRANTON | A question to the domain controller: which computers are there? | T1018 |
| 03:09:23 | NASHUA | PowerShell remoting: is the same user logged in there? | T1021.006 |
| 03:10:23 | NASHUA | `C:\Windows\Temp\python.exe` arrives over the network share | T1570 |
| 03:11:18 | NASHUA | PsExec starts it. Four attempts, the last one at 03:14:42 works: the program calls `192[.]168[.]0[.]4:8443` | T1569.002 |
| 03:16:00 | NASHUA | Documents into `working.zip`, then into a second archive with a password | T1560.001 |
| 03:16:52 | NASHUA | The archives and the tools are wiped | T1070.004 |
| 03:19:14 | SCRANTON | After a restart the fake Java service runs | T1543.003 |
| 03:21:19 | SCRANTON | The user logs in, `hostui` starts, reads its payload from the registry and calls `192[.]168[.]0[.]4:443` | T1547.001 |

Every line of the tool is in `apt29-day1.md`.

## Checked against the answer key

MITRE's plan for this day has 25 steps. My timeline shows 24. The missing one is step 2.B, sending `Draft.Zip` out: the connection was open and the file was wiped later, but these logs do not say how much was sent. A network recording would. For the same reason I can only guess that `working.zip` left the second machine (the end of step 9.B).

## What I would tell the owner

- **Both machines must be built new.** Deleting the files is not enough: there are two ways back in, and one of them has its payload in the registry.
- **Change the password of this user now.** It stands in plain text in the logs, because PsExec got it on the command line. Then everything else the machine knew: saved passwords, private keys, local accounts.
- **Block** the two servers, then search all other machines for `javamtsup`, `hostui` and the key `Javasoft`.
- The domain controller was asked one question. I found no sign that the intruder went there.

## What I got wrong on the way

- My first version put all files of one folder into one line. That hid the stolen private key behind "152 more files". Now it only joins files that were written within 10 seconds.
- The theft over the web folder was missing at first. Windows does that job in a program of its own, which the intruder never started. That is why rule 3 exists.
- `wsmprovhost.exe` on NASHUA also opened the memory of `lsass.exe`. I do not count it as theft: the command at that moment was `Get-Process -IncludeUserName`, which asks every program for its user.

## Run it

```bash
python timeline.py apt29_evals_day1_manual.zip "*cod.3aka3.scr" > timeline.md
python -m unittest discover -s tests
```

Python 3.11 or newer, no packages. The zip is in `datasets/compound/apt29/day1` of the dataset (14 MB). The tool reads Sysmon events 1, 3, 8, 10, 11, 13 and 23, PowerShell 4104 and service event 7045. Without Sysmon it sees nothing.

Would my own detections have raised an alarm? That is the next project: `splunk-detections`.
