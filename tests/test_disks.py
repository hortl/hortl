"""Tests für Datenträger (Menü 8) und Dienstkonten (Menü 2 -> D)."""
import os
os.environ["HORTL_LANG"] = "de"  # Tests prüfen die deutschen Originaltexte
import json
import os
import subprocess
import tempfile
import unittest

from hortl import disks as dk
from hortl.app import App
from hortl.apply import Paths
from hortl.menus import disks as dmenu
from hortl.menus import services
from hortl.model import BackupJob, Config, Share, User
from test_menus import RecordingSystem, ScriptedUI

LSBLK = json.dumps({"blockdevices": [
    {"name": "mmcblk0", "path": "/dev/mmcblk0", "size": 32000000000, "type": "disk",
     "children": [
         {"name": "mmcblk0p1", "path": "/dev/mmcblk0p1", "size": 500000000, "type": "part",
          "fstype": "vfat", "mountpoint": "/boot/firmware", "uuid": "AAAA-1111"},
         {"name": "mmcblk0p2", "path": "/dev/mmcblk0p2", "size": 31000000000, "type": "part",
          "fstype": "ext4", "mountpoint": "/", "uuid": "root-uuid"}]},
    {"name": "sda", "path": "/dev/sda", "size": 2000000000000, "type": "disk",
     "model": "Samsung T7  ", "tran": "usb",
     "children": [{"name": "sda1", "path": "/dev/sda1", "size": 2000000000000, "type": "part",
                   "fstype": "ext4", "label": "Daten", "uuid": "data-uuid",
                   "mountpoint": None}]},
    {"name": "sdb", "path": "/dev/sdb", "size": 1000000000000, "type": "disk",
     "fstype": None, "children": []},
    {"name": "loop0", "path": "/dev/loop0", "size": 1, "type": "loop"},
]})


def ok(stdout=""):
    return subprocess.CompletedProcess([], 0, stdout, "")


class DiskCoreTest(unittest.TestCase):
    def setUp(self):
        self.vols = {v["path"]: v for v in dk.parse_lsblk(LSBLK)}

    def test_parse_and_state(self):
        self.assertNotIn("/dev/loop0", self.vols)
        self.assertEqual(dk.state(self.vols["/dev/mmcblk0p2"]), "system")
        self.assertEqual(dk.state(self.vols["/dev/mmcblk0p1"]), "system")
        self.assertEqual(dk.state(self.vols["/dev/sda"]), "parted")
        self.assertEqual(dk.state(self.vols["/dev/sda1"]), "ready")
        self.assertEqual(dk.state(self.vols["/dev/sdb"]), "empty")
        self.assertEqual(self.vols["/dev/sda1"]["disk"], "/dev/sda")
        self.assertEqual(self.vols["/dev/sda"]["model"], "Samsung T7")

    def test_data_partition_on_boot_ssd(self):
        """Pi 5 bootet von NVMe; p3 ist eine Datenpartition auf derselben SSD."""
        text = json.dumps({"blockdevices": [
            {"name": "nvme0n1", "path": "/dev/nvme0n1", "size": 1000000000000, "type": "disk",
             "children": [
                 {"name": "nvme0n1p1", "path": "/dev/nvme0n1p1", "size": 5, "type": "part",
                  "fstype": "vfat", "mountpoint": "/boot/firmware", "uuid": "b"},
                 {"name": "nvme0n1p2", "path": "/dev/nvme0n1p2", "size": 5, "type": "part",
                  "fstype": "ext4", "mountpoint": "/", "uuid": "r"},
                 {"name": "nvme0n1p3", "path": "/dev/nvme0n1p3", "size": 9, "type": "part",
                  "fstype": "ext4", "label": "daten", "uuid": "d", "mountpoint": None},
                 {"name": "nvme0n1p4", "path": "/dev/nvme0n1p4", "size": 9, "type": "part",
                  "fstype": None, "mountpoint": None}]}]})
        vols = {v["path"]: v for v in dk.parse_lsblk(text)}
        self.assertEqual(dk.state(vols["/dev/nvme0n1p1"]), "system")
        self.assertEqual(dk.state(vols["/dev/nvme0n1p2"]), "system")
        self.assertEqual(dk.state(vols["/dev/nvme0n1p3"]), "ready")      # einbindbar
        self.assertEqual(dk.state(vols["/dev/nvme0n1p4"]), "empty")
        self.assertTrue(vols["/dev/nvme0n1p4"]["system_disk"])
        self.assertEqual(dmenu.format_candidates(list(vols.values())), [])  # nie formatieren
        vols["/dev/nvme0n1p3"]["mountpoint"] = "/mnt/daten"
        self.assertEqual(dk.state(vols["/dev/nvme0n1p3"]), "mounted")    # aushängbar

    def test_format_candidates_never_system(self):
        paths = [v["path"] for v in dmenu.format_candidates(list(self.vols.values()))]
        self.assertEqual(paths, ["/dev/sda", "/dev/sdb"])
        self.vols["/dev/sda1"]["mountpoint"] = "/mnt/daten"
        paths = [v["path"] for v in dmenu.format_candidates(list(self.vols.values()))]
        self.assertEqual(paths, ["/dev/sdb"])

    def test_mountpoint_rules(self):
        self.assertEqual(dk.suggest_mountpoint(self.vols["/dev/sda1"]), "/mnt/daten")
        self.assertEqual(dk.suggest_mountpoint(self.vols["/dev/sda1"], {"/mnt/daten"}),
                         "/mnt/daten2")
        self.assertEqual(dk.suggest_mountpoint(self.vols["/dev/sdb"]), "/mnt/platte")
        self.assertIsNone(dk.check_mountpoint("/mnt/daten"))
        for bad in ("mnt/x", "/mnt", "/etc/x", "/mnt/a b", "/mnt/../etc", "/srv/"):
            self.assertIsNotNone(dk.check_mountpoint(bad), bad)
        self.assertIsNotNone(dk.check_mountpoint("/mnt/x", {"/mnt/x"}))

    def test_partition_path(self):
        self.assertEqual(dk.partition_path("/dev/sda"), "/dev/sda1")
        self.assertEqual(dk.partition_path("/dev/nvme0n1"), "/dev/nvme0n1p1")
        self.assertEqual(dk.partition_path("/dev/mmcblk1"), "/dev/mmcblk1p1")

    def test_fstab_lines(self):
        line = dk.fstab_line("u1", "/mnt/daten", "ext4", 1001)
        self.assertEqual(line.split()[:3], ["UUID=u1", "/mnt/daten", "ext4"])
        self.assertIn("nofail", line)
        self.assertNotIn("gid=", line)
        self.assertTrue(line.endswith("0  2"))
        line = dk.fstab_line("u2", "/mnt/win", "exfat", 1001)
        self.assertIn("gid=1001,umask=0007", line)
        self.assertTrue(line.endswith("0  0"))
        self.assertIn("  ntfs-3g  ", dk.fstab_line("u3", "/mnt/n", "ntfs", 5, "ntfs-3g"))
        self.assertIn(",quiet", dk.fstab_line("u4", "/mnt/f", "vfat", 5))

    def test_fstab_add_remove_roundtrip(self):
        base = "proc /proc proc defaults 0 0\nUUID=x / ext4 defaults 0 1"
        added = dk.fstab_add(base, dk.fstab_line("u1", "/mnt/daten", "ext4", 1), "Datenträger d")
        self.assertIn("# hortl: Datenträger d\nUUID=u1", added)
        self.assertEqual(dk.fstab_targets(added), ["/proc", "/", "/mnt/daten"])
        removed, n = dk.fstab_remove(added, "/mnt/daten")
        self.assertEqual(n, 1)
        self.assertEqual(removed, base + "\n")
        self.assertEqual(dk.fstab_remove(base, "/mnt/nix"), (base, 0))

    def test_usage_helpers(self):
        self.assertEqual(dk.percent_used(100, 5), 95)
        self.assertEqual(dk.percent_used(0, 0), 0)
        self.assertEqual(dk.mount_of("/mnt/daten/fotos", ["/mnt/daten", "/mnt/d", "/"]),
                         "/mnt/daten")
        self.assertEqual(dk.mount_of("/mnt/datenx/a", ["/mnt/daten", "/"]), "/")
        self.assertEqual(dk.human_size(2000000000000), "2.0 TB")

    def test_low_space_and_users_of_mount(self):
        cfg = Config(shares=[Share(name="a", path="/mnt/daten/a"),
                             Share(name="b", path="/mnt/daten/b"),
                             Share(name="c", path="/srv/c")])
        cfg.backup_jobs = [BackupJob(name="usb", kind="usb", location="/mnt/daten/hortl-backup")]
        fake = {"/mnt/daten": (100, 5), "/": (100, 50)}
        self.assertEqual(dk.low_space(cfg, ["/mnt/daten", "/"], fake.get), ["/mnt/daten 95 %"])
        self.assertEqual(dk.users_of_mount(cfg, "/mnt/daten"), (["a", "b"], ["usb"]))


class DiskSystem(RecordingSystem):
    def __init__(self, lsblk=LSBLK, fstab="UUID=x / ext4 defaults 0 1\n", mount_rc=0):
        super().__init__()
        self.lsblk, self.fstab, self.mount_rc = lsblk, fstab, mount_rc

    def block_devices(self): return self.lsblk
    def read_fstab(self): return self.fstab
    def mounts(self): return []
    def group_gid(self, name): return 1001
    def fs_available(self, name): return True
    def which(self, name): return "/sbin/" + name

    def write_fstab(self, text):
        self.calls.append(("write_fstab",))
        self.fstab = text

    def mount(self, target):
        self.calls.append(("mount", target))
        return subprocess.CompletedProcess([], self.mount_rc, "", "mount: Fehler")

    def umount(self, target):
        self.calls.append(("umount", target))
        return ok()


class DiskMenuTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        b = self.tmp.name
        self.paths = Paths(config_json=os.path.join(b, "c.json"),
                           smb_conf=os.path.join(b, "smb.conf"),
                           smb_conf_source=os.path.join(b, "smb.conf"),
                           local_include=os.path.join(b, "l.conf"),
                           backup_dir=os.path.join(b, "bk"))

    def tearDown(self):
        self.tmp.cleanup()

    def app(self, answers, system):
        return App(ScriptedUI(answers), system, self.paths, Config())

    def test_mount_writes_fstab_and_mounts(self):
        system = DiskSystem()
        app = self.app([("menu", "/dev/sda1"), ("input", "/mnt/daten"), ("yesno", True),
                        ("yesno", False)], system)  # kein Share anlegen
        dmenu.mount_menu(app)
        self.assertIn(("make_dir", "/mnt/daten"), system.calls)
        self.assertIn(("mount", "/mnt/daten"), system.calls)
        self.assertIn("UUID=data-uuid  /mnt/daten  ext4", system.fstab)
        self.assertIn("# hortl: Datenträger Daten", system.fstab)

    def test_failed_mount_restores_fstab(self):
        system = DiskSystem(mount_rc=32)
        before = system.fstab
        app = self.app([("menu", "/dev/sda1"), ("input", "/mnt/daten"), ("yesno", True)], system)
        dmenu.mount_menu(app)
        self.assertEqual(system.fstab, before)
        self.assertTrue(any("wiederhergestellt" in m for m in app.ui.messages))

    def test_format_requires_typed_device_name(self):
        system = DiskSystem()
        app = self.app([("menu", "/dev/sdb"), ("radio", "ext4"), ("input", "daten"),
                        ("input", "sda")], system)   # falscher Name
        dmenu.format_menu(app)
        self.assertFalse(any(c[0] in ("partition_disk", "make_fs") for c in system.calls))

    def test_format_usable_disk_suggests_mount(self):
        system = DiskSystem()
        app = self.app([("menu", "/dev/sda"), ("yesno", False)], system)  # "Zurück"
        dmenu.format_menu(app)
        self.assertFalse(any(c[0] in ("partition_disk", "make_fs") for c in system.calls))

    def test_format_runs_partition_and_mkfs(self):
        system = DiskSystem()
        system.dry_run = True
        app = self.app([("menu", "/dev/sdb"), ("radio", "exfat"), ("input", "media"),
                        ("input", "sdb")], system)
        dmenu.format_menu(app)
        self.assertIn(("partition_disk", "/dev/sdb"), system.calls)
        self.assertIn(("make_fs", "exfat", "/dev/sdb1", "media"), system.calls)

    def test_unmount_permanent_removes_fstab_entry(self):
        lsblk = LSBLK.replace('"mountpoint": null', '"mountpoint": "/mnt/daten"')
        fstab = dk.fstab_add("UUID=x / ext4 defaults 0 1\n",
                             dk.fstab_line("data-uuid", "/mnt/daten", "ext4", 1), "Datenträger")
        system = DiskSystem(lsblk=lsblk, fstab=fstab)
        app = self.app([("menu", "/mnt/daten"), ("radio", "dauerhaft")], system)
        dmenu.unmount_menu(app)
        self.assertIn(("umount", "/mnt/daten"), system.calls)
        self.assertNotIn("/mnt/daten", system.fstab)
        self.assertNotIn("hortl", system.fstab)

    def test_orphan_fstab_entry_offered(self):
        fstab = dk.fstab_add("", dk.fstab_line("gone", "/mnt/alt", "ext4", 1), "Datenträger")
        system = DiskSystem(fstab=fstab)
        app = self.app([("menu", "/mnt/alt"), ("yesno", True)], system)
        dmenu.unmount_menu(app)
        self.assertNotIn(("umount", "/mnt/alt"), system.calls)
        self.assertEqual(system.fstab, "")


class ServiceSystem(RecordingSystem):
    def __init__(self, members=()):
        super().__init__()
        self.members = list(members)

    def group_members(self, name): return list(self.members)
    def group_gid(self, name): return 1001
    def all_accounts(self): return [("anna", 1000), ("pi", 1000), ("paperless", 999),
                                    ("www-data", 33)]
    def unit_property(self, unit, prop): return "loaded" if unit == "paperless.service" else ""


class ServiceMenuTest(DiskMenuTest):
    def test_add_service_account(self):
        system = ServiceSystem(members=["anna"])
        app = self.app([("menu", "paperless"), ("yesno", True), ("yesno", True)], system)
        app.cfg.users.append(User(name="anna"))
        services.add(app)
        self.assertIn(("add_to_group", "paperless", "smbdata"), system.calls)
        self.assertIn(("restart_unit", "paperless.service"), system.calls)
        self.assertEqual(app.cfg.service_accounts, ["paperless"])
        self.assertEqual(Config.load(self.paths.config_json).service_accounts, ["paperless"])

    def test_accounts_lists_manual_members_but_not_samba_users(self):
        system = ServiceSystem(members=["anna", "jellyfin"])
        app = self.app([], system)
        app.cfg.users.append(User(name="anna"))
        app.cfg.service_accounts.append("paperless")
        self.assertEqual(services.accounts(app), [("jellyfin", False), ("paperless", True)])

    def test_remove_and_docker_info(self):
        system = ServiceSystem()
        app = self.app([("yesno", True)], system)
        app.cfg.service_accounts.append("paperless")
        app.cfg.shares.append(Share(name="scans", path="/mnt/daten/scans"))
        services.remove(app, "paperless")
        self.assertIn(("remove_from_group", "paperless", "smbdata"), system.calls)
        self.assertEqual(app.cfg.service_accounts, [])
        info = services.docker_info(app)
        self.assertIn("USERMAP_GID=1001", info)
        self.assertIn("/mnt/daten/scans", info)


if __name__ == "__main__":
    unittest.main()
