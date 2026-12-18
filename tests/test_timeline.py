import datetime as dt
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import timeline  # noqa: E402


def sysmon(second, n, host, guid, **fields):
    t = dt.datetime(2026, 1, 1, 10) + dt.timedelta(seconds=second)
    return {"SourceName": "Microsoft-Windows-Sysmon", "EventID": n, "Hostname": f"{host}.example.test", "EventTime": str(t - dt.timedelta(hours=5)),
            "UtcTime": f"{t}.000", "ProcessGuid": guid, **fields}


def start(second, host, guid, parent, image, command=""):
    return sysmon(second, 1, host, guid, ParentProcessGuid=parent, ParentImage=f"C:\\{parent}.exe", Image=image, CommandLine=command or image, ProcessId=guid)


LOGS = [
    start(0, "A", "early", "services", "C:\\ProgramData\\dropper.exe"),                    # before the break-in wrote a file of that name: innocent
    start(10, "A", "word", "explorer", "C:\\Program Files\\winword.exe"),
    start(10, "A", "first", "explorer", "C:\\Users\\me\\report.scr"),
    start(11, "A", "shell", "first", "C:\\Windows\\cmd.exe"),
    sysmon(12, 11, "A", "shell", TargetFilename="C:\\ProgramData\\dropper.exe"),
    sysmon(13, 3, "A", "shell", SourceIp="10.0.0.1", DestinationIp="203.0.113.9", DestinationPort="443", Initiated="true"),
    start(14, "A", "web", "svchost", "C:\\Windows\\rundll32.exe", "rundll32.exe davclnt.dll http://203.0.113.9/share"),
    start(14, "A", "other", "svchost", "C:\\Windows\\rundll32.exe", "rundll32.exe davclnt.dll http://203.0.113.99/share"),
    sysmon(19, 3, "B", "browser", SourceIp="10.0.0.2", DestinationIp="198.51.100.7", DestinationPort="443", Initiated="true"),
    sysmon(20, 3, "A", "shell", SourceIp="10.0.0.1", DestinationIp="10.0.0.2", DestinationPort="5985", Initiated="true"),
    start(22, "B", "remote", "svchost", "C:\\Windows\\wsmprovhost.exe"),
    start(900, "B", "admin", "svchost", "C:\\Windows\\wsmprovhost.exe"),                   # nobody from the break-in connected then
    start(950, "A", "again", "services", "C:\\ProgramData\\dropper.exe"),                  # after the restart
]


class Timeline(unittest.TestCase):
    def setUp(self):
        self.file = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory())) / "logs.json"
        self.file.write_text("\n".join(map(json.dumps, reversed(LOGS))), encoding="utf-8")

    def test_each_rule_finds_its_program_and_innocents_stay_out(self):
        events, total = timeline.load(self.file)
        bad = timeline.follow(events, "*\\report.scr")
        self.assertEqual(total, len(LOGS))
        self.assertEqual(bad, {"first": "the start", "shell": "started by first.exe", "web": "names 203[.]0[.]113[.]9, a server of the break-in",
                               "remote": "PowerShell from another machine", "again": "uses dropper, written by the break-in"})

    def test_lines_are_in_order_and_addresses_cannot_be_clicked(self):
        events, _ = timeline.load(self.file)
        lines = timeline.timeline(events, timeline.follow(events, "*\\report.scr"))
        self.assertEqual([(line[2], line[3]) for line in lines], [
            ("report.scr", "start"), ("cmd.exe", "start"), ("cmd.exe", "writes"), ("cmd.exe", "connects to"), ("rundll32.exe", "start"),
            ("cmd.exe", "connects to"), ("wsmprovhost.exe", "start"), ("dropper.exe", "start")])
        self.assertEqual(lines[5][4], "10.0.0.2:5985 B")
        self.assertEqual(timeline.safe("http://203.0.113.9/x, version 10.0.18362.1"), "http://203[.]0[.]113[.]9/x, version 10.0.18362.1")


if __name__ == "__main__":
    unittest.main()
