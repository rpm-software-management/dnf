# -*- coding: utf-8 -*-

# Copyright (C) 2012-2018 Red Hat, Inc.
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

import binascii
import copy
import itertools
import os
import re
import tempfile
import shutil

import hawkey
import libdnf.repo
import libdnf.transaction
import rpm

import dnf
import dnf.crypto
import dnf.exceptions
import dnf.package
import dnf.subject
import dnf.transaction

import tests.support
from tests.support import mock


class BaseTest(tests.support.TestCase):

    @staticmethod
    def _setup_packages(history):
        pkg = tests.support.MockPackage('pepper-20-0.x86_64')
        pkg._force_swdb_repoid = "main"
        history.rpm.add_install(pkg)
        history.beg("", [], [])
        for tsi in history._swdb.getItems():
            if tsi.getState() == libdnf.transaction.TransactionItemState_UNKNOWN:
                tsi.setState(libdnf.transaction.TransactionItemState_DONE)
        history.end("")
        history.close()

    def test_instance(self):
        base = tests.support.MockBase()
        self.assertIsNotNone(base)
        base.close()

    @mock.patch('dnf.rpm.detect_releasevers', lambda x: ('x', None, None))
    @mock.patch('dnf.util.am_i_root', lambda: True)
    def test_default_config_root(self):
        base = dnf.Base()
        installroot = tempfile.mkdtemp(prefix="dnf_test_installroot_")
        self.addCleanup(shutil.rmtree, installroot)
        base.conf.installroot = installroot
        base.conf.prepend_installroot("cachedir")
        self.assertIsNotNone(base.conf)
        self.assertIsNotNone(base.conf.cachedir)
        reg = re.compile('/tmp/dnf_test_installroot_.*/var/cache/dnf')
        self.assertIsNotNone(reg.match(base.conf.cachedir))
        base.close()

    @mock.patch('dnf.rpm.detect_releasevers', lambda x: ('x', None, None))
    @mock.patch('dnf.util.am_i_root', lambda: False)
    def test_default_config_user(self):
        base = dnf.Base()
        self.assertIsNotNone(base.conf)
        self.assertIsNotNone(base.conf.cachedir)
        reg = re.compile('/var/tmp/dnf-[a-zA-Z0-9_-]+')
        self.assertIsNotNone(reg.match(base.conf.cachedir))
        base.close()

    def test_reset(self):
        base = tests.support.MockBase('main')
        base.reset(sack=True, repos=False)
        self.assertIsNone(base._sack)
        self.assertLength(base.repos, 1)
        base.close()

    @mock.patch('dnf.rpm.transaction.TransactionWrapper')
    def test_ts(self, mock_ts):
        base = dnf.Base()
        self.assertEqual(base._priv_ts, None)
        ts = base._ts
        # check the setup is correct
        ts.setFlags.call_args.assert_called_with(0)
        flags = ts.setProbFilter.call_args[0][0]
        self.assertTrue(flags & rpm.RPMPROB_FILTER_OLDPACKAGE)
        self.assertFalse(flags & rpm.RPMPROB_FILTER_REPLACEPKG)
        # check file conflicts are reported:
        self.assertFalse(flags & rpm.RPMPROB_FILTER_REPLACENEWFILES)
        # check we can close the connection
        del base._ts
        self.assertEqual(base._priv_ts, None)
        ts.close.assert_called_once_with()
        base.close()

    def test_iter_userinstalled(self):
        """Test iter_userinstalled with a package installed by the user."""
        base = tests.support.MockBase()
        self._setup_packages(base.history)
        base._sack = tests.support.mock_sack('main')
        pkg, = base.sack.query().installed().filter(name='pepper')
        # reason and repo are set in _setup_packages() already
        self.assertEqual(base.history.user_installed(pkg), True)
        self.assertEqual(base.history.repo(pkg), 'main')
        base.close()

    def test_iter_userinstalled_badfromrepo(self):
        """Test iter_userinstalled with a package installed from a bad repository."""
        base = tests.support.MockBase()
        base._sack = tests.support.mock_sack('main')
        self._setup_packages(base.history)

        history = base.history
        pkg = tests.support.MockPackage('pepper-20-0.x86_64')
        pkg._force_swdb_repoid = "anakonda"
        history.rpm.add_install(pkg)
        history.beg("", [], [])
        for tsi in history._swdb.getItems():
            if tsi.getState() == libdnf.transaction.TransactionItemState_UNKNOWN:
                tsi.setState(libdnf.transaction.TransactionItemState_DONE)
        history.end("")
        history.close()

        pkg, = base.sack.query().installed().filter(name='pepper')
        self.assertEqual(base.history.user_installed(pkg), True)
        self.assertEqual(base.history.repo(pkg), 'anakonda')
        base.close()

    def test_iter_userinstalled_badreason(self):
        """Test iter_userinstalled with a package installed for a wrong reason."""
        base = tests.support.MockBase()
        base._sack = tests.support.mock_sack('main')
        self._setup_packages(base.history)

        history = base.history
        pkg = tests.support.MockPackage('pepper-20-0.x86_64')
        pkg._force_swdb_repoid = "main"
        history.rpm.add_install(pkg, reason=libdnf.transaction.TransactionItemReason_DEPENDENCY)
        history.beg("", [], [])
        for tsi in history._swdb.getItems():
            if tsi.getState() == libdnf.transaction.TransactionItemState_UNKNOWN:
                tsi.setState(libdnf.transaction.TransactionItemState_DONE)
        history.end("")
        history.close()

        pkg, = base.sack.query().installed().filter(name='pepper')
        self.assertEqual(base.history.user_installed(pkg), False)
        self.assertEqual(base.history.repo(pkg), 'main')
        base.close()


class MockBaseTest(tests.support.DnfBaseTestCase):
    """Test the Base methods that need a Sack."""

    REPOS = ["main"]
    INIT_SACK = True

    def test_add_remote_rpms(self):
        pkgs = self.base.add_remote_rpms([tests.support.TOUR_50_PKG_PATH])
        self.assertIsInstance(pkgs[0], dnf.package.Package)
        self.assertEqual(pkgs[0].name, 'tour')


class BuildTransactionTest(tests.support.DnfBaseTestCase):

    REPOS = ["updates"]

    def test_resolve(self):
        self.base.upgrade("pepper")
        self.assertTrue(self.base.resolve())
        self.base._ds_callback.assert_has_calls([
            mock.call.start(),
            mock.call.pkg_added(mock.ANY, 'ud'),
            mock.call.pkg_added(mock.ANY, 'u')
        ])
        self.assertLength(self.base.transaction, 2)


# verify transaction test helpers
HASH = "68e9ded8ea25137c964a638f12e9987c"


def mock_sack_fn():
    return (lambda base: tests.support.TestSack(tests.support.REPO_DIR, base))


@property
def ret_pkgid(self):
    return self.name


class VerifyTransactionTest(tests.support.DnfBaseTestCase):

    REPOS = ["main"]
    INIT_TRANSACTION = True

    @mock.patch('dnf.sack._build_sack', new_callable=mock_sack_fn)
    @mock.patch('dnf.package.Package._pkgid', ret_pkgid)  # neutralize @property
    def test_verify_transaction(self, unused_build_sack):
        # we don't simulate the transaction itself here, just "install" what is
        # already there and "remove" what is not.

        tsis = []

        new_pkg = self.base.sack.query().available().filter(name="pepper")[1]
        new_pkg._chksum = (hawkey.CHKSUM_MD5, binascii.unhexlify(HASH))
        new_pkg.repo = mock.Mock()
        new_pkg._force_swdb_repoid = "main"
        self.history.rpm.add_install(new_pkg)

        removed_pkg = self.base.sack.query().available().filter(name="mrkite")[0]
        removed_pkg._force_swdb_repoid = "main"
        self.history.rpm.add_remove(removed_pkg)

        self._swdb_commit(tsis)
        self.base._verify_transaction()

        pkg = self.base.history.package_data(new_pkg)
        self.assertEqual(pkg.ui_from_repo(), '@main')
        self.assertEqual(pkg.action_name, "Install")
        self.assertEqual(pkg.get_reason(), libdnf.transaction.TransactionItemReason_USER)


class InstallReasonTest(tests.support.ResultTestCase):

    REPOS = ["main"]

    def test_reason(self):
        self.base.install("mrkite")
        self.base.resolve()
        new_pkgs = self.base._transaction._get_items(dnf.transaction.PKG_INSTALL)
        pkg_reasons = [(tsi.name, tsi.reason) for tsi in new_pkgs]
        self.assertCountEqual([
            ("mrkite", libdnf.transaction.TransactionItemReason_USER),
            ("trampoline", libdnf.transaction.TransactionItemReason_DEPENDENCY)],
            pkg_reasons
        )


class InstalledMatchingTest(tests.support.ResultTestCase):

    REPOS = ["main"]

    def test_query_matching(self):
        subj = dnf.subject.Subject("pepper")
        query = subj.get_best_query(self.sack)
        inst, avail = self.base._query_matches_installed(query)
        self.assertCountEqual(['pepper-20-0.x86_64'], map(str, inst))
        self.assertCountEqual(['pepper-20-0.src'], map(str, itertools.chain.from_iterable(avail)))

    def test_selector_matching(self):
        subj = dnf.subject.Subject("pepper")
        sltr = subj.get_best_selector(self.sack)
        inst = self.base._sltr_matches_installed(sltr)
        self.assertCountEqual(['pepper-20-0.x86_64'], map(str, inst))


class CompsTest(tests.support.DnfBaseTestCase):
    # Also see test_comps.py

    REPOS = ["main"]
    COMPS = True

    def test_read_comps(self):
        self.assertLength(self.base.comps.groups, tests.support.TOTAL_GROUPS)

    def test_read_comps_disabled(self):
        self.base.repos['main'].enablegroups = False
        self.assertEmpty(self.base.read_comps())


class Goal2TransactionTest(tests.support.DnfBaseTestCase):

    REPOS = ["main", "updates"]

    def test_upgrade(self):
        self.base.upgrade("hole")
        self.assertTrue(self.base._run_hawkey_goal(self.goal, allow_erasing=False))
        ts = self.base._goal2transaction(self.goal)
        self.assertLength(ts, 3)
        tsis = list(ts)

        tsi = tsis[0]
        self.assertEqual(str(tsi.pkg), "hole-2-1.x86_64")
        self.assertEqual(tsi.action, libdnf.transaction.TransactionItemAction_UPGRADE)

        tsi = tsis[1]
        self.assertEqual(str(tsi.pkg), "hole-1-1.x86_64")
        self.assertEqual(tsi.action, libdnf.transaction.TransactionItemAction_UPGRADED)

        tsi = tsis[2]
        self.assertEqual(str(tsi.pkg), "tour-5-0.noarch")
        self.assertEqual(tsi.action, libdnf.transaction.TransactionItemAction_OBSOLETED)


class KeyImportTest(tests.support.DnfBaseTestCase):
    """Import of the package signing keys with auto_import_local_keys."""

    REPOS = ['main']
    BASE_CLI = True

    KEYURL = 'file:///etc/pki/rpm-gpg/RPM-GPG-KEY-test'
    KEYFILE = os.path.abspath(tests.support.resource_path('keys/key.pub'))

    def setUp(self):
        super(KeyImportTest, self).setUp()
        self.repo = self.base.repos['main']
        self.repo.gpgkey = [self.KEYURL]
        self.pkg = mock.Mock(_from_cmdline=False, repoid='main')
        with open(self.KEYFILE, 'rb') as keyfile:
            self.keys = dnf.crypto.rawkey2infos(keyfile)
        self.ts = mock.Mock(**{'isTsFlagSet.return_value': False,
                               'pgpImportPubkey.return_value': 0})
        self.base._priv_ts = self.ts
        self.base._sig_check_pkg = mock.Mock(return_value=(0, ''))
        for target, value in (('dnf.crypto.retrieve', self.keys),
                              ('dnf.yum.misc.keyInstalled', -1)):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _patch_auto_importable(self, value):
        patcher = mock.patch.object(libdnf.repo.Repo, 'isKeyAutoImportable',
                                    return_value=value)
        patched = patcher.start()
        self.addCleanup(patcher.stop)
        return patched

    def test_auto_import(self):
        auto_importable = self._patch_auto_importable(True)
        askcb = mock.Mock(return_value=False)

        self.base._get_key_for_package(self.pkg, askcb=askcb)

        auto_importable.assert_called_once_with(self.KEYURL)
        askcb.assert_not_called()
        self.ts.pgpImportPubkey.assert_called_once()

    def test_auto_import_assumeno(self):
        # dnf checks assumeno before it looks at the libdnf answer, so the
        # key is declined even when libdnf would allow it.
        self._patch_auto_importable(True)
        self.base.conf.assumeno = True
        askcb = mock.Mock(return_value=True)

        with self.assertRaisesRegex(dnf.exceptions.Error, 'install any keys'):
            self.base._get_key_for_package(self.pkg, askcb=askcb)

        askcb.assert_not_called()
        self.ts.pgpImportPubkey.assert_not_called()

    def test_auto_import_not_allowed(self):
        self._patch_auto_importable(False)
        askcb = mock.Mock(return_value=True)

        self.base._get_key_for_package(self.pkg, askcb=askcb)

        askcb.assert_called_once_with(self.pkg, self.keys[0].userid,
                                      self.keys[0].short_id)
        self.ts.pgpImportPubkey.assert_called_once()

    def test_auto_import_not_allowed_declined(self):
        self._patch_auto_importable(False)
        askcb = mock.Mock(return_value=False)

        with self.assertRaisesRegex(dnf.exceptions.Error, 'install any keys'):
            self.base._get_key_for_package(self.pkg, askcb=askcb)

        askcb.assert_called_once()
        self.ts.pgpImportPubkey.assert_not_called()

    def test_auto_import_key_outside_trusted_directory(self):
        # The real libdnf rule: the option is on, but the key file is not in
        # the trusted keys directory, so the key still asks for confirmation.
        self.repo.gpgkey = ['file://%s' % self.KEYFILE]
        self.repo.auto_import_local_keys = True
        askcb = mock.Mock(return_value=True)

        self.base._get_key_for_package(self.pkg, askcb=askcb)

        askcb.assert_called_once()
        self.ts.pgpImportPubkey.assert_called_once()

    def test_gpgsigcheck_unattended(self):
        # Without a terminal, gpgsigcheck() refuses to import keys unless
        # every key of the repository may be imported without asking.
        self.base._sig_check_pkg = mock.Mock(return_value=(1, ''))
        get_key = mock.Mock()
        self.base._get_key_for_package = get_key
        auto_importable = self._patch_auto_importable(False)

        with mock.patch('sys.stdin', None):
            with self.assertRaisesRegex(dnf.exceptions.Error, 'unattended'):
                self.base.gpgsigcheck([self.pkg])
            get_key.assert_not_called()

            auto_importable.return_value = True
            self.base.gpgsigcheck([self.pkg])
            get_key.assert_called_once()

            self.pkg._from_cmdline = True
            with self.assertRaisesRegex(dnf.exceptions.Error, 'unattended'):
                self.base.gpgsigcheck([self.pkg])

    def _patch_two_keys(self):
        """One keyring holding two keys, as a keyring that has been rotated
        does: an old key kept for the packages still signed with it, and the
        current one.

        The keys are accepted without asking through assumeyes rather than
        through auto_import_local_keys, so that these cases do not depend on
        how libdnf answers.
        """
        old, current = copy.copy(self.keys[0]), copy.copy(self.keys[0])
        old.id_ = '0' * 8 + 'A' * 8
        current.id_ = '0' * 8 + 'B' * 8
        self.base.conf.assumeyes = True
        for patcher in (
                mock.patch('dnf.crypto.retrieve', return_value=[old, current]),
                mock.patch.object(libdnf.repo.Repo, 'isKeyAutoImportable',
                                  create=True, return_value=False)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return old, current

    def test_refused_key_does_not_hide_a_usable_one(self):
        # librpm refuses the first key, because it is too weak for the
        # crypto policy or no longer carries a usable binding signature.
        # The second key in the same keyring is the one that signed the
        # package, so the import has to go on and reach it.
        self._patch_two_keys()
        self.ts.pgpImportPubkey.side_effect = [2, 0]

        self.base._get_key_for_package(self.pkg)

        self.assertEqual(self.ts.pgpImportPubkey.call_count, 2)

    def test_refused_key_after_a_usable_one(self):
        # The order of the keys in the keyring must not decide the outcome.
        self._patch_two_keys()
        self.ts.pgpImportPubkey.side_effect = [0, 2]

        self.base._get_key_for_package(self.pkg)

        self.assertEqual(self.ts.pgpImportPubkey.call_count, 2)

    def test_every_key_refused_still_fails(self):
        # Nothing was imported, so the failure must still be reported, and
        # with the import error rather than a message about keys that are
        # installed but wrong.
        self._patch_two_keys()
        self.ts.pgpImportPubkey.side_effect = [2, 2]

        with self.assertRaisesRegex(dnf.exceptions.Error, 'Key import failed'):
            self.base._get_key_for_package(self.pkg)

        self.assertEqual(self.ts.pgpImportPubkey.call_count, 2)


class SigCheckPkgTest(tests.support.DnfBaseTestCase):
    """Base._sig_check_pkg() result mapping for the untrusted-key case.

    Regression test for the stray `result = 1` that made an untrusted key
    (sigresult == 3) non-fatal even when no gpgkey was configured.
    https://github.com/rpm-software-management/dnf/issues/2301
    """

    REPOS = ['main']

    def setUp(self):
        super(SigCheckPkgTest, self).setUp()
        self.repo = self.base.repos['main']
        self.repo.gpgcheck = True
        self.pkg = mock.Mock(_from_cmdline=False, repoid='main')
        self.pkg.localPkg.return_value = '/tmp/pepper-20-0.x86_64.rpm'
        # _sig_check_pkg opens a read-only rpm transaction; stub it out so the
        # test never touches a real rpmdb. The signature verdict is injected
        # per-test via checkSig in _check_pkg().
        patcher = mock.patch('dnf.rpm.transaction.initReadOnlyTransaction')
        patcher.start()
        self.addCleanup(patcher.stop)

    def _check_pkg(self, sigresult):
        # sigresult is what rpmkeys/checkSig reports:
        #   0 ok, 1 NOKEY (missing), 2 damaged, 3 NOTTRUSTED, 4 not signed
        with mock.patch('dnf.rpm.miscutils.checkSig', return_value=sigresult):
            return self.base._sig_check_pkg(self.pkg)

    def test_untrusted_key_with_gpgkey_configured(self):
        # A gpgkey is configured, so importing the right key might fix it:
        # result 1 ("verification failed, but installing the key might help").
        self.repo.gpgkey = ['file:///etc/pki/rpm-gpg/RPM-GPG-KEY-test']
        result, msg = self._check_pkg(3)
        self.assertEqual(result, 1)
        self.assertIn('not trusted', msg)

    def test_untrusted_key_without_gpgkey_configured(self):
        # No gpgkey -> nothing to import -> fatal error (result 2).
        # This is the regression: before the fix a stray `result = 1`
        # overwrote the value and wrongly returned 1 here.
        self.repo.gpgkey = []
        result, msg = self._check_pkg(3)
        self.assertEqual(result, 2)
        self.assertIn('not trusted', msg)
