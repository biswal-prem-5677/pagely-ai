import os
import shutil
import tempfile
import time
import unittest

# RFC 6238 Appendix B: SHA-1 secret is the ASCII string "12345678901234567890"
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
GOOD = "correct-Horse-9battery"


class AuthCase(unittest.TestCase):
    def setUp(self):
        self.old = {k: os.environ.get(k) for k in ("PAGELY_DATA_DIR", "PAGELY_MASTER_KEY")}
        self.tmp = tempfile.mkdtemp(prefix="pglauth_")
        os.environ["PAGELY_DATA_DIR"] = self.tmp
        os.environ.pop("PAGELY_MASTER_KEY", None)
        from pagely import auth, config, db

        config.invalidate_settings_cache()
        db.init_db()
        self.auth = auth
        self._iters = auth.ITERATIONS
        auth.ITERATIONS = 1000                                   # fast tests; the production default is asserted separately

    def tearDown(self):
        self.auth.ITERATIONS = self._iters
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        from pagely import config

        config.invalidate_settings_cache()

    def admin(self, name="asha"):
        return self.auth.create_user(name, GOOD, "admin")


class TestTotp(unittest.TestCase):
    def test_rfc6238_published_vectors(self):
        from pagely import auth

        for t, eight in ((59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"), (1234567890, "89005924"), (2000000000, "69279037")):
            self.assertEqual(auth._hotp(RFC_SECRET, t // 30, 8), eight, t)
            self.assertEqual(auth.totp(RFC_SECRET, at=t), eight[-6:], t)                        # our 6-digit codes are the standard's, truncated

    def test_window_and_replay_protection(self):
        from pagely import auth

        t = 1_700_000_000
        code = auth.totp(RFC_SECRET, at=t)
        step = auth.verify_totp(RFC_SECRET, code, at=t)
        self.assertEqual(step, t // 30)
        self.assertEqual(auth.verify_totp(RFC_SECRET, code, at=t + 30), t // 30)               # one step of clock drift is allowed
        self.assertIsNone(auth.verify_totp(RFC_SECRET, code, at=t + 90))                        # but not more
        self.assertIsNone(auth.verify_totp(RFC_SECRET, code, at=t, last_step=step))             # a used code cannot be replayed
        for bad in ("", "12345", "abcdef", "1234567", None):
            self.assertIsNone(auth.verify_totp(RFC_SECRET, bad, at=t))
        self.assertEqual(auth.verify_totp(RFC_SECRET, f"{code[:3]} {code[3:]}", at=t), t // 30)  # spaces as typed from an app are fine

    def test_provisioning_uri_is_standard(self):
        from pagely import auth

        uri = auth.provisioning_uri("asha.k", "ABC234", "Pagely AI")
        self.assertTrue(uri.startswith("otpauth://totp/Pagely%20AI:asha.k?secret=ABC234&issuer=Pagely%20AI"))
        self.assertEqual(len(auth.new_totp_secret()), 32)


class TestPasswords(AuthCase):
    def test_hashing_policy_and_production_cost(self):
        a = self.auth
        h = a.hash_password(GOOD)
        self.assertTrue(a.verify_password(GOOD, h))
        self.assertFalse(a.verify_password(GOOD + "x", h))
        self.assertFalse(a.verify_password(GOOD, h[:-3] + "AAA"))
        self.assertFalse(a.verify_password(GOOD, "garbage"))
        self.assertNotEqual(a.hash_password(GOOD), h)                                            # per-password random salt
        self.assertFalse(a.needs_rehash(a.hash_password(GOOD, iterations=1000)))                 # ITERATIONS is 1000 inside this test
        a.ITERATIONS = self._iters
        self.assertGreaterEqual(a.ITERATIONS, 600_000)
        self.assertTrue(a.needs_rehash(a.hash_password(GOOD, iterations=1000)))                  # old cost parameters are upgraded on next login
        for pw, why in (("short", "10"), ("asha-is-my-name1", "username"), ("password123", "easy"), ("aaaaaaaaaaaa", "easy")):
            self.assertIsNotNone(a.validate_password(pw, "asha"), why)
        self.assertIsNone(a.validate_password(GOOD, "asha"))

    def test_self_service_password_change(self):
        a = self.auth
        self.admin()
        with self.assertRaises(a.AuthError):
            a.change_password("asha", "wrong-current-1", GOOD + "2")                              # must know the current password
        with self.assertRaises(a.AuthError):
            a.change_password("asha", GOOD, "short")                                              # new one must pass the policy
        with self.assertRaises(a.AuthError):
            a.change_password("asha", GOOD, GOOD)                                                 # and differ
        a.change_password("asha", GOOD, GOOD + "2")
        self.assertFalse(a.authenticate("asha", GOOD).ok)
        self.assertTrue(a.authenticate("asha", GOOD + "2").ok)
        self.assertTrue(a.verify_user_password("asha", GOOD + "2"))
        self.assertFalse(a.verify_user_password("nobody", GOOD))


class TestUsersAndRoles(AuthCase):
    def test_create_validate_and_never_expose_secrets(self):
        a = self.auth
        u = self.admin()
        self.assertEqual((u["username"], u["role"], u["mfa"]), ("asha", "admin", False))
        listed = a.list_users()
        self.assertEqual(len(listed), 1)
        self.assertFalse({"pw_hash", "totp_secret"} & set(listed[0]))
        for args in (("ab", GOOD, "admin"), ("bad name", GOOD, "admin"), ("bob", GOOD, "root"), ("bob", "short", "viewer"), ("asha", GOOD, "viewer")):
            with self.assertRaises(a.AuthError, msg=str(args)):
                a.create_user(*args)
        self.assertEqual(a.create_user(" Bob ", GOOD, "viewer")["username"], "bob")             # normalised

    def test_permissions_by_role(self):
        a = self.auth
        self.assertTrue(all(a.can("admin", p) for p in a.PERMS["admin"]))
        for perm in ("settings", "keys", "users", "audit", "data"):
            self.assertFalse(a.can("editor", perm), perm)
        self.assertTrue(a.can("editor", "documents") and a.can("editor", "faq"))
        self.assertEqual(a.PERMS["support"], {"tickets", "insights"})
        self.assertFalse(a.can("viewer", "documents") or a.can("viewer", "tickets"))
        self.assertFalse(a.can(None, "insights") or a.can("nobody", "insights"))

    def test_the_last_active_admin_cannot_be_removed(self):
        a = self.auth
        self.admin("asha")
        for fn in (lambda: a.set_role("asha", "viewer"), lambda: a.set_disabled("asha", True), lambda: a.delete_user("asha")):
            with self.assertRaises(a.AuthError):
                fn()
        a.create_user("ravi", GOOD, "admin")
        a.set_role("asha", "editor")                                                              # fine once another admin exists
        with self.assertRaises(a.AuthError):
            a.delete_user("ravi")                                                                  # ...but ravi is now the last one


class TestSignIn(AuthCase):
    def test_success_and_generic_failures(self):
        a = self.auth
        self.admin()
        a.create_user("dis", GOOD, "viewer")
        a.set_disabled("dis", True)
        ok = a.authenticate("ASHA", GOOD)
        self.assertTrue(ok.ok and ok.user["role"] == "admin")
        msgs = {a.authenticate("asha", "wrong-password-1").message, a.authenticate("nobody", GOOD).message, a.authenticate("dis", GOOD).message}
        self.assertEqual(msgs, {a.GENERIC})                                                       # no hint about which part was wrong, or whether the user exists

    def test_lockout_after_repeated_failures_and_recovery(self):
        a = self.auth
        self.admin()
        t = 1_800_000_000.0
        for i in range(a.MAX_FAILURES):
            self.assertFalse(a.authenticate("asha", "nope-nope-nope", now=t + i).ok)
        r = a.authenticate("asha", GOOD, now=t + 10)                                              # the right password is refused while locked
        self.assertFalse(r.ok)
        self.assertIn("locked", r.message)
        self.assertTrue(a.authenticate("asha", GOOD, now=t + a.LOCK_SECONDS + 10).ok)             # and works again afterwards
        for i in range(a.MAX_FAILURES):
            a.authenticate("asha", "nope-nope-nope", now=t + 5000 + i)
        a.reset_password("asha", GOOD + "2")                                                      # an admin reset also clears the lock
        self.assertTrue(a.authenticate("asha", GOOD + "2", now=t + 5100).ok)

    def test_mfa_enrolment_and_login(self):
        a = self.auth
        self.admin()
        secret = a.enroll_mfa("asha")
        self.assertEqual(a.pending_mfa_secret("asha"), secret)                                    # the setup screen can be re-shown until confirmed
        self.assertTrue(a.authenticate("asha", GOOD).ok)                                          # not enforced until a code has been confirmed
        self.assertFalse(a.confirm_mfa("asha", "000000"))
        self.assertTrue(a.confirm_mfa("asha", a.totp(secret)))
        self.assertIsNone(a.pending_mfa_secret("asha"))
        self.assertTrue(a.list_users()[0]["mfa"])
        t0 = time.time() + 120
        r = a.authenticate("asha", GOOD, now=t0)
        self.assertTrue(r.needs_mfa and not r.ok)                                                 # password right, code missing: ask for it, no failure counted
        self.assertFalse(a.authenticate("asha", GOOD, "111111", now=t0).ok)
        good = a.totp(secret, at=t0)
        self.assertTrue(a.authenticate("asha", GOOD, good, now=t0).ok)
        self.assertFalse(a.authenticate("asha", GOOD, good, now=t0).ok)                           # the same code twice: replay refused
        self.assertTrue(a.authenticate("asha", GOOD, a.totp(secret, at=t0 + 30), now=t0 + 30).ok)
        self.assertFalse(a.authenticate("asha", "wrong-password-1", a.totp(secret, at=t0 + 60), now=t0 + 60).ok)   # a valid code is useless without the password
        a.disable_mfa("asha")
        self.assertTrue(a.authenticate("asha", GOOD).ok)

    def test_mfa_secret_is_encrypted_at_rest_with_a_master_key(self):
        from pagely import db

        a = self.auth
        os.environ["PAGELY_MASTER_KEY"] = "master"
        self.admin()
        secret = a.enroll_mfa("asha")
        with db.connect() as c:
            raw = c.execute("SELECT totp_secret FROM users").fetchone()[0]
        self.assertTrue(raw.startswith("enc1:") and secret not in raw)
        self.assertTrue(a.confirm_mfa("asha", a.totp(secret)))
        t = time.time() + 120
        self.assertTrue(a.authenticate("asha", GOOD, a.totp(secret, at=t), now=t).ok)
        os.environ["PAGELY_MASTER_KEY"] = "different"
        r = a.authenticate("asha", GOOD, a.totp(secret, at=t + 30), now=t + 30)
        self.assertFalse(r.ok)
        self.assertIn("PAGELY_MASTER_KEY", r.message)                                              # misconfiguration is named, not disguised as a bad code


class TestAuditLog(AuthCase):
    def test_records_who_did_what_and_never_secrets(self):
        a = self.auth
        self.admin()
        a.create_user("ravi", GOOD, "editor", actor="asha")
        a.authenticate("asha", "wrong-password-1", ip="10.0.0.9")
        a.authenticate("asha", GOOD, ip="10.0.0.9")
        secret = a.enroll_mfa("ravi", actor="asha")
        a.confirm_mfa("ravi", a.totp(secret), actor="ravi")
        rows = a.list_audit()
        actions = [(r["actor"], r["action"]) for r in rows]
        for expected in (("asha", "login"), ("asha", "login.failed"), ("asha", "user.create"), ("ravi", "mfa.enabled")):
            self.assertIn(expected, actions)
        self.assertEqual(next(r for r in rows if r["action"] == "login.failed")["ip"], "10.0.0.9")
        blob = " ".join(str(v) for r in rows for v in r.values())
        for secret_value in (GOOD, "wrong-password-1", secret):
            self.assertNotIn(secret_value, blob)
        self.assertEqual({r["actor"] for r in a.list_audit(actor="ravi")}, {"ravi"})

    def test_export_has_users_and_audit_without_hashes(self):
        import io
        import zipfile

        from pagely import dataio

        self.admin()
        z = zipfile.ZipFile(io.BytesIO(dataio.export_zip()))
        self.assertIn("users.csv", z.namelist())
        self.assertIn("audit_log.csv", z.namelist())
        blob = " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith((".csv", ".json", ".txt")))
        for leaked in ("pbkdf2", "pw_hash", "totp_secret"):
            self.assertNotIn(leaked, blob)


if __name__ == "__main__":
    unittest.main()
