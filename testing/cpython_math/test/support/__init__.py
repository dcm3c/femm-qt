# A stand-in for CPython's test.support: only what test_math and test_cmath use.
import unittest

verbose = False


def _identity(f):
    return f


requires_IEEE_754 = _identity
cpython_only = _identity


def requires_mac_ver(*v):
    return _identity


def requires_resource(name):
    return unittest.skip("resource %r not enabled" % name)


def bigmemtest(size, memuse, dry_run=True):
    return unittest.skip("bigmem")


def linked_to_musl():
    return False


class import_helper:
    @staticmethod
    def import_module(name):
        raise unittest.SkipTest("no %s" % name)
