"""
Tests for claude-session-sync.py (macOS).

Each test builds a fake home folder in a temporary directory and runs the script
against it with HOME pointed there, so the real Claude data is never read or
written.

    python3 -m unittest discover -s tests -v
"""

import importlib.util
import json
import os
import plistlib
import resource
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / 'claude-session-sync.py'

ACC_A = 'aaaaaaaa-0000-0000-0000-000000000001'
ACC_B = 'bbbbbbbb-0000-0000-0000-000000000002'
ORG_A = 'aaaaaaaa-1111-0000-0000-000000000001'
ORG_B = 'bbbbbbbb-1111-0000-0000-000000000002'

S1 = '11111111-0000-0000-0000-000000000000'
S2 = '22222222-0000-0000-0000-000000000000'
CLI1 = 'c1c1c1c1-0000-0000-0000-000000000000'
CLI1_REWOUND = 'c1c1c1c1-9999-0000-0000-000000000000'
CLI2 = 'c2c2c2c2-0000-0000-0000-000000000000'


@unittest.skipUnless(sys.platform == 'darwin', 'claude-session-sync.py is macOS only')
class SyncTest(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.data = self.home / 'Library' / 'Application Support' / 'Claude'
        self.root = self.data / 'claude-code-sessions'
        self.backups = self.data / 'claude-code-sessions-backups'
        self.projects = self.home / '.claude' / 'projects' / '-tmp-project'
        self.org_a = self.root / ACC_A / ORG_A
        self.org_b = self.root / ACC_B / ORG_B
        self.org_a.mkdir(parents=True)
        self.org_b.mkdir(parents=True)
        self.projects.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    # ---- helpers ----

    def run_script(self, *argv, code=0, max_file=None):
        """max_file caps how many bytes one file may hold, so a bigger write
        stops part-way, as it does on a full disk."""
        env = dict(os.environ, HOME=str(self.home))
        env.pop('CLAUDE_CONFIG_DIR', None)
        limit = max_file and (lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (max_file, max_file)))
        r = subprocess.run([sys.executable, str(SCRIPT), *argv],
                           capture_output=True, text=True, env=env, preexec_fn=limit)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return r.stdout

    def load_module(self, *argv):
        """Import the script with HOME pointed at the fake home, for cases that
        need something to happen in the middle of a run."""
        spec = importlib.util.spec_from_file_location('claude_session_sync', SCRIPT)
        m = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, HOME=str(self.home)):
            os.environ.pop('CLAUDE_CONFIG_DIR', None)
            spec.loader.exec_module(m)
        self.assertEqual(m.SESSION_ROOT, self.root)      # never the real data
        m.args = m.parse_args(list(argv))
        return m

    def snapshots(self):
        return sorted(p.name for p in self.backups.iterdir() if not p.name.startswith('.'))

    def transcript(self, cli_id, text='{"type":"user"}\n'):
        p = self.projects / f'{cli_id}.jsonl'
        p.write_text(text, encoding='utf-8')
        return p

    def index(self, org, session_id, cli_id, activity=1000, title='Untitled', **extra):
        data = {
            'sessionId': f'local_{session_id}',
            'cliSessionId': cli_id,
            'title': title,
            'cwd': '/tmp/project',
            'createdAt': 500,
            'lastActivityAt': activity,
        }
        data.update(extra)
        p = org / f'local_{session_id}.json'
        p.write_text(json.dumps(data), encoding='utf-8')
        return p

    @staticmethod
    def load(path):
        return json.loads(path.read_text(encoding='utf-8'))

    # ---- tests ----

    def test_copies_missing_entries_both_ways(self):
        t1 = self.transcript(CLI1)
        t2 = self.transcript(CLI2)
        self.index(self.org_a, S1, CLI1, title='only in A')
        self.index(self.org_b, S2, CLI2, title='only in B')

        out = self.run_script('sync')

        self.assertIn('copied 2, updated 0', out)
        self.assertEqual(self.load(self.org_b / f'local_{S1}.json')['title'], 'only in A')
        self.assertEqual(self.load(self.org_a / f'local_{S2}.json')['title'], 'only in B')
        # Nothing is removed and transcripts are untouched.
        self.assertTrue((self.org_a / f'local_{S1}.json').exists())
        self.assertTrue((self.org_b / f'local_{S2}.json').exists())
        self.assertEqual(t1.read_text(encoding='utf-8'), '{"type":"user"}\n')
        self.assertEqual(t2.read_text(encoding='utf-8'), '{"type":"user"}\n')

    def test_second_run_changes_nothing(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)
        self.run_script('sync')

        out = self.run_script('sync')

        self.assertIn('copied 0, updated 0, unchanged 2', out)

    def test_dry_run_writes_nothing(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)

        out = self.run_script('sync', '--dry-run')

        self.assertIn('dry run: would copy 1', out)
        self.assertNotIn('Restart Claude Desktop', out)     # nothing was written
        self.assertFalse((self.org_b / f'local_{S1}.json').exists())
        self.assertFalse(self.backups.exists())

    def test_orphans_are_skipped_unless_requested(self):
        self.index(self.org_a, S1, CLI1)          # no transcript on disk

        out = self.run_script('sync')
        self.assertIn('copied 0', out)
        self.assertFalse((self.org_b / f'local_{S1}.json').exists())

        out = self.run_script('sync', '--include-orphans')
        self.assertIn('copied 1', out)
        self.assertTrue((self.org_b / f'local_{S1}.json').exists())

    def test_deleted_conversation_is_not_brought_back(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)
        (self.org_b / f'deleted_{S1}').write_text('1700000000000', encoding='utf-8')

        out = self.run_script('sync')

        self.assertIn('deleted-here 1', out)
        self.assertFalse((self.org_b / f'local_{S1}.json').exists())
        # The deletion is not propagated to the account that still has it.
        self.assertTrue((self.org_a / f'local_{S1}.json').exists())

    def test_rewind_updates_other_account_and_keeps_its_own_tool_keys(self):
        self.transcript(CLI1)
        self.transcript(CLI1_REWOUND)
        self.index(self.org_a, S1, CLI1_REWOUND, activity=2000, title='after rewind',
                   enabledMcpTools={'a-tool': True},
                   toolSurfaceSnapshot={'from': 'A'})
        self.index(self.org_b, S1, CLI1, activity=1000, title='before rewind',
                   enabledMcpTools={'b-tool': True})

        out = self.run_script('sync')

        self.assertIn('updated 1', out)
        b = self.load(self.org_b / f'local_{S1}.json')
        self.assertEqual(b['cliSessionId'], CLI1_REWOUND)
        self.assertEqual(b['title'], 'after rewind')
        self.assertEqual(b['lastActivityAt'], 2000)
        # B keeps its own value, and does not inherit a key it never had.
        self.assertEqual(b['enabledMcpTools'], {'b-tool': True})
        self.assertNotIn('toolSurfaceSnapshot', b)
        # The newer copy is left as it was.
        a = self.load(self.org_a / f'local_{S1}.json')
        self.assertEqual(a['enabledMcpTools'], {'a-tool': True})
        self.assertEqual(a['cliSessionId'], CLI1_REWOUND)

    def test_older_copy_does_not_overwrite_newer(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1, activity=1000, title='old')
        self.index(self.org_b, S1, CLI1, activity=3000, title='new')

        self.run_script('sync')

        self.assertEqual(self.load(self.org_b / f'local_{S1}.json')['title'], 'new')
        self.assertEqual(self.load(self.org_a / f'local_{S1}.json')['title'], 'new')

    def test_backup_then_restore(self):
        self.transcript(CLI1)
        self.transcript(CLI1_REWOUND)
        self.index(self.org_a, S1, CLI1_REWOUND, activity=2000, title='after rewind')
        self.index(self.org_b, S1, CLI1, activity=1000, title='before rewind')

        self.run_script('sync')
        snaps = [p for p in self.backups.iterdir() if p.is_dir()]
        self.assertEqual(len(snaps), 1)
        self.assertEqual(self.load(self.org_b / f'local_{S1}.json')['title'], 'after rewind')

        self.run_script('restore', '--backup-name', snaps[0].name)

        self.assertEqual(self.load(self.org_b / f'local_{S1}.json')['title'], 'before rewind')
        # Restore snapshots the state it replaced.
        self.assertEqual(len([p for p in self.backups.iterdir() if p.is_dir()]), 2)

    def test_no_backup_flag(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)

        self.run_script('sync', '--no-backup')

        self.assertTrue((self.org_b / f'local_{S1}.json').exists())
        self.assertFalse(self.backups.exists())

    def test_single_account_does_nothing(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)
        (self.root / ACC_B / ORG_B).rmdir()
        (self.root / ACC_B).rmdir()

        out = self.run_script('sync')

        self.assertIn('nothing to mirror yet', out)
        self.assertFalse(self.backups.exists())

    def test_account_without_org_folder_is_skipped(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)
        self.org_b.rmdir()

        out = self.run_script('sync')

        self.assertIn('has no org folder yet', out)
        self.assertEqual(list((self.root / ACC_B).iterdir()), [])

    def test_list_marks_missing_transcript_and_writes_nothing(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1, title='has transcript')
        self.index(self.org_a, S2, CLI2, title='lost transcript')

        out = self.run_script('list')

        lines = {l.strip() for l in out.splitlines()}
        self.assertTrue(any(l.startswith('!') and 'lost transcript' in l for l in lines), out)
        self.assertFalse(any(l.startswith('!') and 'has transcript' in l for l in lines), out)
        self.assertEqual(list(self.org_b.iterdir()), [])
        self.assertFalse(self.backups.exists())

    # ---- data safety ----

    def test_unreadable_entry_is_not_overwritten(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)
        broken = self.org_b / f'local_{S1}.json'
        broken.write_text('{"title": "half writ', encoding='utf-8')

        out = self.run_script('sync', '--no-backup')

        self.assertIn('unreadable, skipped', out)
        self.assertEqual(broken.read_text(encoding='utf-8'), '{"title": "half writ')

    def test_entry_of_unexpected_shape_does_not_stop_the_sync(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)
        for i, text in enumerate(('', '[]', 'null', '{"lastActivityAt": "soon"}', '{"cliSessionId": 5}')):
            (self.org_a / f'local_bad{i}.json').write_text(text, encoding='utf-8')

        out = self.run_script('sync')

        self.assertEqual(out.count('unreadable, skipped'), 5, out)
        self.assertEqual([p.name for p in self.org_b.iterdir()], [f'local_{S1}.json'])

    def during_backup(self, action):
        """Run a sync in which the app does something between the scan and the
        first write."""
        m = self.load_module('sync')
        with mock.patch.object(m, 'new_backup', action):
            m.invoke_sync()

    def test_source_that_breaks_after_the_scan_is_not_copied_over_a_good_entry(self):
        self.transcript(CLI1)
        a = self.index(self.org_a, S1, CLI1, activity=2000, title='newer')
        b = self.index(self.org_b, S1, CLI1, activity=1000, title='good')

        self.during_backup(lambda: a.write_text('{"title": "half writ', encoding='utf-8'))

        self.assertEqual(self.load(b)['title'], 'good')

    def test_entry_the_app_advanced_after_the_scan_is_kept(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1, activity=2000, title='from A')
        b = self.index(self.org_b, S1, CLI1, activity=1000, title='old B')

        self.during_backup(lambda: self.index(self.org_b, S1, CLI1, activity=5000, title='app wrote this'))

        self.assertEqual(self.load(b)['title'], 'app wrote this')

    def test_entry_the_app_created_after_the_scan_is_kept(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1, activity=2000, title='from A')
        b = self.org_b / f'local_{S1}.json'

        self.during_backup(lambda: self.index(self.org_b, S1, CLI1, activity=5000, title='app wrote this'))

        self.assertEqual(self.load(b)['title'], 'app wrote this')

    def test_conversation_deleted_after_the_scan_is_not_brought_back(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1, activity=2000)
        b = self.index(self.org_b, S1, CLI1, activity=1000)

        self.during_backup(b.unlink)

        self.assertFalse(b.exists())

    def test_two_syncs_at_once_do_not_share_a_temp_file(self):
        self.transcript(CLI1)
        a = self.index(self.org_a, S1, CLI1, activity=2000, title='newer')
        b = self.index(self.org_b, S1, CLI1, activity=1000, title='old')
        m = self.load_module('sync')
        real, nested = os.replace, []

        def replace(src, dst):
            if not nested:                  # the other sync runs right here
                nested.append(True)
                m.update_index(a, b)
            real(src, dst)

        with mock.patch.object(m.os, 'replace', replace):
            m.update_index(a, b)

        self.assertEqual(self.load(b)['title'], 'newer')
        self.assertEqual([p.name for p in self.org_b.iterdir()], [b.name])

    def test_full_disk_leaves_no_partial_entry(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1, padding='x' * 50000)

        out = self.run_script('sync', '--no-backup', code=1, max_file=4096)

        self.assertIn('failed 1', out)
        self.assertEqual(list(self.org_b.iterdir()), [])

    def test_failed_backup_stops_the_sync_and_is_never_restored(self):
        self.transcript(CLI1)
        a = self.index(self.org_a, S1, CLI1)
        self.run_script('backup')
        good = self.snapshots()
        self.index(self.org_a, S1, CLI1, title='current', padding='x' * 50000)

        self.run_script('sync', code=1, max_file=4096)

        self.assertEqual(list(self.org_b.iterdir()), [])
        self.assertEqual(self.snapshots(), good)
        self.run_script('restore')
        self.assertEqual(self.load(a)['title'], 'Untitled')

    def test_restore_that_runs_out_of_disk_keeps_the_current_entry(self):
        a = self.index(self.org_a, S1, CLI1, title='in snapshot', padding='x' * 50000)
        self.run_script('backup')
        self.index(self.org_a, S1, CLI1, title='current')

        self.run_script('restore', code=1, max_file=4096)

        self.assertEqual(self.load(a)['title'], 'current')

    def test_restoring_the_oldest_snapshot_does_not_prune_it_first(self):
        a = self.index(self.org_a, S1, CLI1, title='oldest')
        self.run_script('backup')
        (self.backups / self.snapshots()[0]).rename(self.backups / '20250101-000000')
        self.index(self.org_a, S1, CLI1, title='current')
        self.run_script('backup')

        self.run_script('restore', '--backup-name', '20250101-000000', '--keep-backups', '2')

        self.assertEqual(self.load(a)['title'], 'oldest')
        self.assertIn('20250101-000000', self.snapshots())

    def test_keep_backups_zero_still_keeps_the_snapshot_just_taken(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)

        self.run_script('sync', '--keep-backups', '0')

        self.assertEqual(len(self.snapshots()), 1)

    def test_folders_the_tool_did_not_make_are_not_snapshots(self):
        a = self.index(self.org_a, S1, CLI1, title='in snapshot')
        self.run_script('backup')
        for name in ('0-mine', 'zzz-mine'):         # sort before and after every snapshot
            (self.backups / name).mkdir()
        self.index(self.org_a, S1, CLI1, title='current')

        self.run_script('restore', '--keep-backups', '1')

        self.assertEqual(self.load(a)['title'], 'in snapshot')
        self.assertTrue((self.backups / '0-mine').is_dir())

    def test_title_with_half_an_emoji_is_updated(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1, activity=2000, title='ti\u1ebfng Vi\u1ec7t \ud83d')
        b = self.index(self.org_b, S1, CLI1, activity=1000)

        out = self.run_script('sync')

        self.assertIn('updated 1', out)
        self.assertEqual(self.load(b)['title'], 'ti\u1ebfng Vi\u1ec7t \ud83d')

    def test_read_only_folder_does_not_stop_the_other_accounts(self):
        self.transcript(CLI1)
        self.index(self.org_a, S1, CLI1)
        org_c = self.root / 'cccccccc-0000-0000-0000-000000000003' / 'org'
        org_c.mkdir(parents=True)
        self.org_b.chmod(0o555)
        try:
            out = self.run_script('sync', code=1)
        finally:
            self.org_b.chmod(0o755)

        self.assertIn('copied 1, updated 0, unchanged 1, failed 1', out)
        self.assertTrue((org_c / f'local_{S1}.json').exists())

    def test_watch_sees_a_change_made_while_it_was_syncing(self):
        self.transcript(CLI1)
        self.transcript(CLI2)
        self.index(self.org_a, S1, CLI1)
        m = self.load_module('watch', '--no-backup')
        real, runs, ticks = m.invoke_sync, [], []

        def sync():
            real()
            runs.append(True)
            if len(runs) == 1:                 # the app writes just after our scan
                self.index(self.org_a, S2, CLI2)

        def sleep(_):
            ticks.append(True)
            if len(ticks) == 1:
                self.index(self.org_a, S1, CLI1, activity=2000)
            if len(ticks) > 20:
                raise KeyboardInterrupt

        with mock.patch.object(m, 'invoke_sync', sync), mock.patch.object(m.time, 'sleep', sleep):
            m.invoke_watch()

        self.assertTrue((self.org_b / f'local_{S2}.json').exists())
        self.assertLess(len(runs), 5)          # settles instead of chasing its own copies

    def test_login_agent_takes_a_backup_like_any_other_run(self):
        m = self.load_module('--install-agent')
        with mock.patch.object(m.subprocess, 'run', return_value=mock.Mock(returncode=0)):
            m.install_agent()

        plist = plistlib.loads((self.home / 'Library/LaunchAgents/local.claude-session-sync.plist').read_bytes())
        self.assertEqual(plist['ProgramArguments'][2:], ['sync'])


if __name__ == '__main__':
    unittest.main()
