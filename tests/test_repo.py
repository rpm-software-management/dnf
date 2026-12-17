# -*- coding: utf-8 -*-

# Copyright (C) 2026 Red Hat, Inc.
#
# This copyrighted material is made available to anyone wishing to use,
# modify, copy, or redistribute it subject to the terms and conditions of
# the GNU General Public License v.2, or (at your option) any later version.
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY expressed or implied, including the implied warranties of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU General
# Public License for more details.  You should have received a copy of the
# GNU General Public License along with this program; if not, see
# <https://www.gnu.org/licenses/>.  Any Red Hat trademarks that are
# incorporated in the source code or documentation are not subject to the GNU
# General Public License and may only be used or replicated with the express
# permission of Red Hat, Inc.
#

from __future__ import absolute_import
from __future__ import unicode_literals

import dnf.repo

import tests.support
from tests.support import mock


class KeyImportDeclinedTest(tests.support.TestCase):
    """A repository records whether its key import prompt was refused.

    fill_sack() needs to tell a repository that could not be reached from one
    whose signature could not be verified, because skip_if_unavailable covers
    only the first.
    """

    def setUp(self):
        self.repo = tests.support.MockRepo('test', tests.support.FakeConf())

    def _import(self, answer):
        self.repo._key_import = mock.Mock()
        self.repo._key_import._confirm.return_value = answer
        return self.repo._callbacks.repokeyImport(
            'id', 'userid', 'fingerprint', 'url', 0)

    def test_declined_import_is_recorded(self):
        self.assertFalse(self.repo._key_import_declined)
        self.assertFalse(self._import(False))
        self.assertTrue(self.repo._key_import_declined)

    def test_accepted_import_is_not_recorded(self):
        self.assertTrue(self._import(True))
        self.assertFalse(self.repo._key_import_declined)

    def test_load_clears_a_previous_decline(self):
        """The flag describes the most recent load, not any earlier one."""
        self.repo._key_import_declined = True
        self.repo._repo = mock.Mock()
        self.repo._repo.load.return_value = False
        self.repo.load()
        self.assertFalse(self.repo._key_import_declined)
