"""
Tests for claude-session-sync.py (macOS).

Each test builds a fake home folder in a temporary directory and runs the script
against it with HOME pointed there, so the real Claude data is never read or
written.

    python3 -m unittest discover -s tests -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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

    def run_script(self, *argv):
        env = dict(os.environ, HOME=str(self.home))
        env.pop('CLAUDE_CONFIG_DIR', None)
        r = subprocess.run([sys.executable, str(SCRIPT), *argv],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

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


if __name__ == '__main__':
    unittest.main()
